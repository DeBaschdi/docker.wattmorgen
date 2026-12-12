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

"""DWD MOSMIX-L station forecasts with hourly global irradiance."""
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from io import BytesIO
import json
import math
from pathlib import Path
import time
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

import requests

from .model import OutsideModelGrid, WeatherModel
from .radiation import hourly_response

ROOT = "https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX_L/single_stations/"
CATALOG = Path(__file__).with_name("mosmix-stations.json")
KML = {"kml": "http://www.opengis.net/kml/2.2",
       "dwd": "https://opendata.dwd.de/weather/lib/pointforecast_dwd_extension_V1_0.xsd"}
MAX_DISTANCE_KM = 75


@lru_cache(maxsize=1)
def stations():
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def distance_km(latitude, longitude, station_latitude, station_longitude):
    phi, other_phi = map(math.radians, (latitude, station_latitude))
    delta_lambda = math.radians(longitude - station_longitude)
    haversine = math.sin((phi - other_phi) / 2) ** 2 + math.cos(phi) * math.cos(other_phi) * math.sin(delta_lambda / 2) ** 2
    return 12742 * math.asin(min(1., math.sqrt(haversine)))


def parse_forecast(content, now):
    with ZipFile(BytesIO(content)) as archive:
        item = next((name for name in archive.namelist() if name.endswith(".kml")), None)
        if item is None:
            raise ValueError("Keine KML-Datei im MOSMIX-Lauf")
        root = ET.fromstring(archive.read(item))
    issue = datetime.fromisoformat(root.findtext(".//dwd:IssueTime", namespaces=KML))
    if not now - timedelta(hours=12) <= issue <= now:
        raise ValueError("Kein aktueller MOSMIX-Lauf")
    times = [datetime.fromisoformat(node.text) for node in root.findall(".//dwd:TimeStep", KML)]
    placemark = root.find(".//kml:Placemark", KML)
    lon, lat, elev = map(float, placemark.findtext(".//kml:coordinates", namespaces=KML).split(","))
    fields = {node.attrib[f"{{{KML['dwd']}}}elementName"]: node.findtext("dwd:value", "", KML).split()
              for node in placemark.findall(".//dwd:Forecast", KML)}
    rows = []
    for stamp, solar, temp, wind in zip(times, fields["Rad1h"], fields["TTT"], fields["FF"], strict=True):
        if all(value != "-" for value in (solar, temp, wind)):
            rows.append((stamp, max(0., float(solar) / 3.6), float(temp) - 273.15, float(wind), None, None))
    if not any(row[1] > 0 and row[0] > now for row in rows):
        raise ValueError("MOSMIX-Station ohne künftige Globalstrahlung")
    return hourly_response(rows, lat, lon, elevation=elev, run=issue.isoformat())


@lru_cache(maxsize=32)
def station_forecast(code, period):
    response = requests.get(f"{ROOT}{code}/kml/MOSMIX_L_LATEST_{code}.kmz", timeout=(3, 7))
    response.raise_for_status()
    try:
        return parse_forecast(response.content, datetime.now(timezone.utc))
    except (BadZipFile, ET.ParseError, KeyError, TypeError, AttributeError) as error:
        raise ValueError("Ungültiger MOSMIX-Lauf") from error


def fetch(params, timeout):
    lat, lon = (float(params[key]) for key in ("latitude", "longitude"))
    now = time.time()
    ranked = sorted((distance_km(lat, lon, y, x), code, name) for code, name, y, x in stations())
    if ranked[0][0] > MAX_DISTANCE_KM:
        raise OutsideModelGrid("Keine MOSMIX-Station mit Globalstrahlung innerhalb von 75 km")
    for distance, code, name in ranked[:5]:
        if distance > MAX_DISTANCE_KM:
            break
        try:
            response = station_forecast(code, int(now // 300))
        except (OSError, ValueError):
            continue
        return {**response, "station": code, "station_name": name, "station_distance_km": round(distance, 1)}
    raise ValueError("Keine aktuelle Globalstrahlung der nächstgelegenen MOSMIX-Stationen")


MODELS = (
    WeatherModel("mosmix", "DWD MOSMIX-L", "dwd_mosmix_l", 60, 10, None, 240, 6, endpoint=ROOT, fetch=fetch,
                 availability=("Nächste Vorhersagestation mit Globalstrahlung bis 75 km. DNI und DHI werden abgeleitet.",
                               "Nearest forecast station with global irradiance within 75 km. DNI and DHI are estimated.")),
)
