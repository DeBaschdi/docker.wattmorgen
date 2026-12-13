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
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Wattmorgen. If not, see <https://www.gnu.org/licenses/>.

"""Read the plant's published forecast for the setup preview."""

from datetime import datetime, timedelta
import logging
from math import isfinite
from zoneinfo import ZoneInfo

import pandas as pd

from output_config import FORECAST_BOUNDS, FORECAST_POWER, SERIES, WEATHER
from outputs import qualified
from settings import canonical_influx, influx_query, quoted


LOG = logging.getLogger("wattmorgen.forecast.preview")
CLEAR = "clear_power"


class ForecastPreviewUnavailable(OSError):
    """The canonical forecast database could not be read."""


def _read_fields(link, database, measurement, fields, predicate):
    source = qualified(SERIES[measurement][1], measurement)
    names = ", ".join(quoted(field) for field in fields)
    statement = f"SELECT {names} FROM {source} WHERE {predicate} ORDER BY time ASC"
    result = influx_query(link, statement, db=database, precision="s", timeout=5)
    curves = {field: {} for field in fields}
    for row in result:
        columns = row["columns"]
        time_col = columns.index("time")
        for field in fields:
            if field not in columns:
                continue
            value_col = columns.index(field)
            for point in row["values"]:
                stamp, value = point[time_col], point[value_col]
                if type(stamp) is int and type(value) in (int, float) and isfinite(value) and value >= 0:
                    curves[field][stamp] = value
    return curves


def _points(values, first, stop, step, zone, *, utc_grid=False):
    output = []
    previous = None
    for stamp, value in sorted(values.items()):
        if not first <= stamp < stop or (utc_grid and stamp % step != 0):
            continue
        if previous is not None and stamp - previous > step:
            output.append([datetime.fromtimestamp(previous + step, zone).isoformat(), None])
        output.append([datetime.fromtimestamp(stamp, zone).isoformat(), value])
        previous = stamp
    return output


def forecast_preview(config, scope, day, *, now=None):
    """Return one local day of canonical watts, with holes marked by null points."""
    if type(day) not in (int, str) or str(day) not in ("0", "1", "2"):
        raise ValueError("Für die Vorschau heute, morgen oder übermorgen auswählen.")
    day = int(day)
    if not config:
        raise ForecastPreviewUnavailable("Prognosevorschau nach der Einrichtung verfügbar.")
    if scope != "gesamt" and scope not in {row["id"] for row in config["strings"]}:
        raise ValueError("Unbekannter PV-String für die Prognosevorschau.")

    zone = ZoneInfo(config["timezone"])
    current = datetime.now(zone) if now is None else pd.Timestamp(now)
    if current.tzinfo is None:
        current = current.tz_localize(zone)
    selected = current.astimezone(zone).date() + timedelta(days=day)
    start = pd.Timestamp(selected).tz_localize(zone, ambiguous=True, nonexistent="shift_forward")
    end = pd.Timestamp(selected + timedelta(days=1)).tz_localize(zone, ambiguous=True, nonexistent="shift_forward")
    first, stop = int(start.timestamp()), int(end.timestamp())
    forecast = config["forecast"]
    percentile = forecast["band_percentile"]
    horizons = {"clear": forecast["clear_days"], "weather": forecast["weather_days"]}
    series = {"clear": [], "weather": [], "lower": [], "upper": []}
    link, db = canonical_influx(config), config["output_db"]
    predicate = f"""time >= {first}s AND time < {stop}s AND "scope" = {quoted(scope, "'")}"""

    try:
        if first < stop and day <= horizons["clear"]:
            clear = _read_fields(link, db, CLEAR, ("w",), predicate + """ AND "model" = 'klar'""")
            series["clear"] = _points(clear["w"], first, stop, forecast["clear_step"] * 60, zone)
        if first < stop and day <= horizons["weather"]:
            weather_predicate = predicate + f""" AND "model" = '{WEATHER}'"""
            weather = _read_fields(link, db, FORECAST_POWER, ("w",), weather_predicate)
            bounds = _read_fields(link, db, FORECAST_BOUNDS, ("lower_w", "upper_w"),
                                  weather_predicate + f' AND "ensemble_members" > 0 AND "percentile" = {percentile}')
            step = forecast["weather_step"] * 60
            series["weather"] = _points(weather["w"], first, stop, step, zone, utc_grid=True)
            for key in ("lower", "upper"):
                series[key] = _points(bounds[f"{key}_w"], first, stop, step, zone, utc_grid=True)
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError) as error:
        LOG.warning("Prognosevorschau konnte InfluxDB nicht lesen · %s", type(error).__name__)
        raise ForecastPreviewUnavailable("Gespeicherte Prognosewerte konnten nicht geladen werden.") from None

    return {"scope": scope, "day": day, "date": selected.isoformat(), "timezone": config["timezone"],
            "start": start.isoformat(), "end": end.isoformat(), "percentile": percentile,
            "horizons": horizons, "series": series}
