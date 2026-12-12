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

"""Met Office forecasts published by Open-Meteo."""
from .model import EnsembleSource, WeatherModel

MODELS = (
    WeatherModel("ukmo", "Met Office Global", "ukmo_global_deterministic_10km", 60, 7, 10, 168, 6,
                 EnsembleSource("ukmo_global_ensemble_20km", 60, 18, update_hours=6)),
)
