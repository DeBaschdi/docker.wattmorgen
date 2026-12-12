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

"""Provider metadata and forecast input shared by runtime and setup."""
from dataclasses import dataclass
from typing import Callable

import requests

VARS = "shortwave_radiation,direct_normal_irradiance,diffuse_radiation,temperature_2m,wind_speed_10m"
FORECAST_API = "https://api.open-meteo.com/v1/forecast"
ENSEMBLE_API = "https://ensemble-api.open-meteo.com/v1/ensemble"


class OutsideModelGrid(ValueError):
    """A provider confirmed that the requested coordinate is outside its grid."""


@dataclass(frozen=True)
class EnsembleSource:
    name: str
    step: int
    members: int
    # Custom readers receive the grid, active weather, UTC bounds and percentile.
    read: Callable | None = None
    fixed_percentile: int | None = None
    max_run_age_hours: int = 3
    update_hours: int | None = None
    run_hours: tuple[int, ...] = ()


def minimum_members(count):
    """Keep up to one fifth missing, with enough samples to describe a range."""
    return max(2, (4 * count + 4) // 5)


@dataclass(frozen=True)
class WeatherModel:
    key: str
    label: str
    api_model: str
    step: int
    max_days: int
    grid_km: float | None
    horizon_hours: int
    update_hours: int | None
    ensemble: EnsembleSource | None = None
    endpoint: str = FORECAST_API
    availability: tuple[str, str] = ("", "")
    fetch: Callable | None = None
    paid: bool = False
    background: bool = False
    ensemble_fallbacks: tuple[EnsembleSource, ...] = ()

    @property
    def ensemble_sources(self):
        return (self.ensemble, *self.ensemble_fallbacks) if self.ensemble is not None else ()

    @property
    def resolution(self):
        return "minutely_15" if self.step == 15 else "hourly"

    def forecast(self, params, timeout, *, api_key=""):
        if self.paid:
            return self.fetch(params, timeout, api_key)
        if self.fetch is not None:
            return self.fetch(params, timeout)
        response = requests.get(self.endpoint, params=params, timeout=timeout)
        if response.status_code == 400 and "No data is available for this location" in response.text:
            raise OutsideModelGrid("Kein Modellgitter am Wetterpunkt")
        response.raise_for_status()
        return response.json()
