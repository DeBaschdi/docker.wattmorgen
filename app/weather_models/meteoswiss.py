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

"""MeteoSwiss Alpine forecasts and their hourly ensembles."""
from .model import EnsembleSource, WeatherModel

MODELS = (
    WeatherModel("ch1", "ICON-CH1", "meteoswiss_icon_ch1", 60, 3, 1, 33, 3,
                 EnsembleSource("meteoswiss_icon_ch1", 60, 11),
                 availability=("MeteoSchweiz Open Data etwa 120 Minuten nach Modellstart.",
                               "MeteoSwiss Open Data about 120 minutes after initialization.")),
    WeatherModel("ch2", "ICON-CH2", "meteoswiss_icon_ch2", 60, 6, 2.1, 120, 6,
                 EnsembleSource("meteoswiss_icon_ch2", 60, 21),
                 availability=("MeteoSchweiz Open Data etwa 210 Minuten nach Modellstart.",
                               "MeteoSwiss Open Data about 210 minutes after initialization.")),
)
