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


"""Exercise solar training evidence without a live weather service."""
import unittest

import pandas as pd

from solar_training_windows import direct_exposure, sunny_intervals


EAST = {"tilt": 55, "azimuth": 90}
WEST = {"tilt": 55, "azimuth": 270}


class ClearSky:
    """Hold geometry still to expose the time alignment and eligibility rules."""

    def __init__(self, *, elevation=40, azimuth=90):
        self.elevation = elevation
        self.azimuth = azimuth

    def get_solarposition(self, index):
        return pd.DataFrame({"elevation": self.elevation, "apparent_zenith": 90-self.elevation,
                             "azimuth": self.azimuth}, index=index)

    def get_clearsky(self, index, solar_position=None):
        return pd.DataFrame({"ghi": 600., "dni": 800.}, index=index)


class SunnyWindowTest(unittest.TestCase):
    def setUp(self):
        self.position = ClearSky()
        self.morning = pd.date_range("2026-05-19T07:05Z", periods=30, freq="10min")
        self.roofs = {"east": EAST, "west": WEST}

    def weather(self):
        # A single bright sample among clouds, followed by 70 minutes of stable sun.
        data = pd.DataFrame({"ghi": 190., "dhi": 155., "duration": 10, "source": "site"}, index=self.morning)
        data.loc[self.morning[11:18], ["ghi", "dhi"]] = (550., 80.)
        data.loc[self.morning[3], ["ghi", "dhi"]] = (560., 60.)
        return data

    def test_selects_sunny_part_without_requiring_a_clear_day(self):
        weather = self.weather()
        expected = self.morning[12:17]
        trusted = sunny_intervals(weather, self.position)
        pd.testing.assert_index_equal(trusted.index, expected)

        sun = self.position.get_solarposition(self.morning)
        exposure = direct_exposure(sun, self.position, self.roofs, trusted, span=pd.Timedelta(minutes=15))
        self.assertEqual(list(exposure.index[exposure.east]), list(self.morning[13:16]))
        self.assertFalse(exposure.west.any())

    def test_rejects_partly_covered_windows_even_when_center_is_sunny(self):
        trusted = sunny_intervals(self.weather(), self.position)
        trusted = trusted.drop(self.morning[14])
        sample = pd.DatetimeIndex([self.morning[13] + pd.Timedelta(minutes=3)])
        sun = self.position.get_solarposition(sample)
        single = direct_exposure(sun, self.position, self.roofs, trusted)
        whole = direct_exposure(sun, self.position, self.roofs, trusted, span=pd.Timedelta(minutes=15))
        self.assertTrue(single.east.iloc[0])
        self.assertFalse(whole.east.iloc[0])

    def test_filters_source_boundaries_coarse_intervals_and_gaps(self):
        weather = self.weather()
        weather.loc[self.morning[14]:, "source"] = "fallback"
        self.assertEqual(list(sunny_intervals(weather, self.position).index),
                         [self.morning[12], self.morning[15], self.morning[16]])
        coarse_index = pd.date_range("2026-05-20T07:15Z", periods=8, freq="30min")
        coarse = pd.DataFrame({"ghi": 550., "dhi": 80., "duration": 30}, index=coarse_index)
        self.assertTrue(sunny_intervals(coarse, self.position).empty)
        gaps = self.weather().drop(self.morning[14])
        self.assertEqual(list(sunny_intervals(gaps, self.position).index),
                         [self.morning[12], self.morning[16]])

    def test_accepts_station_only_with_consecutive_matching_fine_intervals(self):
        weather = self.weather().drop(columns=["source", "duration"])
        trusted = sunny_intervals(weather, self.position)
        self.assertTrue(trusted.duration.eq(10).all())
        self.assertEqual(len(trusted), 5)
        invalid = weather.assign(dhi=weather.ghi+5)
        self.assertTrue(sunny_intervals(invalid, self.position).empty)
        self.assertTrue(sunny_intervals(weather[["ghi"]], self.position).empty)
        self.assertTrue(sunny_intervals(None, self.position).empty)

    def test_sibling_on_wrong_roof_cannot_corroborate_a_drop(self):
        sun = self.position.get_solarposition(self.morning[:1])
        exposure = direct_exposure(sun, self.position, self.roofs)
        self.assertTrue(exposure.east.iloc[0])
        self.assertFalse(exposure.west.iloc[0])
        low_sun = ClearSky(elevation=4)
        exposure = direct_exposure(low_sun.get_solarposition(self.morning[:1]), low_sun, self.roofs)
        self.assertFalse(exposure.any(axis=None))

    def test_missing_evidence_does_not_confirm_either_string_during_a_shared_drop(self):
        trusted = sunny_intervals(self.weather(), self.position)
        when_cloudy = self.morning[8]
        sun = self.position.get_solarposition(pd.DatetimeIndex([when_cloudy]))
        exposure = direct_exposure(sun, self.position, {"a": EAST, "b": EAST}, trusted)
        self.assertFalse(exposure.any(axis=None))
        when_sunny = self.morning[13]
        sun = self.position.get_solarposition(pd.DatetimeIndex([when_sunny]))
        exposure = direct_exposure(sun, self.position, {"a": EAST, "b": EAST}, trusted)
        self.assertTrue(exposure.all(axis=None))


if __name__ == "__main__":
    unittest.main()

