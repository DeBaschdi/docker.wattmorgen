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
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
import json
import logging
import sqlite3

import pandas as pd

from benchmark_ranking import (ARCHIVE, STEP, common_basis, daylight_quarters, enabled_models, minimum_quarters,
                               ranked_window, read_daily_archive, read_event_archive)
from data_sources import (FORECAST, FORECAST_GRID, SETTINGS, STATE, TZ, actual, line, model_run, weather_params, write)
from forecast_events import event_patterns
from output_config import (BENCHMARK_RANKING_TIME, DEFAULT_BENCHMARK_EVENT_TOLERANCE,
                           DEFAULT_BENCHMARK_YIELD_WEIGHT, WEATHER_BENCHMARK, WEATHER_BENCHMARK_OVERVIEW,
                           WEATHER_BENCHMARK_RANKING)
from pv_model import POSITION, STRING_IDS, predict, sun_data
from weather_models import MODELS

LATEST_WINDOW = "-1"
# Each window is a materialized summary keyed by tags. A fixed timestamp keeps
# its updates in place, including when a calendar window predates a custom retention period.
RANKING_STAMP = pd.Timestamp(BENCHMARK_RANKING_TIME)
RANKING_WRITES = {}
RANKING_LAST_REFRESH = {}

SCHEMA = """
CREATE TABLE IF NOT EXISTS forecasts (
    stamp INTEGER NOT NULL, model TEXT NOT NULL, issued INTEGER NOT NULL, watts REAL NOT NULL,
    PRIMARY KEY (stamp, model)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS measurements (
    stamp INTEGER PRIMARY KEY, watts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ranking_days (
    stamp INTEGER PRIMARY KEY, actual_kwh REAL NOT NULL, paired_intervals INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ranking_daily_forecasts (
    stamp INTEGER NOT NULL, model TEXT NOT NULL, forecast_kwh REAL NOT NULL,
    PRIMARY KEY (stamp, model)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS ranking_event_days (stamp INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS ranking_event_patterns (
    stamp INTEGER NOT NULL, model TEXT NOT NULL, patterns TEXT NOT NULL,
    PRIMARY KEY (stamp, model)
) WITHOUT ROWID;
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
    keys = enabled_models(SETTINGS)
    local = pd.Timestamp.now(tz=TZ).normalize()
    first = local.tz_convert("UTC")
    stop = (local + pd.DateOffset(days=FORECAST["weather_days"] + 1)).tz_convert("UTC")
    with closing(sqlite3.connect(STATE / ARCHIVE, timeout=20)) as conn:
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
            refresh_rankings(conn, local, finish, keys, profile)
            with conn:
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


def expected_daylight(day, end):
    return daylight_quarters(POSITION, day, end)


def paired_daily_basis(conn, day, end, keys):
    expected = set(expected_daylight(day, end))
    minimum = minimum_quarters(expected)
    bounds = int(day.timestamp()), int(end.timestamp())
    actuals = {stamp: value for stamp, value in conn.execute(
        "SELECT stamp, watts FROM measurements WHERE stamp >= ? AND stamp < ?", bounds) if stamp in expected}
    predictions = defaultdict(dict)
    if len(actuals) >= minimum:
        for key, stamp, value in conn.execute(
                "SELECT f.model, f.stamp, f.watts FROM forecasts f JOIN measurements m USING (stamp) "
                "WHERE f.stamp >= ? AND f.stamp < ? AND f.issued < f.stamp", bounds):
            if key in keys and stamp in actuals:
                predictions[key][stamp] = value
    participants, matched = common_basis(predictions, minimum)
    timestamps = pd.to_datetime(matched, unit="s", utc=True)
    observed = pd.Series([actuals[stamp] for stamp in matched], index=timestamps, dtype=float)
    models = {key: pd.Series([predictions[key][stamp] for stamp in matched], index=timestamps, dtype=float)
              for key in participants}
    return observed, models


def archive_event_patterns(conn, stamp, observed, models, profile):
    rows = []
    if not observed.empty:
        _, clear = predict(pd.DataFrame(index=observed.index + STEP / 2), profile, clear=True)
        total_clear = clear[STRING_IDS].sum(axis=1, min_count=len(STRING_IDS)).set_axis(observed.index)
        for key, forecast in models.items():
            patterns = event_patterns(observed, forecast, total_clear)
            rows.append((stamp, key, json.dumps(patterns, separators=(",", ":"))))
    conn.execute("DELETE FROM ranking_event_patterns WHERE stamp = ?", (stamp,))
    conn.executemany("INSERT INTO ranking_event_patterns VALUES (?, ?, ?)", rows)
    conn.execute("INSERT OR REPLACE INTO ranking_event_days VALUES (?)", (stamp,))


def archive_completed_days(conn, finish, keys, profile=None):
    """Backfill available historical measurements, then revisit nearby closed days."""
    first, = conn.execute("SELECT MIN(stamp) FROM measurements").fetchone()
    if first is None:
        return
    start = local_day(first)
    end = finish.tz_convert(TZ).normalize()
    revisit = end - pd.DateOffset(days=2)
    saved = {stamp for stamp, in conn.execute("SELECT stamp FROM ranking_days WHERE stamp >= ? AND stamp < ?",
                                             (int(start.timestamp()), int(revisit.timestamp())))}
    scored = {stamp for stamp, in conn.execute("SELECT stamp FROM ranking_event_days")} if profile is not None else set()
    with conn:
        for day in pd.date_range(start, end, freq="D", inclusive="left"):
            stamp = int(day.timestamp())
            if stamp in saved and (profile is None or stamp in scored):
                continue
            observed, models = paired_daily_basis(conn, day, day + pd.DateOffset(days=1), keys)
            actual_kwh = float(observed.sum()) / 4000
            if stamp not in saved:
                conn.execute("INSERT OR REPLACE INTO ranking_days VALUES(?,?,?)", (stamp, actual_kwh, len(observed)))
                conn.execute("DELETE FROM ranking_daily_forecasts WHERE stamp = ?", (stamp,))
                if actual_kwh > 0:
                    conn.executemany("INSERT INTO ranking_daily_forecasts VALUES(?,?,?)",
                                     [(stamp, key, float(values.sum()) / 4000) for key, values in models.items()])
            if profile is not None:
                archive_event_patterns(conn, stamp, observed, models, profile)


def local_day(stamp):
    return pd.Timestamp(stamp, unit="s", tz="UTC").tz_convert(TZ).normalize()


def provisional_day(conn, day, end, finish, keys):
    """Display same-slot live progress without treating it as a final score."""
    expected = expected_daylight(day, end)
    forecasts = forecast_totals(conn, day, end, expected)
    expected = set(expected)
    bounds = int(day.timestamp()), int(finish.timestamp())
    measurements = {stamp: value for stamp, value in conn.execute(
        "SELECT stamp, watts FROM measurements WHERE stamp >= ? AND stamp < ?", bounds) if stamp in expected}
    paired = defaultdict(dict)
    if measurements:
        for key, stamp, value in conn.execute(
                "SELECT f.model, f.stamp, f.watts FROM forecasts f JOIN measurements m USING (stamp) "
                "WHERE f.stamp >= ? AND f.stamp < ? AND f.issued < f.stamp", bounds):
            if key in keys and stamp in measurements:
                paired[key][stamp] = value
    result = {}
    for key, (energy, _, coverage) in forecasts.items():
        if key not in keys:
            continue
        matching = paired[key]
        result[key] = {"forecast_kwh": sum(matching.values()) / 4000 if matching else energy,
                       "measured_kwh": sum(measurements[stamp] for stamp in matching) / 4000 if matching else -1.,
                       "paired_intervals": len(matching), "forecast_coverage_pct": coverage}
    return result


def ranking_tables(conn, today, keys, settings=None):
    """Read the compact day archive, then group it by civil calendar periods."""
    daily = read_daily_archive(conn)
    settings = settings or {}
    events = read_event_archive(conn, settings.get("benchmark_event_tolerance_minutes",
                                                    DEFAULT_BENCHMARK_EVENT_TOLERANCE))
    weight = settings.get("benchmark_yield_weight", DEFAULT_BENCHMARK_YIELD_WEIGHT)
    yesterday = today - pd.DateOffset(days=1)
    first = local_day(next(iter(daily))) if daily else yesterday
    windows = {window: {} for day in (first, yesterday, today) for window in periods(day)}
    for stamp, values in daily.items():
        for window in periods(local_day(stamp)):
            windows.setdefault(window, {})[stamp] = values
    tables = {window: ranked_window(days, keys, events, weight) for window, days in windows.items()}
    start = first if daily else today
    stop = local_day(next(reversed(daily))) + pd.DateOffset(days=1) if daily else today + pd.DateOffset(days=1)
    tables["all", start, stop] = ranked_window(daily, keys, events, weight)
    return tables


def ranking_points(tables, today, keys):
    labels = {"day": "%Y-%m-%d", "week": "%Y-%m-%d", "month": "%Y-%m", "year": "%Y"}
    aliases = set(periods(today - pd.DateOffset(days=1)))
    known = tuple(MODELS)
    points = []
    for (period, start, end), metrics in tables.items():
        last_day = end - pd.DateOffset(days=1)
        start_s = int(start.timestamp())
        completed = max(0, (min(end, today).date() - start.date()).days)
        summary = {"rank": UNRANKED, "forecast_kwh": -1., "measured_kwh": -1., "error_pct": NO_PERCENT,
                   "rank_yield": UNRANKED, "rank_events": UNRANKED, "rank_overall": UNRANKED,
                   "yield_accuracy_pct": -1., "event_accuracy_pct": -1., "overall_accuracy_pct": -1.,
                   "event_days_comparable": 0, "event_hits": 0, "event_misses": 0, "event_false_alarms": 0,
                   "rank_error_pct": NO_PERCENT, "forecast_coverage_pct": -1., "days_comparable": 0,
                   "days_completed": completed, "paired_intervals": 0, "window_start_s": start_s,
                   "window_end_s": int(last_day.timestamp()),
                   "window_open": int(period != "all" and end > today),
                   "models_ranked": sum("rank" in row for row in metrics.values())}
        available = max((row.get("days_comparable", 0) for row in metrics.values()), default=0)
        summary["days_comparable"] = available
        selector = start.strftime(labels[period]) if period in labels else "all"
        dimensions = {"period": period, "ranking_window": selector}
        if period == "day":
            summary["ranking_anchor"] = f"{selector}|{start_s}"
        for key in known:
            # Disabled providers get a replacement with an explicit exclusion
            # flag so old rows cannot survive a configuration change.
            fields = {**summary, "model_available": int(key in keys), **metrics.get(key, {})}
            if fields["event_accuracy_pct"] is None:
                fields["event_accuracy_pct"] = -1.
            tags = {**dimensions, "model": MODELS[key].label}
            points.append(line(WEATHER_BENCHMARK_RANKING, tags, fields, RANKING_STAMP))
            if (period, start, end) in aliases:
                tags = {**tags, "ranking_window": LATEST_WINDOW}
                if period == "day":
                    fields = {**fields, "ranking_anchor": "Gestern|Yesterday|-1"}
                points.append(line(WEATHER_BENCHMARK_RANKING, tags, fields, RANKING_STAMP))
    return points


def refresh_rankings(conn, first, finish, keys, profile=None):
    today = first.tz_convert(TZ)
    # Historical day rows can only change as delayed readings arrive, at
    # calendar boundaries, or when the selection of enabled providers changes.
    static_state = (today, finish.floor("h"), keys)
    source = STATE
    last = RANKING_LAST_REFRESH.get(source)
    static_due = last is None or last[0] != static_state
    if static_due:
        archive_completed_days(conn, finish, keys, profile)
        tables = ranking_tables(conn, today, keys, FORECAST)
    else:
        tables = {}
    tomorrow = today + pd.DateOffset(days=1)
    tables["day", today, tomorrow] = provisional_day(conn, today, tomorrow, finish, keys)
    written = RANKING_WRITES.setdefault(source, {})
    pending = []
    current = {}
    for point in ranking_points(tables, today, keys):
        row = tuple(point.tags.items())
        checksum = hash(tuple(point.fields.items()))
        if written.get(row) != checksum:
            pending.append(point)
            current[row] = checksum
    write(pending)
    written.update(current)
    if static_due:
        RANKING_LAST_REFRESH[source] = (static_state,)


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

