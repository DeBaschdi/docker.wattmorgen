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
from shade_schedule import TrainingSchedule
from shade_settings import (PROFILE_VERSION_FIELDS, compatible_training_entries, training_signature,
                            training_source_signatures)
from start_profile import cap_inverter_quantiles, limit_inverter_power, physical_components


class HistoricalTrainingTest(unittest.TestCase):
    def setUp(self):
        self.config = deepcopy(pv_model.CFG)
        self.ids = pv_model.STRING_IDS
        self.original = deepcopy(self.config)
        self.profile = {
            **PROFILE_VERSION_FIELDS,
            "training_signature": training_signature(self.original),
            "published": "2025-01-01T00:00:00+00:00",
            "strings": {scope: {"tiles": {"power_w": [[12]]}} for scope in self.ids},
        }

    def test_strings_with_the_same_view_receive_independent_sun_evidence(self):
        roof = {"tilt":46,"azimuth":359}
        self.assertTrue(pv_model.one_solar_view({"a":roof}))
        self.assertTrue(pv_model.one_solar_view({"a":roof,"b":{"tilt":48,"azimuth":4}}))
        self.assertFalse(pv_model.one_solar_view({"a":roof,"b":{"tilt":48,"azimuth":75}}))

    def test_a_dark_or_missing_roof_adds_no_independent_witness(self):
        time = pd.date_range("2026-07-12T10:00Z", periods=2, freq="min")
        roofs = {"a":{"tilt":46,"azimuth":213}, "b":{"tilt":48,"azimuth":215},
                 "c":{"tilt":42,"azimuth":35}}
        evidence = pd.DataFrame({"a":[True,True],"b":[True,True],"c":[False,True]}, index=time)
        witnesses = pv_model.independent_witnesses(evidence, pv_model.roof_separation(roofs))
        self.assertFalse(witnesses.loc[time[0],"a"])
        self.assertTrue(witnesses.loc[time[1],"a"])

    def test_shared_dim_does_not_remove_an_unaffected_roof(self):
        times = pd.date_range("2026-06-05T11:00Z", periods=25, freq="min")
        power = pd.DataFrame({"a":280.,"b":230.,"c":180.}, index=times)
        power.loc[times[12],["a","b"]] *= .5
        roofs = {"a":{"tilt":35,"azimuth":145,"kwp":.6}, "b":{"tilt":35,"azimuth":220,"kwp":.5},
                 "c":{"tilt":25,"azimuth":180,"kwp":.4}}
        with patch.object(pv_model,"STRING_IDS",list(roofs)):
            flagged = pv_model.common_cloud_minutes(power,roofs,per_string=True)
            self.assertEqual(flagged.loc[times[12]].to_dict(),{"a":True,"b":True,"c":False})
            same_plane = {**roofs,"b":{**roofs["a"],"kwp":.5}}
            flagged = pv_model.common_cloud_minutes(power,same_plane,per_string=True)
            self.assertFalse(flagged.loc[times[12]].any())

    def test_profile_version_queues_update_but_retains_compatible_profile_for_forecasts(self):
        current = {**self.profile, "training_sources": training_source_signatures(self.original)}
        now = pd.Timestamp("2026-12-17T05:30:00Z")
        completed_day = (now - pd.Timedelta(days=1)).date()
        status = {"last_complete_slot": completed_day.isoformat()}
        for version in (11, 12, 17):
            with self.subTest(version=version):
                previous = {**current, "profile_version": version}
                previous.pop("profile_revision")
                self.assertEqual(set(compatible_training_entries(previous, self.original)), set(self.ids))
                needs_training = pv_model.profile_needs_training(previous, self.original)
                self.assertTrue(needs_training)
                job = TrainingSchedule("UTC", status).due(now, needs_training=needs_training,
                                                          completed_day=completed_day)
                self.assertEqual(job.kind, "initial")
                self.assertFalse(pv_model.profile_needs_training(previous, {**self.original, "strings": []}))
        needs_training = pv_model.profile_needs_training(current, self.original)
        self.assertFalse(needs_training)
        self.assertIsNone(TrainingSchedule("UTC", status).due(now, needs_training=needs_training,
                                                             completed_day=completed_day))

    def test_confirmed_watts_shape_the_clear_curve_and_preserve_weather_beam_fit(self):
        source = self.config["strings"][0]
        scope, geometry = source["id"], source["geometry"]
        config = {**self.config, "strings": [source]}
        site = pvlib.location.Location(config["latitude"], config["longitude"], tz="UTC")
        times = pd.DatetimeIndex(["2026-06-15T12:15:00Z"])
        sun = site.get_solarposition(times)
        weather = pd.DataFrame({"ghi": 140., "dni": 0., "dhi": 140., "temp": 18., "wind": 1.}, index=times)
        entry = {"beam_transmission": [[0, 0]], "tiles": {"power_w": np.full((366, 1440), 750.),
                                                          "coverage_pct": np.full((366, 96), 100)}}
        profile = {**PROFILE_VERSION_FIELDS, "training_signature": training_signature(config),
                   "strings": {scope: entry}}
        previous = {**profile, "profile_version": 11}
        compatible = {**profile, "profile_version": 12}
        with patch("shade_profile.transmission_at", return_value=(np.zeros(1), np.ones(1))):
            clear, forecast, _, _ = power_curves(sun, model_entries(config, profile), site, "UTC", weather=weather)
            old_clear, old_weather, _, _ = power_curves(sun, model_entries(config, previous), site, "UTC",
                                                        weather=weather)
            compatible_clear, _, _, _ = power_curves(sun, model_entries(config, compatible), site, "UTC",
                                                    weather=weather)
        _, diffuse = physical_components(sun, site, {scope: geometry}, weather)
        self.assertAlmostEqual(clear.at[times[0], scope], 750.)
        self.assertNotAlmostEqual(old_clear.at[times[0], scope], 750.)
        pd.testing.assert_frame_equal(compatible_clear, clear)
        self.assertAlmostEqual(forecast.at[times[0], scope], diffuse.at[times[0], scope])
        pd.testing.assert_frame_equal(forecast, old_weather)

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
        clear, forecast, _, _ = power_curves(sun, model_entries(config, {}), position, "UTC", overrides, weather,
                                              manual_context=(config, None))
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
    def test_publish_clear_refreshes_yesterday_at_its_own_midnight(self):
        zone = "Australia/Lord_Howe"
        now = pd.Timestamp("2026-04-06T01:15Z")
        profile = {"published": "current"}

        def curves(grid, active_profile, *, clear, clear_interval_minutes):
            self.assertIs(active_profile, profile)
            self.assertTrue(clear)
            self.assertEqual(clear_interval_minutes, 15)
            power = pd.DataFrame({"roof": 1000.}, index=grid.index)
            return power, power, power / 10, power * 0

        with (patch.dict(service.FORECAST, clear_step=60, clear_days=1),
              patch.object(service, "TZ", zone), patch.object(service, "STRING_IDS", ["roof"]),
              patch.object(service, "prediction_curves", side_effect=curves),
              patch.object(service, "write") as write):
            yesterday, today = service.day_boundaries(now, -1)
            tomorrow, stop = service.day_boundaries(now, 1)
            service.publish_clear(now, profile)

        rows = [point for call in write.call_args_list for point in call.args[0]
                if point.tags["scope"] == "gesamt"]
        daily = {point.timestamp: point.fields["kwh"] for point in rows if point.measurement == "clear_daily"}
        self.assertEqual(daily, {int(yesterday.timestamp()): 24.5,
                                 int(today.timestamp()): 24., int(tomorrow.timestamp()): 24.})
        times = pd.to_datetime([point.timestamp for point in rows if point.measurement == "clear_power"],
                               unit="s", utc=True)
        expected = pd.date_range(yesterday, today, freq="h", inclusive="left").append(
            pd.date_range(today, stop, freq="h", inclusive="left"))
        pd.testing.assert_index_equal(times, expected)
        self.assertEqual({point.measurement for point in rows}, {"clear_power", "clear_daily"})
        self.assertTrue(all(call.args[1] == service.POLICY for call in write.call_args_list))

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

