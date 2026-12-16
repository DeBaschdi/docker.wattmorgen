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
import pandas as pd

from pv_model import (
    CALENDAR_DAYS,
    MINUTES,
    cap_unconfirmed_peaks,
    interpolate_daylight,
    reconcile_calendar,
    reconcile_observations,
    reconcile_shape,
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

    def test_repeated_low_power_shadow_is_preserved_and_small_noise_is_removed(self):
        clear = np.zeros(MINUTES, dtype=int)
        clear[580:870] = 250
        measurements = np.tile(clear, (CALENDAR_DAYS, 1))
        measurements[:, 721:731] = 175
        measurements[:, 775] = 244
        fit, protected = interpolate_daylight(measurements, measurements)
        self.assertGreater(protected, 0)
        self.assertEqual(fit[349, 725], 175)
        self.assertEqual(fit[349, 775], 250)

    def test_many_sunny_days_protect_broad_shade_against_a_high_candidate(self):
        profile = np.full((CALENDAR_DAYS, MINUTES), 1100, dtype=np.int32)
        dates = [(150, "2024-05-30"), (151, "2025-05-31"), (155, "2025-06-04"),
                 (156, "2026-06-05"), (156, "2024-06-05")]
        samples = pd.DataFrame([
            (day, date, minute, 1100 if number == 4 or minute >= 670 else 300 + number * 10)
            for number, (day, date) in enumerate(dates) for minute in range(610, 700)
        ], columns=["calendar_day", "date", "minute", "watts"]).assign(fine=True, exposure=.4)
        reported = pd.Series(dtype=float)
        fit = reconcile_observations(profile, samples, 5, reported)
        self.assertLess(fit[153, 640], 520)
        self.assertEqual(fit[153, 680], 1100)
        self.assertEqual(fit[170, 640], 1100)
        self.assertEqual(reconcile_observations(profile, samples[samples.calendar_day < 155], 5, reported)[153, 640],
                         1100)

    def test_independent_days_can_fix_both_directions_and_keep_reported_points(self):
        profile = np.full((CALENDAR_DAYS, MINUTES), 1500, dtype=np.int32)
        dates = pd.date_range("2025-08-01", periods=6, freq="D")
        samples = pd.DataFrame([
            (100 + i, day, minute, value, True)
            for i, day in enumerate(dates)
            for start, value in ((500, 300 if i < 5 else 1400), (600, 2400 if i < 5 else 1500))
            for minute in range(start, start+30)
        ], columns=["calendar_day", "date", "minute", "watts", "fine"]).assign(exposure=.4)
        manual = pd.Series([1500], index=pd.MultiIndex.from_tuples([(102, 512)]))
        fit = reconcile_observations(profile, samples, 5, manual)
        self.assertLess(fit[102, 510], 600)
        self.assertGreater(fit[102, 610], 2000)
        self.assertEqual(fit[102, 512], 1500)
        self.assertEqual(fit[102, 570], 1500)

    def test_coarse_irradiance_can_only_support_sustained_lowering(self):
        profile = np.full((CALENDAR_DAYS, MINUTES), 1200, dtype=np.int32)
        dates = pd.date_range("2025-08-01", periods=6, freq="D")
        samples = pd.DataFrame([
            (100+i, day, minute, value, i in (0, 5))
            for i, day in enumerate(dates)
            for start, length, value in ((500, 40, 350), (600, 10, 350), (700, 40, 2300))
            for minute in range(start, start+length)
        ], columns=["calendar_day", "date", "minute", "watts", "fine"]).assign(exposure=.4)
        fit = reconcile_observations(profile, samples, 4, pd.Series(dtype=float))
        self.assertLess(fit[102, 520], 600)
        self.assertEqual(fit[102, 605], 1200)
        self.assertEqual(fit[102, 720], 1200)

    def test_recent_pattern_requires_agreement_in_two_years(self):
        profile = np.full((CALENDAR_DAYS, MINUTES), 500, dtype=np.int32)
        samples = pd.DataFrame([
            (day, pd.Timestamp(year, 7, index+1), minute, watts, True, .95)
            for year, watts in ((2023, 400), (2024, 400), (2025, 1200), (2026, 1250))
            for index, day in enumerate((101, 103))
            for minute in range(500, 530)
        ], columns=["calendar_day", "date", "minute", "watts", "fine", "exposure"])
        reported = pd.Series(dtype=float)
        fit = reconcile_observations(profile, samples, 5, reported)
        self.assertGreater(fit[102, 512], 980)
        uncertain = samples.loc[samples.date.dt.year < 2026]
        self.assertEqual(reconcile_observations(profile, uncertain, 5, reported)[102, 512], 500)

    def test_four_fine_days_can_confirm_a_new_pattern_in_one_season(self):
        older_days = pd.date_range("2025-04-10", periods=4, freq="2D")
        recent_days = pd.date_range("2026-04-10", periods=4, freq="2D")
        reported = pd.Series([900.], index=pd.MultiIndex.from_tuples([(102, 512)]))
        for older_watts, newer_watts in ((1350, 420), (420, 1350)):
            with self.subTest(older_watts=older_watts, newer_watts=newer_watts):
                profile = np.full((CALENDAR_DAYS, MINUTES), older_watts, dtype=np.int32)
                samples = pd.DataFrame([
                    (calendar_day, date, minute, watts, True, watts / 1400)
                    for dates, watts in ((older_days, older_watts), (recent_days, newer_watts))
                    for calendar_day, date in zip((99, 101, 103, 105), dates)
                    for minute in range(500, 530)
                ], columns=["calendar_day", "date", "minute", "watts", "fine", "exposure"])
                changed = reconcile_observations(profile, samples, 5, reported)
                self.assertLess(abs(changed[102, 517] - newer_watts), abs(older_watts - newer_watts) / 2)
                self.assertEqual(changed[102, 512], older_watts)
                self.assertEqual(changed[102, 540], older_watts)
                self.assertEqual(changed[130, 517], older_watts)

                diminished = samples.copy()
                diminished.loc[diminished.date.eq(recent_days[0]) & diminished.minute.mod(5).ne(0), "fine"] = False
                self.assertEqual(reconcile_observations(profile, diminished, 5, reported)[102, 517], older_watts)
                coarse_past = samples.copy()
                coarse_past.loc[coarse_past.date.isin(older_days), "fine"] = False
                np.testing.assert_array_equal(reconcile_observations(profile, coarse_past, 5, reported), changed)
                no_shade_change = samples.assign(exposure=.94)
                self.assertEqual(reconcile_observations(profile, no_shade_change, 5, reported)[102, 517], older_watts)
                brief = samples.loc[samples.minute.lt(515)]
                self.assertEqual(reconcile_observations(profile, brief, 5, reported)[102, 507], older_watts)

    def test_fine_days_on_both_sides_of_new_year_are_one_season(self):
        profile = np.full((CALENDAR_DAYS, MINUTES), 1350, dtype=np.int32)
        dates = [("2024-12-29", 363), ("2024-12-31", 365), ("2025-01-02", 1), ("2025-01-04", 3),
                 ("2025-12-29", 363), ("2025-12-31", 365), ("2026-01-02", 1), ("2026-01-04", 3)]
        samples = pd.DataFrame([
            (day, date, minute, watts, True, watts / 1400)
            for index, (date, day) in enumerate(dates)
            for watts in (1350 if index < 4 else 420,)
            for minute in range(500, 530)
        ], columns=["calendar_day", "date", "minute", "watts", "fine", "exposure"])
        fit = reconcile_observations(profile, samples, 5, pd.Series(dtype=float))
        self.assertLess(fit[0, 517], 750)

    def test_final_shape_removes_training_artifacts_and_preserves_measured_shade(self):
        minutes = np.arange(MINUTES)
        baseline = np.maximum(0, 3600 - (minutes-800)**2 / 70).astype(int)
        baseline[762:787] -= 700
        candidate = baseline.copy()
        candidate[694:704] -= 700
        candidate[710:720] -= 195
        candidate[849:859] += 610
        curve = np.tile(candidate, (CALENDAR_DAYS, 1))
        observed = pd.DataFrame([
            (day, date, minute, value * scale, True)
            for day, date, scale in ((152, "2024-06-01", .93), (155, "2025-06-03", 1.05),
                                     (157, "2025-06-05", 1.02), (163, "2025-06-11", .98),
                                     (166, "2026-06-13", 1.), (172, "2026-06-19", 1.09))
            for minute, value in enumerate(baseline) if 650 <= minute < 900
        ], columns=["calendar_day", "date", "minute", "watts", "fine"])
        adjusted = reconcile_shape(curve, observed, pd.DataFrame(), 6)
        self.assertLess(abs(adjusted[160, 699] - baseline[699]), 55)
        self.assertLess(abs(adjusted[160, 715] - baseline[715]), 55)
        self.assertLess(abs(adjusted[160, 854] - baseline[854]), 55)
        np.testing.assert_array_equal(adjusted[160, 759:790], baseline[759:790])

        # A single complete sunny window and two partial days do not establish shape.
        incomplete = observed.loc[observed.calendar_day.isin([155, 163, 166])].copy()
        incomplete = incomplete.loc[~incomplete.calendar_day.isin([163, 166]) | ~incomplete.minute.between(685, 714)]
        provisional = reconcile_shape(curve, incomplete, pd.DataFrame(), 6)
        self.assertEqual(provisional[160, 699], candidate[699])

    def test_calendar_repair_preserves_recurring_and_moving_shadows(self):
        curve = np.tile(self.baseline, (CALENDAR_DAYS, 1))
        day = 0
        curve[day, 660:790] -= 700
        # A steep, seasonally moving shadow that straddles the year boundary.
        for offset in range(-9, 10):
            edge = 820+3*offset
            curve[offset % CALENDAR_DAYS, edge:880] -= 950
        rows = []
        for offset in (-8, -5, -2, 1, 4, 7):
            date = pd.Timestamp("2024-01-01") + pd.Timedelta(days=offset)
            for minute in range(650, 860):
                rows.append((offset % CALENDAR_DAYS, date, minute, curve[offset, minute], True))
        observed = pd.DataFrame(rows, columns=["calendar_day", "date", "minute", "watts", "fine"])
        result = reconcile_calendar(curve, observed, pd.DataFrame(), 6)
        self.assertAlmostEqual(result[day, 720], self.baseline[720], delta=15)
        np.testing.assert_array_equal(result[day, 810:840], curve[day, 810:840])

        explicitly_repeated = pd.DataFrame([
            (day, f"{year}-01-01", minute, curve[day, minute], True)
            for year in (2024, 2025) for minute in range(650, 840)
        ], columns=observed.columns).assign(date=lambda data: pd.to_datetime(data.date))
        with_repeat = reconcile_calendar(curve, pd.concat([observed, explicitly_repeated]), pd.DataFrame(), 6)
        self.assertEqual(with_repeat[day, 720], curve[day, 720])

    def test_single_dim_calendar_anchor_needs_support_when_bracketed_by_bright_pv(self):
        curve = np.full((CALENDAR_DAYS, MINUTES), 3000, dtype=np.int32)
        curve[97:100] = 3200
        curve[101:104] = 2800
        curve[100, 670:705] = 1300
        curve[100, 725:741] = 1300
        rows = []
        for day, date, watts, exposure, fine in (
                (94, "2024-04-04", 3200, .95, False), (98, "2025-04-08", 3160, .96, True),
                (100, "2025-04-10", 1350, .45, True), (101, "2024-04-11", 3000, .86, False),
                (104, "2025-04-14", 2775, .82, True)):
            for minute in range(660, 710):
                rows.append((day, date, minute, watts, exposure, fine))
        observed = pd.DataFrame(rows, columns=["calendar_day", "date", "minute", "watts", "exposure", "fine"])
        result = reconcile_calendar(curve, observed, pd.DataFrame(), 6)
        self.assertEqual(result[100, 687], 3000)
        self.assertEqual(result[100, 733], 1300)

        repeat = observed.loc[observed.calendar_day.eq(100)].assign(date="2024-04-10")
        repeated = reconcile_calendar(curve, pd.concat([observed, repeat]), pd.DataFrame(), 6)
        self.assertEqual(repeated[100, 687], 1300)

        # A ten-minute dip can be corrected when both sides agree, but its
        # replacement must stay near the corroborated power.
        curve[100, 670:705] = 3000
        curve[100, 680:690] = 1300
        observed["watts"] = observed.watts.clip(upper=2275)
        capped = reconcile_calendar(curve, observed, pd.DataFrame(), 6)
        self.assertEqual(capped[100, 687], 2275)


if __name__ == "__main__":
    unittest.main()
