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

"""Audit regressions for export integrity, readiness, MQTT and release metadata."""
from datetime import date
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import data_sources
from export_queue import ExportQueue
from mqtt_output import MqttOutput, normalize_mqtt
from output_config import WEATHER_BENCHMARK_OVERVIEW, normalized_export
from outputs import Point
import setup_server

ROOT = Path(__file__).resolve().parents[1]
LINK = {"version":"1","url":"http://custom.test:8086"}
EXPORT = {"influx":LINK, "database":"pv_custom", "retention":"export"}
POINT = Point("solar_weather", {"model":"weather"}, {"w":135.}, 1700000000)


class ExportTest(unittest.TestCase):
    def test_reserved_benchmark_tag_cannot_collapse_models(self):
        base = {"mode":"custom", "database":"pv_custom",
                "tags":{"model":"period"}, "series":{WEATHER_BENCHMARK_OVERVIEW:{}}}
        with self.assertRaisesRegex(ValueError, "period"):
            normalized_export(base, LINK, [], "canonical")
        unlocked = {**base, "series":{"actual":{}}}
        normalized_export(unlocked, LINK, [], "canonical")

    def test_custom_export_persists_across_error_and_process_restart(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "export.sqlite3"
            queue = ExportQueue(path, EXPORT)
            with (patch.object(data_sources, "EXPORT", EXPORT),
                  patch.object(data_sources, "CUSTOM_EXPORT", queue),
                  patch.object(data_sources, "write_points") as standard,
                  patch.object(data_sources, "map_output", return_value=[POINT]),
                  patch("export_queue.write_points", side_effect=OSError("unreachable"))):
                data_sources.write([POINT], "laufzeit")
                standard.assert_called_once()
                with self.assertRaises(OSError):
                    data_sources.flush_custom_export()
            new_worker = ExportQueue(path, EXPORT)
            with patch("export_queue.write_points") as write:
                new_worker.flush()
                new_worker.flush()
            write.assert_called_once_with(LINK, "pv_custom", "export", [POINT], timeout=8)

    def test_new_fields_queued_during_a_flush_are_sent_after_the_old_copy(self):
        with TemporaryDirectory() as directory:
            queue = ExportQueue(Path(directory)/"queue.db", EXPORT)
            queue.add([POINT])
            later = Point(POINT.measurement, POINT.tags, {"issued_s":123}, POINT.timestamp)
            with patch("export_queue.write_points", side_effect=lambda *a, **k: queue.add([later])):
                queue.flush()
            with patch("export_queue.write_points") as write:
                queue.flush()
            self.assertEqual(write.call_args.args[3][0].fields, {"w":135., "issued_s":123})


class MqttAuditTest(unittest.TestCase):
    def test_restore_queries_only_selected_series_and_scopes(self):
        config = normalize_mqtt({"enabled":True, "url":"mqtt://broker", "disabled_scopes":["east"]})
        publisher = MqttOutput(config, [{"id":"east","name":"East"}], "Europe/Berlin")
        queries = list(publisher.seed_queries(date(2026,12,12), 6, 365))
        self.assertEqual({name for name, _ in queries}, {"weather_forecast","forecast_overview"})
        for _, query in queries:
            self.assertIn("'gesamt'", query)
            self.assertNotIn("'east'", query)
            self.assertIn("'weather'", query)

    def test_long_clear_restore_is_bounded_by_week(self):
        config = normalize_mqtt({"enabled":True,"url":"mqtt://broker","disabled_topics":[]})
        publisher = MqttOutput(config, [], "Europe/Berlin")
        queries = [query for measurement,query in publisher.seed_queries(date(2026,12,12), 6, 365)
                   if measurement == "clear_power"]
        self.assertEqual(len(queries), 53)
        self.assertTrue(all('time >=' in query and 'time <' in query for query in queries))

    def test_retirement_survives_failed_broker_then_completes_after_switch(self):
        previous = {"strings":[{"id":"east"}],
                    "mqtt":normalize_mqtt({"enabled":True,"url":"mqtt://old","home_assistant":True})}
        updated = {"strings":previous["strings"],"mqtt":normalize_mqtt({"enabled":True,"url":"mqtt://new"})}
        with TemporaryDirectory() as directory, patch.object(setup_server, "CONFIG", Path(directory)/"config.json"):
            setup_server.queue_mqtt_retirement(previous, updated)
            self.assertTrue(setup_server.mqtt_retirements_path().is_file())
            with (patch.object(setup_server,"load",return_value=updated),
                  patch.object(setup_server,"retire_retained",side_effect=[OSError("offline"),3]) as retire):
                setup_server.retry_mqtt_retirement()
                self.assertTrue(setup_server.mqtt_retirements())
                setup_server.retry_mqtt_retirement()
                retire.assert_called_with(previous["mqtt"],["gesamt","east"],values=True)
            self.assertFalse(setup_server.mqtt_retirements_path().exists())


class ReadinessTest(unittest.TestCase):
    def test_status_checks_pid_heartbeat_and_forecast_coverage(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            now = time.time()
            status = {"pid":353,"heartbeat":now-1,"last_forecast":now-5,"weather_through":now+300}
            with patch.object(setup_server, "active_worker", (path,353,now-10,None,False)):
                setup_server.save_config(status,path/"forecast-status.json")
                self.assertTrue(setup_server.forecast_status()["ready"])
                setup_server.save_config({**status,"pid":121},path/"forecast-status.json")
                self.assertFalse(setup_server.forecast_status()["ready"])
                setup_server.save_config({**status,"weather_through":now-1},path/"forecast-status.json")
                self.assertFalse(setup_server.forecast_status()["ready"])
        with patch.object(setup_server,"active_worker",None):
            self.assertFalse(setup_server.forecast_status()["ready"])


class ReleaseTest(unittest.TestCase):
    def test_manifest_matches_version_and_rejects_moved_rolling_tags(self):
        functions = run_path(str(ROOT/"scripts/release_manifest.py"))
        version = run_path(str(ROOT/"app/version.py"))["VERSION"]
        manifest = functions["manifest"]
        given = (ROOT/"multi-arch-manifest.yaml").read_text(encoding="utf-8")
        self.assertEqual(given[given.index("image: "):], manifest(version))
        with patch.dict(manifest.__globals__, {"digest":lambda image: image}):
            with self.assertRaisesRegex(ValueError, "does not match"):
                manifest(version, verify_registry=True)

