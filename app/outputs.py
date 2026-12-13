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


"""InfluxDB publication and Grafana export for the configured measurements."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZIP_DEFLATED, ZipFile

from output_config import (CURVE_LABELS, ENSEMBLE_MEAN_LIVE, FORECAST_BOUNDS, FORECAST_DAILY, FORECAST_DAILY_CURVES,
                           FORECAST_LIVE, FORECAST_OVERVIEW, FORECAST_POWER, INTEGER_FIELDS, OVERVIEW_FIELDS,
                           LIVE_LABEL, SERIES, STRING_FIELDS, WEATHER, WEATHER_BENCHMARK_OVERVIEW,
                           WEATHER_LABEL, WEATHER_LIVE)
from settings import available, influx_headers, influx_query, quoted


@dataclass(frozen=True)
class Point:
    measurement: str
    tags: dict
    fields: dict
    timestamp: int


def escaped(value, *, tag=False):
    value = value.replace(chr(92), chr(92)*2)
    for char in (","," ") + (("=",) if tag else ()):
        value = value.replace(char,"\\"+char)
    return value


def line_protocol(point):
    tags = "".join(","+escaped(k,tag=True)+"="+escaped(str(v),tag=True) for k,v in sorted(point.tags.items()))
    parts = []
    for key,value in point.fields.items():
        if isinstance(value,str):
            serialized = json.dumps(value,ensure_ascii=False)
        elif isinstance(value,int):
            serialized = f"{value}i"
        else:
            number = float(value)
            if not float("-inf") < number < float("inf"):
                continue
            serialized = str(number)
        parts.append(escaped(key,tag=True)+"="+serialized)
    if not parts:
        return None
    return f"{escaped(point.measurement)}{tags} {','.join(parts)} {point.timestamp}"


def write_points(link, database, retention, points, *, timeout=25):
    params = {"db":database,"precision":"s"}
    if retention:
        params["rp"] = retention
    for first in range(0,len(points),4000):
        batch = [line_protocol(point) for point in points[first:first+4000]]
        payload = "\n".join(line for line in batch if line).encode()
        if not payload:
            continue
        request = Request(link["url"]+"/write?"+urlencode(params),data=payload,headers={
            **influx_headers(link),"Content-Type":"text/plain; charset=utf-8"})
        with urlopen(request,timeout=timeout) as response:
            if response.status != 204:
                raise RuntimeError(f"InfluxDB-Schreibfehler {response.status}")


def field_factor(field, settings):
    if settings["power_unit"]=="kW":
        if field=="sq_error_w":
            return 0.000001
        if field=="w" or field.endswith("_w"):
            return 0.001
    if settings["energy_unit"]=="Wh" and (field=="kwh" or field.endswith("_kwh")):
        return 1000
    return 1


def map_output(points, settings):
    rows = []
    for point in points:
        config = settings["series"].get(point.measurement)
        if not config:
            continue
        scope = point.tags.get("scope")
        if ((settings["scope"]=="strings" and scope=="gesamt")
                or (settings["scope"]=="total" and scope not in ("gesamt",None))):
            continue
        tags = {settings["tags"].get(key,key):value for key,value in point.tags.items()}
        if len(tags) != len(point.tags):
            raise ValueError(f"{point.measurement}: kollidierende Export-Tags")
        fields = {}
        for key,destination in config["fields"].items():
            if key not in point.fields:
                continue
            item = point.fields[key]
            factor = field_factor(key,settings)
            fields[destination] = item if factor==1 else item*factor
        rows.append(Point(config["measurement"],tags,fields,point.timestamp))
    return rows


def provision(link, database, retention, days, *, canonical=False):
    if link.get("version")=="2":
        from influx_v2 import provision as provision_v2
        return provision_v2(link,database,retention,days,canonical=canonical)
    if database not in available(link,"db"):
        influx_query(link,"CREATE DATABASE "+quoted(database),write=True)
    policies = influx_query(link,"SHOW RETENTION POLICIES ON "+quoted(database))
    known = next((dict(zip(serie["columns"],row)) for serie in policies for row in serie.get("values", [])
                  if row[0]==retention),None)
    if known is None:
        influx_query(link,f"CREATE RETENTION POLICY {quoted(retention)} ON {quoted(database)} DURATION {days}d REPLICATION 1",write=True)
    return known


def qualified(policy, measurement):
    return f"{quoted(policy)}.{quoted(measurement)}" if policy else quoted(measurement)


def validate_existing_fields(export):
    link, db, retention = export["influx"], export["database"], export["retention"]
    for row in export["series"].values():
        source = qualified(retention,row["measurement"])
        fields = {}
        for serie in influx_query(link,f"SHOW FIELD KEYS FROM {source}",db=db):
            for values in serie.get("values", []):
                key,kind = values[:2]
                fields.setdefault(key,set()).add(kind)
        for key,name in row["fields"].items():
            wanted = "string" if key in STRING_FIELDS else "integer" if key in INTEGER_FIELDS else "float"
            if name in fields and fields[name] != {wanted}:
                raise ValueError(f"{row['measurement']}.{name}: Feldtyp {', '.join(sorted(fields[name]))}, erwartet {wanted}")


def export_preview(cfg):
    export = cfg["export"]
    custom = export["mode"]=="custom"
    samples = [Point(key,{"scope":"gesamt" if not custom or export["scope"]!="strings" else cfg["strings"][0]["id"],
                         "model":"prognose"},
                     {field:("dwd_icon_d2_native" if field=="weather_model" else "2025-01-15") if field in STRING_FIELDS
                      else 10 if field in INTEGER_FIELDS else 12.5
                      for field in definition[2:]},1760000000)
               for key,definition in SERIES.items()]
    if custom:
        samples = map_output(samples,export)
    return [line_protocol(point) for point in samples]


GRAFANA_DEFAULT_RANGE = {"display": "3 Tage", "from": "now-1d/d", "to": "now+1d/d"}
GRAFANA_RANGES = (
    {"display": "Heute", "from": "now/d", "to": "now/d"},
    {"display": "Morgen", "from": "now+1d/d", "to": "now+1d/d"},
    {"display": "Übermorgen", "from": "now+2d/d", "to": "now+2d/d"},
    {"display": "1 Tag", "from": "now-24h", "to": "now"},
    GRAFANA_DEFAULT_RANGE,
    {"display": "7 Tage", "from": "now-2d/d", "to": "now+4d/d"},
    {"display": "1 Monat", "from": "now/d", "to": "now+1M-1d/d"},
)


def add_benchmark_tables(output, custom, datasource, panels, queries):
    fields = {"rank": "Rang", "forecast_kwh": "Aktuelle Prognose", "measured_kwh": "Istwert",
              "error_pct": "Abweichung (%)", "forecast_coverage_pct": "Prognoseabdeckung (%)",
              "paired_intervals": "Vergleichsintervalle"}
    mapping = output["series"][WEATHER_BENCHMARK_OVERVIEW] if custom else {
        "measurement": WEATHER_BENCHMARK_OVERVIEW, "fields": {field: field for field in fields}}
    selected = qualified(output["retention"] if custom else SERIES[WEATHER_BENCHMARK_OVERVIEW][1], mapping["measurement"])
    model = quoted(output.get("tags", {}).get("model", "model"))
    selector = ", ".join(f"{quoted(actual)} AS {quoted(label)}"
                         for key, label in fields.items() if (actual := mapping["fields"].get(key)))
    energy = "watth" if custom and output["energy_unit"] == "Wh" else "kwatth"

    def override(field, unit, missing=None):
        properties = [{"id": "unit", "value": unit}]
        if missing is not None:
            properties.append({"id": "mappings", "value": [missing]})
        return {"matcher": {"id": "byName", "options": field}, "properties": properties}

    def unavailable_below(cutoff):
        return {"type": "range", "options": {"from": -1e31, "to": cutoff, "result": {"text": "—"}}}

    overrides = [
        override("Zeitraum", "time:DD.MM.YYYY"),
        override("Rang", "none", {"type": "value", "options": {"2147483647": {"text": "—"}}}),
        override(fields["forecast_kwh"], energy),
        override(fields["measured_kwh"], energy, unavailable_below(-0.00001)),
        override(fields["error_pct"], "percent", unavailable_below(-1e20)),
        override(fields["forecast_coverage_pct"], "percent"),
    ]
    y = max((panel["gridPos"]["y"] + panel["gridPos"]["h"] for panel in panels), default=0)
    for period, label, retention in (("day", "Tag", "31d"), ("week", "Woche", "90d"),
                                     ("month", "Monat", "366d"), ("year", "Jahr", "730d")):
        title = "Wettermodellvergleich · " + label
        query = (f'SELECT {model} AS "Wettermodell", {selector} FROM {selected} '
                 f'WHERE "period" = \'{period}\' AND time >= now() - {retention} ORDER BY time DESC')
        panels.append({
            "id": len(panels) + 1, "type": "table", "title": title, "datasource": datasource,
            "gridPos": {"x": 0, "y": y, "w": 24, "h": 9},
            "description": ("Die aktuelle Prognose summiert die verfügbaren Tageslichtintervalle. Unter 100 % Abdeckung ist es eine Teilsumme. "
                            "Istwert und Abweichung verwenden dieselben Vergleichsintervalle. "
                            "Rang 1 hat die kleinste absolute prozentuale Abweichung."),
            "targets": [{"refId": "A", "datasource": datasource, "query": query,
                         "rawQuery": True, "resultFormat": "table"}],
            "transformations": [{"id": "organize", "options": {
                "renameByName": {"Time": "Zeitraum"},
                "indexByName": {"Time": 0, "Rang": 1, "Wettermodell": 2, "Aktuelle Prognose": 3,
                                "Istwert": 4, "Abweichung (%)": 5, "Prognoseabdeckung (%)": 6,
                                "Vergleichsintervalle": 7}}}],
            "fieldConfig": {"defaults": {"noValue": "—", "decimals": 2, "custom": {"minWidth": 85}},
                            "overrides": overrides},
            "options": {"showHeader": True, "enablePagination": True, "cellHeight": "sm",
                        "sortBy": [{"displayName": "Rang", "desc": False},
                                   {"displayName": "Zeitraum", "desc": True}]},
        })
        queries.append({"title": title, "query": query})
        y += 9


def grafana_dashboard(cfg, datasource_uid="${DS_PV}"):
    output = cfg["export"]
    custom = output["mode"]=="custom"
    ds = {"type":"influxdb","uid":datasource_uid}
    mode = output.get("scope","all")
    scopes = [("gesamt","Gesamtanlage")] if mode!="strings" else []
    if mode!="total":
        scopes.extend((spec["id"],spec["name"]) for spec in cfg["strings"])
    active = scopes[0]
    daily_curves = [(FORECAST_DAILY_CURVES, "kwh", "Gewählte Kurve", "$curve")]
    if custom and FORECAST_DAILY_CURVES not in output["series"]:
        daily_curves = [(FORECAST_DAILY, "kwh", WEATHER_LABEL, WEATHER)]
    groups = [
        ("PV-Leistung", [(FORECAST_LIVE,"w",LIVE_LABEL,WEATHER_LIVE),
            ("clear_power","w","Schönwetterprofil","klar"),
            (FORECAST_POWER,"w",WEATHER_LABEL,WEATHER),
            ("ensemble_mean","w","Ensemble-Mittel ohne Livekorrektur","ens_mean"),
            (ENSEMBLE_MEAN_LIVE,"w","Ensemble-Mittel mit Livekorrektur","ens_mean_live"),
            (FORECAST_BOUNDS,"lower_w",LIVE_LABEL + " · Untere Prognosegrenze",WEATHER_LIVE),
            (FORECAST_BOUNDS,"upper_w",LIVE_LABEL + " · Obere Prognosegrenze",WEATHER_LIVE),
            (FORECAST_BOUNDS,"lower_w",WEATHER_LABEL + " · Untere Prognosegrenze",WEATHER),
            (FORECAST_BOUNDS,"upper_w",WEATHER_LABEL + " · Obere Prognosegrenze",WEATHER),
            ("actual","w","Gemessen","ist")]),
        ("Grundlage des Schönwetterprofils", [
            ("clear_power","calculated_pct","Berechnet (%)","klar"),
            ("clear_power","learned_pct","Gelernt (%)","klar"),
            ("clear_power","manual_pct","Manuell korrigiert (%)","klar")]),
        ("Tagesertrag", [("daily","kwh","Gemessen","ist"), *daily_curves,
            ("clear_daily","kwh","Schönwetter","klar")]),
    ]
    panels=[]
    queries=[]
    for title,lines in groups:
        targets=[]
        daily = title == "Tagesertrag"
        for key,field,label,model in lines:
            if custom and key not in output["series"]:
                continue
            mapping = output["series"][key] if custom else {"measurement":key,"fields":{field:field}}
            names = output["tags"] if custom else {}
            scope_tag = quoted(names.get("scope","scope"))
            model_tag = quoted(names.get("model","model"))
            selected = qualified(output["retention"] if custom else SERIES[key][1],mapping["measurement"])
            predicate = f'$timeFilter AND {scope_tag}=\'$scope\' AND {model_tag}={quoted(model, chr(39))}'
            field_name = quoted(mapping["fields"][field])
            if key == FORECAST_BOUNDS:
                member_field = quoted(mapping["fields"].get("ensemble_members", "ensemble_members"))
                predicate += f" AND {member_field} > 0"
            if key == FORECAST_DAILY_CURVES:
                complete = quoted(mapping["fields"].get("complete", "complete"))
                predicate += f" AND {complete} > 0"
            if key in (FORECAST_LIVE, FORECAST_POWER, FORECAST_BOUNDS, "ensemble_mean", ENSEMBLE_MEAN_LIVE):
                step = cfg["forecast"]["weather_step"]
                query = f'SELECT first({field_name}) FROM {selected} WHERE {predicate} GROUP BY time({step}m) fill(null)'
            elif daily:
                query = f'SELECT {field_name} AS {quoted(label)} FROM {selected} WHERE {predicate}'
            else:
                query = f'SELECT {field_name} FROM {selected} WHERE {predicate}'
            targets.append({"refId":chr(65+len(targets)),"datasource":ds,"query":query,"rawQuery":True,
                            "resultFormat":"table" if daily else "time_series","alias":label})
            queries.append({"title":label,"query":query})
        if not targets:
            continue
        kw = custom and output["power_unit"]=="kW"
        wh = custom and output["energy_unit"]=="Wh"
        units = ("watth" if wh else "kwatth") if daily else ("kwatt" if kw else "watt")
        if title == "Grundlage des Schönwetterprofils":
            units = "percent"
        panel = {"id":len(panels)+1,"type":"timeseries","title":title,"datasource":ds,
                       "gridPos":{"x":0,"y":len(panels)*9,"w":24,"h":9},"targets":targets,
                       "fieldConfig":{"defaults":{"unit":units,"custom":{"spanNulls":False}}},
                       "options":{"tooltip":{"mode":"multi"},"legend":{"showLegend":True,"placement":"bottom","displayMode":"list"}}}
        if title == "PV-Leistung":
            panel["gridPos"]["h"] = 13
            panel["options"]["legend"].update(placement="bottom", calcs=[])
            panel["fieldConfig"]["defaults"]["custom"].update(showPoints="never", lineWidth=1)
            description = []
            if not custom or FORECAST_BOUNDS in output["series"]:
                description.append("Die Grenzen ohne Livekorrektur sind die direkten Leistungsperzentile des "
                                   "Wettermodells am jeweiligen Prognosepunkt. Die Grenzen mit Livekorrektur "
                                   "verschieben sich in der ersten Stunde um dieselbe Wechselrichterkorrektur "
                                   "wie die Leistungskurve. Ab Minute 60 sind beide Grenzpaare gleich.")
            if not custom or "ensemble_mean" in output["series"]:
                description.append("Das Ensemble-Mittel mittelt die PV-Leistung aller verfügbaren Mitglieder "
                                   "aus dem ersten geeigneten Ensemble der eingestellten Modellkette.")
            if not custom or ENSEMBLE_MEAN_LIVE in output["series"]:
                description.append("Das Ensemble-Mittel mit Livekorrektur verwendet dieselbe Wechselrichterkorrektur "
                                   "wie die Wetterprognose. Ab Minute 60 sind beide Ensemble-Mittel gleich.")
            if description:
                panel["description"] = " ".join(description)
        if daily:
            panel.update(
                type="table",
                description=("Die Tageserträge summieren die jeweilige Leistungskurve. Wattmorgen verwendet bereits "
                             "gespeicherte Zeitpunkte und die jeweils aktuelle Prognose für den restlichen Tag. "
                             "Die Grenzen summieren die Leistungsperzentile des Tages."),
                transformations=[
                    {"id":"joinByField","options":{"byField":"Time","mode":"outer"}},
                    {"id":"organize","options":{
                        "indexByName":{"Time":0, **{label:i for i,(_,_,label,_) in enumerate(lines,1)}},
                        "renameByName":{"Time":"Datum"},
                    }},
                ],
                fieldConfig={
                    "defaults":{"unit":units,"decimals":2,"noValue":"—","custom":{"minWidth":67}},
                    "overrides":[{"matcher":{"id":"byName","options":"Datum"},
                                  "properties":[{"id":"unit","value":"time:DD.MM.YY"},
                                                {"id":"custom.width","value":84}]}],
                },
                options={"showHeader":True,"cellHeight":"sm","enablePagination":True,
                         "sortBy":[{"displayName":"Datum","desc":False}]},
            )
        panels.append(panel)
    if not custom or FORECAST_OVERVIEW in output["series"]:
        mapping = output["series"][FORECAST_OVERVIEW] if custom else {
            "measurement": FORECAST_OVERVIEW, "fields": {field: field for field in ("issued_s", *OVERVIEW_FIELDS)}}
        names = output["tags"] if custom else {}
        selected = qualified(output["retention"] if custom else SERIES[FORECAST_OVERVIEW][1], mapping["measurement"])
        scope_tag = quoted(names.get("scope","scope"))
        model_tag = quoted(names.get("model","model"))
        description = ("Aktuelle Prognosewerte für die oben gewählte Dachfläche und Kurve. "
                       "Die Kennzahlen beziehen sich auf die Uhrzeit der Anlage, unabhängig vom Diagrammzeitraum.")
        stats = [
            ("Erwarteter Ertrag", ("today_kwh","remaining_today_kwh","tomorrow_kwh","current_hour_kwh","next_hour_kwh"),
             "watth" if custom and output["energy_unit"] == "Wh" else "kwatth"),
            ("Erwartete Leistung", ("power_now_w","power_1h_w","power_12h_w","power_24h_w"),
             "kwatt" if custom and output["power_unit"] == "kW" else "watt"),
            ("Zeit der höchsten Leistung", ("peak_today_ms","peak_tomorrow_ms"), "time:HH:mm"),
        ]
        y = 4
        for panel in [panel for title in ("PV-Leistung","Tagesertrag","Grundlage des Schönwetterprofils")
                      for panel in panels if panel["title"] == title]:
            panel["gridPos"]["y"] = y
            y += panel["gridPos"]["h"]
        for column, (title, fields, unit) in enumerate(stats):
            labels = {field: OVERVIEW_FIELDS[field][0] for field in fields}
            values = ", ".join(f"{quoted(mapping['fields'][field])} AS {quoted(labels[field])}" for field in fields)
            query = (f"SELECT {values}, {quoted(mapping['fields']['issued_s'])} AS \"issued_s\" "
                     f"FROM {selected} WHERE time > now() - 3h AND "
                     f"{scope_tag}='$scope' AND {model_tag}='$curve' ORDER BY time DESC LIMIT 1")
            panel = {"id":len(panels)+1,"type":"stat","title":title,"description":description,"datasource":ds,
                     "gridPos":{"x":column*8,"y":0,"w":8,"h":4},
                     "targets":[{"refId":"A","datasource":ds,"query":query,"rawQuery":True,"resultFormat":"table"}],
                     "fieldConfig":{"defaults":{"unit":unit,"noValue":"—","decimals":2}},
                     "options":{"reduceOptions":{"fields":"/^(?!Time$|issued_s$).+$/","calcs":["last"]},
                                "graphMode":"none","colorMode":"none","textMode":"value_and_name",
                                "orientation":"vertical","justifyMode":"auto","wideLayout":False,
                                "text":{"titleSize":12,"valueSize":19}}}
            panels.append(panel)
            queries.append({"title":title,"query":query})
    else:
        y = 0
        for panel in panels:
            panel["gridPos"]["y"] = y
            y += panel["gridPos"]["h"]
    if cfg["forecast"].get("weather_benchmark") and (not custom or WEATHER_BENCHMARK_OVERVIEW in output["series"]):
        add_benchmark_tables(output, custom, ds, panels, queries)
    scopes_options=[{"text":label,"value":key,"selected":key==active[0]} for key,label in scopes]
    # Custom variable values are string IDs validated by settings.py.
    name_list = ", ".join(label.replace(","," ").replace(" : "," ")+" : "+key for key,label in scopes)
    curve_options = [{"text":label[0],"value":key,"selected":key==WEATHER} for key,label in CURVE_LABELS.items()]
    default_curve = next(option for option in curve_options if option["selected"])
    curve_list = ", ".join(item["text"]+" : "+item["value"] for item in curve_options)
    default_range = {key: GRAFANA_DEFAULT_RANGE[key] for key in ("from", "to")}
    return {"title":"PV-Prognose und Schönwetterpotenzial","schemaVersion":41,"timezone":cfg["timezone"],
            "editable":True,"__inputs":[{"name":"DS_PV","label":"InfluxDB · PV-Ausgabe","type":"datasource",
                                         "pluginId":"influxdb","pluginName":"InfluxDB"}],
            "time":default_range,"timepicker":{"quick_ranges":[dict(item) for item in GRAFANA_RANGES]},
            "templating":{"list":[{"name":"scope","type":"custom","label":"Dachfläche","query":name_list,
                                   "current":{"value":active[0],"text":active[1]},"options":scopes_options},
                                  {"name":"curve","type":"custom","label":"Kennzahlen & Ertrag","query":curve_list,
                                   "current":default_curve,"options":curve_options}]},
            "panels":panels}, queries


def grafana_package(config, link, database, language):
    """Provision the saved InfluxQL connection alongside a matching dashboard."""
    identifier = sha256(f'{link["url"]}\n{link.get("org", "")}\n{database}'.encode()).hexdigest()[:16]
    uid = f"wattmorgen-{identifier}"
    dashboard, _ = grafana_dashboard(config, uid)
    dashboard.pop("__inputs")
    data = {"name":f"Wattmorgen ({database}, {identifier[:8]})", "uid":uid, "type":"influxdb", "access":"proxy",
            "url":link["url"].replace("$", "$$"), "jsonData":{"dbName":database.replace("$", "$$"), "httpMode":"GET"}}
    if link.get("version") == "2":
        data["jsonData"]["httpHeaderName1"] = "Authorization"
        data["secureJsonData"] = {"httpHeaderValue1":"Token " + link["token"].replace("$", "$$")}
    elif link.get("user"):
        data["user"] = link["user"].replace("$", "$$")
        if link.get("password"):
            data["secureJsonData"] = {"password":link["password"].replace("$", "$$")}
    messages = {
        "de": ("Kopiere die YAML-Datei nach `datasources/wattmorgen.yaml` innerhalb des Provisioning-Ordners deiner Grafana-Instanz "
               "und starte Grafana neu. Importiere danach `pv-prognose-grafana.json`. Das Dashboard verwendet die "
               "bereitgestellte InfluxDB-Datenquelle. Die YAML-Datei enthält gegebenenfalls das gespeicherte Kennwort "
               "oder den Token im Klartext."),
        "en": ("Copy the YAML file to `datasources/wattmorgen.yaml` inside your Grafana instance's provisioning directory "
               "and restart Grafana. Then import `pv-prognose-grafana.json`. The dashboard uses the provisioned "
               "InfluxDB data source. The YAML file contains the saved password or token in plain text when configured."),
    }
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("provisioning/datasources/wattmorgen.yaml",
                         "apiVersion: 1\ndatasources:\n  - " + json.dumps(data, ensure_ascii=False) + "\n")
        archive.writestr("pv-prognose-grafana.json", json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n")
        archive.writestr("README.md", f"# Wattmorgen in Grafana\n\n{messages[language]}\n")
    return buffer.getvalue()
