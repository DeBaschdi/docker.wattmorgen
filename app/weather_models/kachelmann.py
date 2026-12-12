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
from functools import lru_cache
import math
import time

import numpy as np
import pandas as pd
import requests
from pvlib import solarposition

from .model import WeatherModel
from .radiation import hourly_response

API = "https://api.kachelmannwetter.com/v02"
LABEL = "Kachelmannwetter Premium"
RETRY_AFTER = {}


class KachelmannAccess(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


@lru_cache(maxsize=32)
def advanced(latitude, longitude, key, hours, period, timeout):
    if time.time() < RETRY_AFTER.get(key, 0):
        raise KachelmannAccess("limited", "Kachelmannwetter: API-Abruflimit erreicht.")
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
        try:
            RETRY_AFTER[key] = pd.Timestamp(response.headers["x-ratelimit-retry-after"]).timestamp()
        except (KeyError, ValueError):
            RETRY_AFTER[key] = time.time() + 300
        raise KachelmannAccess("limited", "Kachelmannwetter: API-Abruflimit erreicht.")
    if response.status_code != 200:
        raise ValueError(f"Kachelmannwetter: HTTP {response.status_code}")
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
    for hours in horizons:
        try:
            payload = advanced(lat, lon, key, hours, int(time.time()) // (300 if hours == 1 else 900), timeout)
        except (OSError, ValueError):
            if not hourly:
                raise
            break
        best = best or payload
        runs[str(hours)] = {"run": payload["run"], "resolution": payload.get("resolution")}
        for row in expand(payload, hours):
            hourly.setdefault(row[0], row)
            native_step.setdefault(row[0], hours * 60)
    result = hourly_response(list(hourly.values()), best["lat"], best["lon"], elevation=best.get("alt"), runs=runs)
    result["hourly"]["source_interval_min"] = [native_step[stamp] for stamp in sorted(hourly)]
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

