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

"""Regression tests for weather forecasts, live corrections and ensemble bands."""
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
import pandas as pd

from weather_models import MODELS, VARS
from weather_models.dwd import DWD_MODEL, RUC_MODEL
from forecast_band import EnsembleBand, ensemble_range, mean_points, member_weather, points
from outputs import grafana_dashboard, grafana_package
from output_config import (FORECAST_BOUNDS, FORECAST_DAILY_CURVES, FORECAST_LIVE, FORECAST_POWER,
                           WEATHER, WEATHER_LIVE, normalized_export)
import data_sources
from ruc_ensemble import load_irradiation
import service
from setup_server import destination


class ForecastBandTest(unittest.TestCase):
    def test_grafana_package_provisions_only_the_selected_destination(self):
        readings = {"url":"http://read-only:8086","user":"input","password":"source-secret"}
        standard = {"url":"http://forecast:8086","user":"reader","password":"test$pass"}
        custom = {"url":"http://export:8086","version":"2","org":"watts","token":"test$token"}
        config = {**data_sources.SETTINGS, "influx":readings, "output_influx":standard}
        cases = (
            ({"mode":"standard"}, "test$$pass", {"password":"test$$pass"}),
            ({**normalized_export({"mode":"custom", "series":{FORECAST_POWER:{}}}, readings, config["strings"], config["output_db"],
                                  target=standard), "influx":custom, "database":"selected_output"},
             "test$$token", {"httpHeaderValue1":"Token test$$token"}),
        )
        for export, secret, secure_fields in cases:
            with self.subTest(export=export["mode"]):
                settings = {**config, "export":export}
                link, database, _, _ = destination(settings)
                archive = grafana_package(settings, link, database, "en")
                with ZipFile(BytesIO(archive)) as files:
                    provisioning = files.read("provisioning/datasources/wattmorgen.yaml").decode()
                    data = json.loads(provisioning.split("  - ", 1)[1])
                    self.assertEqual(data["url"], link["url"])
                    self.assertEqual(data["jsonData"]["dbName"], database)
                    self.assertEqual(data["secureJsonData"], secure_fields)
                    dashboard = files.read("pv-prognose-grafana.json").decode()
                    self.assertNotIn("source-secret", provisioning + dashboard)
                    self.assertNotIn(secret, dashboard)
                    self.assertNotIn('"__inputs"', dashboard)
                    if json.loads(dashboard)["panels"]:
                        self.assertIn(data["uid"], dashboard)

    def test_model_priority_uses_only_the_configured_chain(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        chains = {
            "auto": ("ruc", "d2", "eu", "global"),
            "auto_at": ("claef", "ruc", "d2", "eu", "global"),
            "auto_ch": ("ch1", "ch2", "ruc", "d2", "eu", "global"),
            "d2_eu": ("d2", "eu"),
            "eu": ("eu",),
        }
        stamps = pd.date_range(now, periods=max(map(len, chains.values())), freq="15min") + pd.Timedelta(minutes=7.5)
        for mode, keys in chains.items():
            def reply(params, model, first, stop):
                step = keys.index(model.key)
                overlap = stamps[max(0, step - 1):step + 1]
                return pd.DataFrame({"weather_model": model.api_model}, index=overlap), {}

            with self.subTest(mode=mode), patch.dict(data_sources.FORECAST, weather_model=mode):
                with patch.object(data_sources, "scheduled_forecast", side_effect=reply) as fetch:
                    samples = data_sources.live_weather()
                self.assertEqual([call.args[1].key for call in fetch.call_args_list], list(keys))
                self.assertEqual(samples.weather_model.tolist(), [MODELS[key].api_model for key in keys])

    def test_new_provider_ensemble_is_fetched_once_per_publication(self):
        import forecast_band
        from weather_schedule import RunCache

        now = pd.Timestamp("2026-06-15T10:00:00Z")
        fields = data_sources.VARS.split(",")
        block = {"time": [int((now + pd.Timedelta(hours=hour)).timestamp()) for hour in (1, 2)]}
        for field in fields:
            for index in range(51):
                suffix = f"_member{index:02d}" if index else ""
                block[field + suffix] = [100., 110.]
        scopes = [*service.STRING_IDS, "gesamt"]
        points = pd.DataFrame(250., index=pd.DatetimeIndex([now]), columns=scopes)
        band = EnsembleBand("ecmwf_ifs025_ensemble", 60, now, 2, lower=points, upper=points, mean=points)
        with (patch.dict(forecast_band.FORECAST, weather_model="ifs025"),
              patch.object(forecast_band, "RUNS", RunCache()), patch.object(forecast_band, "BAND_CACHE", {}),
              patch("weather_schedule.metadata", side_effect=ValueError),
              patch.object(forecast_band, "get_json", return_value={"hourly":block}) as fetch,
              patch.object(forecast_band, "ensemble_range", return_value=band),
              patch.object(forecast_band.audit, "archive")):
            self.assertEqual(forecast_band.refresh(now, {"published":"test"}), {"ifs025":band})
            self.assertIs(forecast_band.refresh(now, {"published":"test"})["ifs025"], band)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(fetch.call_args.args[1]["models"], "ecmwf_ifs025_ensemble")

    def test_grafana_weather_power_and_bounds_follow_the_same_chain(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        stamps = pd.date_range(now, periods=5, freq="15min")
        centers = stamps + pd.Timedelta(minutes=7.5)
        keys = ("ruc", "ruc", "d2", "eu", "global")
        scopes = [*service.STRING_IDS, "gesamt"]
        weather = pd.DataFrame({"weather_model": [MODELS[key].api_model for key in keys],
                                "weather_interval_min": [MODELS[key].step for key in keys]}, index=centers)
        baseline = service.with_total(pd.DataFrame(
            [[100. * i] * len(service.STRING_IDS) for i in range(5)], index=centers, columns=service.STRING_IDS))
        band_sources = {}
        for i, key in enumerate(keys[1:], 1):
            values = pd.DataFrame(10. * i, index=stamps[1:], columns=scopes)
            ensemble = MODELS[key].ensemble
            band_sources[key] = EnsembleBand(ensemble.name, ensemble.step, now, ensemble.members,
                                             lower=values + 20., upper=values + 80.)
        with patch.dict(service.FORECAST, weather_model="auto", weather_step=15):
            with (patch.object(service, "write") as write,
                  patch.object(service, "daily_curve_points", return_value=[]),
                  patch.object(service, "stale_bound_points", return_value=[]),
                  patch.object(service, "point_basis", return_value=None),
                  patch.object(service.audit, "archive_forecast")):
                service.publish_forecast(now, (weather, baseline, now, "", ""), pd.DataFrame(), {},
                                         True, False, False, band_sources, {})
            cfg = {**data_sources.SETTINGS, "forecast": {**service.FORECAST}}
            dashboard, _ = grafana_dashboard(cfg)
        total = [point for call in write.call_args_list for point in call.args[0]
                 if point.tags == {"model": WEATHER, "scope": "gesamt"}]
        for i, key in enumerate(keys[1:], 1):
            publish = [point for point in total if point.timestamp == int(stamps[i].timestamp())]
            curve = next(row for row in publish if row.measurement == FORECAST_POWER)
            limits = next(row for row in publish if row.measurement == FORECAST_BOUNDS)
            self.assertEqual(curve.fields["weather_model"], MODELS[key].api_model)
            watts_per_string = 50. if key == "ruc" else 100. * i
            self.assertEqual(curve.fields["w"], watts_per_string * len(service.STRING_IDS))
            self.assertEqual(limits.fields["weather_model"], MODELS[key].ensemble.name)
            self.assertEqual(limits.fields["lower_w"], 10. * i + 20.)
            self.assertEqual(limits.fields["upper_w"], 10. * i + 80.)
        self.assertEqual(len(total), 8)
        chart = dashboard["panels"][0]["targets"]
        series = [item for item in chart if "\"model\"='weather'" in item["query"]]
        self.assertEqual(len(series), 3)
        self.assertTrue(all('time(15m) fill(null)' in item["query"] for item in series))
        self.assertIn("Wetterprognose ohne Livekorrektur", [item["alias"] for item in series])
        bounds = [item for item in chart if '"ensemble_members" > 0' in item["query"]
                  and item["alias"].startswith("Wetterprognose ohne Livekorrektur ·")]
        self.assertEqual(len(bounds), 2)
        self.assertTrue(all('"model"=\'weather\'' in item["query"] for item in bounds))
        self.assertEqual(sum('"ensemble_members" > 0' in item["query"] for item in series), 2)
        ensemble = next(item for item in chart if item["alias"] == "Ensemble-Mittel ohne Livekorrektur")
        self.assertIn('"laufzeit"."ensemble_mean"', ensemble["query"])
        self.assertIn('"model"=\'ens_mean\'', ensemble["query"])

    def test_custom_export_retains_saved_aliases_for_renamed_series(self):
        link = {"url":"http://influx.test:8086","version":"1"}
        raw = {"mode":"custom", "series":{"forecast":{"measurement":"my_power","fields":{"w":"watts"}},
                                          "forecast_band":{}, "ensemble_mean_live":{"measurement":"my_mean"}}}
        parsed = normalized_export(raw, link, [], "test_forecast")
        self.assertEqual(parsed["series"][FORECAST_LIVE]["measurement"], "my_power")
        self.assertEqual(parsed["series"][FORECAST_LIVE]["fields"]["w"], "watts")
        self.assertEqual(parsed["series"][FORECAST_BOUNDS]["measurement"], "forecast_band")
        config = {**data_sources.SETTINGS, "export":parsed}
        chart = grafana_dashboard(config)[0]["panels"][0]["targets"]
        self.assertTrue(any('"my_mean"' in target["query"] and target["alias"]=="Ensemble-Mittel mit Livekorrektur"
                            for target in chart))

    def test_new_run_at_eleven_replaces_only_the_values_it_covers_from_noon(self):
        first_issue = pd.Timestamp("2026-06-15T10:30:00Z")
        second_issue = first_issue + pd.Timedelta(minutes=30)
        starts = pd.date_range(second_issue, periods=7, freq="15min")
        weather_written = {}
        written = {}

        def ingest(index, power, now, weather_model=DWD_MODEL):
            centers = index + pd.Timedelta(minutes=7.5)
            weather = pd.DataFrame({"weather_model": weather_model, "weather_interval_min": 15}, index=centers)
            baseline = service.with_total(pd.DataFrame(power, index=centers, columns=service.STRING_IDS))
            def capture(rows, policy):
                for row in rows:
                    if row.tags == {"model": WEATHER, "scope": "gesamt"}:
                        written[(row.measurement, row.timestamp)] = dict(row.fields)
            key = "ruc" if weather_model == RUC_MODEL else "d2"
            ensemble = MODELS[key].ensemble
            bounds = pd.DataFrame(power, index=index, columns=baseline.columns)
            band = EnsembleBand(ensemble.name, ensemble.step, now, ensemble.members,
                                lower=bounds / 2, upper=bounds * 2)
            with (patch.dict(service.FORECAST, weather_model="auto", weather_step=15),
                  patch.object(service, "write", side_effect=capture),
                  patch.object(service, "daily_curve_points", return_value=[]),
                  patch.object(service, "stale_bound_points", return_value=[]),
                  patch.object(service, "point_basis", return_value=None),
                  patch.object(service.audit, "archive_forecast")):
                service.publish_forecast(now, (weather, baseline, now, "", ""), pd.DataFrame(), {},
                                         True, False, False, {key: band}, weather_written)

        ingest(starts, 100., first_issue)
        before = written.copy()
        ingest(starts[4:6], 200., second_issue, RUC_MODEL)
        for key, old in before.items():
            if key[1] not in [int(stamp.timestamp()) for stamp in starts[4:6]]:
                self.assertEqual(written[key], old)
        expected = written[(FORECAST_POWER, int(starts[4].timestamp()))]
        self.assertEqual(expected["w"], 200. * len(service.STRING_IDS))
        self.assertEqual(expected["weather_model"], RUC_MODEL)
        self.assertEqual(expected["issued_s"], int(second_issue.timestamp()))
        limits = written[(FORECAST_BOUNDS, int(starts[4].timestamp()))]
        self.assertEqual((limits["lower_w"], limits["upper_w"]), (100., 400.))
        self.assertEqual(limits["weather_model"], MODELS["ruc"].ensemble.name)

    def test_live_inverter_values_only_change_the_first_hour(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        targets = now + pd.to_timedelta([5, 30, 60, 1440], unit="min")
        centers = (targets.floor("15min") + pd.Timedelta(minutes=7.5)).unique()
        weather = pd.DataFrame({"ghi": 500., "weather_model": DWD_MODEL,
                                "weather_interval_min": 15}, index=centers)
        baseline = pd.DataFrame(300., index=centers, columns=service.STRING_IDS)
        measurement = pd.DataFrame(100., index=[now - pd.Timedelta(minutes=1)],
                                   columns=service.STRING_IDS)

        def clear_curve(local_weather, profile, clear=False, *, use_climate=True):
            return None, pd.DataFrame(1000., index=local_weather.index, columns=service.STRING_IDS)

        with patch.object(service, "predict", side_effect=clear_curve):
            result = service.apply_live_power(now, targets, weather, baseline, measurement, {})

        string = service.STRING_IDS[0]
        self.assertAlmostEqual(result.iloc[0][string], 100.)
        self.assertAlmostEqual(result.iloc[1][string], 300. - 200. * 30 / 45)
        self.assertEqual(result.iloc[2:][string].tolist(), [300., 300.])

    def test_weather_bounds_are_direct_quantiles_when_live_power_changes(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        slot = now + pd.Timedelta(minutes=15)
        centers = pd.date_range(now + pd.Timedelta(minutes=7.5), periods=6, freq="15min")
        weather = pd.DataFrame({"ghi":500., "weather_model":DWD_MODEL, "weather_interval_min":15}, index=centers)
        strings = service.STRING_IDS
        baseline = pd.DataFrame(300., index=centers, columns=strings)
        members = [pd.DataFrame({"ghi":watts}, index=pd.date_range(slot, periods=5, freq="15min"))
                   for watts in (100., 200., 400.)]
        profile = {}

        def modeled_power(weather_input, received_profile, clear=False, *, use_climate=True):
            self.assertIs(received_profile, profile)
            watts = pd.Series(1000., index=weather_input.index) if clear else weather_input["ghi"]
            return None, pd.DataFrame({scope:watts for scope in strings})

        def publish(measured_w, band, target=slot):
            real = pd.DataFrame(measured_w, index=[now - pd.Timedelta(minutes=1)], columns=strings)
            with patch.object(service, "write") as write:
                service.publish_forecast(now, (weather, baseline, now, "", ""), real, profile,
                                         True, False, False, {"d2":band}, {})
            return {(p.measurement, p.tags["model"], p.tags["scope"]):p.fields
                    for call in write.call_args_list for p in call.args[0]
                    if p.timestamp==int(target.timestamp())}

        with (patch.dict(service.FORECAST, weather_step=15, weather_model="auto", band_percentile=10),
              patch("forecast_band.predict", side_effect=modeled_power),
              patch.object(service, "predict", side_effect=modeled_power),
              patch.object(service, "daily_curve_points", return_value=[]),
              patch.object(service, "stale_bound_points", return_value=[]),
              patch.object(service, "point_basis", return_value=None),
              patch.object(service.audit, "archive_forecast")):
            band = ensemble_range(members, MODELS["d2"].ensemble.name, 15, now, profile, 10)
            low_live, high_live = publish(50., band), publish(500., band)
            after_hour = publish(500., band, now + pd.Timedelta(hours=1))
        for scope in [*strings, "gesamt"]:
            factor = len(strings) if scope=="gesamt" else 1
            weather_key = (FORECAST_BOUNDS, WEATHER, scope)
            combined_key = (FORECAST_BOUNDS, WEATHER_LIVE, scope)
            self.assertEqual(low_live[weather_key], high_live[weather_key])
            self.assertEqual(low_live[weather_key]["lower_w"], 120. * factor)
            self.assertEqual(low_live[weather_key]["upper_w"], 360. * factor)
            self.assertEqual(low_live[(FORECAST_POWER, WEATHER, scope)]["w"], 300. * factor)
            self.assertEqual(low_live[combined_key]["lower_w"], 0.)
            self.assertEqual(low_live[combined_key]["upper_w"], 110. * factor)
            self.assertEqual(high_live[combined_key]["lower_w"], 320. * factor)
            self.assertEqual(high_live[combined_key]["upper_w"], 560. * factor)
            self.assertEqual(after_hour[weather_key], after_hour[combined_key])
            raw_mean = ("ensemble_mean", "ens_mean", scope)
            live_mean = ("ensemble_mean_live", "ens_mean_live", scope)
            self.assertAlmostEqual(high_live[live_mean]["w"] - high_live[raw_mean]["w"], 200. * factor)
            self.assertEqual(low_live[live_mean]["w"], 0.)
            self.assertEqual(after_hour[raw_mean], after_hour[live_mean])
            self.assertEqual(after_hour[(FORECAST_LIVE, WEATHER_LIVE, scope)]["w"],
                             after_hour[(FORECAST_POWER, WEATHER, scope)]["w"])

    def test_hourly_radiation_becomes_four_intervals_for_each_member(self):
        time = 1781517600
        reply = {"time": [time, time + 3600]}
        for field in VARS.split(","):
            reply[field] = [100, None]
            reply[field + "_member01"] = [175, None]
        members = member_weather(reply, 60)

        self.assertEqual(len(members), 2)
        self.assertEqual(members[0].index[0], pd.Timestamp(time - 3600, unit="s", tz="UTC"))
        self.assertEqual(members[0]["ghi"].tolist(), [100] * 4)
        self.assertEqual(members[1]["ghi"].tolist(), [175] * 4)

    def test_ensemble_quantiles_use_whole_plant_for_each_member(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        member = pd.DataFrame(index=[now], data={"ghi": [100]})
        first = pd.DataFrame({"east": [100], "west": [300]}, index=[now + pd.Timedelta(minutes=7.5)])
        second = pd.DataFrame({"east": [300], "west": [100]}, index=first.index)
        with patch("forecast_band.predict", side_effect=[(None, first), (None, second)]):
            band = ensemble_range([member, member], "icon_d2", 15, now, {}, 10)
        self.assertEqual(band.members, 2)
        self.assertEqual(band.upper.at[now, "east"], 280)
        self.assertEqual(band.upper.at[now, "gesamt"], 400)

    def test_mean_averages_computed_pv_power_and_requires_members(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        member = pd.DataFrame({"ghi": [100]}, index=[now])
        powers = [pd.DataFrame({"east": [east], "west": [west]}, index=[now + pd.Timedelta(minutes=7.5)])
                  for east, west in ((100, 200), (100, 200), (400, 200))]
        for count in (None, 16):
            with patch("forecast_band.predict", side_effect=[(None, power) for power in powers]):
                band = ensemble_range([member] * 3, "test", 15, now, {}, 10, published_members=count)
            if count is None:
                self.assertEqual(band.mean.loc[now].to_dict(), {"east": 200., "west": 200., "gesamt": 400.})
            else:
                self.assertIsNone(band.mean)

    def test_mean_follows_configured_chain_and_keeps_elapsed_values(self):
        now = pd.Timestamp("2026-06-15T10:45:00Z")
        stamps = pd.date_range(now, periods=7, freq="15min")
        written, saved = {}, {}

        def band(key, received, series, index, run=None):
            source = MODELS[key].ensemble
            data = pd.DataFrame({"east": series, "west": series, "gesamt": 2 * series}, index=index)
            return EnsembleBand(source.name, source.step, received, source.members, data, data, run=run, mean=data)

        def publish(issue, available):
            def save(rows, retention):
                saved.update({(row.timestamp, row.tags["scope"]):row.fields for row in rows})
            with patch.object(service, "write", side_effect=save):
                service.publish_weather_changes(mean_points(stamps, issue, available), issue, written)

        d2 = band("d2", now, 100., stamps[:5])
        eu = band("eu", now, 150., stamps[4:6])
        glob = band("global", now, 200., stamps[5:])
        ruc = band("ruc", now, 90., stamps[1:3], run=now.floor("h"))
        with patch.dict(service.FORECAST, weather_model="auto"):
            publish(now, {"global":glob, "eu":eu, "d2":d2, "ruc":ruc})
            previous = saved.copy()
            issue = stamps[3]
            latest = band("ruc", issue, 130., stamps[2:5], run=issue.floor("h"))
            publish(issue, {"global":glob, "eu":eu, "d2":d2, "ruc":latest})
        watt = lambda at, scope: saved[(int(stamps[at].timestamp()), scope)]["w"]
        self.assertEqual([watt(i, "gesamt") for i in range(1,7)], [180.,180.,200.,260.,300.,400.])
        self.assertEqual(watt(4, "east"), 130.)
        for key in previous:
            if key[0] != int(stamps[4].timestamp()):
                self.assertEqual(saved[key], previous[key])
        self.assertEqual(saved[(int(stamps[4].timestamp()), "gesamt")]["ensemble_run_s"], int(issue.floor("h").timestamp()))
        with patch.dict(service.FORECAST, weather_model="d2_eu"):
            result = mean_points(stamps, now, {"ruc":ruc, "d2":d2, "eu":eu, "global":glob})
        self.assertEqual({row.fields["weather_model"] for row in result}, {d2.model, eu.model})
        self.assertTrue(all(row.timestamp < int(stamps[-1].timestamp()) for row in result))

    def test_mean_uses_the_same_models_main_run_when_ensemble_is_missing(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        stamps = pd.date_range(now, periods=4, freq="15min")
        modeled = pd.DataFrame({"gesamt":[80.,100.,200.,300.]}, index=stamps)
        models = pd.Series([RUC_MODEL,RUC_MODEL,DWD_MODEL,DWD_MODEL], index=stamps)
        ruc_values = modeled.iloc[0:0]
        d2_values = modeled + 10.
        bands = {"ruc": EnsembleBand("icon-d2-ruc-eps", 60, now, 20, ruc_values, ruc_values, mean=ruc_values),
                 "d2": EnsembleBand("icon_d2", 15, now, 20, d2_values, d2_values, mean=d2_values)}
        live_delta = pd.DataFrame({"gesamt":[0., -60., -20., 0.]}, index=stamps)
        with patch.dict(service.FORECAST, weather_model="auto"):
            raw = mean_points(stamps, now, bands, deterministic=modeled, weather_models=models)
            live = mean_points(stamps, now, bands, deterministic=modeled, weather_models=models, live_delta=live_delta)
        self.assertEqual([p.fields["w"] for p in raw], [100., 210., 310.])
        self.assertEqual([p.fields["w"] for p in live], [40., 190., 310.])
        self.assertEqual([p.fields["ensemble_members"] for p in raw], [0,20,20])
        self.assertEqual(raw[0].fields["weather_model"], RUC_MODEL)
        self.assertEqual(raw[0].fields["ensemble_issued_s"], 0)

    def test_daily_curves_use_the_frozen_morning_and_the_latest_future_values(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        first = now + pd.Timedelta(minutes=15)
        winter_clock = "Europe/Berlin"
        day = now.tz_convert(winter_clock).normalize().tz_convert("UTC")
        slots = pd.date_range(day, periods=96, freq="15min")
        old = slots[slots < first]
        future = slots[slots >= first]

        def db_read(_, query):
            if '"ensemble_mean"' in query:
                return pd.DataFrame({"scope":"gesamt", "model":"ens_mean", "w":1000.}, index=old)
            if FORECAST_POWER in query and FORECAST_LIVE not in query and FORECAST_BOUNDS not in query:
                return pd.DataFrame({"scope":"gesamt", "model":WEATHER, "w":1000.}, index=old)
            if FORECAST_BOUNDS in query:
                return pd.DataFrame({"scope":"gesamt", "model":WEATHER, "lower_w":800., "upper_w":1200.,
                                     "ensemble_members":20}, index=old)
            return pd.DataFrame({"scope":"gesamt", "model":WEATHER_LIVE, "w":1000.}, index=old)

        def run(main, missing=None, retained=False):
            rows = []
            for stamp in future:
                for measurement, model, fields in (
                    ("ensemble_mean", "ens_mean", {"w":main}),
                    (FORECAST_POWER, WEATHER, {"w":1500.}),
                    (FORECAST_LIVE, WEATHER_LIVE, {"w":1700.}),
                    (FORECAST_BOUNDS, WEATHER, {"lower_w":1300., "upper_w":1650., "ensemble_members":20}),
                ):
                    if stamp != missing or measurement != "ensemble_mean":
                        rows.append(service.line(measurement, {"scope":"gesamt", "model":model}, fields, stamp))
            def read(database, query):
                if retained and '"ensemble_mean"' in query and f"time >= {int(missing.timestamp())}s" in query:
                    return pd.DataFrame({"scope":"gesamt", "model":"ens_mean", "w":2000.}, index=[missing])
                if retained and '"ensemble_mean"' in query and f"time >= {int(first.timestamp())}s" in query:
                    return pd.DataFrame({"scope":"gesamt", "model":"ens_mean", "w":2000.}, index=[missing])
                return db_read(database, query)
            with (patch.dict(service.FORECAST, weather_step=15, weather_days=0),
                  patch.object(service, "TZ", winter_clock),
                  patch.object(service, "frame", side_effect=read),
                  patch.object(service, "sun_data", return_value=pd.DataFrame(
                      {"elevation":30.}, index=slots + pd.Timedelta(minutes=7.5)))):
                points = service.daily_curve_points(now, first, rows)
            return {point.tags["model"]:point.fields for point in points if point.tags["scope"]=="gesamt"}

        previous = run(2000.)
        updated = run(3000.)
        self.assertAlmostEqual(previous["ens_mean"]["kwh"], (len(old) + 2 * len(future)) / 4)
        self.assertAlmostEqual(updated["ens_mean"]["kwh"] - previous["ens_mean"]["kwh"], len(future) / 4)
        self.assertAlmostEqual(updated[WEATHER]["kwh"], (len(old) + 1.5 * len(future)) / 4)
        self.assertAlmostEqual(updated["weather_lower"]["kwh"], (.8 * len(old) + 1.3 * len(future)) / 4)
        self.assertEqual(updated["weather_live_upper"]["complete"], 0)
        self.assertNotIn("kwh", run(3000., missing=future[1])["ens_mean"])
        self.assertAlmostEqual(run(3000., missing=future[1], retained=True)["ens_mean"]["kwh"],
                               updated["ens_mean"]["kwh"] - .25)
        dashboard, _ = grafana_dashboard(data_sources.SETTINGS)
        daily = next(panel for panel in dashboard["panels"] if panel["title"]=="Tagesertrag")
        queries = [target["query"] for target in daily["targets"] if FORECAST_DAILY_CURVES in target["query"]]
        self.assertEqual(len(queries), 1)
        self.assertTrue(all('"complete" > 0' in query for query in queries))
        self.assertIn('"model"=\'$curve\'', queries[0])

    def test_grafana_forecast_overview_selects_every_curve_without_old_error_or_previous_day(self):
        dashboard, _ = grafana_dashboard(data_sources.SETTINGS)
        choices = next(var for var in dashboard["templating"]["list"] if var["name"] == "curve")
        self.assertEqual(len(choices["options"]), 9)
        self.assertEqual(choices["current"]["value"], WEATHER)
        self.assertEqual([option["value"] for option in choices["options"] if option["selected"]], [WEATHER])
        self.assertNotIn("Fehler der Kurzfristprognose", {panel["title"] for panel in dashboard["panels"]})
        queries = [target["query"] for panel in dashboard["panels"] for target in panel["targets"]]
        self.assertFalse(any("weather_forecast_day_ahead" in query for query in queries))
        summary = [query for query in queries if '"forecast_overview"' in query]
        self.assertEqual(len(summary), 3)
        self.assertTrue(all("\'$curve\'" in query and "$timeFilter" not in query for query in summary))

    def test_overview_uses_local_clock_hours_and_prorates_remaining_today(self):
        today = pd.Timestamp("2026-03-28T23:00:00Z")
        tomorrow = pd.Timestamp("2026-03-29T22:00:00Z")
        end = pd.Timestamp("2026-03-30T22:00:00Z")
        now = pd.Timestamp("2026-03-29T01:12:00Z")
        step = pd.Timedelta(minutes=15)
        index = pd.date_range(today,end,inclusive="left",freq=step)
        power = pd.DataFrame({"gesamt":1000., "missing":1000.},index=index)
        power.loc[tomorrow + pd.Timedelta(hours=12),"gesamt"] = 2000.
        power.loc[now.floor(step),"missing"] = np.nan
        with patch.object(service,"TZ","Europe/Berlin"):
            result = service.overview_metrics(power, step, now, today, tomorrow, end)
        self.assertAlmostEqual(result.loc["gesamt","today_kwh"], 23)
        self.assertAlmostEqual(result.loc["gesamt","remaining_today_kwh"], 20.8)
        self.assertAlmostEqual(result.loc["gesamt","tomorrow_kwh"], 24.25)
        self.assertEqual(result.loc["gesamt","current_hour_kwh"], 1.)
        self.assertEqual(result.loc["gesamt","next_hour_kwh"], 1.)
        self.assertEqual(result.loc["gesamt","power_24h_w"], 1000.)
        self.assertEqual(result.loc["gesamt","peak_tomorrow_ms"], int((tomorrow + pd.Timedelta(hours=12)).timestamp()*1000))
        self.assertTrue(pd.isna(result.loc["missing","today_kwh"]))
        self.assertTrue(pd.isna(result.loc["missing","peak_today_ms"]))

    def test_combined_bounds_use_matching_ensembles_only(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        stamps = pd.date_range(now, periods=4, freq="15min")
        predicted = pd.DataFrame({"gesamt": [500, 300, 30, 700]}, index=stamps)
        weather = pd.Series([DWD_MODEL, RUC_MODEL, DWD_MODEL, RUC_MODEL], index=stamps)
        ruc = EnsembleBand("icon-d2-ruc-eps", 60, now, 20, predicted.iloc[:2], predicted.iloc[:2])
        d2 = EnsembleBand("icon_d2", 15, now, 20, predicted, predicted)
        with patch.dict(service.FORECAST, weather_model="auto"):
            result = points(predicted, now, {"ruc": ruc, "d2": d2}, weather, live_delta=predicted * 0)
        rows = {point.timestamp: point.fields for point in result}
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[int(stamps[1].timestamp())]["weather_model"], "icon-d2-ruc-eps")
        self.assertEqual(rows[int(stamps[2].timestamp())]["weather_model"], "icon_d2")
        missing = rows[int(stamps[3].timestamp())]
        self.assertEqual(missing["ensemble_members"], 0)
        self.assertNotIn("lower_w", missing)

    def test_ensemble_quantiles_use_the_forecast_grid(self):
        issued = pd.Timestamp("2026-06-15T12:00:00Z")
        stamps = pd.date_range(issued - pd.Timedelta(minutes=15), periods=4, freq="15min")
        member = pd.DataFrame(index=stamps, data={"ghi": [100] * len(stamps)})
        centers = stamps + pd.Timedelta(minutes=7.5)
        east = pd.DataFrame({"east": [100., 100., 250., 400.], "west": [300.] * 4}, index=centers)
        west = pd.DataFrame({"east": [300., 300., 450., 600.], "west": [100.] * 4}, index=centers)
        with (patch("forecast_band.predict", side_effect=[(None, east), (None, west)]),
              patch.dict(service.FORECAST, weather_step=5, band_percentile=10)):
            band = ensemble_range([member, member], "icon_d2", 15, issued, {}, 10)
        first = issued + pd.Timedelta(minutes=5)
        self.assertEqual(band.lower.at[first, "east"], 120.)
        self.assertEqual(band.upper.at[first, "east"], 280.)

    def test_ruc_uses_differences_of_cumulative_radiation_and_skips_dark_hours(self):
        run = pd.Timestamp("2026-06-15T10:00:00Z")
        with patch("ruc_ensemble.cumulative_radiation", side_effect=lambda *args: args[3] * 100) as fetch:
            data = load_irradiation(run, np.array([3,4,5]), np.array([True,True,False]), "grid", 0)
        expected = [(run, member, field, lead, "grid", 0)
                    for member in range(1, 21)
                    for field in ("ASWDIR_S", "ASWDIFD_S")
                    for lead in (3, 4, 5)]
        self.assertCountEqual([call.args for call in fetch.call_args_list], expected)
        self.assertEqual(data.shape, (20, 2, 3))
        np.testing.assert_array_equal(data[0, 0], [100, 100, 0])
