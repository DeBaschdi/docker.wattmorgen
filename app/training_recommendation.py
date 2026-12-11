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

"""Compare independent irradiance sources against the configured PV history."""
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from zipfile import BadZipFile

import pandas as pd

import satellite_weather
import station_weather
from settings import ROOT

STATION_DISTANCE_KM = 10
STATION_HEIGHT_DELTA_M = 120
MIN_PV_SHARE = .60


def paired_coverage(rows, pv_days):
    same_days = rows.loc[rows.index.normalize().isin(pv_days)]
    useful = same_days.ghi.ge(80) & same_days.dhi.notna()
    rows = same_days.loc[useful]
    if "duration" in rows:
        minutes = rows.duration
    else:
        steps = same_days.index.to_series().diff().dt.total_seconds().div(60)
        cadence = steps.loc[steps.between(1, 60)].median()
        minutes = pd.Series(15 if pd.isna(cadence) else cadence, index=rows.index)
    by_day = minutes.groupby(rows.index.normalize()).sum()
    days = by_day.loc[by_day.ge(60)].index
    valid_minutes = minutes.loc[minutes.index.normalize().isin(days)]
    return {"days": len(days), "from": days[0].date().isoformat() if len(days) else None,
            "to": days[-1].date().isoformat() if len(days) else None,
            "minutes": round(valid_minutes.sum()), "fine_minutes": round(valid_minutes.loc[valid_minutes.le(15)].sum())}


def _measure_station(station, first, stop, pv_days):
    try:
        rows = station_weather.radiation_observations(station, first, stop)
        return {**station, **paired_coverage(rows, pv_days)}
    except (OSError, ValueError, KeyError, BadZipFile):
        return {**station, "days": None}


def recommend(pv_days, stations, satellites, chain):
    floor = max(1, ceil(MIN_PV_SHARE * pv_days))
    if not pv_days:
        return {"source": None, "reason": "no_pv"}
    candidates = [s for s in stations if (s["days"] or 0) >= max(floor, ceil(.8*chain["days"]))
                  and s["distance_km"] <= STATION_DISTANCE_KM
                  and abs(s["delta_m"]) <= STATION_HEIGHT_DELTA_M]
    if candidates:
        station = min(candidates, key=lambda s: (s["distance_km"], abs(s["delta_m"]), -s["days"]))
        spec = {"provider": station["provider"], "file" if station["provider"] == "csv" else "id": station["id"]}
        return {"source": spec, "reason": "station", "name": station["name"], "days": station["days"]}
    if chain["days"] >= floor:
        singles = [s for s in satellites if s["days"] >= floor and
                   all(s[key] >= .95*chain[key] for key in ("days", "minutes", "fine_minutes"))]
        if singles:
            source = min(singles, key=lambda s: (s["interval_min"], -s["days"]))
            return {"source": {"provider": "satellite", "sources": [source["id"]]},
                    "reason": "single", "name": source["name"], "days": source["days"]}
        return {"source": {"provider": "satellite"}, "reason": "chain", "days": chain["days"]}
    return {"source": None, "reason": "low_coverage"}


def check(config):
    if not config.get("train_from") or not any("db" in string for string in config["strings"]):
        raise ValueError("Für die Empfehlung wird eine PV-Messreihe mit Trainingsbeginn benötigt.")
    first = pd.Timestamp(config["train_from"], tz="UTC")
    stop = pd.Timestamp.now(tz="UTC").normalize()
    if config["use_training_weather"]:
        stop -= pd.Timedelta(days=6)
    days = station_weather.pv_days(config, first, stop) if stop > first else set()
    rules = {"distance_km": STATION_DISTANCE_KM, "height_delta_m": STATION_HEIGHT_DELTA_M,
             "coverage_pct": round(MIN_PV_SHARE*100)}
    if not days:
        return {"pv_days": 0, "recommendation": recommend(0, [], [], {}), "rules": rules}
    first, stop = min(days), max(days) + pd.Timedelta(days=1)
    warnings = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        satellite_task = pool.submit(satellite_weather.archive_intervals, config, first, stop,
                                     ROOT / "training-weather" / "satellite")
        station_task = pool.submit(station_weather.station_candidates, config["latitude"],
                                   config["longitude"], config["elevation_m"], str(first.date()),
                                   config["timezone"])
        try:
            stations = station_task.result()
        except (OSError, ValueError, KeyError, BadZipFile):
            stations = []
            warnings.append("stations")
        with ThreadPoolExecutor(max_workers=3) as stations_pool:
            station_jobs = [stations_pool.submit(_measure_station, row, first, stop, days)
                            for row in stations[:10]]
            measured = [job.result() for job in station_jobs]
        parts, failures = satellite_task.result()
    if failures:
        warnings.append("satellites")
    if any(row["days"] is None for row in measured) and "stations" not in warnings:
        warnings.append("stations")
    satellites = [{**entry, **paired_coverage(satellite_weather.select_intervals(
        [part for part in parts if not part.empty and part.source.iloc[0] == entry["id"]]), days)}
                  for entry in satellite_weather.catalog()]
    chain = paired_coverage(satellite_weather.select_intervals(parts), days)
    chosen = recommend(len(days), measured, satellites, chain)
    return {"pv_days": len(days), "from": first.date().isoformat(), "to": max(days).date().isoformat(),
            "chain": chain, "stations": measured, "satellites": satellites, "rules": rules,
            "recommendation": chosen, "warnings": warnings}

