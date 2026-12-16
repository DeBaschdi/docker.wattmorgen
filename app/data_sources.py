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

"""Data access for the local PV forecast. All internal times are UTC."""
from concurrent.futures import ThreadPoolExecutor
import json
import hashlib
import logging
import os
from pathlib import Path
from threading import Lock
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

STATE = Path(os.environ.get("PV_STATE", "/state"))
APP = Path(__file__).parent
from settings import ROOT, canonical_influx, load, quoted, tag_filter, influx_query
from export_queue import ExportQueue
from outputs import Point, map_output, write_points
from weather_models import MODELS, VARS, weather_choices
from weather_schedule import RUNS, plan_for

SETTINGS = load()
CONNECTION = SETTINGS["influx"]
DESTINATION = canonical_influx(SETTINGS)
CFG = {key:value for key,value in SETTINGS.items() if key not in ("influx","export","shade_overrides","shade_periods","output_influx","kachelmann_key")}
EXPORT = SETTINGS["export"]
CUSTOM_EXPORT = ExportQueue(ROOT / "influx-export.sqlite3", EXPORT) if EXPORT["mode"] == "custom" else None
FORECAST = CFG["forecast"]
INFLUX = (CONNECTION or DESTINATION)["url"]
DB = CFG["output_db"]
STRINGS = CFG["strings"]
MEASURED = [spec for spec in STRINGS if "db" in spec]
FORECAST_GRID = CFG["forecast_weather_grid"]
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
WEATHER_COLUMNS = dict(zip(VARS.split(","), ["ghi", "dni", "dhi", "temp", "wind"]))
FORECAST_REQUIRED = ["ghi", "dni", "dhi", "wind"]
TZ = CFG["timezone"]
MQTT_OUTPUT = None
WEATHER_POOL = ThreadPoolExecutor(max_workers=3)
BACKGROUND_RUNS = {}
BACKGROUND_LOCK = Lock()


def get_json(url, params, timeout=30):
    request = Request(url + "?" + urlencode(params), headers={"User-Agent": "PV-Prognose/1.0"})
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def query(database, statement, precision="s", *, output=None):
    link = DESTINATION if (database==DB if output is None else output) else CONNECTION
    return influx_query(link, statement, db=database, precision=precision, timeout=60)

def frame(database, statement, precision="s", *, output=None):
    series = query(database, statement, precision, output=output)
    if not series:
        return pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"))
    points = []
    for item in series:
        part = pd.DataFrame(item["values"], columns=item["columns"])
        for key, value in item.get("tags", {}).items():
            part[key] = value
        points.append(part)
    data = pd.concat(points, ignore_index=True)
    data.index = pd.to_datetime(data.pop("time"), unit=precision, utc=True)
    return data.sort_index()


def time_filter(start, end):
    return f"time >= {int(start.timestamp())}s AND time < {int(end.timestamp())}s"


def actual(start, end, interval="1m", train=False):
    groups = {}
    for spec in MEASURED:
        key = (spec["db"],spec["measurement"],spec["tag"],spec["tag_value"])
        groups.setdefault(key,[]).append(spec)
    frames = []
    for (db,measurement,tag,tag_value), specs in groups.items():
        selectors = [f'mean({quoted(spec["field"])}) AS {quoted(spec["id"])}' for spec in specs]
        if train:
            selectors.extend(f'count({quoted(spec["field"])}) AS {quoted("count_"+spec["id"])}' for spec in specs)
        where = time_filter(start,end)
        if filter_value := tag_filter(specs[0]):
            where += " AND " + filter_value
        data = frame(db, f'SELECT {",".join(selectors)} FROM {quoted(measurement)} WHERE {where} GROUP BY time({interval}) fill(none)', output=False)
        for spec in specs:
            if spec["unit"]=="kW" and spec["id"] in data:
                data[spec["id"]] *= 1000
        frames.append(data)
    desired = [s["id"] for s in STRINGS]
    if train:
        desired.extend(f"count_{s['id']}" for s in STRINGS)
    if train:
        ac_groups = {}
        for spec in MEASURED:
            if "inverter_limit_w" in spec:
                key = (spec["db"],spec["ac_measurement"],spec["ac_field"])
                ac_groups.setdefault(key,[]).append(spec["id"])
        for (db,measurement,field), ids in ac_groups.items():
            where = time_filter(start,end)
            values = frame(db, f'SELECT max({quoted(field)}) AS "watts" FROM {quoted(measurement)} WHERE {where} GROUP BY time({interval}) fill(none)', output=False)
            frame_ac = pd.DataFrame({"ac_"+scope:values.get("watts") for scope in ids},index=values.index)
            frames.append(frame_ac)
            desired.extend("ac_"+scope for scope in ids)
    if not frames:
        return pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"), columns=desired, dtype=float)
    return pd.concat(frames,axis=1).sort_index().reindex(columns=desired)


def atomic_json(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, allow_nan=False)
    temporary.replace(path)


def weather_params():
    return {"latitude": CFG["latitude"], "longitude": CFG["longitude"], "elevation": CFG["elevation_m"],
            "timezone": "UTC", "timeformat": "unixtime", "wind_speed_unit": "ms"}


def as_weather(records, interval):
    data = pd.DataFrame(records).rename(columns={**WEATHER_COLUMNS, "snow_depth": "snow"})
    if data.empty:
        raise ValueError("Keine Wetterdaten geliefert")
    data.index = pd.to_datetime(data.pop("time"), unit="s", utc=True) - interval / 2
    return data.sort_index().astype(float)


WEATHER_META = ["weather_model","weather_interval_min"]
HOURLY_EXTRAS = ("relative_humidity_2m,dew_point_2m,cloud_cover,cloud_cover_low,cloud_cover_mid,"
                 "cloud_cover_high,weather_code,precipitation,temperature_2m,wind_speed_10m,"
                 "pressure_msl,sunshine_duration,snow_depth")


def weather_from_snapshot(snapshot, first, stop):
    params = snapshot["parameters"]
    model = params["models"]
    step = 15 if "minutely_15" in params else 60
    response = snapshot["response"]
    hourly=pd.DataFrame(response["hourly"]).rename(columns={"relative_humidity_2m":"rh","cloud_cover_low":"low_cloud"})
    hourly.index=pd.to_datetime(hourly.pop("time"),unit="s",utc=True)
    if step==15:
        weather=as_weather(response["minutely_15"],pd.Timedelta(minutes=15))
        times=weather.index.union(hourly.index)
        humidity=hourly[["rh","low_cloud"]].reindex(times).sort_index().interpolate(method="time",limit_area="inside")
        weather=weather.join(humidity.reindex(weather.index))
    else:
        # Hourly irradiance is an average for the preceding hour. Repeat its
        # value in four quarters without extrapolating past the final hour.
        columns = ["ghi","dni","dhi","temp","wind","rh","low_cloud"]
        if "source_interval_min" in hourly:
            columns.append("source_interval_min")
        hourly_weather=hourly.rename(columns=WEATHER_COLUMNS).reindex(columns=columns)
        values=[hourly_weather.set_axis(hourly_weather.index-pd.Timedelta(minutes=minute))
                for minute in (52.5,37.5,22.5,7.5)]
        weather=pd.concat(values).sort_index()
    if "temp" not in weather:
        weather["temp"] = float("nan")
    weather=weather.loc[(weather.index>=first)&(weather.index<stop)].dropna(subset=FORECAST_REQUIRED)
    interval = weather.pop("source_interval_min") if "source_interval_min" in weather else step
    return weather.assign(weather_model=model,weather_interval_min=interval)


def forecast_run(params, model, requested_days, first, stop):
    query_params = {**params,"models":model.api_model,
                    "forecast_days":max(2,min(model.max_days,requested_days+2)),"past_days":1}
    if model.step==15:
        query_params.update(minutely_15=VARS,hourly=HOURLY_EXTRAS)
    else:
        query_params["hourly"] = HOURLY_EXTRAS+","+ ",".join(VARS.split(",")[:3])
    requested=pd.Timestamp.now(tz="UTC")
    response = (model.forecast(query_params, timeout=30, api_key=SETTINGS["kachelmann_key"])
                if model.paid else model.forecast(query_params, timeout=30))
    received=pd.Timestamp.now(tz="UTC")
    raw={"requested_at":requested.isoformat(),"received_at":received.isoformat(),
         "provider":model.endpoint,"parameters":query_params,"response":response}
    return weather_from_snapshot(raw, first, stop),raw


def scheduled_forecast(params, model, first, stop):
    key = ("forecast", model.key, tuple(sorted(params.items())))
    days = max(FORECAST["weather_days"], 1)

    def download():
        values, raw = forecast_run(params, model, days, first.floor("D")-pd.Timedelta(days=1),
                                   stop.ceil("D")+pd.Timedelta(days=1))
        if values.empty or values.index.max() + pd.Timedelta(minutes=7.5) <= pd.Timestamp.now(tz="UTC"):
            raise ValueError("Keine vollständigen künftigen PV-Wetterintervalle")
        response = raw.get("response", {})
        data = {field:response.get(field) for field in ("hourly", "minutely_15", "runs")}
        signature = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest() if response else None
        return (values, raw), signature, response.get("retry_at")

    answer = RUNS.latest(key, f"weather/{model.key}", plan_for(model), download)
    if answer is not None:
        values, snapshot = answer
        return values.loc[(values.index >= first) & (values.index < stop)], snapshot


def model_run(params, model, days, first, stop):
    if not model.background:
        return scheduled_forecast(params, model, first, stop)
    # Slow GRIB downloads progress separately from the runtime refresh and the benchmark.
    key = (model.key, tuple(sorted(params.items())), first)
    with BACKGROUND_LOCK:
        for expired in [item for item in BACKGROUND_RUNS if item[2] < first and (BACKGROUND_RUNS[item][0] is None or BACKGROUND_RUNS[item][0].done())]:
            BACKGROUND_RUNS.pop(expired)
        task, clock, previous = BACKGROUND_RUNS.get(key, (None, float("-inf"), None))
        now = time.monotonic()
        if task is not None and task.done():
            try:
                previous = task.result() or previous
            except (OSError, ValueError, KeyError) as error:
                logging.warning("%s: Wetterabruf fehlgeschlagen: %s", model.label, error)
            task = None
        if task is None and now - clock >= 300:
            task = WEATHER_POOL.submit(scheduled_forecast, params, model, first, stop)
            clock = now
        BACKGROUND_RUNS[key] = (task, clock, previous)
        if previous is not None and pd.Timestamp.now(tz="UTC") - pd.Timestamp(previous[1]["received_at"]) < pd.Timedelta(hours=12):
            values, snapshot = previous
            return values.loc[values.index < stop], snapshot


class WeatherUnavailable(ValueError):
    """No still-usable forecast covers the selected weather point."""


def live_weather(include_snapshot=False, *, comparison=False, model=None):
    params=weather_params()
    if not comparison:
        params.update(latitude=FORECAST_GRID["latitude"],longitude=FORECAST_GRID["longitude"],
                      elevation=FORECAST_GRID["elevation_m"],cell_selection="nearest")
    days=1 if comparison else FORECAST["weather_days"]
    method="d2" if comparison else model or FORECAST["weather_model"]
    current=pd.Timestamp.now(tz=TZ).normalize()
    first=current.tz_convert("UTC")-pd.Timedelta(minutes=30)
    stop=(current+pd.DateOffset(days=days+1)).tz_convert("UTC")+pd.Timedelta(minutes=30)
    required=pd.date_range(first+pd.Timedelta(minutes=7.5),stop,freq="15min",inclusive="left")
    choices = weather_choices(method, FORECAST.get("weather_chain"))
    weather=None
    raw=None
    extras=[]
    for choice in choices:
        try:
            result = model_run(params, MODELS[choice], days, first, stop)
            if result is None:
                continue
            values, snapshot = result
        except (OSError,ValueError,KeyError) as error:
            if len(choices)==1:
                raise
            logging.warning("%s: Wetterabruf fehlgeschlagen: %s",MODELS[choice].label,error)
            continue
        if values.empty:
            continue
        if weather is None:
            weather,raw=values,snapshot
        else:
            weather=pd.concat([weather,values.loc[~values.index.isin(weather.index)]]).sort_index()
            extras.append(snapshot)
        if required.isin(weather.index).all():
            break
    if weather is None:
        raise WeatherUnavailable("Keine Wetterdaten für den gewählten Zeitraum")
    if include_snapshot:
        return weather, {**raw, "fallback_runs": extras}
    return weather


def archive_params(start, end):
    return {**weather_params(), "start_date": start.date().isoformat(),
            "end_date": (end - pd.Timedelta(seconds=1)).date().isoformat(),
            "models": "era5_seamless"}


def training_inputs(progress=lambda *_: None, *, refresh_pv=False, stage_progress=None, through=None):
    cache = STATE / "training"
    cache.mkdir(exist_ok=True)
    start = pd.Timestamp(CFG["train_from"], tz="UTC")
    use_weather = CFG.get("use_training_weather", True)
    # Only use complete UTC days. ERA5 is available with a delay.
    end = pd.Timestamp.now(tz="UTC").normalize()
    if use_weather:
        end -= pd.Timedelta(days=6)
    if through is not None:
        end = min(end, through) if use_weather else through
    empty_weather = pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"),
                                 columns=[*WEATHER_COLUMNS.values(), "snow", "cloud_cover"], dtype=float)
    if end <= start:
        return pd.DataFrame(), empty_weather if use_weather else None
    periods = []
    cursor = start
    while cursor < end:
        stop = min(end, cursor + pd.DateOffset(months=3))
        periods.append((cursor, stop))
        cursor = stop
    pv_parts, weather_parts = [], []
    weather_periods = []
    for number, (left, right) in enumerate(periods, 1):
        block = f"Block {number} von {len(periods)}"
        if stage_progress:
            stage_progress("pv_quarters", 100 * (number-1) // len(periods), f"PV-Viertelstundenwerte laden · {block}")
        complete = right == left + pd.DateOffset(months=3)
        cache_id = left.strftime("%Y%m")
        actual_path = cache / f"sma-{cache_id}.pkl"
        if complete and actual_path.exists() and not refresh_pv:
            pv = pd.read_pickle(actual_path)
        else:
            pv = actual(left, right, "15m", train=True)
            if complete and pv.empty and refresh_pv:
                actual_path.unlink(missing_ok=True)
            if complete and not pv.empty:
                tmp = actual_path.with_suffix(".tmp")
                pv.to_pickle(tmp)
                tmp.replace(actual_path)
        if pv.empty:
            continue
        pv_parts.append(pv)
        logging.info("Trainingsdaten %s bis %s · %s PV-Intervalle", left.date(), right.date(), len(pv))
        if stage_progress is None:
            phase = "Historische PV- und Wetterdaten" if use_weather else "Historische PV-Messwerte"
            progress(5 + int(22 * number / len(periods)), f"{phase} · {block}")
        if use_weather:
            weather_periods.append((left, right, complete, cache / f"era5-{cache_id}.json"))
    if stage_progress:
        stage_progress("pv_quarters", 100)
    missing_cloud = []
    for number, (left, right, complete, weather_path) in enumerate(weather_periods, 1):
        if stage_progress:
            block = f"Block {number} von {len(weather_periods)}"
            stage_progress("era5", 90 * (number-1) // len(weather_periods), f"Historisches Wetter laden · {block}")
        if complete and weather_path.exists():
            weather = json.loads(weather_path.read_text())
            if "cloud_cover" not in weather:
                missing_cloud.append((weather_path, weather))
        else:
            params = {**archive_params(left, right), "hourly": VARS + ",snow_depth,cloud_cover"}
            weather = get_json(ARCHIVE, params, timeout=60)["hourly"]
            if complete:
                atomic_json(weather_path, weather)
        weather_parts.append(weather)
    if missing_cloud:
        message = "Wolkenbedeckung aus dem Wetterarchiv ergänzen"
        if stage_progress:
            stage_progress("era5", 90, message)
        else:
            progress(28, message)
        # Fill the additional variable in old cached quarters with one archive request.
        first = min(rows["time"][0] for _, rows in missing_cloud)
        last = max(rows["time"][-1] for _, rows in missing_cloud)
        params = archive_params(pd.Timestamp(first, unit="s", tz="UTC"),
                                pd.Timestamp(last + 3600, unit="s", tz="UTC"))
        params["hourly"] = "cloud_cover"
        archive = get_json(ARCHIVE, params, timeout=60)["hourly"]
        cloud = dict(zip(archive["time"], archive["cloud_cover"]))
        for path, rows in missing_cloud:
            rows["cloud_cover"] = [cloud.get(stamp) for stamp in rows["time"]]
            if not any(value is not None for value in rows["cloud_cover"]):
                raise ValueError(f"Wolkenbedeckung im Wetterarchiv fehlt für {path.stem}")
            atomic_json(path, rows)
    if stage_progress and weather_periods:
        stage_progress("era5", 100)
    if not pv_parts:
        return pd.DataFrame(), empty_weather if use_weather else None
    actuals = pd.concat(pv_parts).sort_index()
    actuals.index += pd.Timedelta(minutes=7, seconds=30)
    weather = (pd.concat([as_weather(rows, pd.Timedelta(hours=1)) for rows in weather_parts]).sort_index()
               if use_weather else None)
    return actuals, weather


def recent_training_weather(first, stop):
    """Get thermal inputs for recent measurements awaiting ERA5."""
    params = {**weather_params(), "start_date": (first - pd.Timedelta(hours=1)).date().isoformat(),
              "end_date": (stop + pd.Timedelta(hours=1)).date().isoformat(),
              "hourly": "temperature_2m,wind_speed_10m,snow_depth"}
    response = get_json("https://api.open-meteo.com/v1/forecast", params)["hourly"]
    weather = as_weather(response, pd.Timedelta(0)).reindex(columns=["temp", "wind", "snow"])
    # Keep explicit missing hours. They must never be treated as snow-free.
    hours = pd.date_range(first.floor("h"), stop.ceil("h"), freq="h")
    weather = weather.reindex(hours)
    weather["temp"] = weather.temp.where(weather.temp.between(-70, 65))
    weather["wind"] = weather.wind.where(weather.wind.between(0, 100))
    weather["snow"] = weather.snow.where(weather.snow.between(0, 25))
    return weather


def line(measurement, tags, fields, stamp):
    return Point(measurement,tags,fields,int(stamp.timestamp()))


def write(points, policy=None):
    if not points:
        return
    write_points(DESTINATION,DB,policy,points)
    if CUSTOM_EXPORT is not None:
        mapped = map_output(points,EXPORT)
        if mapped:
            CUSTOM_EXPORT.add(mapped)
    logging.getLogger("wattmorgen.influx").info("%s Punkte gespeichert · %s", len(points),
                                              ", ".join(sorted({point.measurement for point in points})))
    if MQTT_OUTPUT is not None:
        try:
            MQTT_OUTPUT.record(points)
        except (ValueError, OverflowError) as error:
            logging.warning("MQTT-Ausgabe konnte Werte nicht übernehmen: %s", error)

def flush_custom_export():
    if CUSTOM_EXPORT is not None:
        CUSTOM_EXPORT.flush()
