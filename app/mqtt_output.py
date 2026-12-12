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

from mqtt_topics import DEFAULT_DISABLED_TOPICS, LIVE_TOPIC_KEYS, LEADS, MODELS, NEXT_VALUE, TIMELINES, TODAY_VALUE, TOPIC_KEYS
from output_config import (CURVE_LABELS, FORECAST_BOUNDS, FORECAST_DAILY_CURVES, FORECAST_OVERVIEW, OVERVIEW_FIELDS,
                           SERIES, WEATHER_BENCHMARK, WEATHER_BENCHMARK_OVERVIEW)
from outputs import Point
from settings import quoted, text
from version import VERSION


POWER_SENSORS = {"w", "lower_w", "upper_w"}
ENERGY_SENSORS = {"kwh"}
DISCOVERY_SERIES = NEXT_VALUE | TODAY_VALUE | {"actual", "daily"}
BENCHMARK_MEASUREMENTS = (WEATHER_BENCHMARK, WEATHER_BENCHMARK_OVERVIEW)
INTERVALS = (1, 5, 15, 30, 60)
UNITS = {**{field:"W" for field in POWER_SENSORS}, "kwh":"kWh"}


def topic_prefix(value, label):
    value = text(value, label, limit=120)
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*", value):
        raise ValueError(f"{label}: Buchstaben, Zahlen, Punkt, Unterstrich, Bindestrich und Schrägstrich verwenden")
    return value


def broker_url(value):
    endpoint = urlsplit(text(value, "MQTT-Broker", limit=300))
    if (endpoint.scheme not in ("mqtt", "mqtts") or not endpoint.hostname or endpoint.username is not None
            or endpoint.path not in ("", "/") or endpoint.query or endpoint.fragment or endpoint.port == 0):
        raise ValueError("MQTT-Broker als mqtt://host:1883 oder mqtts://host:8883 angeben")
    return endpoint


def disabled_topic_keys(config):
    return set(config["disabled_topics"]) | (LIVE_TOPIC_KEYS - set(config["enabled_live_topics"]))


def normalize_mqtt(data):
    if not isinstance(data, dict):
        raise ValueError("Ungültige MQTT-Einstellungen")
    enabled = data.get("enabled") is True
    interval = data.get("interval_minutes", 5)
    if type(interval) is not int or interval not in INTERVALS:
        raise ValueError("MQTT-Intervall muss 1, 5, 15, 30 oder 60 Minuten sein")
    disabled = data.get("disabled_topics", DEFAULT_DISABLED_TOPICS)
    if not isinstance(disabled, list) or any(not isinstance(key, str) or key not in TOPIC_KEYS for key in disabled):
        raise ValueError("Unbekanntes MQTT-Topic")
    live = data.get("enabled_live_topics", [])
    if not isinstance(live, list) or any(not isinstance(key, str) or key not in LIVE_TOPIC_KEYS for key in live):
        raise ValueError("Unbekanntes MQTT-Topic mit WR-Livekorrektur")
    scopes = data.get("disabled_scopes", [])
    if not isinstance(scopes, list) or any(not isinstance(scope, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", scope)
                                           for scope in scopes):
        raise ValueError("Ungültige MQTT-Dachfläche")
    options = {"enabled":enabled, "interval_minutes":interval, "disabled_topics":sorted(set(disabled) - LIVE_TOPIC_KEYS),
               "enabled_live_topics":sorted(set(live)),
               "disabled_scopes":sorted(set(scopes))}
    if not enabled and not data.get("url"):
        return options
    endpoint = broker_url(data.get("url", ""))
    user = text(data.get("user",""), "MQTT-Benutzer", optional=True)
    password = text(data.get("password",""), "MQTT-Kennwort", optional=True, limit=500)
    if password and not user:
        raise ValueError("Für das MQTT-Kennwort einen Benutzer angeben")
    return {**options, "url":f"{endpoint.scheme}://{endpoint.netloc}", "user":user, "password":password,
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
    if point.measurement == FORECAST_BOUNDS and not values.get("ensemble_members"):
        values.pop("lower_w",None)
        values.pop("upper_w",None)
    if point.measurement == FORECAST_DAILY_CURVES and not values.get("complete"):
        values.pop("kwh",None)
    return {"time":stamp(point.timestamp), **values}


def mqtt_identity(config):
    if config.get("enabled"):
        return config["url"], config["prefix"], config["discovery_prefix"]
    return None


def retire_retained(config, scopes, *, values):
    """Remove retained Wattmorgen messages from one retired connection."""
    client, host, port = mqtt_client(config)
    prefix = config["prefix"]
    discovery_root = config["discovery_prefix"] + "/sensor/wattmorgen_"
    candidates = set()
    changed = Event()
    subscribed = Event()
    failure = []
    filters = [(config["discovery_prefix"]+"/sensor/+/config",1)]
    if values:
        filters += [(f"{prefix}/{scope}/#",1) for scope in scopes]
        filters += [(f"{prefix}/{key}",1) for key in ("status", "availability", "metadata")]

    def connect(peer, _, flags, reason, properties):
        if reason.is_failure:
            failure.append(str(reason))
            subscribed.set()
        else:
            peer.subscribe(filters)

    def acknowledge(peer, _, mid, reasons, properties):
        failure.extend(str(reason) for reason in reasons if reason.is_failure)
        subscribed.set()

    def received(peer, _, message):
        if not message.retain or not message.payload:
            return
        if message.topic.startswith(discovery_root):
            try:
                state = json.loads(message.payload)["state_topic"]
            except (ValueError, KeyError, TypeError):
                return
            if not isinstance(state, str) or not state.startswith(prefix + "/"):
                return
            fields = {*UNITS, "value"}
            if not any(message.topic == discovery_root + hashlib.sha256(f"{state}/{field}".encode()).hexdigest()[:20]
                       + "/config" for field in fields):
                return
        elif not values:
            return
        else:
            scope, delimiter, key = message.topic[len(prefix)+1:].partition("/")
            family = key.rsplit("/", 1)[0] if key.startswith("series/") else key
            if delimiter and (scope not in scopes or family not in TOPIC_KEYS):
                return
            if not delimiter and scope not in ("status", "availability", "metadata"):
                return
        candidates.add(message.topic)
        changed.set()

    client.on_connect = connect
    client.on_subscribe = acknowledge
    client.on_message = received
    client.connect_async(host, port, keepalive=20)
    client.loop_start()
    try:
        if not subscribed.wait(5) or failure:
            raise OSError("Alter MQTT-Broker hat die Bereinigung nicht bestätigt")
        until = time.monotonic() + 2
        while time.monotonic() < until and changed.wait(.45):
            changed.clear()
        removed = tuple(candidates)
        for start in range(0, len(removed), 40):
            acknowledgements = [client.publish(topic, "", qos=1, retain=True) for topic in removed[start:start+40]]
            for result in acknowledgements:
                result.wait_for_publish(3)
                if not result.is_published():
                    raise OSError("Alter MQTT-Broker hat das Entfernen nicht bestätigt")
        return len(removed)
    finally:
        client.disconnect()
        client.loop_stop()


class MqttOutput:
    def __init__(self, config, strings, tz):
        self.config = config
        self.zone = ZoneInfo(tz)
        self.scopes = {"gesamt":"Gesamtanlage", **{row["id"]:row["name"] for row in strings}}
        self.prefix = config["prefix"]
        self.disabled = disabled_topic_keys(config)
        self.disabled_scopes = set(config["disabled_scopes"])
        self.interval = config["interval_minutes"] * 60
        self.client, self.host, self.port = mqtt_client(config)
        self.client.max_inflight_messages_set(20)
        self.client.max_queued_messages_set(150)
        if self.selected("availability"):
            self.client.will_set(f"{self.prefix}/availability", "offline", qos=1, retain=True)
        self.client.on_connect = self.connected
        self.client.on_disconnect = self.disconnected
        self.client.on_message = self.clear_retained
        self.ready = Event()
        self.closed = Event()
        self.seeded = Event()
        self.reconnected = Event()
        self.lock = Lock()
        self.series = defaultdict(dict)
        self.states = {}
        self.dirty = {}
        self.discovered = set()
        self.status = {"forecast_status":"waiting", "training_status":"unknown"}
        self.thread = Thread(target=self.worker, daemon=True)

    def selected(self, key, scope=None):
        return (key in TOPIC_KEYS and key not in self.disabled
                and (scope is None or scope in self.scopes and scope not in self.disabled_scopes))

    def update_status(self, **fields):
        if self.selected("status"):
            with self.lock:
                self.status.update(fields)

    def status_payload(self, now, service):
        return self.encode({"time":stamp(now), "service":service, "version":VERSION, **self.status})

    def start(self, read=None, weather_days=0, clear_days=0):
        self.client.connect_async(self.host, self.port, keepalive=40)
        self.client.loop_start()
        self.thread.start()
        if read is not None:
            Thread(target=self.seed, args=(read, weather_days, clear_days), daemon=True).start()
        else:
            self.seeded.set()

    def connected(self, client, userdata, flags, reason, properties):
        if reason.is_failure:
            logging.warning("MQTT-Broker hat die Anmeldung abgelehnt (%s)", reason)
            return
        self.discovered.clear()
        # Clear retired benchmark states even before a large forecast is restored.
        discovery_prefix = self.config["discovery_prefix"]
        client.subscribe([(f"{self.prefix}/gesamt/state/{measurement}/#",1) for measurement in BENCHMARK_MEASUREMENTS]
                         + [(f"{discovery_prefix}/sensor/+/config",1)])
        follow = []
        for key in sorted(self.disabled):
            if "/" not in key:
                client.publish(f"{self.prefix}/{key}", "", qos=1, retain=True)
            else:
                suffix = "/+" if key.startswith("series/") else ""
                follow.append(f"{self.prefix}/+/{key}{suffix}")
        follow.extend(f"{self.prefix}/{scope}/#" for scope in sorted(self.disabled_scopes))
        if follow:
            client.subscribe([(topic,1) for topic in follow])
        logging.getLogger("wattmorgen.mqtt").info("Mit Broker verbunden")
        self.reconnected.set()
        self.ready.set()

    def disconnected(self, client, userdata, flags, reason, properties):
        if not self.closed.is_set():
            logging.getLogger("wattmorgen.mqtt").warning("MQTT-Verbindung unterbrochen (%s) · Wiederverbindung folgt", reason)

    def clear_retained(self, client, userdata, message):
        if not message.retain or not message.payload:
            return
        discovery_root = self.config["discovery_prefix"] + "/sensor/wattmorgen_"
        if message.topic.startswith(discovery_root):
            self.clear_discovery(message)
            return
        scope, _, suffix = message.topic[len(self.prefix)+1:].partition("/")
        key = suffix.rsplit("/", 1)[0] if suffix.startswith("series/") else suffix
        channel, _, address = suffix.partition("/")
        retired_benchmark = (scope == "gesamt" and channel == "state"
                             and address.partition("/")[0] in BENCHMARK_MEASUREMENTS)
        if not retired_benchmark and (key not in TOPIC_KEYS or self.selected(key, scope)):
            return
        with self.lock:
            self.dirty[message.topic] = ""
            if retired_benchmark:
                logging.getLogger("wattmorgen.mqtt").info("Veralteten Benchmark-Eintrag beim Broker gefunden")
            if not retired_benchmark and channel in ("state", "forecast"):
                fields = {"value"} if suffix.startswith("forecast/") else POWER_SENSORS | ENERGY_SENSORS
                for field in fields:
                    self.dirty[self.discovery_topic(message.topic, field)] = None
        self.ready.set()

    def clear_discovery(self, message):
        try:
            state = json.loads(message.payload)["state_topic"]
        except (ValueError, KeyError, TypeError):
            return
        if not isinstance(state, str) or not state.startswith(self.prefix + "/"):
            return
        if not any(message.topic == self.discovery_topic(state, field) for field in {*UNITS, "value"}):
            return
        scope, _, key = state[len(self.prefix)+1:].partition("/")
        if self.config["home_assistant"] and self.selected(key, scope):
            return
        with self.lock:
            self.dirty[message.topic] = ""
        self.ready.set()

    def discovery_topic(self, topic, field):
        identifier = hashlib.sha256(f"{topic}/{field}".encode()).hexdigest()[:20]
        return f"{self.config['discovery_prefix']}/sensor/wattmorgen_{identifier}/config"

    @staticmethod
    def encode(data):
        return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",",":"))

    def record(self, points, *, restore=False):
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
                if scope in self.disabled_scopes:
                    continue
                data = packet(point)
                if measurement == FORECAST_OVERVIEW:
                    for field, (_, _, unit) in OVERVIEW_FIELDS.items():
                        key = f"forecast/{model}/{field}"
                        if model not in CURVE_LABELS or not self.selected(key, scope):
                            continue
                        value = point.fields.get(field)
                        if unit == "timestamp" and value is not None:
                            value = stamp(value / 1000)
                        payload = {"time":data["time"], "value":value, "unit":unit}
                        next_states[f"{self.prefix}/{scope}/{key}"] = (
                            point.timestamp, payload, scope, FORECAST_OVERVIEW, f"{model}/{field}")
                    continue
                is_next = measurement in NEXT_VALUE
                local_day = datetime.fromtimestamp(point.timestamp,self.zone).date().isoformat()
                state_enabled = self.selected(f"state/{address}", scope)
                if (measurement in TIMELINES and local_day >= today
                        and (self.selected(f"series/{address}", scope)
                             or ((is_next or measurement in TODAY_VALUE) and state_enabled))):
                    topic = f"{self.prefix}/{scope}/series/{address}/{local_day}"
                    if not restore or point.timestamp not in self.series[topic]:
                        self.series[topic][point.timestamp] = data
                if not state_enabled:
                    continue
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
                    if restore and previous[0]==row[0]:
                        continue
                    if row[3] in NEXT_VALUE and now <= previous[0] < row[0]:
                        continue
                    if row[3] not in NEXT_VALUE and row[0] < previous[0]:
                        continue
                if row != previous:
                    self.states[topic] = row

    def seed_queries(self, day, days, clear_days):
        scopes = sorted(self.scopes.keys() - self.disabled_scopes)
        if not scopes:
            return

        def match(tag, values):
            options = [f'{quoted(tag)} = {quoted(value, chr(39))}' for value in values]
            return "(" + " OR ".join(options) + ")"

        def midnight(offset):
            return int(datetime.combine(day + timedelta(days=offset), datetime.min.time(), self.zone).timestamp())

        scoped = match("scope", scopes)
        total = "gesamt" in scopes
        for measurement in (*MODELS, FORECAST_OVERVIEW):
            if measurement == FORECAST_OVERVIEW:
                models = [curve for curve in CURVE_LABELS
                          if any(self.selected(f"forecast/{curve}/{field}") for field in OVERVIEW_FIELDS)]
                if not models:
                    continue
                model_filter = match("model", models)
                tail = f'AND {scoped} AND {model_filter} GROUP BY "scope","model" ORDER BY time DESC LIMIT 1'
            else:
                models = [model for model in MODELS[measurement]
                          if any(self.selected(f"{channel}/{measurement}/{model}/{lead}")
                                 for channel in ("state", "series") for lead in LEADS.get(measurement, ("default",)))]
                if not models or measurement in ("source_status", "daily_scores") and not total:
                    continue
                if measurement == "training":
                    yield measurement, f'SELECT * FROM "training" WHERE {scoped} GROUP BY "scope" ORDER BY time DESC LIMIT 1'
                    continue
                if measurement == "source_status":
                    yield measurement, 'SELECT * FROM "source_status" GROUP BY "source" ORDER BY time DESC LIMIT 1'
                    continue
                model_filter = match("model", models)
                tail = f"AND {model_filter}" if measurement == "daily_scores" else f"AND {scoped} AND {model_filter}"
            policy = SERIES[measurement][1]
            name = (f'"{policy}".' if policy else "") + f'"{measurement}"'
            horizon = (clear_days if measurement.startswith("clear_") else days) + 1
            for offset in range(0, horizon, 7):
                yield measurement, (f"SELECT * FROM {name} WHERE time >= {midnight(offset)}s "
                                    f"AND time < {midnight(min(horizon, offset + 7))}s {tail}")

    def seed(self, read, days, clear_days):
        """Restore only selected topic families and keep long queries bounded."""
        try:
            for measurement, statement in self.seed_queries(datetime.now(self.zone).date(), days, clear_days):
                if self.closed.is_set():
                    return
                known_fields = {"age_min", "image_time_s"} if measurement == "source_status" else set(SERIES[measurement][2:])
                try:
                    for group in read(statement):
                        points = []
                        for values in group.get("values", []):
                            row = dict(zip(group["columns"], values))
                            fields = {key:value for key,value in row.items() if key in known_fields and value is not None}
                            tags = {**group.get("tags",{}),
                                    **{key:row[key] for key in ("scope","model","lead","source") if row.get(key)}}
                            points.append(Point(measurement,tags,fields,row["time"]))
                        self.record(points,restore=True)
                except (OSError,ValueError,RuntimeError,KeyError) as error:
                    logging.warning("Gespeicherte MQTT-Reihe %s konnte nicht geladen werden: %s", measurement, error)
        finally:
            self.seeded.set()
            self.ready.set()
        logging.getLogger("wattmorgen.mqtt").info("Ausgewählte Prognosereihen geladen")

    def discover(self, topic, row):
        _, data, scope, measurement, model = row
        if not self.config["home_assistant"]:
            return
        if measurement == FORECAST_OVERVIEW:
            curve, key = model.split("/")
            label, _, unit = OVERVIEW_FIELDS[key]
            sensor_fields = {"value":(f"{label} · {CURVE_LABELS[curve][0]}", unit)}
        elif measurement in DISCOVERY_SERIES:
            variant = f" · {model}" if measurement in (FORECAST_BOUNDS, FORECAST_DAILY_CURVES, "daily") else ""
            field_labels = {"lower_w":" · Untergrenze", "upper_w":" · Obergrenze"}
            sensor_fields = {field:(SERIES[measurement][0]+variant+field_labels.get(field,""), unit)
                             for field,unit in UNITS.items() if field in data}
        else:
            return
        for field, (label, unit) in sensor_fields.items():
            identifier = hashlib.sha256(f"{topic}/{field}".encode()).hexdigest()[:20]
            if identifier in self.discovered:
                continue
            classification = {"W":"power","kWh":"energy","timestamp":"timestamp"}[unit]
            discovery = {"name":label, "unique_id":f"wattmorgen_{identifier}",
                         "state_topic":topic, "value_template":"{{ value_json."+field+" | default(none) }}",
                         "device_class":classification, "device":{"identifiers":[f"{self.prefix}/{scope}"],
                         "name":f"Wattmorgen · {self.scopes.get(scope,scope)}", "manufacturer":"Wattmorgen"}}
            if self.selected("availability"):
                discovery["availability_topic"] = f"{self.prefix}/availability"
            if unit != "timestamp":
                discovery["unit_of_measurement"] = unit
            config_topic = self.discovery_topic(topic, field)
            if self.client.publish(config_topic, self.encode(discovery), qos=1, retain=True).rc == mqtt.MQTT_ERR_SUCCESS:
                self.discovered.add(identifier)

    def snapshot(self, now):
        """Queue every populated selected topic and advance next-slot states."""
        today = datetime.fromtimestamp(now,self.zone).date().isoformat()
        next_states = {}
        for topic, rows in list(self.series.items()):
            scope, _, measurement, model, lead, day = topic[len(self.prefix)+1:].split("/")
            address = f"{measurement}/{model}/{lead}"
            if day < today:
                self.series.pop(topic)
                self.dirty[topic] = None
            elif self.selected(f"series/{address}", scope):
                self.dirty[topic] = None
            if day >= today and measurement in NEXT_VALUE and self.selected(f"state/{address}", scope):
                upcoming = min((stamp for stamp in rows if stamp >= now), default=None)
                if upcoming is not None:
                    state_topic = f"{self.prefix}/{scope}/state/{address}"
                    if state_topic not in next_states or upcoming < next_states[state_topic][0]:
                        next_states[state_topic] = (upcoming, rows[upcoming], scope, measurement, model)
            if day == today and measurement in TODAY_VALUE and self.selected(f"state/{address}", scope):
                stamp_today = max(rows)
                next_states[f"{self.prefix}/{scope}/state/{address}"] = (
                    stamp_today, rows[stamp_today], scope, measurement, model)
        for topic, row in list(self.states.items()):
            if ((row[3] in NEXT_VALUE and row[0] < now)
                    or (row[3] in TODAY_VALUE and datetime.fromtimestamp(row[0],self.zone).date().isoformat() != today)):
                self.states.pop(topic)
                self.dirty[topic] = None
        self.states.update(next_states)
        self.dirty.update(dict.fromkeys(self.states))
        if self.selected("availability"):
            self.dirty[f"{self.prefix}/availability"] = "online"
        if self.selected("status"):
            self.dirty[f"{self.prefix}/status"] = self.status_payload(now, "running")
        if self.selected("metadata"):
            self.dirty[f"{self.prefix}/metadata"] = self.encode({
                "schema":1, "timezone":str(self.zone), "scopes":self.scopes,
                "interval_minutes":self.config["interval_minutes"],
                "state_topic":self.prefix+"/<scope>/state/<measurement>/<model>/<lead>",
                "series_topic":self.prefix+"/<scope>/series/<measurement>/<model>/<lead>/<date>",
                "forecast_topic":self.prefix+"/<scope>/forecast/<curve>/<metric>",
                "status_topic":self.prefix+"/status" if self.selected("status") else None,
                "units":UNITS,
            })

    def worker(self):
        next_publish = 0.0
        last_warning = float("-inf")
        snapshot_pending = False
        logger = logging.getLogger("wattmorgen.mqtt")
        while not self.closed.is_set():
            self.ready.wait(0.2 if self.dirty else 1)
            self.ready.clear()
            if not self.client.is_connected():
                continue
            seeded = self.seeded.is_set()
            with self.lock:
                if seeded and (self.reconnected.is_set() or time.monotonic() >= next_publish):
                    self.snapshot(int(time.time()))
                    snapshot_pending = True
                    logger.info("MQTT-Ausgabe vorbereitet · %s Topics", len(self.dirty))
                    self.reconnected.clear()
                    next_publish = time.monotonic() + self.interval
                topics = list(self.dirty)[:60]
            for topic in topics:
                with self.lock:
                    explicit = self.dirty.pop(topic, None)
                    parts = topic[len(self.prefix)+1:].split("/")
                    series = (self.series.get(topic) if explicit != "" and len(parts) == 6 and
                              self.selected("/".join(parts[1:-1]), parts[0]) else None)
                    state = self.states.get(topic) if explicit != "" else None
                    values = list(series.values()) if series is not None else None
                if values is not None:
                    values.sort(key=lambda row:row["time"])
                    payload = self.encode({"schema":1, "date":topic.rsplit("/",1)[1], "points":values})
                else:
                    payload = self.encode(state[1]) if state is not None else explicit or ""
                result = self.client.publish(topic, payload, qos=1, retain=True)
                if result.rc != mqtt.MQTT_ERR_SUCCESS:
                    with self.lock:
                        self.dirty[topic] = explicit
                    if time.monotonic() - last_warning >= 30:
                        logger.warning("MQTT meldet %s · erneuter Versand folgt", result.rc)
                        last_warning = time.monotonic()
                    break
                if state:
                    self.discover(topic, state)
            if snapshot_pending and not self.dirty:
                logger.info("MQTT-Ausgabe an Client übergeben")
                snapshot_pending = False

    def close(self):
        self.closed.set()
        self.ready.set()
        self.thread.join(timeout=3)
        if self.client.is_connected() and self.selected("status"):
            try:
                self.client.publish(f"{self.prefix}/status", self.status_payload(int(time.time()),"stopped"),
                                    qos=1, retain=True).wait_for_publish(2)
            except (OSError, RuntimeError):
                pass
        if self.client.is_connected() and self.selected("availability"):
            try:
                self.client.publish(f"{self.prefix}/availability","offline",qos=1,retain=True).wait_for_publish(2)
            except (OSError, RuntimeError):
                pass
        self.client.disconnect()
        self.client.loop_stop()
