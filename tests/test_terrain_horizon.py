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

import io
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pandas as pd
from pvlib.location import Location

from shade_profile import power_curves
from terrain_horizon import direct_visibility, fetch_horizon, normalise_horizon


SITE = 46.82, 9.85
SNAPSHOT = {"source": "pvgis", "latitude": SITE[0], "longitude": SITE[1],
            "points": [[0, 10], [90, 8], [180, 0], [270, 20]]}


def provider_payload():
    rows = [{"A": float(angle / 2), "H_hor": float(abs(angle / 20))}
            for angle in range(-360, 361, 15)]
    return {"inputs": {"location": {"latitude": SITE[0], "longitude": SITE[1], "elevation": 1557}},
            "outputs": {"horizon_profile": rows}}


class TerrainHorizonTest(unittest.TestCase):
    def test_pvgis_conversion_keeps_48_sectors_in_north_clockwise_order(self):
        body = provider_payload()
        with patch("terrain_horizon.urlopen", return_value=io.BytesIO(json.dumps(body).encode())) as open_request:
            horizon = fetch_horizon(*SITE)
        request = open_request.call_args.args[0]
        url = urlsplit(request.full_url)
        self.assertEqual((url.scheme, url.netloc, url.path),
                         ("https", "re.jrc.ec.europa.eu", "/api/v5_3/printhorizon"))
        self.assertEqual(parse_qs(url.query), {"lat": ["46.82"], "lon": ["9.85"], "outputformat": ["json"]})
        self.assertEqual(len(horizon["points"]), 48)
        self.assertEqual([horizon["points"][i] for i in (0, 12, 24, 36, 47)],
                         [[0., 18.], [90., 9.], [180., 0.], [270., 9.], [352.5, 17.25]])

    def test_invalid_fetches_are_rejected(self):
        invalid = provider_payload()
        invalid["outputs"]["horizon_profile"][1]["A"] = -174
        location = provider_payload()
        location["inputs"]["location"]["latitude"] += 1
        bad_north = provider_payload()
        bad_north["outputs"]["horizon_profile"][-1]["H_hor"] = 25
        for value in (invalid, location, bad_north, {"outputs": {}}, None):
            with self.subTest(value=value), patch("terrain_horizon.urlopen",
                                                   return_value=io.BytesIO(json.dumps(value).encode())):
                with self.assertRaises(ValueError):
                    fetch_horizon(*SITE)
        with patch("terrain_horizon.urlopen", return_value=io.BytesIO(b"x" * (65 * 1024))):
            with self.assertRaisesRegex(ValueError, "zu groß"):
                fetch_horizon(*SITE)

    def test_saved_snapshot_requires_valid_location_and_circular_coverage(self):
        self.assertIsNone(normalise_horizon(None, *SITE))
        shuffled = {**SNAPSHOT, "points": [[180, 0], [360, 10], [90, 8], [0, 10], [270, 20]]}
        self.assertEqual(normalise_horizon(shuffled, *SITE), SNAPSHOT)
        with self.assertRaisesRegex(ValueError, "andere"):
            normalise_horizon(SNAPSHOT, SITE[0] + .1, SITE[1])
        for points in ([[0, 10], [20, 2], [40, 4], [60, 6]],
                       [[0, 10], [90, 8], [180, 0], [270, np.nan]],
                       [[0, True], [90, 8], [180, 0], [270, 20]],
                       [[0, 10], [90, 8], [180, 0], [270, 20], [360, 2]]):
            with self.subTest(points=points), self.assertRaises(ValueError):
                normalise_horizon({**SNAPSHOT, "points": points}, *SITE)

    def test_elevation_interpolates_across_north_and_missing_values_are_blocked(self):
        hours = pd.date_range("2025-03-01", periods=5, freq="h", tz="UTC")
        solar = pd.DataFrame({"azimuth": [315, 0, 45, 180, np.nan], "elevation": [14, 11, 9, 0, 20],
                              "apparent_elevation": [14.9, 10.1, 9, .2, 20]}, index=hours)
        photo = direct_visibility(solar, SNAPSHOT)
        pd.testing.assert_series_equal(photo, pd.Series([False, True, False, True, False], index=hours,
                                                        name="apparent_elevation"))
        self.assertTrue(direct_visibility(solar, None).all())
        self.assertFalse(direct_visibility(solar.drop(columns="apparent_elevation"), SNAPSHOT).iloc[3])

    def test_only_crossing_intervals_use_minute_means_with_half_hour_timezone(self):
        zone = "Australia/Adelaide"
        site = Location(-34.93, 138.6, tz=zone)
        centre = pd.Timestamp("2026-06-21 08:07:30", tz=zone)
        height = float(site.get_solarposition(centre - pd.Timedelta(minutes=1)).apparent_elevation.iloc[0])
        horizon = {"points": [[angle, height] for angle in range(0, 360, 90)]}
        models = {
            "east": {"geometry": {"kwp": 4, "tilt": 35, "azimuth": 65}},
            "north": {"geometry": {"kwp": 2.5, "tilt": 22, "azimuth": 0}},
        }

        def display_climate(index):
            return pd.DataFrame({"temp": 9., "wind": 2.}, index=index)

        for minutes in (5, 15):
            with self.subTest(minutes=minutes):
                interval = pd.Timedelta(minutes=minutes)
                times = pd.DatetimeIndex([centre - interval, centre, centre + interval])
                solar = site.get_solarposition(times)
                minutes_sun = site.get_solarposition(pd.date_range(
                    centre - interval / 2 + pd.Timedelta(seconds=30), periods=minutes, freq="min"))
                visible = direct_visibility(minutes_sun, horizon)
                self.assertGreater(visible.sum(), 0)
                self.assertLess(visible.sum(), minutes)
                options = {"terrain_horizon": horizon, "climate": display_climate}
                midpoint = power_curves(solar, models, site, zone, **options)
                minute = power_curves(minutes_sun, models, site, zone, **options)
                interval_curves = power_curves(solar, models, site, zone, **options, clear_interval_minutes=minutes)
                for actual, single, sampled in zip(interval_curves, midpoint, minute):
                    pd.testing.assert_index_equal(actual.index, times)
                    pd.testing.assert_frame_equal(actual.iloc[[0, 2]], single.iloc[[0, 2]], check_exact=True)
                    pd.testing.assert_series_equal(actual.iloc[1], sampled.mean(), check_names=False)
                self.assertLess(interval_curves[0].at[centre, "east"], midpoint[0].at[centre, "east"])
                self.assertGreater(interval_curves[0].at[centre, "east"], 0)

    def test_no_horizon_and_weather_keep_their_point_values(self):
        site = Location(*SITE, tz="UTC")
        times = pd.date_range("2026-03-21 07:07:30Z", periods=4, freq="15min")
        sun = site.get_solarposition(times)
        height = float(sun.apparent_elevation.iloc[1])
        horizon = {"points": [[angle, height] for angle in range(0, 360, 90)]}
        models = {"roof": {"geometry": {"kwp": 4, "tilt": 35, "azimuth": 65}}}
        weather = site.get_clearsky(times, solar_position=sun).assign(temp=7., wind=1.)
        for kwargs in ({}, {"weather": weather, "terrain_horizon": horizon}):
            midpoint = power_curves(sun, models, site, "UTC", **kwargs)
            intervals = power_curves(sun, models, site, "UTC", **kwargs, clear_interval_minutes=15)
            for unchanged, actual in zip(midpoint, intervals):
                pd.testing.assert_frame_equal(actual, unchanged, check_exact=True)


if __name__ == "__main__":
    unittest.main()
