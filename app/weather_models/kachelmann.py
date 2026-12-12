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

"""The paid Kachelmannwetter/Meteologix Advanced Forecast API."""
from collections import OrderedDict
from functools import lru_cache
import logging
import math
import os
from pathlib import Path
from threading import Lock
import time

import numpy as np
import pandas as pd
import requests
from pvlib import solarposition

from .model import WeatherModel
from .paid_quota import PaidQuota, QuotaLimit
from .radiation import hourly_response

API = "https://api.kachelmannwetter.com/v02"
LABEL = "Kachelmannwetter Premium"
QUOTA = PaidQuota(Path(os.getenv("PV_HOME", "/state")) / "paid-weather-quota.sqlite3")
LOG = logging.getLogger("wattmorgen.weather.kachelmann")
LAST_GOOD = OrderedDict()
CACHE_LOCK = Lock()


class KachelmannAccess(ValueError):
    def __init__(self, status, message, retry_at=0):
        super().__init__(message)
        self.status = status
        self.retry_at = retry_at


@lru_cache(maxsize=32)
def advanced(latitude, longitude, key, hours, period, timeout):
    now = time.time()
    try:
        QUOTA.reserve(key, now)
    except QuotaLimit as error:
        raise KachelmannAccess("limited", str(error), error.retry_at) from None
    LOG.info("Premium-Abruf gestartet (%s-Stunden-Raster)", hours)
    response = requests.get(
        f"{API}/forecast/{latitude}/{longitude}/advanced/{hours}h",
        params={"units": "metric"}, headers={"X-API-Key": key}, timeout=timeout,
        allow_redirects=False,
    )
    if response.status_code in (400, 404):
        raise KachelmannAccess("location", "Kachelmannwetter: Wetterpunkt im API-Abo prüfen.")
    if response.status_code in (401, 403):
        raise KachelmannAccess("credentials", "Kachelmannwetter: API-Schlüssel, Standort oder Abonnement prüfen.")
    if response.status_code == 429:
        header = response.headers.get("x-ratelimit-retry-after") or response.headers.get("Retry-After")
        try:
            retry = now + int(header) if header and header.isdecimal() and len(header) < 9 else (
                int(header) if header and header.isdecimal() else pd.Timestamp(header).timestamp())
            if not math.isfinite(retry) or retry <= now:
                retry = now + 1800
        except (ValueError, TypeError):
            retry = now + 1800
        QUOTA.block(key, retry)
        raise KachelmannAccess("limited", "Kachelmannwetter: API-Abruflimit erreicht.", retry)
    if response.status_code != 200:
        raise ValueError(f"Kachelmannwetter: HTTP {response.status_code}")
    LOG.info("Premium-Abruf abgeschlossen (%s-Stunden-Raster)", hours)
    return response.json()


def rows(payload, hours):
    values = payload["data"]
    if isinstance(values, dict):
        values = values.values()
    for row in values:
        radiation, temp, wind = (row.get(name) for name in ("globalRadiation", "temp", "windSpeed"))
        if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in (radiation, temp, wind)):
            continue
        end = pd.Timestamp(row["dateTime"]).tz_convert("UTC")
        run = pd.Timestamp(payload["run"]).tz_convert("UTC")
        if end - pd.Timedelta(hours=hours) < run:
            continue
        yield end, max(0.0, radiation), temp, wind, row.get("humidityRelative"), row.get("cloudCoverageLow")


def expand(payload, hours):
    records = list(rows(payload, hours))
    if hours == 1 or not records:
        return records
    stamps = pd.DatetimeIndex([end - pd.Timedelta(minutes=30, hours=offset)
                              for end, *_ in records for offset in range(hours - 1, -1, -1)])
    zenith = solarposition.get_solarposition(stamps, payload["lat"], payload["lon"])["zenith"]
    weights = np.maximum(0, np.cos(np.radians(zenith.to_numpy()))).reshape(-1, hours)
    totals = weights.sum(axis=1, keepdims=True)
    shares = np.divide(weights, totals, out=np.full_like(weights, 1 / hours), where=totals > 0)
    return [(end - pd.Timedelta(hours=hours - 1 - index), energy * share, *fields)
            for (end, energy, *fields), fractions in zip(records, shares)
            for index, share in enumerate(fractions)]


def fetch(params, timeout, key):
    if not key:
        raise KachelmannAccess("credentials", "Kachelmannwetter: API-Schlüssel fehlt.")
    lat, lon = (round(float(params[name]), 5) for name in ("latitude", "longitude"))
    probe = "forecast_hours" in params
    days = params.get("forecast_days", 2)
    horizons = (1,) if probe else (1, 3) if days <= 5 else (1, 3, 6)
    best = None
    hourly = {}
    native_step = {}
    runs = {}
    retry_at = None
    for hours in horizons:
        cache_key = (QUOTA.fingerprint(key), lat, lon, hours)
        try:
            payload = advanced(lat, lon, key, hours, int(time.time()) // 900, timeout)
        except (OSError, ValueError) as error:
            with CACHE_LOCK:
                previous = LAST_GOOD.get(cache_key)
            if not hourly and previous is None:
                raise
            LOG.warning("Premium-Abruf für das %s-Stunden-Raster fehlgeschlagen: %s", hours, error)
            retry_at = max(retry_at or 0, getattr(error, "retry_at", 0))
            if previous is None or isinstance(error, KachelmannAccess) and error.status in ("credentials", "location"):
                continue
            payload = previous
        else:
            with CACHE_LOCK:
                LAST_GOOD[cache_key] = payload
                LAST_GOOD.move_to_end(cache_key)
                if len(LAST_GOOD) > 32:
                    LAST_GOOD.popitem(last=False)
        best = best or payload
        runs[str(hours)] = {"run": payload["run"], "resolution": payload.get("resolution")}
        for row in expand(payload, hours):
            hourly.setdefault(row[0], row)
            native_step.setdefault(row[0], hours * 60)
    result = hourly_response(list(hourly.values()), best["lat"], best["lon"], elevation=best.get("alt"), runs=runs)
    result["hourly"]["source_interval_min"] = [native_step[stamp] for stamp in sorted(hourly)]
    if retry_at is not None:
        result["retry_at"] = retry_at
    return result


MODELS = (
    WeatherModel("kachelmann", LABEL, "kachelmann_advanced", 60, 10, None, 240, None,
                 endpoint=API, fetch=fetch, paid=True,
                 availability=(
                     "API-Abo und registrierter Wetterpunkt. 1 h bis 24 h, 3 h bis 120 h, 6 h bis 240 h. "
                     "Modell und Gitterweite wählt der Anbieter.",
                     "API subscription and registered weather point. 1 h up to 24 h, 3 h up to 120 h, "
                     "6 h up to 240 h. The provider selects the model and grid.",
                 )),
)

