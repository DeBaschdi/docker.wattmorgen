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

"""Additional global main runs and the automatic Open-Meteo forecast."""
from .model import EnsembleSource, WeatherModel

MODELS = (
    WeatherModel("open_meteo", "Open-Meteo Best Match", "best_match", 60, 16, None, 384, None,
                 availability=("Automatische Modellwahl am Wetterpunkt", "Automatic model selection at the weather point")),
    WeatherModel("gfs", "NOAA GFS Global", "gfs_global", 60, 16, 13, 384, 6,
                 EnsembleSource("gfs025", 60, 31, update_hours=6)),
    WeatherModel("gem", "Canada GEM Global", "gem_global", 60, 10, 15, 240, 12,
                 EnsembleSource("gem_global_ensemble", 60, 21, update_hours=12)),
    WeatherModel("grapes", "CMA GFS GRAPES", "cma_grapes_global", 60, 10, 15, 240, 6),
)
