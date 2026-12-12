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

"""MOSMIX station and hourly radiation decoding."""
from datetime import datetime, timezone
from io import BytesIO
import unittest
from zipfile import ZipFile

from weather_models import mosmix


def archive(name, contents):
    output = BytesIO()
    with ZipFile(output, "w") as zipped:
        zipped.writestr(name, contents)
    return output.getvalue()


class MosmixTest(unittest.TestCase):
    def test_station_catalog_uses_decimal_degrees(self):
        stations = {code: (lat, lon) for code, _, lat, lon in mosmix.stations()}
        self.assertAlmostEqual(stations["N4045"][0], 49 + 59 / 60, places=5)
        self.assertAlmostEqual(mosmix.distance_km(49, 8, 50, 8), 111.2, places=1)

    def test_hourly_energy_conversion_and_missing_samples(self):
        xml = f"""<kml xmlns="{mosmix.KML['kml']}" xmlns:dwd="{mosmix.KML['dwd']}">
          <Document>
            <dwd:IssueTime>2026-06-15T10:00:00Z</dwd:IssueTime>
            <dwd:TimeStep>2026-06-15T11:00:00Z</dwd:TimeStep>
            <dwd:TimeStep>2026-06-15T12:00:00Z</dwd:TimeStep>
            <Placemark>
              <Point><coordinates>8.85,49.8,150</coordinates></Point>
              <dwd:Forecast dwd:elementName="Rad1h"><dwd:value>1440 -</dwd:value></dwd:Forecast>
              <dwd:Forecast dwd:elementName="TTT"><dwd:value>293.15 295.15</dwd:value></dwd:Forecast>
              <dwd:Forecast dwd:elementName="FF"><dwd:value>3 4</dwd:value></dwd:Forecast>
            </Placemark>
          </Document>
        </kml>"""
        kmz = archive("station.kml", xml)
        when = datetime(2026, 6, 15, 10, 30, tzinfo=timezone.utc)
        forecast = mosmix.parse_forecast(kmz, when)
        self.assertEqual(forecast["hourly"]["shortwave_radiation"], [400.])
        self.assertEqual(forecast["hourly"]["temperature_2m"], [20.])
        self.assertEqual(forecast["hourly"]["wind_speed_10m"], [3.])
        self.assertEqual(forecast["hourly"]["time"], [int(when.replace(minute=0, hour=11).timestamp())])
        with self.assertRaisesRegex(ValueError, "Kein aktueller"):
            mosmix.parse_forecast(kmz, when.replace(day=17))

