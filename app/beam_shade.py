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

"""Learn effective transmission of direct light from matched PV and weather data."""
from itertools import combinations

import numpy as np
import pandas as pd
from pvlib.irradiance import aoi_projection

from start_profile import physical_components
from terrain_horizon import crossing_minutes, direct_visibility

AZIMUTH_CELLS = 720
DEGREES = .5
FIELDS = ["ghi", "dhi", "temp", "wind"]


def stable_intervals(observations, position, *, archive=False):
    """Match consecutive station averages or consistently clear reanalysis hours."""
    unique = ~observations.index.duplicated(keep=False)
    rows = observations.loc[unique & observations.ghi.notna() & observations.dhi.notna(), FIELDS].sort_index()
    if rows.empty:
        return rows.assign(dni=np.nan, duration=np.nan)
    sun = position.get_solarposition(rows.index)
    clear = position.get_clearsky(rows.index, solar_position=sun).ghi
    step = rows.index.to_series().diff().dt.total_seconds().div(60)
    if "duration" in observations:
        duration = observations.duration.reindex(rows.index)
        duration = duration.where(step.eq(duration) & step.shift(-1).eq(duration)
                                  & duration.eq(duration.shift()) & duration.eq(duration.shift(-1)))
    else:
        valid_step = step.eq(60) if archive else step.between(1, 15) & step.mod(1).eq(0)
        duration = step.where(step.eq(step.shift(-1)) & valid_step)
    cos = np.cos(np.radians(sun.apparent_zenith)).where(sun.elevation.ge(8))
    rows["dni"] = observations.dni.reindex(rows.index) if archive else rows.ghi.sub(rows.dhi).clip(lower=0).div(cos)
    index = rows.ghi.div(clear.where(clear.ge(100)))
    stable = (index.between(.65, 1.15) & index.diff().abs().le(.12)
              & index.diff().shift(-1).abs().le(.12)
              & rows.dni.between(160, 1150) & rows.dhi.le(rows.ghi*.60))
    if archive:
        clouds = observations.cloud_cover.reindex(rows.index).rolling(3, center=True).max()
        stable &= clouds.le(25) & index.between(.80, 1.12) & sun.elevation.ge(12)
        return rows.assign(duration=duration).loc[stable & duration.eq(60)]

    if "source" in observations:
        sources = observations.source.reindex(rows.index)
        stable &= sources.eq(sources.shift()) & sources.eq(sources.shift(-1))
    fine = duration.between(1, 15) & duration.mod(1).eq(0)
    ordinary = rows.assign(duration=duration).loc[stable & fine]

    # Keep direct-light evidence consistent with historical and nightly training.
    # Import locally because the sunlight classifier uses matched_minutes().
    from solar_training_windows import sunny_intervals

    confirmed = sunny_intervals(observations, position)
    measured = rows.loc[confirmed.index].assign(dni=confirmed.dni, duration=confirmed.duration)
    return pd.concat([ordinary.loc[~ordinary.index.isin(measured.index)], measured]).sort_index()


def roof_separation(roofs):
    """Return pairs of module planes at least 15° apart."""
    limit = np.cos(np.radians(15))
    return [(first, second) for (first, a), (second, b) in combinations(roofs.items(), 2)
            if aoi_projection(a["tilt"], a["azimuth"], b["tilt"], b["azimuth"]) < limit]


def _distinct_directions(present, pairs):
    distinct = pd.Series(False, index=present.index)
    for first, second in pairs:
        distinct |= present[first] & present[second]
    return distinct


def matched_minutes(times, intervals):
    """Map each PV minute midpoint to the station interval that contains it."""
    if intervals.empty:
        return pd.DatetimeIndex([pd.NaT] * len(times), tz=times.tz)
    mids = intervals.index.astype("datetime64[ns, UTC]")
    half = pd.to_timedelta(intervals.duration.to_numpy() / 2, unit="min")
    starts = mids - half
    stops = mids + half
    locations = np.searchsorted(starts.asi8, times.astype("datetime64[ns, UTC]").asi8, side="right") - 1
    safe = locations.clip(min=0)
    return mids.take(safe).where((locations >= 0) & (times < stops.take(safe)))


def angle_cells(sun):
    az = np.floor(sun.azimuth.to_numpy() / DEGREES + .5).astype(int) % AZIMUTH_CELLS
    el = np.floor(sun.elevation.to_numpy() / DEGREES + .5).astype(int).clip(0, 180)
    return el * AZIMUTH_CELLS + az


def calibration_samples(power, valid, sun, weather, intervals, labels, position, roofs, timezone,
                        *, terrain_horizon=None):
    """Compare well-illuminated PV readings and modeled power over whole observed intervals."""
    if not labels.notna().any():
        return {}
    direct, diffuse = physical_components(sun, position, roofs, weather, clip_inverter=False)
    visible = direct_visibility(sun, terrain_horizon) if terrain_horizon else True
    expected = direct + diffuse
    duration = intervals.duration.where(intervals.duration.le(15))
    thermal = weather[["temp", "wind"]].notna().all(axis=1)
    result = {}
    for scope, roof in roofs.items():
        bright = (visible & sun.elevation.ge(15) & direct[scope].ge(roof["kwp"] * 280)
                  & direct[scope].ge(expected[scope] * .65))
        measured = power[scope].where(valid[scope] & bright & thermal)
        ratio = measured.div(expected[scope].where(bright))
        windows = ratio.where(ratio.between(0, 1.35)).groupby(labels)
        spread = windows.quantile([.25, .50, .75]).unstack()
        enough = windows.count().ge(duration.reindex(spread.index) * .8)
        supported = enough & spread[.75].sub(spread[.25]).le(.12)
        ratios = spread.loc[supported, .50]
        azimuth = sun.azimuth.where(measured.notna()).groupby(labels).first().reindex(ratios.index)
        result[scope] = pd.DataFrame({
            "date": ratios.index.tz_convert(timezone).date,
            "sector": np.floor(azimuth / 15).astype("int16"),
            "ratio": ratios,
        })
    return result


def calibrated_gain(samples):
    """Estimate an unshaded gain only when upper readings agree across days and sun angles."""
    if samples.empty:
        return None
    daily = samples.groupby("date").ratio
    upper = daily.quantile(.80).where(daily.count().ge(3)).dropna()
    if len(upper) < 5:
        return None
    estimate = upper.quantile(.80)
    if not .78 <= estimate <= 1.18:
        return None
    # A supported day must have more than one bright interval near the envelope.
    close = samples.loc[samples.date.isin(upper.index) & samples.ratio.between(estimate-.065, estimate+.065)]
    windows = close.groupby("date").ratio.count()
    supporting = close.loc[close.date.isin(windows[windows.ge(2)].index)]
    if supporting.date.nunique() < 5 or supporting.groupby("sector").date.nunique().ge(2).sum() < 3:
        return None
    # A bright upper envelope can include thin cloud enhancement and local
    # irradiance bias. Raise the baseline only where ordinary illuminated
    # intervals from multiple sun directions also support the increase.
    if estimate > 1:
        sector_medians = samples.groupby(["sector", "date"]).ratio.median().groupby(level="sector").median()
        directional = sector_medians[sector_medians.ge(1.)]
        estimate = min(estimate, float(directional.quantile(.25))) if len(directional) >= 3 else 1.
    gain = np.clip(1 + .80 * (estimate-1), .85, 1.15)
    return {"gain": round(float(gain), 4), "days": int(supporting.date.nunique()), "intervals": len(supporting)}


def diffuse_intervals(observations):
    """Select contiguous, steady, measured sky intervals for diffuse calibration."""
    rows = observations.loc[~observations.index.duplicated(keep=False)].sort_index()
    steps = rows.index.to_series().diff().dt.total_seconds().div(60)
    duration = rows.get("duration", steps)
    stable = rows.dhi.between(45, 600) & rows.ghi.between(rows.dhi, 1250)
    stable &= duration.between(1, 15) & duration.eq(steps) & duration.eq(steps.shift(-1))
    if "source" in rows:
        stable &= rows.source.eq(rows.source.shift()) & rows.source.eq(rows.source.shift(-1))
    change = rows.dhi.diff().abs()
    tolerance = (rows.dhi * .25).clip(lower=25)
    return rows.assign(duration=duration).loc[stable & change.le(tolerance) & change.shift(-1).le(tolerance)]


def diffuse_calibration_samples(power, valid, sun, weather, intervals, labels, position, roofs,
                                timezone, *, terrain_horizon=None):
    """Use roof intervals where only diffuse and reflected light can explain power."""
    weather = weather.copy()
    cosine = np.cos(np.radians(sun.apparent_zenith)).where(sun.elevation.ge(8))
    weather["dni"] = weather.ghi.sub(weather.dhi).clip(lower=0).div(cosine).clip(upper=1250)
    direct, diffuse = physical_components(sun, position, roofs, weather, clip_inverter=False)
    if terrain_horizon:
        direct = direct.mul(direct_visibility(sun, terrain_horizon), axis=0)
    thermal = weather[["temp", "wind"]].notna().all(axis=1)
    overcast = weather.dhi.ge(weather.ghi * .85)
    samples = {}
    for scope, roof in roofs.items():
        # A shaded string cannot tell us whether direct light existed.
        eligible = (valid[scope] & thermal & sun.elevation.ge(8) & direct[scope].le(diffuse[scope]*.10)
                    & diffuse[scope].ge(roof["kwp"]*35))
        ratio = power[scope].div(diffuse[scope]).where(eligible)
        ratio = ratio.where(ratio.between(.20, 1.35))
        groups = ratio.groupby(labels)
        quartiles = groups.quantile([.25, .50, .75]).unstack()
        enough = groups.count().ge(intervals.duration.reindex(quartiles.index)*.8)
        reliable = enough & quartiles[.75].sub(quartiles[.25]).le(.18)
        medians = quartiles.loc[reliable, .50]
        samples[scope] = pd.DataFrame({
            "date": medians.index.tz_convert(timezone).date,
            "overcast": overcast.groupby(labels).all().reindex(medians.index),
            "ratio": medians,
        })
    return samples


def calibrated_diffuse(samples):
    """Fit separate diffuse gains where multiple days give consistent ratios."""
    result = {}
    for overcast, group in samples.groupby("overcast"):
        days = group.groupby("date").ratio
        valid = days.median().where(days.size().ge(3)).dropna()
        if len(valid) < 6:
            continue
        center = valid.median()
        agreement = valid.sub(center).abs().le(.14)
        if agreement.sum() < max(6, len(valid)*.65):
            continue
        # Shrink a limited sample toward the physical diffuse term.
        weight = min(.85, agreement.sum() / 15)
        gain = 1 + weight*(float(valid[agreement].median()) - 1)
        result["overcast" if overcast else "clear"] = round(float(np.clip(gain, .4, 1.18)), 4)
    return result


def diffuse_scale(calibration, weather=None, *, default=1.):
    clear = calibration.get("clear", default)
    if weather is None:
        return clear
    ratio = weather.dhi.div(weather.ghi.where(weather.ghi.gt(0))).fillna(0)
    overcast = ((ratio - .45) / .40).clip(0, 1)
    return clear + (calibration.get("overcast", default) - clear) * overcast


def transmission_samples(power, valid, sun, weather, intervals, labels, position, roofs, timezone,
                         *, gains=None, trust_observation=None, terrain_horizon=None):
    """Check time-matched interval means and keep the original minute positions."""
    direct, diffuse = physical_components(sun, position, roofs, weather, clip_inverter=False)
    if terrain_horizon:
        visible = direct_visibility(sun, terrain_horizon)
        direct = direct.mul(visible, axis=0)
        # Intervals straddling a terrain edge mix distinct illumination regimes.
        complete_sun = visible.groupby(labels).transform("all")
        valid = valid.mul(visible & complete_sun, axis=0)
    if gains:
        scales = pd.Series(gains).reindex(direct.columns, fill_value=1.)
        direct = direct.mul(scales, axis=1)
        diffuse = diffuse.mul(scales, axis=1)
    expected = direct + diffuse
    measured = power.where(valid & power.ge(0))
    totals = measured.groupby(labels)
    counts = totals.count()
    enough = counts.ge(intervals.duration.reindex(counts.index).mul(.8), axis="index")
    expected_mean = expected.where(measured.notna()).groupby(labels).mean()
    mean = totals.mean()
    interval_ok = enough & (mean <= expected_mean*1.12 + 30)
    min_beam = pd.Series({scope: max(25., min(180., roof["kwp"] * 42))
                          for scope, roof in roofs.items()})
    illuminated = direct.where(measured.notna()).groupby(labels).mean().ge(min_beam) & enough
    supports_station = mean.div(expected_mean.where(illuminated)).ge(.74).any(axis=1)
    pairs = roof_separation(roofs)
    corroborated_interval = ~_distinct_directions(illuminated, pairs) | supports_station
    sibling_interval_ok = corroborated_interval.reindex(labels, fill_value=False).set_axis(sun.index)
    # Similar planes can share a local obstruction and count as one direction.
    residual = measured.div(expected.where(direct.ge(min_beam)))
    center = residual.rolling("5min", center=True, min_periods=3).median()
    dropped = residual.lt(center-.14)
    shared = _distinct_directions(dropped, pairs)
    peak = residual.gt(center+.16)
    enough_light = direct.ge(min_beam) & direct.ge(diffuse*.50)
    corroborated = sibling_interval_ok & ~shared
    candidates = interval_ok.reindex(labels).set_axis(sun.index) & enough_light & ~peak
    if trust_observation is None:
        candidates = candidates.mul(corroborated, axis=0)
    else:
        trusted = trust_observation.reindex(index=candidates.index, columns=candidates.columns,
                                              fill_value=False).fillna(False).astype(bool)
        candidates &= trusted | np.asarray(corroborated)[:, None]
    factors = measured.sub(diffuse).div(direct.where(enough_light)).clip(0, 1)
    cells = angle_cells(sun)
    days = sun.index.tz_convert(timezone).date
    result = {}
    for scope in roofs:
        accepted = candidates[scope] & factors[scope].notna()
        result[scope] = pd.DataFrame({"cell": cells[accepted], "date": days[accepted],
                                      "transmission": factors.loc[accepted, scope].to_numpy()})
    return result


def confirmed_transmission(samples, *, minimum_days=3):
    """Require independent agreeing days for each half-degree sun position."""
    if samples.empty or samples.date.nunique() < minimum_days:
        return []
    daily = samples.groupby(["cell", "date"], as_index=False).transmission.median()
    # Keep azimuth resolution at shade edges. Pool elevations within 1.5°
    # so the changing solar declination still yields independent dates.
    nearby = pd.concat([daily.assign(cell=daily.cell+offset*AZIMUTH_CELLS)
                        for offset in range(-3, 4)], ignore_index=True)
    nearby = nearby.loc[nearby.cell.between(0, 181*AZIMUTH_CELLS-1)]
    per_day = nearby.groupby(["cell", "date"]).transmission.median()
    by_cell = per_day.groupby(level="cell")
    summary = by_cell.quantile([.25, .50, .75]).unstack()
    agreement = by_cell.size().ge(minimum_days) & summary[.75].sub(summary[.25]).le(.18)
    factor = summary.loc[agreement, .50]
    factor = factor.where(factor.lt(.92), 1)
    return [[int(cell), int(round(1000*value))] for cell, value in factor.items()]


def transmission_at(sun, cells):
    """Interpolate supported cells and return their contribution separately."""
    if not cells:
        return np.ones(len(sun)), np.zeros(len(sun))
    known, values = np.asarray(cells, dtype=int).T
    az = sun.azimuth.to_numpy() / DEGREES
    elevation = sun.elevation.to_numpy()
    el = (elevation / DEGREES).clip(0, 180)
    left = np.floor(az).astype(int)
    low = np.floor(el).astype(int)
    dx, dy = az-left, el-low
    contribution = np.zeros(len(sun))
    support = np.zeros(len(sun))
    # Gradually reduce confidence toward the lowest verified observation angle.
    from solar_training_windows import MEASURED_SUN_MIN_ELEVATION, MODELED_SUN_MIN_ELEVATION

    fade = ((elevation - MEASURED_SUN_MIN_ELEVATION)
            / (MODELED_SUN_MIN_ELEVATION - MEASURED_SUN_MIN_ELEVATION)).clip(0, 1)
    for ix, iy, weight in ((0, 0, (1-dx)*(1-dy)), (1, 0, dx*(1-dy)),
                           (0, 1, (1-dx)*dy), (1, 1, dx*dy)):
        cell = (low+iy)*AZIMUTH_CELLS + (left+ix) % AZIMUTH_CELLS
        index = np.searchsorted(known, cell).clip(max=len(known)-1)
        used = weight * (known[index] == cell) * fade
        support += used
        contribution += used * values[index] / 1000
    return np.divide(contribution, support, out=np.ones_like(support), where=support>0), support


def guard_attenuation_islands(sun, position, horizon, cells, factor, support, observed_support, watt_support,
                              watt_reference):
    """Use a well-supported watt trace to resolve conflicting short beam losses."""
    loss = (1 - factor) * support
    candidates = np.flatnonzero((loss >= .40) & (observed_support >= .35) & (watt_support >= .70))
    if not candidates.size:
        return factor

    centers = sun.iloc[candidates]
    offsets = (-10, -7.5, -5, 5, 7.5, 10)
    times = [centers.index + pd.Timedelta(minutes=offset) for offset in offsets]
    shoulders = position.get_solarposition(times[0].append(times[1:]))
    neighbor_factor, neighbor_support = transmission_at(shoulders, cells)
    neighbor_loss = ((1 - neighbor_factor) * neighbor_support).reshape(2, 3, -1)
    stronger_loss = np.median(neighbor_loss, axis=1).max(axis=0)
    isolated = loss[candidates] - stronger_loss >= .31
    if not isolated.any():
        return factor

    center_watts, _ = watt_reference(centers)
    shoulder_watts, shoulder_coverage = watt_reference(shoulders)
    weaker_power = np.median(shoulder_watts.reshape(2, 3, -1), axis=1).min(axis=0)
    weaker_coverage = np.median(shoulder_coverage.reshape(2, 3, -1), axis=1).min(axis=0)
    # A dip in the independent watt curve can confirm a short genuine shadow.
    # Sparse or near-zero watt readings cannot contradict the directional fit.
    isolated &= (weaker_coverage >= .70) & (weaker_power > 0) & (center_watts >= .88 * weaker_power)
    if not isolated.any():
        return factor

    # Terrain edges can cause a steep drop and recovery within the same window.
    if horizon is not None:
        isolated &= direct_visibility(centers, horizon).to_numpy()
        daylight = np.flatnonzero(isolated)
        if daylight.size:
            crossing, _ = crossing_minutes(centers.index[daylight], 41, position, horizon)
            isolated[daylight[crossing]] = False
    change = candidates[isolated]
    safe_factor = factor.copy()
    safe_factor[change] = 1 - stronger_loss[isolated] / support[change]
    return safe_factor
