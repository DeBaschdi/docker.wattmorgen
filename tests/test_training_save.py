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

"""Exercise Save and start through its HTTP endpoint without external services."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from clear_reports import FILENAME, read_report_state
import settings
import shade_settings
import setup_server
from satellite_weather import SOURCE_IDS


class SaveAndStartTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(TemporaryDirectory()))
        self.config_path = root / "config.json"
        self.base = settings.load()
        self.base["training_station"] = {"provider":"satellite"}
        for module, name, value in ((setup_server, "CONFIG", self.config_path),
                                    (settings, "CONFIG", self.config_path),
                                    (shade_settings, "ROOT", root),
                                    (setup_server, "ACCESS", SimpleNamespace(frame_ancestors="'self'")),
                                    (setup_server, "pending_save", None),
                                    (setup_server, "clear_report_drafts", {}),
                                    (setup_server, "active_worker", None),
                                    (setup_server, "state", {"message":"Prognosedienst läuft", "calculated":True})):
            stack.enter_context(patch.object(module, name, value))
        self.provision = stack.enter_context(patch.object(setup_server, "prepare_destination"))
        stack.enter_context(patch.object(setup_server, "history", return_value={"from":None,"to":None}))
        stack.enter_context(patch.object(setup_server, "station_coverage", return_value=None))
        self.check_weather = stack.enter_context(patch.object(setup_server, "check_weather", return_value={"primary":"d2"}))
        class TestSetup(setup_server.Setup):
            def authorized(self):
                return True

            def log_message(self, *_):
                pass
        server = stack.enter_context(setup_server.ThreadingHTTPServer(("127.0.0.1",0), TestSetup))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.api = f"http://127.0.0.1:{server.server_port}/api/"
        self.seed(self.base)

    def profile_path(self, config):
        return shade_settings.shade_profile_path(shade_settings.site_directory(config), config)

    def seed(self, config):
        setup_server.save_config(config, self.config_path)
        profile = {"published":"2026-12-11T12:00:00+00:00", "profile_version":shade_settings.PROFILE_VERSION,
                   "training_signature":shade_settings.training_signature(config),
                   "strings":{row["id"]:{"training_days":15} for row in config["strings"] if "db" in row}}
        setup_server.save_config(profile, self.profile_path(config))
        return profile

    def request(self, route, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = Request(self.api+route, data=data, headers={"Content-Type":"application/json"})
        with urlopen(req, timeout=5) as response:
            return json.load(response)

    def save(self, payload):
        return self.request("config", payload)

    def test_profile_upgrade_and_removal_of_legacy_manual_observations(self):
        scope = next(row["id"] for row in self.base["strings"] if "db" in row)
        points = [{"time": "11:30", "w": 1600}, {"time": "12:15", "w": 2100}]
        config = {**self.base, "shade_overrides": {scope: {"06-10": points}},
                  "shade_periods": {scope: [{"first": "06-11", "last": "06-16",
                                             "at_start": points, "at_end": points}]}}
        prior = {**self.seed(config), "profile_version": shade_settings.PROFILE_VERSION-1,
                 "clear_reports": {"2025-06-05": "2025-06-06T00:00:00+00:00"}}
        setup_server.save_config(prior, self.profile_path(config))
        self.assertTrue(shade_settings.profile_needs_training(prior, config))
        self.assertEqual(shade_settings.compatible_training_entries(prior, config), prior["strings"])

        completed = {**prior, "profile_version": shade_settings.PROFILE_VERSION,
                     "manual_shade_signature": shade_settings.manual_shade_signature(config)}
        setup_server.save_config(completed, self.profile_path(config))
        self.assertFalse(shade_settings.profile_needs_training(shade_settings.read_profile(self.profile_path(config)), config))
        first = self.request("shade", {"scope": scope, "date": "2026-06-10", "points": points})
        self.assertEqual(first["points"], points)
        self.request("shade", {"scope": scope, "date": "2026-06-10", "points": [], "periods": []})
        revised = settings.load()
        self.assertTrue(shade_settings.profile_needs_training(completed, revised))
        self.assertFalse(revised["shade_overrides"] or revised["shade_periods"])
        self.assertEqual(shade_settings.read_profile(self.profile_path(config))["clear_reports"], prior["clear_reports"])

    def test_identical_settings_keep_state_and_never_schedule(self):
        original = self.config_path.stat().st_mtime_ns
        result = self.save(self.base)
        self.assertFalse(result["changed"])
        self.assertNotIn("training", result)
        self.assertEqual(self.config_path.stat().st_mtime_ns, original)
        self.assertEqual(self.request("status")["message"], "Prognosedienst läuft")
        self.provision.assert_not_called()

    def test_changed_tilt_queues_until_the_new_worker_reports_progress(self):
        updated = deepcopy(self.base)
        updated["strings"][0]["geometry"]["tilt"] += 5
        target = self.profile_path(updated)
        old = target.read_bytes()
        reply = self.save(updated)
        self.assertEqual(reply["training"], "queued")
        self.assertEqual(target.read_bytes(), old)
        self.assertEqual(self.request("status")["training"]["status"], "queued")
        self.assertFalse(self.save(updated)["changed"])
        self.assertEqual(self.request("status")["training"]["status"], "queued")
        # A previous worker's ready file or progress cannot describe the new job.
        setup_server.pending_save = None
        started = time.time() - 1
        setup_server.active_worker = (target.parent, 100, started, target, True)
        progress = target.parent / "training-progress.json"
        setup_server.save_config({"pid":101,"status":"done","percent":100},progress)
        self.assertEqual(self.request("status")["training"]["status"], "queued")
        setup_server.save_config({"pid":100,"status":"running","percent":25},progress)
        self.assertEqual(self.request("status")["training"]["percent"], 25)

    def test_training_inputs_queue_for_weather_archive_location_and_history(self):
        edits = ({"use_training_weather":False}, {"train_from":"2025-01-01"},
                 {"latitude":self.base["latitude"]+.01}, {"timezone":"UTC"},
                 {"training_station":{"provider":"dwd","id":"03287"}},
                 {"training_station":{"provider":"satellite","sources":list(reversed(SOURCE_IDS))}},
                 {"strings":[{**self.base["strings"][0], "field":"new_field"}, self.base["strings"][1]]})
        for edit in edits:
            with self.subTest(edit=tuple(edit)):
                self.seed(self.base)
                self.assertEqual(self.save({**self.base, **edit})["training"], "queued")

    def test_incomplete_profile_and_return_to_compatible_profile(self):
        alternative = {**self.base,"use_training_weather":False}
        self.seed(alternative)
        self.seed(self.base)
        self.assertEqual(self.save(alternative)["training"], "reused")
        self.profile_path(self.base).write_text("{invalid", encoding="utf-8")
        self.assertEqual(self.save(self.base)["training"], "queued")

    def test_forecast_output_and_label_only_changes_reuse_training(self):
        current = self.base
        for changes in ({"forecast":{**current["forecast"],"weather_days":2}},
                        {"mqtt":{"enabled":True,"url":"mqtt://broker.test","prefix":"site/forecast"}},
                        {"output_db":"another_destination"},
                        {"forecast_weather_grid":{**current["forecast_weather_grid"],
                                                 "latitude":current["latitude"]+.1}},
                        {"strings":[{**current["strings"][0],"name":"New label"},current["strings"][1]]}):
            with self.subTest(changes=tuple(changes)):
                old_profile = self.seed(current)
                self.assertEqual(self.save({**current,**changes})["training"], "reused")
                self.assertEqual(shade_settings.read_profile(self.profile_path(settings.load())),old_profile)

    def test_manual_retraining_uses_saved_profile_and_queues_only_once(self):
        profile = self.profile_path(self.base)
        original = profile.read_bytes()
        config = self.config_path.read_bytes()
        setup_server.active_worker = (profile.parent, 100, time.time(), profile, False)
        self.assertTrue(self.request("retrain-shade", {})["retraining"])
        queued = shade_settings.pending_training(profile.parent)
        self.assertTrue(queued)
        self.assertTrue(self.request("status")["retraining"])
        self.assertTrue(self.request("retrain-shade", {})["retraining"])
        self.assertEqual(shade_settings.pending_training(profile.parent), queued)
        self.assertEqual(self.config_path.read_bytes(), config)
        self.assertEqual(profile.read_bytes(), original)
        self.provision.assert_not_called()

    def test_manual_retraining_requires_a_saved_pv_measurement(self):
        config = settings.load()
        config["strings"] = [
            {key: string[key] for key in ("id", "name", "geometry")}
            for string in config["strings"]
        ]
        self.seed(config)
        with self.assertRaises(HTTPError) as response:
            self.request("retrain-shade", {})
        self.assertEqual(response.exception.code, 400)
        self.assertIn("PV-Messreihe", json.load(response.exception)["error"])
        self.assertIsNone(shade_settings.pending_training(self.profile_path(config).parent))

    def test_confirmed_clear_report_is_separate_from_config_and_preview_reads_measurement(self):
        profile = self.profile_path(self.base)
        original_profile = profile.read_bytes()
        original_config = self.config_path.read_bytes()
        setup_server.active_worker = (profile.parent, 100, time.time(), profile, False)
        payload = {"day":"yesterday"}
        with self.assertRaises(HTTPError) as response:
            self.request("clear-report", {"day":"yesterday"})
        self.assertEqual(response.exception.code, 400)
        with self.assertRaises(HTTPError) as response:
            self.request("clear-report", {**payload, "confirmed":True})
        self.assertEqual(response.exception.code, 400)
        draft_projection = {"curve":[["11:00", 100, 105]], "measured":[108], "quarters":1}
        with patch.object(setup_server, "report_projection", return_value=draft_projection) as direct:
            draft = self.request("clear-report-preview", payload)
            self.assertEqual(draft["status"], "ready")
            self.assertTrue(draft["can_confirm"])
            self.assertEqual(draft["curve"], draft_projection["curve"])
            self.assertEqual(self.request("clear-report-curve", {"id":draft["id"], "scope":draft["scope"]}), draft)
            direct.assert_called_once()
        self.assertEqual(read_report_state(shade_settings.clear_report_directory(self.base)), {})
        self.assertEqual(profile.read_bytes(), original_profile)
        confirm = {"id":draft["id"], "scope":draft["scope"], "confirmed":True}
        saved = self.request("clear-report", confirm)
        self.assertEqual(saved["status"], "queued")
        self.assertTrue(self.request("status")["clear_reports_pending"])
        report_directory = shade_settings.clear_report_directory(self.base)
        revision = read_report_state(report_directory)
        with self.assertRaises(HTTPError) as response:
            self.request("clear-report", confirm)
        self.assertEqual(response.exception.code, 400)
        self.assertEqual(read_report_state(report_directory), revision)
        day = saved["clear_reports"][0]["day"]
        curve = [["11:00", 100, 100, 0, 0], ["11:01", 102, 102, 0, 0]]
        scope = self.base["strings"][0]["id"]
        with (patch("shade_profile.preview", return_value=curve),
              patch.object(setup_server, "measured_preview", return_value=[108, None]) as measured):
            preview = self.request("shade-preview", {"scope":scope, "date":day, "observed":True})
            measured.assert_called_once()
            self.assertEqual(preview["curve"], curve)
            self.assertEqual(preview["measured"], [108, None])
            self.assertEqual(preview["measurement_status"], "available")
        self.assertEqual(self.request("clear-report", {"remove":day})["clear_reports"], [])
        self.assertNotEqual(read_report_state(report_directory)["id"], revision["id"])
        self.assertEqual(self.config_path.read_bytes(), original_config)
        self.assertEqual(profile.read_bytes(), original_profile)
        self.assertIsNone(shade_settings.pending_training(profile.parent))

    def test_clear_report_draft_rejects_missing_evidence_cancel_and_changed_profile(self):
        profile = self.profile_path(self.base)
        before = profile.read_bytes()
        with patch.object(setup_server, "report_projection", return_value={"curve":[], "measured":[], "quarters":0}):
            blank = self.request("clear-report-preview", {"day":"yesterday"})
            self.assertFalse(blank["can_confirm"])
        def verify_rejected(draft):
            with self.assertRaises(HTTPError) as response:
                self.request("clear-report", {"id":draft["id"], "scope":draft["scope"], "confirmed":True})
            self.assertEqual(response.exception.code, 400)
        verify_rejected(blank)
        with patch.object(setup_server, "report_projection", return_value={"curve":[], "measured":[], "quarters":1}):
            valid = self.request("clear-report-preview", {"day":"yesterday"})
            self.request("clear-report-preview", {"cancel":valid["id"]})
            verify_rejected(valid)
            stale = self.request("clear-report-preview", {"day":"yesterday"})
        self.assertEqual(profile.read_bytes(), before)
        edited = json.loads(before)
        edited["published"] = "2026-12-11T13:00:00+00:00"
        setup_server.save_config(edited, profile)
        verify_rejected(stale)
        self.assertEqual(read_report_state(shade_settings.clear_report_directory(self.base)), {})

    def test_damaged_clear_report_file_is_never_replaced_by_a_new_request(self):
        directory = shade_settings.clear_report_directory(self.base)
        directory.mkdir(parents=True)
        path = directory / FILENAME
        path.write_text('{"reports":', encoding="utf-8")
        with self.assertRaises(HTTPError) as response:
            self.request("clear-report", {"remove":"2026-12-12"})
        self.assertEqual(response.exception.code, 400)
        self.assertIn("beschädigt", json.load(response.exception)["error"])
        self.assertEqual(path.read_text(encoding="utf-8"), '{"reports":')

    def test_damaged_manual_request_or_result_keeps_status_accessible(self):
        profile = self.profile_path(self.base)
        setup_server.active_worker = (profile.parent, 100, time.time(), profile, False)
        request = profile.parent / "training-request.json"
        request.write_text("{bad", encoding="utf-8")
        self.assertFalse(self.request("status")["retraining"])
        self.assertTrue(self.request("retrain-shade", {})["retraining"])
        (profile.parent / "training-result.json").write_text("[]", encoding="utf-8")
        self.assertTrue(self.request("status")["retraining"])

    def test_output_check_reports_primary_failure_and_custom_success(self):
        config = deepcopy(self.base)
        config["export"] = {"mode":"custom","database":"audit_test","retention":"pv_audit",
                            "series":{"actual":{}}}
        self.provision.return_value = None
        with patch.object(setup_server, "write_points", side_effect=[OSError("primary down"),None]) as write:
            reply = self.request("output-test", config)
        self.assertEqual(self.provision.call_count, 2)
        self.assertEqual(write.call_count, 2)
        primary, custom = reply["targets"]
        self.assertFalse(primary["custom"])
        self.assertEqual(primary["error"], "primary down")
        self.assertTrue(custom["custom"])
        self.assertEqual(custom["database"], "audit_test")
        self.assertNotIn("error", custom)

    def test_existing_site_can_apply_the_training_default_once_and_retrain(self):
        older = {**self.base, "training_station":{"provider":"dwd","id":"03287"}}
        self.seed(older)
        self.seed(self.base)  # Keep a reusable profile for the recommended mode.
        setup_server.save_config(older, self.config_path)
        self.assertTrue(self.request("config")["training_default_offer"])
        applied = self.request("training-default-recommendation", {"action":"apply"})
        self.assertTrue(applied["changed"])
        self.assertEqual(applied["training"], "queued")
        self.assertEqual(applied["training_station"], {"provider":"satellite"})
        self.assertTrue(applied["use_training_weather"])
        config = settings.load()
        self.assertEqual(config["forecast"], older["forecast"])
        self.assertEqual(config["strings"], older["strings"])
        self.assertTrue(shade_settings.read_profile(self.profile_path(config))["retrain_after_change"])
        self.assertFalse(self.request("config")["training_default_offer"])
        self.assertFalse(self.request("training-default-recommendation", {"action":"apply"})["changed"])

    def test_dismissed_training_default_stays_hidden_without_changing_configuration(self):
        older = {**self.base, "training_station":None}
        self.seed(older)
        saved = self.config_path.read_bytes()
        self.assertTrue(self.request("config")["training_default_offer"])
        declined = self.request("training-default-recommendation", {"action":"dismiss"})
        self.assertFalse(declined["changed"])
        self.assertEqual(self.config_path.read_bytes(), saved)
        self.assertFalse(self.request("config")["training_default_offer"])

    def test_weather_ranking_route_accepts_a_sort_query(self):
        with patch("benchmark_ranking.ranking_snapshot", return_value={"state":"ready", "rows":[]}) as snapshot:
            for mode in ("overall", "yield", "events"):
                self.assertEqual(self.request("weather-benchmark-ranking?ranking=" + mode)["state"], "ready")
                self.assertEqual(snapshot.call_args.kwargs["sort"], mode)
            with self.assertRaises(HTTPError) as failure:
                self.request("weather-benchmark-ranking?ranking=invalid")
            self.assertEqual(failure.exception.code, 400)

    def test_forecast_preview_distinguishes_missing_setup_invalid_config_and_influx_failure(self):
        from forecast_preview import ForecastPreviewUnavailable
        with patch("forecast_preview.forecast_preview", side_effect=ForecastPreviewUnavailable("private")):
            with self.assertRaises(HTTPError) as failure:
                self.request("forecast-preview?scope=gesamt&day=1")
            self.assertEqual(failure.exception.code,503)
            self.assertEqual(json.load(failure.exception)["code"],"output_unavailable")
        self.config_path.write_text("{",encoding="utf-8")
        with self.assertRaises(HTTPError) as failure:
            self.request("forecast-preview")
        self.assertEqual(json.load(failure.exception)["code"],"setup_invalid")
        self.config_path.unlink()
        with patch.object(setup_server,"load",side_effect=ValueError("not configured")):
            with self.assertRaises(HTTPError) as failure:
                self.request("forecast-preview")
        self.assertEqual(json.load(failure.exception)["code"],"setup_required")

    def test_horizon_lookup_does_not_save_and_reports_provider_failure(self):
        horizon = {"source":"pvgis","latitude":self.base["latitude"],"longitude":self.base["longitude"],
                   "points":[[0,8],[90,20],[180,3],[270,11]]}
        coords = {key:horizon[key] for key in ("latitude","longitude")}
        saved = self.config_path.read_bytes()
        with patch("terrain_horizon.fetch_horizon", return_value=horizon) as fetch:
            self.assertEqual(self.request("terrain-horizon",coords)["terrain_horizon"],horizon)
            fetch.assert_called_once_with(coords["latitude"],coords["longitude"])
        with patch("terrain_horizon.fetch_horizon", side_effect=TimeoutError("timeout")):
            with self.assertRaises(HTTPError) as failure:
                self.request("terrain-horizon",coords)
            self.assertEqual(failure.exception.code,503)
        self.assertEqual(self.config_path.read_bytes(),saved)

    def test_saved_terrain_retrains_without_moving_history_or_overwriting_the_old_profile(self):
        horizon = {"source":"pvgis","latitude":self.base["latitude"],"longitude":self.base["longitude"],
                   "points":[[0,8],[90,20],[180,3],[270,11]]}
        before = self.profile_path(self.base)
        original = before.read_bytes()
        reply = self.save({**self.base,"terrain_horizon":horizon})
        self.assertEqual(reply["training"],"queued")
        self.assertEqual(self.request("config")["terrain_horizon"],horizon)
        active = settings.load()
        self.assertEqual(shade_settings.site_directory(active), shade_settings.site_directory(self.base))
        self.assertNotEqual(self.profile_path(active), before)
        self.assertEqual(before.read_bytes(),original)
        legacy = {key:value for key,value in self.base.items() if key != "terrain_horizon"}
        self.assertFalse(self.save(legacy)["changed"])
        self.assertEqual(self.request("config")["terrain_horizon"],horizon)
        disabled = self.save({**self.base,"terrain_horizon":None})
        self.assertEqual(disabled["training"],"reused")
        self.assertIsNone(self.request("config")["terrain_horizon"])
        self.assertEqual(before.read_bytes(),original)

    def test_saving_changed_weather_chain_reuses_the_existing_profile(self):
        config = deepcopy(self.base)
        config["forecast"]["weather_model"] = "d2"
        self.seed(config)
        profile = self.profile_path(config)
        previous = profile.read_bytes()
        config["forecast"]["weather_model"] = "auto"
        result = self.save(config)
        self.assertEqual(result["training"], "reused")
        self.check_weather.assert_called_once_with(config["forecast_weather_grid"], "auto",
                                                   chain=config["forecast"]["weather_chain"], api_key="")
        self.assertEqual(settings.load()["forecast"]["weather_model"], "auto")
        self.assertEqual(profile.read_bytes(), previous)
        self.assertIsNone(setup_server.pending_save)

    def test_mqtt_intervals_and_topic_selection_round_trip_without_training(self):
        for minutes in (1, 5, 15, 30, 60):
            with self.subTest(minutes=minutes):
                mqtt = {"enabled":True, "url":"mqtt://broker.test", "interval_minutes":minutes,
                        "disabled_topics":["forecast/weather/power_now_w"], "disabled_scopes":["gesamt"],
                        "enabled_live_topics":["forecast/weather_live/power_1h_w"]}
                result = self.save({**self.base, "mqtt":mqtt})
                settings = self.request("config")["mqtt"]
                self.assertEqual(result["training"], "reused")
                for key, value in mqtt.items():
                    self.assertEqual(settings[key], value)
                self.assertIsNone(setup_server.pending_save)

    def test_public_configuration_round_trips_with_separate_mqtt_help_catalog(self):
        config = self.request("config")
        catalog = self.request("mqtt-topics")
        self.assertEqual(len(config["mqtt_topics"]), len(catalog))
        self.assertTrue(all(group["help"] for group in catalog))
        self.assertIn("dashboard", self.request("preview", config))

    def test_purely_calculated_plant_never_queues_training(self):
        arrays = [{key:row[key] for key in ("id","name","geometry","unit")} for row in self.base["strings"]]
        reply = self.save({**self.base,"strings":arrays,"training_station":None})
        self.assertEqual(reply["training"], "calculated")

