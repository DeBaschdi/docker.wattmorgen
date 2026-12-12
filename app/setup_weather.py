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
import logging
import math
import time

from debug_log import redact_credentials
from weather_models import MODELS, VARS, WEATHER_MODES, weather_choices
from weather_models.kachelmann import KachelmannAccess
from weather_models.model import OutsideModelGrid
from settings import numeric

EARTH_RADIUS_KM = 6371
LOG = logging.getLogger("wattmorgen.weather.setup")


def coordinates(data):
    latitude = numeric(data.get("latitude"), "Breitengrad", -90, 90)
    longitude = numeric(data.get("longitude"), "Längengrad", -180, 180)
    elevation = data.get("elevation_m")
    if elevation is not None:
        elevation = numeric(elevation, "Höhe", -430, 9000)
    return latitude, longitude, elevation


@lru_cache(maxsize=256)
def probe(choice, latitude, longitude, elevation, cache_period):
    return probe_model(choice, latitude, longitude, elevation)


def probe_model(choice, latitude, longitude, elevation, api_key=""):
    model = MODELS[choice]
    resolution = model.resolution
    params = {"latitude": latitude, "longitude": longitude, "cell_selection": "nearest",
              "models": model.api_model, "timezone": "UTC", "timeformat": "unixtime",
              f"forecast_{'minutely_15' if model.step == 15 else 'hours'}": 24 if model.step == 15 else 6,
              resolution: VARS}
    if elevation is not None:
        params["elevation"] = elevation
    try:
        data = (model.forecast(params, timeout=(3, 5), api_key=api_key) if model.paid
                else model.forecast(params, timeout=(3, 5)))
        block = data[resolution]
        if not isinstance(block, dict):
            raise ValueError(f"Wetterdatenblock {resolution} hat ein ungültiges Format")
        fields = VARS.split(",")
        count = sum(all(isinstance(value, (int, float)) and math.isfinite(value) for value in row)
                    for row in zip(*(block.get(field, []) for field in fields)))
        minimum = 4 if model.step == 15 else 1
        if count < minimum:
            missing = ", ".join(field for field in fields if not block.get(field))
            LOG.warning("%s · %s von %s benötigten vollständigen Wetterintervallen%s",
                        choice, count, minimum, f" · fehlende Felder: {missing}" if missing else "")
            return {"model": choice, "status": "missing"}
        return {"model": choice, "status": "available", "latitude": data["latitude"],
                "longitude": data["longitude"], "elevation_m": data.get("elevation"),
                **{name: data[name] for name in ("station_name", "station_distance_km") if name in data}}
    except OutsideModelGrid as error:
        LOG.info("%s · Standort außerhalb des Modellgitters · %s", choice, type(error).__name__)
        return {"model": choice, "status": "outside"}
    except (OSError, ValueError, KeyError, TypeError) as error:
        status = error.status if isinstance(error, KachelmannAccess) else "unknown"
        detail = redact_credentials(str(error), (api_key,) if api_key else ())
        LOG.warning("%s · %s · %s: %s", choice, status, type(error).__name__, detail)
        return {"model": choice, "status": status}


def nearby(latitude, longitude, distance):
    phi, lam = math.radians(latitude), math.radians(longitude)
    arc = distance / EARTH_RADIUS_KM
    for angle in range(0, 360, 45):
        direction = math.radians(angle)
        new_phi = math.asin(math.sin(phi) * math.cos(arc) + math.cos(phi) * math.sin(arc) * math.cos(direction))
        new_lam = lam + math.atan2(math.sin(direction) * math.sin(arc) * math.cos(phi),
                                   math.cos(arc) - math.sin(phi) * math.sin(new_phi))
        yield round(math.degrees(new_phi), 5), round((math.degrees(new_lam) + 180) % 360 - 180, 5)


def check_weather(data, method, *, suggest=False, chain=None, api_key="", include_paid=False):
    if method not in WEATHER_MODES or not isinstance(data, dict):
        raise ValueError("Unbekanntes Wettermodell oder ungültiger Wetterpunkt")
    latitude, longitude, elevation = coordinates(data)
    selected_models = weather_choices(method, chain)
    choices = selected_models
    if include_paid and api_key and "kachelmann" not in choices:
        choices = (*choices, "kachelmann")
    period = int(time.time()) // 300
    with ThreadPoolExecutor(max_workers=4) as pool:
        reports = list(pool.map(lambda choice: (probe_model(choice, latitude, longitude, elevation, api_key)
                         if MODELS[choice].paid else probe(choice, latitude, longitude, elevation, period)), choices))
        primary = next((row["model"] for row in reports if row["status"] == "available" and row["model"] in selected_models), None)
        suggestion = None
        if suggest and not (MODELS[choices[0]].paid or MODELS[choices[0]].background) and reports[0]["status"] in ("outside", "missing"):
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
