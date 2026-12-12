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

"""Coverage for log persistence, safe export, operation status and rotation."""
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from debug_log import DebugHandler, DebugLog, LOGGER, log_operation, remember_credentials


class DebugLogTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "debug.sqlite3"
        self.log = DebugLog(self.path)

    def test_toggle_retention_and_history_survive_a_restart(self):
        now = int(time.time())
        self.assertEqual(self.log.options(), {"enabled":True,"retention_days":7})
        self.log.write(now - 8*86400, "INFO", "old", "Expired with default settings")
        self.log.write(now - 2*86400, "INFO", "recent", "Keep for now")
        self.assertEqual([row["operation"] for row in self.log.read()["entries"]], ["recent"])
        self.assertEqual(self.log.update(False, 1), {"enabled":False,"retention_days":1})
        DebugLog(self.path).write(now, "INFO", "disabled", "Should not appear")
        self.assertEqual(self.log.read()["entries"], [])
        self.log.update(True, 7)
        self.log.write(now, "WARNING", "retry", "Retrying")
        self.assertEqual(self.log.read()["entries"][0]["operation"], "retry")
        with self.assertRaises(ValueError):
            self.log.update(True, 0)

    def test_operations_failure_retry_and_download_redaction(self):
        handler = DebugHandler(self.log, secrets=("harmless-secret",))
        logger = logging.getLogger("wattmorgen")
        logger.addHandler(handler)
        self.addCleanup(logger.removeHandler, handler)
        with patch.object(logger, "level", logging.INFO):
            for name in ("weather", "ensemble", "benchmark", "training", "PV", "InfluxDB", "MQTT", "Grafana"):
                log_operation(name, lambda: True)

            def fail():
                raise ValueError("Host http://user:pass@192.0.2.17/ · Team roof · harmless-secret")
            with self.assertRaises(ValueError):
                log_operation("weather", fail)
            LOGGER.warning("Erneuter Versuch", extra={"operation":"weather"})
        original = [json.loads(row) for row in self.log.export()]
        anonymous = [json.loads(row) for row in self.log.export(True, {"Team roof"})]
        self.assertEqual(len(original), 19)
        self.assertEqual([row["level"] for row in original[-3:]], ["INFO", "ERROR", "WARNING"])
        self.assertIn("192.0.2.17", original[-2]["message"])
        self.assertNotIn("harmless-secret", original[-2]["message"])
        self.assertNotIn("user:pass", original[-2]["message"])
        self.assertIn("ValueError", original[-2]["message"])
        self.assertIn("[url]", anonymous[-2]["message"])
        self.assertNotIn("Team roof", anonymous[-2]["message"])
        self.assertNotIn("192.0.2.17", anonymous[-2]["message"])

    def test_setup_credentials_submitted_later_are_masked(self):
        handler = DebugHandler(self.log)
        root = logging.getLogger()
        root.addHandler(handler)
        self.addCleanup(root.removeHandler, handler)
        remember_credentials({"influx":{"password":"new-password"}, "broker_password":"new-broker-secret"})
        LOGGER.warning("Influx said new-password; broker said new-broker-secret")
        entry = self.log.read()["entries"][0]
        self.assertEqual(entry["message"], "Influx said [redacted]; broker said [redacted]")

    def test_filter_applies_before_pagination_and_keeps_download_complete(self):
        stamp = int(time.time())
        for index in range(203):
            self.log.write(stamp, "INFO", "automatic", str(index))
        self.log.write(stamp, "WARNING", "weather", "Retry pending")
        self.log.write(stamp, "ERROR", "training", "Failed")
        self.log.write(stamp, "CRITICAL", "service", "Unexpected shutdown")
        first = self.log.read(level="INFO")
        after = self.log.read(first["before"], level="INFO")
        self.assertEqual(len(first["entries"]), 200)
        self.assertEqual([entry["message"] for entry in after["entries"]], ["2", "1", "0"])
        self.assertEqual([entry["level"] for entry in self.log.read(level="WARNING")["entries"]], ["WARNING"])
        self.assertEqual([entry["level"] for entry in self.log.read(level="ERROR")["entries"]], ["CRITICAL", "ERROR"])
        self.assertEqual(len(list(self.log.export())), 206)
        with self.assertRaises(ValueError):
            self.log.read(level="invalid")

    def test_cursor_keeps_every_entry_in_order(self):
        for index in range(205):
            self.log.write(int(time.time()), "INFO", "operation", str(index))
        first = self.log.read()
        second = self.log.read(first["before"])
        self.assertEqual([int(row["message"]) for row in first["entries"] + second["entries"]],
                         list(range(204,-1,-1)))
        self.assertIsNone(second["before"])

