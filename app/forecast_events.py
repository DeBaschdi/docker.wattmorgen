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

"""Compare sustained changes in power relative to local clear-sky potential."""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

SLOT_MINUTES = 15
STEP = pd.Timedelta(minutes=SLOT_MINUTES)
MIN_CHANGE = 0.20
MIN_POTENTIAL = 0.10
DEFAULT_TOLERANCE_MINUTES = 60
MIN_SLOTS = 2
FLANK_SLOTS = 6


@dataclass(frozen=True)
class Event:
    kind: str
    start: int
    slots: int
    strength: float

    @property
    def weight(self):
        return self.slots * self.strength


@dataclass(frozen=True)
class EventComparison:
    matched_weight: float = 0.
    total_weight: float = 0.
    hits: int = 0
    misses: int = 0
    false_alarms: int = 0


def sustained_events(strength, kind):
    active = np.asarray(strength >= MIN_CHANGE - 1e-12)
    # Bridge a brief interruption between two sustained runs. Two isolated
    # quarters cannot create an event this way.
    active[2:-2] |= active[:-4] & active[1:-3] & active[3:-1] & active[4:]
    edges = np.flatnonzero(np.diff(active, prepend=False, append=False)).tolist()
    for first, last in zip(edges[::2], edges[1::2]):
        if last - first >= MIN_SLOTS:
            yield Event(kind, first, last - first, float(strength.iloc[first:last].clip(lower=0.).mean()))


def power_events(ratio):
    # Each flank needs two consecutive low quarters. A single short dip
    # must not turn the surrounding power into a detected peak.
    pair = pd.concat([ratio, ratio.shift(1)], axis=1).max(axis=1, skipna=False)
    before = pair.shift(1).rolling(FLANK_SLOTS, min_periods=1).min()
    after = pair.shift(-2).iloc[::-1].rolling(FLANK_SLOTS, min_periods=1).min().iloc[::-1]
    flank = pd.concat([before, after], axis=1).max(axis=1, skipna=False)
    peaks = list(sustained_events((ratio - flank).combine(ratio - 1., np.fmax), "peak"))
    dip = 1. - ratio
    for peak in peaks:
        dip.iloc[peak.start:peak.start + peak.slots] = 0.
    return peaks + list(sustained_events(dip, "dip"))


def match_events(observed, predicted, *, tolerance_minutes):
    if not observed or not predicted:
        return EventComparison(total_weight=sum(event.weight for event in observed + predicted),
                               misses=len(observed), false_alarms=len(predicted))
    scores = np.zeros((len(observed), len(predicted)))
    for row, actual in enumerate(observed):
        for column, forecast in enumerate(predicted):
            lag = abs(actual.start - forecast.start) * SLOT_MINUTES
            if actual.kind == forecast.kind and lag <= tolerance_minutes:
                # The first quarter is a full timing match. Later matches lose
                # credit progressively while remaining valid up to one hour.
                timing = 1. - max(0, lag - SLOT_MINUTES) / max(SLOT_MINUTES, tolerance_minutes)
                duration = min(actual.slots, forecast.slots)
                strength = min(actual.strength, forecast.strength)
                scores[row, column] = 2. * timing * duration * strength
    rows, columns = linear_sum_assignment(scores, maximize=True)
    matched = scores[rows, columns]
    hits = int(np.count_nonzero(matched))
    return EventComparison(float(matched.sum()), sum(event.weight for event in observed + predicted),
                           hits, len(observed) - hits, len(predicted) - hits)


def event_patterns(actual, forecast, clear):
    """Return serializable actual and forecast events, grouped by valid segment."""
    data = pd.concat([actual.rename("actual"), forecast.rename("forecast"), clear.rename("clear")], axis=1)
    data = data.sort_index().replace([np.inf, -np.inf], np.nan)
    potential = data["clear"].clip(lower=0.).max()
    if not potential > 0:
        return [], []

    # Missing quarters and low light break an event. Forecast and measurement
    # must both be available on the same quarters for a fair comparison.
    usable = data.dropna()
    usable = usable.loc[usable["clear"] >= potential * MIN_POTENTIAL]
    groups = usable.index.to_series().diff().ne(STEP).cumsum()
    observed, predicted = [], []
    for _, segment in usable.groupby(groups):
        for column, patterns in (("actual", observed), ("forecast", predicted)):
            ratio = segment[column].clip(lower=0.) / segment["clear"]
            patterns.append([(event.kind, event.start, event.slots, event.strength) for event in power_events(ratio)])
    return observed, predicted


def match_patterns(observed, predicted, *, tolerance_minutes=DEFAULT_TOLERANCE_MINUTES):
    """Return additive match credit, total credit and counts for one local day."""
    segments = [match_events([Event(*event) for event in actual_segment],
                             [Event(*event) for event in forecast_segment], tolerance_minutes=tolerance_minutes)
                for actual_segment, forecast_segment in zip(observed, predicted)]
    return EventComparison(sum(segment.matched_weight for segment in segments),
                           sum(segment.total_weight for segment in segments),
                           sum(segment.hits for segment in segments),
                           sum(segment.misses for segment in segments),
                           sum(segment.false_alarms for segment in segments))


def event_comparison(actual, forecast, clear, *, tolerance_minutes=DEFAULT_TOLERANCE_MINUTES):
    return match_patterns(*event_patterns(actual, forecast, clear), tolerance_minutes=tolerance_minutes)
