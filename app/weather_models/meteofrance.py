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

"""Météo-France forecasts published by Open-Meteo."""
from .model import WeatherModel

MODELS = (
    WeatherModel("arome", "AROME France", "meteofrance_arome_france", 60, 3, 2.5, 51, 3,
                 availability=("Frankreich und angrenzende Regionen", "France and adjacent regions")),
    WeatherModel("arpege", "ARPEGE Europe", "meteofrance_arpege_europe", 60, 5, 11, 102, 6,
                 availability=("Europa", "Europe")),
    WeatherModel("arpege_world", "ARPEGE World", "meteofrance_arpege_world", 60, 5, 25, 102, 6),
)
