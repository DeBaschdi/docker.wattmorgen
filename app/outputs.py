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
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from output_config import (DAILY_CURVES, ENSEMBLE_MEAN_LIVE, FORECAST_BOUNDS, FORECAST_DAILY, FORECAST_DAILY_CURVES,
                           FORECAST_DAY_AHEAD, FORECAST_LIVE, FORECAST_POWER, INTEGER_FIELDS,
                           LIVE_LABEL, SERIES, STRING_FIELDS, WEATHER, WEATHER_LABEL, WEATHER_LIVE)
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


def grafana_dashboard(cfg):
    output = cfg["export"]
    custom = output["mode"]=="custom"
    ds = {"type":"influxdb","uid":"${DS_PV}"}
    mode = output.get("scope","all")
    scopes = [("gesamt","Gesamtanlage")] if mode!="strings" else []
    if mode!="total":
        scopes.extend((spec["id"],spec["name"]) for spec in cfg["strings"])
    active = scopes[0]
    daily_curves = [(FORECAST_DAILY_CURVES, "kwh", label, model) for model, (_, _, _, label) in DAILY_CURVES.items()]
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
            ("clear_daily","kwh","Schönwetterpotenzial","klar"),(FORECAST_DAY_AHEAD,"kwh","Prognose vom Vortag",WEATHER)]),
        ("Fehler der Kurzfristprognose", [("scores","predicted_w","15 Minuten Vorlauf","prognose")]),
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
            if key in (FORECAST_DAY_AHEAD,"scores"):
                lead_tag = quoted(names.get("lead","lead"))
                predicate += f" AND {lead_tag}=" + ("'1d'" if key==FORECAST_DAY_AHEAD else "'15m'")
            field_name = quoted(mapping["fields"][field])
            if key == FORECAST_BOUNDS:
                member_field = quoted(mapping["fields"].get("ensemble_members", "ensemble_members"))
                predicate += f" AND {member_field} > 0"
            if key == FORECAST_DAILY_CURVES:
                complete = quoted(mapping["fields"].get("complete", "complete"))
                predicate += f" AND {complete} > 0"
            if key == "scores":
                measured = quoted(mapping["fields"].get("actual_w", "actual_w"))
                percentage = f'100.0 * (mean({field_name}) - mean({measured})) / mean({measured})'
                query = (
                    f'SELECT {percentage} AS "error_pct" FROM {selected} WHERE {predicate} AND {measured} > 0 '
                    'GROUP BY time($__interval) fill(null)'
                )
            elif key in (FORECAST_LIVE, FORECAST_POWER, FORECAST_BOUNDS, "ensemble_mean", ENSEMBLE_MEAN_LIVE):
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
        if title in ("Grundlage des Schönwetterprofils", "Fehler der Kurzfristprognose"):
            units = "percent"
        panel = {"id":len(panels)+1,"type":"timeseries","title":title,"datasource":ds,
                       "gridPos":{"x":0,"y":len(panels)*9,"w":24,"h":9},"targets":targets,
                       "fieldConfig":{"defaults":{"unit":units,"custom":{"spanNulls":False}}},
                       "options":{"tooltip":{"mode":"multi"},"legend":{"showLegend":True,"placement":"bottom","displayMode":"list"}}}
        if title == "PV-Leistung":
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
                    "defaults":{"unit":units,"decimals":2,"noValue":"—","custom":{"minWidth":105}},
                    "overrides":[{"matcher":{"id":"byName","options":"Datum"},
                                  "properties":[{"id":"unit","value":"time:DD.MM.YYYY"},
                                                {"id":"custom.width","value":116}]}],
                },
                options={"showHeader":True,"cellHeight":"sm","enablePagination":True,
                         "sortBy":[{"displayName":"Datum","desc":False}]},
            )
        if title == "Fehler der Kurzfristprognose":
            panel["description"] = (
                "Abweichung der 15-Minuten-Prognose relativ zur gemessenen Leistung. "
                "Positive Werte bedeuten eine zu hohe Prognose, negative Werte eine zu niedrige. "
                "Die Auswertung benötigt Messwerte und beginnt ab 5° Sonnenhöhe. Bei null gemessener Leistung bleibt die Kurve leer."
            )
            panel["fieldConfig"]["defaults"]["decimals"] = 1
            panel["interval"] = "1m"
        panels.append(panel)
    scopes_options=[{"text":label,"value":key,"selected":key==active[0]} for key,label in scopes]
    # Custom variable values are string IDs validated by settings.py.
    name_list = ", ".join(label.replace(","," ").replace(" : "," ")+" : "+key for key,label in scopes)
    default_range = {key: GRAFANA_DEFAULT_RANGE[key] for key in ("from", "to")}
    return {"title":"PV-Prognose und Schönwetterpotenzial","schemaVersion":41,"timezone":cfg["timezone"],
            "editable":True,"__inputs":[{"name":"DS_PV","label":"InfluxDB · PV-Ausgabe","type":"datasource",
                                         "pluginId":"influxdb","pluginName":"InfluxDB"}],
            "time":default_range,"timepicker":{"quick_ranges":[dict(item) for item in GRAFANA_RANGES]},
            "templating":{"list":[{"name":"scope","type":"custom","label":"Dachfläche","query":name_list,
                                   "current":{"value":active[0],"text":active[1]},"options":scopes_options}]},
            "panels":panels}, queries
