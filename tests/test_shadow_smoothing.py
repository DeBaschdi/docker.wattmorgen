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

"""Regression cases for learning smooth profiles from historical minute readings."""
import unittest

import numpy as np

from pv_model import (
    CALENDAR_DAYS,
    MINUTES,
    cap_unconfirmed_peaks,
    interpolate_daylight,
    unsupported_peak_interiors,
)


class ShadowSmoothingTest(unittest.TestCase):
    def setUp(self):
        minutes = np.arange(MINUTES)
        self.baseline = np.maximum(0, 3400 - abs(minutes-720)*9)
        self.before = np.arange(14)
        self.after = np.arange(15, 29)
        self.observed = np.tile(self.baseline, (29, 1))

    def test_isolated_peak_requires_measurements_on_both_sides(self):
        profile = self.baseline.copy()
        profile[810:820] += 450
        corrected = cap_unconfirmed_peaks(profile, self.observed, self.before, self.after)
        self.assertEqual(corrected[815], self.baseline[815])

        self.observed[self.after[3:]] = 0
        corrected = cap_unconfirmed_peaks(profile, self.observed, self.before, self.after)
        self.assertEqual(corrected[815], profile[815])

    def test_residual_hump_is_bridged_when_its_shape_does_not_repeat(self):
        for factor, shift in ((1.0, 0), (0.2, 105), (2.4, -125)):
            with self.subTest(factor=factor, shift=shift):
                baseline = np.roll(np.rint(self.baseline * factor).astype(int), shift)
                profile = baseline.copy()
                ramp = np.r_[np.arange(21), np.arange(19, -1, -1)]
                start = 810 + shift
                peak = start + 20
                profile[start:start+len(ramp)] += np.rint(ramp*30*factor).astype(int)
                observed = np.tile(baseline, (29, 1))
                unsupported = unsupported_peak_interiors(profile, observed, self.before, self.after)
                self.assertTrue(unsupported[peak])
                observed[:2] = observed[15:17] = profile
                unsupported = unsupported_peak_interiors(profile, observed, self.before, self.after)
                self.assertTrue(unsupported[peak])
                observed[:5] = observed[15:20] = profile
                unsupported = unsupported_peak_interiors(profile, observed, self.before, self.after)
                self.assertFalse(unsupported[peak])

    def test_recurring_shadow_keeps_its_sharp_edges(self):
        observed = np.tile(self.baseline, (CALENDAR_DAYS, 1))
        observed[:, 805:818] -= 850
        target_day = 165
        profile, _ = interpolate_daylight(observed, observed)
        self.assertGreaterEqual(profile[target_day, 803], self.baseline[803] * .95)
        self.assertLessEqual(abs(profile[target_day, 811] - observed[target_day, 811]), 30)
        self.assertGreaterEqual(profile[target_day, 821], self.baseline[821] * .95)

    def test_repeated_fall_does_not_protect_isolated_bump(self):
        observed = np.tile(self.baseline, (CALENDAR_DAYS, 1))
        observed[:, 815:] = np.maximum(0, observed[:, 815:]-600)
        profile = observed.copy()
        profile[165, 810:812] += 70
        corrected, _ = interpolate_daylight(profile, observed)
        self.assertTrue(np.all(np.diff(corrected[165, 805:827]) <= 0))
        self.assertGreater(corrected[165, 814] - corrected[165, 815], 500)


if __name__ == "__main__":
    unittest.main()
