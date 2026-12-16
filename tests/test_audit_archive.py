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

"""Audit checkpoint migration, setup recovery and diagnostics regression tests."""
import gzip
import hashlib
import json
import logging
from pathlib import Path
import threading
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import urlopen

import pandas as pd

from audit_privacy import MIGRATION, encoded, migrate_site_archives
from debug_log import DebugHandler, DebugLog, LOGGER
import forecast_audit
import settings
import setup_server
from setup_weather import probe_model
from weather_models.model import WeatherModel


class CheckpointTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.site = self.root / "sites" / "existing-site"
        self.site.mkdir(parents=True)
        self.path = self.site / "prognose-audit.sqlite3"
        patcher = patch.object(forecast_audit, "ARCHIVE", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.now = pd.Timestamp("2026-12-12T10:00:00Z")
        forecast_audit.initialize()

    def test_existing_checkpoint_is_scrubbed_with_reference_and_digest_preserved(self):
        legacy = {"plant": {"latitude": 48.0, "strings": [{"name": "Roof", "geometry": {"kwp": 4}}],
                            "mqtt": {"password": "checkpoint-test-secret"}},
                  "implementation": {"pv_model.py": "pass"}, "shadow_profile": {"strings": {}}}
        previous = encoded(legacy)
        former_blob = gzip.compress(previous, mtime=0)
        with forecast_audit.connection() as conn:
            conn.execute("DELETE FROM archive_migrations WHERE name=?", (MIGRATION,))
            conn.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?,?)",
                         ("model", "stable-id", int(self.now.timestamp()), None, None, "ok",
                          hashlib.sha256(previous).hexdigest(), former_blob))
        forecast_audit.archive("dwd", "weather-run", self.now, {"model_checkpoint": "stable-id"})
        forecast_audit.archive("forecast", "published-run", self.now,
                               {"weather_run": "weather-run", "model_checkpoint": "stable-id"})
        migrate_site_archives(self.root)

        with forecast_audit.connection() as conn:
            payload, new_digest = conn.execute("SELECT payload, sha256 FROM snapshots WHERE key='stable-id'").fetchone()
        cleaned = gzip.decompress(payload)
        self.assertNotIn(b"checkpoint-test-secret", cleaned)
        self.assertEqual(hashlib.sha256(cleaned).hexdigest(), new_digest)
        self.assertEqual(json.loads(cleaned)["plant"]["strings"], legacy["plant"]["strings"])
        self.assertNotIn(former_blob, self.path.read_bytes())
        stats = forecast_audit.verify_archive(self.now, self.now + pd.Timedelta(days=1))
        self.assertEqual(stats, {"model": 1, "dwd": 1, "forecast": 1})
        migrate_site_archives(self.root)
        with forecast_audit.connection() as conn:
            self.assertEqual(conn.execute("SELECT sha256 FROM snapshots WHERE key='stable-id'").fetchone()[0], new_digest)

    def test_new_checkpoint_contains_only_forecast_inputs(self):
        cfg = {"latitude": 48.0, "mqtt": {"password": "never-archive"},
               "forecast": {"weather_model": "auto", "weather_chain": {"short": "ruc", "token": "never-archive"}},
               "strings": [{"db": "readings", "measurement": "power", "field": "roof", "tag": "channel",
                            "tag_value": "south", "geometry": {"kwp": 5, "token": "never-archive"}}]}
        climate = {"temp": [15.] * 12, "wind": [3.] * 12}
        with patch.object(forecast_audit, "CFG", cfg), patch.object(forecast_audit, "monthly_reference", return_value=climate):
            key = forecast_audit.model_checkpoint({}, self.now)
        with forecast_audit.connection() as conn:
            payload = conn.execute("SELECT payload FROM snapshots WHERE key=?", (key,)).fetchone()[0]
        raw = gzip.decompress(payload)
        self.assertNotIn(b"never-archive", raw)
        checkpoint = json.loads(raw)
        self.assertEqual(checkpoint["climate_reference"], climate)
        self.assertIn("climate_reference.py", checkpoint["implementation"])
        plant = checkpoint["plant"]
        self.assertEqual(plant["forecast"]["weather_chain"], {"short": "ruc"})
        self.assertEqual(plant["strings"][0]["tag_value"], "south")
        self.assertEqual(plant["strings"][0]["geometry"], {"kwp": 5})


class SetupRecoveryTest(unittest.TestCase):
    def test_malformed_configuration_keeps_http_setup_usable_and_is_preserved_on_save(self):
        config = settings.load()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            original = b'{"incomplete":'
            path.write_bytes(original)

            class RecoverySetup(setup_server.Setup):
                def authorized(self):
                    return True

                def log_message(self, *_):
                    pass

            with (patch.object(setup_server, "CONFIG", path), patch.object(settings, "CONFIG", path),
                  patch.object(setup_server, "ACCESS", SimpleNamespace(frame_ancestors="'self'")),
                  patch.object(setup_server, "prepare_destination"),
                  patch.object(setup_server, "reusable_profile", return_value=({}, False)),
                  patch.object(setup_server, "pending_save", None),
                  setup_server.ThreadingHTTPServer(("127.0.0.1", 0), RecoverySetup) as server):
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    base = f"http://127.0.0.1:{server.server_port}"
                    with urlopen(base, timeout=5) as response:
                        self.assertEqual(response.status, 200)
                    with urlopen(base + "/api/config", timeout=5) as response:
                        self.assertIn("forecast", json.load(response))
                    with urlopen(base + "/api/status", timeout=5) as response:
                        self.assertEqual(json.load(response)["message"], setup_server.CONFIG_CORRUPT)
                    with urlopen(base + "/api/weather-models", timeout=5) as response:
                        self.assertFalse(json.load(response)["configured"])
                    self.assertTrue(setup_server.apply_configuration(config)["changed"])
                    backups = list(path.parent.glob("config.json.invalid-*"))
                    self.assertEqual(len(backups), 1)
                    self.assertEqual(backups[0].read_bytes(), original)
                    self.assertEqual(settings.load(), config)
                finally:
                    server.shutdown()
                    thread.join(timeout=5)

    def test_training_weather_archive_label_is_translated(self):
        self.assertRegex(setup_server.PAGE.read_text(encoding="utf-8"),
                         r'<input[^>]+name="use_training_weather"[^>]*>\s*Wetterarchiv verwenden \(ERA5\)<')
        self.assertIn('"Wetterarchiv verwenden (ERA5)": "Use weather archive (ERA5)"',
                      setup_server.LOCALE_SCRIPT.read_text(encoding="utf-8"))


class WeatherDiagnosticsTest(unittest.TestCase):
    def test_weather_failure_records_cause_without_credentials(self):
        def fail(*_):
            raise TimeoutError("provider timed out api_key=synthetic-secret")

        weather = WeatherModel("test", "Fixture", "test", 60, 2, 1, 24, 6, fetch=fail, paid=True)
        with patch.dict("setup_weather.MODELS", {"test": weather}):
            with self.assertLogs("wattmorgen.weather.setup", logging.WARNING) as captured:
                result = probe_model("test", 49.0, 8.0, None, "synthetic-secret")
        self.assertEqual(result["status"], "unknown")
        self.assertIn("TimeoutError: provider timed out", captured.output[0])
        self.assertNotIn("synthetic-secret", captured.output[0])

    def test_anonymous_export_remembers_site_identifiers_at_the_time_of_the_event(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "debug.sqlite3"
            log = DebugLog(path)
            stamp = int(pd.Timestamp.now(tz="UTC").timestamp())
            log.write(stamp, "INFO", "wattmorgen", "Legacy at old-host.example")
            handler = DebugHandler(log, identifiers={"Old roof", "old-host.example"})
            LOGGER.addHandler(handler)
            try:
                LOGGER.warning("Old roof at old-host.example returned an error")
            finally:
                LOGGER.removeHandler(handler)
            saved = DebugLog(path)
            original = [json.loads(row) for row in saved.export()]
            anonymous = [json.loads(row) for row in saved.export(True, {"New roof", "new-host.example"})]
            self.assertIn("Old roof", original[-1]["message"])
            self.assertIn("old-host.example", original[0]["message"])
            self.assertEqual(anonymous[0]["message"], "[legacy detail omitted]")
            self.assertEqual(anonymous[-1]["message"], "[site] at [site] returned an error")

