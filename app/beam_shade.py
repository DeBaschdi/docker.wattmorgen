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
import numpy as np
import pandas as pd

from start_profile import physical_components

AZIMUTH_CELLS = 720
DEGREES = .5
FIELDS = ["ghi", "dhi", "temp", "wind"]


def stable_intervals(observations, position, *, archive=False):
    """Match consecutive station averages or consistently clear reanalysis hours."""
    rows = observations.loc[observations.ghi.notna() & observations.dhi.notna(), FIELDS].copy()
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
    return rows.assign(duration=duration).loc[stable & duration.notna()]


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


def transmission_samples(power, valid, sun, weather, intervals, labels, position, roofs, timezone):
    """Check time-matched interval means and keep the original minute positions."""
    direct, diffuse = physical_components(sun, position, roofs, weather)
    expected = direct + diffuse
    measured = power.where(valid & power.ge(0))
    totals = measured.groupby(labels)
    counts = totals.count()
    enough = counts.ge(intervals.duration.reindex(counts.index).mul(.8), axis="index")
    expected_mean = expected.where(measured.notna()).groupby(labels).mean()
    mean = totals.mean()
    interval_ok = enough & (mean <= expected_mean*1.12 + 30)
    illuminated = expected_mean.ge(180) & enough
    supports_station = mean.div(expected_mean.where(illuminated)).ge(.74).any(axis=1)
    interval_ok = interval_ok.mul(illuminated.sum(axis=1).lt(2) | supports_station, axis=0)
    # A short drop on several illuminated roofs is evidence of moving cloud.
    residual = measured.div(expected.where(expected.ge(180)))
    center = residual.rolling("5min", center=True, min_periods=3).median()
    dropped = residual.lt(center-.14)
    shared = dropped.sum(axis=1).ge(2) & dropped.sum(axis=1).mul(2).ge(center.notna().sum(axis=1))
    peak = residual.gt(center+.16)
    enough_light = direct.ge(180) & direct.ge(diffuse*.50)
    candidates = (interval_ok.reindex(labels).set_axis(sun.index) & enough_light
                  & ~peak).mul(~shared, axis=0)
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
    el = (sun.elevation.to_numpy() / DEGREES).clip(0, 180)
    left = np.floor(az).astype(int)
    low = np.floor(el).astype(int)
    dx, dy = az-left, el-low
    contribution = np.zeros(len(sun))
    support = np.zeros(len(sun))
    for ix, iy, weight in ((0, 0, (1-dx)*(1-dy)), (1, 0, dx*(1-dy)),
                           (0, 1, (1-dx)*dy), (1, 1, dx*dy)):
        cell = (low+iy)*AZIMUTH_CELLS + (left+ix) % AZIMUTH_CELLS
        index = np.searchsorted(known, cell).clip(max=len(known)-1)
        used = weight * (known[index] == cell) * sun.elevation.ge(8).to_numpy()
        support += used
        contribution += used * values[index] / 1000
    return np.divide(contribution, support, out=np.ones_like(support), where=support>0), support
