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

"""Publish the standard forecast points to an MQTT broker."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import math
import re
from threading import Event, Lock, Thread
import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from paho.mqtt import client as mqtt

from output_config import (ENSEMBLE_MEAN_LIVE, FORECAST_BOUNDS, FORECAST_DAILY, FORECAST_DAILY_CURVES,
                           FORECAST_DAY_AHEAD, FORECAST_LIVE, FORECAST_LIVE_RUNS, FORECAST_POWER, SERIES)
from settings import text


TIMELINES = {FORECAST_POWER, FORECAST_LIVE, FORECAST_BOUNDS, FORECAST_DAILY, FORECAST_DAILY_CURVES,
             FORECAST_LIVE_RUNS, FORECAST_DAY_AHEAD, ENSEMBLE_MEAN_LIVE, "ensemble_mean",
             "clear_power", "clear_daily", "actual", "daily", "scores", "daily_scores", "training"}
NEXT_VALUE = {FORECAST_POWER, FORECAST_LIVE, FORECAST_BOUNDS, "ensemble_mean", ENSEMBLE_MEAN_LIVE, "clear_power"}
TODAY_VALUE = {FORECAST_DAILY, FORECAST_DAILY_CURVES, "clear_daily"}
POWER_SENSORS = {"w", "lower_w", "upper_w"}
ENERGY_SENSORS = {"kwh"}
DISCOVERY_SERIES = NEXT_VALUE | TODAY_VALUE | {"actual", "daily"}


def topic_prefix(value, label):
    value = text(value, label, limit=120)
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*", value):
        raise ValueError(f"{label}: Buchstaben, Zahlen, Punkt, Unterstrich, Bindestrich und Schrägstrich verwenden")
    return value


def normalize_mqtt(data):
    if not isinstance(data, dict):
        raise ValueError("Ungültige MQTT-Einstellungen")
    enabled = data.get("enabled") is True
    if not enabled and not data.get("url"):
        return {"enabled": False}
    endpoint = urlsplit(text(data.get("url", ""), "MQTT-Broker", limit=300))
    if (endpoint.scheme not in ("mqtt", "mqtts") or not endpoint.hostname or endpoint.username is not None
            or endpoint.path not in ("", "/") or endpoint.query or endpoint.fragment or endpoint.port == 0):
        raise ValueError("MQTT-Broker als mqtt://host:1883 oder mqtts://host:8883 angeben")
    user = text(data.get("user",""), "MQTT-Benutzer", optional=True)
    password = text(data.get("password",""), "MQTT-Kennwort", optional=True, limit=500)
    if password and not user:
        raise ValueError("Für das MQTT-Kennwort einen Benutzer angeben")
    return {"enabled":enabled, "url":f"{endpoint.scheme}://{endpoint.netloc}", "user":user, "password":password,
            "prefix":topic_prefix(data.get("prefix","wattmorgen"), "MQTT-Topic-Präfix"),
            "home_assistant":data.get("home_assistant") is True,
            "discovery_prefix":topic_prefix(data.get("discovery_prefix","homeassistant"), "Home Assistant Discovery-Präfix")}


def mqtt_client(config):
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    endpoint = urlsplit(config["url"])
    if config["user"]:
        client.username_pw_set(config["user"], config["password"])
    tls = endpoint.scheme == "mqtts"
    if tls:
        client.tls_set()
    return client, endpoint.hostname, endpoint.port or (8883 if tls else 1883)


def check_connection(config):
    client, host, port = mqtt_client(config)
    answered = Event()
    result = []

    def received(client, userdata, flags, reason, properties):
        result.append(reason)
        answered.set()

    client.on_connect = received
    client.connect_async(host, port, keepalive=25)
    client.loop_start()
    try:
        if not answered.wait(8):
            raise ValueError("Keine Verbindung zum MQTT-Broker")
        if result[0].is_failure:
            raise ValueError(f"MQTT-Broker hat die Anmeldung abgelehnt ({result[0]})")
    finally:
        client.disconnect()
        client.loop_stop()


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")


def packet(point):
    values = {key:value for key,value in point.fields.items() if not isinstance(value,float) or math.isfinite(value)}
    return {"time":stamp(point.timestamp), **values}


class MqttOutput:
    def __init__(self, config, strings, tz):
        self.config = config
        self.zone = ZoneInfo(tz)
        self.scopes = {"gesamt":"Gesamtanlage", **{row["id"]:row["name"] for row in strings}}
        self.prefix = config["prefix"]
        self.client, self.host, self.port = mqtt_client(config)
        self.client.max_inflight_messages_set(20)
        self.client.max_queued_messages_set(150)
        self.client.will_set(f"{self.prefix}/availability", "offline", qos=1, retain=True)
        self.client.on_connect = self.connected
        self.ready = Event()
        self.closed = Event()
        self.lock = Lock()
        self.series = defaultdict(dict)
        self.states = {}
        self.dirty = {}
        self.discovered = set()
        self.thread = Thread(target=self.worker, daemon=True)

    def start(self):
        self.client.connect_async(self.host, self.port, keepalive=40)
        self.client.loop_start()
        self.thread.start()

    def connected(self, client, userdata, flags, reason, properties):
        if reason.is_failure:
            logging.warning("MQTT-Broker hat die Anmeldung abgelehnt (%s)", reason)
            return
        with self.lock:
            self.dirty.update(dict.fromkeys([*self.series, *self.states]))
        client.publish(f"{self.prefix}/availability", "online", qos=1, retain=True)
        client.publish(f"{self.prefix}/metadata", self.encode({
            "schema":1, "timezone":str(self.zone), "scopes":self.scopes,
            "state_topic":self.prefix+"/<scope>/state/<measurement>/<model>/<lead>",
            "series_topic":self.prefix+"/<scope>/series/<measurement>/<model>/<lead>/<date>",
            "units":{"w":"W", "lower_w":"W", "upper_w":"W", "kwh":"kWh"},
        }), qos=1, retain=True)
        self.ready.set()

    @staticmethod
    def encode(data):
        return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",",":"))

    def record(self, points):
        now = int(time.time())
        today = datetime.fromtimestamp(now,self.zone).date().isoformat()
        next_states = {}
        with self.lock:
            for point in points:
                scope = point.tags.get("scope","gesamt")
                model = point.tags.get("model",point.tags.get("source","default"))
                lead = point.tags.get("lead","default")
                measurement = point.measurement
                address = f"{measurement}/{model}/{lead}"
                data = packet(point)
                is_next = measurement in NEXT_VALUE
                local_day = datetime.fromtimestamp(point.timestamp,self.zone).date().isoformat()
                if measurement in TIMELINES and local_day >= today:
                    topic = f"{self.prefix}/{scope}/series/{address}/{local_day}"
                    self.series[topic][point.timestamp] = data
                    self.dirty[topic] = None
                if is_next and point.timestamp < now:
                    continue
                if measurement in TODAY_VALUE and local_day != today:
                    continue
                topic = f"{self.prefix}/{scope}/state/{address}"
                previous = next_states.get(topic)
                if previous is None or (point.timestamp <= previous[0] if is_next else point.timestamp >= previous[0]):
                    next_states[topic] = (point.timestamp, data, scope, measurement, model)
            for topic, row in next_states.items():
                previous = self.states.get(topic)
                if previous is not None:
                    if row[3] in NEXT_VALUE and now <= previous[0] < row[0]:
                        continue
                    if row[3] not in NEXT_VALUE and row[0] < previous[0]:
                        continue
                if row != previous:
                    self.states[topic] = row
                    self.dirty[topic] = None
        self.ready.set()

    def discover(self, topic, row):
        _, data, scope, measurement, model = row
        if not self.config["home_assistant"] or measurement not in DISCOVERY_SERIES:
            return
        label = SERIES[measurement][0]
        for field in sorted((POWER_SENSORS | ENERGY_SENSORS) & data.keys()):
            identifier = hashlib.sha256(f"{topic}/{field}".encode()).hexdigest()[:20]
            if identifier in self.discovered:
                continue
            unit, classification = ("W","power") if field in POWER_SENSORS else ("kWh","energy")
            variant = f" · {model}" if measurement in (FORECAST_BOUNDS, FORECAST_DAILY_CURVES, "daily") else ""
            label_field = {"lower_w":" · Untergrenze","upper_w":" · Obergrenze"}.get(field,"")
            discovery = {"name":label+variant+label_field, "unique_id":f"wattmorgen_{identifier}",
                         "state_topic":topic, "value_template":"{{ value_json."+field+" | default(none) }}",
                         "availability_topic":f"{self.prefix}/availability", "device_class":classification,
                         "unit_of_measurement":unit, "device":{"identifiers":[f"{self.prefix}/{scope}"],
                         "name":f"Wattmorgen · {self.scopes.get(scope,scope)}", "manufacturer":"Wattmorgen"}}
            config_topic = f"{self.config['discovery_prefix']}/sensor/wattmorgen_{identifier}/config"
            if self.client.publish(config_topic, self.encode(discovery), qos=1, retain=True).rc == mqtt.MQTT_ERR_SUCCESS:
                self.discovered.add(identifier)

    def worker(self):
        while not self.closed.is_set():
            self.ready.wait(1)
            self.ready.clear()
            if not self.client.is_connected():
                continue
            today = datetime.now(self.zone).date().isoformat()
            with self.lock:
                for topic in list(self.series):
                    if topic.rsplit("/",1)[1] < today:
                        self.series.pop(topic)
                        self.dirty[topic] = None
                topics = list(self.dirty)[:60]
            for topic in topics:
                with self.lock:
                    self.dirty.pop(topic, None)
                    series = self.series.get(topic)
                    state = self.states.get(topic)
                    values = list(series.values()) if series is not None else None
                if values is not None:
                    values.sort(key=lambda row:row["time"])
                    payload = self.encode({"schema":1, "date":topic.rsplit("/",1)[1], "points":values})
                else:
                    payload = self.encode(state[1]) if state is not None else ""
                result = self.client.publish(topic, payload, qos=1, retain=True)
                if result.rc != mqtt.MQTT_ERR_SUCCESS:
                    with self.lock:
                        self.dirty[topic] = None
                    break
                if state:
                    self.discover(topic, state)

    def close(self):
        self.closed.set()
        self.ready.set()
        self.thread.join(timeout=3)
        if self.client.is_connected():
            try:
                self.client.publish(f"{self.prefix}/availability","offline",qos=1,retain=True).wait_for_publish(2)
            except (OSError, RuntimeError):
                pass
        self.client.disconnect()
        self.client.loop_stop()
