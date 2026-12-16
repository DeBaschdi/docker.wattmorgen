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

import unittest

import numpy as np
import pandas as pd

from training_quality import inspect_history


EAST = {"id": "east", "geometry": {"kwp": 5., "azimuth": 95., "tilt": 40.}}
WEST = {"id": "west", "geometry": {"kwp": 6., "azimuth": 265., "tilt": 45.}}
DAYLIGHT = np.r_[np.linspace(300, 4500, 15), np.linspace(4300, 320, 17)]
ZONE = "Europe/Berlin"


def day(number, *, duplicate=0):
    rows = pd.DataFrame(
        {"east": DAYLIGHT, "west": DAYLIGHT * .68 + 20, "count_east": 15, "count_west": 13},
        index=pd.date_range(f"2025-07-{number:02}T08:07:30Z", periods=len(DAYLIGHT), freq="15min"),
    )
    close = DAYLIGHT[:duplicate] + (DAYLIGHT[:duplicate] * .005).clip(1, 18)
    rows.loc[rows.index[:duplicate], "west"] = close
    return rows


class TrainingQualityTest(unittest.TestCase):
    def test_duplicates_are_quarantined_without_losing_normal_parts_of_the_transition_day(self):
        rows = pd.concat([day(1), day(2, duplicate=32), day(3, duplicate=32), day(4, duplicate=17), day(5)])
        history = inspect_history(rows, (EAST, WEST), ZONE)
        scopes = ["east", "west"]
        filtered = history.quarters(rows)
        pd.testing.assert_frame_equal(filtered.loc["2025-07-01"], rows.loc["2025-07-01"])
        self.assertTrue(filtered.loc["2025-07-02":"2025-07-03", scopes].isna().all().all())
        transition = filtered.loc["2025-07-04", scopes]
        self.assertTrue(transition.iloc[:17].isna().all().all())
        self.assertTrue(transition.iloc[17:].notna().all().all())
        pd.testing.assert_frame_equal(filtered.loc["2025-07-05"], rows.loc["2025-07-05"])
        self.assertTrue(rows[scopes].notna().all().all())
        self.assertEqual(history.events, ({"reason": "duplicate_power", "scopes": scopes,
                                          "from": "2025-07-02", "through": "2025-07-04", "samples": 81},))

        times = pd.to_datetime(["2025-07-02T08:04Z", "2025-07-04T12:14Z", "2025-07-04T12:15Z",
                                "2025-07-05T08:04Z"])
        minute_rows = pd.DataFrame({"east": 1000., "west": 960., "other": 163.}, index=times)
        observed = history.minutes(minute_rows)
        self.assertTrue(observed.iloc[:2][scopes].isna().all().all())
        self.assertTrue(observed.iloc[2:][scopes].notna().all().all())
        pd.testing.assert_series_equal(observed["other"], minute_rows["other"])

    def test_short_overlap_and_flat_clipping_do_not_show_a_bad_measurement_map(self):
        mixed = day(1, duplicate=10)
        flat = day(2, duplicate=32).assign(east=1900., west=1900.)
        rows = pd.concat([mixed, flat])
        history = inspect_history(rows, (EAST, WEST), ZONE)
        self.assertFalse(history.events)
        pd.testing.assert_frame_equal(history.quarters(rows), rows)

    def test_repeated_values_at_night_or_from_too_few_samples_are_not_used_as_evidence(self):
        night = day(1, duplicate=32).assign(east=0., west=0.)
        few = day(2, duplicate=32).assign(count_east=4)
        rows = pd.concat([night, few])
        history = inspect_history(rows, (EAST, WEST), ZONE)
        self.assertFalse(history.events)

    def test_similar_roofs_with_really_similar_power_do_not_trigger_duplicate_detection(self):
        near_east = {"id": "west", "geometry": {"kwp": 5.2, "azimuth": 109., "tilt": 42.}}
        rows = pd.concat([day(1, duplicate=32), day(2, duplicate=32)])
        history = inspect_history(rows, (EAST, near_east), ZONE)
        self.assertFalse(history.events)

    def test_single_string_keeps_legitimate_low_output_and_short_cloud_enhancement(self):
        times = pd.date_range("2025-08-03T08:07:30Z", periods=5, freq="15min")
        rows = pd.DataFrame({"east": [-3., np.nan, 6100., 8000., 2000.]}, index=times)
        history = inspect_history(rows, (EAST,), ZONE)
        observed = history.quarters(rows)
        self.assertEqual(observed.east.notna().tolist(), [False, False, True, False, True])
        self.assertEqual(history.events[0]["reason"], "implausible_power")
        self.assertEqual(history.events[0]["samples"], 1)

        times = pd.to_datetime(["2025-08-03T08:00Z", "2025-08-03T08:30Z", "2025-08-03T08:45Z",
                                "2025-08-03T09:00Z"])
        power = pd.DataFrame({"east": [0., 8400., 4000., 9200.]}, index=times)
        cleaned = history.minutes(power)
        self.assertEqual(cleaned.east.notna().tolist(), [True, True, False, False])

    def test_sustained_power_from_a_different_roof_is_excluded_with_one_string(self):
        centers = pd.date_range("2025-07-12T08:07:30Z", periods=16, freq="15min")
        # A long run from the wrong roof includes two shoulders. A shorter
        # bright period later can be genuine even above the same threshold.
        rows = pd.DataFrame({"east": [900., 2300., 4100., 4200., 4300., 4350., 4300., 2500.,
                                      900., 1200., 1300., 5200., 5400., 5200., 2800., 3000.],
                             "count_east": 15}, index=centers)
        clear = pd.DataFrame({"east": [1300.] * 8 + [2200.] * 8}, index=centers)
        filtered = inspect_history(rows, (EAST,), ZONE, clear_power=clear)
        observed = filtered.quarters(rows)
        self.assertEqual(observed.east.isna().tolist(),
                         [False] + [True] * 7 + [False] * 8)
        self.assertEqual(filtered.events, ({"reason": "inconsistent_roof_power", "scopes": ["east"],
                                            "from": "2025-07-12", "through": "2025-07-12", "samples": 7},))
        minutes = rows.set_axis(centers - pd.Timedelta(minutes=2.5))
        self.assertEqual(filtered.minutes(minutes).east.notna().tolist(), observed.east.notna().tolist())


if __name__ == "__main__":
    unittest.main()
