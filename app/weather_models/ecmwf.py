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

"""ECMWF deterministic forecasts published by Open-Meteo."""
import requests

from .model import EnsembleSource, VARS, WeatherModel

IFS_API = "https://api.open-meteo.com/v1/ecmwf"
IFS_GLOBAL_EPS = EnsembleSource("ecmwf_ifs025_ensemble", 60, 51, update_hours=6)


def fetch_ifs025(params, timeout):
    query = dict(params)
    if "forecast_days" in query:
        query["hourly"] = VARS + ",relative_humidity_2m,cloud_cover_low"
        query["past_days"] = 0
    try:
        response = requests.get(IFS_API, params=query, timeout=timeout)
    except requests.Timeout:
        if query.get("forecast_days", 0) <= 3:
            raise
        response = requests.get(IFS_API, params={**query, "forecast_days": 3}, timeout=timeout)
    response.raise_for_status()
    return response.json()

MODELS = (
    WeatherModel("ifs", "ECMWF IFS HRES", "ecmwf_ifs", 60, 10, 9, 240, 6,
                 EnsembleSource("ecmwf_ifs_europe_ensemble", 60, 51, update_hours=12, run_hours=(0, 6)),
                 availability=("Globales IFS-Ensemble, wenn das Europa-Ensemble einen Zeitpunkt nicht abdeckt.",
                               "The global IFS ensemble fills times outside the European ensemble coverage."),
                 ensemble_fallbacks=(IFS_GLOBAL_EPS,)),
    WeatherModel("ifs025", "ECMWF IFS 0.25°", "ecmwf_ifs025", 60, 10, 25, 240, 6,
                 IFS_GLOBAL_EPS, endpoint=IFS_API, fetch=fetch_ifs025),
    WeatherModel("aifs", "ECMWF AIFS Single", "ecmwf_aifs025_single", 60, 15, 25, 360, 6,
                 EnsembleSource("ecmwf_aifs025_ensemble", 60, 51, update_hours=6)),
)
