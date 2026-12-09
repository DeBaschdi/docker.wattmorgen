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

"""Registered weather providers and user-selectable priority chains."""
from pathlib import Path
import json

from . import dwd, geosphere, meteoswiss
from .model import ENSEMBLE_API, VARS

MODELS = {model.key: model for provider in (dwd, geosphere, meteoswiss) for model in provider.MODELS}
DWD_CHAIN = ("ruc", "d2", "eu", "global")
COUNTRY_PRESETS = {
    "DE": ("auto", ("Deutschland", "Germany"), DWD_CHAIN),
    "AT": ("auto_at", ("Österreich", "Austria"), ("claef", *DWD_CHAIN)),
    "CH": ("auto_ch", ("Schweiz", "Switzerland"), ("ch1", "ch2", *DWD_CHAIN)),
}
CHAINS = {key: models for key, _, models in COUNTRY_PRESETS.values()} | {"d2_eu": ("d2", "eu")}
WEATHER_MODES = (*CHAINS, *MODELS)


def weather_choices(mode):
    return CHAINS.get(mode, (mode,))


def catalog():
    borders = json.loads(Path(__file__).with_name("country-borders.json").read_text(encoding="utf-8"))
    return {
        "presets": [
            {"key": key, "country": country, "name": name, "models": models, "polygons": borders.get(country, [])}
            for country, (key, name, models) in COUNTRY_PRESETS.items()
        ],
        "chains": CHAINS,
        "models": {
            key: {"name": model.label, "grid_km": model.grid_km, "step": model.step,
                  "update_hours": model.update_hours, "horizon_hours": model.horizon_hours,
                  "availability": model.availability,
                  "ensemble": model.ensemble.members if model.ensemble else None}
            for key, model in MODELS.items()
        },
    }
