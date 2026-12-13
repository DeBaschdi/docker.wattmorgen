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

"""Verify that gain calibration preserves recurring local shade."""
from datetime import date, timedelta
import unittest

import numpy as np
import pandas as pd
from pvlib.location import Location

from beam_shade import (calibrated_gain, calibration_samples, matched_minutes,
                        stable_intervals, transmission_samples)
from start_profile import physical_components


class GainCalibrationTest(unittest.TestCase):
    def records(self, days=8, ratio=.88, sectors=(10, 11, 12)):
        return pd.DataFrame([
            {"date": date(2025, 5, 10) + timedelta(days=day), "sector": sector, "ratio": value}
            for day in range(days)
            for sector in sectors
            for value in (ratio, ratio, .55)
        ])

    def test_upper_envelope_recovers_gain_with_shadow_and_one_bad_day(self):
        rows = self.records()
        last = rows.date.max()
        rows.loc[rows.date.eq(last), "ratio"] = 1.22
        gain = calibrated_gain(rows)
        self.assertAlmostEqual(gain["gain"], .904)
        self.assertEqual(gain["days"], 7)
        self.assertEqual(gain["intervals"], 42)

    def test_uncertain_or_heavily_shaded_inputs_keep_uncalibrated_model(self):
        for rows in (self.records(days=4), self.records(ratio=.56), self.records(sectors=(10,)),
                     self.records(ratio=1.30), self.records().iloc[0:0]):
            with self.subTest(rows=len(rows)):
                self.assertIsNone(calibrated_gain(rows))

    def test_requires_fine_complete_irradiance_temperature_and_wind_samples(self):
        site = Location(50, 8, tz="UTC")
        roofs = {"south": {"azimuth": 180, "tilt": 45, "kwp": 5}}
        midpoints = pd.date_range("2025-05-11 09:55", periods=5, freq="10min", tz="UTC")
        observations = site.get_clearsky(midpoints).assign(temp=15., wind=2.)
        intervals = stable_intervals(observations, site)
        times = pd.date_range("2025-05-11 10:00:30", periods=30, freq="1min", tz="UTC")
        labels = matched_minutes(times, intervals)
        sun = site.get_solarposition(times)
        weather = intervals.reindex(labels).set_axis(times)
        beam, diffuse = physical_components(sun, site, roofs, weather)
        power = (beam + diffuse) * .88
        valid = power.notna()
        valid.iloc[:3] = False
        weather.loc[times[10:20], "wind"] = np.nan

        result = calibration_samples(power, valid, sun, weather, intervals,
                                     labels, site, roofs, "UTC")["south"]
        self.assertEqual(result.index.tolist(), [midpoints[3]])
        np.testing.assert_allclose(result.ratio, [.88])
        coarse = intervals.assign(duration=30)
        result = calibration_samples(power, power.notna(), sun, weather, coarse,
                                     labels, site, roofs, "UTC")["south"]
        self.assertTrue(result.empty)


class TransmissionEvidenceTest(unittest.TestCase):
    def setUp(self):
        site = Location(50, 8, tz="UTC")
        roofs = {"south": {"azimuth": 180, "tilt": 45, "kwp": 5},
                 "southwest": {"azimuth": 210, "tilt": 45, "kwp": 5}}
        midpoints = pd.date_range("2025-05-11 09:55", periods=5, freq="10min", tz="UTC")
        weather = site.get_clearsky(midpoints).assign(temp=15., wind=2.)
        intervals = stable_intervals(weather, site)
        times = pd.date_range("2025-05-11 10:00:30", periods=30, freq="1min", tz="UTC")
        labels = matched_minutes(times, intervals)
        sun = site.get_solarposition(times)
        weather = intervals.reindex(labels).set_axis(times)
        self.variables = (sun, weather, intervals, labels, site, roofs, "UTC")
        self.beam, self.diffuse = physical_components(sun, site, roofs, weather)

    def test_fine_trust_bypasses_sibling_witness_without_bypassing_completeness(self):
        power = (self.beam * .25 + self.diffuse) * .90
        valid = power.notna()
        valid.iloc[:4, 0] = False
        trusted = pd.DataFrame({"south": True, "southwest": False}, index=power.index)
        args = (power, valid, *self.variables)

        default = transmission_samples(*args, gains={"south": .90, "southwest": .90})
        self.assertTrue(default["south"].empty)
        self.assertEqual(len(default["southwest"]), 10)
        calibrated = transmission_samples(*args, gains={"south": .90, "southwest": .90},
                                          trust_observation=trusted)
        self.assertEqual(len(calibrated["south"]), 20)
        pd.testing.assert_frame_equal(calibrated["southwest"], default["southwest"])
        np.testing.assert_allclose(calibrated["south"].transmission, .25)

    def test_short_shared_drop_can_survive_only_on_the_trusted_scope(self):
        power = self.beam + self.diffuse
        power.iloc[14] = (self.beam * .55 + self.diffuse).iloc[14]
        args = (power, power.notna(), *self.variables)
        default = transmission_samples(*args)
        self.assertEqual(len(default["south"]), 29)
        self.assertEqual(len(default["southwest"]), 29)
        trusted = pd.DataFrame(False, index=power.index, columns=power.columns)
        trusted.iloc[14, 0] = True
        result = transmission_samples(*args, trust_observation=trusted)
        self.assertEqual(len(result["south"]), 30)
        self.assertAlmostEqual(result["south"].transmission.iloc[14], .55)
        pd.testing.assert_frame_equal(result["southwest"], default["southwest"])
