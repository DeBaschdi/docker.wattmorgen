# Copyright (C) 2026 Bastian Kleinschmidt
# SPDX-License-Identifier: AGPL-3.0-only
#
# This file is part of Wattmorgen.
#
# Wattmorgen is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, version 3 of the License.
#
# Wattmorgen is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Wattmorgen. If not, see <https://www.gnu.org/licenses/>.

"""Compare independent, previously issued weather runs with measured PV power."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
import logging
import sqlite3

import pandas as pd

from data_sources import (FORECAST, FORECAST_GRID, SETTINGS, STATE, TZ, actual, line, model_run, weather_params, write)
from output_config import WEATHER_BENCHMARK, WEATHER_BENCHMARK_OVERVIEW
from pv_model import STRING_IDS, predict, sun_data
from weather_models import MODELS

STEP = pd.Timedelta(minutes=15)

SCHEMA = """
CREATE TABLE IF NOT EXISTS forecasts (
    stamp INTEGER NOT NULL, model TEXT NOT NULL, issued INTEGER NOT NULL, watts REAL NOT NULL,
    PRIMARY KEY (stamp, model)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS measurements (
    stamp INTEGER PRIMARY KEY, watts REAL NOT NULL
);
"""


def save_predictions(conn, model, series, issued):
    issue = int(issued.timestamp())
    conn.executemany("""
        INSERT INTO forecasts(stamp,model,issued,watts) VALUES(?,?,?,?)
        ON CONFLICT(stamp,model) DO UPDATE SET issued=excluded.issued,watts=excluded.watts
        WHERE excluded.issued >= forecasts.issued
    """, [(int(stamp.timestamp()), model, issue, float(value))
          for stamp, value in series.dropna().items() if stamp > issued])


PROCESSED_RUNS = {}


def forecast_model(profile, key, first, stop):
    params = {**weather_params(), **{name: FORECAST_GRID[name] for name in ("latitude", "longitude")},
              "elevation": FORECAST_GRID["elevation_m"], "cell_selection": "nearest"}
    provider = MODELS[key]
    result = model_run(params, provider, FORECAST["weather_days"], first, stop)
    if result is None:
        return None
    weather, snapshot = result
    if weather.empty:
        return None
    version = (snapshot["received_at"], profile.get("published"))
    if PROCESSED_RUNS.get(key) == version:
        return None
    _, baseline = predict(weather, profile)
    total = baseline[STRING_IDS].sum(axis=1, min_count=len(STRING_IDS))
    total.index = total.index - STEP / 2
    return total, pd.Timestamp(snapshot["received_at"]), version


def refresh(profile):
    """Fetch models independently; a late response can only update future intervals."""
    keys = [key for key, model in MODELS.items() if not model.paid or SETTINGS["kachelmann_key"]]
    local = pd.Timestamp.now(tz=TZ).normalize()
    first = local.tz_convert("UTC")
    stop = (local + pd.DateOffset(days=FORECAST["weather_days"] + 1)).tz_convert("UTC")
    with closing(sqlite3.connect(STATE / "weather-benchmark.sqlite3", timeout=20)) as conn:
        conn.executescript(SCHEMA)
        conn.execute("PRAGMA journal_mode=WAL")
        with ThreadPoolExecutor(max_workers=5) as pool:
            jobs = {pool.submit(forecast_model, profile, key, first - STEP, stop + STEP): key for key in keys}
            for job in as_completed(jobs):
                key = jobs[job]
                try:
                    result = job.result()
                except (OSError, ValueError, KeyError) as error:
                    logging.warning("Wettervergleich %s: %s", key, error)
                    continue
                if result is not None:
                    total, received, version = result
                    # Receipt and calculation may straddle a time slot boundary.
                    issued = max(received, pd.Timestamp.now(tz="UTC"))
                    with conn:
                        save_predictions(conn, key, total, issued)
                    PROCESSED_RUNS[key] = version
        finish = pd.Timestamp.now(tz="UTC").floor("15min") - STEP
        try:
            with conn:
                earliest = finish - pd.Timedelta(days=2)
                observed = actual(earliest, finish, "15m").clip(lower=0).sum(axis=1, min_count=len(STRING_IDS)).dropna()
                daylight = sun_data(observed.index + STEP / 2)["elevation"].to_numpy() > 0 if len(observed) else []
                conn.executemany("INSERT OR REPLACE INTO measurements(stamp,watts) VALUES(?,?)",
                                 [(int(stamp.timestamp()), float(value)) for stamp, value in observed[daylight].items()])
                retain = int((local - pd.DateOffset(years=1)).timestamp())
                conn.execute("DELETE FROM forecasts WHERE stamp < ?", (retain,))
                conn.execute("DELETE FROM measurements WHERE stamp < ?", (retain,))
        finally:
            write(overview_points(conn, first, stop, finish, keys))
        if conn.execute("SELECT 1 FROM measurements LIMIT 1").fetchone():
            write(score_points(conn, finish))


UNRANKED = 2 ** 31 - 1
NO_PERCENT = -1e25


def forecast_totals(conn, first, stop, daylight):
    bounds = int(first.timestamp()), int(stop.timestamp())
    expected = daylight[(daylight >= bounds[0]) & (daylight < bounds[1])]
    if not len(expected):
        return {}
    slots = set(expected)
    totals = {}
    for stamp, model, watts in conn.execute(
            "SELECT stamp, model, watts FROM forecasts WHERE stamp >= ? AND stamp < ?", bounds):
        if stamp not in slots:
            continue
        energy, count = totals.get(model, (0., 0))
        totals[model] = (energy + watts / 4000., count + 1)
    return {model: (energy, count, 100. * count / len(slots)) for model, (energy, count) in totals.items()}


def overview_points(conn, first, stop, finish, keys):
    """Publish forecasts and like-for-like evaluation in the same model-period row."""
    local = first.tz_convert(TZ)
    days = pd.date_range(local - pd.DateOffset(days=1), stop.tz_convert(TZ), freq="D", inclusive="left")
    windows = dict.fromkeys(window for day in days for window in periods(day))
    result = []
    begins = min(start for _, start, _ in windows)
    ends = max(end for _, _, end in windows)
    slots = pd.date_range(begins.tz_convert(stop.tz), ends.tz_convert(stop.tz), freq=STEP, inclusive="left")
    sunlit = sun_data(slots + STEP / 2)["elevation"].gt(0).to_numpy()
    daylight = slots[sunlit].to_numpy(dtype="datetime64[s]").astype("int64")
    for period, start, end in windows:
        totals = forecast_totals(conn, start, end, daylight)
        if not totals:
            continue
        matched = dict(scores(conn, start, min(end, finish))) if start < finish else {}
        errors = {key: 100 * row["error_kwh"] / row["measured_kwh"] for key, row in matched.items()
                  if key in keys and key in totals and row["measured_kwh"] > 0}
        ranked = {key: rank for rank, key in enumerate(sorted(errors, key=lambda key: (abs(errors[key]), key)), 1)}
        for key in keys:
            if key not in totals:
                continue
            energy, _, coverage = totals[key]
            evaluation = matched.get(key, {})
            fields = {"forecast_kwh": float(energy), "forecast_coverage_pct": coverage,
                      "paired_intervals": evaluation.get("paired_intervals", 0),
                      "measured_kwh": evaluation.get("measured_kwh", -1.),
                      "error_pct": errors.get(key, NO_PERCENT), "rank": ranked.get(key, UNRANKED)}
            result.append(line(WEATHER_BENCHMARK_OVERVIEW, {"model": MODELS[key].label, "period": period}, fields, start))
    return result


def periods(local):
    day = local.normalize()
    month = day.replace(day=1)
    year = month.replace(month=1)
    yield "day", day, day + pd.DateOffset(days=1)
    week = day - pd.DateOffset(days=day.dayofweek)
    yield "week", week, week + pd.DateOffset(weeks=1)
    yield "month", month, month + pd.DateOffset(months=1)
    yield "year", year, year + pd.DateOffset(years=1)


def scores(conn, start, end):
    bounds = int(start.timestamp()), int(end.timestamp())
    measured = dict(conn.execute("SELECT stamp,watts FROM measurements WHERE stamp >= ? AND stamp < ?", bounds))
    readings = {}
    for model, stamp, watts in conn.execute("""SELECT f.model, f.stamp, f.watts
            FROM forecasts f JOIN measurements a USING (stamp)
            WHERE f.stamp >= ? AND f.stamp < ?""", bounds):
        readings.setdefault(model, {})[stamp] = watts
    minimum = max(4, (3 * len(measured) + 3) // 4)
    comparable = {model: set(values) for model, values in readings.items() if len(values) >= minimum}
    common = set.intersection(*comparable.values()) if comparable else set()
    while len(comparable) > 1 and len(common) < minimum:
        removed = max(comparable, key=lambda model: (len(set.intersection(*(
            slots for key, slots in comparable.items() if key != model))), -len(comparable[model]), model))
        comparable.pop(removed)
        common = set.intersection(*comparable.values())
    if len(common) < minimum:
        comparable.clear()
        common.clear()
    matches = sorted(common)
    count = len(matches)
    actual = sum(measured[stamp] for stamp in matches)
    scored = {}
    for model in comparable:
        predicted = sum(readings[model][stamp] for stamp in matches)
        mae = sum(abs(readings[model][stamp] - measured[stamp]) for stamp in matches) / count
        scored[model] = (mae, predicted)
    ranks = {model: rank for rank, model in enumerate(sorted(scored, key=lambda key: (scored[key][0], key)), 1)}
    result = []
    for model, available in readings.items():
        rank = ranks.get(model, 0)
        mae, predicted = scored.get(model, (-1., 0.))
        fields = {"rank": rank, "paired_intervals": count if rank else 0,
                  "model_intervals": len(available), "measured_intervals": len(measured),
                  "mae_w": mae, "forecast_kwh": predicted / 4000 if rank else -1.0,
                  "measured_kwh": actual / 4000 if rank else -1.0,
                  "error_kwh": (predicted - actual) / 4000 if rank else -1e25}
        result.append((model, fields))
    return result


def score_points(conn, finish):
    local = finish.tz_convert(TZ)
    # Include the previous period for readings that appeared after a calendar boundary.
    earlier = local.normalize() - pd.DateOffset(days=1)
    windows = dict.fromkeys([*periods(earlier), *periods(local)])
    return [line(WEATHER_BENCHMARK, {"model": MODELS[model].label, "period": period},
                 {**fields, "updated_s": int(finish.timestamp())}, start)
            for period, start, end in windows for model, fields in scores(conn, start, min(end, finish))]

