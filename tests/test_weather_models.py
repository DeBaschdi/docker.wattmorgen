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

"""Regression coverage for custom weather chains, paid API and site benchmarking."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

import data_sources
from forecast_band import EnsembleBand, mean_points, points
from output_config import WEATHER_BENCHMARK_OVERVIEW, WEATHER_BENCHMARK_RANKING, normalized_export
from outputs import grafana_dashboard
import service
import setup_server
from settings import load, normalize
from shade_settings import site_directory, training_signature
from weather_benchmark import (SCHEMA, UNRANKED, archive_completed_days, expected_daylight, overview_points,
                               ranking_points, ranking_tables, refresh, save_predictions, scores)
from data_sources import STRINGS
from weather_models import MODELS, catalog, weather_choices
from weather_models import geosphere, ilmeteo, kachelmann
from weather_models.paid_quota import PaidQuota
from weather_schedule import plan_for


class WeatherModelTest(unittest.TestCase):
    def test_benchmark_tip_is_suppressed_when_active_and_claimed_only_once(self):
        with TemporaryDirectory() as folder, patch.object(setup_server, "CONFIG", Path(folder) / "config.json"):
            config = setup_server.CONFIG
            marker = config.with_name("weather-benchmark-tip.json")
            setup_server.save_config({"forecast": {"weather_benchmark": True}}, config)
            self.assertEqual(setup_server.claim_benchmark_tip(), {"show": False})
            self.assertFalse(marker.exists())

            setup_server.save_config({"forecast": {"weather_benchmark": False}}, config)
            original = config.read_bytes()
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = [pool.submit(setup_server.claim_benchmark_tip) for _ in range(2)]
            self.assertEqual(sum(result.result()["show"] for result in results), 1)
            self.assertTrue(marker.is_file())
            self.assertEqual(setup_server.claim_benchmark_tip(), {"show": False})
            self.assertEqual(config.read_bytes(), original)

    def test_setup_catalog_exposes_every_weather_model_and_ensemble_resolution(self):
        rows = catalog()["models"]
        self.assertEqual(set(rows), set(MODELS))
        for key, model in MODELS.items():
            with self.subTest(model=key):
                self.assertEqual(rows[key]["step"], model.step)
                self.assertEqual(rows[key]["ensemble_step"], model.ensemble.step if model.ensemble else None)
                self.assertGreater(rows[key]["horizon_hours"], 0)

    def test_claef_irradiance_quantiles_preserve_horizontal_radiation(self):
        now = pd.Timestamp("2026-03-15T10:00:00Z")
        quarter_center = pd.Timedelta(minutes=7.5)
        centers = pd.date_range(now + quarter_center, periods=2, freq="15min")
        weather = pd.DataFrame({"weather_model": ["geosphere_claef_austria", "icon_d2"],
                                "temp": [8., 9.], "wind": [2., 3.]}, index=centers)
        values = {key: {"data": [value]} for key, value in zip(geosphere.FIELDS, (150., 300., 450.))}
        response = {"reference_time": "2026-03-15T06:00:00Z", "timestamps": ["2026-03-15T11:00:00Z"],
                    "features": [{"properties": {"parameters": values}}]}
        zenith = 70.
        sun = pd.DataFrame({"zenith": [zenith]}, index=centers[:1])
        with (patch.object(data_sources, "get_json", return_value=response),
              patch("pv_model.sun_data", return_value=sun) as sun_data):
            samples, _, run = geosphere.radiation_quantiles(
                {"latitude": 47.8, "longitude": 13.}, weather, now, now + pd.Timedelta(hours=1), 10)
        self.assertEqual(run, pd.Timestamp(response["reference_time"]))
        pd.testing.assert_index_equal(sun_data.call_args.args[0], centers[:1], check_names=False)
        beam = []
        for sample, expected_ghi in zip(samples, (150., 300., 450.), strict=True):
            self.assertEqual(sample.index.tolist(), [now])
            row = sample.iloc[0]
            self.assertEqual(row.ghi, expected_ghi)
            self.assertGreater(row.dni, 0.)
            self.assertGreater(row.dhi, 0.)
            self.assertAlmostEqual(row.dhi + row.dni * np.cos(np.deg2rad(zenith)), row.ghi)
            beam.append(row.dni)
        self.assertLess(beam[0], beam[1])
        self.assertLess(beam[1], beam[2])

    def test_ifs_025_preserves_short_range_coverage_when_extended_request_times_out(self):
        import requests
        from weather_models import ecmwf

        response = Mock()
        response.json.return_value = {"hourly": {"time": [1]}}
        with patch.object(ecmwf.requests, "get", side_effect=[requests.Timeout, response]) as get:
            result = ecmwf.fetch_ifs025({"forecast_days": 8, "past_days": 1}, 5)
        self.assertEqual(result, response.json.return_value)
        self.assertEqual([call.kwargs["params"]["forecast_days"] for call in get.call_args_list], [8, 3])

    def test_existing_defaults_and_repeated_model_configuration(self):
        self.assertEqual(weather_choices("auto"), ("ruc", "d2", "eu", "global"))
        saved = load()
        chain = dict.fromkeys(("short", "medium", "long"), "ifs")
        config = normalize({**saved, "forecast": {**saved["forecast"], "weather_model": "custom",
                                                  "weather_chain": chain, "weather_benchmark": True}})
        self.assertEqual(config["forecast"]["weather_chain"], chain)
        self.assertTrue(config["forecast"]["weather_benchmark"])
        self.assertEqual(config["kachelmann_key"], "")
        self.assertEqual(weather_choices("custom", chain), ("ifs",))
        self.assertEqual(training_signature(saved), training_signature(config))
        with patch.object(data_sources, "scheduled_forecast", return_value=(pd.DataFrame({"ghi": [123]}), {})) as fetch:
            with patch.dict(data_sources.FORECAST, config["forecast"]):
                data_sources.live_weather()
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(fetch.call_args.args[1].key, "ifs")

    def test_new_short_run_takes_over_only_where_it_has_future_data(self):
        chain = {"short": "ruc", "medium": "eu", "long": "ifs"}
        start = pd.Timestamp("2026-06-15T10:00:00Z")
        stamps = pd.date_range(start, periods=5, freq="h")
        covers = {"ruc": stamps[:1], "eu": stamps[:3], "ifs": stamps}
        written = {}

        def reply(params, model, first, stop):
            return pd.DataFrame({"weather_model": model.api_model}, index=covers[model.key]), {}

        def publish(issued):
            weather = data_sources.live_weather()
            rows = [data_sources.line("weather_forecast", {"scope": "gesamt"}, {"weather_model": model}, stamp)
                    for stamp, model in weather.weather_model.items() if stamp > issued]
            service.publish_weather_changes(rows, issued, written)
            return list(weather.weather_model)

        with (patch.dict(data_sources.FORECAST, weather_model="custom", weather_chain=chain),
              patch.object(data_sources, "scheduled_forecast", side_effect=reply),
              patch.object(service, "write") as writer):
            self.assertEqual(publish(start - pd.Timedelta(minutes=1)),
                             [MODELS[key].api_model for key in ("ruc", "eu", "eu", "ifs", "ifs")])
            covers["ruc"] = stamps[2:4]
            publish(stamps[1])
            changes = writer.call_args.args[0]
        self.assertEqual([row.timestamp for row in changes], [int(stamp.timestamp()) for stamp in stamps[2:4]])
        self.assertTrue(all(row.fields["weather_model"] == MODELS["ruc"].api_model for row in changes))

    def test_custom_ensemble_uses_the_model_at_the_selected_point(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        stamps = pd.date_range(now + pd.Timedelta(minutes=15), periods=3, freq="15min")
        chain = {"short": "ruc", "medium": "d2", "long": "ifs"}
        actual_models = pd.Series([MODELS[key].api_model for key in ("ruc", "d2", "ifs")], index=stamps)
        deterministic = pd.DataFrame({"gesamt": [1., 2., 3.]}, index=stamps)
        bands = {}
        for key, value in (("ruc", 10.), ("d2", 20.)):
            source = MODELS[key].ensemble
            power = deterministic * 0 + value
            bands[key] = EnsembleBand(source.name, source.step, now, source.members,
                                      mean=power, lower=power - 1, upper=power + 1)
        with patch.dict(service.FORECAST, weather_model="custom", weather_chain=chain):
            mean = mean_points(stamps, now, bands, deterministic=deterministic, weather_models=actual_models)
            bounds = points(deterministic, now, bands, actual_models)
        self.assertEqual({row.timestamp: row.fields["w"] for row in mean},
                         dict(zip([int(stamp.timestamp()) for stamp in stamps], (10., 20., 3.))))
        self.assertEqual({row.timestamp: row.fields["lower_w"] for row in bounds if row.fields["ensemble_members"]},
                         dict(zip([int(stamp.timestamp()) for stamp in stamps[:2]], (9., 19.))))

    def test_paid_key_and_weather_options_keep_the_legacy_site_directory(self):
        config = load()
        original = {key: value for key, value in config.items() if key != "kachelmann_key"}
        for key in ("", "new-test-key", "rotated-test-key"):
            with self.subTest(key=key):
                updated = {**config, "kachelmann_key": key,
                           "forecast": {**config["forecast"], "weather_benchmark": True}}
                self.assertEqual(site_directory(updated), site_directory(original))
                self.assertEqual(site_directory(updated, include_geometry=True),
                                 site_directory(original, include_geometry=True))

    def test_paid_key_is_write_only_and_missing_key_makes_no_request(self):
        config = {**load(), "kachelmann_key": "test-key-not-for-export"}
        with patch.object(setup_server, "load", return_value=config.copy()):
            public = setup_server.public_config()
        self.assertNotIn("kachelmann_key", public)
        self.assertTrue(public["kachelmann_key_set"])
        with patch.object(kachelmann.requests, "get") as get:
            with self.assertRaises(kachelmann.KachelmannAccess):
                MODELS["kachelmann"].forecast({"latitude": 49, "longitude": 8}, 5)
            get.assert_not_called()

    def test_kachelmann_normalizes_local_timestamp_energy_and_credentials(self):
        model = MODELS["kachelmann"]
        row = {"dateTime": "2026-06-15T15:00:00+02:00", "globalRadiation": 750, "temp": 21, "windSpeed": 4}
        data = {"data": [row], "run": "2026-06-15T08:00:00+00:00", "lat": 49, "lon": 8}
        expanded = kachelmann.expand(data, 3)
        self.assertAlmostEqual(sum(record[1] for record in expanded), 750)
        self.assertEqual([record[0].hour for record in expanded], [11, 12, 13])
        response = Mock(status_code=200)
        response.json.return_value = data
        with (TemporaryDirectory() as folder,
              patch.object(kachelmann, "QUOTA", PaidQuota(Path(folder) / "quota.sqlite3")),
              patch.object(kachelmann.requests, "get", return_value=response) as get):
            forecast = model.forecast({"latitude": 49, "longitude": 8, "forecast_hours": 6}, 5, api_key="test-key")
        self.assertIn("/advanced/1h", get.call_args.args[0])
        self.assertEqual(get.call_args.kwargs["headers"], {"X-API-Key": "test-key"})
        self.assertEqual(forecast["hourly"]["shortwave_radiation"], [750])
        self.assertEqual(forecast["hourly"]["time"], [int(pd.Timestamp(row["dateTime"]).timestamp())])
        self.assertNotIn("test-key", repr(forecast))

    def test_kachelmann_checks_hourly_and_daily_grids_without_exceeding_rolling_quota(self):
        start = pd.Timestamp("2026-12-14T00:15:00Z").timestamp()
        model = MODELS["kachelmann"]
        self.assertEqual(plan_for(model).seconds, 3600)
        params = {"latitude": 49, "longitude": 8, "forecast_days": 6}
        calls = []

        def reply(url, **_):
            hours = int(url.rsplit("/", 1)[-1][:-1])
            issued = pd.Timestamp(clock.return_value, unit="s", tz="UTC").floor("h")
            calls.append((clock.return_value, hours))
            if hours == 3 and clock.return_value == start + 3600:
                raise OSError("Temporary forecast failure")
            target = pd.Timestamp(start, unit="s", tz="UTC") + pd.Timedelta(days=8, hours=6)
            row = {"dateTime": target.isoformat(), "globalRadiation": hours * 200,
                   "temp": 21, "windSpeed": 4}
            return Mock(status_code=200, json=lambda: {
                "run": issued.isoformat(), "lat": 49, "lon": 8, "data": [row]})

        with (TemporaryDirectory() as folder, patch.object(kachelmann.time, "time") as clock,
              patch.object(kachelmann.requests, "get", side_effect=reply)):
            path = Path(folder) / "quota.sqlite3"
            for hour in range(48):
                clock.return_value = start + hour * 3600
                with patch.object(kachelmann, "QUOTA", PaidQuota(path)):
                    forecast = model.forecast(params, 5, api_key="test-key")
                    self.assertEqual(set(forecast["runs"]), {"1", "3", "6"})
                    self.assertEqual(forecast["hourly"]["source_interval_min"], [360, 360, 360, 180, 180, 60])
                    expected = pd.Timestamp(clock.return_value, unit="s", tz="UTC").floor("h").isoformat()
                    self.assertEqual(forecast["runs"]["1"]["run"], expected)
                    expected_coarse = pd.Timestamp(
                        clock.return_value - (3600 if hour == 1 else 0), unit="s", tz="UTC").floor("h").isoformat()
                    self.assertEqual(forecast["runs"]["3"]["run"], expected_coarse)
                    self.assertNotIn("retry_at", forecast)
                    self.assertEqual(forecast["runs"]["6"]["run"], pd.Timestamp(
                        start + hour // 24 * 86400, unit="s", tz="UTC").floor("h").isoformat())
                    clock.return_value += 300
                    model.forecast(params, 7, api_key="test-key")
            self.assertEqual([sum(grid == hours for _, grid in calls) for hours in (1, 3, 6)], [48, 48, 2])
            self.assertTrue(all(sum(stamp - 86400 < attempt <= stamp for attempt, _ in calls) <= 49
                                for stamp, _ in calls))

    def test_ilmeteo_uses_latest_available_run_and_falls_back_per_hour(self):
        new = pd.Timestamp("2026-12-12T12:00Z")
        old = new - pd.Timedelta(hours=12)
        stamps = [new + pd.Timedelta(hours=hour) for hour in (1, 2, 3)]
        available = {(new, stamps[1]): (200, 15, 2),
                     **{(old, stamp): (100, 14, 3) for stamp in stamps}}
        pool = Mock()
        pool.map.side_effect = lambda function, inputs: map(function, inputs)
        with patch.object(ilmeteo, "try_hour", side_effect=lambda model, run, stamp, *_: available.get((run, stamp))):
            selected = ilmeteo.forecast_from_jobs("irie", [new, old], stamps, 49, 8, 5, pool)
        self.assertEqual([selected[stamp][1] for stamp in stamps], [old, new, old])


class BenchmarkTest(unittest.TestCase):
    def test_overview_shows_forecasts_first_and_ranks_like_for_like_percent_error(self):
        day = pd.Timestamp("2026-06-15", tz="Europe/Berlin")
        stop = day + pd.DateOffset(days=2)
        midday = day + pd.Timedelta(hours=12)
        stamps = pd.date_range(midday, periods=4, freq="15min")
        tomorrow = stamps + pd.DateOffset(days=1)
        before = midday - pd.Timedelta(minutes=1)
        keys = ("ruc", "d2", "ifs")
        with sqlite3.connect(":memory:") as conn:
            conn.executescript(SCHEMA)
            save_predictions(conn, "ruc", pd.Series([1000.] * 4, index=stamps), before)
            save_predictions(conn, "ruc", pd.Series([2000.] * 4, index=stamps), stamps[1])
            save_predictions(conn, "d2", pd.Series([1300.] * 4, index=stamps), before)
            save_predictions(conn, "ifs", pd.Series([2000.] * 2, index=tomorrow[:2]), before)
            unscored = overview_points(conn, day, stop, stamps[2], keys)
            self.assertTrue(all(point.measurement == WEATHER_BENCHMARK_OVERVIEW for point in unscored))
            self.assertTrue(all(point.fields["rank"] == UNRANKED for point in unscored))
            self.assertEqual({point.tags["period"] for point in unscored}, {"day", "week", "month", "year"})
            conn.executemany("INSERT INTO measurements VALUES(?,?)",
                             [(int(stamp.timestamp()), 900.) for stamp in stamps[:2]])
            scored = overview_points(conn, day, stop, stamps[2], keys)
        daily = {point.tags["model"]: point.fields for point in scored if point.tags["period"] == "day"}
        self.assertEqual(daily[MODELS["ruc"].label]["forecast_kwh"], 1.5)
        self.assertEqual(daily[MODELS["ruc"].label]["measured_kwh"], -1.)
        self.assertEqual(daily[MODELS["ruc"].label]["rank"], UNRANKED)
        self.assertEqual(daily[MODELS["d2"].label]["rank"], UNRANKED)
        self.assertLess(daily[MODELS["ruc"].label]["forecast_coverage_pct"], 100.)
        self.assertEqual(daily[MODELS["ifs"].label]["forecast_kwh"], 1.)
        self.assertEqual(daily[MODELS["ifs"].label]["rank"], UNRANKED)

    def test_refresh_uses_midpoint_sun_position_but_start_time_for_measured_slots(self):
        start = pd.Timestamp.now(tz="UTC").floor("15min") - pd.Timedelta(hours=2)
        stamps = pd.date_range(start, periods=2, freq="15min")
        observed = pd.DataFrame({spec["id"]: [500., 1000.] for spec in STRINGS}, index=stamps)
        sun = pd.DataFrame({"elevation": [-1., 10.]}, index=stamps + pd.Timedelta(minutes=7.5))
        with TemporaryDirectory() as folder:
            with (patch("weather_benchmark.STATE", Path(folder)), patch("weather_benchmark.forecast_model", return_value=None),
                  patch("weather_benchmark.actual", return_value=observed),
                  patch("weather_benchmark.sun_data", return_value=sun), patch("weather_benchmark.overview_points"),
                  patch("weather_benchmark.write")):
                refresh({})
            with sqlite3.connect(Path(folder) / "weather-benchmark.sqlite3") as conn:
                readings = conn.execute("SELECT stamp, watts FROM measurements").fetchall()
        self.assertEqual(readings, [(int(stamps[1].timestamp()), 1000. * len(STRINGS))])

    def test_latest_pre_interval_issues_are_scored_against_same_measurements(self):
        stamps = pd.date_range("2026-12-12T10:00:00Z", periods=5, freq="15min")
        with sqlite3.connect(":memory:") as conn:
            conn.executescript(SCHEMA)
            before = stamps[0] - pd.Timedelta(minutes=10)
            save_predictions(conn, "ruc", pd.Series([300., 200., 100., 50., 50.], index=stamps), before)
            save_predictions(conn, "ifs", pd.Series([400., 400., 200., 200.], index=stamps[:4]), before)
            save_predictions(conn, "gem", pd.Series([300.], index=stamps[:1]), before)
            save_predictions(conn, "ruc", pd.Series([900., 500., 200., 100., 100.], index=stamps), stamps[1])
            save_predictions(conn, "ruc", pd.Series([800.], index=stamps[2:3]), before)
            conn.executemany("INSERT INTO measurements VALUES(?,?)",
                             [(int(stamp.timestamp()), watts) for stamp, watts in zip(stamps, (300., 200., 190., 100., 900.))])
            measured = dict(scores(conn, stamps[0], stamps[-1] + pd.Timedelta(minutes=15)))
        self.assertEqual(measured["ruc"]["rank"], 1)
        self.assertEqual(measured["ruc"]["paired_intervals"], 4)
        self.assertEqual(measured["ruc"]["model_intervals"], 5)
        self.assertEqual(measured["ruc"]["forecast_kwh"], (300 + 200 + 200 + 100) / 4000)
        self.assertEqual(measured["ifs"]["measured_kwh"], (300 + 200 + 190 + 100) / 4000)
        self.assertEqual(measured["ifs"]["rank"], 2)
        self.assertEqual(measured["gem"]["rank"], 0)

    def test_ranking_archives_shared_completed_days_and_preserves_daily_errors(self):
        today = pd.Timestamp("2026-12-13", tz=data_sources.TZ)
        keys = ("ruc", "d2", "ifs")
        with sqlite3.connect(":memory:") as conn:
            conn.executescript(SCHEMA)
            for back, powers in ((2, (600., 800.)), (1, (1400., 1200.)), (0, (2000., 2000.))):
                day = today - pd.DateOffset(days=back)
                slots = expected_daylight(day, day + pd.DateOffset(days=1))
                timestamps = pd.to_datetime(slots, unit="s", utc=True)
                issued = timestamps[0] - pd.Timedelta(minutes=1)
                conn.executemany("INSERT INTO measurements VALUES(?, ?)", [(int(slot), 1000.) for slot in slots])
                for key, power in zip(keys, powers):
                    save_predictions(conn, key, pd.Series(power, index=timestamps), issued)
                save_predictions(conn, "ifs", pd.Series(1000., index=timestamps[:4]), issued)
            archive_completed_days(conn, today + pd.Timedelta(hours=13), keys)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM ranking_days").fetchone()[0], 2)
            conn.execute("DELETE FROM measurements")
            conn.execute("DELETE FROM forecasts")
            points = ranking_points(ranking_tables(conn, today, keys), today, keys)
        point = lambda period, window, model: next(
            row for row in points if row.tags["period"] == period and row.tags["ranking_window"] == window
            and row.tags["model"] == MODELS[model].label)
        result = point("all", "all", "ruc").fields
        self.assertEqual(result["days_comparable"], 2)
        self.assertAlmostEqual(result["error_pct"], 0., delta=1.)
        self.assertAlmostEqual(result["rank_error_pct"], 40.)
        self.assertEqual(result["rank"], 2)
        self.assertEqual(point("all", "all", "d2").fields["rank"], 1)
        self.assertEqual(point("all", "all", "ifs").fields["rank"], UNRANKED)
        alias = point("day", "-1", "ruc")
        self.assertEqual(alias.fields["ranking_anchor"], "Gestern|Yesterday|-1")
        self.assertEqual(alias.fields["window_start_s"], int((today - pd.DateOffset(days=1)).timestamp()))
        self.assertEqual(point("day", "2026-12-13", "ruc").fields["rank"], UNRANKED)

    def test_grafana_benchmark_is_optional_and_has_one_filterable_table(self):
        settings = load()
        dashboard, _ = grafana_dashboard(settings)
        self.assertFalse(any("Wettermodellvergleich" in panel["title"] for panel in dashboard["panels"]))
        enabled = {**settings, "forecast": {**settings["forecast"], "weather_benchmark": True}}
        dashboard, _ = grafana_dashboard(enabled, datasource_uid="test")
        summary, table = [panel for panel in dashboard["panels"] if "Wettermodellvergleich" in panel["title"]]
        self.assertEqual((summary["type"], table["type"]), ("stat", "table"))
        period, date, metric, limit = dashboard["templating"]["list"][-4:]
        self.assertEqual([option["value"] for option in period["options"]], ["day", "week", "month", "year", "all"])
        self.assertEqual([var["current"]["value"] for var in (period, date, limit)], ["day", "-1", "5"])
        expected_ranks = ["rank_overall", "rank_yield", "rank_events"]
        self.assertEqual([option["value"] for option in metric["options"]], expected_ranks)
        self.assertEqual(metric["current"]["value"], "rank_overall")
        self.assertEqual([option["text"] for option in metric["options"]],
                         ["Gesamtwertung", "Ertragsgenauigkeit", "Spitzen- und Einbruchserkennung"])
        self.assertEqual(date["datasource"]["uid"], "test")
        self.assertIn("ranking_anchor", date["query"])
        self.assertNotIn("$benchmark_period", date["query"])
        for panel in (summary, table):
            query = panel["targets"][0]["query"]
            self.assertIn(WEATHER_BENCHMARK_RANKING, query)
            self.assertIn("${benchmark_period:singlequote}", query)
            self.assertIn("${benchmark_date:raw}", query)
            self.assertNotIn("$__timeFilter", query)
        sort, limit_view, visible, organize = table["transformations"]
        self.assertEqual(sort["id"], "sortBy")
        self.assertEqual(sort["options"]["sort"][0], {"field": "${benchmark_sort:raw}", "desc": False})
        self.assertEqual(limit_view["options"]["limitField"], "${benchmark_limit:raw}")
        self.assertEqual(visible["options"]["include"]["pattern"], "^${benchmark_sort:regex}$")
        self.assertEqual(organize["options"]["renameByName"], dict.fromkeys(expected_ranks, "Rang"))
        scores = {"Gesamtwertung", "Ertragsgenauigkeit", "Spitzen- und Einbruchserkennung"}
        self.assertTrue(scores.issubset(visible["options"]["include"]["names"]))
        for override in table["fieldConfig"]["overrides"]:
            if override["matcher"]["options"] in scores:
                properties = {item["id"]: item["value"] for item in override["properties"]}
                self.assertEqual(properties["unit"], "percent")
                self.assertEqual(properties["mappings"][0]["options"]["result"]["text"], "—")
        english, _ = grafana_dashboard(enabled, language="en")
        self.assertEqual(english["panels"][-1]["title"], "Weather model comparison · Ranking")
        self.assertEqual(english["templating"]["list"][-3]["current"]["text"], "Yesterday")

    def test_grafana_benchmark_sort_honors_custom_influx_field_names(self):
        cfg = load()
        export = normalized_export({"mode": "custom", "retention": "my_rp",
                                    "series": {WEATHER_BENCHMARK_RANKING: {
                                        "measurement": "model results", "fields": {
                                            "rank_overall": 'overall "rank"', "rank_yield": "energy rank",
                                            "rank_events": "rank: high,low", "event_accuracy_pct": "peaks & dips",
                                        },
                                    }}}, {"url": "http://influx.test:8086", "version": "1"}, [], "test_forecast")
        cfg = {**cfg, "export": export, "forecast": {**cfg["forecast"], "weather_benchmark": True}}
        dashboard, _ = grafana_dashboard(cfg, language="en")
        query = dashboard["panels"][-1]["targets"][0]["query"]
        self.assertIn('"overall \\"rank\\"" AS "rank_overall"', query)
        self.assertIn('"energy rank" AS "rank_yield"', query)
        self.assertIn('"rank: high,low" AS "rank_events"', query)
        self.assertIn('"peaks & dips" AS "Peaks and dips"', query)
        self.assertIn('FROM "my_rp"."model results"', query)

