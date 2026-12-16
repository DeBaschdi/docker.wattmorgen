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

"""Manual shade observations and their historical weather context."""
from base64 import b64decode, b64encode
from datetime import date
import gzip
import json
import logging
import sqlite3

import numpy as np
import pandas as pd

from audit_privacy import ARCHIVE_NAME
from climate_reference import historical_thermal, local_weather
from clear_report_projection import REPORT_INFLUENCE_DAYS
from start_profile import thermal_factor

CALENDAR_DAYS = 366
MINUTES = 1440
RADIATION = ["ghi", "dni", "dhi"]
THERMAL = ["temp", "wind"]


def keep_observation_dates(points, saved, day):
    previous = {(point["time"], point["w"]): point for point in saved}
    return [previous.get((point["time"], point["w"]), {**point, "date": point.get("date", day.isoformat())})
            for point in points]


def keep_period_dates(periods, saved, year):
    previous = {(period["first"], period["last"]): period for period in saved}
    result = []
    for period in periods:
        first, last = period["first"], period["last"]
        old = previous.get((first, last), {})
        try:
            start = date.fromisoformat(f"{year}-{first}")
            stop = date.fromisoformat(f"{year + (last < first)}-{last}")
        except ValueError:
            result.append(period)
            continue
        result.append({**period,
                       "at_start": keep_observation_dates(period["at_start"], old.get("at_start", ()), start),
                       "at_end": keep_observation_dates(period["at_end"], old.get("at_end", ()), stop)})
    return result


def encode_anchors(ordinary):
    mask = np.zeros((CALENDAR_DAYS, MINUTES), dtype=bool)
    if not ordinary.empty:
        mask[ordinary["calendar_day"].to_numpy(), ordinary["minute"].to_numpy()] = True
    return b64encode(np.packbits(mask).tobytes()).decode("ascii")


def exact_anchors(model):
    encoded = model.get("tiles", {}).get("independent_minutes")
    if not encoded:
        return None
    try:
        values = np.frombuffer(b64decode(encoded, validate=True), dtype=np.uint8)
        return np.unpackbits(values).reshape(CALENDAR_DAYS, MINUTES)
    except ValueError:
        return None


def nearest_anchors(anchors, day, minutes, direction):
    edge = np.full(len(minutes), REPORT_INFLUENCE_DAYS)
    if anchors is not None:
        for step in range(1, REPORT_INFLUENCE_DAYS):
            mask = anchors[(day + direction * step) % CALENDAR_DAYS, minutes].astype(bool)
            edge[mask & (edge > step)] = step
    return edge


def archived_model_weather(times, state):
    """Use a saved main run only for the intervals it covered when issued."""
    data = pd.DataFrame(np.nan, index=times, columns=RADIATION + THERMAL)
    if times.empty or state is None or not (path := state / ARCHIVE_NAME).is_file():
        return data
    try:
        from data_sources import weather_from_snapshot

        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1) as archive:
            for day in times.normalize().unique():
                requested = data.loc[times.normalize() == day]
                first, last = requested.index[[0, -1]]
                candidates = archive.execute("""
                    SELECT recorded_at, payload FROM snapshots
                    WHERE kind='dwd' AND status='ok' AND valid_from<=? AND valid_to>=?
                      AND recorded_at<=? ORDER BY recorded_at DESC
                    """, (int(last.timestamp()) + 450, int(first.timestamp()) - 450, int(last.timestamp())))
                for issued, payload in candidates:
                    indexes = requested.index[requested.index >= pd.Timestamp(issued, unit="s", tz="UTC")]
                    if indexes.empty:
                        continue
                    raw = json.loads(gzip.decompress(payload)).get("input", {})
                    for run in (raw, *raw.get("fallback_runs", ())):
                        try:
                            weather = weather_from_snapshot(run, first - pd.Timedelta(minutes=15),
                                                            last + pd.Timedelta(minutes=15))
                            aligned = weather.reindex(indexes, method="nearest",
                                                      tolerance=pd.Timedelta(minutes=7.5))
                        except (TypeError, ValueError, KeyError):
                            continue
                        requested.loc[indexes] = requested.loc[indexes].combine_first(aligned[requested.columns])
                    if requested.notna().all(axis=None):
                        break
                data.loc[requested.index] = requested
    except (OSError, sqlite3.Error, ValueError):
        logging.debug("Archiviertes Wetter für Schattenkorrekturen nicht verfügbar", exc_info=True)
    return data


def archive_thermal_inputs(times, state):
    """Reuse the ERA5 blocks already stored by the training worker."""
    data = pd.DataFrame(np.nan, index=times, columns=RADIATION + THERMAL)
    if times.empty or state is None:
        return data
    from data_sources import as_weather

    periods = times.strftime("%Y%m")
    for path in (state / "training").glob("era5-*.json"):
        month = pd.Period(path.stem.removeprefix("era5-"), freq="M")
        requested = times[np.isin(periods, [(month + step).strftime("%Y%m") for step in range(4)])]
        if requested.empty:
            continue
        try:
            records = json.loads(path.read_text(encoding="utf-8"))
            weather = as_weather(records, pd.Timedelta(hours=1))
            samples = align_archive(weather, requested, data.columns)
        except (OSError, TypeError, ValueError, KeyError):
            continue
        data.loc[requested] = data.loc[requested].combine_first(samples)
    return data


def align_archive(weather, times, fields):
    """Interpolate through a missing hour, not a prolonged archive gap."""
    result = pd.DataFrame(index=times)
    for name in fields:
        source = weather[name].dropna() if name in weather else pd.Series(dtype=float, index=times[:0])
        before = source.index.get_indexer(times, method="pad")
        after = source.index.get_indexer(times, method="backfill")
        valid = (before >= 0) & (after >= 0)
        valid[valid] &= (source.index[after[valid]] - source.index[before[valid]]) <= pd.Timedelta(hours=2)
        result[name] = (source.reindex(source.index.union(times)).interpolate(method="time", limit_area="inside")
                        .reindex(times).where(valid))
    return result


def fitting_weather(position, sun, config, state, *, observed=None, archive=None):
    times = sun.index
    primary = observed if observed is not None else pd.DataFrame(index=times)
    if archive is not None:
        primary = primary.combine_first(archive.reindex(times))
    if all(field in primary for field in RADIATION + THERMAL) and primary[RADIATION + THERMAL].notna().all(axis=None):
        forecast = pd.DataFrame(index=times)
    else:
        forecast = archived_model_weather(times, state)
    thermal = historical_thermal(times, config, observed=primary, archived=forecast)
    clear = position.get_clearsky(times, solar_position=sun)
    radiation = (primary.reindex(columns=RADIATION).combine_first(forecast.reindex(columns=RADIATION))
                 .combine_first(clear))
    return radiation, thermal


def thermal_certainty(thermal):
    weight = {"observed": 1., "forecast": .9, "climate": .8, "default": .7}
    return np.minimum(thermal.temp_source.map(weight), thermal.wind_source.map(weight)).to_numpy()


def recorded_watts(points, solar, roof, position, config, state, clear_weather=None):
    """Translate a dated manual observation to the current clear-sky basis."""
    watts = np.asarray([point["w"] for point in points], dtype=float)
    certainty = np.ones(len(points))
    dated = np.array([bool(point.get("date")) for point in points])
    if not roof:
        return watts, certainty
    legacy = local_weather(solar.index, config)
    certainty[~dated] = .8 if legacy.attrs["source"] == "climate" else .7
    if not dated.any():
        return watts, certainty
    when = pd.DatetimeIndex([f'{point["date"]} {point["time"]}' for point in points if point.get("date")])
    when = when.tz_localize(config["timezone"], ambiguous=False, nonexistent="NaT").tz_convert("UTC")
    valid = ~when.isna()
    if not valid.any():
        return watts, certainty
    indexes = np.flatnonzero(dated)[valid]
    original = when[valid]
    unique = original.unique().sort_values()
    archived = archive_thermal_inputs(unique, state)
    sun = position.get_solarposition(unique)
    radiation, thermal = fitting_weather(position, sun, config, state, archive=archived)
    factor = thermal_factor(sun, roof, radiation, thermal.temp, thermal.wind).reindex(original).to_numpy()
    display = solar.iloc[indexes]
    clear = position.get_clearsky(display.index, solar_position=display)
    climate = (clear_weather(display.index) if clear_weather else
               local_weather(display.index, config))
    reference = thermal_factor(display, roof, clear, climate.temp, climate.wind).to_numpy()
    ratio = np.divide(reference, factor, out=np.ones_like(reference), where=(factor >= .65) & (factor <= 1.4))
    watts[indexes] *= ratio
    certainty[indexes] = pd.Series(thermal_certainty(thermal), index=unique).reindex(original).to_numpy()
    return watts, certainty
