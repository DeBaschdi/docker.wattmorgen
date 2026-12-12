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

"""Exercise interval matching and isolated validation of the physical shade model."""
from datetime import date
import unittest

import numpy as np
import pandas as pd
from pvlib.location import Location

from beam_shade import (angle_cells, confirmed_transmission, matched_minutes,
                        stable_intervals, transmission_at, transmission_samples)
from shade_profile import power_curves
from start_profile import physical_components


class DirectShadeTest(unittest.TestCase):
    def setUp(self):
        self.site = Location(50, 8, tz="UTC")
        self.roofs = {"south": {"azimuth": 180, "tilt": 45, "kwp": 5}}

    def test_short_intervals_respect_boundaries_and_discard_hourly(self):
        mid = pd.date_range("2025-05-11 09:55", periods=5, freq="10min", tz="UTC")
        weather = self.site.get_clearsky(mid).assign(temp=15., wind=2.)
        intervals = stable_intervals(weather, self.site)
        values = pd.DatetimeIndex(["2025-05-11 09:59:30", "2025-05-11 10:00:30",
                                   "2025-05-11 10:09:30", "2025-05-11 10:10:30"], tz="UTC")
        self.assertTrue(pd.isna(matched_minutes(values, intervals)[0]))
        self.assertEqual(list(matched_minutes(values, intervals)[1:]), [mid[1], mid[1], mid[2]])
        hourly = self.site.get_clearsky(pd.date_range(mid[0], periods=5, freq="h")).assign(temp=15., wind=2.)
        self.assertTrue(stable_intervals(hourly, self.site).empty)
        self.assertFalse(stable_intervals(hourly.assign(cloud_cover=0.), self.site, archive=True).empty)
        self.assertTrue(stable_intervals(hourly.assign(cloud_cover=100.), self.site, archive=True).empty)

    def test_matched_means_retain_minute_solar_geometry(self):
        mid = pd.date_range("2025-05-11 09:55", periods=5, freq="10min", tz="UTC")
        weather = self.site.get_clearsky(mid).assign(temp=15., wind=2.)
        intervals = stable_intervals(weather, self.site)
        times = pd.date_range("2025-05-11 10:00:30", periods=30, freq="1min", tz="UTC")
        labels = matched_minutes(times, intervals)
        sun = self.site.get_solarposition(times)
        weather = intervals.reindex(labels).set_axis(times)
        beam, diffuse = physical_components(sun, self.site, self.roofs, weather)
        power = beam*.25 + diffuse
        valid = power.notna()
        samples = transmission_samples(power, valid, sun, weather, intervals,
                                       labels, self.site, self.roofs, "UTC")["south"]
        self.assertEqual(len(samples), 30)
        np.testing.assert_allclose(samples.transmission, .25)
        self.assertGreater(samples.cell.nunique(), 3)
        valid.iloc[:4] = False
        samples = transmission_samples(power, valid, sun, weather, intervals,
                                       labels, self.site, self.roofs, "UTC")["south"]
        self.assertEqual(len(samples), 20)

    def test_held_out_day_and_diffuse_light(self):
        time = pd.DatetimeIndex(["2025-05-11T11:00:00Z"])
        sun = self.site.get_solarposition(time)
        cell = int(angle_cells(sun)[0])
        days = [date(2023, 5, 9), date(2024, 5, 10), date(2025, 5, 10)]
        samples = pd.DataFrame({"cell":[cell]*3, "date":days, "transmission":[.20,.22,.21]})
        self.assertEqual(confirmed_transmission(samples.iloc[:2]), [])
        self.assertEqual(confirmed_transmission(samples, minimum_days=5), [])
        self.assertEqual(confirmed_transmission(samples.assign(transmission=[.1,.4,.9])), [])
        cells = confirmed_transmission(samples)
        self.assertEqual(dict(cells)[cell], 210)
        self.assertEqual(len(cells), 7)
        models = {"south": {"geometry": self.roofs["south"], "beam_transmission": cells}}
        factor, weight = transmission_at(sun, cells)
        self.assertAlmostEqual(factor[0], .21)
        self.assertGreater(weight[0], 0)
        cloud = pd.DataFrame({"ghi":100.,"dni":0.,"dhi":100.,"temp":6.,"wind":2.}, index=time)
        _, output, _, _ = power_curves(sun, models, self.site, "UTC", weather=cloud)
        beam, diffuse = physical_components(sun, self.site, self.roofs, cloud)
        pd.testing.assert_series_equal(output.south, (beam+diffuse).south)
