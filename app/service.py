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

"""Issue and score PV predictions against the five SMA strings."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from functools import lru_cache
import json
import logging
import os
import signal
import sqlite3
from threading import Event
import time
from urllib.request import urlopen
from xml.etree import ElementTree

import numpy as np
import pandas as pd

from debug_log import LOGGER as EVENTS, configure as configure_debug, credentials, log_operation, private_identifiers
from clear_reports import locked_report_state, read_report_state
from climate_reference import has_climate, refresh_climate
from settings import ROOT
from data_sources import CFG, DB, FORECAST, MEASURED, SETTINGS, STATE, atomic_json, STRINGS, TZ, WEATHER_META, WeatherUnavailable, actual, flush_custom_export, frame, line, live_weather, time_filter, write
from output_config import (DAILY_CURVES, FORECAST_BOUNDS, FORECAST_DAILY, FORECAST_DAILY_CURVES, FORECAST_OVERVIEW,
                           FORECAST_DAY_AHEAD, FORECAST_LIVE, FORECAST_LIVE_RUNS, FORECAST_POWER,
                           OVERVIEW_CURVES, WEATHER, WEATHER_LIVE)
from pv_model import PROFILE, POSITION, STRING_IDS, empty_profile, on_index, on_weather_grid, predict, prediction_curves, stored_profile, sun_data, train
from shade_schedule import TrainingSchedule, read_training_schedule
from shade_settings import clear_report_directory, compatible_training_entries, pending_training, profile_needs_training, training_source_signatures
from start_profile import limit_inverter_power
import forecast_audit as audit
import forecast_band
import weather_benchmark
POLICY = "laufzeit"
REFERENCE_MODEL = "prognose"  # Existing tag for the long-term daily reference.
LIVE_ONLY_MINUTES = 15
WEATHER_ONLY_MINUTES = 60
MEASURED_IDS = [spec["id"] for spec in MEASURED]
SATELLITE = "https://view.eumetsat.int/geoserver/msg_rss/wms?service=WMS&version=1.3.0&request=GetCapabilities"
APPLIED_WEATHER = {}
STOP = Event()


def with_total(data):
    return data.assign(gesamt=data[STRING_IDS].sum(axis=1, min_count=len(STRING_IDS)))


def plot_points(measurement, data, model, field, issued=None, metadata=None, lead=None, basis=None):
    points = []
    for stamp, row in data.iterrows():
        for scope, value in row.dropna().items():
            fields = {field: float(value)}
            if issued is not None:
                fields["issued_s"] = int(issued.timestamp())
            if metadata is not None:
                fields.update(metadata.get(stamp,{}))
            if basis is not None:
                learned, manual = (float(coverage.at[stamp, scope]) for coverage in basis)
                fields.update(learned_pct=learned, manual_pct=manual,
                              calculated_pct=max(0., 100 - learned - manual))
            tags = {"model":model,"scope":scope}
            if lead:
                tags["lead"] = lead
            points.append(line(measurement, tags, fields, stamp))
    return points


def day_boundaries(now, offset):
    day = now.tz_convert(TZ).normalize() + pd.DateOffset(days=offset)
    return day.tz_convert("UTC"), (day + pd.DateOffset(days=1)).tz_convert("UTC")


def for_day(data, start, end):
    return data.loc[(data.index >= start) & (data.index < end)]


def interval_energy(data, start, end, step):
    """Integrate complete intervals and prorate the portions inside the window."""
    selected = data.loc[(data.index < end) & (data.index + step > start)].sort_index()
    if selected.empty:
        return pd.Series(np.nan, index=data.columns)
    left = selected.index.where(selected.index >= start, start)
    right = (selected.index + step).where(selected.index + step <= end, end)
    if left[0] != start or right[-1] != end or not left[1:].equals(right[:-1]):
        return pd.Series(np.nan, index=data.columns)
    hours = (right - left).total_seconds().to_numpy() / 3600
    return selected.mul(hours, axis=0).sum(min_count=len(selected)) / 1000


def daily_energy(data, day, end, minutes):
    total = interval_energy(data, day, end, pd.Timedelta(minutes=minutes))
    return total.to_frame().T.set_axis([day])


def save_daily(model, data, day, end, minutes, issued=None):
    stamp = int(day.timestamp())
    found = frame(DB, f"SELECT \"kwh\" FROM \"daily\" WHERE time = {stamp}s AND \"model\"='{model}' AND \"scope\"='gesamt'")
    if not found.empty:
        return
    total = daily_energy(data, day, end, minutes)
    write(plot_points("daily", total, model, "kwh", issued))


def publish_clear(now, profile, climate_revision=0):
    stop = FORECAST["clear_days"]+1
    # Refresh the whole three-day comparison with the active profile. Keep
    # yesterday in its own batch so a clock change cannot shift today's bins.
    batches = [(-1, 0)] + [(first, min(stop, first + 14)) for first in range(0, stop, 14)]
    for first, last in batches:
        start = day_boundaries(now,first)[0]
        end = day_boundaries(now,last-1)[1]
        index = pd.date_range(start,end,freq="15min",inclusive="left")
        clear, _, learned, manual = prediction_curves(
            pd.DataFrame(index=index+pd.Timedelta(minutes=7.5)), profile, clear=True, clear_interval_minutes=15)
        volume = with_total(clear).set_axis(index)
        rule = f'{FORECAST["clear_step"]}min'
        display = volume.resample(rule,origin=start).mean()
        basis = [group.assign(gesamt=group.mean(axis=1)).set_axis(index).resample(rule,origin=start).mean()
                 for group in (learned, manual)]
        day_points = []
        for offset in range(first,last):
            day,end = day_boundaries(now,offset)
            total = daily_energy(volume,day,end,15)
            day_points.extend(plot_points("clear_daily",total,"klar","kwh",now))
        write(plot_points("clear_power",display,"klar","w",now,basis=basis),POLICY)
        write(day_points,POLICY)
    return (now.tz_convert(TZ).date(), profile["published"], climate_revision)


def check_satellite():
    with urlopen(SATELLITE, timeout=10) as response:
        root = ElementTree.fromstring(response.read())
    for layer in root.iter():
        if layer.tag.rsplit("}", 1)[-1] != "Layer":
            continue
        attributes = {child.tag.rsplit("}", 1)[-1]: child for child in layer}
        if "Name" in attributes and attributes["Name"].text == "rgb_natural_nrt":
            stamp = pd.Timestamp(attributes["Dimension"].attrib["default"])
            now = pd.Timestamp.now(tz="UTC")
            age = (now - stamp).total_seconds() / 60
            audit.archive("satellite", now.isoformat(), now,
                          {"source":"EUMETSAT RSS", "image_time":stamp.isoformat(), "age_minutes":age}, stamp, stamp)
            write([line("source_status", {"source": "eumetsat_rss"},
                        {"age_min": age, "image_time_s": int(stamp.timestamp())}, now)])
            return
    raise ValueError("Kein Aufnahmezeitpunkt in EUMETview")


def refresh_dwd(profile, comparison=False):
    source = "dwd_comparison" if comparison else "dwd"
    try:
        weather, raw = live_weather(include_snapshot=True, comparison=comparison)
    except WeatherUnavailable:
        if comparison:
            return None
        raise
    now = pd.Timestamp.now(tz="UTC")
    local = now.tz_convert(TZ)
    runs = [raw, *raw.get("fallback_runs", ())]
    climate_available = weather["temp"].isna().any() and has_climate(CFG)
    version = (tuple(item["received_at"] for item in runs), profile["published"], local.date(), local.hour >= 6,
               climate_available)
    if APPLIED_WEATHER.get(source) == version:
        return None
    profile_id = audit.model_checkpoint(profile, now)
    first = day_boundaries(now, 0)[0]
    _, stop = day_boundaries(now, 1 if comparison else FORECAST["weather_days"])
    weather = for_day(weather, first - pd.Timedelta(minutes=30), stop + pd.Timedelta(minutes=30))
    try:
        _, shade_corrected = predict(weather, profile)
        baseline = with_total(shade_corrected)
    except Exception:
        audit.archive(source, now.isoformat(), now, {"model_checkpoint":profile_id,"input":raw},
                      weather.index.min(), weather.index.max(), status="error")
        raise
    weather_id = audit.archive_weather(raw, baseline, profile_id, now, kind=source)
    if comparison:
        APPLIED_WEATHER[source] = version
        return None
    intervals = baseline.set_axis(baseline.index - pd.Timedelta(minutes=7.5))
    for offset in range(FORECAST["weather_days"]+1):
        day,end = day_boundaries(now,offset)
        total = daily_energy(intervals,day,end,15)
        if total.isna().all(axis=None):
            continue
        band = for_day(weather,day,end)
        meta = {day:{"weather_model":",".join(pd.unique(band.weather_model)),
                     "weather_interval_min":int(band.weather_interval_min.max())}}
        write(plot_points(FORECAST_DAILY,total,WEATHER,"kwh",now,metadata=meta),POLICY)
        if offset and now.tz_convert(TZ).hour >= 6:
            lead = f"{offset}d"
            found = frame(DB,f"""SELECT "kwh" FROM "{POLICY}"."{FORECAST_DAY_AHEAD}" WHERE time={int(day.timestamp())}s
                AND "scope"='gesamt' AND "model"='{WEATHER}' AND "lead"='{lead}'""")
            if found.empty:
                write(plot_points(FORECAST_DAY_AHEAD,total,WEATHER,"kwh",now,metadata=meta,lead=lead),POLICY)
            if offset==1:
                save_daily(REFERENCE_MODEL, intervals, day, end, 15, now)
    APPLIED_WEATHER[source] = version
    return weather, baseline, now, weather_id, profile_id


def archive_scores(profile):
    stamp = pd.Timestamp(profile["published"])
    points = []
    for scope, info in compatible_training_entries(profile, CFG).items():
        if "power_w" not in info.get("tiles", {}):
            continue
        points.append(line("training", {"scope": scope},
                           {"training_periods": info["training_periods"],
                            "training_minutes": info["training_minutes"],
                            "training_days": info["training_days"],
                            "measured_calendar_days": info["tiles"]["measured_calendar_days"],
                            "first_training_day": info["first_training_day"],
                            "last_training_day": info["last_training_day"]}, stamp))
    write(points)


def recent_actual(now):
    start = now.floor("min") - pd.Timedelta(minutes=20)
    end = now.floor("min")
    observed = actual(start, end)
    return with_total(observed.dropna(subset=MEASURED_IDS)).clip(lower=0)


def save_scores(observed, target):
    rows = frame(DB, f"""SELECT * FROM "{POLICY}"."{FORECAST_LIVE_RUNS}" WHERE time = {int(target.timestamp())}s AND "model"='{WEATHER_LIVE}'""")
    points = []
    for row in rows.itertuples():
        measured = observed.get(row.scope, np.nan)
        if np.isfinite(measured):
            error = row.w - measured
            tags = {"model": REFERENCE_MODEL, "scope": row.scope, "lead": row.lead}
            points.append(line("scores", tags, {"abs_error_w": abs(error), "sq_error_w": error**2,
                                                "predicted_w": row.w, "actual_w": measured}, target))
    write(points, POLICY)


def apply_live_power(now, targets, weather, base, latest, profile):
    forecast = on_weather_grid(base[STRING_IDS], targets, weather["weather_model"])
    minutes_ahead = (targets - now.floor("min")).total_seconds().to_numpy() / 60
    active = minutes_ahead < WEATHER_ONLY_MINUTES
    if latest.empty or not active.any():
        return with_total(forecast)
    current = latest.tail(5)
    half_minute = pd.Timedelta(seconds=30)
    local_times = current.index.union(targets[active]) + half_minute
    local_weather = on_index(weather.drop(columns=WEATHER_META), local_times)
    _, clear = predict(local_weather, profile, clear=True, use_climate=False)
    clear.index -= half_minute
    recent_clear = clear.reindex(current.index)
    nominal_total = recent_clear[MEASURED_IDS].sum(axis=1, min_count=len(MEASURED_IDS))
    measured_total = current[MEASURED_IDS].sum(axis=1, min_count=len(MEASURED_IDS))
    overall = measured_total.div(nominal_total.where(nominal_total >= 300)).median()
    if pd.isna(overall):
        return with_total(forecast)
    # Estimate the current light loss per roof when its clear-sky output is
    # large enough. A shaded or weak string uses the plant-wide estimate.
    nominal_strings = recent_clear.where(recent_clear >= 80)
    ratios = (current[STRING_IDS] / nominal_strings).median().fillna(overall).clip(0, 1.35)
    near = targets[active]
    measured_sky = clear.reindex(near).mul(ratios)
    weights = np.clip((WEATHER_ONLY_MINUTES - minutes_ahead[active]) /
                      (WEATHER_ONLY_MINUTES - LIVE_ONLY_MINUTES), 0, 1)
    correction = (measured_sky - forecast.loc[near]).mul(weights, axis=0)
    forecast.loc[near] = (forecast.loc[near] + correction.fillna(0)).clip(lower=0)
    roofs = {spec["id"]:spec["geometry"] for spec in STRINGS}
    return with_total(limit_inverter_power(forecast, roofs))


def point_basis(targets, profile):
    _, _, learned, manual = prediction_curves(pd.DataFrame(index=targets), profile, clear=True)
    return [group.assign(gesamt=group.mean(axis=1)) for group in (learned, manual)]


def published_curve_rows(measurement, start, end):
    fields = ('"lower_w","upper_w","ensemble_members"' if measurement == FORECAST_BOUNDS else '"w"')
    return frame(DB, f'SELECT {fields},"scope","model" FROM "{POLICY}"."{measurement}" '
                 f'WHERE {time_filter(start, end)}')


def power_curve(data, measurement, model, field, slots, scopes):
    if field not in data:
        return pd.DataFrame(index=slots, columns=scopes, dtype=float)
    data = data.loc[data["model"].eq(model)]
    if measurement == FORECAST_BOUNDS:
        data = data.loc[data["ensemble_members"].gt(0)]
    return data.pivot(columns="scope", values=field).reindex(index=slots, columns=scopes)


def overview_metrics(curve, step, now, today, tomorrow, end):
    """Reduce forecasts on their published grid, prorating partial intervals."""
    hour = now.tz_convert(TZ)
    hour = hour.floor("h", ambiguous=bool(hour.dst())).tz_convert("UTC")
    one_hour = pd.Timedelta(hours=1)

    def energy(left, right):
        return interval_energy(curve, left, right, step)

    def peak(left, right):
        selected = curve.loc[(curve.index < right) & (curve.index + step > left)]
        result = {}
        for scope, power in selected.items():
            if not power.empty and power.notna().all() and power.max() > 0:
                result[scope] = int(max(power.idxmax(), left).timestamp() * 1000)
        return pd.Series(result, dtype="Int64")

    fields = {
        "today_kwh": energy(today, tomorrow),
        "remaining_today_kwh": energy(now, tomorrow),
        "tomorrow_kwh": energy(tomorrow, end),
        "current_hour_kwh": energy(hour, hour + one_hour),
        "next_hour_kwh": energy(hour + one_hour, hour + 2 * one_hour),
        "peak_today_ms": peak(today, tomorrow),
        "peak_tomorrow_ms": peak(tomorrow, end),
    }
    for label, hours in (("now", 0), ("1h", 1), ("12h", 12), ("24h", 24)):
        target = now + hours * one_hour
        fields[f"power_{label}_w"] = curve.reindex([target], method="pad", tolerance=step -
                                                  pd.Timedelta(nanoseconds=1)).iloc[0]
    return pd.DataFrame(fields, index=curve.columns)


def publish_overview(now):
    today, tomorrow = day_boundaries(now, 0)
    end = day_boundaries(now, 1)[1]
    scopes = [*STRING_IDS, "gesamt"]
    history = {measurement: published_curve_rows(measurement, today.floor("h"), end)
               for measurement in {definition[0] for definition in OVERVIEW_CURVES.values()}}
    points = []
    for kind, (measurement, model, field, _) in OVERVIEW_CURVES.items():
        clear = kind == "klar"
        minutes = FORECAST["clear_step" if clear else "weather_step"]
        step = pd.Timedelta(minutes=minutes)
        additional_days = FORECAST["clear_days" if clear else "weather_days"]
        limit = end if additional_days else tomorrow
        slots = pd.date_range(today if clear else today.floor(step), limit, freq=step, inclusive="left")
        curve = power_curve(history[measurement], measurement, model, field, slots, scopes)
        dark = sun_data(slots + step / 2)["elevation"].lt(-6).to_numpy()
        # A known night is zero, including on an otherwise incomplete day.
        # Keep entirely missing percentile series unavailable.
        available = curve.notna().any()
        curve.loc[dark, available] = curve.loc[dark, available].fillna(0.0)
        metrics = overview_metrics(curve, step, now, today, tomorrow, end)
        for scope, values in metrics.iterrows():
            fields = {"issued_s": int(now.timestamp())}
            fields.update({key: int(value) if key.endswith("_ms") else float(value)
                           for key, value in values.dropna().items()})
            points.append(line(FORECAST_OVERVIEW, {"scope": scope, "model": kind}, fields, now))
    write(points, POLICY)


def daily_curve_points(now, first, new_rows):
    """Integrate the published power curves by local calendar day."""
    minutes = FORECAST["weather_step"]
    start = day_boundaries(now, 0)[0]
    stop = day_boundaries(now, FORECAST["weather_days"])[1]
    step = f"{minutes}min"
    slots = pd.date_range(start.floor(step), stop, freq=step, inclusive="left")
    dark = sun_data(slots + pd.Timedelta(minutes=minutes / 2))["elevation"].lt(-6).to_numpy()
    scopes = [*STRING_IDS, "gesamt"]
    by_measurement = {}
    for row in new_rows:
        by_measurement.setdefault(row.measurement, []).append(
            {**row.fields, **row.tags, "time": row.timestamp})
    for measurement, rows in by_measurement.items():
        data = pd.DataFrame(rows)
        by_measurement[measurement] = data.set_index(pd.to_datetime(data.pop("time"), unit="s", utc=True))
    history = {}
    for measurement, _, _, _ in DAILY_CURVES.values():
        if measurement not in history:
            history[measurement] = pd.concat([published_curve_rows(measurement, slots[0], first),
                                              by_measurement.get(measurement, pd.DataFrame())])
    curves = {}
    gaps = {}
    for kind, (measurement, model, field, _) in DAILY_CURVES.items():
        curve = power_curve(history[measurement], measurement, model, field, slots, scopes)
        curves[kind] = curve
        missing = slots[(slots >= first) & ~dark & curve.isna().any(axis=1).to_numpy()]
        if not missing.empty:
            previous = gaps.get(measurement, missing)
            gaps[measurement] = previous.union(missing)
    retained = {measurement: published_curve_rows(measurement, missing[0], missing[-1] + pd.Timedelta(step))
                for measurement, missing in gaps.items()}
    result = []
    for kind, (measurement, model, field, _) in DAILY_CURVES.items():
        curve = curves[kind]
        if measurement in retained and not retained[measurement].empty:
            saved = retained[measurement].loc[retained[measurement].index >= first]
            curve = curve.combine_first(power_curve(saved, measurement, model, field, slots, scopes))
        curve.loc[dark] = curve.loc[dark].fillna(0.0)
        for offset in range(FORECAST["weather_days"] + 1):
            day, end = day_boundaries(now, offset)
            total = daily_energy(curve, day, end, minutes)
            for scope, value in total.loc[day].items():
                fields = {"issued_s": int(now.timestamp()), "complete": int(pd.notna(value))}
                if pd.notna(value):
                    fields["kwh"] = float(value)
                result.append(line(FORECAST_DAILY_CURVES, {"scope": scope, "model": kind}, fields, day))
    return result


def stale_bound_points(now, horizon, bounds, bands):
    """Invalidate obsolete future bounds, including rows from a longer saved horizon."""
    issued = int(now.timestamp())
    survivors = {(point.timestamp, point.tags["scope"], point.tags["model"])
                 for point in bounds if point.measurement == FORECAST_BOUNDS}
    covered = {}
    for band in forecast_band.active_bands(bands, now).values():
        covered.setdefault(band.model, set()).update(band.lower.index)
    cutoff = day_boundaries(now, 6)[1]
    stale = frame(DB, f'SELECT "weather_model","scope","model" FROM "{POLICY}"."{FORECAST_BOUNDS}" '
                      f'WHERE time > {issued}s AND time < {int(cutoff.timestamp())}s AND "ensemble_members" > 0')
    step = pd.Timedelta(minutes=FORECAST["weather_step"])
    invalid = []
    for stamp, record in stale.iterrows():
        if stamp <= now or record.model not in (WEATHER, WEATHER_LIVE):
            continue
        key = (int(stamp.timestamp()), record.scope, record.model)
        if key in survivors:
            continue
        if stamp < horizon and stamp.floor(step) == stamp and stamp in covered.get(record.weather_model, ()):
            continue
        invalid.append(line(FORECAST_BOUNDS, {"scope": record.scope, "model": record.model},
                            {"issued_s": issued, "ensemble_members": 0}, stamp))
    return invalid


def publish_forecast(now, dwd, latest, profile, full, record_run, record_extended, bands, weather_written):
    weather, baseline, source_issue, weather_id, profile_id = dwd
    issue = now.floor("min")
    step = f'{FORECAST["weather_step"]}min'
    first = issue.floor(step) + pd.Timedelta(step)
    _, weather_end = day_boundaries(now,FORECAST["weather_days"])
    limit = weather_end if full else min(weather_end, issue + pd.Timedelta(minutes=WEATHER_ONLY_MINUTES))
    plot_times = pd.date_range(first,limit,freq=step,inclusive="left")
    leads = forecast_band.SHORT_LEADS if record_run else ()
    if record_extended:
        leads += forecast_band.EXTENDED_LEADS
    lead_times = pd.DatetimeIndex([issue + pd.Timedelta(minutes=lead) for lead in leads], tz="UTC")
    targets = plot_times.union(lead_times)
    if targets.empty:
        return
    predicted = apply_live_power(now, targets, weather, baseline, latest, profile)
    centers = targets.floor("15min") + pd.Timedelta(minutes=7.5)
    source = weather[WEATHER_META].reindex(centers).set_axis(targets).dropna()
    metadata = {stamp:{"weather_model":record.weather_model,"weather_interval_min":int(record.weather_interval_min)}
                for stamp, record in source.iterrows()}
    audit.archive_forecast(now, weather_id, profile_id, predicted, plot_times,lead_times,latest,full)
    published = predicted.reindex(plot_times)
    basis = point_basis(plot_times, profile)
    models = source["weather_model"]
    weather_power = with_total(on_weather_grid(baseline[STRING_IDS], plot_times, weather["weather_model"]))
    live_rows = plot_points(FORECAST_LIVE, published, WEATHER_LIVE, "w", now, metadata=metadata, basis=basis)
    live_delta = published - weather_power
    live_rows.extend(forecast_band.points(weather_power, now, bands or {}, models, live_delta=live_delta))
    live_rows.extend(forecast_band.mean_points(plot_times, now, bands or {}, deterministic=weather_power,
                                              weather_models=models, live_delta=live_delta))
    if full:
        rows = plot_points(FORECAST_POWER, weather_power, WEATHER, "w", now,
                           metadata=metadata, basis=basis)
        rows.extend(forecast_band.points(weather_power, now, bands or {}, models))
        rows.extend(forecast_band.mean_points(plot_times, now, bands or {}, deterministic=weather_power,
                                              weather_models=models))
        for point in stale_bound_points(now, weather_end, live_rows + rows, bands or {}):
            (live_rows if point.tags["model"] == WEATHER_LIVE else rows).append(point)
        publish_weather_changes(rows, now, weather_written)
        write(live_rows, POLICY)
        write(daily_curve_points(now, first, live_rows + rows), POLICY)
    else:
        write(live_rows, POLICY)
    if not leads:
        return
    points = []
    for lead, (target, row) in zip(leads, predicted.reindex(lead_times).iterrows()):
        for scope, value in row.dropna().items():
            tags = {"scope": scope, "model": WEATHER_LIVE, "lead": f"{lead}m"}
            fields = {"w": float(value), "issued_s": int(now.timestamp()),
                      "source_issued_s": int(source_issue.timestamp()), **metadata.get(target,{})}
            points.append(line(FORECAST_LIVE_RUNS, tags, fields, target))
    write(points, POLICY)

def publish_weather_changes(rows, now, written):
    # A provider may return an unchanged prefix from an older run. Preserve its issue time.
    for key in list(written):
        if key[0] <= int(now.timestamp()):
            del written[key]
    updated = {}
    pending = []
    for row in rows:
        key = (row.timestamp, row.measurement, row.tags["scope"])
        values = {name: value for name, value in row.fields.items()
                  if name not in ("issued_s", "ensemble_issued_s")}
        if written.get(key) != values:
            pending.append(row)
            updated[key] = values
    write(sorted(pending, key=lambda row: row.timestamp), POLICY)
    written.update(updated)


def save_actual_day(now):
    start, end = day_boundaries(now, -1)
    index = pd.date_range(start, end, freq="15min", inclusive="left")
    data = actual(start, end, "15m").reindex(index).clip(lower=0)
    dark = sun_data(index + pd.Timedelta(seconds=450))["elevation"].to_numpy() < -6
    data.loc[dark] = data.loc[dark].fillna(0)
    save_daily("ist", with_total(data), start, end, 15)
    daily_errors(start)


def daily_errors(day):
    cutoff = int(day.timestamp())
    data = frame(DB, f"""SELECT "model","kwh" FROM "daily" WHERE "scope"='gesamt' AND time={cutoff}s""")
    if data.empty:
        return
    by_model = data.set_index("model")["kwh"]
    measured = by_model.get("ist")
    if measured is None or pd.isna(measured):
        return
    estimated = by_model.get(REFERENCE_MODEL)
    if estimated is None or pd.isna(estimated):
        return
    error = float(estimated - measured)
    write([line("daily_scores", {"model": REFERENCE_MODEL},
                {"error_kwh": error, "abs_error_kwh": abs(error)}, day)])


def report_mqtt_status(publisher, now, weather, last_published, training_pending, live, failed):
    if not publisher.selected("status"):
        return
    status = "queued" if training_pending else "ready"
    percent = None if training_pending else 100
    try:
        progress = json.loads((STATE / "training-progress.json").read_text(encoding="utf-8"))
        if progress.get("pid") == os.getpid():
            status, percent = progress["status"], progress["percent"]
    except (OSError, ValueError, KeyError):
        pass
    received = weather[2] if weather is not None else None
    if failed:
        forecast_status = "error"
    elif received is not None and now - received > pd.Timedelta(hours=3):
        forecast_status = "stale"
    else:
        forecast_status = "ready" if last_published is not None else "waiting"
    publisher.update_status(forecast_status=forecast_status,
                            forecast_published_at=last_published.isoformat() if last_published is not None else None,
                            weather_received_at=received.isoformat() if received is not None else None,
                            training_status=status, training_percent=percent, live_measurement=live)


@lru_cache(maxsize=4)
def training_day_span(day):
    first, following = (
        pd.Timestamp(date).tz_localize(TZ, ambiguous=True, nonexistent="shift_forward").tz_convert("UTC")
        for date in (day, day + timedelta(days=1)))
    # pvlib determines the calendar day in the location of the input times.
    noon = pd.Timestamp(f"{day} 12:00", tz=TZ)
    sunset = POSITION.get_sun_rise_set_transit(pd.DatetimeIndex([noon]))["sunset"].iloc[0]
    if pd.isna(sunset):
        return following, (first, following)
    sunset = sunset.tz_convert("UTC")
    stop = min(following, sunset.ceil("15min"))
    return sunset + pd.Timedelta(hours=1), (first, stop)


def finished_day(now):
    day = now.tz_convert(TZ).date()
    ready, span = training_day_span(day)
    while now < ready:
        day -= timedelta(days=1)
        ready, span = training_day_span(day)
    return day, span


def run_training(job, span, report_state):
    ready = {}
    reported = {}

    def report(complete):
        nonlocal ready
        ready = complete

    checks = tuple(training_day_span(day)[1] for day in job.days)
    reports = report_state.get("reports", {})
    directory = clear_report_directory(CFG)
    revision = report_state.get("id")

    def publish(profile):
        with locked_report_state(directory):
            if revision != read_report_state(directory).get("id"):
                return False
            atomic_json(PROFILE, profile)
        return True

    result = train(job.force, day=span, checks=checks, report=report, reports=reports,
                   report_outcome=reported.update, publish=publish)
    if revision != read_report_state(directory).get("id"):
        logging.info("Schönwettermeldung geändert · Trainingslauf wird mit der neuen Auswahl wiederholt")
        return None, {}, None
    clear_result = None
    if revision:
        fitted = result.get("clear_reports", {}) == reports
        recent = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=9)
        report_ready = fitted and all(reported.get(day, (False, 0))[0] for day, through in reports.items()
                                      if pd.Timestamp(through) > recent)
        applied = result.get("clear_report_quarters", {})
        counts = {day:applied.get(day, 0) for day in reports if fitted and (report_ready or day in applied)}
        clear_result = (revision, report_ready, counts)
    return result, {day: ready.get(day, (False, None)) for day in job.days}, clear_result


def save_training_state(path, payload):
    try:
        atomic_json(path, payload)
    except OSError:
        logging.exception("Trainingsstatus konnte nicht gespeichert werden · %s", path.name)
        return False
    return True


def supervise(publisher=None):
    local_audit = None
    if os.getenv("PV_LOCAL_AUDIT"):
        from importlib import import_module
        local_audit = import_module(os.environ["PV_LOCAL_AUDIT"]).configure(audit)
    audit.initialize()
    profile = stored_profile()
    needs_training = profile_needs_training(profile, CFG)
    if not profile:
        profile = empty_profile()
    profile.update(shade_overrides=SETTINGS["shade_overrides"], shade_periods=SETTINGS["shade_periods"])
    archive_scores(profile)
    tasks, next_check = {}, {}
    weather, last_issue = None, None
    last_extended_issue = None
    last_overview = None
    last_published = None
    weather_written = {}
    bands = {}
    needs_full_publish = False
    last_had_live_sample = None
    last_clear = None
    climate_revision = 0
    scored_minutes = set()
    schedule_path = STATE / "training-schedule.json"
    schedule = TrainingSchedule(TZ, read_training_schedule(schedule_path), basis=training_source_signatures(CFG))
    running_training = None
    queue_slot = None
    with ThreadPoolExecutor(max_workers=6) as executor:
        while not STOP.is_set():
            now, clock = pd.Timestamp.now(tz="UTC"), time.monotonic()
            local_now = now.tz_convert(TZ)
            methods = {"dwd": (60, refresh_dwd, (profile,)),
                       "satellite": (5 * 60, check_satellite, ()),
                       "satellite_radiation": (10 * 60, audit.audit_satellite_radiation, (now,)),
                       "station_weather": (15 * 60, audit.audit_station, (now,)),
                       "archive_maintenance": (24 * 60 * 60, audit.prune, (now,)),
                       "climate_reference": (6 * 60 * 60, refresh_climate, (CFG,))}
            if SETTINGS["export"]["mode"] == "custom":
                methods["influx_custom_export"] = (15, flush_custom_export, ())
            if FORECAST.get("weather_benchmark"):
                methods["weather_benchmark"] = (60, weather_benchmark.refresh, (profile,))
            if weather is not None:
                methods["weather_ensemble"] = (60, forecast_band.refresh, (now, profile, weather[0]))
            if MEASURED:
                methods.update(sma=(5 * 60, audit.audit_sma, (now,)),
                               sma_complete_day=(60 * 60, audit.reconcile_sma, (now,)),
                               tageswerte=(60 * 60, save_actual_day, (now,)))
            if last_clear != (local_now.date(), profile["published"], climate_revision):
                methods["clear"] = (20 * 60, publish_clear, (now, profile, climate_revision))
            if CFG["forecast_weather_grid"] != {key:CFG[key] for key in ("latitude","longitude","elevation_m")}:
                methods["dwd_comparison"] = (60, refresh_dwd, (profile, True))
            if local_audit:
                methods.update(local_audit(now))
            for name in list(tasks):
                if not tasks[name].done():
                    continue
                training_complete, trained_at = False, None
                clear_report_result = None
                try:
                    result = tasks[name].result()
                    if name == "dwd" and result is not None:
                        weather = result
                        needs_full_publish = True
                    elif name == "weather_ensemble" and any(bands.get(key) is not value for key, value in result.items()):
                        bands.update(result)
                        needs_full_publish = True
                    elif name == "clear":
                        last_clear = result
                        next_check["clear"] = clock
                    elif name == "climate_reference" and result:
                        climate_revision += 1
                        for output in ("clear", "dwd", "dwd_comparison", "weather_ensemble"):
                            next_check[output] = clock
                    elif name == "training":
                        result, training_complete, clear_report_result = result
                        if (result and (result["strings"] or "clear_reports" in result)
                                and result["published"] != profile["published"]):
                            profile = {**result, "shade_overrides": SETTINGS["shade_overrides"],
                                       "shade_periods": SETTINGS["shade_periods"]}
                            trained_at = profile["published"]
                            needs_training = profile_needs_training(profile, CFG)
                            archive_scores(profile)
                            next_check["dwd"] = clock
                            next_check["weather_ensemble"] = clock
                except Exception as error:
                    if name == "dwd" and isinstance(error, WeatherUnavailable):
                        weather = None
                        APPLIED_WEATHER.pop("dwd", None)
                    logging.exception("Aktualisierung %s fehlgeschlagen", name)
                    try:
                        audit.problem(name, error, now)
                    except Exception:
                        logging.exception("Archivstatus konnte nicht gespeichert werden")
                finally:
                    if name == "training":
                        snapshot = schedule.finished(running_training, now, complete=training_complete,
                                                     trained_at=trained_at, clear_report_result=clear_report_result)
                        save_training_state(schedule_path, snapshot)
                        if running_training.request_id is not None:
                            save_training_state(STATE / "training-result.json", {"id": running_training.request_id})
                        running_training = None
                    del tasks[name]
            if MEASURED and running_training is None and clock >= next_check.get("training_state", 0):
                try:
                    clear_report = read_report_state(clear_report_directory(CFG))
                except (OSError, ValueError) as error:
                    logging.warning("Schattentraining wartet auf lesbare Schönwettermeldungen · %s", error)
                    next_check["training_state"] = clock + 300
                else:
                    day, span = finished_day(now)
                    previous_deferred = schedule.deferred_report
                    queued = schedule.due(now, needs_training=needs_training, request_id=pending_training(STATE),
                                          completed_day=day, clear_report=clear_report,
                                          model_reports=profile.get("clear_reports"))
                    if queued is not None:
                        if save_training_state(schedule_path, schedule.started(queued, now)):
                            running_training = queued
                            tasks["training"] = executor.submit(log_operation, "training", run_training, queued, span,
                                                                clear_report)
                    elif queue_slot != day or schedule.deferred_report != previous_deferred:
                        save_training_state(schedule_path, schedule.snapshot())
                    queue_slot = day
            for name, (interval, job, args) in methods.items():
                if name not in tasks and clock >= next_check.get(name, 0):
                    tasks[name] = executor.submit(log_operation, name, job, *args)
                    next_check[name] = clock + interval
            try:
                try:
                    observed = recent_actual(now)
                except (OSError, ValueError) as error:
                    audit.problem("sma", error, now)
                    EVENTS.warning("PV-Messwerte nicht verfügbar · %s", error, extra={"operation":"read_pv"})
                    observed = pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"))
                fresh = observed.loc[observed.index > now - pd.Timedelta(minutes=4)]
                scored_minutes.intersection_update(observed.index)
                pending = observed.loc[~observed.index.isin(scored_minutes)]
                if not pending.empty:
                    write(plot_points("actual", pending, "ist", "w"), POLICY)
                    sunlit = sun_data(pending.index)
                    for target, row in pending.loc[sunlit["elevation"] > 5].iterrows():
                        save_scores(row, target)
                    scored_minutes.update(pending.index)
            except Exception:
                logging.exception("PV-Messwerte konnten nicht verarbeitet werden")
                fresh = pd.DataFrame()
            failed = False
            try:
                minute = now.floor("min")
                has_live_sample = not fresh.empty
                record_run = has_live_sample and last_issue != minute and fresh.index[-1] == minute - pd.Timedelta(minutes=1)
                weather_slot = now.floor(f'{FORECAST["weather_step"]}min')
                record_extended = last_extended_issue != weather_slot
                active_bands = forecast_band.active_bands(bands, now)
                if active_bands.keys() != bands.keys():
                    bands = active_bands
                    needs_full_publish = True
                if (weather is not None and now < weather[0].index.max() + pd.Timedelta(minutes=7.5)
                        and (needs_full_publish or record_run or record_extended or has_live_sample != last_had_live_sample)):
                    log_operation("publish_forecast", publish_forecast, now, weather, fresh, profile,
                                  needs_full_publish, record_run, record_extended, bands, weather_written)
                    last_published = now
                    if record_extended:
                        last_extended_issue = weather_slot
                    needs_full_publish = False
                    last_had_live_sample = has_live_sample
                    if record_run:
                        last_issue = minute
                if last_overview != minute and (weather is not None or last_clear is not None):
                    log_operation("forecast_overview", publish_overview, now)
                    last_overview = minute
            except Exception as error:
                failed = True
                logging.exception("SMA-Kurzfristprognose fehlgeschlagen")
                try:
                    audit.problem("forecast", error, now)
                except Exception:
                    logging.exception("Archivstatus konnte nicht gespeichert werden")
            if publisher is not None:
                report_mqtt_status(publisher, now, weather, last_published, running_training is not None or
                                   (needs_training and bool(MEASURED)), not fresh.empty, failed)
            atomic_json(STATE / "forecast-status.json", {"pid": os.getpid(), "heartbeat": time.time(),
                        "last_forecast": last_published.timestamp() if last_published is not None else None,
                        "weather_through": (weather[0].index.max() + pd.Timedelta(minutes=7.5)).timestamp()
                        if weather is not None else None})
            STOP.wait(12)
        if publisher is not None:
            publisher.close()
        EVENTS.info("Prognosedienst wird beendet", extra={"operation":"service"})


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    import data_sources
    signal.signal(signal.SIGTERM, lambda *_: STOP.set())
    signal.signal(signal.SIGINT, lambda *_: STOP.set())
    try:
        configure_debug(ROOT / "debug-log.sqlite3", credentials(SETTINGS), identifiers=private_identifiers(SETTINGS))
    except (OSError, sqlite3.Error):
        logging.exception("Debug-Protokoll konnte nicht geöffnet werden")
    EVENTS.info("Prognosedienst bereit", extra={"operation":"service"})
    mqtt_settings = SETTINGS["mqtt"]
    publisher = None
    if mqtt_settings["enabled"]:
        from mqtt_output import MqttOutput
        publisher = MqttOutput(mqtt_settings, STRINGS, TZ)
        publisher.start(read=lambda statement:data_sources.query(DB, statement),
                        weather_days=FORECAST["weather_days"], clear_days=FORECAST["clear_days"])
        data_sources.MQTT_OUTPUT = publisher
    try:
        supervise(publisher)
    except Exception:
        EVENTS.exception("Prognosedienst unerwartet beendet", extra={"operation":"service"})
        raise
    finally:
        if publisher is not None and not publisher.closed.is_set():
            publisher.close()
        EVENTS.info("Prognosedienst beendet", extra={"operation":"service"})
