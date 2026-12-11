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

"""Read historical irradiance at the PV site's coordinates."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import gzip
import json
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np
import pandas as pd

URL = "https://satellite-api.open-meteo.com/v1/archive"
COLUMNS = {"shortwave_radiation": "ghi", "diffuse_radiation": "dhi",
           "direct_normal_irradiance": "dni"}
DWD_MTG = "dwd_sis_europe_africa_v4"
SOURCES = (
    (DWD_MTG, 10, "2026-02-15"),
    ("eumetsat_lsa_saf_msg", 15, "2025-01-01"),
    ("eumetsat_sarah3", 30, "1983-01-01"),
)
SOURCE_IDS = tuple(source[0] for source in SOURCES)
SOURCE_NAMES = dict(zip(SOURCE_IDS, ("DWD Meteosat MTG", "EUMETSAT LSA SAF (MSG)", "EUMETSAT SARAH-3")))
FIELDS = ["ghi", "dhi", "dni", "temp", "wind", "duration", "source"]


def catalog():
    return [{"id": model, "name": SOURCE_NAMES[model], "interval_min": minutes,
             "grid_km": 2.5 if model == DWD_MTG else 5, "from": first}
            for model, minutes, first in SOURCES]


def fetch(config, first, stop, model):
    params = {"latitude": config["latitude"], "longitude": config["longitude"],
              "start_date": first.date().isoformat(),
              "end_date": (stop - pd.Timedelta(seconds=1)).date().isoformat(),
              "models": model, "hourly": ",".join(COLUMNS), "temporal_resolution": "native",
              "timeformat": "unixtime", "timezone": "UTC", "cell_selection": "nearest"}
    for delay in (1, 4, None):
        try:
            with urlopen(f"{URL}?{urlencode(params)}", timeout=22) as response:
                return json.load(response)["hourly"]
        except HTTPError as error:
            if delay is None or error.code not in (429, 500, 502, 503, 504):
                raise
        except (URLError, TimeoutError):
            if delay is None:
                raise
        sleep(delay)


def intervals(records, minutes, model):
    data = pd.DataFrame(records).rename(columns=COLUMNS)
    data.index = pd.to_datetime(data.pop("time"), unit="s", utc=True) - pd.Timedelta(minutes=minutes/2)
    for field in COLUMNS.values():
        data[field] = pd.to_numeric(data[field], errors="coerce")
    valid = data.ghi.between(0, 1500) & data.dhi.between(0, data.ghi + 5)
    return data.loc[valid, list(COLUMNS.values())].sort_index().assign(
        temp=np.nan, wind=np.nan, duration=minutes, source=model)


def select_intervals(parts, preference=()):
    """Use one resolution per UTC hour, preferring greater coverage then finer data."""
    if not parts:
        return pd.DataFrame(columns=FIELDS, index=pd.DatetimeIndex([], tz="UTC"))
    rows = pd.concat(parts).sort_index()
    hours = (rows.index - pd.to_timedelta(rows.duration/2, unit="min")).dt.floor("h")
    rows = rows.assign(hour=hours)
    source_coverage = rows.groupby(["hour", "source"], sort=False).duration.agg(["sum", "min"])
    ranked = source_coverage.reset_index()
    if preference:
        ranked["min"] = ranked.source.map({model: index for index, model in enumerate(preference)})
    best = (ranked.sort_values(["sum", "min"], ascending=[False, True])
            .drop_duplicates("hour").set_index("hour")["source"])
    return rows.loc[rows.source.eq(rows.hour.map(best)), FIELDS]


def _load(config, left, right, source, cache):
    model, minutes, beginning = source
    left = max(left, pd.Timestamp(beginning, tz="UTC"))
    if left >= right:
        return None
    path = cache / f"{model}-{left.date()}-{right.date()}.json.gz"
    if path.is_file():
        with gzip.open(path, "rt", encoding="utf-8") as file:
            records = json.load(file)
    else:
        records = fetch(config, left, right, model)
        if right <= pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta(days=7) and any(
                value is not None and value > 0 for value in records["shortwave_radiation"]):
            with NamedTemporaryFile(dir=cache, delete=False) as file:
                file.write(gzip.compress(json.dumps(records, separators=(",", ":")).encode()))
            Path(file.name).replace(path)
    return intervals(records, minutes, model)


def archive_intervals(config, first, stop, cache, selected=SOURCE_IDS):
    key = sha256(f'{config["latitude"]},{config["longitude"]}'.encode()).hexdigest()[:20]
    cache = cache / key
    cache.mkdir(parents=True, exist_ok=True)
    left = first.floor("D")
    end = stop.ceil("D")
    jobs = []
    while left < end:
        right = min(left + pd.offsets.QuarterBegin(startingMonth=1), end)
        jobs.extend((left, right, source) for source in SOURCES if source[0] in selected
                    and right > pd.Timestamp(source[2], tz="UTC"))
        left = right
    failures = []
    parts = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks = [pool.submit(_load, config, left, right, source, cache) for left, right, source in jobs]
        for task in tasks:
            try:
                part = task.result()
                if part is not None and not part.empty:
                    parts.append(part)
            except (OSError, ValueError, KeyError) as error:
                failures.append(error)
    return [part.loc[(part.index >= first) & (part.index < stop)] for part in parts], failures


def observations(config, first, stop, cache):
    preference = (config.get("training_station") or {}).get("sources", ())
    parts, failures = archive_intervals(config, first, stop, cache, preference or SOURCE_IDS)
    combined = select_intervals(parts, preference)
    if not combined.ghi.gt(0).any():
        raise ValueError("Keine Satellitenstrahlung am Anlagenstandort im gewählten Zeitraum.") from (
            failures[0] if failures else None)
    if failures:
        logging.warning("Einige Satelliten-Datenblöcke fehlen (%s). Erste Ursache: %s", len(failures), failures[0])
    return combined

