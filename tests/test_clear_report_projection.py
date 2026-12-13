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

import unittest

from clear_report_projection import project_clear_report


class ClearReportProjectionTest(unittest.TestCase):
    def test_stable_sun_uses_the_same_signal_weight_as_training(self):
        baseline = [1000.] * 30
        measurements = [700.] * 30
        result, support = project_clear_report(baseline, measurements, [True] * 30)
        self.assertEqual(result[10:20], [800.] * 10)
        self.assertEqual(result[0], baseline[0])
        self.assertEqual(result[-1], baseline[-1])
        self.assertTrue(all(support[10:20]))
        self.assertEqual(baseline, [1000.] * 30)

    def test_estimate_stays_inside_eligible_measured_windows(self):
        baseline = [1000.] * 80
        measurements = [700.] * 40 + [1300.] * 40
        measurements[39:41] = [None, None]
        eligible = [False] * 5 + [True] * 60 + [False] * 15
        result, support = project_clear_report(baseline, measurements, eligible)
        self.assertEqual(result[:5] + result[39:41] + result[65:], [1000.] * 22)
        self.assertFalse(any(support[:5] + support[39:41] + support[65:]))
        self.assertEqual(result[24], 800.)
        self.assertEqual(result[52], 1200.)

    def test_isolated_measurement_peak_does_not_change_the_curve(self):
        measurements = [800.] * 30
        measurements[15] = 1700.
        result, support = project_clear_report([800.] * 30, measurements, [True] * 30)
        self.assertEqual(result, [800.] * 30)
        self.assertFalse(support[15])

    def test_sparse_readings_unsupported(self):
        active = [100.] * 9
        watts, support = project_clear_report(active, [None, 800.] * 4 + [None], [True] * 9)
        self.assertEqual(watts, active)
        self.assertFalse(any(support))


if __name__ == "__main__":
    unittest.main()
