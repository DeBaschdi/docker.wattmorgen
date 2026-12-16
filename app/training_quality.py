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
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Wattmorgen. If not, see <https://www.gnu.org/licenses/>.

"""Identify unreliable measurements before they affect shade training."""

from dataclasses import dataclass
from itertools import combinations
from math import cos, radians, sin

import numpy as np
import pandas as pd


QUARTER = pd.Timedelta(minutes=15)
QUARTER_LIMIT = 1.55
MINUTE_LIMIT = 1.8
MINIMUM_BINS = 12


@dataclass(frozen=True)
class TrainingHistory:
    ratings: dict
    blocked: dict
    events: tuple

    def _filter(self, rows, centers, multiplier):
        filtered = rows.copy()
        for scope, watts in self.ratings.items():
            if scope in filtered:
                values = filtered[scope]
                valid = values.between(0, watts * multiplier)
                if scope in self.blocked:
                    valid &= ~centers.isin(self.blocked[scope])
                filtered[scope] = values.where(valid)
        return filtered

    def quarters(self, rows):
        """Filter the 15-minute averages labelled by their interval center."""
        return self._filter(rows, rows.index, QUARTER_LIMIT)

    def minutes(self, rows):
        """Apply the same exclusions to minute readings labelled by their start."""
        if rows.empty:
            return rows
        centers = rows.index.tz_convert("UTC").floor(QUARTER) + QUARTER / 2
        return self._filter(rows, centers, MINUTE_LIMIT)


def _different_roofs(first, second):
    a, b = radians(first["tilt"]), radians(second["tilt"])
    azimuth = radians(first["azimuth"] - second["azimuth"])
    same_direction = cos(a) * cos(b) + sin(a) * sin(b) * cos(azimuth)
    return same_direction <= cos(radians(20)) or max(first["kwp"], second["kwp"]) >= 1.25 * min(
        first["kwp"], second["kwp"]
    )


def _duplicate_bins(rows, dates, scopes, rated):
    """Find sustained near-identity on differently oriented or sized arrays."""
    first, second = scopes
    # Ignore night, weak diffuse power and quantisation close to zero.
    floor = np.clip(rated * .075, 20, 200)
    active = rows[first].ge(floor) & rows[second].ge(floor)
    for scope in scopes:
        if (count := f"count_{scope}") in rows:
            active &= rows[count].ge(6)

    positions = np.flatnonzero(active)
    power = rows.iloc[positions][list(scopes)]
    difference = power[first].sub(power[second]).abs()
    tolerance = (power.min(axis=1) * .015).clip(1, 20)
    equal = difference.le(tolerance).to_numpy()
    matching = positions[equal]
    if matching.size < MINIMUM_BINS:
        return rows.index[:0]

    stamp = rows.index.tz_convert("UTC").astype("datetime64[ns, UTC]").asi8
    day = dates.asi8
    # Allow one missing or mismatching quarter while finding a run. Keep runs
    # within a local date so normal production can resume on the same day.
    breaks = np.flatnonzero(
        (np.diff(stamp[matching]) > 2 * QUARTER.value) | (np.diff(day[matching]) != 0)
    ) + 1
    runs = []
    for run in np.split(matching, breaks):
        if run.size < MINIMUM_BINS:
            continue
        left, right = run[0], run[-1]
        slots = (stamp[right] - stamp[left]) // QUARTER.value + 1
        if run.size * 10 < slots * 9:
            continue
        # A long plateau near a shared limit is plausible. Require meaningful
        # movement in the measured power before treating equality as a fault.
        spread = rows[first].iloc[run].max() - rows[first].iloc[run].min()
        if spread >= max(40, rated * .08):
            runs.append((left, right, run.size, slots))

    repeated = len({day[left] for left, *_ in runs}) >= 2
    near_all = pd.Series(equal, index=dates[positions]).groupby(level=0).mean()
    masks = []
    for left, right, count, slots in runs:
        if repeated or (count >= 20 and count / slots >= .97):
            if near_all.loc[dates[left]] >= .98:
                masks.extend(np.flatnonzero(day == day[left]))
            else:
                masks.extend(range(left, right + 1))
    return rows.index[np.unique(np.asarray(masks, dtype=int))]


def _describe(reason, scopes, index, timezone):
    if index.empty:
        return ()
    dates = index.tz_convert(timezone).tz_localize(None).normalize()
    dates_with_counts = pd.Series(1, index=dates).groupby(level=0).size()
    groups = dates_with_counts.index.to_series().diff().gt(pd.Timedelta(days=1)).cumsum().to_numpy()
    return tuple(
        {"reason": reason, "scopes": list(scopes), "from": points.index[0].date().isoformat(),
         "through": points.index[-1].date().isoformat(), "samples": int(points.sum())}
        for _, points in dates_with_counts.groupby(groups)
    )


def _projection_faults(values, clear, rated):
    """Find sustained excess power that disagrees with the specified roof plane."""
    high = values.gt(clear * 1.65 + rated * .12)
    if high.sum() < 5:
        return values.index[:0]
    # Allow for cold modules, uncertain geometry and short irradiance peaks.
    # A sustained departure can also contaminate its immediate shoulders.
    sustained = high.rolling("105min", center=True).sum().ge(5)
    adjacent = sustained.rolling("75min", center=True).max().eq(1)
    return values.index[adjacent & values.gt(clear * 1.4 + rated * .08)]


def inspect_history(rows, specs, timezone, *, clear_power=None):
    """Build training-only exclusions from the original, centered PV quarters."""
    roofs = {spec["id"]: spec["geometry"] for spec in specs if spec["id"] in rows and spec.get("geometry")}
    ratings = {scope: roof["kwp"] * 1000 for scope, roof in roofs.items()}
    if rows.empty:
        return TrainingHistory(ratings, {}, ())

    all_events = []
    blocked = {}
    dates = rows.index.tz_convert(timezone).tz_localize(None).normalize()
    for first, second in combinations(roofs, 2):
        if not _different_roofs(roofs[first], roofs[second]):
            continue
        pair = first, second
        rated = min(ratings[first], ratings[second])
        known = _duplicate_bins(rows, dates, pair, rated)
        if len(known):
            for scope in pair:
                blocked[scope] = blocked.get(scope, known).union(known)
            all_events.extend(_describe("duplicate_power", pair, known, timezone))

    for scope, watts in ratings.items():
        values = rows[scope]
        # A few negative watts can be standby consumption. Only a significant
        # negative interval warrants excluding its minute readings as well.
        invalid = rows.index[values.lt(-max(50, .05 * watts)) | values.gt(watts * QUARTER_LIMIT)]
        if len(invalid):
            blocked[scope] = blocked.get(scope, invalid).union(invalid)
            all_events.extend(_describe("implausible_power", (scope,), invalid, timezone))
        if clear_power is not None and scope in clear_power:
            trusted = values.where(rows[f"count_{scope}"].ge(6)) if f"count_{scope}" in rows else values
            known = _projection_faults(trusted, clear_power[scope], watts).difference(
                blocked.get(scope, rows.index[:0]))
            if len(known):
                blocked[scope] = blocked.get(scope, known).union(known)
                all_events.extend(_describe("inconsistent_roof_power", (scope,), known, timezone))
    return TrainingHistory(ratings, blocked, tuple(all_events))
