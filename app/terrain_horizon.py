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
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Wattmorgen. If not, see <https://www.gnu.org/licenses/>.

"""Fetch a terrain horizon once and apply the saved geometry offline."""

import json
from math import isclose, isfinite
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd


PVGIS_URL = "https://re.jrc.ec.europa.eu/api/v5_3/printhorizon"
PVGIS_SECTORS = 48
MAX_RESPONSE_BYTES = 64 * 1024
COORDINATE_TOLERANCE = 1e-6


def _number(value, minimum, maximum, error):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(error)
    if not minimum <= value <= maximum or not isfinite(value):
        raise ValueError(error)
    return float(value)


def _coordinates(latitude, longitude):
    error = "Ungültige Koordinaten für den Geländehorizont."
    return _number(latitude, -90, 90, error), _number(longitude, -180, 180, error)


def normalise_horizon(value, latitude, longitude):
    """Validate a saved snapshot and return canonical clockwise azimuth points."""
    if value is None:
        return None
    expected = _coordinates(latitude, longitude)
    if not isinstance(value, dict) or value.get("source") != "pvgis":
        raise ValueError("Ungültige Quelle für den Geländehorizont.")
    origin = _coordinates(value.get("latitude"), value.get("longitude"))
    if not all(isclose(a, b, rel_tol=0, abs_tol=COORDINATE_TOLERANCE) for a, b in zip(origin, expected)):
        raise ValueError("Der Geländehorizont gehört zu anderen Standortkoordinaten.")

    raw_points = value.get("points")
    if not isinstance(raw_points, (list, tuple)) or not 4 <= len(raw_points) <= 361:
        raise ValueError("Unvollständiger Geländehorizont.")
    points = {}
    error = "Ungültiger Winkel im Geländehorizont."
    for point in raw_points:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError(error)
        azimuth = _number(point[0], 0, 360, error) % 360
        height = _number(point[1], 0, 90, error)
        if azimuth in points and points[azimuth] != height:
            raise ValueError("Widersprüchliche Höhen für dieselbe Himmelsrichtung.")
        points[azimuth] = height
    angles = sorted(points)
    next_angles = angles[1:] + [angles[0] + 360]
    if len(angles) < 4 or any(b - a > 90 for a, b in zip(angles, next_angles)):
        raise ValueError("Der Geländehorizont deckt nicht alle Himmelsrichtungen ab.")
    return {"source": "pvgis", "latitude": origin[0], "longitude": origin[1],
            "points": [[angle, points[angle]] for angle in angles]}


def fetch_horizon(latitude, longitude):
    """Request the PVGIS 5.3 DEM profile and verify the returned location and grid."""
    latitude, longitude = _coordinates(latitude, longitude)
    query = urlencode({"lat": latitude, "lon": longitude, "outputformat": "json"})
    request = Request(f"{PVGIS_URL}?{query}", headers={"Accept": "application/json"})
    with urlopen(request, timeout=15) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("Die Antwort von PVGIS ist zu groß.")

    try:
        payload = json.loads(body)
        location = payload["inputs"]["location"]
        rows = payload["outputs"]["horizon_profile"]
        if not isinstance(rows, list) or not PVGIS_SECTORS <= len(rows) <= PVGIS_SECTORS + 1:
            raise ValueError("Unvollständiges PVGIS-Raster.")
        # PVGIS uses south=0° and west=90°. The first and last row
        # can both describe north, which is merged during validation.
        points = [[_number(row["A"], -180, 180, "Ungültiger PVGIS-Azimut.") + 180, row["H_hor"]]
                  for row in rows]
        result = normalise_horizon({
            "source": "pvgis", "latitude": location["latitude"], "longitude": location["longitude"],
            "points": points,
        }, latitude, longitude)
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"PVGIS hat keinen gültigen Geländehorizont geliefert: {error}") from None
    if [point[0] for point in result["points"]] != [angle * 360 / PVGIS_SECTORS for angle in range(PVGIS_SECTORS)]:
        raise ValueError("PVGIS hat kein vollständiges 7,5°-Raster geliefert.")
    return result


def direct_visibility(sun, horizon):
    """Return whether the apparent sun clears the terrain at each azimuth."""
    if horizon is None:
        return pd.Series(True, index=sun.index)
    angles, heights = np.asarray(horizon["points"], dtype=float).T
    terrain = np.interp(sun["azimuth"].to_numpy(dtype=float, na_value=np.nan), angles, heights, period=360)
    elevation = sun["apparent_elevation"] if "apparent_elevation" in sun else sun["elevation"]
    return elevation.gt(terrain).fillna(False)


def crossing_minutes(centres, interval_minutes, position, horizon):
    """Return row indices and minute centres for intervals that cross the terrain horizon."""
    offsets = (np.arange(interval_minutes) - (interval_minutes - 1) / 2) * 60
    minutes = centres.repeat(interval_minutes) + pd.to_timedelta(np.tile(offsets, len(centres)), unit="s")
    sun = position.get_solarposition(minutes)
    visible = direct_visibility(sun, horizon).to_numpy().reshape(len(centres), interval_minutes)
    crossing = visible.any(axis=1) & ~visible.all(axis=1)
    return np.flatnonzero(crossing), sun.iloc[np.repeat(crossing, interval_minutes)]
