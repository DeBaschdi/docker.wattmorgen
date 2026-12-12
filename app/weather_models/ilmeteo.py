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

"""Regional WRF and IRIE forecasts from iLMeteo's published GRIB files."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache, partial
import math
from tempfile import TemporaryFile
import time

import requests

from .model import OutsideModelGrid, WeatherModel
from .radiation import hourly_response

ROOT = "https://meteo3-aws.ilmeteo.it/IRIE/"
WRF = ROOT + "latest/meteo4-wrf-ecmwf/data_WRF/"
HORIZON = 36
PUBLICATION_DELAY_HOURS = 6
HOUR = timedelta(hours=1)


def paths(model, run, stamp):
    lead = (stamp - run) // HOUR
    if model == "wrf":
        group = stamp.strftime("%y%m%d") + (f"{run.hour:02}" if stamp.date() == run.date() else "00")
        prefix = f"{WRF}{run:%y%m%d%H}/{group}/wrfprs_d01."
        return tuple(dict.fromkeys((f"{prefix}{stamp.hour:03}", f"{prefix}{lead:03}")))
    source = "data_IRIE_AIFS" if model == "irie_aifs" else "data_IRIE"
    return (f"{ROOT}{source}/{run:%y%m%d%H}/latlon_{lead:03}",)


def fields(blob, model, run, stamp, latitude, longitude):
    import eccodes as grib

    values = {}
    valid_day = int(stamp.strftime("%Y%m%d"))
    allowed = {(int(run.strftime("%Y%m%d")), run.hour * 100)}
    if model == "wrf" and stamp.date() > run.date():
        allowed.add((valid_day, 0))
    with TemporaryFile() as data:
        data.write(blob)
        data.seek(0)
        while (handle := grib.codes_grib_new_from_file(data)) is not None:
            try:
                short = grib.codes_get(handle, "shortName")
                step = grib.codes_get(handle, "stepType")
                radiation_step = "instant" if model == "wrf" else "avg"
                if short in ("2t", "10u", "10v"):
                    field = short
                elif (grib.codes_get(handle, "indicatorOfParameter") == 204
                      and grib.codes_get(handle, "table2Version") == 2
                      and grib.codes_get(handle, "typeOfLevel") == "surface" and step == radiation_step):
                    if step == "avg" and grib.codes_get(handle, "endStep") - grib.codes_get(handle, "startStep") != 1:
                        continue
                    field = "ghi"
                else:
                    continue
                reference = (grib.codes_get(handle, "dataDate"), grib.codes_get(handle, "dataTime"))
                if (reference not in allowed or grib.codes_get(handle, "validityDate") != valid_day
                        or grib.codes_get(handle, "validityTime") != stamp.hour * 100):
                    continue
                point = grib.codes_grib_find_nearest(handle, latitude, longitude)[0]
                if point["distance"] > 15:
                    raise OutsideModelGrid("Kein iLMeteo-Modellgitter innerhalb von 15 km")
                if math.isfinite(point["value"]):
                    values[field] = float(point["value"])
            finally:
                grib.codes_release(handle)
    return values


def duration_header(response, run):
    stamp = parsedate_to_datetime(response.headers["Last-Modified"])
    return run <= stamp <= run + 12 * HOUR


@lru_cache(maxsize=2048)
def completed_hour(model, run, stamp, latitude, longitude, timeout):
    import eccodes as grib

    for url in paths(model, run, stamp):
        try:
            response = requests.get(url, headers={"Range": "bytes=-9500000"}, timeout=timeout)
            if response.status_code == 416:
                response = requests.get(url, timeout=timeout)
            if response.status_code == 404:
                continue
            response.raise_for_status()
            if not duration_header(response, run):
                continue
            values = fields(response.content, model, run, stamp, latitude, longitude)
            if all(key in values for key in ("ghi", "2t", "10u", "10v")):
                return max(0.0, values["ghi"]), values["2t"] - 273.15, math.hypot(values["10u"], values["10v"])
        except OutsideModelGrid:
            raise
        except (OSError, KeyError, ValueError, grib.CodesInternalError):
            continue
    raise ValueError("iLMeteo: keine passende veröffentlichte GRIB-Datei")


@lru_cache(maxsize=2048)
def try_hour(model, run, stamp, latitude, longitude, timeout, period):
    try:
        return completed_hour(model, run, stamp, latitude, longitude, timeout)
    except OutsideModelGrid:
        raise
    except ValueError:
        return None


def forecast_from_jobs(model, runs, targets, latitude, longitude, timeout, pool):
    period = int(time.time()) // 300
    selected = {}
    for run in runs:
        pending = [stamp for stamp in targets if stamp not in selected and run < stamp <= run + HORIZON * HOUR]
        hours = set(pending)
        if model == "wrf":
            hours.update(stamp - HOUR for stamp in pending)
        stamps = sorted(hours)
        values = dict(zip(stamps, pool.map(
            lambda stamp: try_hour(model, run, stamp, latitude, longitude, timeout, period), stamps)))
        for stamp in pending:
            value = values.get(stamp)
            if value is None:
                continue
            ghi, temperature, wind = value
            if model == "wrf":
                before = values.get(stamp - HOUR)
                if before is None:
                    continue
                ghi = (ghi + before[0]) / 2
            selected[stamp] = ((stamp, ghi, temperature, wind, None, None), run)
    return selected


def fetch(model, params, timeout):
    lat, lon = (round(float(params[key]), 5) for key in ("latitude", "longitude"))
    if not (33 <= lat <= 57 and -9 <= lon <= 34):
        raise OutsideModelGrid("Außerhalb des iLMeteo-Modellgebiets")
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    run = now.replace(hour=(now.hour // 12) * 12)
    runs = [run - offset * 12 * HOUR for offset in range(3)]
    probe = "forecast_hours" in params
    first = now + HOUR
    hours = 2 if probe else min(HORIZON, params["forecast_days"] * 24)
    targets = [first + offset * HOUR for offset in range(hours)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        selected = forecast_from_jobs(model, runs, targets, lat, lon, (3, min(timeout[1] if probe else timeout, 12)), pool)
    return hourly_response([row for row, _ in selected.values()], lat, lon,
                           elevation=params.get("elevation"),
                           runs=sorted({run.isoformat() for _, run in selected.values()}),
                           **({"retry_at": 0} if not probe and incomplete_run(now, targets, selected) else {}))


def incomplete_run(now, targets, selected):
    publication_base = now - PUBLICATION_DELAY_HOURS * HOUR
    expected = publication_base.replace(hour=(publication_base.hour // 12) * 12)
    return any(expected < stamp <= expected + HORIZON * HOUR
               and (stamp not in selected or selected[stamp][1] < expected) for stamp in targets)


def model(key, label, resolution):
    return WeatherModel(key, "iLMeteo " + label, "ilmeteo_" + key, 60, 2, resolution, HORIZON, 12,
                        endpoint=ROOT, fetch=partial(fetch, key), background=True,
                        availability=("Europa · je nach GRIB-Verfügbarkeit", "Europe · subject to GRIB availability"))


MODELS = (model("wrf", "WRF", 7), model("irie", "IRIE", 5), model("irie_aifs", "IRIE-AIFS", 5))

