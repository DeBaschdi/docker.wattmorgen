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

from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from mqtt_output import MqttOutput, normalize_mqtt, packet
from mqtt_templates import mqtt_template
from mqtt_topics import LIVE_TOPIC_KEYS, TOPIC_KEYS, mqtt_topics
from output_config import CURVE_LABELS, WEATHER_BENCHMARK, WEATHER_BENCHMARK_OVERVIEW
from outputs import Point
from setup_server import mqtt_data


class MqttTemplateTest(unittest.TestCase):
    @staticmethod
    def selection():
        return {
            "disabled_topics": sorted(TOPIC_KEYS - LIVE_TOPIC_KEYS - {
                "status", "availability", "forecast/weather/tomorrow_kwh",
                "series/weather_forecast/weather/default",
            }),
            "enabled_live_topics": ["forecast/weather_live/power_now_w", "series/weather_forecast_bounds/weather_live/default"],
            "disabled_scopes": ["north"],
        }

    def test_packages_match_the_selection_on_both_platforms_and_languages(self):
        for language in ("de", "en"):
            for platform in ("openhab", "home-assistant"):
                with self.subTest(language=language, platform=platform):
                    data = mqtt_template(platform, language, "solar/roof",
                                         {"gesamt":"Total", "east":"East", "north":"North"}, **self.selection())
                    with ZipFile(BytesIO(data)) as archive:
                        inventory = set(line for line in archive.read("topics.txt").decode().splitlines() if line.startswith("solar/"))
                        expected = {"solar/roof/status", "solar/roof/availability"}
                        for scope in ("gesamt", "east"):
                            for suffix in ("forecast/weather/tomorrow_kwh", "forecast/weather_live/power_now_w",
                                           "series/weather_forecast/weather/default/+",
                                           "series/weather_forecast_bounds/weather_live/default/+"):
                                expected.add(f"solar/roof/{scope}/{suffix}")
                        self.assertEqual(inventory, expected)
                        contents = (archive.read("things/wattmorgen.things") if platform == "openhab" else
                                    archive.read("mqtt-sensors.yaml") + archive.read("forecast-series.yaml")).decode()
                        for address in expected:
                            self.assertIn(f'"{address}"', contents)
                        self.assertNotIn("/north/", contents)
                        self.assertNotIn("/forecast/weather/remaining_today_kwh", contents)
                        readme = archive.read("README.md").decode()
                        self.assertIn("ZIP importieren" if language == "de" else "Import the ZIP", readme)

    def test_invalid_export_parameters_are_rejected(self):
        cases = (("../openhab", "en", "pv", "east"), ("openhab", [], "pv", "east"),
                 ("openhab", "en", "pv/#", "east"), ("openhab", "en", "pv", "east/other"))
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                mqtt_template(*case)

    def test_examples_take_the_broker_and_forecast_settings(self):
        settings = {"broker":"mqtts://test-broker:8884", "timezone":"Europe/Zurich",
                    "broker_user":"forecast", "broker_password":'test$:"secret',
                    "weather_days":2, "discovery_prefix":"ha/demo", **self.selection()}
        with ZipFile(BytesIO(mqtt_template("openhab", "de", "wattmorgen", {"gesamt":"Total"}, **settings))) as archive:
            self.assertIn(b'host="test-broker", port=8884, secure=true', archive.read("broker.things"))
            self.assertIn(b'username="forecast", password="test$:\\\"secret"', archive.read("broker.things"))
            self.assertNotIn(b"secret", archive.read("README.md"))
            self.assertIn(b"Europe/Zurich", archive.read("README.md"))
        with ZipFile(BytesIO(mqtt_template("home-assistant", "en", "wattmorgen", {"gesamt":"Total"}, **settings))) as archive:
            chart = archive.read("charts/gesamt-weather_forecast-weather-default.yaml").decode()
            self.assertIn('"graph_span": "3d"', chart)
            self.assertIn(b"timedelta(days=2)", archive.read("forecast-series.yaml"))
            self.assertIn(b"ha/demo", archive.read("README.md"))
            self.assertEqual(json.loads(archive.read("broker-settings.json")),
                             {"broker":"test-broker", "port":8884, "tls":True, "username":"forecast",
                              "password":'test$:"secret', "discovery_prefix":"ha/demo"})
            self.assertNotIn(b"secret", archive.read("mqtt-sensors.yaml"))
            self.assertIn(b"/status", archive.read("mqtt-sensors-discovery.yaml"))
            self.assertNotIn(b"/forecast/", archive.read("mqtt-sensors-discovery.yaml"))
        with self.assertRaises(ValueError):
            mqtt_template("openhab", "de", "wattmorgen", "gesamt", broker="mqtt://user:secret@test-broker")

    def test_default_and_empty_selections_export_only_configured_topics(self):
        config = normalize_mqtt({"url":"mqtt://test", "enabled":True})
        publisher = MqttOutput(config, [{"id":"east","name":"East"}], "Europe/Berlin")
        for platform in ("home-assistant", "openhab"):
            archive = mqtt_template(platform, "en", "wattmorgen", {"gesamt":"Total", "east":"East"})
            with ZipFile(BytesIO(archive)) as files:
                entries = [line for line in files.read("topics.txt").decode().splitlines() if line.startswith("wattmorgen/")]
                self.assertEqual(len(entries), len(set(entries)))
                for topic in entries:
                    path = topic.removeprefix("wattmorgen/")
                    scope, separator, key = path.partition("/")
                    self.assertTrue(publisher.selected(key.removesuffix("/+"), scope) if separator else publisher.selected(path))
                default_topics = {
                    "forecast/weather/today_kwh", "forecast/weather/remaining_today_kwh",
                    "forecast/weather/tomorrow_kwh", "forecast/weather/current_hour_kwh", "forecast/weather/next_hour_kwh",
                    "forecast/weather/power_now_w", "forecast/weather/peak_today_ms", "forecast/weather/peak_tomorrow_ms",
                    "series/weather_forecast/weather/default/+",
                }
                self.assertEqual(set(entries), {f"wattmorgen/{scope}/{topic}" for scope in ("gesamt", "east")
                                               for topic in default_topics})
        with self.assertRaisesRegex(ValueError, "Keine MQTT-Topics"):
            mqtt_template("openhab", "de", "wattmorgen", {}, disabled_topics=sorted(TOPIC_KEYS - LIVE_TOPIC_KEYS))

    def test_topic_tooltips_add_payload_details_without_reciting_the_group(self):
        topics = {topic["id"]: (group["help"], topic["help"]) for group in mqtt_topics() for topic in group["topics"]}
        for group_help, help_pair in topics.values():
            for group, help_text in zip(group_help, help_pair):
                self.assertTrue(help_text)
                self.assertNotIn(group, help_text)
        self.assertIn("15:00 bis 16:00", topics["forecast/weather/next_hour_kwh"][1][0])
        weather_series = topics["series/weather_forecast/weather/default"][1]
        self.assertIn("Home Assistant oder openHAB", weather_series[0])
        self.assertIn("jeden verfügbaren Folgetag", weather_series[0])
        self.assertIn("Watt", weather_series[0])
        self.assertIn("without live inverter adjustment", weather_series[1])
        self.assertIn("power value w", weather_series[1])


class MqttOutputTest(unittest.TestCase):
    def setUp(self):
        self.broker = normalize_mqtt({"enabled":True, "url":"mqtt://broker:1883",
                                      "prefix":"pv/home", "home_assistant":True})
        self.publisher = MqttOutput({**self.broker, "disabled_topics":[]}, [{"id":"east","name":"East"}], "Europe/Berlin")
        self.at = 1797069600

    def test_broker_validation_and_password_preservation(self):
        previous = {**self.broker, "user":"forecast", "password":"saved"}
        self.assertEqual(normalize_mqtt(mqtt_data({**previous,"password":""},previous))["password"], "saved")
        newer = normalize_mqtt(mqtt_data({**previous,"password":"","url":"mqtt://another"},previous))
        self.assertEqual(newer["password"], "")
        self.assertEqual(mqtt_data({**previous, "user":"another", "password":""},previous)["password"], "")
        for edit in ({"url":"http://broker"}, {"url":"mqtt://user:pass@broker"}, {"prefix":"pv/#"}):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                normalize_mqtt({**self.broker, **edit})

    def test_updating_one_forecast_keeps_other_points_and_scope(self):
        config = normalize_mqtt({**self.broker, "disabled_topics":[], "enabled_live_topics":sorted(LIVE_TOPIC_KEYS)})
        publisher = MqttOutput(config, [{"id":"east","name":"East"}], "Europe/Berlin")
        def point(watts, seconds, scope="east"):
            return Point("ensemble_mean_live", {"scope":scope,"model":"ens_mean_live"},
                         {"w":watts,"ensemble_members":20}, self.at+seconds)

        with patch("mqtt_output.time.time", return_value=self.at):
            publisher.record([point(180.,300), point(320.,600), point(730.,300,"gesamt")])
            publisher.record([point(220.,600)])
            publisher.record([point(250.,300),point(350.,600)],restore=True)
        state = publisher.states["pv/home/east/state/ensemble_mean_live/ens_mean_live/default"]
        self.assertEqual(state[1]["w"],180.)
        series = next(data for topic,data in publisher.series.items() if topic.startswith("pv/home/east/"))
        self.assertEqual([row["w"] for row in series.values()],[180.,220.])
        self.assertTrue(all(row["time"].endswith("Z") for row in series.values()))
        whole_plant = publisher.states["pv/home/gesamt/state/ensemble_mean_live/ens_mean_live/default"]
        self.assertEqual(whole_plant[1]["w"],730.)

    def test_incomplete_influx_points_do_not_expose_merged_old_values(self):
        bounds = Point("weather_forecast_bounds", {}, {"lower_w":80.,"upper_w":180.,"ensemble_members":0}, self.at)
        daily = Point("forecast_daily_by_curve", {}, {"kwh":12.3,"complete":0}, self.at)
        self.assertNotIn("lower_w",packet(bounds))
        self.assertNotIn("upper_w",packet(bounds))
        self.assertNotIn("kwh",packet(daily))

    def test_interval_snapshot_republishes_all_and_advances_states(self):
        state = "pv/home/east/state/ensemble_mean/ens_mean/default"
        with patch("mqtt_output.time.time", return_value=self.at):
            self.publisher.record([Point("ensemble_mean", {"scope":"east","model":"ens_mean"},
                                         {"w":float(offset)}, self.at+offset) for offset in (300, 600)])
        self.assertEqual(self.broker["interval_minutes"], 5)
        self.publisher.snapshot(self.at)
        first = set(self.publisher.dirty)
        self.publisher.dirty.clear()
        self.publisher.snapshot(self.at + 301)
        self.assertEqual(first, set(self.publisher.dirty))
        self.assertEqual(self.publisher.states[state][1]["w"], 600.)

    def test_worker_schedules_every_supported_interval(self):
        for minutes in (1, 5, 15, 30, 60):
            with self.subTest(minutes=minutes):
                publisher = MqttOutput(normalize_mqtt({**self.broker, "interval_minutes":minutes}),
                                       [], "Europe/Berlin")
                publisher.seeded.set()
                period = minutes * 60
                ticks = iter((0, period - 1, period, 2 * period))
                clock = [0]

                def advance(_):
                    clock[0] = next(ticks)
                    if clock[0] == 2 * period:
                        publisher.closed.set()

                with (patch.object(publisher.ready, "wait", side_effect=advance),
                      patch.object(publisher.client, "is_connected", return_value=True),
                      patch.object(publisher, "snapshot") as snapshot,
                      patch("mqtt_output.time.monotonic", side_effect=lambda: clock[0]),
                      patch("mqtt_output.time.time", side_effect=lambda: self.at + clock[0])):
                    publisher.worker()
                self.assertEqual([call.args[0] for call in snapshot.call_args_list],
                                 [self.at, self.at + period, self.at + 2 * period])

    def test_overview_topics_are_individually_configurable_for_every_curve(self):
        disabled = "forecast/weather/power_12h_w"
        config = normalize_mqtt({**self.broker, "disabled_topics":[disabled], "disabled_scopes":["east"],
                                 "enabled_live_topics":["forecast/weather_live/power_12h_w"],
                                 "interval_minutes":1})
        publisher = MqttOutput(config, [{"id":"east","name":"East"}], "Europe/Berlin")
        for curve in CURVE_LABELS:
            self.assertIn(f"forecast/{curve}/power_24h_w", TOPIC_KEYS)
        with self.assertRaises(ValueError):
            normalize_mqtt({**self.broker, "interval_minutes":10})
        with patch("mqtt_output.time.time", return_value=self.at):
            publisher.record([Point("forecast_overview", {"scope":scope, "model":curve},
                                    {"power_12h_w":11., "peak_tomorrow_ms":(self.at+86400)*1000},
                                    self.at)
                              for scope in ("east", "gesamt") for curve in CURVE_LABELS])
        publisher.snapshot(self.at)
        self.assertNotIn(f"pv/home/gesamt/{disabled}", publisher.dirty)
        self.assertIn("pv/home/gesamt/forecast/weather_live/power_12h_w", publisher.dirty)
        self.assertFalse(any("/east/" in topic for topic in publisher.dirty))
        point = publisher.states["pv/home/gesamt/forecast/ens_mean/peak_tomorrow_ms"]
        self.assertEqual(point[1]["unit"], "timestamp")
        self.assertTrue(point[1]["value"].endswith("Z"))

    def test_every_mqtt_heading_and_topic_has_bilingual_help(self):
        groups = mqtt_topics()
        entries = [topic for group in groups for topic in group["topics"]]
        self.assertEqual(len(entries), len(TOPIC_KEYS))
        for item in groups + entries:
            with self.subTest(topic=item.get("id",item["label"][0])):
                self.assertEqual(len(item["help"]), 2)
                self.assertTrue(all(len(text) > 25 for text in item["help"]))

    def test_inverter_adjusted_topics_are_off_even_with_an_old_empty_exclusion_list(self):
        migrated = normalize_mqtt({"enabled":True, "url":"mqtt://broker", "disabled_topics":["metadata"]})
        publisher = MqttOutput(migrated, [], "Europe/Berlin")
        for topic in ("forecast/weather_live/power_now_w", "forecast/ens_mean_live/power_12h_w",
                      "forecast/weather_live_lower/today_kwh", "forecast/weather_live_upper/tomorrow_kwh",
                      "state/weather_forecast_live/weather_live/default", "series/weather_forecast_bounds/weather_live/default",
                      "state/forecast_daily_by_curve/weather_live_upper/default",
                      "series/weather_forecast_live_runs/weather_live/15m", "state/scores/prognose/15m"):
            with self.subTest(topic=topic):
                self.assertIn(topic, LIVE_TOPIC_KEYS)
                self.assertFalse(publisher.selected(topic))
        for topic in ("forecast/weather/power_now_w", "state/actual/ist/default", "status"):
            self.assertTrue(publisher.selected(topic))
        self.assertFalse(publisher.selected("metadata"))
        with self.assertRaises(ValueError):
            normalize_mqtt({**migrated,"enabled_live_topics":["status"]})

    def test_publisher_does_not_emit_benchmark_or_unknown_topics(self):
        points = [
            Point(WEATHER_BENCHMARK, {"model":"ICON-D2","period":"day"}, {"rank":1}, self.at),
            Point(WEATHER_BENCHMARK_OVERVIEW, {"model":"ICON-D2","period":"day"}, {"rank":1}, self.at),
            Point("internal", {"scope":"gesamt"}, {"w":999.}, self.at),
            Point("actual", {"scope":"gesamt","model":"ist"}, {"w":250.}, self.at),
        ]
        for config, expected in ((self.broker, set()),
                                 ({**self.broker,"disabled_topics":[]}, {"pv/home/gesamt/state/actual/ist/default"})):
            with self.subTest(defaults=config is self.broker), patch("mqtt_output.time.time", return_value=self.at):
                publisher = MqttOutput(config, [], "Europe/Berlin")
                publisher.record(points)
                self.assertEqual(set(publisher.states), expected)

    def test_connect_clears_only_the_retained_benchmark_states_and_disabled_topics(self):
        publisher = self.publisher
        reason = SimpleNamespace(is_failure=False)
        with patch.object(publisher.client, "subscribe") as subscribe:
            publisher.connected(publisher.client, None, None, reason, None)
        subscriptions = {topic for call in subscribe.call_args_list for topic, _ in call.args[0]}
        topics = set()
        for measurement in (WEATHER_BENCHMARK, WEATHER_BENCHMARK_OVERVIEW):
            prefix = f"pv/home/gesamt/state/{measurement}"
            self.assertIn(f"{prefix}/#", subscriptions)
            topics.add(f"{prefix}/ICON-D2/default")
            topics.add(f"{prefix}/CHMI ALADIN/ALARO/default")
        for topic in (*topics, "pv/home/gesamt/state/other/default/default",
                      "pv/home/gesamt/state/actual/ist/default"):
            publisher.clear_retained(publisher.client, None, SimpleNamespace(topic=topic, retain=True, payload=b"{}"))
        self.assertEqual(publisher.dirty, dict.fromkeys(topics, ""))

    def test_service_status_is_independent_of_availability_and_forecast_topics(self):
        config = normalize_mqtt({**self.broker, "disabled_topics":["availability"]})
        publisher = MqttOutput(config, [], "Europe/Berlin")
        publisher.update_status(forecast_status="ready", training_status="running", training_percent=75)
        publisher.snapshot(self.at)
        status = json.loads(publisher.dirty["pv/home/status"])
        self.assertEqual(status["service"], "running")
        self.assertEqual(status["training_percent"], 75)
        self.assertNotIn("pv/home/availability", publisher.dirty)
        without_status = MqttOutput(normalize_mqtt({**self.broker, "disabled_topics":["status"]}),
                                    [], "Europe/Berlin")
        without_status.snapshot(self.at)
        self.assertNotIn("pv/home/status", without_status.dirty)
        self.assertIn("pv/home/availability", without_status.dirty)

    def test_discovery_retires_off_selection_configs_without_a_retained_state(self):
        config = normalize_mqtt({**self.broker, "disabled_scopes":["east"]})
        publisher = MqttOutput(config, [{"id":"east","name":"East"}], "Europe/Berlin")
        examples = [
            ("pv/home/gesamt/forecast/weather/today_kwh", "value", False),
            ("pv/home/east/forecast/weather/today_kwh", "value", True),
            ("pv/home/removed/forecast/weather/today_kwh", "value", True),
            ("pv/home/gesamt/state/clear_power/klar/default", "w", True),
            ("pv/home/gesamt/forecast/weather_live/today_kwh", "value", True),
            ("other/gesamt/forecast/weather/today_kwh", "value", False),
        ]
        for state, field, remove in examples:
            with self.subTest(state=state):
                topic = publisher.discovery_topic(state, field)
                message = SimpleNamespace(topic=topic, retain=True, payload=json.dumps({"state_topic":state}).encode())
                publisher.clear_retained(publisher.client, None, message)
                self.assertEqual(topic in publisher.dirty, remove)
        self.assertTrue(all(payload == "" for payload in publisher.dirty.values()))

    def test_discovery_uses_the_same_state_topic_and_keeps_bounds_separate(self):
        topic = "pv/home/east/state/weather_forecast_bounds/weather/default"
        row = (self.at, {"lower_w":80.,"upper_w":180.}, "east", "weather_forecast_bounds", "weather")
        with patch.object(self.publisher.client, "publish") as publish:
            publish.return_value.rc = 0
            self.publisher.discover(topic,row)
            self.publisher.discover(topic,row)
        settings = [json.loads(call.args[1]) for call in publish.call_args_list]
        self.assertEqual(len(settings), 2)
        self.assertTrue(all(item["state_topic"]==topic for item in settings))
        self.assertEqual({item["unit_of_measurement"] for item in settings},{"W"})
        self.assertEqual(len({item["unique_id"] for item in settings}),2)
