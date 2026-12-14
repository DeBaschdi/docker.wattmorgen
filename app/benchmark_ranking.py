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

"""Read and score the shared weather model ranking archive."""
from collections import defaultdict
from contextlib import closing
import json
from math import ceil
import sqlite3

import pandas as pd

from forecast_events import match_patterns
from output_config import (BENCHMARK_RANK_FIELDS, DEFAULT_BENCHMARK_EVENT_TOLERANCE,
                           DEFAULT_BENCHMARK_YIELD_WEIGHT)
from weather_models import MODELS

ARCHIVE = "weather-benchmark.sqlite3"
STEP = pd.Timedelta(minutes=15)
MINIMUM_COVERAGE = .90


def enabled_models(config):
    return [key for key, model in MODELS.items() if not model.paid or config.get("kachelmann_key")]


def daylight_quarters(position, day, end):
    slots = pd.date_range(day, end, freq=STEP, inclusive="left").tz_convert("UTC")
    sun = position.get_solarposition(slots + STEP / 2)
    return slots[sun["elevation"].gt(0).to_numpy()].to_numpy(dtype="datetime64[s]").astype("int64")


def minimum_quarters(expected):
    return max(4, ceil(MINIMUM_COVERAGE * len(expected)))


def read_daily_archive(conn):
    """Read both daily tables in one snapshot, including days that were unscorable."""
    daily = {}
    for stamp, actual, intervals, model, forecast in conn.execute(
            "SELECT d.stamp, d.actual_kwh, d.paired_intervals, f.model, f.forecast_kwh "
            "FROM ranking_days AS d LEFT JOIN ranking_daily_forecasts AS f USING (stamp) ORDER BY d.stamp"):
        entry = daily.setdefault(stamp, (actual, intervals, {}))
        if model is not None:
            entry[2][model] = forecast
    return daily


def read_event_archive(conn, tolerance):
    """Re-score archived event shapes without requiring the original interval series."""
    events = defaultdict(dict)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='ranking_event_patterns' AND type='table'").fetchone():
        for day, model, payload in conn.execute(
                "SELECT stamp, model, patterns FROM ranking_event_patterns ORDER BY stamp"):
            observed, predicted = json.loads(payload)
            events[day][model] = match_patterns(observed, predicted, tolerance_minutes=tolerance)
    return events


def common_basis(values, minimum):
    """Keep at least two models with the same sufficiently covered observations."""
    comparable = {key: set(slots) for key, slots in values.items() if len(slots) >= minimum}
    while len(comparable) >= 2:
        matched = set.intersection(*comparable.values())
        if len(matched) >= minimum:
            return comparable, sorted(matched)
        discard = max(comparable, key=lambda key: (len(set.intersection(*(
            slots for other, slots in comparable.items() if other != key))),
            -len(comparable[key]), key))
        comparable.pop(discard)
    return {}, []


def ranked_window(days, keys, events=None, yield_weight=DEFAULT_BENCHMARK_YIELD_WEIGHT):
    """Use shared completed days and retain each date's original common slice."""
    candidates = defaultdict(dict)
    potentially_comparable = 0
    for day, (actual_kwh, intervals, forecasts) in days.items():
        present = {key: value for key, value in forecasts.items() if key in keys}
        if len(present) < 2:
            continue
        potentially_comparable += 1
        for key, value in present.items():
            candidates[key][day] = value
    participants, matched = common_basis(candidates, max(1, ceil(MINIMUM_COVERAGE * potentially_comparable)))
    if not matched:
        return {}
    actual_kwh = sum(days[day][0] for day in matched)
    intervals = sum(days[day][1] for day in matched)
    events = events or {}
    event_days = [day for day in matched if participants.keys() <= events.get(day, {}).keys()]
    event_basis = any(events[day][key].total_weight > 0 for day in event_days for key in participants)
    metrics = {}
    for key in participants:
        forecast_kwh = sum(candidates[key][day] for day in matched)
        absolute_error = sum(abs(candidates[key][day] - days[day][0]) for day in matched)
        rank_error = 100 * absolute_error / actual_kwh
        yield_accuracy = max(0., 100 - rank_error)
        observations = [events[day][key] for day in event_days]
        weight = sum(item.total_weight for item in observations)
        event_accuracy = None
        if event_basis:
            event_accuracy = min(100., 100 * sum(item.matched_weight for item in observations) / weight) if weight else 100.
        overall = yield_accuracy
        if event_accuracy is not None:
            fraction = yield_weight / 100
            overall = yield_accuracy * fraction + event_accuracy * (1 - fraction)
        metrics[key] = {"forecast_kwh": forecast_kwh, "measured_kwh": actual_kwh,
                        "rank_error_pct": rank_error,
                        "error_pct": 100 * (forecast_kwh - actual_kwh) / actual_kwh,
                        "paired_intervals": intervals, "days_comparable": len(matched),
                        "yield_accuracy_pct": yield_accuracy, "event_accuracy_pct": event_accuracy,
                        "overall_accuracy_pct": overall, "event_days_comparable": len(event_days),
                        "event_hits": sum(item.hits for item in observations),
                        "event_misses": sum(item.misses for item in observations),
                        "event_false_alarms": sum(item.false_alarms for item in observations)}
    for mode, rank_field in BENCHMARK_RANK_FIELDS.items():
        score = f"{'event' if mode == 'events' else mode}_accuracy_pct"
        eligible = [key for key, row in metrics.items() if row[score] is not None]
        ordered = sorted(eligible, key=lambda key: (-metrics[key][score], metrics[key]["rank_error_pct"], key))
        for rank, key in enumerate(ordered, 1):
            metrics[key][rank_field] = rank
    for row in metrics.values():
        row["rank"] = row["rank_overall"]
    return metrics


def earliest_rank_day(conn, config, now, keys):
    """Estimate the first calendar day when a rank could be shown."""
    from pvlib.location import Location

    today = now.normalize()
    position = Location(config["latitude"], config["longitude"], tz="UTC", altitude=config["elevation_m"])
    now_s = int(now.timestamp())
    for delta in range(-1, 7):
        day = today + pd.DateOffset(days=delta)
        end = day + pd.DateOffset(days=1)
        slots = set(daylight_quarters(position, day, end))
        minimum = minimum_quarters(slots)
        if len(slots) < minimum:
            continue
        future = {stamp for stamp in slots if stamp > now_s}
        if len(future) >= minimum:
            return end.date().isoformat()
        if conn is None:
            continue
        candidates = {key: set(future) for key in keys}
        bounds = int(day.timestamp()), int(end.timestamp())
        for model, stamp in conn.execute("SELECT model, stamp FROM forecasts "
                                         "WHERE stamp >= ? AND stamp < ? AND issued < stamp", bounds):
            if model in candidates and stamp in slots:
                candidates[model].add(stamp)
        if common_basis(candidates, minimum)[1]:
            return end.date().isoformat()
    return None


def ranking_snapshot(path, config, now=None, *, sort="overall"):
    """Get the all-time top five without creating or changing an archive."""
    enabled = config["forecast"]["weather_benchmark"]
    timezone = config["timezone"]
    result = {"enabled": enabled, "timezone": timezone, "rows": [], "days_comparable": 0,
              "first_day": None, "last_day": None, "earliest_day": None,
              "state": "waiting" if enabled else "disabled"}
    if not enabled:
        return result

    keys = enabled_models(config)
    stamp = pd.Timestamp.now(tz=timezone) if now is None else pd.Timestamp(now).tz_convert(timezone)
    if not path.is_file():
        return {**result, "earliest_day": earliest_rank_day(None, config, stamp, keys)}

    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
        conn.execute("BEGIN")
        tables = {name for name, in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        daily = read_daily_archive(conn) if {"ranking_days", "ranking_daily_forecasts"} <= tables else {}
        forecast = config["forecast"]
        event_data = read_event_archive(conn, forecast.get("benchmark_event_tolerance_minutes",
                                                          DEFAULT_BENCHMARK_EVENT_TOLERANCE))
        ranking = ranked_window(daily, keys, event_data,
                                forecast.get("benchmark_yield_weight", DEFAULT_BENCHMARK_YIELD_WEIGHT))
        if daily:
            result["first_day"] = pd.Timestamp(next(iter(daily)), unit="s", tz=timezone).date().isoformat()
            result["last_day"] = pd.Timestamp(next(reversed(daily)), unit="s", tz=timezone).date().isoformat()
        if not ranking:
            forecast_archive = conn if "forecasts" in tables else None
            return {**result, "earliest_day": earliest_rank_day(forecast_archive, config, stamp, keys)}
        rank_field = BENCHMARK_RANK_FIELDS[sort]
        ordered = sorted(ranking.items(), key=lambda item: (item[1].get(rank_field, float("inf")), item[1]["rank"]))
        columns = ("rank_error_pct", "error_pct", "forecast_kwh", "measured_kwh",
                   "yield_accuracy_pct", "event_accuracy_pct", "overall_accuracy_pct", "event_hits",
                   "event_misses", "event_false_alarms", "event_days_comparable")
        return {**result, "state": "ready", "days_comparable": ordered[0][1]["days_comparable"],
                "rows": [{"model": MODELS[key].label, "rank": values.get(rank_field),
                          **{column: values[column] for column in columns}}
                         for key, values in ordered[:5]]}
