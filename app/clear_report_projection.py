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

"""Estimate a report's local power effect from the active profile and PV readings."""
import numpy as np
import pandas as pd


REPORTED_DAY_WEIGHT = 3
REPORT_INFLUENCE_DAYS = 7
HALF_WINDOW = 7


def report_adjustment(reported, baseline, *, has_background=True, certainty=1.):
    weight = REPORTED_DAY_WEIGHT / (REPORTED_DAY_WEIGHT + 1)
    return (np.asarray(reported) - np.asarray(baseline)) * np.where(has_background, weight, 1.) * certainty


def report_taper(distance, boundary):
    return np.clip(1 - np.asarray(distance) / boundary, 0, 1)


def stable_power_minutes(power):
    """Keep readings supported by nearby measurements on both sides."""
    before = power.shift(1).rolling(3, min_periods=2).median()
    after = power.shift(-1).iloc[::-1].rolling(3, min_periods=2).median().iloc[::-1]
    normal = (before + after) / 2
    return (power >= normal * .87 - 15) & (power <= normal * 1.13 + 15)


def project_clear_report(active, measurements, eligible, *, certainty=1.):
    """Return projected minute watts and a mask of readings supporting the estimate."""
    base = np.asarray(active, dtype=float)
    observed = np.asarray(measurements, dtype=float)
    present = np.asarray(eligible, dtype=bool)
    if base.ndim != 1 or observed.shape != base.shape or present.shape != base.shape:
        raise ValueError("Estimate inputs must contain the same minute intervals.")
    present = present & np.isfinite(base) & np.isfinite(observed) & (observed > 0)
    projected = base.copy()
    support = np.zeros(len(base), dtype=bool)
    certainty = np.broadcast_to(np.asarray(certainty), base.shape)

    # Work within runs of actual observations. Neither the smoothing window
    # nor a projected change extends across a measurement gap.
    edges = np.flatnonzero(np.diff(np.r_[False, present, False]))
    for first, stop in zip(edges[::2], edges[1::2]):
        readings = pd.Series(observed[first:stop])
        stable = stable_power_minutes(readings)
        delta = pd.Series(report_adjustment(readings, base[first:stop], certainty=certainty[first:stop])).where(stable)
        smoothed = delta.rolling(2 * HALF_WINDOW + 1, center=True, min_periods=3).median()
        support[first:stop] = (stable & smoothed.notna()).to_numpy()
        relative = np.arange(stop - first)
        taper = np.minimum(relative, stop - first - 1 - relative).clip(0, HALF_WINDOW) / HALF_WINDOW
        adjusted = base[first:stop] + taper * smoothed.fillna(0).to_numpy()
        projected[first:stop] = np.where(smoothed.notna(), np.maximum(0, adjusted), base[first:stop])
    return projected.tolist(), support.tolist()
