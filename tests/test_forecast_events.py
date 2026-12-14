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

import json
import unittest

import numpy as np
import pandas as pd

from forecast_events import EventComparison, event_comparison, event_patterns, match_patterns


class ForecastEventsTest(unittest.TestCase):
    def setUp(self):
        index = pd.date_range("2026-06-13T10:00:00Z", periods=20, freq="15min")
        self.clear = pd.Series(1000., index=index)
        self.actual = self.clear.copy()
        self.forecast = self.clear.copy()

    def test_sustained_missed_dip_and_false_alarm_are_counted(self):
        self.actual.iloc[3:6] = 500.
        self.forecast.iloc[11:13] = 800.
        result = event_comparison(self.actual, self.forecast, self.clear)
        self.assertEqual((result.hits, result.misses, result.false_alarms), (0, 1, 1))
        self.assertAlmostEqual(result.total_weight, 1.9)
        self.assertEqual(result.matched_weight, 0)

    def test_matching_tolerance_can_change_after_serialization(self):
        self.actual.iloc[3:6] = 500.
        self.forecast.iloc[6:9] = 500.
        patterns = json.loads(json.dumps(event_patterns(self.actual, self.forecast, self.clear)))
        default = match_patterns(*patterns)
        self.assertEqual((default.hits, default.misses, default.false_alarms), (1, 0, 0))
        self.assertAlmostEqual(default.matched_weight / default.total_weight, .5)
        strict = match_patterns(*patterns, tolerance_minutes=30)
        self.assertEqual((strict.hits, strict.misses, strict.false_alarms), (0, 1, 1))

    def test_peak_in_cloudy_period_is_a_separate_event(self):
        self.actual.iloc[:] = self.forecast.iloc[:] = 500.
        self.actual.iloc[8:11] = 950.
        observed, predicted = event_patterns(self.actual, self.forecast, self.clear)
        self.assertEqual([kind for kind, *_ in observed[0]], ["peak", "dip", "dip"])
        self.assertEqual([kind for kind, *_ in predicted[0]], ["dip"])
        result = match_patterns(observed, predicted)
        self.assertEqual((result.hits, result.misses, result.false_alarms), (1, 2, 0))
        self.assertLess(result.matched_weight, result.total_weight)

    def test_single_quarter_is_ignored_and_does_not_split_sustained_dip(self):
        self.actual.iloc[8] = 20.
        self.assertEqual(event_comparison(self.actual, self.forecast, self.clear), EventComparison())
        self.actual.iloc[:] = self.forecast.iloc[:] = 500.
        self.actual.iloc[8] = 1000.
        result = event_comparison(self.actual, self.forecast, self.clear)
        self.assertEqual((result.hits, result.misses, result.false_alarms), (1, 0, 0))
        self.assertGreater(result.matched_weight / result.total_weight, .95)

    def test_low_light_and_missing_quarters_do_not_create_events(self):
        self.clear.iloc[:3] = self.actual.iloc[:3] = 50.
        self.forecast.iloc[:3] = 0.
        self.actual.iloc[8:11] = [500., np.nan, 500.]
        self.assertEqual(event_comparison(self.actual, self.forecast, self.clear), EventComparison())

    def test_events_are_independent_of_system_size_and_clear_sky_shape(self):
        self.actual.iloc[3:6] = 500.
        self.forecast.iloc[4:7] = 600.
        expected = event_comparison(self.actual, self.forecast, self.clear)
        shape = np.linspace(.4, 1., len(self.clear))
        for scale in (.2, 6.):
            comparison = event_comparison(self.actual * shape * scale, self.forecast * shape * scale,
                                          self.clear * shape * scale)
            self.assertEqual((comparison.hits, comparison.misses, comparison.false_alarms),
                             (expected.hits, expected.misses, expected.false_alarms))
            self.assertAlmostEqual(comparison.matched_weight / comparison.total_weight,
                                   expected.matched_weight / expected.total_weight)

    def test_matching_is_one_to_one_and_penalizes_smaller_or_shorter_dips(self):
        observed = [[("dip", 2, 4, .5), ("dip", 8, 2, .4)]]
        predicted = [[("dip", 5, 2, .3)]]
        result = match_patterns(observed, predicted)
        self.assertEqual((result.hits, result.misses, result.false_alarms), (1, 1, 0))
        self.assertLess(result.matched_weight, result.total_weight)
        exact = match_patterns(observed, observed)
        self.assertEqual(exact.matched_weight, exact.total_weight)
