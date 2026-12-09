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

"""Preflight checks for the weather grid used by a PV installation."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import math
import time

from weather_models import MODELS, VARS, WEATHER_MODES, weather_choices
from weather_models.model import OutsideModelGrid
from settings import numeric

EARTH_RADIUS_KM = 6371


def coordinates(data):
    latitude = numeric(data.get("latitude"), "Breitengrad", -90, 90)
    longitude = numeric(data.get("longitude"), "Längengrad", -180, 180)
    elevation = data.get("elevation_m")
    if elevation is not None:
        elevation = numeric(elevation, "Höhe", -430, 9000)
    return latitude, longitude, elevation


@lru_cache(maxsize=256)
def probe(choice, latitude, longitude, elevation, cache_period):
    model = MODELS[choice]
    resolution = model.resolution
    params = {"latitude": latitude, "longitude": longitude, "cell_selection": "nearest",
              "models": model.api_model, "timezone": "UTC", "timeformat": "unixtime",
              f"forecast_{'minutely_15' if model.step == 15 else 'hours'}": 24 if model.step == 15 else 6,
              resolution: VARS}
    if elevation is not None:
        params["elevation"] = elevation
    try:
        data = model.forecast(params, timeout=(3, 5))
        block = data[resolution]
    except OutsideModelGrid:
        return {"model": choice, "status": "outside"}
    except (OSError, ValueError, KeyError):
        return {"model": choice, "status": "unknown"}
    count = sum(all(isinstance(value, (int, float)) and math.isfinite(value) for value in row)
                for row in zip(*(block.get(field, []) for field in VARS.split(","))))
    if count < (4 if model.step == 15 else 1):
        return {"model": choice, "status": "missing"}
    return {"model": choice, "status": "available", "latitude": data["latitude"],
            "longitude": data["longitude"], "elevation_m": data.get("elevation")}


def nearby(latitude, longitude, distance):
    phi, lam = math.radians(latitude), math.radians(longitude)
    arc = distance / EARTH_RADIUS_KM
    for angle in range(0, 360, 45):
        direction = math.radians(angle)
        new_phi = math.asin(math.sin(phi) * math.cos(arc) + math.cos(phi) * math.sin(arc) * math.cos(direction))
        new_lam = lam + math.atan2(math.sin(direction) * math.sin(arc) * math.cos(phi),
                                   math.cos(arc) - math.sin(phi) * math.sin(new_phi))
        yield round(math.degrees(new_phi), 5), round((math.degrees(new_lam) + 180) % 360 - 180, 5)


def check_weather(data, method, *, suggest=False):
    if method not in WEATHER_MODES or not isinstance(data, dict):
        raise ValueError("Unbekanntes Wettermodell oder ungültiger Wetterpunkt")
    latitude, longitude, elevation = coordinates(data)
    choices = weather_choices(method)
    period = int(time.time()) // 300
    with ThreadPoolExecutor(max_workers=4) as pool:
        reports = list(pool.map(lambda choice: probe(choice, latitude, longitude, elevation, period), choices))
        primary = next((row["model"] for row in reports if row["status"] == "available"), None)
        suggestion = None
        if suggest and reports[0]["status"] in ("outside", "missing"):
            selected = choices[0]
            for distance in (8, 24):
                points = list(nearby(latitude, longitude, distance))
                candidates = pool.map(lambda point: probe(selected, *point, None, period), points)
                for (lat, lon), candidate in zip(points, candidates):
                    if candidate["status"] == "available" and candidate["elevation_m"] is not None:
                        suggestion = {"model": selected, "latitude": lat, "longitude": lon,
                                      "elevation_m": round(candidate["elevation_m"]), "distance_km": distance}
                        break
                if suggestion:
                    break
    return {"models": reports, "primary": primary, "suggestion": suggestion,
            "uncertain": any(row["status"] == "unknown" for row in reports)}
