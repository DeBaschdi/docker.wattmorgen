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

"""Exercises ensemble retention, readings and provider-specific publication rules."""

from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

import pandas as pd

import forecast_band
from forecast_band import EnsembleBand
from output_config import FORECAST_BOUNDS, WEATHER, WEATHER_LIVE
import service
from weather_models import MODELS, VARS
from weather_models.ilmeteo import incomplete_run
from weather_schedule import Plan, RunCache, plan_for


class WeatherAuditTest(unittest.TestCase):
    def setUp(self):
        self.now = pd.Timestamp("2026-06-15T10:00:00Z")
        self.starts = pd.date_range(self.now, periods=3, freq="15min")

    def test_partial_ensemble_keeps_quality_and_actual_member_count(self):
        data = {"time": [int((stamp + pd.Timedelta(minutes=15)).timestamp()) for stamp in self.starts]}
        for index in range(5):
            for field in VARS.split(","):
                values = [10. + index, 10. + index, 10. + index]
                if field == "wind_speed_10m" and index == 3:
                    values[2] = None
                if field == "shortwave_radiation" and index == 4:
                    values[1:] = [None, None]
                suffix = f"_member{index:02d}" if index else ""
                data[field + suffix] = values
        members = forecast_band.member_weather(data, 15, expected_members=5)
        with (patch.dict(forecast_band.FORECAST, weather_step=15),
              patch.object(forecast_band, "predict", side_effect=lambda rows, _: (None, rows[["ghi"]]))):
            band = forecast_band.ensemble_range(members, "stub", 15, self.now, {}, 10, expected_members=5)
        self.assertEqual(band.member_counts.tolist(), [5, 4])
        self.assertEqual(band.lower.index.tolist(), list(self.starts[:2]))
        self.assertAlmostEqual(band.mean.at[self.starts[1], "gesamt"], 11.5)

    def test_ifs_ensemble_fallback_never_switches_the_main_forecast(self):
        model = MODELS["ifs"]
        weather = pd.Series(model.api_model, index=self.starts[1:])
        power = pd.DataFrame({"gesamt": [500., 600.]}, index=self.starts[1:])
        regional = EnsembleBand(model.ensemble.name, 60, self.now, 51, power.iloc[:1],
                                power.iloc[:1], mean=power.iloc[:1])
        global_values = power + 50
        fallback = EnsembleBand(model.ensemble_fallbacks[0].name, 60, self.now, 51,
                                global_values, global_values, mean=global_values)
        bands = {"ifs": regional, forecast_band.source_key(model, model.ensemble_fallbacks[0]): fallback}
        with patch.dict(forecast_band.FORECAST, weather_model="ifs"):
            limits = forecast_band.points(power, self.now, bands, weather)
            mean = forecast_band.mean_points(power.index, self.now, bands, deterministic=power,
                                             weather_models=weather)
        self.assertEqual([point.fields["lower_w"] for point in limits], [500., 650.])
        self.assertEqual([point.fields["weather_model"] for point in mean], [regional.model, fallback.model])
        self.assertEqual([point.fields["w"] for point in mean], [500., 650.])
        self.assertTrue(weather.eq(model.api_model).all())

    def test_ifs_outside_europe_uses_in_order_available_global_ensemble(self):
        model = MODELS["ifs"]
        power = pd.DataFrame({"gesamt": [500., 600.]}, index=self.starts[1:])
        fallback = EnsembleBand(model.ensemble_fallbacks[0].name, 60, self.now, 51, power, power)
        probes = []
        def read(*args):
            source = args[-2]
            probes.append(source.name)
            return fallback if source is model.ensemble_fallbacks[0] else None
        with (patch.dict(forecast_band.FORECAST, weather_model="ifs"),
              patch.object(forecast_band, "read_band", side_effect=read)):
            selected = forecast_band.refresh(self.now, {})
        self.assertEqual(probes, [model.ensemble.name, fallback.model])
        self.assertEqual(list(selected.values()), [fallback])

    def test_horizon_or_expired_coverage_invalidates_only_future_bounds(self):
        horizon = pd.Timestamp("2026-06-15T11:00:00Z")
        valid = self.starts[1]
        beyond = horizon + pd.Timedelta(hours=2)
        in_horizon = self.starts[2]
        stamps = [self.now, valid, beyond, beyond, in_horizon]
        old = pd.DataFrame({"scope":"gesamt", "model":[WEATHER, WEATHER, WEATHER, WEATHER_LIVE, WEATHER],
                            "weather_model":"icon_d2"}, index=stamps)
        row = service.line(FORECAST_BOUNDS, {"scope":"gesamt", "model":WEATHER}, {"ensemble_members": 20}, valid)
        with (patch.dict(service.FORECAST, weather_step=15), patch.object(service, "frame", return_value=old)):
            stale = service.stale_bound_points(self.now, horizon, [row], {})
        self.assertEqual([(point.timestamp, point.tags["model"], point.fields["ensemble_members"]) for point in stale],
                         [(int(beyond.timestamp()), WEATHER, 0), (int(beyond.timestamp()), WEATHER_LIVE, 0),
                          (int(in_horizon.timestamp()), WEATHER, 0)])

    def test_markers_are_generated_without_an_ensemble(self):
        same = MODELS["mosmix"]
        weather = pd.Series(same.api_model, index=self.starts)
        power = pd.DataFrame({"gesamt": [400., 500., 600.]}, index=self.starts)
        with patch.dict(forecast_band.FORECAST, weather_model="mosmix"):
            raw = forecast_band.points(power, self.now, {}, weather)
            live = forecast_band.points(power, self.now, {}, weather, live_delta=power * 0)
        self.assertEqual([point.fields["ensemble_members"] for point in raw + live], [0, 0, 0, 0])
        self.assertEqual([point.tags["model"] for point in raw + live], [WEATHER, WEATHER, WEATHER_LIVE, WEATHER_LIVE])

    def test_ruc_band_expires_independently_of_main_run(self):
        run = self.now - pd.Timedelta(hours=2)
        band = EnsembleBand("icon-d2-ruc-eps", 60, self.now, 20, pd.DataFrame(), pd.DataFrame(), run=run)
        self.assertEqual(list(forecast_band.active_bands({"ruc": band}, self.now)), ["ruc"])
        self.assertEqual(forecast_band.active_bands({"ruc": band}, self.now + pd.Timedelta(minutes=61)), {})

    def test_gem_uses_twelve_hour_runs_and_ilm_mixed_run_retries_within_window(self):
        gem = MODELS["gem"]
        self.assertEqual(plan_for(gem).seconds, 43200)
        self.assertEqual(plan_for(gem).metadata, "cmc_gem_gdps")
        now = datetime(2026, 6, 15, 19, tzinfo=timezone.utc)
        new, old = (now.replace(hour=hour) for hour in (12, 0))
        stamps = [now + timedelta(hours=step) for step in (1, 2)]
        self.assertTrue(incomplete_run(now, stamps, {stamps[0]: (None, new), stamps[1]: (None, old)}))
        self.assertFalse(incomplete_run(now, stamps, {stamp: (None, new) for stamp in stamps}))

    def test_reported_same_run_can_complete_after_a_partial_response(self):
        cache = RunCache()
        plan = Plan(3600, 0, "test-model")
        with patch("weather_schedule.metadata", return_value=(3600, 4000, 3600)):
            self.assertEqual(cache.latest("partial", "partial", plan, lambda: ("part", "a", 0), now=4600), "part")
            self.assertEqual(cache.latest("partial", "partial", plan, lambda: ("full", "b"), now=4900), "full")

