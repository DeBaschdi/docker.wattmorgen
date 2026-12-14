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

from output_config import (BENCHMARK_RANK_FIELDS, BENCHMARK_RANKING_TIME, CURVE_LABELS, ENSEMBLE_MEAN_LIVE,
                           FORECAST_BOUNDS, FORECAST_DAILY, FORECAST_DAILY_CURVES, FORECAST_LIVE,
                           FORECAST_OVERVIEW, FORECAST_POWER, INTEGER_FIELDS, LIVE_LABEL, OVERVIEW_FIELDS, SERIES,
                           STRING_FIELDS, WEATHER, WEATHER_BENCHMARK_RANKING, WEATHER_LABEL, WEATHER_LIVE)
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

BENCHMARK_RANK_VARIABLE = "benchmark_sort"


def benchmark_variables(source, datasource, labels, language, date_field):
    def choice(name, label, options):
        values = [{"value": value, "text": text, "selected": index == 0}
                  for index, (value, text) in enumerate(options)]
        return {"name": name, "label": labels[label], "type": "custom",
                "query": ", ".join(item["text"] + " : " + item["value"] for item in values),
                "current": values[0], "options": values}

    # The optional middle part of the alias contains the second translation.
    # Dated rows use the same ISO label in both languages.
    date_regex = {
        "de": r"/^(?<text>[^|]+)\|(?:[^|]+\|)?(?<value>-?\d+)$/",
        "en": r"/^(?:[^|]+\|)?(?<text>[^|]+)\|(?<value>-?\d+)$/",
    }
    date_query = (f'SELECT DISTINCT({date_field}) AS "value" FROM {source} '
                  f"""WHERE "period" = 'day' AND time = '{BENCHMARK_RANKING_TIME}'""")
    return [
        choice("benchmark_period", "period", [
            ("day", labels["day"]), ("week", labels["week"]), ("month", labels["month"]),
            ("year", labels["year"]), ("all", labels["all"]),
        ]),
        {"name": "benchmark_date", "label": labels["date"], "type": "query", "datasource": datasource,
         "query": date_query, "definition": date_query, "regex": date_regex[language],
         "description": labels["date_hint"], "current": {"value": "-1", "text": labels["yesterday"]},
         "options": [], "refresh": 1, "sort": 2, "skipUrlSync": True},
        {**choice(BENCHMARK_RANK_VARIABLE, "sort", [(key, labels[key]) for key in BENCHMARK_RANK_FIELDS.values()]),
         "description": labels["sort_hint"]},
        choice("benchmark_limit", "limit", [("5", "Top 5"), ("2147483647", labels["models"])]),
    ]


BENCHMARK_LABELS = {
    "de": {
        "period": "Vergleichszeitraum", "day": "Tag", "week": "Woche", "month": "Monat", "year": "Jahr",
        "all": "Gesamter Zeitraum", "date": "Stichtag", "yesterday": "Gestern", "limit": "Rangliste",
        "models": "Alle Modelle", "title": "Wettermodellvergleich",
        "summary": "Wettermodellvergleich · Zeitraum", "ranking": "Wettermodellvergleich · Rangliste",
        "rank": "Rang", "model": "Wettermodell", "forecast_kwh": "Prognose", "measured_kwh": "Istwert",
        "error_pct": "Abweichung", "forecast_coverage_pct": "Prognoseabdeckung", "sort": "Sortieren nach",
        "rank_overall": "Gesamtwertung", "rank_yield": "Ertragsgenauigkeit",
        "rank_events": "Spitzen- und Einbruchserkennung",
        "overall_accuracy_pct": "Gesamtwertung", "yield_accuracy_pct": "Ertragsgenauigkeit",
        "event_accuracy_pct": "Spitzen- und Einbruchserkennung",
        "window_start_s": "Von", "window_end_s": "Bis", "window_open": "Status",
        "days_comparable": "Vergleichbare Tage", "days_completed": "Abgeschlossene Tage",
        "models_ranked": "Bewertete Modelle", "open": "Läuft noch", "closed": "Abgeschlossen",
        "date_hint": ("Wähle ein Datum. Je nach Auswahl siehst du den Tag selbst oder die Woche, "
                      "den Monat oder das Jahr, in dem das Datum liegt. „Gesamter Zeitraum“ zeigt alle aufgezeichneten Tage."),
        "summary_hint": ("Für die Rangliste zählen abgeschlossene Tage mit genug Vorhersagen und Messwerten. "
                         "Unter „Vergleichbare Tage“ siehst du, wie viele das im gewählten Zeitraum sind."),
        "sort_hint": "Wähle, welche Bewertung den Rang bestimmt.",
        "ranking_hint": ("Je höher die Bewertung, desto besser. Für die Ertragsgenauigkeit zählt, "
                         "wie nah die prognostizierten Tageserträge an den Messwerten liegen. "
                         "Bei Spitzen und Einbrüchen zählt, ob und wann das Modell sie vorausgesagt hat. "
                         "Für die Gesamtwertung zählt die Ertragsgenauigkeit allein, solange Daten zu Spitzen und Einbrüchen fehlen. "
                         "Die Abweichung zeigt zu viel (+) oder zu wenig (−) erwarteten Ertrag. "
                         "Für heute sind vor Tagesende Zwischenwerte verfügbar, falls genügend Daten vorliegen."),
    },
    "en": {
        "period": "Comparison period", "day": "Day", "week": "Week", "month": "Month", "year": "Year",
        "all": "All time", "date": "Reference date", "yesterday": "Yesterday", "limit": "Ranking",
        "models": "All models", "title": "Weather model comparison",
        "summary": "Weather model comparison · Period", "ranking": "Weather model comparison · Ranking",
        "rank": "Rank", "model": "Weather model", "forecast_kwh": "Forecast", "measured_kwh": "Measured",
        "error_pct": "Error", "forecast_coverage_pct": "Forecast coverage", "sort": "Sort by",
        "rank_overall": "Overall score", "rank_yield": "Yield accuracy",
        "rank_events": "Peak and dip detection",
        "overall_accuracy_pct": "Overall score", "yield_accuracy_pct": "Yield accuracy",
        "event_accuracy_pct": "Peaks and dips",
        "window_start_s": "From", "window_end_s": "Through", "window_open": "Status",
        "days_comparable": "Comparable days", "days_completed": "Completed days",
        "models_ranked": "Ranked models", "open": "In progress", "closed": "Completed",
        "date_hint": ("Pick a date. You can view that day or the week, month or year it falls in. "
                      "All time shows every recorded day."),
        "summary_hint": ("Completed days count when they have enough forecasts and readings. "
                         "Comparable days tells you how many days count towards the ranking in the selected period."),
        "sort_hint": "Choose which score determines the rank.",
        "ranking_hint": ("Higher scores are better. Yield accuracy measures how close the daily forecasts "
                         "are to the readings. The peak and dip score depends on whether and when the model "
                         "predicted those changes. The overall score uses yield accuracy alone until peak and dip data are available. "
                         "Error shows how much the model overestimated (+) or underestimated (−) yield. "
                         "Today can show figures before the day ends if enough data are available."),
    },
}


def add_benchmark_ranking(output, custom, datasource, panels, queries, language):
    labels = BENCHMARK_LABELS[language]
    definition = SERIES[WEATHER_BENCHMARK_RANKING]
    mapping = output["series"][WEATHER_BENCHMARK_RANKING] if custom else {
        "measurement": WEATHER_BENCHMARK_RANKING, "fields": {field: field for field in definition[2:]}}
    source = qualified(output["retention"] if custom else definition[1], mapping["measurement"])
    model = quoted(output.get("tags", {}).get("model", "model"))
    field = {key: quoted(value) for key, value in mapping["fields"].items()}
    unit = "watth" if custom and output["energy_unit"] == "Wh" else "kwatth"

    # The date stays selected across period changes. Use calendar boundaries from
    # Wattmorgen to respect site time, including weeks and daylight-saving changes.
    date_value = "${benchmark_date:raw}"
    period_value = "${benchmark_period:singlequote}"
    date_tag_value = "${benchmark_date:singlequote}"
    where = (f'FROM {source} WHERE "period" = {period_value} AND {field["model_available"]} = 1 AND ('
             f"""("period" = 'all' AND "ranking_window" = 'all') OR """
             f"""("period" != 'all' AND ("ranking_window" = {date_tag_value} OR """
             f"""("ranking_window" != '-1' AND {field["window_start_s"]} <= {date_value} """
             f"""AND {field["window_end_s"]} >= {date_value}))))""")

    def selection(keys):
        return ", ".join(f"{field[key]}{' * 1000' if key in ('window_start_s', 'window_end_s') else ''} "
                         f"AS {quoted(labels[key])}" for key in keys)

    def override(key, **properties):
        return {"matcher": {"id": "byName", "options": labels[key]},
                "properties": [{"id": name, "value": value} for name, value in properties.items()]}

    def unavailable_below(cutoff):
        return [{"type": "range", "options": {"from": -1e31, "to": cutoff, "result": {"text": "—"}}}]

    def append_panel(kind, title, description, query, y, height, **options):
        panels.append({
            "id": len(panels) + 1, "type": kind, "title": labels[title], "description": labels[description],
            "datasource": datasource, "gridPos": {"x": 0, "y": y, "w": 24, "h": height},
            "targets": [{"refId": "A", "datasource": datasource, "query": query,
                         "rawQuery": True, "resultFormat": "table"}],
            **options,
        })
        queries.append({"title": labels[title], "query": query})

    y = max((panel["gridPos"]["y"] + panel["gridPos"]["h"] for panel in panels), default=0)
    date_unit = "time:DD.MM.YYYY" if language == "de" else "time:YYYY-MM-DD"
    context = ("window_start_s", "window_end_s", "days_comparable", "days_completed", "models_ranked", "window_open")
    append_panel(
        "stat", "summary", "summary_hint", f"SELECT {selection(context)} {where} LIMIT 1", y, 4,
        fieldConfig={
            "defaults": {"noValue": "—", "decimals": 0},
            "overrides": [
                override("window_start_s", unit=date_unit), override("window_end_s", unit=date_unit),
                override("window_open", mappings=[{"type": "value", "options": {
                    "0": {"text": labels["closed"]}, "1": {"text": labels["open"]}}}]),
            ],
        },
        options={"reduceOptions": {"fields": "/^(?!Time$).+$/", "calcs": ["lastNotNull"]},
                 "graphMode": "none", "colorMode": "none", "textMode": "value_and_name",
                 "text": {"titleSize": 12, "valueSize": 17}},
    )

    scores = ("overall_accuracy_pct", "yield_accuracy_pct", "event_accuracy_pct")
    columns = ("model", "forecast_kwh", "measured_kwh", "error_pct", *scores, "forecast_coverage_pct")
    # Keep fixed aliases for the ranks so the sort selector works with any custom InfluxDB field names.
    ranks = BENCHMARK_RANK_FIELDS.values()
    rank_columns = ", ".join(f"{field[key]} AS {quoted(key)}" for key in ranks)
    rank_variable = "${" + BENCHMARK_RANK_VARIABLE + ":raw}"
    sort = [{"field": rank_variable, "desc": False}, {"field": BENCHMARK_RANK_FIELDS["yield"], "desc": False},
            {"field": labels["model"], "desc": False}]
    query = (f'SELECT {rank_columns}, {model} AS {quoted(labels["model"])}, '
             f'{selection(columns[1:])} {where}')
    append_panel(
        "table", "ranking", "ranking_hint", query, y + 4, 10,
        transformations=[
            {"id": "sortBy", "options": {"sort": sort}},
            {"id": "limit", "options": {"limitField": "${benchmark_limit:raw}"}},
            {"id": "filterFieldsByName", "options": {"include": {
                "names": [labels[key] for key in columns],
                "pattern": "^${" + BENCHMARK_RANK_VARIABLE + ":regex}$",
            }}},
            {"id": "organize", "options": {
                "indexByName": dict.fromkeys(ranks, 0) | {
                    labels[key]: index for index, key in enumerate(columns, 1)},
                "renameByName": dict.fromkeys(ranks, labels["rank"]),
            }},
        ],
        fieldConfig={
            "defaults": {"noValue": "—", "decimals": 2, "custom": {"minWidth": 85}},
            "overrides": [
                override("rank", decimals=0, mappings=[{"type": "value", "options": {"2147483647": {"text": "—"}}}]),
                override("forecast_kwh", unit=unit, mappings=unavailable_below(-0.00001)),
                override("measured_kwh", unit=unit, mappings=unavailable_below(-0.00001)),
                override("error_pct", unit="percent", mappings=unavailable_below(-1e20)),
                *(override(key, unit="percent", decimals=1, mappings=unavailable_below(-0.00001)) for key in scores),
                override("forecast_coverage_pct", unit="percent", mappings=unavailable_below(-0.00001)),
            ],
        },
        options={"showHeader": True, "enablePagination": True, "cellHeight": "sm",
                 "sortBy": [{"displayName": labels["rank"], "desc": False}]},
    )
    return benchmark_variables(source, datasource, labels, language, field["ranking_anchor"])


def grafana_dashboard(cfg, datasource_uid="${DS_PV}", *, language="de"):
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
    benchmark = []
    if cfg["forecast"].get("weather_benchmark") and (not custom or WEATHER_BENCHMARK_RANKING in output["series"]):
        benchmark = add_benchmark_ranking(output, custom, ds, panels, queries, language)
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
                                   "current":default_curve,"options":curve_options}, *benchmark]},
            "panels":panels}, queries


def grafana_package(config, link, database, language):
    """Provision the saved InfluxQL connection alongside a matching dashboard."""
    identifier = sha256(f'{link["url"]}\n{link.get("org", "")}\n{database}'.encode()).hexdigest()[:16]
    uid = f"wattmorgen-{identifier}"
    dashboard, _ = grafana_dashboard(config, uid, language=language)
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
