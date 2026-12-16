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

from beam_shade import (AZIMUTH_CELLS, angle_cells, calibrated_diffuse, confirmed_transmission, matched_minutes,
                        stable_intervals, transmission_at, transmission_samples)
from shade_profile import beam_projection, blend_clear_power, power_curves, solar_minutes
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

    def test_diffuse_fit_requires_repeated_days_and_keeps_sky_conditions_separate(self):
        days = pd.date_range("2025-01-01", periods=12)
        samples = pd.DataFrame([
            (day, overcast, ratio)
            for day in days
            for overcast, ratio in ((False, .55), (True, .85))
            for _ in range(3)
        ], columns=["date", "overcast", "ratio"])
        self.assertEqual(calibrated_diffuse(samples.loc[samples.date == days[0]]), {})
        fitted = calibrated_diffuse(samples)
        self.assertAlmostEqual(fitted["clear"], .64)
        self.assertAlmostEqual(fitted["overcast"], .88)

    def test_overcast_calibration_changes_diffuse_only_and_manual_keeps_priority(self):
        times = pd.DatetimeIndex(["2025-05-11 12:00", "2025-05-11 12:15"], tz="UTC")
        sun = self.site.get_solarposition(times)
        weather = pd.DataFrame({"ghi": 200., "dhi": 200., "dni": 0., "temp": 20., "wind": 1.}, index=times)
        roof = self.roofs["south"]
        fit = {"south": {"geometry": roof, "diffuse_calibration": {"overcast": .7}}}
        _, diffuse = physical_components(sun, self.site, self.roofs, weather)
        clear, expected, _, _ = power_curves(sun, fit, self.site, "UTC", weather=weather)
        np.testing.assert_allclose(expected.south, diffuse.south * .7)
        manual = {"south": {"05-11": [{"time": "12:00", "w": 1234}]}}
        corrected, _, _, _ = power_curves(sun, fit, self.site, "UTC", overrides=manual, weather=weather)
        self.assertAlmostEqual(corrected.south.iat[0], 1234.)
        plain, _, _, _ = power_curves(sun, {"south": {"geometry": roof}}, self.site, "UTC")
        pd.testing.assert_frame_equal(clear, plain)

    def test_confirmed_direct_shade_can_outweigh_an_inconsistent_watt_profile(self):
        beam = pd.Series([800., 800.])
        diffuse = pd.Series([300., 300.])
        transmission = np.array([.25, .25])
        support = np.ones(2)
        clear = blend_clear_power(np.array([1400., 1400.]), beam, diffuse, transmission, support, support,
                                  measured_priority=True, observed_cells=np.array([1., 0.]))
        self.assertLess(clear[0], 900.)
        self.assertEqual(clear[1], 1400.)

    def narrow_shadow_model(self, sun):
        corners = (0, 1, AZIMUTH_CELLS, AZIMUTH_CELLS + 1)
        cells = sorted({int(cell) + corner for cell in angle_cells(sun) for corner in corners})
        return {"geometry": self.roofs["south"], "beam_transmission": [[cell, 100] for cell in cells],
                "observed_beam_cells": cells, "measured_clear_priority": True,
                "tiles": {"power_w": np.full((366, 1440), 4000), "coverage_pct": np.full((366, 96), 100)}}

    def test_isolated_beam_cell_cannot_override_clear_watt_history(self):
        times = pd.date_range("2025-05-11 10:50", periods=5, freq="5min", tz="UTC")
        sun = self.site.get_solarposition(times)
        model = self.narrow_shadow_model(sun.iloc[2:3])
        cells = model["beam_transmission"]
        raw, support = transmission_at(sun, cells)
        self.assertAlmostEqual(raw[2], .10)
        self.assertAlmostEqual(support[2], 1.)

        unshaded = {**model, "beam_transmission": [[cell, 1000] for cell, _ in cells]}
        weather = self.site.get_clearsky(times).assign(temp=20., wind=1.)
        clear, forecast, _, _ = power_curves(sun, {"south": model}, self.site, "UTC", weather=weather)
        expected = power_curves(sun, {"south": unshaded}, self.site, "UTC", weather=weather)
        pd.testing.assert_frame_equal(clear, expected[0])
        pd.testing.assert_frame_equal(forecast, expected[1])
        single = power_curves(sun.iloc[2:3], {"south": model}, self.site, "UTC", weather=weather.iloc[2:3])
        self.assertAlmostEqual(single[0].south.iat[0], clear.south.iat[2])
        self.assertAlmostEqual(single[1].south.iat[0], forecast.south.iat[2])

    def test_direct_shade_survives_when_watts_confirm_it_or_evidence_is_incomplete(self):
        times = pd.date_range("2025-05-11 10:50", periods=5, freq="5min", tz="UTC")
        sun = self.site.get_solarposition(times)
        center = sun.iloc[2:3]
        model = self.narrow_shadow_model(center)
        cells = model["beam_transmission"]
        minute = int(solar_minutes(center, self.site.longitude)[0])
        model["tiles"]["power_w"][:, minute-2:minute+3] = 900
        corrected, _, _ = beam_projection(center, model, self.site, "UTC", cells, cells, np.ones(1), None)
        np.testing.assert_allclose(corrected, [.1])

        model["tiles"]["power_w"].fill(4000)
        model["tiles"]["coverage_pct"].fill(20)
        corrected, _, _ = beam_projection(center, model, self.site, "UTC", cells, cells, np.full(1, .2), None)
        np.testing.assert_allclose(corrected, [.1])
        # A supported center is insufficient when the two shoulders have sparse PV history.
        corrected, _, _ = beam_projection(center, model, self.site, "UTC", cells, cells, np.ones(1), None)
        np.testing.assert_allclose(corrected, [.1])

    def test_beam_projection_preserves_one_supported_shoulder_and_terrain_crossing(self):
        times = pd.date_range("2025-05-11 06:30", periods=5, freq="2.5min", tz="UTC")
        sun = self.site.get_solarposition(times)
        center = sun.iloc[-1:]
        model = self.narrow_shadow_model(sun)
        cells = model["beam_transmission"]
        corrected, _, _ = beam_projection(center, model, self.site, "UTC", cells, cells, np.ones(1), None)
        np.testing.assert_allclose(corrected, [.1])

        model = self.narrow_shadow_model(center)
        cells = model["beam_transmission"]
        height = (sun.apparent_elevation.iat[0] + center.apparent_elevation.iat[0]) / 2
        horizon = {"points": [[angle, height] for angle in range(0, 360, 90)]}
        corrected, _, _ = beam_projection(center, model, self.site, "UTC", cells, cells, np.ones(1), horizon)
        np.testing.assert_allclose(corrected, [.1])

    def test_stable_winter_beam_can_establish_shade_under_eight_degrees(self):
        mid = pd.date_range("2025-12-25 13:45", periods=7, freq="10min", tz="UTC")
        observed_sun = self.site.get_solarposition(mid)
        cosine = np.cos(np.radians(observed_sun.apparent_zenith))
        observed = pd.DataFrame({"ghi": 650 * cosine + 22, "dhi": 22., "temp": 2., "wind": 2.,
                                 "duration": 10, "source": "observed"}, index=mid)
        intervals = stable_intervals(observed, self.site)
        self.assertIn(mid[4], intervals.index)
        self.assertLess(float(observed_sun.elevation.iloc[4]), 8)
        self.assertLess(float(observed.ghi.iloc[4]), 110)
        high_diffuse = observed.assign(dhi=observed.ghi * .85)
        self.assertTrue(stable_intervals(high_diffuse, self.site).empty)

        times = pd.date_range("2025-12-25 14:20:30", periods=10, freq="min", tz="UTC")
        labels = matched_minutes(times, intervals)
        sun = self.site.get_solarposition(times)
        weather = intervals.reindex(labels).set_axis(times)
        beam, diffuse = physical_components(sun, self.site, self.roofs, weather)
        power = beam * .30 + diffuse
        samples = transmission_samples(power, power.notna(), sun, weather, intervals,
                                       labels, self.site, self.roofs, "UTC")["south"]
        self.assertEqual(len(samples), 10)
        np.testing.assert_allclose(samples.transmission, .30)

    def test_coarse_observed_averages_cannot_fit_minute_beam_cells(self):
        mid = pd.date_range("2025-05-11 09:00", periods=5, freq="30min", tz="UTC")
        observations = self.site.get_clearsky(mid).assign(temp=15., wind=2., duration=30, source="satellite")
        self.assertTrue(stable_intervals(observations, self.site).empty)

    def test_second_similar_roof_does_not_veto_recurring_common_shade(self):
        roofs = {**self.roofs, "nearby": {"azimuth": 187, "tilt": 47, "kwp": 5}}
        mid = pd.date_range("2025-05-11 09:55", periods=5, freq="h", tz="UTC")
        archive = self.site.get_clearsky(mid).assign(temp=15., wind=2., cloud_cover=0.)
        intervals = stable_intervals(archive, self.site, archive=True)
        times = pd.date_range(mid[1] - pd.Timedelta(minutes=29.5), periods=60, freq="min")
        labels = matched_minutes(times, intervals)
        sun = self.site.get_solarposition(times)
        weather = intervals.reindex(labels).set_axis(times)
        beam, diffuse = physical_components(sun, self.site, roofs, weather)
        power = beam*.35 + diffuse
        samples = transmission_samples(power, power.notna(), sun, weather, intervals,
                                       labels, self.site, roofs, "UTC")
        for result in samples.values():
            self.assertEqual(len(result), 60)
            np.testing.assert_allclose(result.transmission, .35)

    def test_beam_cells_fade_to_zero_confidence_at_lowest_sun_angle(self):
        sun = pd.DataFrame({"azimuth": [210., 210., 210.], "elevation": [3.5, 6., 8.]})
        cells = [[int(cell), 250] for cell in angle_cells(sun)]
        factor, weight = transmission_at(sun, cells)
        np.testing.assert_allclose(factor, [1., .25, .25])
        np.testing.assert_allclose(weight, [0., .5, 1.])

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
