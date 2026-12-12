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

"""Regional HARMONIE-AROME forecasts published by Open-Meteo."""
from .model import WeatherModel

MODELS = (
    WeatherModel("harmonie_dmi", "DMI HARMONIE-AROME", "dmi_harmonie_arome_europe", 60, 3, 2, 60, 3,
                 availability=("Nordeuropa und Teile Mitteleuropas", "Northern and parts of central Europe")),
    WeatherModel("harmonie_knmi", "KNMI HARMONIE-AROME", "knmi_harmonie_arome_europe", 60, 3, 5.5, 60, 1,
                 availability=("Teile Europas", "Parts of Europe")),
)
