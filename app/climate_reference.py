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

"""Location-specific daily thermal reference from the NASA POWER climatology."""
import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np
import pandas as pd


URL = "https://power.larc.nasa.gov/api/temporal/climatology/point"
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
MONTH_START = np.array([pd.Timestamp(2000, month, 1).dayofyear - 1 for month in range(1, 13)])
MONTH_SPAN = np.diff(np.append(MONTH_START, 366))
MONTH_CENTER = MONTH_START + (MONTH_SPAN - 1) / 2
VARIABLES = {"temp": "T2M", "wind": "WS10M"}
RANGES = {"temp": (-90, 65), "wind": (0, 100)}
DEFAULTS = {"temp": 20., "wind": 1.}


def _cache_path(config, state):
    coordinates = _coordinates(config)
    if coordinates is None:
        return None
    latitude, longitude = coordinates
    directory = Path(state) if state is not None else Path(os.environ.get("PV_HOME", "/state"))
    return directory / "climate" / f"nasa-power-{latitude:.6f}_{longitude:.6f}.json"


def _coordinates(config):
    if config.get("latitude") is None or config.get("longitude") is None:
        return None
    return float(config["latitude"]), float(config["longitude"])


def _validate(payload):
    months = {}
    for field, (low, high) in RANGES.items():
        values = np.asarray(payload[field], dtype=float)
        if values.shape != (12,) or not np.all((low <= values) & (values <= high)):
            raise ValueError(f"Invalid monthly climatology for {field}")
        months[field] = values.tolist()
    return months


def _cached(path):
    if path is None:
        return None
    try:
        return _validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, KeyError, TypeError, ValueError):
        return None


def _download(config):
    latitude, longitude = _coordinates(config)
    params = {"latitude": f"{latitude:.6f}", "longitude": f"{longitude:.6f}",
              "parameters": ",".join(VARIABLES.values()), "community": "RE", "format": "JSON"}
    with urlopen(f"{URL}?{urlencode(params)}", timeout=10) as response:
        values = json.load(response)["properties"]["parameter"]
    return _validate({field: [values[parameter][month] for month in MONTHS]
                      for field, parameter in VARIABLES.items()})


def has_climate(config, *, state=None):
    return monthly_reference(config, state=state) is not None


def monthly_reference(config, *, state=None):
    return _cached(_cache_path(config, state))


def refresh_climate(config, *, state=None):
    """Fetch and publish a missing site reference, returning whether it changed."""
    path = _cache_path(config, state)
    if path is None or _cached(path) is not None:
        return False
    temporary = None
    try:
        months = _download(config)
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(months, handle)
        temporary.replace(path)
    except (OSError, KeyError, TypeError, ValueError) as error:
        logging.warning("NASA POWER Klimamittel nicht verfügbar · %s", type(error).__name__)
        return False
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return True


def local_weather(times, config, *, state=None, fetch=False):
    """Return air temperature and wind for each site's local calendar day."""
    if fetch:
        refresh_climate(config, state=state)
    return reference_weather(times, config.get("timezone", "UTC"), monthly_reference(config, state=state))


def reference_weather(times, timezone, months):
    """Recreate daily reference weather from cached or archived monthly values."""
    if months is None:
        defaults = pd.DataFrame(DEFAULTS, index=times)
        defaults.attrs["source"] = "default"
        return defaults
    local = times.tz_convert(timezone) if times.tz is not None else times
    day = MONTH_START[local.month.to_numpy() - 1] + local.day.to_numpy() - 1
    weather = pd.DataFrame({field: np.interp(day, MONTH_CENTER, values, period=366)
                            for field, values in months.items()}, index=times)
    weather.attrs["source"] = "climate"
    return weather


def historical_thermal(times, config, *, observed=None, archived=None, state=None):
    """Fill each historical thermal field, keeping its source for training weights."""
    climate = local_weather(times, config, state=state)
    result = climate.copy()
    for field, (low, high) in RANGES.items():
        result[f"{field}_source"] = climate.attrs["source"]
        for source, label in ((archived, "forecast"), (observed, "observed")):
            if source is not None and field in source:
                values = source[field].reindex(times)
                valid = values.between(low, high)
                result.loc[valid, field] = values[valid]
                result.loc[valid, f"{field}_source"] = label
    return result
