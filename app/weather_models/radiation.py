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

"""Convert interval irradiance to the hourly forecast input schema."""
import pandas as pd
from pvlib import irradiance, solarposition


def hourly_response(rows, latitude, longitude, **metadata):
    """Split global irradiance at the midpoint of each preceding hour."""
    data = pd.DataFrame.from_records(rows, columns=["time", "ghi", "temp", "wind", "rh", "low_cloud"])
    if data.empty:
        raise ValueError("Keine vollständigen Strahlungsdaten")
    data = data.drop_duplicates("time").sort_values("time")
    end = pd.to_datetime(data["time"], utc=True)
    mid = pd.DatetimeIndex(end - pd.Timedelta(minutes=30))
    sun = solarposition.get_solarposition(mid, latitude, longitude)
    split = irradiance.erbs(data["ghi"].to_numpy(), sun["zenith"].to_numpy(), mid)
    hourly = {"time": [int(stamp.timestamp()) for stamp in end],
              "shortwave_radiation": data["ghi"].tolist(),
              "direct_normal_irradiance": split["dni"].tolist(),
              "diffuse_radiation": split["dhi"].tolist(),
              "temperature_2m": data["temp"].tolist(),
              "wind_speed_10m": data["wind"].tolist(),
              "relative_humidity_2m": [None if pd.isna(value) else value for value in data["rh"]],
              "cloud_cover_low": [None if pd.isna(value) else value for value in data["low_cloud"]]}
    return {"latitude": latitude, "longitude": longitude, **metadata, "hourly": hourly}
