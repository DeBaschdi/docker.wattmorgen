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


if __name__ == "__main__":
    unittest.main()
