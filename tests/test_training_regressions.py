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


"""Guard training reuse, historical refresh, AC limits and local-day totals."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import pvlib

import data_sources
import pv_model
import service
from output_config import FORECAST_POWER, WEATHER
from shade_profile import model_entries, power_curves, preview
from shade_settings import (PROFILE_VERSION, compatible_training_entries, training_signature,
                            training_source_signatures)
from start_profile import cap_inverter_quantiles, limit_inverter_power


class HistoricalTrainingTest(unittest.TestCase):
    def setUp(self):
        self.config = deepcopy(pv_model.CFG)
        self.ids = pv_model.STRING_IDS
        self.original = deepcopy(self.config)
        self.profile = {
            "profile_version": PROFILE_VERSION,
            "training_signature": training_signature(self.original),
            "published": "2025-01-01T00:00:00+00:00",
            "strings": {scope: {"tiles": {"power_w": [[12]]}} for scope in self.ids},
        }

    def test_old_profile_matches_each_unchanged_measured_string(self):
        changed = self.config["strings"][0]
        changed["geometry"]["tilt"] += 5
        self.assertEqual(set(compatible_training_entries(self.profile, self.config)), set(self.ids[1:]))
        self.assertNotIn("tiles", model_entries(self.config, self.profile)[changed["id"]])
        self.assertIn("tiles", model_entries(self.config, self.profile)[self.ids[1]])

    def test_reuse_detects_station_and_measurement_changes(self):
        self.profile["training_sources"] = training_source_signatures(self.original)
        self.config["strings"][0]["field"] += "_new"
        self.assertEqual(set(compatible_training_entries(self.profile, self.config)), set(self.ids[1:]))
        self.config["training_station"] = {"provider": "dwd", "id": "03287"}
        self.assertEqual(compatible_training_entries(self.profile, self.config), {})

    def test_manual_training_excludes_incompatible_profile_when_no_data(self):
        self.config["strings"][0]["geometry"]["tilt"] += 5
        with (TemporaryDirectory() as folder,
                patch.object(pv_model, "STATE", Path(folder)),
                patch.object(pv_model, "CFG", self.config),
                patch.object(pv_model, "stored_profile", return_value=self.profile),
                patch.object(pv_model, "training_inputs", return_value=(pd.DataFrame(), None)) as history):
            result = pv_model.train(force=True)
        self.assertEqual(set(result["strings"]), set(self.ids[1:]))
        self.assertTrue(history.call_args.kwargs["refresh_pv"])

    def test_manual_run_reads_and_replaces_completed_measurement_cache(self):
        scope = self.ids[0]
        month = pd.Timestamp("2025-01-01", tz="UTC")
        fixture = pd.DataFrame({scope: [213.]}, index=pd.DatetimeIndex([month]))
        corrected = fixture * 2
        with TemporaryDirectory() as directory:
            root = Path(directory)
            minute = root / "training-minutes"
            quarter = root / "training"
            minute.mkdir()
            quarter.mkdir()
            for cache in (minute, quarter):
                fixture.to_pickle(cache / "sma-202501.pkl")
            with (patch.object(pv_model, "STATE", root), patch.object(pv_model, "actual", return_value=corrected)):
                self.assertEqual(list(pv_model.minute_measurements(month, month + pd.offsets.MonthBegin()))[0].iloc[0, 0],
                                 213.)
                result, = pv_model.minute_measurements(month, month + pd.offsets.MonthBegin(), refresh_pv=True)
                pd.testing.assert_frame_equal(result, corrected)
                pd.testing.assert_frame_equal(pd.read_pickle(minute / "sma-202501.pkl"), corrected)
            config = {**self.config, "train_from": "2025-01-01", "use_training_weather": False}

            def quarter_data(left, *_args, **_kwargs):
                return corrected if left == month else corrected.iloc[:0]

            with (patch.object(data_sources, "CFG", config), patch.object(data_sources, "STATE", root),
                  patch.object(data_sources, "actual", side_effect=quarter_data)):
                previous, _ = data_sources.training_inputs()
                result, _ = data_sources.training_inputs(refresh_pv=True)
            self.assertEqual(previous.iloc[0, 0], 213.)
            self.assertEqual(result.iloc[0, 0], 426.)
            pd.testing.assert_frame_equal(pd.read_pickle(quarter / "sma-202501.pkl"), corrected)


class InverterCapTest(unittest.TestCase):
    def test_curve_and_manual_preview_use_same_shared_ac_ceiling(self):
        geometry = {"kwp": 7, "azimuth": 180, "tilt": 30, "inverter": "shared", "ac_limit_w": 6000}
        config = {"latitude": 50.1, "longitude": 8.7, "timezone": "UTC", "elevation_m": 115,
                  "strings": [{"id": name, "geometry": geometry} for name in ("east", "west")]}
        points = [{"time": "11:30", "w": 8000}]
        overrides = {"east": {"06-05": points}}
        position = pvlib.location.Location(config["latitude"], config["longitude"], tz="UTC", altitude=115)
        times = pd.DatetimeIndex([pd.Timestamp("2026-06-05T11:30Z")])
        sun = position.get_solarposition(times)
        weather = position.get_clearsky(times, solar_position=sun).assign(temp=20., wind=1.)
        clear, forecast, _, _ = power_curves(sun, model_entries(config, {}), position, "UTC", overrides, weather)
        self.assertAlmostEqual(clear.iloc[0].sum(), 6000)
        self.assertAlmostEqual(forecast.iloc[0].sum(), 6000)
        self.assertAlmostEqual(
            preview({}, config, "east", times[0].date(), points)[11*60+30][2],
            clear.iloc[0]["east"], places=0)

    def test_live_inverter_adjustment_cannot_raise_shared_output_above_limit(self):
        now = pd.Timestamp("2026-06-05T11:30Z")
        recent = pd.date_range(now - pd.Timedelta(minutes=2), periods=2, freq="min")
        targets = pd.DatetimeIndex([now + pd.Timedelta(minutes=5)])
        weather = pd.DataFrame({"weather_model":"run", "weather_interval_min":15,
                                "dni":600., "ghi":600., "dhi":50.},
                               index=pd.date_range(now - pd.Timedelta(minutes=7.5), periods=3, freq="15min"))
        scopes = service.STRING_IDS
        roof = {"inverter":"shared", "ac_limit_w":6000}
        strings = [{"id": scope, "geometry": roof} for scope in scopes]
        actual = pd.DataFrame(4400., index=recent, columns=scopes)
        baseline = pd.DataFrame(3000., index=weather.index, columns=scopes)

        def calculated(frame, *_args, **_kwargs):
            return None, pd.DataFrame(3000., index=frame.index, columns=scopes)

        with (patch.object(service, "STRINGS", strings), patch.object(service, "predict", side_effect=calculated)):
            adjusted = service.apply_live_power(now, targets, weather, baseline, actual, {})
        self.assertAlmostEqual(adjusted.at[targets[0], "gesamt"], 6000.)

    def test_limits_apply_to_whole_inverter_and_preserve_unconfigured_scope(self):
        roof = {"inverter":"shared", "ac_limit_w":6000}
        parameters = {"east":roof, "west":roof}
        data = pd.DataFrame({"east":[8000., 7000.], "west":[6000., np.nan], "third":[9400., 4700.]})
        capped = limit_inverter_power(data, parameters)
        np.testing.assert_allclose(capped[["east", "west"]].sum(axis=1), [6000., 6000.])
        pd.testing.assert_series_equal(capped["third"], data["third"])
        self.assertTrue(np.isnan(capped.at[1, "west"]))
        bounds = cap_inverter_quantiles(data.assign(gesamt=24000.), parameters)
        self.assertEqual(bounds["gesamt"].max(), 6000)
        self.assertEqual(bounds["east"].max(), 6000)


class LocalDayEnergyTest(unittest.TestCase):
    def test_daily_output_prorates_a_lord_howe_transition_and_marks_gaps(self):
        zone = "Australia/Lord_Howe"
        with patch.object(service, "TZ", zone):
            now = pd.Timestamp("2026-04-04T13:15Z")
            start, end = service.day_boundaries(now, 0)
            step = pd.Timedelta(hours=1)
            slots = pd.date_range(start.floor(step), end, freq=step, inclusive="left")
            self.assertEqual((end - start).total_seconds() / 3600, 24.5)
            self.assertEqual(len(slots), 25)
            forecast = pd.DataFrame({"gesamt":1000.}, index=slots)
            self.assertAlmostEqual(service.daily_energy(forecast, start, end, 60).at[start, "gesamt"], 24.5)
            self.assertTrue(np.isnan(service.daily_energy(forecast.drop(slots[1]), start, end, 60).at[start, "gesamt"]))
            rows = [service.line(FORECAST_POWER, {"scope":"gesamt", "model":WEATHER},
                                 {"w":1000.}, stamp) for stamp in slots]
            with (patch.dict(service.FORECAST, weather_step=60, weather_days=0),
                  patch.object(service, "published_curve_rows", return_value=pd.DataFrame()),
                  patch.object(service, "sun_data", return_value=pd.DataFrame({"elevation":30.}, index=slots))):
                points = service.daily_curve_points(now, start + step, rows)
            weather = next(point for point in points if point.tags == {"scope":"gesamt", "model":WEATHER})
            self.assertEqual(weather.fields["complete"], 1)
            self.assertAlmostEqual(weather.fields["kwh"], 24.5)

    def test_a_partial_interval_before_midnight_is_included(self):
        start = pd.Timestamp("2026-02-01T18:15Z")
        end = start + pd.Timedelta(hours=24)
        slots = pd.date_range(start.floor("h"), end, freq="h", inclusive="left")
        forecast = pd.DataFrame({"gesamt":1000.}, index=slots)
        self.assertEqual(service.daily_energy(forecast, start, end, 60).at[start, "gesamt"], 24.)

