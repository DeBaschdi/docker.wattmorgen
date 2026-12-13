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

"""Historical observations for PV training. Forecast inputs are independent."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO
import json
import math
from pathlib import Path
import re
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd

import alpine_stations
from settings import ROOT, influx_query, quoted, tag_filter, training_station
from beam_shade import matched_minutes
import satellite_weather

BASE = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/"
PRODUCTS = {"solar": ("SOLAR", {"GS_10": "ghi", "DS_10": "dhi"}),
            "air_temperature": ("TU", {"TT_10": "temp"}),
            "wind": ("wind", {"FF_10": "wind"})}
RANGES = {"ghi": (0, 1700), "dhi": (0, 1200), "temp": (-55, 60), "wind": (0, 70)}
CSV_FIELDS = {"ghi_w_m2": "ghi", "dhi_w_m2": "dhi", "temp_c": "temp", "wind_m_s": "wind"}


def empty():
    return pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"), columns=list(RANGES), dtype=float)


def download(path, cache, max_age=None, *, url=None):
    target = cache / path.replace("/", "_")
    if target.is_file() and (max_age is None or time.time()-target.stat().st_mtime < max_age):
        return target.read_bytes()
    cache.mkdir(parents=True, exist_ok=True)
    try:
        with urlopen(url or BASE + path, timeout=30 if url else 16) as response:
            data = response.read()
    except OSError:
        if target.is_file():
            return target.read_bytes()
        raise
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as handle:
        handle.write(data)
        temporary = handle.name
    Path(temporary).replace(target)
    return data


def dwd_stations():
    cache = ROOT / "training-weather" / "dwd"
    path = "solar/historical/zehn_min_sd_Beschreibung_Stationen.txt"
    rows = download(path, cache, 86400).decode("latin-1").splitlines()[2:]
    for row in rows:
        try:
            identifier, first, last, altitude, lat, lon, name = row.strip().split(maxsplit=6)
            first, last = pd.Timestamp(first).date(), pd.Timestamp(last).date()
            name = re.split(r"\s{2,}", name)[0]
            yield ("dwd", identifier, name, "DWD", float(lat), float(lon), float(altitude), first, last)
        except (ValueError, TypeError):
            continue


def registered_stations(since, end, timezone):
    catalog = ROOT / "weather-stations" / "stations.json"
    if not catalog.is_file():
        return
    entries = json.loads(catalog.read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise ValueError("stations.json must contain a list of stations")
    first = pd.Timestamp(since, tz=timezone).tz_convert("UTC")
    stop = pd.Timestamp(end+pd.Timedelta(days=1), tz=timezone).tz_convert("UTC")
    for entry in entries:
        try:
            filename = training_station({"provider": "csv", "file": entry["file"]}, True)["file"]
            name, source = str(entry["name"]).strip(), str(entry["source"]).strip()
            lat, lon, altitude = (float(entry[key]) for key in ("latitude", "longitude", "elevation_m"))
            if not name or not source or not -90 <= lat <= 90 or not -180 <= lon <= 180 or not math.isfinite(altitude):
                continue
            data = observations({"provider": "csv", "file": filename}, first, stop)
            if data.empty:
                continue
            yield ("csv", filename, name, source, lat, lon, altitude,
                   data.index[0].tz_convert(timezone).date(), data.index[-1].tz_convert(timezone).date())
        except (KeyError, OSError, TypeError, ValueError):
            continue


def remote_load(provider, *, as_json=False):
    cache = ROOT / "training-weather" / provider
    def load(url, name, max_age):
        raw = download(name, cache, max_age, url=url)
        return json.loads(raw) if as_json else raw
    return load


def station_candidates(latitude, longitude, elevation, start=None, timezone="UTC"):
    try:
        timezone = ZoneInfo(timezone)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        raise ValueError("Ungültige Zeitzone für die Stationssuche.") from None
    end = pd.Timestamp.now(tz=timezone).date()
    since = pd.Timestamp(start).date() if start else end-pd.Timedelta(days=365)
    stations = list(registered_stations(since, end, timezone))
    errors = []
    catalogs = [dwd_stations]
    # The search radius also covers stations across national borders.
    if 45 <= latitude <= 50 and 8 <= longitude <= 19:
        catalogs.append(lambda: alpine_stations.geosphere_catalog(remote_load("geosphere", as_json=True), end))
    if 44 <= latitude <= 49 and 4 <= longitude <= 12:
        catalogs.append(lambda: alpine_stations.swiss_catalog(remote_load("meteoswiss"), end))
    with ThreadPoolExecutor(max_workers=3) as executor:
        for job in [executor.submit(lambda read: list(read()), catalog) for catalog in catalogs]:
            try:
                stations.extend(job.result())
            except (OSError, ValueError, KeyError) as error:
                errors.append(error)
    if not stations and errors:
        raise errors[0]
    result = []
    for provider, identifier, name, source, lat, lon, altitude, first, last in stations:
        if not all(math.isfinite(value) for value in (lat, lon, altitude)):
            continue
        height = altitude - elevation
        phi1, phi2 = math.radians(latitude), math.radians(lat)
        delta = math.radians(lon-longitude)
        h = math.sin((phi2-phi1)/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(delta/2)**2
        distance = 6371*2*math.asin(math.sqrt(min(1, h)))
        overlap = (min(last, end)-max(since, first)).days + 1
        if overlap <= 0 or distance > 100:
            continue
        result.append({"provider": provider, "id": identifier, "name": name, "source": source,
                       "distance_km": round(distance, 1),
                       "elevation_m": int(altitude), "delta_m": int(height),
                       "from": first.isoformat(), "to": last.isoformat()})
    return sorted(result, key=lambda x: (x["distance_km"], abs(x["delta_m"])))


def nearby(latitude, longitude, elevation, start=None, timezone="UTC"):
    result = station_candidates(latitude, longitude, elevation, start, timezone)
    timezone = ZoneInfo(timezone)
    end = pd.Timestamp.now(tz=timezone).date()
    since = pd.Timestamp(start).date() if start else end - pd.Timedelta(days=365)
    result.sort(key=lambda x: x["distance_km"] + abs(x["delta_m"])/10)
    first = pd.Timestamp(since, tz=timezone).tz_convert("UTC")
    stop = pd.Timestamp(end+pd.Timedelta(days=1), tz=timezone).tz_convert("UTC")

    def check(station):
        spec = {"provider": station["provider"], "id": station["id"], "file": station["id"]}
        try:
            if station["provider"] == "dwd":
                counts = dwd_radiation_counts(station["id"], first, stop, timezone)
            else:
                counts = radiation_days(observations(spec, first, stop), timezone)
        except (OSError, ValueError, KeyError, BadZipFile):
            return {**station, "recommended": False, "radiation": None}
        return {**station, "radiation": counts, "recommended": (
            station["distance_km"] <= 35 and abs(station["delta_m"]) <= 150
            and counts["paired_days"] >= 90 and counts["seasons"] == 4)}

    with ThreadPoolExecutor(max_workers=4) as executor:
        checked = list(executor.map(check, result[:10]))
    return sorted(checked, key=lambda row: not row["recommended"])


def radiation_observations(station, first, stop):
    if station["provider"] == "dwd":
        entry = station["id"]
        rows = dwd_product("solar", entry, first, stop, ROOT / "training-weather" / "dwd")
        return valid_observations(rows.loc[(rows.index >= first) & (rows.index < stop)])
    spec = {"provider": station["provider"], "id": station["id"], "file": station["id"]}
    return observations(spec, first, stop)


def read_csv(filename, first, stop):
    directory = (ROOT / "weather-stations").resolve()
    path = (directory / filename).resolve()
    if path.parent != directory or not path.is_file():
        raise ValueError("Stationsdatei fehlt unter /state/weather-stations.")
    data = pd.read_csv(path)
    if "time" not in data or not CSV_FIELDS.keys() & set(data):
        raise ValueError("Stations-CSV braucht time und mindestens eine Wettermessspalte.")
    stamps = data.pop("time").astype(str)
    if not stamps.str.contains(r"(?:Z|[+-]\d{2}:\d{2})$", regex=True).all():
        raise ValueError("Stationszeit braucht ISO 8601 mit UTC oder Zeitversatz.")
    data.index = pd.to_datetime(stamps.map(datetime.fromisoformat), utc=True)
    if data.index.has_duplicates:
        raise ValueError("Stationszeitpunkte müssen eindeutig sein.")
    data = data.rename(columns=CSV_FIELDS).sort_index()
    return data.loc[first:stop, [key for key in RANGES if key in data]]


def dwd_product(kind, station, first, stop, cache):
    name, columns = PRODUCTS[kind]
    history_path = f"{kind}/historical/"
    listing = download(history_path, cache, 86400).decode()
    pattern = rf'href="(10minutenwerte_{name}_{station}_(\d{{8}})_(\d{{8}})_hist\.zip)"'
    parts = []
    for filename, start, end in re.findall(pattern, listing):
        if pd.Timestamp(end, tz="UTC") < first.normalize() or pd.Timestamp(start, tz="UTC") >= stop:
            continue
        parts.append((history_path + filename, None))
    if stop >= pd.Timestamp.now(tz="UTC")-pd.Timedelta(days=570):
        parts.append((f"{kind}/recent/10minutenwerte_{name}_{station}_akt.zip", 86400))
    frames = []
    errors = []
    for filename, age in parts:
        try:
            with ZipFile(BytesIO(download(filename, cache, age))) as archive:
                entry = next((name for name in archive.namelist() if name.startswith("produkt_")), None)
                if entry is None:
                    raise ValueError("DWD-Produktdatei fehlt.")
                with archive.open(entry) as source:
                    data = pd.read_csv(source, sep=";", encoding="latin-1", skipinitialspace=True)
            data.columns = data.columns.str.strip()
            data.index = pd.to_datetime(data["MESS_DATUM"].astype(str), format="%Y%m%d%H%M", utc=True)
            data.index -= pd.Timedelta(minutes=5)
            data = data.loc[(data.index>=first)&(data.index<stop), list(columns)].rename(columns=columns)
            data = data.replace(-999.0, np.nan)
            if kind == "solar":
                data *= (10000/600)
            frames.append(data)
        except (OSError, ValueError, BadZipFile) as error:
            if not isinstance(error, HTTPError) or error.code != 404:
                errors.append(error)
    if not frames:
        if errors:
            raise OSError(f"{kind}: DWD-Stationsarchiv konnte nicht gelesen werden.") from errors[0]
        return empty()[list(columns.values())]
    data = pd.concat(frames)
    return data.loc[~data.index.duplicated(keep="first")].sort_index()


def observations(spec, first, stop, *, config=None):
    if not spec:
        return empty()
    provider = spec["provider"]
    if provider == "satellite":
        return satellite_weather.observations(config, first, stop, ROOT / "training-weather" / "satellite")
    if provider == "csv":
        data = read_csv(spec["file"], first, stop)
    elif provider == "geosphere":
        data = alpine_stations.geosphere_observations(spec["id"], first, stop, remote_load(provider, as_json=True))
    elif provider == "meteoswiss":
        data = alpine_stations.swiss_observations(spec["id"], first, stop, remote_load(provider, as_json=True),
                                                      remote_load(provider))
    else:
        cache = ROOT / "training-weather" / "dwd"
        with ThreadPoolExecutor(max_workers=3) as executor:
            jobs = {kind: executor.submit(dwd_product, kind, spec["id"], first, stop, cache) for kind in PRODUCTS}
            parts, failures = [], []
            for name, result in jobs.items():
                try:
                    parts.append(result.result())
                except (OSError, ValueError) as error:
                    failures.append(error)
        if failures and not any(len(part) for part in parts):
            raise OSError("DWD-Stationsarchiv konnte nicht gelesen werden.") from failures[0]
        data = pd.concat(parts, axis=1).sort_index() if parts else empty()
    return valid_observations(data.loc[(data.index >= first) & (data.index < stop)])


def valid_observations(rows):
    data = rows.reindex(columns=list(RANGES))
    for key, (low, high) in RANGES.items():
        values = pd.to_numeric(data[key], errors="coerce")
        data[key] = values.where(values.between(low, high))
    data["dhi"] = data.dhi.where(data.dhi <= data.ghi+5)
    return data.dropna(how="all")


def radiation_days(rows, timezone):
    daylight = rows.ghi.ge(80)
    paired = rows.index[daylight & rows.dhi.notna()].tz_convert(timezone)
    return {"global_days": rows.index[daylight].tz_convert(timezone).normalize().nunique(),
            "paired_days": paired.normalize().nunique(),
            "seasons": len(np.unique(paired.month % 12 // 3))}


def dwd_radiation_counts(station, first, stop, timezone):
    cache = ROOT / "training-weather" / "dwd"
    target = cache / f"radiation-counts-{station}.json"
    period = [first.isoformat(), stop.date().isoformat(), str(timezone)]
    if target.is_file():
        summary = json.loads(target.read_text(encoding="utf-8"))
        if summary["period"] == period:
            return summary["radiation"]
    # The solar catalogue also lists sunshine-only stations. Check parameters
    # before requesting measurement archives for those stations.
    path = f"solar/meta_data/Meta_Daten_zehn_min_sd_{station}.zip"
    with ZipFile(BytesIO(download(path, cache, 86400))) as archive:
        info = archive.read(f"Metadaten_Parameter_{station}.txt").decode("latin-1")
    rows = (dwd_product("solar", station, first, stop, cache) if ";GS_10;" in info else empty())
    summary = {"period": period, "radiation": radiation_days(valid_observations(rows), timezone)}
    with tempfile.NamedTemporaryFile(mode="w", dir=cache, encoding="utf-8", delete=False) as handle:
        json.dump(summary, handle)
        temporary = Path(handle.name)
    temporary.replace(target)
    return summary["radiation"]


def aligned(station, times):
    """Match nearby observations per field, without filling long gaps."""
    if "duration" in station:
        centers = matched_minutes(times, station)
        return station.reindex(centers)[list(RANGES)].set_axis(times)
    return pd.DataFrame({key: station[key].dropna().reindex(
        times, method="nearest", tolerance=pd.Timedelta(minutes=5)) for key in station}, index=times)


def pv_days(config, first, stop):
    """Report only UTC days with actual PV data in at least one configured string."""
    days = set()
    for source in config["strings"]:
        if "db" not in source:
            continue
        where = f"time >= {int(first.timestamp())}s AND time < {int(stop.timestamp())}s"
        if tags := tag_filter(source):
            where += " AND " + tags
        query = (f'SELECT count({quoted(source["field"])}) FROM {quoted(source["measurement"])} '
                 f'WHERE {where} GROUP BY time(1d) fill(none)')
        result = influx_query(config["influx"], query, db=source["db"], precision="s", timeout=12)
        days.update(pd.Timestamp(stamp, unit="s", tz="UTC").normalize()
                    for series in result for stamp, count in series["values"] if count >= 6)
    return days


def coverage(config, sources):
    spec = config.get("training_station")
    if not spec:
        return None
    periods = [(pd.Timestamp(source["from"]), pd.Timestamp(source["to"]))
               for source in sources if source.get("from")]
    if not periods:
        return {"available": False, "fields": {}, "days": 0}
    first = min(left for left, _ in periods)
    stop = max(right for _, right in periods)
    rows = observations(spec, first, stop+pd.Timedelta(seconds=1), config=config)
    fields = {}
    timezone = config.get("timezone", "UTC")
    in_pv_range = np.zeros(len(rows), dtype=bool)
    for left,right in periods:
        in_pv_range |= (rows.index >= left) & (rows.index <= right)
    days_with_pv = pv_days(config, first, stop)
    rows = rows.loc[in_pv_range & rows.index.normalize().isin(days_with_pv)]
    for key in RANGES:
        valid = rows[key].dropna()
        if len(valid):
            intervals = valid.index.to_series().diff().dt.total_seconds().div(60)
            cadence = intervals[intervals.between(0.1, 120)].median()
            fields[key] = {"from": valid.index[0].isoformat(), "to": valid.index[-1].isoformat(),
                           "samples": len(valid), "days": valid.index.tz_convert(timezone).normalize().nunique(),
                           "interval_min": round(float(cadence), 1) if pd.notna(cadence) else None}
    qualified = rows.ghi.ge(80) | rows.temp.notna() | rows.wind.notna()
    days = rows.index[qualified].tz_convert(timezone).normalize().nunique()
    return {"available": bool(days), "fields": fields, "days": days, "radiation": radiation_days(rows, timezone)}
