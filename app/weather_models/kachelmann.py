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
import logging
import math
import os
from pathlib import Path
import time

import numpy as np
import pandas as pd
import requests
from pvlib import solarposition

from .model import WeatherModel
from .paid_quota import DAY, PaidQuota, QuotaLimit
from .radiation import hourly_response

API = "https://api.kachelmannwetter.com/v02"
LABEL = "Kachelmannwetter Premium"
QUOTA = PaidQuota(Path(os.getenv("PV_HOME", "/state")) / "paid-weather-quota.sqlite3")
LOG = logging.getLogger("wattmorgen.weather.kachelmann")
HOUR = 3600
WINDOW_OFFSET = 15 * 60
REFRESH_SECONDS = {1: HOUR, 3: HOUR, 6: DAY}
ROW_FIELDS = ("dateTime", "globalRadiation", "temp", "windSpeed", "humidityRelative", "cloudCoverageLow")


class KachelmannAccess(ValueError):
    def __init__(self, status, message, retry_at=0):
        super().__init__(message)
        self.status = status
        self.retry_at = retry_at


def advanced(latitude, longitude, key, hours, timeout, now):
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
    payload = response.json()
    data = payload["data"]
    if isinstance(data, dict):
        data = data.values()
    result = {field: payload[field] for field in ("run", "lat", "lon")}
    result.update(alt=payload.get("alt"), resolution=payload.get("resolution"),
                  data=[{field: row.get(field) for field in ROW_FIELDS} for row in data])
    if not any(rows(result, hours)):
        raise ValueError(f"Kachelmannwetter: Keine Strahlungsdaten im {hours}-Stunden-Raster.")
    return result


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
        now = time.time()
        grid = (lat, lon, hours)
        window = int((now - WINDOW_OFFSET) // REFRESH_SECONDS[hours])
        previous = QUOTA.cached_grid(key, grid)
        try:
            if QUOTA.reserve(key, now, grid=grid, window=window, hourly=hours == 1 and not probe):
                payload = advanced(lat, lon, key, hours, timeout, now)
                if previous is not None and pd.Timestamp(payload["run"]) < pd.Timestamp(previous["run"]):
                    payload = previous
                QUOTA.save_grid(key, grid, window, payload)
            else:
                # Another worker or the site check already used this window.
                payload = QUOTA.cached_grid(key, grid)
                if payload is None:
                    raise ValueError(f"Kachelmannwetter: Noch kein gültiger Abruf für das {hours}-Stunden-Raster.")
        except (OSError, ValueError, KeyError) as error:
            if isinstance(error, QuotaLimit):
                error = KachelmannAccess("limited", str(error), error.retry_at)
            denied = isinstance(error, KachelmannAccess) and error.status in ("credentials", "location")
            if hours == 1 and (previous is None or denied):
                raise error
            LOG.warning("Premium-Abruf für das %s-Stunden-Raster fehlgeschlagen: %s", hours, error)
            if hours == 1:
                retry_at = max(retry_at or 0, getattr(error, "retry_at", 0))
            if previous is None or denied:
                continue
            payload = previous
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
    WeatherModel("kachelmann", LABEL, "kachelmann_advanced", 60, 10, None, 240, 1,
                 endpoint=API, fetch=fetch, paid=True,
                 availability=(
                     "API-Abo und registrierter Wetterpunkt. 1 h bis 24 h, 3 h bis 120 h, 6 h bis 240 h. "
                     "Abruf der 1-h- und 3-h-Raster stündlich, des 6-h-Rasters täglich. "
                     "Bei knappem Kontingent hat das 1-h-Raster Vorrang. Modell und Gitterweite wählt der Anbieter.",
                     "API subscription and registered weather point. 1 h up to 24 h, 3 h up to 120 h, "
                     "6 h up to 240 h. Wattmorgen checks the 1 h and 3 h grids hourly and the 6 h grid daily. "
                     "The 1 h grid has priority when quota runs low. The provider selects the model and grid.",
                 )),
)

