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

"""Integration checks with dedicated InfluxDB and MQTT containers."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
from threading import Event
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import paho.mqtt.client as mqtt

import data_sources
from export_queue import ExportQueue
from mqtt_output import MqttOutput, normalize_mqtt, retire_retained
from outputs import Point
from settings import influx_query


@unittest.skipUnless(os.getenv("WM_AUDIT_NETWORK"), "requires isolated audit integration services")
class AuditNetworkTest(unittest.TestCase):
    def test_influx_replays_pending_export_at_original_time(self):
        main = {"version": "1", "url": "http://audit-primary:8086", "user": ""}
        extra = {"version": "1", "url": "http://audit-extra:8086", "user": ""}
        now = int(time.time()) - 17
        canonical = Point("forecast", {"scope": "east"}, {"w": 123.}, now)
        mapped = Point("mapped_forecast", {"roof": "east"}, {"watts": 123.}, now)
        export = {"influx": extra, "database": "audit_extra", "retention": ""}
        influx_query(main, "CREATE DATABASE audit_primary", write=True)
        influx_query(extra, "DROP DATABASE audit_extra", write=True)
        with TemporaryDirectory() as state:
            path = Path(state) / "influx-export.sqlite3"
            with (patch.object(data_sources, "DESTINATION", main),
                  patch.object(data_sources, "DB", "audit_primary"),
                  patch.object(data_sources, "CUSTOM_EXPORT", ExportQueue(path, export)),
                  patch.object(data_sources, "MQTT_OUTPUT", None),
                  patch.object(data_sources, "map_output", return_value=[mapped])):
                data_sources.write([canonical])
                with self.assertRaises(HTTPError) as failure:
                    data_sources.flush_custom_export()
                self.assertEqual(failure.exception.code, 404)
            rows = influx_query(main, 'SELECT w FROM forecast', db="audit_primary", precision="s")
            self.assertEqual(rows[0]["values"], [[now, 123]])
            influx_query(extra, "CREATE DATABASE audit_extra", write=True)
            recovered = ExportQueue(path, export)
            recovered.flush()
            recovered.flush()
            rows = influx_query(extra, 'SELECT watts FROM mapped_forecast', db="audit_extra", precision="s")
            self.assertEqual(rows[0]["values"], [[now, 123]])

    def test_retired_prefix_discards_only_its_messages(self):
        config = normalize_mqtt({"enabled": True, "url": "mqtt://audit-mqtt",
                                 "prefix": "audit-old", "home_assistant": True})
        source = "audit-old/gesamt/forecast/weather/tomorrow_kwh"
        discovery = MqttOutput(config, [], "Europe/Berlin").discovery_topic(source, "value")
        retained = {source: "12", discovery: json.dumps({"state_topic": source}),
                    "audit-new/gesamt/forecast/weather/tomorrow_kwh": "13",
                    "audit-old/gesamt/third-party": "leave alone"}
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        client.connect("audit-mqtt")
        client.loop_start()
        try:
            for topic, value in retained.items():
                result = client.publish(topic, value, qos=1, retain=True)
                result.wait_for_publish(3)
                self.assertTrue(result.is_published())
            self.assertEqual(retire_retained(config, ["gesamt"], values=True), 2)
            observed = {}
            delivered = Event()

            def remember(_, __, message):
                if message.retain:
                    observed[message.topic] = message.payload.decode()
                    if len(observed) >= 2:
                        delivered.set()

            client.on_message = remember
            client.subscribe([(topic, 1) for topic in retained])
            self.assertTrue(delivered.wait(3))
            time.sleep(.15)
            self.assertEqual(observed, {key: value for key, value in retained.items()
                                        if key not in (source, discovery)})
        finally:
            client.disconnect()
            client.loop_stop()

