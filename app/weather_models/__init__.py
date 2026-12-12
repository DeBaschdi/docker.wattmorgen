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

from . import chmi, dwd, ecmwf, geosphere, global_models, harmonie, ilmeteo, kachelmann, meteofrance, meteoswiss, mosmix, ukmo
from .model import ENSEMBLE_API, VARS

PROVIDERS = (dwd, geosphere, meteoswiss, meteofrance, harmonie, chmi, ecmwf, ukmo, ilmeteo,
             global_models, mosmix, kachelmann)
MODELS = {model.key: model for provider in PROVIDERS for model in provider.MODELS}
DWD_CHAIN = ("ruc", "d2", "eu", "global")
COUNTRY_PRESETS = {
    "DE": ("auto", ("Deutschland", "Germany"), DWD_CHAIN),
    "AT": ("auto_at", ("Österreich", "Austria"), ("claef", *DWD_CHAIN)),
    "CH": ("auto_ch", ("Schweiz", "Switzerland"), ("ch1", "ch2", *DWD_CHAIN)),
}
CHAINS = {key: models for key, _, models in COUNTRY_PRESETS.values()} | {"d2_eu": ("d2", "eu")}
WEATHER_MODES = (*CHAINS, *MODELS, "custom")
CHAIN_SLOTS = ("short", "medium", "long")
DEFAULT_CHAIN = dict(zip(CHAIN_SLOTS, ("ruc", "d2", "global")))


def normalize_chain(value):
    if not isinstance(value, dict):
        raise ValueError("Ungültige Wettermodellkette")
    chain = {slot: value.get(slot, DEFAULT_CHAIN[slot]) for slot in CHAIN_SLOTS}
    if any(not isinstance(key, str) or key not in MODELS for key in chain.values()):
        raise ValueError("Unbekanntes Modell in der Wettermodellkette")
    return chain


def weather_choices(mode, chain=None):
    if mode == "custom":
        return tuple(dict.fromkeys(normalize_chain(chain if chain is not None else {}).values()))
    return CHAINS.get(mode, (mode,))


def catalog():
    borders = json.loads(Path(__file__).with_name("country-borders.json").read_text(encoding="utf-8"))
    return {
        "presets": [
            {"key": key, "country": country, "name": name, "models": models, "polygons": borders.get(country, [])}
            for country, (key, name, models) in COUNTRY_PRESETS.items()
        ],
        "chains": CHAINS,
        "default_chain": DEFAULT_CHAIN,
        "models": {
            key: {"name": model.label, "grid_km": model.grid_km, "step": model.step,
                  "update_hours": model.update_hours, "horizon_hours": model.horizon_hours,
                  "availability": model.availability, "paid": model.paid,
                  "ensemble": model.ensemble.members if model.ensemble else None,
                  "ensemble_step": model.ensemble.step if model.ensemble else None,
                  "ensemble_update_hours": (model.ensemble.update_hours or model.update_hours) if model.ensemble else None}
            for key, model in MODELS.items()
        },
    }
