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

"""Read the learned minute profile and superimpose local manual corrections."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
from scipy.interpolate import PchipInterpolator

from shade_settings import annual_day, compatible_training_entries, site_directory
from beam_shade import diffuse_scale, guard_attenuation_islands, transmission_at
from terrain_horizon import crossing_minutes, direct_visibility
from climate_reference import local_weather
from clear_report_projection import REPORT_INFLUENCE_DAYS, report_adjustment, report_taper
from manual_shade import exact_anchors, nearest_anchors, recorded_watts
from start_profile import MINUTES_PER_QUARTER, limit_inverter_power, physical_components, thermal_factor

MINUTES = 1440
MONTH_STARTS = np.array([0,31,60,91,121,152,182,213,244,274,305,335])
FADE_MINUTES = 30
TWILIGHT_EDGES = np.arange(-4,7.5,.5)
TWILIGHT_MIDDLE = (TWILIGHT_EDGES[:-1]+TWILIGHT_EDGES[1:])/2


def calendar_days(index, timezone):
    local = index.tz_convert(timezone)
    return MONTH_STARTS[local.month.to_numpy() - 1] + local.day.to_numpy() - 1


def solar_minutes(sun, longitude):
    utc = sun.index.tz_convert("UTC")
    minutes = utc.hour.to_numpy()*60 + utc.minute.to_numpy() + utc.second.to_numpy()/60
    return (minutes + 4*longitude + sun["equation_of_time"].to_numpy()) % MINUTES


def learned_power(sun, tiles, position, timezone, twilight=None):
    days = calendar_days(sun.index, timezone)
    solar = solar_minutes(sun, position.longitude)
    minute = solar - .5
    left = np.floor(minute).astype(int) % MINUTES
    fraction = minute - np.floor(minute)
    power = tiles[days,left] * (1-fraction) + tiles[days,(left+1)%MINUTES] * fraction
    elevation = sun["elevation"].to_numpy()
    power = np.where(elevation > 0, power, 0)
    if twilight is None:
        return power
    twilight = np.asarray(twilight,dtype=float)
    use = elevation < 7
    adjacent = np.interp(elevation[use],TWILIGHT_MIDDLE,np.arange(len(TWILIGHT_MIDDLE)))
    left = np.floor(adjacent).astype(int)
    right = (left+1).clip(max=len(TWILIGHT_MIDDLE)-1)
    frac = adjacent-left
    dawn = (solar[use]>=720).astype(int)
    sampled = twilight[days[use],dawn,left]*(1-frac)+twilight[days[use],dawn,right]*frac
    weight = ((elevation[use]-4)/3).clip(0,1)
    daylight_ramp = ((elevation[use]+4)/.75).clip(0,1)
    power[use] = sampled*daylight_ramp*(1-weight)+power[use]*weight
    return power


def anchor_times(day, points, timezone):
    midnights = pd.DatetimeIndex([f'{day} {point["time"]}' for point in points])
    return midnights.tz_localize(timezone, ambiguous=False, nonexistent="NaT").tz_convert("UTC")


def adjustment_knots(minutes, deltas, *, connect=False):
    # Connect nearby anchors. Longer gaps revert to the learned profile.
    knots = []
    for index, (minute, delta) in enumerate(zip(minutes, deltas)):
        if index == 0 or (not connect and minute - minutes[index-1] > 2*FADE_MINUTES):
            knots.append((minute-FADE_MINUTES, 0))
        knots.append((minute, delta))
        if index == len(minutes)-1 or (not connect and minutes[index+1]-minute > 2*FADE_MINUTES):
            knots.append((minute+FADE_MINUTES, 0))
    return np.asarray(knots).T


def apply_overrides(sun, position, timezone, base, anchors_for, twilight, overrides, *,
                    connect=False, model=None, normalize=None):
    if not overrides or sun.empty:
        return base
    local = sun.index.tz_convert(timezone)
    days = local.date
    corrected = base.copy()
    earliest = TWILIGHT_EDGES[0] if twilight is not None else 0
    known = exact_anchors(model or {})
    measured = known.any(axis=0) if known is not None else None
    learned = "power_w" in (model or {}).get("tiles", {})
    samples = {}

    def gather(day):
        if day in samples:
            return samples[day]
        points = overrides.get(day.strftime("%m-%d"), ())
        if not points:
            return None
        times = anchor_times(day, points, timezone)
        usable = ~times.isna()
        if not usable.any():
            return None
        anchor_sun = position.get_solarposition(times[usable])
        points = [point for point, valid in zip(points, usable) if valid]
        daylight = anchor_sun["elevation"].to_numpy() > earliest
        if not daylight.any():
            return None
        anchor_sun = anchor_sun.loc[daylight]
        points = [point for point, valid in zip(points, daylight) if valid]
        minutes = solar_minutes(anchor_sun, position.longitude)
        slots = np.floor(minutes).astype(int)
        if normalize:
            watts, certainty = normalize(points, anchor_sun)
        else:
            watts, certainty = [point["w"] for point in points], [point.get("certainty", 1.) for point in points]
        background = measured[slots] if measured is not None else learned
        delta = report_adjustment(watts, anchors_for(anchor_sun), has_background=background, certainty=certainty)
        samples[day] = minutes, slots, delta
        return samples[day]

    solar_clock = solar_minutes(sun, position.longitude)
    for day in pd.unique(days):
        same_day = days == day
        coordinates = solar_clock[same_day]
        total, weights = np.zeros_like(coordinates), np.zeros_like(coordinates)
        own, own_mask = total.copy(), weights.astype(bool)
        for offset in range(1 - REPORT_INFLUENCE_DAYS, REPORT_INFLUENCE_DAYS):
            neighbor = day - timedelta(days=offset)
            sample = gather(neighbor)
            if sample is None:
                continue
            minutes, slots, deltas = sample
            if offset:
                edge = nearest_anchors(known, annual_day(neighbor.strftime("%m-%d")),
                                       slots, int(np.sign(offset)))
                taper = report_taper(abs(offset), edge)
            else:
                taper = np.ones_like(minutes)
            order = np.argsort(minutes)
            positions, changes = adjustment_knots(minutes[order], (deltas * taper)[order], connect=connect)
            _, strengths = adjustment_knots(minutes[order], taper[order], connect=connect)

            def sample_curve(values):
                if connect:
                    return np.nan_to_num(PchipInterpolator(positions, values, extrapolate=False)(coordinates))
                return np.interp(coordinates, positions, values, left=0, right=0)

            change, weight = sample_curve(changes), sample_curve(strengths)
            if offset:
                total += change
                weights += weight
            else:
                own, own_mask = change, weight > 0
        adjusted = np.where(own_mask, own, total / weights.clip(min=1))
        corrected[same_day] = np.maximum(0, base[same_day] + adjusted)
    return np.where(sun["elevation"].to_numpy() > earliest,corrected,base)


def period_points(periods, normalize=None):
    result = {}
    for period in periods:
        start = annual_day(period["first"])
        span = (annual_day(period["last"]) - start) % 366
        start_points, end_points = period["at_start"], period["at_end"]
        if normalize is not None:
            start_points = normalize(period["first"], start_points)
            end_points = normalize(period["last"], end_points)
        for elapsed in range(span + 1):
            month_day = (date(2000, 1, 1) + timedelta(days=(start + elapsed) % 366)).strftime("%m-%d")
            fraction = elapsed / span
            points = []
            for first, last in zip(start_points, end_points):
                minutes = [int(point["time"][:2])*60 + int(point["time"][3:]) for point in (first, last)]
                minute = int(np.floor(minutes[0] + fraction*(minutes[1] - minutes[0]) + .5))
                power = first["w"] + fraction*(last["w"] - first["w"])
                point = {"time": f"{minute//60:02d}:{minute%60:02d}", "w": power}
                if "certainty" in first or "certainty" in last:
                    point["certainty"] = (1-fraction)*first.get("certainty", 1.) + fraction*last.get("certainty", 1.)
                points.append(point)
            result[month_day] = points
    return result


def model_entries(config, profile):
    learned = compatible_training_entries(profile, config)
    version = profile.get("profile_version", 0)
    return {source["id"]: {**learned.get(source["id"], {}),
                           "geometry": source.get("geometry"),
                           "measured_clear_priority": isinstance(version, int) and version >= 12,
                           "temperature_normalized": profile.get("temperature_reference_c") == 25}
            for source in config["strings"] if source.get("geometry") or source["id"] in learned}


def learned_fraction(sun, model, position, timezone):
    tiles = model.get("tiles", {})
    if "power_w" not in tiles:
        return np.zeros(len(sun))
    if not model.get("geometry") or "coverage_pct" not in tiles:
        return np.ones(len(sun))
    coverage = np.asarray(tiles["coverage_pct"], dtype=float)
    days = calendar_days(sun.index, timezone)
    quarter = solar_minutes(sun, position.longitude) / MINUTES_PER_QUARTER - .5
    left = np.floor(quarter).astype(int).clip(0, coverage.shape[1]-1)
    frac = (quarter - left).clip(0, 1)
    right = (left+1).clip(max=coverage.shape[1]-1)
    return (coverage[days, left]*(1-frac) + coverage[days, right]*frac) / 100


def baseline(sun, model, position, timezone, calculated, weight, clear_weather=None):
    tiles = model.get("tiles", {})
    if "power_w" not in tiles:
        return calculated.to_numpy()
    learned = learned_power(sun, np.asarray(tiles["power_w"]), position, timezone, tiles.get("twilight_w"))
    if model.get("temperature_normalized") and model.get("geometry"):
        radiation = position.get_clearsky(sun.index, solar_position=sun)
        ambient, wind = (20, 1) if clear_weather is None else (clear_weather["temp"], clear_weather["wind"])
        learned *= thermal_factor(sun, model["geometry"], radiation, ambient, wind).to_numpy()
    if calculated is None:
        return learned
    return learned*weight + calculated.to_numpy()*(1-weight)


def weather_power(value, clear_beam, clear_diffuse, beam, diffuse, *, direct_surplus=False):
    """Apply local shade to direct sunlight before reducing diffuse light."""
    clear_total = clear_beam + clear_diffuse
    # A deficit in measured clear-sky power first removes direct sunlight.
    # Limit clear-sky surplus by available roof irradiance and, in forecasts,
    # by the direct component. Diffuse light alone cannot carry this surplus.
    surplus = (value - clear_total).clip(lower=0)
    surplus_share = (beam + diffuse).div(clear_total.where(clear_total > 0)).clip(0, 1)
    if direct_surplus:
        beam_ratio = beam.div(clear_beam.where(clear_beam > 0)).clip(0, 1).fillna(0)
        surplus_share = np.minimum(surplus_share, beam_ratio)
    remaining_diffuse = value.clip(upper=clear_diffuse)
    beam_share = (value - remaining_diffuse).div(clear_beam.where(clear_beam > 0))
    diffuse_share = remaining_diffuse.div(clear_diffuse.where(clear_diffuse > 0))
    return (beam * beam_share.clip(0, 1).fillna(1)
            + diffuse * diffuse_share.clip(0, 1).fillna(1)
            + surplus * surplus_share.fillna(0))


def terrain_baseline(values, diffuse, visible):
    if diffuse is None or visible is None:
        return values
    return np.where(visible.to_numpy(), values, np.minimum(values, diffuse.to_numpy()))


def beam_projection(sun, model, position, timezone, cells, observed_cells, coverage, horizon):
    factor, weight = transmission_at(sun, cells)
    observed = transmission_at(sun, observed_cells)[1] if observed_cells else None
    tiles = model.get("tiles", {})
    if observed is not None and model.get("measured_clear_priority") and {"power_w", "coverage_pct"}.issubset(tiles):
        watts = None

        def watt_reference(sample_sun):
            nonlocal watts
            if watts is None:
                watts = np.asarray(tiles["power_w"])
            measured = learned_power(sample_sun, watts, position, timezone, tiles.get("twilight_w"))
            return measured, learned_fraction(sample_sun, model, position, timezone)

        factor = guard_attenuation_islands(sun, position, horizon, cells, factor, weight, observed,
                                           coverage, watt_reference)
    return factor, weight, observed


def blend_clear_power(learned, beam, diffuse, transmission, beam_weight, support, *, measured_priority,
                      observed_cells=None, diffuse_calibrated=False):
    """Use solar-position cells where confirmed watt measurements are sparse."""
    total = beam.to_numpy() + diffuse.to_numpy()
    share = np.divide(beam, total, out=np.zeros_like(total), where=total > 0)
    # When a roof turns away from the sun, gaps in supported beam cells
    # should have progressively less influence on its diffuse-light tail.
    direct_confidence = (share / .8).clip(0, 1)
    clear_weight = beam_weight * (1 - support) if measured_priority else beam_weight
    clear_weight = clear_weight * direct_confidence
    physical = beam.to_numpy() * transmission + diffuse.to_numpy()
    if observed_cells is not None:
        # Repeated, measured beam attenuation can diagnose a disagreement
        # that a count of learned watt samples alone cannot resolve.
        upper = physical * 1.25
        disagreement = ((learned - upper) / (physical + 30)).clip(0, .85)
        clear_weight = np.maximum(clear_weight, observed_cells * direct_confidence * (1 - transmission) * disagreement)
    if diffuse_calibrated:
        clear_weight = np.maximum(clear_weight, ((.20 - share) / .20).clip(0, .75))
    return learned * (1 - clear_weight) + physical * clear_weight


def calibrated_diffuse_power(diffuse, models, weather=None):
    for scope in diffuse:
        model = models[scope]
        if calibration := model.get("diffuse_calibration"):
            generic = model.get("calibration", {}).get("gain", 1.)
            if not isinstance(generic, (int, float)) or not .85 <= generic <= 1.15:
                generic = 1.
            diffuse[scope] *= diffuse_scale(calibration, weather, default=generic) / generic
    return diffuse


def power_curves(sun, models, position, timezone, overrides=None, weather=None, periods=None, *, terrain_horizon=None,
                 report_preview=None, climate=None, manual_context=None, clear_interval_minutes=1):
    """Return clear power, weather power and source fractions at the given interval centres."""
    roofs = {scope: model["geometry"] for scope, model in models.items() if model.get("geometry")}
    for scope, roof in roofs.items():
        gain = models[scope].get("calibration", {}).get("gain", 1.)
        if isinstance(gain, (int, float)) and .85 <= gain <= 1.15:
            roofs[scope] = {**roof, "kwp": roof["kwp"] * gain}
    # Keep the forecast's shade transfer basis independent of display climate.
    clear_weather = climate(sun.index) if weather is None and climate is not None else None
    direct_clear, clear_diffuse = physical_components(
        sun, position, roofs, clip_inverter=False, clear_weather=clear_weather)
    estimated_diffuse = calibrated_diffuse_power(clear_diffuse.copy(), models)
    visible = direct_visibility(sun, terrain_horizon) if terrain_horizon else None
    clear_beam = direct_clear.mul(visible, axis=0) if visible is not None else direct_clear
    calculated = clear_beam + clear_diffuse
    if weather is not None:
        fallback = climate(sun.index)["temp"] if climate is not None and weather["temp"].isna().any() else 20
        direct_weather, diffuse = physical_components(
            sun, position, roofs, weather, clip_inverter=False, fallback_temperature=fallback)
        measured_diffuse = calibrated_diffuse_power(diffuse.copy(), models, weather)
        radiation_ratio = weather.dhi.div(weather.ghi.where(weather.ghi.gt(0))).fillna(0)
        overcast = ((radiation_ratio - .85) / .12).clip(0, 1)
        beam = direct_weather.mul(visible, axis=0) if visible is not None else direct_weather

    clear, expected, learned, manual = {}, {}, {}, {}
    for scope, model in models.items():
        weight = learned_fraction(sun, model, position, timezone)
        roof_power = calculated.get(scope)
        watts = baseline(sun, model, position, timezone, roof_power, weight, clear_weather)
        if report_preview is not None and scope in report_preview:
            watts = watts + report_preview[scope] * np.maximum(weight, 1/3)
        legacy = terrain_baseline(watts, clear_diffuse.get(scope), visible)
        cells = model.get("beam_transmission") if scope in roofs else None
        independent_cells = set(model.get("observed_beam_cells", ()))
        measured_cells = [(cell, value) for cell, value in (cells or ()) if cell in independent_cells]
        transmission, beam_weight, observed_weight = beam_projection(
            sun, model, position, timezone, cells, measured_cells, weight, terrain_horizon)
        measured_priority = model.get("measured_clear_priority", False)
        diffuse_calibrated = "clear" in model.get("diffuse_calibration", {})
        base = legacy
        if cells or diffuse_calibrated:
            base = blend_clear_power(legacy, clear_beam[scope], estimated_diffuse[scope], transmission, beam_weight,
                                     weight, measured_priority=measured_priority, observed_cells=observed_weight,
                                     diffuse_calibrated=diffuse_calibrated)
        correction = (overrides or {}).get(scope)
        periods_for_scope = (periods or {}).get(scope, [])
        normalize = None
        if manual_context and not sun.empty and (correction or periods_for_scope):
            climate_config, climate_state = manual_context

            def clear_reference(index):
                if clear_weather is None:
                    return pd.DataFrame({"temp": 20., "wind": 1.}, index=index)
                return climate(index)

            def normalize(points, anchor_sun):
                return recorded_watts(points, anchor_sun, roofs.get(scope), position,
                                      climate_config, climate_state, clear_reference)

            def normalize_endpoints(month_day, points):
                year = sun.index[0].tz_convert(timezone).year
                try:
                    target = date.fromisoformat(f"{year}-{month_day}")
                except ValueError:
                    target = date.fromisoformat(f"2000-{month_day}")
                times = anchor_times(target, points, timezone)
                if times.isna().any():
                    return points
                watts, certainty = normalize(points, position.get_solarposition(times))
                return [{**point, "w": power, "certainty": quality}
                        for point, power, quality in zip(points, watts, certainty)]
        recurring = period_points(periods_for_scope, normalize_endpoints if normalize else None)
        twilight = model.get("tiles", {}).get("twilight_w")
        value = base
        if correction or recurring:
            def at_anchors(anchor_sun):
                anchor_weather = climate(anchor_sun.index) if clear_weather is not None else None
                anchor_beam, anchor_diffuse = physical_components(
                    anchor_sun, position, roofs, clip_inverter=False, clear_weather=anchor_weather)
                anchor_estimated_diffuse = calibrated_diffuse_power(anchor_diffuse.copy(), models)
                anchor_visible = direct_visibility(anchor_sun, terrain_horizon) if terrain_horizon else None
                if anchor_visible is not None:
                    anchor_beam = anchor_beam.mul(anchor_visible, axis=0)
                watts = (anchor_beam+anchor_diffuse).get(scope)
                support = learned_fraction(anchor_sun, model, position, timezone)
                legacy_anchor = terrain_baseline(baseline(anchor_sun, model, position, timezone, watts, support,
                                                           anchor_weather),
                                                 anchor_diffuse.get(scope), anchor_visible)
                if not cells and not diffuse_calibrated:
                    return legacy_anchor
                factor, verified, observed_weight = beam_projection(
                    anchor_sun, model, position, timezone, cells, measured_cells, support, terrain_horizon)
                return blend_clear_power(legacy_anchor, anchor_beam[scope], anchor_estimated_diffuse[scope], factor, verified,
                                         support, measured_priority=measured_priority, observed_cells=observed_weight,
                                         diffuse_calibrated=diffuse_calibrated)

            def with_periods(anchor_sun):
                return apply_overrides(anchor_sun, position, timezone, at_anchors(anchor_sun),
                                       at_anchors, twilight, recurring, connect=True, model=model)

            value = apply_overrides(sun, position, timezone, base, at_anchors, twilight, recurring,
                                    connect=True, model=model)
            value = apply_overrides(sun, position, timezone, value, with_periods, twilight, correction,
                                    model=model, normalize=normalize)
        delta = value - base
        changed = np.abs(delta) >= .05
        clear[scope] = value
        learned[scope] = np.where(changed, 0, (weight + (1-weight)*beam_weight)*100)
        manual[scope] = changed.astype(float)*100
        if weather is not None:
            reference = value if not cells and visible is None else legacy
            estimate = weather_power(pd.Series(reference, index=sun.index),
                                     clear_beam[scope], clear_diffuse[scope],
                                     beam[scope], diffuse[scope], direct_surplus=True)
            if cells:
                physical = beam[scope]*transmission + diffuse[scope]
                estimate = estimate*(1-beam_weight) + physical*beam_weight
            if "overcast" in model.get("diffuse_calibration", {}):
                # The overcast fit is independent of the direct-light fit.
                calibrated = beam[scope]*transmission + measured_diffuse[scope]
                estimate = estimate*(1-overcast) + calibrated*overcast
            if changed.any():
                # Explicit watt edits can correct a terrain estimate for an elevated roof.
                manual_estimate = weather_power(pd.Series(value, index=sun.index), direct_clear[scope],
                                                clear_diffuse[scope], direct_weather[scope], diffuse[scope],
                                                direct_surplus=True)
                estimate = estimate.where(~changed, manual_estimate)
            expected[scope] = estimate
    clear = limit_inverter_power(pd.DataFrame(clear, index=sun.index), roofs)
    learned = pd.DataFrame(learned, index=sun.index)
    manual = pd.DataFrame(manual, index=sun.index)
    if weather is not None:
        expected = limit_inverter_power(pd.DataFrame(expected, index=sun.index), roofs)
    else:
        if terrain_horizon and clear_interval_minutes > 1 and report_preview is None and not sun.empty:
            rows, sub_sun = crossing_minutes(sun.index, clear_interval_minutes, position, terrain_horizon)
            if len(rows):
                sub_clear, _, sub_learned, sub_manual = power_curves(
                    sub_sun, models, position, timezone, overrides, periods=periods, terrain_horizon=terrain_horizon,
                    climate=climate, manual_context=manual_context)
                for frame, samples in ((clear, sub_clear), (learned, sub_learned), (manual, sub_manual)):
                    # Calculate power and its source fractions over the same minutes.
                    frame.iloc[rows] = samples.to_numpy().reshape(
                        len(rows), clear_interval_minutes, frame.shape[1]).mean(axis=1)
        expected = clear
    return clear, expected, learned, manual


def preview_times(day, timezone):
    start = pd.Timestamp(day).tz_localize(timezone, ambiguous=False, nonexistent="shift_forward")
    end = (pd.Timestamp(day)+pd.Timedelta(days=1)).tz_localize(timezone, ambiguous=False, nonexistent="shift_forward")
    return pd.date_range(start, end, freq="1min", inclusive="left").tz_convert("UTC")


def preview(profile, config, scope, day, points, periods=None):
    import pvlib
    timezone = config["timezone"]
    position = pvlib.location.Location(config["latitude"], config["longitude"], tz="UTC",
                                       altitude=config["elevation_m"])
    times = preview_times(day, timezone)
    sun = position.get_solarposition(times)
    models = model_entries(config, profile)
    if scope not in models:
        raise ValueError("Für diesen String ist noch kein gelerntes Schattenprofil verfügbar.")
    anchors = anchor_times(day, points, timezone) if points else times[:0]
    if anchors.isna().any():
        raise ValueError("Eine Uhrzeit entfällt an diesem Tag durch die Zeitumstellung.")
    model = models[scope]
    if points:
        anchor_sun = position.get_solarposition(anchors)
        twilight = model.get("tiles", {}).get("twilight_w")
        earliest = TWILIGHT_EDGES[0] if twilight is not None else 0
        night = (anchor_sun["elevation"] <= earliest).to_numpy()
        if any(is_night and point["w"] > 0 for is_night, point in zip(night, points)):
            raise ValueError("Außerhalb der Dämmerung gilt 0 W.")
    saved_overrides = config.get("shade_overrides", {})
    other_overrides = {key: value for key, value in saved_overrides.items() if key != scope}
    other_periods = {key: value for key, value in config.get("shade_periods", {}).items() if key != scope}
    terrain = config.get("terrain_horizon")
    def climate(index):
        return local_weather(index, config)

    base, _, _, _ = power_curves(sun, models, position, timezone, other_overrides, periods=other_periods,
                                   terrain_horizon=terrain, climate=climate)
    overrides = {**other_overrides, scope: {**saved_overrides.get(scope, {}), day.strftime("%m-%d"): points}}
    recurring = {**other_periods, scope: periods or []}
    corrected, _, learned, manual = power_curves(
        sun, models, position, timezone, overrides, periods=recurring, terrain_horizon=terrain, climate=climate,
        manual_context=(config, site_directory(config) if "influx" in config else None))
    local_times = times.tz_convert(timezone)
    return [[timestamp.strftime("%H:%M"), round(a, 1), round(b, 1), round(c, 1), round(d, 1)]
            for timestamp, a, b, c, d in zip(
                local_times, base[scope], corrected[scope], learned[scope], manual[scope])]
