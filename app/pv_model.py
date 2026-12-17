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


"""Learn per-string clear-sky power from archived SMA measurements."""
import logging
import os
from pathlib import Path
import pickle
import tempfile
import time

import numpy as np
import pandas as pd
import pvlib
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import grey_closing, grey_opening, maximum_filter1d, median_filter
from scipy.optimize import isotonic_regression
from scipy.signal import find_peaks

from beam_shade import (calibrated_diffuse, calibrated_gain, calibration_samples, confirmed_transmission,
                        diffuse_calibration_samples, diffuse_intervals, matched_minutes, roof_separation,
                        stable_intervals, transmission_samples)
from clear_report_projection import REPORT_INFLUENCE_DAYS, report_adjustment, report_taper, stable_power_minutes
from clear_reports import load_reports
from climate_reference import local_weather
from data_sources import (CFG, MEASURED, SETTINGS, STATE, STRINGS, TZ, actual, atomic_json,
                          recent_training_weather, training_inputs)
from shade_profile import TWILIGHT_EDGES, calendar_days as profile_days, solar_minutes as profile_minutes, model_entries, power_curves
from shade_settings import (PROFILE_VERSION, PROFILE_VERSION_FIELDS, clear_report_directory,
                            compatible_training_entries, manual_shade_signature,
                            profile_needs_training, profile_version_matches, read_profile,
                            shade_profile_path, training_signature, training_source_signatures)
from solar_training_windows import MEASURED_SUN_MIN_ELEVATION, covered_spans, direct_exposure, sunny_intervals
from start_profile import physical_components, support_grid, thermal_factor
from manual_shade import align_archive, encode_anchors, fitting_weather, thermal_certainty
from terrain_horizon import direct_visibility, normalise_horizon
from training_quality import inspect_history
import station_weather

PROFILE = Path(os.environ.get("PV_PROFILE", shade_profile_path(STATE, CFG)))
STRING_IDS = [string["id"] for string in STRINGS]
POSITION = pvlib.location.Location(CFG["latitude"], CFG["longitude"], tz="UTC",
                                  altitude=CFG["elevation_m"])
CALENDAR_DAYS = 366
MINUTES = 1440
HALF_QUARTER = pd.Timedelta(minutes=7.5)
HALF_MINUTE = pd.Timedelta(seconds=30)


def sun_data(times):
    return POSITION.get_solarposition(times)


def on_index(frame, times):
    joined = frame.reindex(frame.index.union(times)).sort_index()
    return joined.interpolate(method="time", limit_area="inside").reindex(times)


def on_weather_grid(frame, times, models=None):
    """Sample each quarter-hour without mixing models or bridging missing quarters."""
    quarter = 2 * HALF_QUARTER
    center = times.floor("15min") + HALF_QUARTER
    left = (times - HALF_QUARTER).floor("15min") + HALF_QUARTER
    right = left + quarter
    current = frame.reindex(center).set_axis(times)
    before = frame.reindex(left).set_axis(times)
    after = frame.reindex(right).set_axis(times)
    weight = (times - left) / quarter
    interpolated = before + (after - before).mul(weight, axis=0)
    if models is not None:
        same_model = models.reindex(left).set_axis(times).eq(models.reindex(right).set_axis(times))
        interpolated = interpolated.where(same_model, axis=0)
    return interpolated.fillna(current).where(current.notna())


def calendar_days(index):
    return profile_days(index, TZ)


def solar_minutes(sun):
    return profile_minutes(sun, POSITION.longitude)


def quality(rows, spec):
    ident = spec["id"]
    valid = rows[ident].between(0, 1_000_000) & (rows[f"count_{ident}"] >= 6)
    if "inverter_limit_w" in spec:
        main = f"ac_{ident}"
        legacy = f"ac_{spec['db']}"
        power = rows[main] if main in rows else rows[legacy]
        if main in rows and legacy in rows:
            power = power.combine_first(rows[legacy])
        valid &= power.abs() < spec["inverter_limit_w"] * .975
    return valid


def local_reference(rows, sun, valid):
    """Estimate attainable power for a nearby day and the same solar time."""
    day = calendar_days(rows.index)
    slot = (solar_minutes(sun) // 15).astype(int)
    shape = (CALENDAR_DAYS, MINUTES // 15, len(STRING_IDS))
    reference = np.full(shape, np.nan)
    trusted = rows[STRING_IDS].where(valid)
    for date in range(CALENDAR_DAYS):
        distance = np.abs(day - date)
        near = np.minimum(distance, CALENDAR_DAYS - distance) <= 15
        reference[date] = (trusted.loc[near].groupby(slot[near]).quantile(.88)
                           .reindex(range(MINUTES // 15)).to_numpy())
    return pd.DataFrame(reference[day, slot], index=rows.index, columns=STRING_IDS)


def apply_observations(weather, observations, sun):
    if observations is None or observations.empty:
        return weather
    measured = station_weather.aligned(observations, sun.index)
    combined = weather.copy()
    for key in ("temp", "wind"):
        combined[key] = measured[key].combine_first(weather[key])
    direct = measured.ghi.sub(measured.dhi).clip(lower=0)
    zenith = np.cos(np.radians(sun["apparent_zenith"])).where(sun.elevation.ge(MEASURED_SUN_MIN_ELEVATION))
    measured["dni"] = direct.div(zenith).clip(upper=1250)
    paired = measured[["ghi","dni","dhi"]].notna().all(axis=1)
    combined.loc[paired, ["ghi","dni","dhi"]] = measured.loc[paired, ["ghi","dni","dhi"]]
    return combined.assign(station_ghi=measured.ghi, station_radiation=paired)


def normalized_power(values, sun, weather):
    result = values.copy()
    for spec in MEASURED:
        scope = spec["id"]
        factor = thermal_factor(sun, spec["geometry"], weather, weather.temp, weather.wind.clip(lower=0))
        result[scope] = values[scope].div(factor.where(factor.between(.65, 1.4)))
    return result


def independent_witnesses(available, pairs):
    witnesses = pd.DataFrame(False, index=available.index, columns=available.columns)
    for first, second in pairs:
        witnesses[first] |= available[second]
        witnesses[second] |= available[first]
    return witnesses


def training_windows(rows, weather_hourly, observations=None):
    sun = sun_data(rows.index)
    valid = pd.DataFrame({spec["id"]:quality(rows,spec) for spec in STRINGS})
    daylight = sun.elevation.ge(MEASURED_SUN_MIN_ELEVATION)
    local_days = rows.index.tz_convert(TZ).normalize()

    def sustained(windows):
        return windows.groupby(local_days).transform(
            lambda values: values.rolling(5, center=True, min_periods=3).sum().ge(3))

    snow_free = True
    normalized = rows
    if weather_hourly is not None:
        snow_free = on_index(weather_hourly[["snow"]], rows.index)["snow"].fillna(1) <= 0.01
        weather = on_index(weather_hourly, rows.index)
        weather = apply_observations(weather, observations, sun)
        if {"ghi","dni","dhi","temp","wind"} <= set(weather):
            normalized = normalized_power(rows, sun, weather)
    reference = local_reference(normalized, sun, valid.mul(snow_free & daylight, axis=0))
    ratio = normalized[STRING_IDS].div(reference.where(reference.ge(reference.quantile(.95).mul(.12).clip(lower=25)))).where(valid)
    strong = ratio.ge(.86)
    roofs = {spec["id"]:spec["geometry"] for spec in MEASURED}
    horizon = CFG.get("terrain_horizon")
    pairs = roof_separation(roofs)
    if pairs:
        # Co-oriented strings share weather and do not provide two votes.
        illuminated = direct_exposure(sun, POSITION, roofs, terrain_horizon=horizon)
        illuminated = illuminated.reindex(columns=strong.columns, fill_value=False)
        strong_sun = strong & illuminated
        independent = (strong_sun & independent_witnesses(strong_sun, pairs)).any(axis=1)
    else:
        independent = pd.Series(False, index=rows.index)
    any_strong = strong.any(axis=1)
    very_strong = ratio.ge(.92).any(axis=1)
    # A coarse interval can support consistent PV readings, but it cannot
    # establish an individual shade edge or enter the fine beam fit.
    coarse = sunny_intervals(observations, POSITION, minimum_minutes=16, maximum_minutes=30)
    coarse_support = direct_exposure(sun, POSITION, roofs, coarse, span=2 * HALF_QUARTER,
                                     terrain_horizon=horizon).reindex(columns=valid.columns, fill_value=False)
    coarse_support &= ratio.ge(.92) & valid
    if weather_hourly is None:
        bright = daylight & (independent | very_strong)
        if observations is not None and not observations.empty:
            local = station_weather.aligned(observations, rows.index)
            ideal = POSITION.get_clearsky(rows.index, solar_position=sun)["ghi"].where(lambda ghi: ghi >= 110)
            relative = local.ghi.div(ideal)
            diffuse = local.dhi.div(local.ghi.where(local.ghi > 0))
            clear = relative.between(.76, 1.22) & (diffuse.le(.42) | (diffuse.isna() & independent))
            overcast = relative.lt(.60) | diffuse.ge(.80)
            bright = daylight & ~overcast & (bright | (clear & any_strong))
        selected = valid.mul(bright & sustained(bright), axis=0)
        candidates = valid.mul(bright, axis=0)
        coarse_confirmed = coarse_support & coarse_support.apply(sustained)
        return selected | coarse_confirmed, candidates | coarse_confirmed

    # Refuse isolated power spikes. Regional weather corroborates the local
    # measurement where a single favorably oriented roof receives direct sun.
    ideal_ghi = POSITION.get_clearsky(rows.index, solar_position=sun)["ghi"]
    diffuse_fraction = weather["dhi"].div(weather["ghi"].where(weather["ghi"] > 0))
    weather_clear = (weather["ghi"].div(ideal_ghi.where(ideal_ghi >= 110)).between(.76, 1.24)
                     & (weather["cloud_cover"] <= 35) & (diffuse_fraction <= .49))
    opaque_sky = (weather["cloud_cover"] >= 80) & (
        (diffuse_fraction >= .45) | (weather["ghi"] < ideal_ghi * .70))
    confirmed_station = weather.get("station_radiation", pd.Series(False, index=rows.index))
    station_ghi = weather.get("station_ghi", pd.Series(np.nan, index=rows.index))
    satellite = confirmed_station & (observations is not None and "duration" in observations)
    opaque_sky = opaque_sky.where(~satellite, (station_ghi < ideal_ghi*.60) | diffuse_fraction.ge(.78))
    station_clear = (station_ghi.div(ideal_ghi.where(ideal_ghi >= 110)).between(.76, 1.22)
                     & ((confirmed_station & diffuse_fraction.le(.42)) | (~confirmed_station & independent)))
    # Regional models can miss local clear windows. Check nearby measurements as additional evidence.
    supported = (snow_free & daylight & ((independent & (~opaque_sky | station_clear))
                 | (very_strong & (weather_clear | station_clear) & (~opaque_sky | station_clear))))
    good = sustained(supported)
    # For filling gaps, also consider shorter sunny periods for which the
    # five-quarter support test did not pass. Actual minutes are checked below.
    candidate_weather = weather_clear | station_clear | (independent & (satellite | (weather["cloud_cover"] < 65)))
    candidates = snow_free & daylight & (~opaque_sky | station_clear) & candidate_weather
    coarse_support = coarse_support.mul(snow_free, axis=0)
    coarse_confirmed = coarse_support & coarse_support.apply(sustained)
    selected = valid.mul(supported & good, axis=0)
    return selected | coarse_confirmed, valid.mul(candidates, axis=0) | coarse_confirmed


def one_solar_view(roofs):
    """Treat co-oriented module planes as one view of the sun."""
    return not roof_separation(roofs)


def measure_training_quality(rows):
    if rows.empty:
        return inspect_history(rows, MEASURED, TZ)
    # Compare against an open horizon and a common cell temperature. The
    # allowance in the quality filter covers rough roof settings and cold weather.
    roofs = {spec["id"]: {**spec["geometry"], "temperature_coefficient_pct": 0.}
             for spec in MEASURED}
    beam, diffuse = physical_components(sun_data(rows.index), POSITION, roofs, clip_inverter=False)
    return inspect_history(rows, MEASURED, TZ, clear_power=beam + diffuse)


def training_selection(rows, weather_hourly, observations, *, history=None):
    history = history or measure_training_quality(rows)
    rows = history.quarters(rows)
    selected, candidates = training_windows(rows, weather_hourly, observations)
    valid = pd.DataFrame({spec["id"]:quality(rows,spec) for spec in STRINGS})
    if weather_hourly is not None:
        snow_free = on_index(weather_hourly[["snow"]], rows.index)["snow"].fillna(1) <= 0.01
        valid = valid.mul(snow_free, axis=0)
    trustworthy = sunny_intervals(observations, POSITION)
    roofs = {spec["id"]:spec["geometry"] for spec in MEASURED}
    if roofs and not trustworthy.empty:
        # A local radiation measurement is a separate witness, regardless of
        # how many roofs face the sun. Minute-level cloud checks still apply.
        exposed = direct_exposure(sun_data(rows.index), POSITION, roofs, trustworthy, span=2 * HALF_QUARTER,
                                  terrain_horizon=CFG.get("terrain_horizon"))
        confirmed = valid & exposed.reindex(columns=valid.columns, fill_value=False)
        selected |= confirmed
        candidates |= confirmed
    return rows, history, selected, candidates, valid, trustworthy


def recent_training_selection(rows, history, observations, thermal, trustworthy):
    """Only independent, measured sunlight can admit a window newer than ERA5."""
    rows = history.quarters(rows)
    roofs = {spec["id"]:spec["geometry"] for spec in MEASURED}
    valid = pd.DataFrame({spec["id"]:quality(rows, spec) for spec in STRINGS}, index=rows.index)
    ambient = thermal.reindex(rows.index.floor("h")).set_axis(rows.index)
    measured = station_weather.aligned(observations, rows.index) if observations is not None else pd.DataFrame(index=rows.index)
    usable = ambient["temp"].combine_first(measured.get("temp", ambient["temp"])).notna()
    usable &= ambient["wind"].combine_first(measured.get("wind", ambient["wind"])).notna()
    usable &= ambient.snow.le(.01)
    exposed = direct_exposure(sun_data(rows.index), POSITION, roofs, trustworthy, span=2 * HALF_QUARTER,
                              terrain_horizon=CFG.get("terrain_horizon"))
    return (valid & exposed.reindex(columns=valid.columns, fill_value=False)).mul(usable, axis=0)


def clear_report_spans(reports, now):
    """Resolve local reports to whole elapsed UTC measurement quarters."""
    starts = pd.Timestamp(CFG["train_from"], tz="UTC")
    spans = {}
    for day, through in reports.items():
        try:
            local = pd.Timestamp(day)
            end = pd.Timestamp(through).tz_convert("UTC")
            first, following = (
                date.tz_localize(TZ, ambiguous=True, nonexistent="shift_forward").tz_convert("UTC")
                for date in (local, local + pd.Timedelta(days=1)))
        except (ValueError, TypeError):
            continue
        first = max(starts, first.ceil("15min"))
        end = min(end, following, now).floor("15min")
        if first < end:
            spans[day] = (first, end)
    return spans


def reported_training_selection(rows, history, spans, weather_hourly=None, thermal=None, *, measured_sun=None):
    """Admit user-confirmed quarters that still satisfy PV and terrain checks."""
    accepted = []
    for first, stop in spans.values():
        section = rows.loc[(rows.index >= first + HALF_QUARTER) & (rows.index + HALF_QUARTER <= stop)]
        if section.empty:
            continue
        section = history.quarters(section)
        roofs = {spec["id"]:spec["geometry"] for spec in MEASURED}
        sun = sun_data(section.index)
        horizon = CFG.get("terrain_horizon")
        exposed = direct_exposure(sun, POSITION, roofs, terrain_horizon=horizon)
        if measured_sun is not None:
            exposed |= direct_exposure(sun, POSITION, roofs, measured_sun, span=2 * HALF_QUARTER,
                                       terrain_horizon=horizon)
        valid = pd.DataFrame({spec["id"]:quality(section, spec) & section[spec["id"]].gt(0)
                              for spec in MEASURED}, index=section.index)
        if weather_hourly is not None and not weather_hourly.empty:
            valid = valid.mul(~on_index(weather_hourly[["snow"]], section.index).snow.gt(.01), axis=0)
        if thermal is not None:
            snow = thermal.snow.reindex(section.index.floor("h")).set_axis(section.index)
            valid = valid.mul(~snow.gt(.01), axis=0)
        accepted.append((valid & exposed).reindex(columns=STRING_IDS, fill_value=False))
    return (pd.concat(accepted).sort_index() if accepted else
            pd.DataFrame(False, index=rows.index[:0], columns=STRING_IDS))


def recent_day_ready(first, stop, actuals, observations, thermal=None, *, use_observations=True):
    """Tell a delayed data delivery apart from a complete, cloudy day."""
    times = pd.date_range(first.ceil("15min") + HALF_QUARTER, stop, freq="15min", inclusive="left")
    if times.empty:
        return True
    sun = sun_data(times)
    daylight = sun.elevation.ge(MEASURED_SUN_MIN_ELEVATION)
    if horizon := CFG.get("terrain_horizon"):
        daylight &= direct_visibility(sun, horizon)
    times = times[daylight]
    if times.empty:
        return True
    counts = [f"count_{spec['id']}" for spec in MEASURED]
    if not actuals.reindex(index=times, columns=counts).ge(6).all(axis=None):
        return False
    if not use_observations:
        return True
    if observations is None or observations.empty:
        return False
    observed = observations.dropna(subset=["ghi", "dhi"]).sort_index()
    if "duration" not in observed:
        # A station typically reports a fixed mean interval. Derive its
        # cadence from adjacent radiation readings, excluding overnight gaps.
        steps = observed.index.to_series().diff().dt.total_seconds().div(60)
        cadence = steps.loc[steps.between(1, 60)].mode()
        if cadence.empty:
            return False
        observed = observed.assign(duration=cadence.iloc[0])
    observed = observed.loc[observed.duration.between(1, 60)]
    if not covered_spans(times, observed, 2 * HALF_QUARTER).all():
        return False
    return thermal is None or thermal.reindex(times.floor("h")).notna().all(axis=None)


def sunny_windows(rows, weather_hourly):
    confirmed, _ = training_windows(rows, weather_hourly)
    return confirmed


def month_windows(start, end):
    windows = []
    left = start
    while left < end:
        right = min(left + pd.offsets.MonthBegin(1), end)
        windows.append((left,right))
        left = right
    return windows


def minute_measurements(start, end, progress=lambda *_: None, *, refresh_pv=False, stage_progress=None):
    """Refresh historical PV readings for a manual training request."""
    cache = STATE / "training-minutes"
    cache.mkdir(exist_ok=True)
    windows = month_windows(start, end)

    def load(window):
        first, stop = window
        complete = first.day == 1 and stop == first + pd.offsets.MonthBegin(1)
        path = cache / f"sma-{first:%Y%m}.pkl"
        if complete and path.exists() and not refresh_pv:
            return pd.read_pickle(path)
        data = actual(first, stop, "1m")
        if complete and data.empty and refresh_pv:
            path.unlink(missing_ok=True)
        if complete and not data.empty:
            with tempfile.NamedTemporaryFile(dir=cache, prefix=path.stem, suffix=".tmp", delete=False) as tmp:
                staged = Path(tmp.name)
            try:
                data.to_pickle(staged)
                staged.replace(path)
            finally:
                staged.unlink(missing_ok=True)
        return data

    for number, window in enumerate(windows, 1):
        message = f"Minutenmessungen auswerten · Monat {number} von {len(windows)}"
        if stage_progress:
            stage_progress("pv_minutes", 50 * (number-1) // len(windows), message)
        else:
            progress(32 + int(52 * (number-1) / len(windows)), message)
        yield load(window)


def newer_shade_slots(nearby, centers, floor):
    """Find persistent changes backed by distinct sunny days in the latest season."""
    measured = nearby.loc[nearby.fine_minutes.ge(3)]
    latest = measured.season.max()
    recent = measured.loc[measured.season.eq(latest)]
    # Older, coarser irradiance can corroborate the previous level. Only
    # fine evidence can set the new shape and the position of its edges.
    older = nearby.loc[nearby.season.lt(latest)]
    if recent.date.nunique() < 4 or older.date.nunique() < 4:
        return []

    def consensus(rows):
        group = rows.groupby("slot")
        center = group.watts.transform("median")
        agreeing = rows.loc[rows.watts.sub(center).abs().le(np.maximum(floor, center*.15))]
        agreeing = agreeing.groupby("slot")
        summary = agreeing.agg(watts=("watts", "median"), exposure=("exposure", "median"),
                               count=("date", "nunique"), before=("distance", "min"), after=("distance", "max"))
        supported = summary["count"].ge(4) & summary["count"].ge(group.size().mul(.75))
        return summary.loc[supported]

    current = consensus(recent)
    previous = consensus(older).reindex(current.index)
    bracketed = current.before.lt(0) & current.after.gt(0)
    difference = current.watts - previous.watts
    exposure_change = current.exposure - previous.exposure
    change_floor = np.maximum(2*floor, np.maximum(current.watts, previous.watts)*.18)
    slots = np.arange(len(centers))
    evolved = np.zeros(len(slots), dtype=bool)
    for sign, shaded in ((-1, current), (1, previous)):
        confirmed = (bracketed & difference.mul(sign).gt(change_floor)
                     & exposure_change.mul(sign).ge(.15) & shaded.exposure.lt(.78))
        evolved |= _sustained_bins(confirmed.reindex(slots, fill_value=False).to_numpy(), 4)
    return slots[evolved]


def reconcile_observations(curve, samples, kwp, reported):
    """Keep long discrepancies from surviving corroborated, irradiance-matched readings."""
    if samples.empty:
        return curve
    points = samples.assign(slot=samples.minute // 5, fine_minute=samples.minute.where(samples.fine))
    daily = points.groupby(["calendar_day", "date", "slot"]).agg(
        watts=("watts", "median"), count=("minute", "nunique"), fine=("fine", "max"),
        fine_minutes=("fine_minute", "nunique"),
        exposure=("exposure", "median")).reset_index()
    daily = daily.loc[daily["count"].ge(3)].copy()
    daily["year"] = pd.to_datetime(daily.date).dt.year
    result = curve.copy()
    centers = np.arange(MINUTES // 5) * 5 + 2
    minutes = np.arange(MINUTES)
    frozen = set(reported.index.get_level_values(0)) if not reported.empty else set()
    floor = max(10., kwp * 5)
    for day in range(CALENDAR_DAYS):
        distance = (daily.calendar_day - day + CALENDAR_DAYS // 2) % CALENDAR_DAYS - CALENDAR_DAYS // 2
        nearby = daily.loc[distance.abs().le(7)].copy()
        if nearby.empty:
            continue
        nearby["distance"] = distance.loc[nearby.index]
        # December and January readings can belong to the same seasonal window.
        nearby["season"] = nearby.year - (day + nearby.distance) // CALENDAR_DAYS
        latest = nearby.season.max()
        latest_slots = newer_shade_slots(nearby, centers, floor)
        if len(latest_slots):
            fine_days = nearby.fine_minutes.ge(3)
            newest_fine = fine_days & nearby.season.eq(nearby.loc[fine_days, "season"].max())
            nearby = nearby.loc[~nearby.slot.isin(latest_slots) | newest_fine]
        recent = nearby.loc[nearby.season.ge(latest - 1) & nearby.fine]
        older = nearby.loc[nearby.season.lt(latest - 1) & nearby.fine]
        if not recent.empty and not older.empty:
            recent_group = recent.groupby("slot")
            recent_center = recent_group.watts.median()
            old_center = older.groupby("slot").watts.median()
            changed = recent_center.sub(old_center).abs().gt(recent_center.mul(.23).clip(lower=2*floor))
            changed &= recent_group.season.nunique().ge(2) & recent_group.size().ge(4)
            changed &= older.groupby("slot").size().ge(4)
            latest_center = recent.loc[recent.season.eq(latest)].groupby("slot").watts.median()
            previous_center = recent.loc[recent.season.eq(latest - 1)].groupby("slot").watts.median()
            changed &= latest_center.sub(previous_center).abs().le(recent_center.mul(.18).clip(lower=floor))
            changed_slots = changed.index[changed.fillna(False)]
            nearby = nearby.loc[~nearby.slot.isin(changed_slots) | nearby.season.ge(latest - 1)]

        grouped = nearby.groupby("slot").watts
        counts = grouped.size()
        median = grouped.median()
        near_center = median.reindex(nearby.slot).to_numpy()
        # Find a majority before measuring spread. Extreme values may be real
        # but should not cancel repeatable evidence or become new shade edges.
        agree = nearby.watts.sub(near_center).abs().le(np.maximum(floor, near_center * .20))
        accepted = nearby.loc[agree]
        if accepted.empty:
            continue
        observed = accepted.groupby("slot")
        observed_count = observed.size()
        fine_count = observed.fine.sum()
        years = observed.season.nunique()
        absolute_day = observed.distance.agg(["min", "max"])
        bracketed = absolute_day["min"].lt(0) & absolute_day["max"].gt(0)
        exact = accepted.loc[accepted.distance.eq(0)].groupby("slot").size()
        has_day = bracketed | exact.reindex(bracketed.index, fill_value=0).ge(2)
        supported = observed_count.ge(4) & observed_count.ge(counts.reindex(observed_count.index)*.60)
        fine = supported & fine_count.ge(3) & has_day
        coarse = supported & fine_count.ge(2) & has_day
        slots = range(len(centers))
        target = observed.watts.median().reindex(slots).to_numpy()
        exposure = observed.exposure.median().reindex(slots).to_numpy()
        lower = observed.watts.quantile(.35).reindex(slots).to_numpy() - np.maximum(floor, target*.06)
        upper = observed.watts.quantile(.65).reindex(slots).to_numpy() + np.maximum(floor, target*.08)
        current = curve[day, centers]
        diff = np.clip(current, lower, upper) - current
        delta = np.zeros(len(centers))
        for direction in (-1, 1):
            minimum_change = .12 if direction < 0 else .06
            eligible = diff*direction > np.maximum(2*floor, target*minimum_change)
            if direction < 0:
                # Do not suppress a normally illuminated string because the
                # clear-sky irradiance simulation sat below measured sunlight.
                eligible &= (exposure < .72) | (current > target*1.65 + 2*floor)
            fine_bins = eligible & fine.reindex(slots, fill_value=False).to_numpy()
            coarse_bins = eligible & coarse.reindex(slots, fill_value=False).to_numpy()
            # Half-hour data can corroborate an extended discrepancy, while
            # the placement of a minute-scale edge still needs fine evidence.
            use = _sustained_bins(fine_bins, 3)
            if direction < 0:
                use |= _sustained_bins(coarse_bins, 6)
                recurring = supported & fine_count.ge(1) & years.ge(2) & bracketed
                broad_shade = ((current > target*1.50 + 2*floor) & (exposure < .65)
                               & recurring.reindex(slots, fill_value=False).to_numpy())
                use |= _sustained_bins(eligible & broad_shade, 6)
            else:
                supported_high = (supported & observed_count.ge(6) & fine_count.ge(1) & bracketed)
                brighter = supported_high.reindex(slots, fill_value=False).to_numpy() & (exposure >= .80)
                use |= _sustained_bins(eligible & brighter, 8)
            delta[use] = diff[use] * .8
        if np.any(delta):
            correction = np.interp(minutes, centers, delta, left=0, right=0)
            if day in frozen:
                correction[reported.loc[day].index.to_numpy()] = 0
            result[day] = np.rint(np.maximum(0, curve[day] + correction)).astype(np.int32)
    return result


def _sustained_bins(mask, minimum):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    result = np.zeros_like(mask)
    for start, stop in zip(edges[::2], edges[1::2]):
        if stop - start >= minimum:
            result[start:stop] = True
    return result


def shape_observations(samples):
    """Keep separately measured days, with at least three readings per bin."""
    if samples.empty:
        return pd.DataFrame()
    bins = samples.assign(slot=samples.minute // 5).groupby(["calendar_day", "date", "slot"])
    values = bins.watts.median().where(bins.minute.nunique().ge(3))
    return values.unstack("slot").reindex(columns=range(MINUTES // 5))


def reconcile_shape(curve, observed_sky, ordinary, kwp):
    """Bridge short reversals only where complete sunny measurements reject them."""
    fine = shape_observations(observed_sky.loc[observed_sky.fine]) if not observed_sky.empty else pd.DataFrame()
    if "irradiance_confirmed" in ordinary:
        ordinary = ordinary.loc[ordinary.irradiance_confirmed]
    measured = shape_observations(ordinary) if "date" in ordinary else pd.DataFrame()
    references = ((fine, 3), (measured, 5))
    if all(frame.empty for frame, _ in references):
        return curve

    result = curve.copy()
    noise = max(8., kwp * 5)
    for day, baseline in enumerate(curve):
        features = []
        for direction in (-1, 1):
            peaks, details = find_peaks(direction * baseline, prominence=noise, wlen=81,
                                        plateau_size=(None, 39))
            for center, start, end, size in zip(peaks, details["left_bases"], details["right_bases"],
                                                details["prominences"]):
                # The extremum of a step-shaped feature can be right next to
                # its edge. Locate both shoulders and include a whole bin on
                # each side, without following a sloping flank for 40 minutes.
                level = direction * baseline[center] - .94 * size
                left = np.flatnonzero(direction * baseline[start:center] <= level)[-1] + start
                right = np.flatnonzero(direction * baseline[center+1:end+1] <= level)[0] + center + 1
                start = max(0, left-5)
                end = min(MINUTES-1, right+5)
                if baseline[start] <= 0 or baseline[end] <= 0:
                    continue
                shoulder = max(baseline[start], baseline[end])
                if size >= shoulder * .04:
                    features.append((size, direction, center, start, end, shoulder))
        if not features:
            continue
        nearby = []
        for frame, minimum in references:
            if frame.empty:
                continue
            distances = (frame.index.get_level_values("calendar_day").to_numpy() - day + 183) % CALENDAR_DAYS - 183
            seasonal = np.abs(distances) <= 14
            if seasonal.sum() >= minimum:
                nearby.append((frame.to_numpy()[seasonal], distances[seasonal], minimum))
        if not nearby:
            continue
        rejected = []
        supported = []
        for size, direction, center, start, end, shoulder in features:
            # Compare the shape, independent of each day's overall PV level.
            left_slot, right_slot = start // 5, end // 5
            center_slot = center // 5 - left_slot
            for values, distance, minimum in nearby:
                window = values[:, left_slot:right_slot + 1]
                complete = np.isfinite(window).all(axis=1) & (window[:, [0, -1]] > 0).all(axis=1)
                days = distance[complete]
                if len(days) < minimum:
                    continue
                window = window[complete]
                flank = (direction * window[:, [0, -1]]).max(axis=1)
                interior = window[:, max(1, center_slot-1):min(window.shape[1]-1, center_slot+2)]
                excursion = (direction * interior).max(axis=1) - flank
                threshold = (size / shoulder) * .5 * window[:, [0, -1]].max(axis=1)
                confirms = np.count_nonzero(excursion >= threshold)
                if confirms >= 2 and confirms * 4 >= len(days):
                    supported.append((start, end))
                    break
                bracketed = (np.any(days < 0) and np.any(days > 0)) or np.count_nonzero(days == 0) >= 2
                if bracketed and confirms * 4 <= len(days) and confirms < 2:
                    rejected.append((size, center, start, end))
                    break

        edited = np.zeros(MINUTES, dtype=bool)
        for _, center, start, end in sorted(rejected, reverse=True):
            # Adjacent artefacts can share a shoulder. Skip one only if its
            # center has already been bridged or is backed by observations.
            if any(left < center < right for left, right in supported) or edited[center]:
                continue
            positions = np.arange(start+1, end)
            shoulders = np.unique([max(0, start-5), start, end, min(MINUTES-1, end+5)])
            result[day, positions] = np.rint(PchipInterpolator(shoulders, result[day, shoulders])(positions))
            edited[start:end+1] = True
    return result


def bracketed_sun_gain(exposed, distance, current, expected, eligible, noise):
    """Suggest increases supported by repeated power measurements on both sides."""
    close = (np.abs(distance) <= 14) & (distance != 0)
    values = exposed[close]
    distance = distance[close]
    change = expected - current
    valid = np.isfinite(values)
    brighter = valid & (values-current >= np.maximum(2*noise, change*.35)) & (values <= expected*1.25)
    earlier = distance < 0
    later = distance > 0
    enough = ((brighter[earlier].sum(axis=0) >= 2) & (brighter[later].sum(axis=0) >= 2)
              & (brighter.sum(axis=0)*3 >= valid.sum(axis=0)*2) & eligible)
    use = _sustained_bins(enough, 3) | _sustained_bins(enough & (change >= expected*.30), 2)
    gain = np.zeros_like(expected)
    if use.any():
        # A low anchor can be wrong even when the neighboring profile sits
        # higher than measurements. Use the observed level as a second ceiling.
        agreeing = np.where(brighter[:, use], values[:, use], np.nan)
        observed_level = (np.nanquantile(agreeing[earlier], .40, axis=0)
                          + np.nanquantile(agreeing[later], .40, axis=0)) / 2
        gain[use] = np.minimum(expected[use], observed_level) - current[use]
    return gain


def reconcile_calendar(curve, observed_sky, ordinary, kwp):
    """Repair abrupt calendar-day changes that nearby sunny days contradict."""
    fine = shape_observations(observed_sky.loc[observed_sky.fine]) if not observed_sky.empty else pd.DataFrame()
    exposed = (shape_observations(observed_sky.loc[observed_sky.exposure.ge(.78)])
               if "exposure" in observed_sky else pd.DataFrame())
    if "irradiance_confirmed" in ordinary:
        ordinary = ordinary.loc[ordinary.irradiance_confirmed]
    measured = shape_observations(ordinary) if "date" in ordinary else pd.DataFrame()
    sources = [(frame.index.get_level_values("calendar_day").to_numpy(), frame.to_numpy(), minimum)
               for frame, minimum in ((fine, 3), (measured, 5)) if not frame.empty]
    if not sources and exposed.empty:
        return curve

    result = curve.copy()
    noise = max(15., 10 * kwp)
    offsets = np.arange(1, 4)
    centers = np.arange(2, MINUTES, 5)
    minute = np.arange(MINUTES)
    exposed_days = exposed.index.get_level_values("calendar_day").to_numpy() if not exposed.empty else np.empty(0)
    exposed_power = exposed.to_numpy()
    for day, current in enumerate(curve):
        before = np.median(curve[(day-offsets) % CALENDAR_DAYS], axis=0)
        after = np.median(curve[(day+offsets) % CALENDAR_DAYS], axis=0)
        reference = (before+after)/2
        delta = reference - current
        # A shadow edge moving steadily through the year gives different
        # readings on the two sides. Restrict changes to stable flanks.
        stable = ((np.abs(before-after) <= np.maximum(noise, reference*.12)) &
                  (current > noise) & (reference > 2*noise))
        for direction in (-1, 1):
            anomalous = stable & (direction*delta >= np.maximum(noise, reference*.08))
            tolerance = np.where(delta >= reference*.30, .20, .16)
            stronger = ((direction > 0) & (current > noise) & (reference > 2*noise)
                        & (np.abs(before-after) <= np.maximum(noise, reference*tolerance))
                        & (delta >= np.maximum(2*noise, reference*.14)))
            if not np.any(_sustained_bins(anomalous, 15) | _sustained_bins(stronger, 10)):
                continue
            votes = np.zeros(len(centers), dtype=bool)
            protected = np.zeros_like(votes)
            expected = reference[centers]
            change = direction*delta[centers]
            for dates, values, minimum in sources:
                days = (dates-day+CALENDAR_DAYS//2) % CALENDAR_DAYS - CALENDAR_DAYS//2
                close = np.abs(days) <= 14
                if close.sum() < minimum:
                    continue
                samples, distance = values[close], days[close]
                valid = np.isfinite(samples) & (samples > noise)
                supporting = (valid & (direction*(samples-current[centers]) >= change*.5) &
                              (np.abs(samples-expected) <= np.maximum(2*noise,expected*.22)))
                exact = valid & (distance[:, None] == 0)
                contrary = direction*(samples-current[centers]) <= change*.33
                protected |= (exact & contrary).sum(axis=0) >= 2
                votes |= ((supporting.sum(axis=0) >= minimum) &
                          ((supporting & (distance[:, None] < 0)).any(axis=0)) &
                          ((supporting & (distance[:, None] > 0)).any(axis=0)) &
                          (supporting.sum(axis=0)*4 >= (valid & (distance[:, None] != 0)).sum(axis=0)*3))
            supported = _sustained_bins(votes & anomalous[centers] & ~protected, 3)
            taper = np.interp(minute, centers, supported, left=0, right=0)
            proportional = ((direction*delta-np.maximum(noise,reference*.04)) /
                            np.maximum(noise,reference*.04)).clip(0,1)
            correction = np.where(stable & (direction*delta > 0), delta * taper * proportional, 0.)
            if not exposed.empty and np.any(stronger):
                distance = (exposed_days - day + CALENDAR_DAYS//2) % CALENDAR_DAYS - CALENDAR_DAYS//2
                gain = bracketed_sun_gain(exposed_power, distance, current[centers], expected,
                                          stronger[centers] & ~protected, noise)
                gained = np.interp(minute, centers, gain, left=0, right=0)
                correction = np.maximum(correction, np.where(stronger, np.minimum(delta, gained), 0.))
            result[day] = np.rint(result[day] + correction).astype(np.int32)
    return result


def apply_clear_reports(curve, reported, ordinary, *, certainty=1.):
    """Blend a report into its local seasonal neighborhood."""
    if reported.empty:
        return curve
    offsets = np.zeros(curve.shape, dtype=np.float32)
    weights = np.zeros_like(offsets)
    report_days = reported.index.get_level_values("calendar_day").to_numpy()
    report_slots = reported.index.get_level_values("minute").to_numpy()
    at_report = curve[report_days, report_slots]
    directly_observed = ordinary.reindex(reported.index).fillna(pd.Series(at_report, index=reported.index))
    has_background = np.isin(report_slots, ordinary.index.get_level_values("minute"))
    target = directly_observed.to_numpy() + report_adjustment(
        reported, directly_observed, has_background=has_background, certainty=certainty)
    difference = target - at_report
    for sign in (-1, 1):
        edge = np.full(len(reported), REPORT_INFLUENCE_DAYS)
        for step in range(1, REPORT_INFLUENCE_DAYS):
            neighbor = (report_days + sign * step) % CALENDAR_DAYS
            anchors = pd.MultiIndex.from_arrays([neighbor, report_slots], names=ordinary.index.names)
            edge[anchors.isin(ordinary.index) & (edge > step)] = step
        for step in range(1, REPORT_INFLUENCE_DAYS):
            reachable = step < edge
            neighbor = (report_days[reachable] + sign * step) % CALENDAR_DAYS
            taper = report_taper(step, edge[reachable])
            indices = (neighbor, report_slots[reachable])
            np.add.at(offsets, indices, difference[reachable]*taper)
            np.add.at(weights, indices, taper)
    offsets /= weights.clip(min=1)
    offsets[report_days, report_slots] = difference
    return np.rint(np.maximum(0, curve + offsets)).astype(np.int32)


def day_grid(samples, candidates=None, observed_sky=None, *, roof_kwp=None):
    """Bracket each unmeasured day with measured days at the same solar minute."""
    matrix = np.full((CALENDAR_DAYS, MINUTES), np.nan)
    key = ["calendar_day", "minute"]
    reduced = samples.groupby(key).watts.median()
    if reduced.empty:
        raise ValueError("Keine bestätigten sonnigen SMA-Minuten")
    reported = reduced.iloc[:0]
    report_certainty = 1.
    if "reported" in samples:
        reported_rows = samples.loc[samples.reported]
        if "date" in reported_rows:
            latest = reported_rows.groupby(key).date.transform("max")
            reported_rows = reported_rows.loc[latest.isna() | reported_rows.date.eq(latest)]
        explicit = reported_rows.groupby(key)
        reported = explicit.watts.median()
        if "report_certainty" in samples:
            report_certainty = explicit.report_certainty.median().reindex(reported.index).fillna(1.).to_numpy()
        reduced = samples.loc[~samples.reported].groupby(key).watts.median()
    dates, slots = (reduced.index.get_level_values(level) for level in (0, 1))
    matrix[dates,slots] = reduced.to_numpy()
    days = int(reduced.index.union(reported.index).get_level_values("calendar_day").nunique())
    for slot in range(MINUTES):
        known = np.flatnonzero(np.isfinite(matrix[:,slot]))
        if known.size:
            matrix[:,slot] = np.interp(np.arange(CALENDAR_DAYS), known, matrix[known,slot],
                                       period=CALENDAR_DAYS)
    # Isolated spikes in an otherwise measured minute profile come from
    # measurement noise or different supporting dates in adjacent cells.
    matrix = (pd.DataFrame(matrix).T.interpolate(limit=2, limit_area="inside")
              .fillna(0).rolling(3, center=True, min_periods=1).median().T.to_numpy())
    rounded = np.rint(matrix).astype(np.int32)
    raised = 0
    if candidates is not None and not candidates.empty:
        maxima = candidates.groupby(["calendar_day","minute"])["watts"].max()
        dates, slots = (maxima.index.get_level_values(level) for level in (0,1))
        value = np.rint(maxima.to_numpy()).astype(np.int32)
        # The best supported historical minute can also exceed a measured
        # median. A cloudy measurement must not lock a calendar cell.
        found = value > rounded[dates,slots]
        offered = rounded.copy()
        offered[dates[found],slots[found]] = value[found]
        neighboring = (np.pad(offered[:,2:], ((0,0),(0,2)), mode="edge")
                       + np.pad(offered[:,:-2], ((0,0),(2,0)), mode="edge")) / 2
        # A peak isolated in the resulting calendar curve can survive the
        # historical 5-minute check when neighboring slots come from other years.
        found &= value <= neighboring[dates,slots] * 1.25 + 100
        rounded[dates[found],slots[found]] = value[found]
        raised = int(found.sum())
        references = np.zeros(rounded.shape,dtype=np.int32)
        references[dates,slots] = value
        rounded, restored = supported_valleys(rounded, references)
    else:
        references = np.zeros(rounded.shape,dtype=np.int32)
        restored = 0
    observations = np.zeros_like(rounded)
    observed_days, observed_slots = (reduced.index.get_level_values(level) for level in (0,1))
    observations[observed_days,observed_slots] = np.rint(reduced.to_numpy()).astype(np.int32)
    rounded, protected = interpolate_daylight(rounded,np.maximum(references,observations))
    if roof_kwp is not None and observed_sky is not None:
        rounded = reconcile_observations(rounded, observed_sky, roof_kwp, reported)
        ordinary = samples.loc[~samples.reported] if "reported" in samples else samples
        continuous = reconcile_calendar(rounded, observed_sky, ordinary, roof_kwp)
        shaped = reconcile_shape(continuous, observed_sky, ordinary, roof_kwp)
        adjusted = np.count_nonzero(shaped != rounded)
        if adjusted:
            logging.info("Profilform: %d Minuten durch unabhängige Sonnentage abgeglichen", adjusted)
        rounded = shaped
    rounded = apply_clear_reports(rounded, reported, reduced, certainty=report_certainty)
    return rounded, days, raised, restored, protected


def supported_valleys(curve, reference):
    """Raise enclosed dips only when separate nearby dates support higher power."""
    # Match the season on both sides of the target date, wrapping at New Year.
    seasonal_days = np.arange(1,19)
    enclosing = grey_closing(curve, size=(1,35), mode="nearest")
    # Flag valleys that repeat in the plant's minute readings. Missing minutes
    # or sparse flanks are not enough to mark a position as recurring shade.
    reference_floor = grey_closing(reference,size=(1,35),mode="nearest")
    noise = np.clip(reference.max(axis=1, keepdims=True)*.01, 12, 45)
    valley = ((reference > 0) & (reference_floor-reference >= noise)
              & (reference <= reference_floor*.92))
    valley = maximum_filter1d(valley,size=5,axis=1,mode="nearest")
    corrected = curve.copy()
    for day, enclosed in enumerate(enclosing):
        original = curve[day]
        dips = (original >= 100) & (enclosed > original)
        positions = np.flatnonzero(dips)
        if not positions.size:
            continue
        earlier_days = (day-seasonal_days)%CALENDAR_DAYS
        later_days = (day+seasonal_days)%CALENDAR_DAYS
        earlier = reference[np.ix_(earlier_days,positions)]
        later = reference[np.ix_(later_days,positions)]
        # Use the second-highest reading on each side so one bright spike
        # or one unusual day cannot fill a valley.
        earlier_supported = np.partition(earlier,-2,axis=0)[-2]
        later_supported = np.partition(later,-2,axis=0)[-2]
        cap = np.minimum(earlier_supported,later_supported)
        earlier_repeats = (valley[np.ix_(earlier_days,positions)] & (earlier>0)).sum(axis=0)
        later_repeats = (valley[np.ix_(later_days,positions)] & (later>0)).sum(axis=0)
        observed = (earlier>0).sum(axis=0)+(later>0).sum(axis=0)
        recurring = ((earlier_repeats >= 1) & (later_repeats >= 1)
                     & ((earlier_repeats+later_repeats)*2 >= observed))
        cap = np.where(recurring,original[positions],cap)
        locally_supported = np.maximum(original[positions],np.minimum(cap,enclosed[positions]))
        # Treat each connected trough as one interval. A shared floor keeps
        # gaps in the strength of the historical evidence from creating peaks.
        breaks = np.flatnonzero(np.diff(positions)>1)+1
        for segment, bounds in zip(np.split(positions,breaks),np.split(locally_supported,breaks)):
            floor = bounds.min()
            values = original[segment]
            if floor-values.min() >= 35:
                corrected[day,segment] = np.maximum(values,floor)
    return corrected,int(np.count_nonzero(corrected>curve))


def cap_unconfirmed_peaks(day, reference, before, after):
    """Cap a local hump using independent measurements on either side of the date."""
    envelope = grey_opening(day,size=61,mode="nearest")
    noise_floor = np.clip(day.max() * .01, 5, 30)
    positions = np.flatnonzero((day-envelope) >= np.maximum(noise_floor,day*.014))
    corrected = day.copy()
    if not positions.size:
        return corrected
    caps = []
    for dates in (before,after):
        group = reference[np.ix_(dates,positions)]
        counts = (group>0).sum(axis=0)
        # Zeros mark missing samples. Sort them to the bottom, then use an
        # upper quantile of the observations left in each column.
        rank = group.shape[0]-counts+np.floor(np.maximum(0,counts-1)*.70).astype(int)
        rank = rank.clip(max=group.shape[0]-1)
        quantile = np.take_along_axis(np.sort(group,axis=0),rank[None,:],axis=0)[0]
        caps.append(np.where(counts>=4,quantile,np.inf))
    ceiling = np.maximum(caps[0],caps[1])
    corrected[positions] = np.minimum(day[positions],ceiling).astype(np.int32)
    return corrected


def unsupported_peak_interiors(representative, reference, before, after):
    """Mark complete measured intervals whose hump does not recur on either flank."""
    noise_floor = np.clip(representative.max() * .01, 5, 30)
    peaks, shapes = find_peaks(representative, prominence=noise_floor, wlen=81,
                               plateau_size=(None, 79))
    unsupported = np.zeros(representative.shape, dtype=bool)
    for peak, left, right, prominence in zip(
            peaks, shapes["left_bases"], shapes["right_bases"], shapes["prominences"]):
        if right - left < 6 or min(peak - left, right - peak) < 3:
            continue
        if prominence < representative[peak] * .014:
            continue

        # Require observed power at each shoulder and at the top. Compare
        # relative prominence so a brighter day does not confirm the shape
        # on its own. Allow a few solar minutes of drift on neighboring days.
        def rejects_hump(dates):
            power = reference[dates]
            left_samples = power[:, left-2:left+3]
            right_samples = power[:, right-2:right+3]
            top = power[:, peak-3:peak+4]
            complete = ((top > 0).sum(axis=1) >= 5)
            complete &= (left_samples > 0).sum(axis=1) >= 3
            complete &= (right_samples > 0).sum(axis=1) >= 3
            if complete.sum() < 4:
                return False
            summit = np.sort(top[complete], axis=1)[:, -3]
            flank = np.maximum(np.median(left_samples[complete], axis=1),
                               np.median(right_samples[complete], axis=1))
            minimum = summit * (prominence / representative[peak]) * .6
            agrees = (summit - flank >= minimum).sum()
            return agrees * 3 < complete.sum()

        if left >= 2 and right < representative.size-2 and rejects_hump(before) and rejects_hump(after):
            unsupported[left+1:right] = True
    return unsupported


def preserve_falling_edge(baseline, falling):
    """Drop small upward steps from a corroborated, consistently falling edge."""
    corrected = baseline.copy()
    positions = np.flatnonzero(falling)
    breaks = np.flatnonzero(np.diff(positions)>1)+1
    for segment in np.split(positions,breaks):
        if segment.size > 1:
            monotone = isotonic_regression(baseline[segment],increasing=False).x
            corrected[segment] = np.rint(monotone).astype(np.int32)
    return corrected


def interpolate_daylight(curve, measurements):
    """Interpolate the full day between stable anchors and confirmed shadow edges."""
    # Compare windows several minutes apart to detect a rise or fall that
    # repeats across nearby days. Skip comparisons with incomplete flanks.
    missing = median_filter(measurements==0,size=(1,5),mode="constant",cval=True)
    smoothed = median_filter(measurements,size=(1,5),mode="nearest")
    earlier = np.roll(smoothed,5,axis=1)
    later = np.roll(smoothed,-5,axis=1)
    comparable = (~np.roll(missing,5,axis=1) & ~np.roll(missing,-5,axis=1))
    comparable[:,:7] = comparable[:,-7:] = False
    # A true shadow at a small roof or a low sun angle can be well below 100 W.
    # Require relative contrast and a watt margin above ordinary reading noise.
    noise = np.clip(smoothed.max(axis=1, keepdims=True)*.01, 12, 45)
    cutoff = np.maximum(noise,np.maximum(earlier,later)*.12)
    decline = maximum_filter1d(comparable & (earlier-later >= cutoff),size=5,axis=1)
    increase = maximum_filter1d(comparable & (later-earlier >= cutoff),size=5,axis=1)
    shoulders = grey_closing(smoothed,size=(1,35),mode="nearest")
    local_low = ((smoothed>0) & (shoulders-smoothed >= np.maximum(noise,shoulders*.12)))
    filtered = median_filter(curve,size=(1,13),mode="nearest")
    result = curve.copy()
    kept = 0
    offsets = np.arange(1,15)
    for day, baseline in enumerate(curve):
        daylight = np.flatnonzero(baseline>0)
        if daylight.size < 25:
            continue
        first, last = daylight[0],daylight[-1]
        before = (day-offsets)%CALENDAR_DAYS
        after = (day+offsets)%CALENDAR_DAYS
        confirmed = []
        for signature, observable in ((decline,comparable),(increase,comparable),(local_low,~missing)):
            samples = observable[before].sum(axis=0)+observable[after].sum(axis=0)
            prior = signature[before].sum(axis=0)
            subsequent = signature[after].sum(axis=0)
            common = ((prior>=2) & (subsequent>=2) & ((prior+subsequent)*5 >= 3*samples))
            confirmed.append(maximum_filter1d(common,size=7))
        falling, rising, low = confirmed
        fixed = falling | rising | low
        fixed[:first] = fixed[last+1:] = False
        # Keep the direction backed by the historical flanks, rather than
        # every raw minute around a falling edge.
        corrected_edge = preserve_falling_edge(baseline,fixed & falling & ~rising)
        fixed[first] = fixed[last] = True
        kept += np.count_nonzero(fixed[first+1:last])
        regular = np.arange(first,last,15)
        representative = cap_unconfirmed_peaks(filtered[day],smoothed,before,after)
        unsupported = unsupported_peak_interiors(representative,smoothed,before,after)
        # Reconnect the supported shoulders using the same smooth curve as
        # elsewhere in the day. Confirmed shadow anchors still take priority.
        supported = regular[~unsupported[regular]]
        anchors = np.union1d(supported,np.flatnonzero(fixed))
        values = np.where(fixed[anchors],corrected_edge[anchors],representative[anchors])
        minutes = np.arange(first,last+1)
        result[day,minutes] = np.rint(PchipInterpolator(anchors,values)(minutes)).astype(np.int32)
    return result,int(kept)


def eligible_end(eligible):
    return {name:eligible.index[eligible[name]].max().isoformat()
            for name in STRING_IDS if eligible[name].any()}


def recent_window_keys(selected, candidates, since):
    """Keep enough identity to detect a late window before the latest one."""
    result = {}
    for kind, flags in (("confirmed", selected), ("candidate", candidates)):
        tail = flags.loc[flags.index >= since]
        result[kind] = {
            scope: [int(timestamp.timestamp()) for timestamp in tail.index[tail[scope]]]
            for scope in tail if tail[scope].any()
        }
    return result


def has_new_windows(current, saved):
    return any(set(points).difference(saved.get(kind, {}).get(scope, ()))
               for kind, scopes in current.items() for scope, points in scopes.items())



def common_cloud_minutes(minutes, roofs=None, *, per_string=False):
    """Exclude short drops shared by several strings around the same minute."""
    if len(STRING_IDS) < 2:
        return (pd.DataFrame(False, index=minutes.index, columns=STRING_IDS) if per_string
                else pd.Series(False, index=minutes.index))

    # Align to elapsed minutes even when an inverter missed a measurement.
    timeline = pd.date_range(minutes.index[0], minutes.index[-1], freq="1min")
    power = minutes[STRING_IDS].reindex(timeline)
    before = power.shift(3).rolling(6, min_periods=4).median()
    after = power.shift(-3).iloc[::-1].rolling(6, min_periods=4).median().iloc[::-1]
    reference = before.where(before <= after, after).where(before.notna() & after.notna())
    scale = pd.Series({scope: np.clip(roof["kwp"] / 2., .12, 1.) for scope, roof in (roofs or {}).items()})
    scale = scale.reindex(power.columns, fill_value=1.)
    valid = reference.ge(160 * scale) & power.notna()
    drop = valid & (reference - power).ge(35 * scale) & (power <= reference * .93)
    comparisons = [(drop, valid)]
    # A longer cloud transition may leave one side of the short window in
    # shade. Compare each direction separately so independent roof ramps
    # cannot vote together.
    older = power.shift(3).rolling(14, min_periods=9).median()
    newer = power.shift(-3).iloc[::-1].rolling(14, min_periods=9).median().iloc[::-1]
    for flank in (older, newer):
        exposed = flank.ge(350 * scale) & power.notna()
        dimmed = exposed & (flank - power).ge(100 * scale) & (power <= flank * .72)
        comparisons.append((dimmed, exposed))
    possible = np.logical_or.reduce([dropped.sum(axis=1).ge(2) for dropped, _ in comparisons])
    times = timeline[possible]
    affected = pd.DataFrame(False, index=times, columns=power.columns)
    if len(times):
        potential = (direct_exposure(sun_data(times + HALF_MINUTE), POSITION, roofs,
                                     terrain_horizon=CFG.get("terrain_horizon"))
                     .set_axis(times).reindex(columns=power.columns, fill_value=False)) if roofs else True
        for dropped, exposed in comparisons:
            voters = exposed.loc[times] & potential
            dimmed = dropped.loc[times] & voters
            votes = dimmed.sum(axis=1)
            distinct = (dimmed & independent_witnesses(dimmed, roof_separation(roofs))).any(axis=1) if roofs else votes.ge(2)
            affected |= dimmed.mul(distinct & (2 * votes > voters.sum(axis=1)), axis=0)
    affected = affected.reindex(minutes.index, fill_value=False)
    return affected if per_string else affected.any(axis=1)

def stable_offered_minutes(minutes):
    """Reject candidate peaks that have no same-string support nearby."""
    timeline = pd.date_range(minutes.index[0],minutes.index[-1],freq="1min")
    power = minutes[STRING_IDS].reindex(timeline)
    return stable_power_minutes(power).reindex(minutes.index,fill_value=False)


def twilight_profile(values):
    if values.empty:
        return None
    # Keep a bright but robust sample per solar-elevation band and time of year.
    days = values["day"].to_numpy()
    result = np.zeros((CALENDAR_DAYS,2,len(TWILIGHT_EDGES)-1),dtype=np.int32)
    for day in range(CALENDAR_DAYS):
        distance = np.abs(days-day)
        window = values.loc[np.minimum(distance,CALENDAR_DAYS-distance)<=15]
        grouped = window.groupby(["evening","band"])["w"]
        quantile = grouped.quantile(.88).where(grouped.count()>=5)
        for evening in (0,1):
            if evening not in quantile.index.get_level_values(0):
                continue
            row = quantile.loc[evening].reindex(range(result.shape[2]))
            if row.notna().any():
                result[day,evening] = np.rint(row.interpolate(limit_direction="both")).astype(int)
    return result.tolist()


def beam_training_inputs(minutes, valid, intervals, roofs, weather_hourly):
    midpoints = minutes.index + HALF_MINUTE
    labels = matched_minutes(midpoints, intervals)
    use = labels.notna()
    if not use.any():
        return None
    times, labels = midpoints[use], labels[use]
    weather = intervals.reindex(labels).set_axis(times)
    if weather_hourly is not None:
        archive = on_index(weather_hourly[["temp", "wind"]], times)
        weather[["temp", "wind"]] = weather[["temp", "wind"]].combine_first(archive)
    centers = minutes.index[use].floor("15min") + HALF_QUARTER
    admitted = valid[list(roofs)].reindex(centers, fill_value=False).set_axis(times)
    return (minutes.loc[use, list(roofs)].set_axis(times), admitted, sun_data(times),
            weather, intervals, labels, POSITION, roofs, TZ)


def estimate_calibration(months, valid, fine, diffuse_sky, roofs, weather_hourly):
    samples = {scope: [] for scope in roofs}
    diffuse_samples = {scope: [] for scope in roofs}
    terrain = CFG.get("terrain_horizon")
    for minutes in months:
        if minutes.empty:
            continue
        inputs = beam_training_inputs(minutes, valid, fine, roofs, weather_hourly)
        if inputs is not None:
            for scope, rows in calibration_samples(*inputs, terrain_horizon=terrain).items():
                if not rows.empty:
                    samples[scope].append(rows)
        inputs = beam_training_inputs(minutes, valid, diffuse_sky, roofs, weather_hourly)
        if inputs is not None:
            for scope, rows in diffuse_calibration_samples(*inputs, terrain_horizon=terrain).items():
                if not rows.empty:
                    diffuse_samples[scope].append(rows)
    beam = {scope: result for scope, parts in samples.items()
            if parts and (result := calibrated_gain(pd.concat(parts, ignore_index=True))) is not None}
    diffuse = {scope: result for scope, parts in diffuse_samples.items()
               if parts and (result := calibrated_diffuse(pd.concat(parts, ignore_index=True)))}
    return beam, diffuse


def irradiance_reference(power, sun, measurements, roofs):
    """Translate sunny samples to comparable irradiance on each module plane."""
    weather = measurements.reindex(matched_minutes(sun.index, measurements)).set_axis(sun.index)
    # Equal cell temperature in both models isolates the irradiance effect.
    roofs = {scope: {**roof, "temperature_coefficient_pct": 0.} for scope, roof in roofs.items()}
    actual_beam, actual_diffuse = physical_components(sun, POSITION, roofs, weather.assign(temp=25., wind=1.),
                                                      clip_inverter=False)
    clear_beam, clear_diffuse = physical_components(sun, POSITION, roofs, clip_inverter=False)
    if terrain := CFG.get("terrain_horizon"):
        visible = direct_visibility(sun, terrain)
        actual_beam = actual_beam.mul(visible, axis=0)
        clear_beam = clear_beam.mul(visible, axis=0)
    actual_total = actual_beam + actual_diffuse
    clear_total = clear_beam + clear_diffuse
    roof_floor = pd.Series({scope: roof["kwp"]*12 for scope, roof in roofs.items()})
    model_ratio = clear_total.div(actual_total.where(actual_total.ge(roof_floor)))
    # Near the backside or a terrain shadow the diffuse term is the constraint.
    diffuse = actual_beam.le(actual_diffuse*.15) & clear_beam.le(clear_diffuse*.15)
    ratio = model_ratio.where(~diffuse, clear_diffuse.div(actual_diffuse.where(actual_diffuse.ge(roof_floor))))
    # Keep the reference anchored to the measured watts. Atmospheric
    # conditions can make the simulated clear sky consistently lighter or darker.
    bounded = ratio.where(ratio.ge(.55) & ratio.le(1.8)).clip(.91, 1.09)
    measured_reference = actual_total.where(actual_total.ge(roof_floor)).set_axis(power.index)
    exposure = power.div(measured_reference)
    return power.mul(bounded.set_axis(power.index)), exposure


class TrainingSpool:
    """Keep exact, chronological training chunks on the state volume."""

    def __init__(self, handle):
        self.handle = handle
        self.offsets = {}

    def append(self, key, frame):
        offset = self.handle.seek(0, os.SEEK_END)
        pickle.dump(frame, self.handle, protocol=pickle.HIGHEST_PROTOCOL)
        self.offsets.setdefault(key, []).append(offset)

    def frames(self, key):
        for offset in self.offsets.get(key, ()):
            self.handle.seek(offset)
            yield pickle.load(self.handle)

    def combine(self, key):
        return pd.concat(self.frames(key), ignore_index=True) if key in self.offsets else pd.DataFrame()

    def snapshot_months(self, months):
        for minutes in months:
            self.append("minutes", minutes)
            yield minutes


def build_profile(quarter, eligible, months, candidate_windows=None, progress=lambda *_: None,
                  twilight_valid=None, previous=None, weather_hourly=None, observations=None, trustworthy=None,
                  *, stage_progress=None, month_count=0, reported=None):
    # This file lives only for the run, including failed builds. A second
    # pass sees the same observations even when InfluxDB changes meanwhile.
    with tempfile.TemporaryFile(dir=STATE, prefix="training-fit-") as handle:
        return _build_profile(TrainingSpool(handle), quarter, eligible, months, candidate_windows, progress,
                              twilight_valid, previous, weather_hourly, observations, trustworthy,
                              stage_progress=stage_progress, month_count=month_count, reported=reported)


def _build_profile(spool, quarter, eligible, months, candidate_windows, progress,
                   twilight_valid, previous, weather_hourly, observations, trustworthy,
                   *, stage_progress, month_count, reported):
    training_dates = {scope:set() for scope in STRING_IDS}
    weighted_quarters = {scope:set() for scope in STRING_IDS}
    roofs = {spec["id"]: spec["geometry"] for spec in MEASURED}
    beam_intervals = {}
    if twilight_valid is not None:
        if weather_hourly is not None:
            beam_intervals["archive"] = stable_intervals(weather_hourly, POSITION, archive=True)
        if observations is not None and not observations.empty:
            observed = stable_intervals(observations, POSITION)
            basis = "satellite" if "duration" in observations else "station"
            beam_intervals[basis] = observed.dropna(subset=["temp", "wind"]) if weather_hourly is None else observed
    if trustworthy is None:
        trustworthy = sunny_intervals(observations, POSITION)
    coarse_sky = sunny_intervals(observations, POSITION, minimum_minutes=16, maximum_minutes=30)
    verified = pd.concat([coarse_sky, trustworthy]).sort_index()
    independent_sun = (None if trustworthy.empty else direct_exposure(
        sun_data(quarter.index), POSITION, roofs, trustworthy, span=2 * HALF_QUARTER,
        terrain_horizon=CFG.get("terrain_horizon")))
    verified_sky = (None if verified.empty or twilight_valid is None else pd.Series(
        covered_spans(quarter.index, verified, 2 * HALF_QUARTER), index=quarter.index))
    fine_sky = (None if verified_sky is None else pd.Series(
        covered_spans(quarter.index, trustworthy, 2 * HALF_QUARTER), index=quarter.index))
    has_weather_context = ((weather_hourly is not None and weather_hourly["ghi"].gt(0).any())
                           or (observations is not None and observations["ghi"].gt(0).any()))
    observed = beam_intervals.get("satellite", beam_intervals.get("station"))
    calibration = {}
    diffuse_calibration = {}
    analysing_cached_months = False
    if observed is not None:
        fine = observed.loc[observed.index.isin(trustworthy.index)]
        diffuse_sky = diffuse_intervals(observations)
        if not fine.empty or not diffuse_sky.empty:
            if stage_progress:
                stage_progress("pv_minutes", 0, "Unverschattete Leistung je String kalibrieren")
            else:
                progress(32, "Unverschattete Leistung je String kalibrieren")
            calibration, diffuse_calibration = estimate_calibration(
                spool.snapshot_months(months), twilight_valid, fine, diffuse_sky, roofs, weather_hourly)
            months = spool.frames("minutes")
            analysing_cached_months = True
            if stage_progress:
                stage_progress("pv_minutes", 50, "Minutenprofile und Schattenkanten berechnen")
            else:
                progress(84, "Minutenprofile und Schattenkanten berechnen")
    gains = {scope: stats["gain"] for scope, stats in calibration.items()}

    def normalize_at(values, sample_sun, user_windows=None):
        fields = ["ghi", "dni", "dhi", "temp", "wind"]
        power = values.copy()
        certainty = pd.Series(1., index=values.index, dtype="float32")
        if weather_hourly is not None:
            weather = apply_observations(on_index(weather_hourly[fields], sample_sun.index), observations, sample_sun)
            power = normalized_power(values.set_axis(sample_sun.index), sample_sun, weather).set_axis(values.index)
        if user_windows is not None and (reported_rows := user_windows.any(axis=1)).any():
            reported_sun = sample_sun.loc[reported_rows.to_numpy()]
            archive = (align_archive(weather_hourly, reported_sun.index, fields) if weather_hourly is not None else
                       pd.DataFrame(np.nan, index=reported_sun.index, columns=fields))
            supplied = apply_observations(archive, observations, reported_sun)
            radiation, thermal = fitting_weather(POSITION, reported_sun, CFG, STATE, observed=supplied)
            measured = values.loc[reported_rows].set_axis(reported_sun.index)
            normalized = normalized_power(measured, reported_sun, radiation.join(thermal[["temp", "wind"]]))
            if weather_hourly is None:
                reference = local_weather(reported_sun.index, CFG)
                clear = POSITION.get_clearsky(reported_sun.index, solar_position=reported_sun).reindex(
                    columns=["ghi", "dni", "dhi"], fill_value=0)
                for spec in MEASURED:
                    normalized[spec["id"]] *= thermal_factor(reported_sun, spec["geometry"], clear,
                                                             reference.temp, reference.wind)
            power.loc[reported_rows] = power.loc[reported_rows].mask(
                user_windows.loc[reported_rows], normalized.set_axis(power.loc[reported_rows].index))
            certainty.loc[reported_rows] = thermal_certainty(thermal).astype("float32")
        return power, certainty
    for number, minutes in enumerate(months, 1):
        if stage_progress and analysing_cached_months and month_count:
            message = f"Minutenprofile auswerten · Monat {number} von {month_count}"
            stage_progress("pv_minutes", 50 + 50 * (number-1) // month_count, message)
        if minutes.empty:
            continue
        centers = minutes.index.floor("15min") + HALF_QUARTER
        for name, intervals in beam_intervals.items():
            if not intervals.empty:
                inputs = beam_training_inputs(minutes, twilight_valid, intervals, roofs, weather_hourly)
                if inputs is None:
                    continue
                terrain = CFG.get("terrain_horizon")
                trusted = None if name == "archive" else direct_exposure(inputs[2], POSITION, roofs, trustworthy,
                                                                         terrain_horizon=terrain)
                fits = transmission_samples(*inputs, gains=gains, trust_observation=trusted,
                                            terrain_horizon=terrain)
                for scope, rows in fits.items():
                    if not rows.empty:
                        spool.append((name, scope), rows)
        if twilight_valid is not None:
            # Collect actual dawn/dusk measurements before applying the daytime filter.
            midpoints = minutes.index + HALF_MINUTE
            minutes_sun = sun_data(midpoints)
            elevation = minutes_sun["elevation"].to_numpy()
            mask = (elevation>=TWILIGHT_EDGES[0]) & (elevation<TWILIGHT_EDGES[-1])
            shadow_days = calendar_days(midpoints[mask])
            evening = (solar_minutes(minutes_sun.loc[mask])>=720).astype(int)
            bands = np.searchsorted(TWILIGHT_EDGES,elevation[mask],side="right")-1
            twilight_power = minutes.loc[mask]
            if weather_hourly is not None:
                twilight_power, _ = normalize_at(twilight_power, minutes_sun.loc[mask])
            for scope in STRING_IDS:
                observed = twilight_power[scope].to_numpy()
                matched = twilight_valid[scope].reindex(centers[mask],fill_value=False).to_numpy()
                ok = matched & np.isfinite(observed) & (observed>=0) & (observed<=1_000_000)
                if ok.any():
                    spool.append(("twilight", scope), pd.DataFrame({"day":shadow_days[ok],"evening":evening[ok],
                                                                   "band":bands[ok],"w":observed[ok]}))
        gates = eligible.reindex(centers,fill_value=False).set_axis(minutes.index)
        possible = gates
        if candidate_windows is not None:
            possible = gates | candidate_windows.reindex(centers,fill_value=False).set_axis(minutes.index)
        clouds = common_cloud_minutes(minutes, roofs, per_string=True)
        gates &= ~clouds
        stable = stable_offered_minutes(minutes) & ~clouds
        offered = possible & stable
        user_windows = None
        if reported is not None:
            user_windows = reported.reindex(centers,fill_value=False).set_axis(minutes.index) & stable
            user_windows &= minutes[STRING_IDS].gt(0)
            offered &= ~user_windows
            gates |= user_windows
        keep = gates.any(axis=1) | offered.any(axis=1)
        site_sunny = None
        if verified_sky is not None:
            site_sunny = twilight_valid.reindex(centers,fill_value=False).set_axis(minutes.index) & ~clouds
            site_sunny = site_sunny.mul(verified_sky.reindex(centers, fill_value=False).set_axis(minutes.index), axis=0)
            keep |= site_sunny.any(axis=1)
        minutes = minutes.loc[keep]
        if minutes.empty:
            continue
        sun = sun_data(minutes.index + HALF_MINUTE)
        days = calendar_days(sun.index)
        observation_dates = sun.index.tz_convert(TZ).tz_localize(None).to_numpy(dtype="datetime64[D]")
        slots = np.floor(solar_minutes(sun)).astype(int)
        gates = gates.loc[minutes.index]
        offered = offered.loc[minutes.index]
        if user_windows is not None:
            user_windows = user_windows.loc[minutes.index]
        kept_quarters = centers[keep.to_numpy()]
        if weather_hourly is not None or user_windows is not None:
            minutes, report_certainty = normalize_at(minutes, sun, user_windows)
        corroborated = exposure = None
        if site_sunny is not None:
            check = site_sunny.loc[minutes.index].any(axis=1)
            if check.any():
                corroborated, exposure = irradiance_reference(
                    minutes.loc[check, list(roofs)], sun.loc[check.to_numpy()], verified, roofs)
                corroborated = corroborated.reindex(minutes.index)
                exposure = exposure.reindex(minutes.index)
        fine = fine_sky.reindex(kept_quarters, fill_value=False).to_numpy() if fine_sky is not None else None
        for scope in STRING_IDS:
            in_range = minutes[scope].between(0,1_000_000)
            if corroborated is not None and scope in corroborated:
                seen = site_sunny[scope].reindex(minutes.index) & in_range & corroborated[scope].notna()
                if user_windows is not None:
                    seen &= ~user_windows[scope]
                if seen.any():
                    spool.append(("observed_sky", scope), pd.DataFrame({
                        "calendar_day": days[seen], "date": observation_dates[seen.to_numpy()],
                        "minute": slots[seen], "watts": corroborated.loc[seen, scope].to_numpy(),
                        "fine": fine[seen.to_numpy()], "exposure": exposure.loc[seen, scope].to_numpy(),
                    }))
            offer = offered[scope] & in_range
            if offer.any():
                spool.append(("candidates", scope), pd.DataFrame({
                    "calendar_day": days[offer], "minute": slots[offer], "watts": minutes[scope][offer].to_numpy(),
                }))
            valid = gates[scope] & in_range
            if not valid.any():
                continue
            dates = observation_dates[valid.to_numpy()]
            training_dates[scope].update(dates)
            fitted = pd.DataFrame({
                "calendar_day": days[valid], "date": dates, "minute": slots[valid],
                "watts": minutes[scope][valid].to_numpy(),
            })
            fitted_quarters = kept_quarters[valid.to_numpy()]
            if independent_sun is not None and scope in independent_sun:
                fitted["irradiance_confirmed"] = independent_sun[scope].reindex(
                    fitted_quarters, fill_value=False).to_numpy()
            if user_windows is not None:
                used = user_windows.loc[valid, scope]
                fitted["reported"] = used.to_numpy()
                fitted["report_certainty"] = report_certainty.loc[valid].to_numpy()
                weighted_quarters[scope].update(fitted_quarters[used.to_numpy()])
            spool.append(("confirmed", scope), fitted)
    profile = {"published":pd.Timestamp.now(tz="UTC").isoformat(),
               "train_from":CFG["train_from"],"trained_until":quarter.index[-1].date().isoformat(),
               **PROFILE_VERSION_FIELDS, "eligible_end":eligible_end(eligible),
               "candidate_end":eligible_end(candidate_windows) if candidate_windows is not None else {}, "strings":{}}
    previous = previous or {}
    applied_quarters = set()
    if stage_progress:
        stage_progress("pv_minutes", 100)
    for number, spec in enumerate(MEASURED, 1):
        scope = spec["id"]
        message = f"Schattenprofil berechnen · String {number} von {len(MEASURED)}"
        if stage_progress:
            source = "PV-Messwerte · Direkteinstrahlung" if any(not intervals.empty for intervals in beam_intervals.values()) else "PV-Messwerte"
            stage_progress("fit", 100 * (number-1) // len(MEASURED), message, source=source)
        else:
            progress(85 + int(13 * (number-1) / len(MEASURED)), message)
        by_basis = {name: dict(confirmed_transmission(spool.combine((name, scope)),
                      minimum_days=5 if name == "archive" else 3))
                    for name in beam_intervals if (name, scope) in spool.offsets}
        observed_factors = by_basis.get("station", {}) | by_basis.get("satellite", {})
        factors = by_basis.get("archive", {}) | observed_factors
        beam_model = {"beam_transmission": sorted(factors.items()),
                      "observed_beam_cells": sorted(observed_factors),
                      "beam_cells_by_basis": {name: len(cells) for name, cells in by_basis.items()}} if factors else {}
        if scope in calibration:
            beam_model["calibration"] = calibration[scope]
        if scope in diffuse_calibration:
            beam_model["diffuse_calibration"] = diffuse_calibration[scope]
        valid = spool.combine(("confirmed", scope))
        scope_windows = int(eligible[scope].sum())
        if weighted_quarters[scope]:
            used = pd.DatetimeIndex(list(weighted_quarters[scope]))
            scope_windows = len(eligible.index[eligible[scope]].union(used))
        if len(valid) < 500 or scope_windows < 20:
            del valid
            if scope in previous:
                profile["strings"][scope] = previous[scope].copy()
            elif beam_model.get("beam_transmission") or beam_model.get("diffuse_calibration"):
                profile["strings"][scope] = beam_model
            continue
        dates = training_dates[scope]
        candidates = spool.combine(("candidates", scope))
        observed_sky = spool.combine(("observed_sky", scope))
        matrix, measured_days, raised, restored, protected = day_grid(
            valid, candidates, observed_sky, roof_kwp=spec["geometry"]["kwp"])
        del candidates, observed_sky
        applied_quarters.update(weighted_quarters[scope])
        profile["strings"][scope] = {
            "training_periods": scope_windows,"training_minutes":len(valid),
            "training_days":len(dates),"first_training_day":str(min(dates)),
            "last_training_day":str(max(dates)),
            "tiles":{"measured_calendar_days":measured_days,"higher_observed_points":raised,
                     "supported_valley_points":restored,"verified_shadow_points":protected,
                     "power_w":matrix.tolist(),"twilight_w":twilight_profile(spool.combine(("twilight", scope)))}
        }
        if weighted_quarters[scope]:
            profile["strings"][scope]["clear_report_days"] = sorted({
                stamp.tz_convert(TZ).date().isoformat() for stamp in weighted_quarters[scope]
            })
        tiles = profile["strings"][scope]["tiles"]
        reported_rows = valid.loc[valid.reported] if "reported" in valid else valid.iloc[:0]
        ordinary_rows = valid.loc[~valid.reported] if "reported" in valid else valid
        tiles["independent_minutes"] = encode_anchors(ordinary_rows)
        coverage = support_grid(ordinary_rows)
        if not has_weather_context:
            # PV alone can teach a provisional shape, including persistent
            # cloud effects that look like the strongest reading in a short record.
            coverage = np.minimum(coverage, 60)
        if not reported_rows.empty:
            explicit = support_grid(reported_rows, radius=REPORT_INFLUENCE_DAYS-1)
            coverage = np.clip(coverage.astype(int) + explicit, 0, 100)
        tiles["coverage_pct"] = coverage.tolist()
        if "irradiance_confirmed" in valid:
            tiles["irradiance_coverage_pct"] = support_grid(valid.loc[valid["irradiance_confirmed"]]).tolist()
        profile["strings"][scope].update(beam_model)
        logging.info("%s: %s sonnige PV-Minuten an %s Tagen",scope,len(valid),len(dates))
        del valid, matrix
    if reported is not None:
        counts = {}
        for quarter in applied_quarters:
            day = quarter.tz_convert(TZ).date().isoformat()
            counts[day] = counts.get(day, 0) + 1
        profile["clear_report_quarters"] = counts
    if stage_progress:
        stage_progress("fit", 100)
    return profile


def stored_profile():
    return read_profile(PROFILE)


def empty_profile():
    return {"published": pd.Timestamp.now(tz="UTC").isoformat(),
            **PROFILE_VERSION_FIELDS, "strings": {}}


def planned_training_stages(config):
    stages = {"prepare": ("Quellen für das Schattenprofil prüfen", "", 2),
              "pv_quarters": ("PV-Viertelstundenwerte laden", "InfluxDB", 15)}
    if config.get("use_training_weather", True):
        stages["era5"] = ("Historisches Wetter laden", "Open-Meteo (ERA5)", 12)
    provider = (config.get("training_station") or {}).get("provider")
    if provider == "satellite":
        stages["observations"] = ("Satellitenstrahlung am Anlagenstandort laden", "Satellitenarchiv", 12)
    elif provider:
        source = {"dwd": "DWD", "geosphere": "GeoSphere Austria", "meteoswiss": "MeteoSchweiz",
                  "csv": "CSV-Datei"}[provider]
        stages["observations"] = ("Stationsmessungen laden", source, 12)
    if config.get("terrain_horizon"):
        stages["terrain"] = ("Gespeicherten Geländehorizont verwenden", "PVGIS", 1)
    stages.update(windows=("Sonnige Messfenster erkennen", "PV-Messwerte", 6),
                  pv_minutes=("PV-Minutenwerte und Kalibrierung", "InfluxDB", 43),
                  fit=("Schattenprofile je String berechnen", "PV-Messwerte", 18),
                  save=("Fertiges Schattenprofil speichern", "", 2))
    return stages


def train(force=False, *, day=None, checks=(), report=lambda outcomes: None,
          reports=None, report_outcome=lambda outcomes: None, publish=None):
    started = time.monotonic()
    now = pd.Timestamp.now(tz="UTC")
    report_directory = clear_report_directory(CFG)
    reports = load_reports(report_directory) if reports is None else reports
    spans = clear_report_spans(reports, now)
    existing = stored_profile()
    old_reports = existing.get("clear_reports", {})
    removed = {day for day, stop in old_reports.items() if reports.get(day, "") < stop}
    compatible = compatible_training_entries(existing, CFG)
    previous = compatible if profile_version_matches(existing) else {}
    affected = {scope for scope, entry in previous.items() if removed.intersection(entry.get("clear_report_days", ()))}
    previous = {scope:entry for scope, entry in previous.items() if scope not in affected}
    fallback = {**existing, "strings": compatible} if compatible else empty_profile()
    first_run = not compatible
    signature = training_signature(CFG)
    percent = 0
    stage = None
    stages = planned_training_stages(CFG)
    order = tuple(stages)
    total_weight = sum(item[2] for item in stages.values())

    def progress(step, message, status="running"):
        nonlocal percent
        percent = max(percent, step)
        logging.getLogger("wattmorgen.training").log(
            logging.ERROR if status == "error" else logging.WARNING if status == "waiting" else logging.INFO,
            "%s %% · %s", percent, message)
        atomic_json(STATE / "training-progress.json", {
            "pid":os.getpid(), "status":status, "percent":percent, "message":message,
            "initial":first_run, "seconds":int(time.monotonic()-started),
            "stage":stage,
        })

    def stage_progress(key, complete, message=None, *, source=None):
        nonlocal stage
        label, default_source, weight = stages[key]
        index = order.index(key)
        if stage and stage["id"] == key:
            complete = max(complete, stage["percent"])
            default_source = stage["source"]
        stage = {"id":key, "number":index+1, "total":len(order), "percent":complete,
                 "label":label, "source":default_source if source is None else source}
        finished = sum(stages[earlier][2] for earlier in order[:index])
        progress((100 * finished + complete * weight) // total_weight, message or label)

    stage_progress("prepare", 0)
    try:
        stage_progress("prepare", 100)
        station = CFG.get("training_station")
        input_options = {"through":day[1]} if day is not None else {}
        rows, met = training_inputs(refresh_pv=force, stage_progress=stage_progress, **input_options)
        recent = rows.iloc[:0]
        archive_end = now.normalize() - pd.Timedelta(days=6)
        if day is not None and station and met is not None:
            recent_first = max(archive_end, pd.Timestamp(CFG["train_from"], tz="UTC"))
            if recent_first < day[1]:
                recent = actual(recent_first, day[1], "15m", train=True)
                recent.index += HALF_QUARTER
        all_rows = pd.concat([rows, recent]) if not recent.empty else rows
        covered_through = day[1] if day is not None else now.normalize()
        if met is not None and (day is None or not station):
            covered_through = min(covered_through, archive_end)
        manual_parts = []
        for first, stop in spans.values():
            first = max(first, covered_through.ceil("15min"))
            if first < stop:
                extra = actual(first, stop, "15m", train=True)
                if not extra.empty:
                    manual_parts.append(extra.set_axis(extra.index + HALF_QUARTER))
        if manual_parts:
            all_rows = pd.concat([all_rows, *manual_parts]).sort_index()
        if all_rows.empty:
            report({})
            report_outcome({key: (recent_day_ready(*span, all_rows, None, use_observations=False), 0)
                            for key, span in spans.items()})
            message = ("Startprofil aktiv. Warte auf historische PV-Messwerte." if met is None else
                       "Startprofil aktiv. Warte auf Messdaten im Wetterarchiv.")
            progress(100, message, "waiting")
            return fallback
        references = ["Open-Meteo (ERA5)"] if met is not None and not met.empty else []
        observations = None
        satellite = (station or {}).get("provider") == "satellite"
        if station:
            stage_progress("observations", 0)
            try:
                observation_start = all_rows.index[0]-HALF_QUARTER
                observation_stop = day[1] if day is not None else all_rows.index[-1]+HALF_QUARTER
                if manual_parts:
                    observation_stop = max(observation_stop, all_rows.index[-1]+HALF_QUARTER)
                observations = station_weather.observations(station, observation_start, observation_stop, config=CFG)
            except (OSError, ValueError, KeyError) as error:
                if satellite:
                    logging.warning("Satellitenstrahlung fürs Training nicht verfügbar: %s", error)
                    if compatible and existing.get("satellite_samples"):
                        progress(100, "Satellitenstrahlung fehlt. Vorhandenes Schattenprofil bleibt aktiv.", "waiting")
                        return fallback
                    logging.info("Schattentraining verwendet die übrigen verfügbaren Messdaten")
                elif met is None:
                    raise RuntimeError("Stationsdaten fürs Training konnten nicht geladen werden.") from error
                else:
                    logging.warning("Trainingswetterstation konnte nicht geladen werden: %s", error)
            if observations is not None and not observations.empty:
                references.append(stages["observations"][1])
            stage_progress("observations", 100)
        if CFG.get("terrain_horizon"):
            stage_progress("terrain", 0)
            normalise_horizon(CFG["terrain_horizon"], CFG["latitude"], CFG["longitude"])
            references.append("PVGIS")
            stage_progress("terrain", 100)
        stage_progress("windows", 0, source=" · ".join(["PV-Messwerte", *references]))
        observed_counts = ({} if met is None and not station else {key: int(count) for key, count in
                           (station_weather.empty() if observations is None else observations)[
                               list(station_weather.RANGES)].count().items()})
        satellite_counts = (observations.groupby("source").size().to_dict()
                            if satellite and observations is not None else {})
        thermal = None
        thermal_failed = False
        if not recent.empty:
            history = measure_training_quality(all_rows)
            trustworthy = sunny_intervals(observations, POSITION)
            new_sun = trustworthy.loc[trustworthy.index >= recent_first]
            if rows.empty:
                selected = pd.DataFrame(False, index=recent.index[:0], columns=STRING_IDS)
                candidates = twilight_valid = selected
            else:
                _, _, selected, candidates, twilight_valid, _ = training_selection(
                    rows, met, observations, history=history)
            if not new_sun.empty:
                try:
                    thermal = recent_training_weather(recent_first, day[1])
                    confirmed = recent_training_selection(recent, history, observations, thermal, new_sun)
                except (OSError, ValueError, KeyError) as error:
                    logging.warning("Aktuelle Temperaturen, Wind oder Schneehöhe fürs Training fehlen: %s", error)
                    thermal_failed = True
                else:
                    selected = pd.concat([selected, confirmed])
                    candidates = pd.concat([candidates, confirmed])
                    twilight_valid = pd.concat([twilight_valid, confirmed])
                    recent_met = thermal.reindex(columns=["ghi", "dni", "dhi", "temp", "wind", "snow", "cloud_cover"])
                    met = pd.concat([met, recent_met]).sort_index() if not met.empty else recent_met
                    references.append("Open-Meteo · Temperatur, Wind und Schnee")
                    logging.info("Bestätigte neue Sonnenfenster nach ERA5 · %s", eligible_end(confirmed))
        elif manual_parts:
            history = measure_training_quality(all_rows)
            if rows.empty:
                selected = pd.DataFrame(False, index=all_rows.index[:0], columns=STRING_IDS)
                candidates = twilight_valid = selected
                trustworthy = sunny_intervals(observations, POSITION)
            else:
                _, _, selected, candidates, twilight_valid, trustworthy = training_selection(
                    rows, met, observations, history=history)
        else:
            _, history, selected, candidates, twilight_valid, trustworthy = training_selection(rows, met, observations)
        manual = None
        report_windows = {}
        if spans:
            recent_spans = [(max(archive_end, first), stop) for first, stop in spans.values() if stop > archive_end]
            if (met is not None and recent_spans and
                    (thermal is None or thermal.empty or thermal.index[-1] < max(end for _, end in recent_spans))):
                try:
                    fresh_thermal = recent_training_weather(min(first for first, _ in recent_spans),
                                                            max(end for _, end in recent_spans))
                except (OSError, ValueError, KeyError) as error:
                    logging.info("Temperatur und Schnee für Schönwettermeldung nicht verfügbar: %s", error)
                else:
                    thermal = fresh_thermal if thermal is None else thermal.combine_first(fresh_thermal)
            manual = reported_training_selection(all_rows, history, spans, met, thermal, measured_sun=trustworthy)
            report_windows = {scope: [int(stamp.timestamp()) for stamp in manual.index[manual[scope]]]
                              for scope in manual}
            report_outcome({
                key: (recent_day_ready(first, stop, all_rows, None, use_observations=False),
                      int(manual.loc[(manual.index >= first) & (manual.index < stop)].any(axis=1).sum()))
                for key, (first, stop) in spans.items()
            })
            references.append("Bestätigte Schönwettermeldung")
        outcomes = {}
        for first, stop in checks:
            local_date = first.tz_convert(TZ).date()
            first = max(first, pd.Timestamp(CFG["train_from"], tz="UTC"))
            day_thermal = thermal if stop > archive_end else None
            ready = not (stop > archive_end and (thermal_failed or (met is not None and not station)))
            ready &= recent_day_ready(first, stop, all_rows, observations, day_thermal,
                                      use_observations=bool(station))
            samples = selected.loc[(selected.index >= first) & (selected.index < stop)]
            windows = int(samples.any(axis=1).sum())
            outcomes[local_date] = (ready, windows)
            logging.info("Trainingsprüfung %s · %s geeignete Viertelstunden · %s", local_date, windows,
                         "vollständig" if ready else "Messdaten ausstehend")
        report(outcomes)
        recent_ready = all(ready for ready, _ in outcomes.values())
        windows = recent_window_keys(selected, candidates, archive_end - pd.Timedelta(days=3))
        new_window = day is not None and has_new_windows(windows, existing.get("recent_windows", {}))
        stage_progress("windows", 100, source=" · ".join(["PV-Messwerte", *references]))
        names = {source["id"]:source["name"] for source in MEASURED}
        for event in history.events:
            reason = {"duplicate_power": "fast identische Messreihen",
                      "implausible_power": "unplausible Leistung",
                      "inconsistent_roof_power": "anhaltend zu hohe Leistung für die Modulfläche"}[event["reason"]]
            logging.getLogger("wattmorgen.training").warning(
                "PV-Messwerte vom Training ausgeschlossen · %s · %s · %s bis %s · %s Viertelstunden",
                reason, ", ".join(names[scope] for scope in event["scopes"]),
                event["from"], event["through"], event["samples"])
        if (not force and not profile_needs_training(existing, CFG)
                and not new_window
                and old_reports == reports
                and existing.get("clear_report_windows", {}) == report_windows
                and (day is not None or (existing.get("station_samples") == observed_counts
                                         and existing.get("satellite_samples", {}) == satellite_counts))
                and existing.get("eligible_end") == eligible_end(selected)
                and existing.get("candidate_end") == eligible_end(candidates)):
            message = ("Schattenprofil aktuell. Keine neuen geeigneten Messfenster." if recent_ready else
                       "Warte auf vollständige Messdaten für die nächste Trainingsprüfung.")
            progress(100, message, "done" if recent_ready else "waiting")
            return existing
        start = pd.Timestamp(CFG["train_from"],tz="UTC")
        stop = all_rows.index[-1].floor("15min") + pd.Timedelta(minutes=15)
        stage_progress("pv_minutes", 0, source=" · ".join(["InfluxDB", *references]))
        monthly_data = minute_measurements(start, stop, refresh_pv=force, stage_progress=stage_progress)
        months = (history.minutes(frame) for frame in monthly_data)
        profile = build_profile(all_rows, selected, months, candidates, twilight_valid=twilight_valid,
                                previous=previous, weather_hourly=met, observations=observations,
                                trustworthy=trustworthy, stage_progress=stage_progress,
                                month_count=len(month_windows(start, stop)), reported=manual)
        profile["history_quality"] = list(history.events)
        if not profile["strings"] and not affected:
            progress(100, "Startprofil aktiv. Warte auf geeignete sonnige Messdaten.", "waiting")
            return fallback
        stage_progress("save", 0)
        inputs = training_source_signatures(CFG)
        incomplete = [scope for scope in inputs if "power_w" not in profile["strings"].get(scope, {}).get("tiles", {})]
        profile.update(training_signature=signature, training_sources=inputs, station_samples=observed_counts,
                       recent_windows=windows)
        if (correction_signature := manual_shade_signature(CFG)) is not None:
            profile["manual_shade_signature"] = correction_signature
        if reports or old_reports:
            profile.update(clear_reports=reports, clear_report_windows=report_windows)
        if incomplete:
            profile["incomplete_strings"] = incomplete
        if satellite:
            profile["satellite_samples"] = satellite_counts
        if met is not None:
            profile["temperature_reference_c"] = 25
        if publish is None:
            unchanged = load_reports(report_directory) == reports
            if unchanged:
                atomic_json(PROFILE,profile)
        else:
            unchanged = publish(profile)
        if not unchanged:
            progress(100, "Schönwettermeldungen wurden während des Trainings geändert.", "waiting")
            return fallback
        stage_progress("save", 100)
        if incomplete:
            progress(100, "Schattenprofil teilweise gelernt. Fehlende Strings verwenden das Startprofil.", "waiting")
        else:
            progress(100, "Schattenprofil fertig", "done")
        return profile
    except Exception as error:
        progress(percent, str(error), "error")
        raise


def prediction_curves(weather, profile, clear=False, *, use_climate=True, clear_interval_minutes=1):
    return power_curves(sun_data(weather.index), model_entries(CFG, profile), POSITION, TZ,
                        profile.get("shade_overrides"), None if clear else weather, profile.get("shade_periods"),
                        terrain_horizon=CFG.get("terrain_horizon"),
                        climate=(lambda times: local_weather(times, CFG)) if use_climate else None,
                        manual_context=(CFG, STATE), clear_interval_minutes=clear_interval_minutes)


def predict(weather, profile, clear=False, *, use_climate=True):
    measured_sun, expected, _, _ = prediction_curves(weather, profile, clear, use_climate=use_climate)
    return measured_sun, expected
