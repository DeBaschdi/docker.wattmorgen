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


"""Shared configuration and read-only InfluxDB discovery for the setup UI."""
import base64
from datetime import date, datetime
import json
import os
from pathlib import Path
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(os.environ.get("PV_HOME", "/state"))
CONFIG = Path(os.environ.get("PV_CONFIG", ROOT / "config.json"))


def default_timezone():
    return os.getenv("PV_TIMEZONE") or os.getenv("TIMEZONE") or "Europe/Berlin"
NUMERIC = {"float", "integer", "unsigned"}


def quoted(value, delimiter='"'):
    return delimiter + value.replace("\\", "\\\\").replace(delimiter, "\\" + delimiter) + delimiter


def text(value, label, *, optional=False, limit=200):
    if not isinstance(value, str) or len(value) > limit or any(ord(char) < 32 for char in value):
        raise ValueError(f"{label}: ungültiger Wert")
    if not value.strip() and not optional:
        raise ValueError(f"{label} fehlt")
    return value


def connection(values, *, use_env=True):
    url = values.get("url") or (os.environ.get("INFLUX_URL","") if use_env else "")
    u = urlsplit(url)
    if (u.scheme not in ("http", "https") or not u.hostname or u.username or u.password
            or u.query or u.fragment):
        raise ValueError("InfluxDB-URL mit http:// oder https:// angeben")
    version = str(values.get("version") or (os.getenv("INFLUX_VERSION","1") if use_env else "1"))
    if version == "2":
        return {"version":"2", "url":url.rstrip("/"),
                "org":text(values.get("org") or (os.getenv("INFLUX_ORG","") if use_env else ""),"InfluxDB-Organisation"),
                "token":text(values.get("token") or (os.getenv("INFLUX_TOKEN","") if use_env else ""),"InfluxDB-API-Token",limit=500)}
    if version != "1":
        raise ValueError("InfluxDB-Version 1 oder 2 auswählen")
    username = values.get("user") or (os.environ.get("INFLUX_USER","") if use_env else "")
    password = values.get("password") or (os.environ.get("INFLUX_PASSWORD","") if use_env else "")
    return {"url": url.rstrip("/"), "user": text(username,"InfluxDB-Benutzer",optional=True),
            "password": text(password,"InfluxDB-Kennwort",optional=True,limit=500)}


def canonical_influx(config):
    return config.get("output_influx") or config["influx"]


def same_influx(left, right):
    return bool(left and right and left["url"] == right["url"] and left.get("org") == right.get("org"))


def selection(row):
    if not isinstance(row, dict):
        raise ValueError("Ungültige String-Zuordnung")
    result = {k:text(row.get(k,""),label) for k,label in
              (("db","Datenbank"),("measurement","Messreihe"),("field","Feld"))}
    for key in ("tag", "tag_value"):
        result[key] = text(row.get(key,""),key,optional=True)
    if bool(result["tag"]) != bool(result["tag_value"]):
        raise ValueError("Für einen Tag-Filter Schlüssel und Wert auswählen")
    return result


def numeric(value, name, minimum, maximum):
    try:
        converted = float(value)
    except (ValueError,TypeError):
        raise ValueError(f"{name}: Zahl fehlt") from None
    if not minimum <= converted <= maximum:
        raise ValueError(f"{name}: Wert außerhalb des zulässigen Bereichs")
    return converted


def geometry(values):
    if not isinstance(values, dict):
        raise ValueError("Ungültige Moduldaten")
    result = {
        "kwp": numeric(values.get("kwp"), "Modulleistung (kWp)", .01, 1000),
        "azimuth": numeric(values.get("azimuth"), "Ausrichtung", 0, 360) % 360,
        "tilt": numeric(values.get("tilt"), "Neigung", 0, 90),
    }
    coefficient = values.get("temperature_coefficient_pct")
    if coefficient not in (None, ""):
        result["temperature_coefficient_pct"] = numeric(coefficient, "Temperaturkoeffizient (%/°C)", -1, 0)
    group, limit = values.get("inverter"), values.get("ac_limit_w")
    if group not in (None, "") or limit not in (None, ""):
        result.update(
            inverter=text(group, "Wechselrichtername", limit=80).strip(),
            ac_limit_w=numeric(limit, "AC-Leistungsgrenze (W)", 50, 1_000_000),
        )
    return result


def training_station(value, has_history):
    if not value:
        return None
    if not has_history or not isinstance(value, dict):
        raise ValueError("Die Wetterquelle fürs Training braucht mindestens eine PV-Messreihe.")
    provider = value.get("provider")
    if provider == "satellite":
        from satellite_weather import SOURCE_IDS
        order = value.get("sources")
        if order is None:
            return {"provider": provider}
        if (not isinstance(order, list) or not order or
                any(not isinstance(model, str) or model not in SOURCE_IDS for model in order)
                or len(set(order)) != len(order)):
            raise ValueError("Wähle mindestens eine Satellitenquelle und verwende jede Quelle nur einmal.")
        return {"provider": provider, "sources": order}
    if provider == "dwd":
        identifier = text(value.get("id"), "DWD-Stationsnummer", limit=5)
        if not re.fullmatch(r"[0-9]{1,5}", identifier):
            raise ValueError("DWD-Stationsnummer muss numerisch sein.")
        return {"provider": provider, "id": identifier.zfill(5)}
    if provider in ("geosphere", "meteoswiss"):
        identifier = text(value.get("id"), "Stationskennung", limit=8)
        pattern = r"[0-9]{1,8}" if provider == "geosphere" else r"[A-Za-z]{3}"
        if not re.fullmatch(pattern, identifier):
            raise ValueError("Ungültige Stationskennung.")
        return {"provider": provider, "id": identifier.upper()}
    if provider == "csv":
        filename = text(value.get("file"), "Stationsdatei", limit=128)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.csv", filename):
            raise ValueError("Für die Stationsdatei einen einfachen CSV-Dateinamen angeben.")
        return {"provider": provider, "file": filename}
    raise ValueError("Unbekannte Quelle für Trainingswetter.")


def normalize(data, *, default_training_satellite=False):
    latitude = numeric(data.get("latitude",os.getenv("PV_LATITUDE")), "Breitengrad",-90,90)
    longitude = numeric(data.get("longitude",os.getenv("PV_LONGITUDE")), "Längengrad",-180,180)
    elevation = numeric(data.get("elevation_m",os.getenv("PV_ELEVATION",0)), "Höhe",-430,9000)
    timezone = text(data.get("timezone") or default_timezone(),"Zeitzone")
    try:
        plant_zone = ZoneInfo(timezone)
        origin = data.get("train_from") or os.getenv("PV_TRAIN_FROM")
        train_from = date.fromisoformat(origin) if origin else None
    except (ValueError, ZoneInfoNotFoundError, TypeError):
        raise ValueError("IANA-Zeitzone und Messbeginn im Format JJJJ-MM-TT angeben") from None
    if train_from is not None and train_from >= datetime.now(plant_zone).date():
        raise ValueError("Messbeginn muss in der Vergangenheit liegen")
    raw = data.get("strings")
    if raw is None:
        raw = json.loads(os.getenv("PV_STRINGS_JSON", "[]"))
    if not isinstance(raw, list) or not 1 <= len(raw) <= 16:
        raise ValueError("Zwischen einem und 16 Strings einrichten")
    strings = []
    inverter_limits = {}
    mapped = []
    for index, row in enumerate(raw, 1):
        if not isinstance(row, dict):
            raise ValueError("Ungültiger PV-String")
        name = text(row.get("name", ""), "Stringname", limit=80)
        key = text(row.get("id") or f"string_{index}", "String-ID", limit=50)
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", key) or key == "gesamt":
            raise ValueError("Ungültige String-ID. Kleinbuchstaben, Zahlen, - oder _ verwenden")
        unit = row.get("unit", "W")
        if unit not in ("W", "kW"):
            raise ValueError("Die Leistungseinheit muss W oder kW sein")
        string = {"name": name, "id": key, "unit": unit}
        if any(row.get(field) for field in ("db", "measurement", "field", "tag", "tag_value")):
            source = selection(row)
            string.update(source)
            mapped.append(tuple(source.values()))
        try:
            params = geometry(row.get("geometry", {}))
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from None
        string["geometry"] = params
        if group := params.get("inverter"):
            watts = params["ac_limit_w"]
            if inverter_limits.setdefault(group, watts) != watts:
                raise ValueError(f"{group} braucht eine gemeinsame AC-Leistungsgrenze")
        limit = row.get("inverter_limit_w")
        if limit not in (None, ""):
            if "db" not in string:
                raise ValueError(f"{name}: AC-Messfeld braucht eine Messquelle")
            string.update(inverter_limit_w=numeric(limit,"Wechselrichtergrenze",100,1_000_000),
                          ac_measurement=text(row.get("ac_measurement",""),"AC-Messreihe"),
                          ac_field=text(row.get("ac_field",""),"AC-Feld"))
        strings.append(string)
    if len({s["id"] for s in strings}) != len(strings):
        raise ValueError("String-IDs müssen eindeutig sein")
    if len(set(mapped)) != len(mapped):
        raise ValueError("Eine Messquelle ist mehreren Strings zugeordnet")
    if mapped and train_from is None:
        raise ValueError("Messbeginn für die zugeordneten Messreihen angeben")
    output=text(data.get("output_db") or os.getenv("PV_OUTPUT_DB","pv_prognose"),"Zieldatenbank")
    raw_link = data.get("influx", {})
    if raw_link is not None and not isinstance(raw_link, dict):
        raise ValueError("Ungültige InfluxDB-Messquelle")
    link = (connection(raw_link) if raw_link is not None and
            (raw_link.get("url") or os.getenv("INFLUX_URL")) else None)
    target=connection(data["output_influx"],use_env=False) if data.get("output_influx") else None
    if mapped and link is None:
        raise ValueError("InfluxDB-Verbindung für die gewählten Messreihen fehlt")
    if link is None and target is None:
        raise ValueError("InfluxDB-Verbindung für die Prognoseausgabe angeben")
    if same_influx(link,target or link) and output in {s.get("db") for s in strings}:
        raise ValueError("Für Prognosen eine separate Zieldatenbank verwenden")
    grid=data.get("forecast_weather_grid") or {"latitude":latitude,"longitude":longitude,"elevation_m":elevation}
    grid={"latitude":numeric(grid.get("latitude"),"Wetterpunkt Breitengrad",-90,90),
          "longitude":numeric(grid.get("longitude"),"Wetterpunkt Längengrad",-180,180),
          "elevation_m":numeric(grid.get("elevation_m"),"Wetterpunkt Höhe",-430,9000)}
    from output_config import forecast_options, normalized_export
    from mqtt_output import normalize_mqtt
    forecast = forecast_options(data.get("forecast",{}))
    if forecast["weather_benchmark"] and len(mapped) != len(strings):
        raise ValueError("Für den Wettermodellvergleich braucht jeder PV-String eine Messreihe.")
    kachelmann_key = weather_api_key(data.get("kachelmann_key", ""))
    export = normalized_export(data.get("export",{}),link,strings,output,target=target)
    mqtt = normalize_mqtt(data.get("mqtt",{}))
    from shade_settings import normalize_overrides, normalize_periods
    ids = {s["id"] for s in strings}
    shade_overrides = normalize_overrides(data.get("shade_overrides", {}), ids)
    shade_periods = normalize_periods(data.get("shade_periods", {}), ids)
    use_training_weather = data.get("use_training_weather", True)
    if not isinstance(use_training_weather, bool):
        raise ValueError("Trainingswetter muss ein- oder ausgeschaltet sein.")
    default_station = {"provider": "satellite"} if mapped and default_training_satellite else None
    station = training_station(data.get("training_station", default_station), bool(mapped))
    from terrain_horizon import normalise_horizon
    horizon = normalise_horizon(data.get("terrain_horizon"), latitude, longitude)
    return {"latitude":latitude,"longitude":longitude,"elevation_m":elevation,"timezone":timezone,
            "terrain_horizon":horizon,"training_station":station,"use_training_weather":use_training_weather,
            "train_from":train_from.isoformat() if train_from else None,"strings":strings,"output_db":output,
            "forecast_weather_grid":grid,"influx":link,"forecast":forecast,"export":export,"kachelmann_key":kachelmann_key,
            "shade_overrides":shade_overrides,"shade_periods":shade_periods,"output_influx":target,"mqtt":mqtt}


def weather_api_key(value):
    key = text(value, "Kachelmannwetter API-Schlüssel", optional=True, limit=512).strip()
    if any(not 33 <= ord(char) <= 126 for char in key):
        raise ValueError("Ungültiger Kachelmannwetter API-Schlüssel")
    return key


def load():
    values=json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    return normalize(values)


def influx_headers(link):
    if link.get("version")=="2":
        return {"Authorization":"Token "+link["token"]}
    if not link["user"]:
        return {}
    raw=(link["user"]+":"+link["password"]).encode()
    return {"Authorization":"Basic "+base64.b64encode(raw).decode()}


def influx_query(link, statement, *, db=None, precision=None, write=False, timeout=15):
    params={"db":db,"epoch":precision}
    params={k:v for k,v in params.items() if v is not None}
    if not write:
        params["q"]=statement
    headers=influx_headers(link)
    if write:
        headers["Content-Type"]="application/x-www-form-urlencoded"
    query=Request(link["url"]+"/query?"+urlencode(params),
                  data=urlencode({"q":statement}).encode() if write else None,headers=headers)
    with urlopen(query,timeout=timeout) as response:
        payload=json.load(response)
    if payload.get("error"):
        raise ValueError(payload["error"])
    row=payload.get("results",[{}])[0]
    if row.get("error"):
        raise ValueError(row["error"])
    return row.get("series",[])


def tag_filter(source):
    return (quoted(source["tag"])+" = "+quoted(source["tag_value"],"'")) if source.get("tag") else ""


def available(link, what, **context):
    db=context.get("db")
    measurement=context.get("measurement")
    names={
        "db": ("SHOW DATABASES", "name"),
        "measurement": ("SHOW MEASUREMENTS", "name"),
    }
    if what=="retention" and link.get("version")=="2":
        from influx_v2 import mappings
        return sorted({row["retention_policy"] for row in mappings(link,text(db,"Datenbank"))})
    if what in names:
        query,column=names[what]
    elif what in ("field","all_field"):
        query,column=f"SHOW FIELD KEYS FROM {quoted(text(measurement,'Messreihe'))}","fieldKey"
    elif what=="retention":
        query,column=f"SHOW RETENTION POLICIES ON {quoted(text(db,'Datenbank'))}","name"
    elif what=="tag":
        query,column=f"SHOW TAG KEYS FROM {quoted(text(measurement,'Messreihe'))}","tagKey"
    elif what=="tag_value":
        field=text(context.get("tag",""),"Tag-Schlüssel")
        query,column=f"SHOW TAG VALUES FROM {quoted(text(measurement,'Messreihe'))} WITH KEY = {quoted(field)}","value"
    else:
        raise ValueError("Unbekannte Metadaten-Abfrage")
    if what!="db":
        db=text(db,"Datenbank")
    output=set()
    for series in influx_query(link,query,db=db if what!="db" else None):
        for values in series.get("values", []):
            item=dict(zip(series["columns"],values))
            if what!="field" or item["fieldType"] in NUMERIC:
                output.add(item[column])
    return sorted(output,key=str.casefold)


def history(config, source):
    link=config["influx"]
    series=quoted(source["measurement"])
    field=quoted(source["field"])
    lower=quoted(config["train_from"]+"T00:00:00Z","'")
    where=f"time >= {lower} AND time < now()"
    if tags:=tag_filter(source):
        where+=" AND "+tags
    stamps=[]
    for aggregate in ("first","last"):
        data=influx_query(link,f"SELECT {aggregate}({field}) FROM {series} WHERE {where}",db=source["db"])
        samples=data[0]["values"] if data else []
        if samples and isinstance(samples[0][-1],(int,float)):
            stamps.append(samples[0][0])
    start, stop = stamps if len(stamps) == 2 else (None, None)
    duration = (datetime.fromisoformat(stop).date() - datetime.fromisoformat(start).date()).days + 1 if start else 0
    return {"name": source["name"], "from": start, "to": stop, "days": duration}
