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

import io
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import pvlib

from climate_reference import MONTHS, historical_thermal, local_weather, monthly_reference, reference_weather
from data_sources import VARS, weather_from_snapshot
from forecast_band import member_weather
from shade_profile import power_curves


class ClimateReferenceTest(unittest.TestCase):
    def setUp(self):
        self.config = {"latitude": -37.81, "longitude": 144.96, "timezone": "Australia/Melbourne"}
        self.months = {"temp": [21, 21, 18, 15, 12, 10, 9, 10, 12, 14, 17, 19], "wind": [4] * 12}
        parameter = {"T2M": dict(zip(MONTHS, self.months["temp"])),
                     "WS10M": dict(zip(MONTHS, self.months["wind"]))}
        self.reply = json.dumps({"properties": {"parameter": parameter}}).encode()

    def test_local_day_reference_is_cached_and_can_be_replayed_offline(self):
        times = pd.to_datetime(["2026-01-15T13:00Z", "2026-01-16T12:59Z", "2026-07-16T01:00Z"])
        with TemporaryDirectory() as state, patch("climate_reference.urlopen", return_value=io.BytesIO(self.reply)) as request:
            expected = local_weather(times, self.config, state=state, fetch=True)
            self.assertEqual(expected.temp.iloc[:2].tolist(), [21, 21])
            self.assertEqual(expected.temp.iloc[2], 9)
            self.assertEqual(expected.wind.tolist(), [4, 4, 4])
            self.assertIn("latitude=-37.810000", request.call_args.args[0])
            cached = local_weather(times, self.config, state=state, fetch=True)
            other_site = local_weather(times, {**self.config, "latitude": -34}, state=state)
            self.assertEqual(other_site.temp.tolist(), [20, 20, 20])
            request.assert_called_once()
            pd.testing.assert_frame_equal(cached, expected)
            checkpoint = monthly_reference(self.config, state=state)
        pd.testing.assert_frame_equal(reference_weather(times, self.config["timezone"], checkpoint), expected)

    def test_year_boundary_and_leap_day_are_interpolated(self):
        local = pd.to_datetime(["2023-12-31", "2024-01-01", "2024-02-28", "2024-02-29", "2024-03-01"])
        values = reference_weather(local, "UTC", self.months).temp.to_numpy()
        self.assertTrue(np.all((19 < values[:2]) & (values[:2] < 21)))
        self.assertLess(values[1] - values[0], 0.1)
        self.assertTrue(np.all(np.diff(values[2:]) < 0))

    def test_missing_climate_does_not_replace_valid_historical_fields(self):
        times = pd.date_range("2026-12-25", periods=2, freq="h", tz="UTC")
        observed = pd.DataFrame({"temp": [-15, np.nan], "wind": [np.nan, 0]}, index=times)
        archived = pd.DataFrame({"temp": [10, 12], "wind": [6, 8]}, index=times)
        with TemporaryDirectory() as state, patch("climate_reference.urlopen", side_effect=TimeoutError) as request:
            fallback = local_weather(times, self.config, state=state, fetch=True)
            result = historical_thermal(times, self.config, observed=observed, archived=archived, state=state)
            request.assert_called_once()
        self.assertEqual(fallback.attrs["source"], "default")
        self.assertEqual(result.temp.tolist(), [-15, 12])
        self.assertEqual(result.wind.tolist(), [6, 0])
        self.assertEqual(result.temp_source.tolist(), ["observed", "forecast"])
        self.assertEqual(result.wind_source.tolist(), ["forecast", "observed"])

    def test_deterministic_and_ensemble_ingestion_keeps_missing_temperature(self):
        start = pd.Timestamp("2026-12-25 11:00", tz="UTC")
        end = start + pd.Timedelta(hours=1)
        payload = {field: [None if field == "temperature_2m" else 10.] for field in VARS.split(",")}
        payload.update(time=[int(end.timestamp())])
        scenario = {"parameters": {"models": "run"}, "response": {"hourly": payload}}
        deterministic = weather_from_snapshot(scenario, start, end)
        ensemble = {**payload, **{f"{field}_member01": payload[field] for field in VARS.split(",")}}
        member = member_weather(ensemble, 60)[0]
        self.assertEqual(len(deterministic), 4)
        self.assertEqual(deterministic.weather_model.tolist(), ["run"] * 4)
        self.assertTrue(deterministic.temp.isna().all())
        self.assertTrue(member.temp.isna().all())
        self.assertEqual(member.wind.tolist(), [10] * 4)

    def test_only_incomplete_weather_forecast_uses_climate_temperature(self):
        times = pd.date_range("2026-12-25 11:00", periods=2, freq="15min", tz="UTC")
        site = pvlib.location.Location(50.11, 8.68, tz="UTC")
        sun = site.get_solarposition(times)
        roofs = {"roof": {"geometry": {"kwp": 4, "tilt": 35, "azimuth": 180}}}
        weather = site.get_clearsky(times, solar_position=sun).assign(temp=9., wind=2.)

        def cold(index):
            return pd.DataFrame({"temp": -15., "wind": 12.}, index=index)

        def warm(index):
            return pd.DataFrame({"temp": 15., "wind": 12.}, index=index)

        def curve(climate, inputs=None):
            return power_curves(sun, roofs, site, "UTC", weather=inputs, climate=climate)[1]

        self.assertTrue((curve(cold) > curve(warm)).all(axis=None))
        pd.testing.assert_frame_equal(curve(cold, weather), curve(warm, weather))
        partial = weather.copy()
        partial.iloc[0, partial.columns.get_loc("temp")] = np.nan
        expected = partial.assign(temp=partial.temp.fillna(-15.))
        pd.testing.assert_frame_equal(curve(cold, partial), curve(warm, expected))
        self.assertEqual(curve(cold, partial).iloc[1, 0], curve(cold, weather).iloc[1, 0])

    def test_warm_and_cold_manual_measurements_share_one_power_reference(self):
        from manual_shade import recorded_watts
        from start_profile import thermal_factor

        site = pvlib.location.Location(50.11, 8.68, tz="UTC")
        roof = {"kwp": 4., "tilt": 35., "azimuth": 180.}
        observed = pd.to_datetime(["2024-12-25T12:00Z", "2025-12-25T12:00Z"])
        observed_sun = site.get_solarposition(observed)
        radiation = site.get_clearsky(observed, solar_position=observed_sun)
        archive = radiation.assign(temp=[15., -15.], wind=2.)
        factor = thermal_factor(observed_sun, roof, radiation, archive.temp, archive.wind)
        anchor = site.get_solarposition(pd.to_datetime(["2026-12-25T12:00Z"]))
        reference = lambda index: pd.DataFrame({"temp": 2., "wind": 3.}, index=index)
        config = {"latitude": 50.11, "longitude": 8.68, "timezone": "UTC"}
        with patch("manual_shade.archive_thermal_inputs", side_effect=lambda times, _: archive.loc[times]):
            watts = [recorded_watts([{"date": stamp.date().isoformat(), "time": "12:00", "w": 1500*value}],
                                    anchor, roof, site, config, None, reference)[0][0]
                     for stamp, value in factor.items()]
        self.assertAlmostEqual(watts[0], watts[1])
