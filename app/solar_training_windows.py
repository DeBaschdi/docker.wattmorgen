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


"""Independent clear-weather evidence at the time and plane of a PV sample."""
import numpy as np
import pandas as pd
from pvlib.irradiance import aoi_projection

from beam_shade import matched_minutes
from terrain_horizon import direct_visibility


def sunny_intervals(observations, position):
    """Keep fine, consecutive observations with sustained direct sunlight."""
    columns = ["ghi", "dhi", "dni", "duration"]
    if observations is None or observations.empty or not {"ghi", "dhi"}.issubset(observations):
        return pd.DataFrame(columns=columns, index=pd.DatetimeIndex([], tz="UTC"))
    rows = observations.loc[~observations.index.duplicated(keep=False)].sort_index()
    if rows.empty:
        return rows.reindex(columns=columns)
    sun = position.get_solarposition(rows.index)
    clear_ghi = position.get_clearsky(rows.index, solar_position=sun).ghi
    clearness = rows.ghi.div(clear_ghi.where(clear_ghi >= 110))
    zenith = np.cos(np.radians(sun.apparent_zenith)).where(sun.elevation.ge(8))
    dni = (rows.ghi - rows.dhi).div(zenith)

    step = rows.index.to_series().diff().dt.total_seconds().div(60)
    duration = rows["duration"] if "duration" in rows else step
    fine = (duration.between(1, 15) & duration.mod(1).eq(0)
            & duration.eq(step) & duration.eq(step.shift(-1)))
    if "duration" in rows:
        fine &= duration.eq(duration.shift()) & duration.eq(duration.shift(-1))
    if "source" in rows:
        fine &= rows.source.eq(rows.source.shift()) & rows.source.eq(rows.source.shift(-1))

    bright = (clearness.between(.76, 1.18) & rows.ghi.between(0, 1500)
              & rows.dhi.between(0, rows.ghi * .42) & dni.between(160, 1150))
    changes = clearness.diff().abs()
    stable = (bright & bright.shift(fill_value=False) & bright.shift(-1, fill_value=False)
              & changes.le(.12) & changes.shift(-1).le(.12))
    return rows.assign(dni=dni, duration=duration).loc[fine & stable, columns]


def covered_spans(times, intervals, span):
    """Join adjacent observation intervals and reject any gap within a PV window."""
    if intervals.empty:
        return np.zeros(len(times), dtype=bool)
    half = pd.to_timedelta(intervals.duration.to_numpy() / 2, unit="min")
    starts = (intervals.index - half).to_numpy(dtype="datetime64[ns]").view("int64")
    stops = (intervals.index + half).to_numpy(dtype="datetime64[ns]").view("int64")
    order = np.argsort(starts, kind="stable")
    starts, stops = starts[order], stops[order]
    blocks = np.r_[0, np.flatnonzero(starts[1:] > np.maximum.accumulate(stops)[:-1]) + 1]
    left = (times - span / 2).to_numpy(dtype="datetime64[ns]").view("int64")
    right = (times + span / 2).to_numpy(dtype="datetime64[ns]").view("int64")
    block = np.searchsorted(starts[blocks], left, side="right") - 1
    return (block >= 0) & (right <= np.maximum.reduceat(stops, blocks)[block.clip(min=0)])


def direct_exposure(sun, position, roofs, intervals=None, *, span=None, terrain_horizon=None):
    """Confirm sunlight on each roof, or assess potential exposure under clear sky."""
    times = sun.index
    if not roofs or times.empty or (intervals is not None and intervals.empty):
        return pd.DataFrame(False, index=times, columns=list(roofs), dtype=bool)

    if intervals is None:
        dni = position.get_clearsky(times, solar_position=sun).dni
    else:
        matches = matched_minutes(times, intervals)
        dni = intervals.dni.reindex(matches).set_axis(times)
        if span is not None:
            dni = dni.where(covered_spans(times, intervals, span))

    # Use radiation on the module plane so the threshold works across string sizes.
    daylight = sun.elevation.ge(8)
    if terrain_horizon:
        daylight &= direct_visibility(sun, terrain_horizon)
    return pd.DataFrame({
        scope: daylight & (dni * aoi_projection(roof["tilt"], roof["azimuth"],
                                                sun.apparent_zenith, sun.azimuth).clip(0, 1)).ge(125)
        for scope, roof in roofs.items()
    }, index=times)

