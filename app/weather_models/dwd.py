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

"""DWD models for Central Europe and global coverage."""
from .model import EnsembleSource, WeatherModel

LIVE_WEATHER = "https://api.open-meteo.com/v1/dwd-icon"
DWD_MODEL = "dwd_icon_d2_native"
RUC_MODEL = "dwd_icon_d2_ruc_native"


def ruc_members(grid, weather, now, stop, percentile):
    from ruc_ensemble import radiation_members

    return radiation_members(now, stop, weather, grid=grid)


MODELS = (
    WeatherModel("ruc", "ICON-D2-RUC", RUC_MODEL, 15, 3, 2.1, 27, 1,
                 EnsembleSource("icon-d2-ruc-eps", 60, 20, read=ruc_members), LIVE_WEATHER,
                 ("Vorhersage meist ab Minute 35 bis 45 verfügbar. Ensemble-Strahlung stündlich.",
                  "Forecast usually available 35 to 45 minutes after initialization. Hourly ensemble radiation.")),
    WeatherModel("d2", "ICON-D2", DWD_MODEL, 15, 3, 2.1, 48, 3,
                 EnsembleSource("icon_d2", 15, 20), LIVE_WEATHER),
    WeatherModel("eu", "ICON-EU", "dwd_icon_eu_native", 60, 6, 6.5, 120, 3,
                 EnsembleSource("icon_eu", 60, 40, update_hours=6), LIVE_WEATHER,
                 ("Bis 120 Stunden in den Hauptläufen. Ab Stunde 78 dreistündliche Ausgabe.",
                  "Up to 120 hours in the main runs. Three-hourly output beyond hour 78.")),
    WeatherModel("global", "ICON Global", "dwd_icon_global_native", 60, 8, 13, 180, 6,
                 EnsembleSource("icon_global", 60, 40, update_hours=12), LIVE_WEATHER,
                 ("00/12 UTC bis 180 Stunden, 06/18 UTC bis 120 Stunden. Ab Stunde 78 dreistündliche Ausgabe.",
                  "00/12 UTC runs reach 180 hours, 06/18 UTC reach 120 hours. Three-hourly output beyond hour 78.")),
)
