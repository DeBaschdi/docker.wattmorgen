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

"""Build home automation imports from the same selection as the MQTT publisher."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from textwrap import dedent
from zipfile import ZIP_DEFLATED, ZipFile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from mqtt_output import DISCOVERY_SERIES, broker_url, disabled_topic_keys, normalize_mqtt, topic_prefix
from mqtt_topics import DEFAULT_DISABLED_TOPICS, mqtt_topics
from output_config import OVERVIEW_FIELDS, SERIES, integer
from settings import text


ROOT = Path(__file__).resolve().parent.parent
GUIDE_DIR = ROOT if (ROOT / "ADMIN.md").is_file() else ROOT / "docs"
LICENSE = ROOT / "LICENSE" if GUIDE_DIR == ROOT else Path("/usr/share/doc/pv-prognose/LICENSE")
PLATFORMS = {"openhab": "openHAB", "home-assistant": "Home Assistant"}
GUIDES = {"de": "ADMIN_de.md", "en": "ADMIN.md"}
POWER = {"w", "lower_w", "upper_w", "predicted_w", "actual_w", "abs_error_w"}
ENERGY = {"kwh", "error_kwh", "abs_error_kwh"}
NUMBERS = POWER | ENERGY | {"training_days", "training_periods", "training_minutes", "age_min"}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def notice_lines(notice, prefix):
    return "\n".join(f"{prefix} {line}".rstrip() for line in notice.splitlines()) + "\n\n"


@dataclass(frozen=True)
class Topic:
    key: str
    address: str
    label: str
    scope: str | None

    @property
    def series(self):
        return self.key.startswith("series/")

    @property
    def measurement(self):
        return self.key.split("/")[1] if "/" in self.key else self.key

    @property
    def fields(self):
        if self.key.startswith("forecast/"):
            return [("value", OVERVIEW_FIELDS[self.key.rsplit("/", 1)[1]][2])]
        names = {
            "availability": ("",), "status": ("service", "forecast_status", "training_status"),
            "metadata": ("schema",), "source_status": ("age_min",),
        }.get(self.measurement)
        if names is None:
            names = tuple(field for field in SERIES[self.measurement][2:] if field in NUMBERS)
        return [(field, "W" if field in POWER else "kWh" if field in ENERGY else
                 "min" if field in {"age_min", "training_minutes"} else "") for field in names]

    def identifier(self, field=""):
        return sha256(f"{self.address}/{field}".encode()).hexdigest()[:20]


def selected_topics(prefix, scopes, config, language):
    if not isinstance(scopes, dict) or len(scopes) > 101:
        raise ValueError("Ungültige MQTT-Dachfläche")
    labels = {}
    for scope, label in scopes.items():
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,49}", scope):
            raise ValueError("Ungültige MQTT-Dachfläche")
        labels[scope] = text(label, "Name der Dachfläche", limit=120)
    disabled = disabled_topic_keys(config)
    index = 0 if language == "de" else 1
    for group in mqtt_topics():
        for entry in group["topics"]:
            key = entry["id"]
            if key in disabled:
                continue
            label = " · ".join((group["label"][index], entry["label"][index]))
            if "/" not in key:
                yield Topic(key, f"{prefix}/{key}", entry["label"][index], None)
                continue
            whole_site = key.split("/")[1] in ("source_status", "daily_scores")
            suffix = "/+" if key.startswith("series/") else ""
            for scope, name in labels.items():
                if scope in config["disabled_scopes"] or (whole_site and scope != "gesamt"):
                    continue
                yield Topic(key, f"{prefix}/{scope}/{key}{suffix}", f"{name} · {label}", scope)


def home_assistant_files(topics, guide, weather_days, clear_days, discovery):
    sensors, supplemental, blocks, chart_files = [], [], [], {}
    series_template = re.search(r"(?ms)^<!-- mqtt-example: series -->\n\n```yaml\ntemplate:\n(.*?)^```$", guide)
    if series_template is None:
        raise RuntimeError("Missing Home Assistant daily-series template")
    availability = next((topic.address for topic in topics if topic.key == "availability"), None)
    for topic in topics:
        scope = topic.scope or "service"
        if topic.series:
            identifier = f"wattmorgen_series_{topic.identifier()}"
            days = clear_days if topic.measurement in ("clear_power", "clear_daily") else weather_days
            block = (series_template[1].replace("wattmorgen/gesamt/series/weather_forecast/weather/default/+", topic.address)
                     .replace("Wattmorgen weather chart", json.dumps(topic.label, ensure_ascii=False))
                     .replace("wattmorgen_weather_chart", identifier)
                     .replace("timedelta(days=6)", f"timedelta(days={days})"))
            blocks.append(block)
            chart_files[f"charts/{scope}-{topic.key.split('/')[1]}-{topic.key.split('/')[2]}-{topic.key.split('/')[3]}.yaml"] = encoded({
                "type": "custom:apexcharts-card", "header": {"show": True, "title": topic.label},
                "graph_span": f"{days + 1}d", "span": {"start": "day"},
                "series": [{
                    "entity": f"sensor.{identifier}", "name": field, "unit": unit, "extend_to": False,
                    "type": "line",
                    "data_generator": (
                        f"const field = {json.dumps(field)};\n"
                        "return Object.values(entity.attributes.days ?? {}).flat()\n"
                        "  .filter(point => Number.isFinite(point?.[field]))\n"
                        "  .map(point => [Date.parse(point.time), point[field]])\n"
                        "  .filter(([timestamp]) => Number.isFinite(timestamp))\n"
                        "  .sort(([a], [b]) => a - b);"),
                } for field, unit in topic.fields],
            })
            continue

        for field, unit in topic.fields:
            identifier = f"wattmorgen_{topic.identifier(field)}"
            label = topic.label if len(topic.fields) == 1 else f"{topic.label} · {field}"
            sensor = {"name": label, "unique_id": identifier, "default_entity_id": f"sensor.{identifier}",
                      "state_topic": topic.address, "qos": 1}
            if field:
                sensor["value_template"] = "{{ value_json." + field + " | default(none) }}"
            if topic.key in ("status", "metadata") and field in ("service", "schema"):
                sensor["json_attributes_topic"] = topic.address
            if availability and topic.key != "availability":
                sensor["availability_topic"] = availability
            if unit == "timestamp":
                sensor["device_class"] = unit
            elif unit:
                sensor["unit_of_measurement"] = unit
                if unit in ("W", "kWh"):
                    sensor["device_class"] = "power" if unit == "W" else "energy"
            sensors.append({"sensor": sensor})
            if not (topic.key.startswith("forecast/") or
                    (topic.measurement in DISCOVERY_SERIES and field in ("w", "kwh", "lower_w", "upper_w"))):
                supplemental.append({"sensor": sensor})

    files = dict(chart_files)
    if sensors:
        files["mqtt-sensors.yaml"] = encoded({"mqtt": sensors})
        if discovery and supplemental:
            files["mqtt-sensors-discovery.yaml"] = encoded({"mqtt": supplemental})
    if blocks:
        files["forecast-series.yaml"] = "template:\n" + "".join(blocks)
        files["recorder-exclude.yaml"] = encoded({"recorder": {"exclude": {"entity_globs": ["sensor.wattmorgen_series_*"]}}})
    return files


def openhab_files(topics, clear_days):
    channels, items, source_items, charts = [], [], {}, {}
    for topic in topics:
        for field, unit in ([("", "")] if topic.series else topic.fields):
            channel = f"topic_{topic.identifier(field)}"
            item = f"Wattmorgen_{topic.identifier(field)}"
            caption = topic.label if len(topic.fields) == 1 or topic.series else f"{topic.label} · {field}"
            if topic.key == "metadata":
                field = ""
            numeric = bool(unit and unit != "timestamp") or field in NUMBERS
            config = f"stateTopic={json.dumps(topic.address)}, qos=1"
            if field:
                config += f', transformationPattern="JSONPATH($.{field})"'
            dimension = {"W": "Power", "kWh": "Energy", "min": "Time"}.get(unit)
            if dimension:
                config += f', unit="{unit}"'
            channels.append(f'        Type {"number" if numeric else "string"} : {channel} '
                            f'{json.dumps(caption, ensure_ascii=False)} [{config}]')
            item_type = f"Number:{dimension}" if dimension else "Number" if numeric else "String"
            metadata = f', unit="{unit}"' if dimension else ""
            items.append(f'{item_type} {item} {json.dumps(caption, ensure_ascii=False)} '
                         f'{{ channel="mqtt:topic:mosquitto:wattmorgen:{channel}"{metadata} }}')

        if topic.series:
            fields = {}
            rows = []
            for field, unit in topic.fields:
                destination = f"Wattmorgen_{topic.identifier(field)}"
                fields[field] = destination
                items.append(f'Number {destination} {json.dumps(f"{topic.label} · {field}", ensure_ascii=False)}')
                rows.append({"component": "oh-time-series", "config": {
                    "item": destination, "name": field, "service": "influxdb", "type": "line",
                    "noBoundary": True, "noItemState": True,
                }})
            source_items[item] = fields
            period = ("Y" if clear_days < 270 else "2Y") if topic.measurement in ("clear_power", "clear_daily") else "2W"
            charts[f"charts/{topic.scope}-{topic.key.split('/')[1]}-{topic.key.split('/')[2]}-{topic.key.split('/')[3]}.yaml"] = encoded({
                "component": "oh-chart-page", "config": {"label": topic.label, "period": period, "future": 0.75},
                "slots": {
                    "grid": [{"component": "oh-chart-grid", "config": {"containLabel": True}}],
                    "xAxis": [{"component": "oh-time-axis"}],
                    "yAxis": [{"component": "oh-value-axis", "config": {"name": unit}}],
                    "series": rows,
                    "tooltip": [{"component": "oh-chart-tooltip", "config": {"show": True}}],
                },
            })
    if channels:
        charts["things/wattmorgen.things"] = ('Thing mqtt:topic:mosquitto:wattmorgen "Wattmorgen" (mqtt:broker:mosquitto) {\n'
                                             '    Channels:\n' + "\n".join(channels) + "\n}\n")
        charts["items/wattmorgen.items"] = "\n".join(items) + "\n"
    if source_items:
        charts["automation/js/wattmorgen-weather.js"] = (
            "const { items, rules, time, triggers } = require('openhab');\n"
            f"const sources = {encoded(source_items).rstrip()};\n" + dedent("""\
            rules.JSRule({
              name: 'Wattmorgen MQTT daily series',
              triggers: Object.keys(sources).map(name => triggers.ItemStateUpdateTrigger(name)),
              execute: event => {
                let day;
                try {
                  day = JSON.parse(String(event.receivedState));
                } catch {
                  return;
                }
                if (!Array.isArray(day?.points)) return;
                for (const [field, destination] of Object.entries(sources[event.itemName])) {
                  const series = new items.TimeSeries('REPLACE');
                  for (const point of day.points) {
                    if (typeof point?.time === 'string' && Number.isFinite(Date.parse(point.time)) &&
                        Number.isFinite(point[field])) {
                      series.add(time.toZDT(point.time), String(point[field]));
                    }
                  }
                  if (series.size > 0) items.getItem(destination).persistence.persist(series, 'influxdb');
                }
              }
            });
            """))
    return charts


def mqtt_template(platform, language, prefix, scopes, *, broker="", broker_user="", broker_password="", timezone="Europe/Berlin",
                  weather_days=6, clear_days=365, discovery_prefix="", disabled_topics=None,
                  enabled_live_topics=(), disabled_scopes=()):
    if not isinstance(platform, str) or platform not in PLATFORMS:
        raise ValueError("Unbekannte Smart-Home-Vorlage")
    if not isinstance(language, str) or language not in GUIDES:
        raise ValueError("Unbekannte Sprache")
    if not isinstance(timezone, str) or not re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", timezone):
        raise ValueError("Ungültige Anlagenzeitzone")
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError as error:
        raise ValueError("Ungültige Anlagenzeitzone") from error
    weather_days = integer(weather_days, "Tage für Wetterprognose", 0, 6)
    clear_days = integer(clear_days, "Tage für Schönwetter", 0, 365)
    if isinstance(scopes, str):
        scopes = {scopes: scopes}
    if disabled_topics is None:
        disabled_topics = DEFAULT_DISABLED_TOPICS
    config = normalize_mqtt({
        "url": broker, "user": broker_user, "password": broker_password,
        "prefix": prefix, "discovery_prefix": discovery_prefix or "homeassistant",
        "disabled_topics": list(disabled_topics) if isinstance(disabled_topics, tuple) else disabled_topics,
        "enabled_live_topics": list(enabled_live_topics) if isinstance(enabled_live_topics, tuple) else enabled_live_topics,
        "disabled_scopes": list(disabled_scopes) if isinstance(disabled_scopes, tuple) else disabled_scopes,
    })
    # Without a broker, MQTT normalization only returns the selection.
    prefix = topic_prefix(prefix, "MQTT-Topic-Präfix")
    discovery = topic_prefix(discovery_prefix, "Home Assistant Discovery-Präfix") if discovery_prefix else ""
    endpoint = broker_url(broker) if broker else None
    topics = list(selected_topics(prefix, scopes, config, language))
    if not topics:
        raise ValueError("Keine MQTT-Topics für den Export ausgewählt.")
    german = language == "de"
    parameters = [f"Anlagenzeitzone `{timezone}`. Wetterhorizont heute plus {weather_days} weitere Tage." if german else
                  f"Site time zone `{timezone}`. Weather horizon today plus {weather_days} additional days."]
    if endpoint:
        tls = endpoint.scheme == "mqtts"
        port = endpoint.port or (8883 if tls else 1883)
        protocol = "TLS" if tls else ("TCP ohne TLS" if german else "TCP without TLS")
        parameters.append(f"MQTT-Broker `{endpoint.hostname}`, Port `{port}`, {protocol}.")
    if platform == "home-assistant" and discovery:
        parameters.append(f"Discovery-Präfix aus Wattmorgen `{discovery}`." if german else
                          f"Wattmorgen Discovery prefix `{discovery}`.")

    guide = (GUIDE_DIR / GUIDES[language]).read_text(encoding="utf-8")
    notice = guide.split("-->", 1)[0].removeprefix("<!--").strip()
    heading = PLATFORMS[platform]
    section = re.search(rf"(?ms)^### {heading}\n\n(#### [^\n]+\n\n.*?)(?=^#### |^#{{2,3}} |\Z)", guide)
    if section is None:
        raise RuntimeError(f"Missing MQTT guide section for {platform}")

    if platform == "home-assistant":
        files = home_assistant_files(topics, guide, weather_days, clear_days, discovery)
        if endpoint:
            broker_settings = {"broker": endpoint.hostname, "port": port, "tls": tls}
            broker_settings.update({key: value for key, value in
                                    (("username", config["user"]), ("password", config["password"])) if value})
            if discovery:
                broker_settings["discovery_prefix"] = discovery
            files["broker-settings.json"] = encoded(broker_settings)
    else:
        files = openhab_files(topics, clear_days)
        if endpoint:
            properties = [f"host={json.dumps(endpoint.hostname)}", f"port={port}", f"secure={str(tls).lower()}"]
            properties.extend(f"{key}={json.dumps(value, ensure_ascii=False)}" for key, value in
                              (("username", config["user"]), ("password", config["password"])) if value)
            files["broker.things"] = f'Bridge mqtt:broker:mosquitto "Wattmorgen MQTT" [ {", ".join(properties)} ]\n'

    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("LICENSE", LICENSE.read_bytes())
        archive.writestr("README.md", f"<!--\n{notice}\n-->\n\n# Wattmorgen in {heading}\n\n"
                         f"{' '.join(parameters)}\n\n{section[1]}")
        archive.writestr("topics.txt", notice_lines(notice, "#") + "\n".join(topic.address for topic in topics) + "\n")
        for filename, content in files.items():
            comment = "//" if filename.endswith((".things", ".items", ".js")) else "#"
            archive.writestr(filename, content if filename.endswith(".json") else notice_lines(notice, comment) + content)
    return output.getvalue()
