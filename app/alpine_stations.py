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

"""Public ten-minute station archives for Austria and Switzerland."""
from io import BytesIO
import re
from urllib.parse import urlencode

import pandas as pd

GEOSPHERE = "https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-10min"
SWISS_DATA = "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn"
SWISS_STAC = "https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-smn/items"
AUSTRIAN_FIELDS = {"cglo": "ghi", "chim": "dhi", "tl": "temp", "ffam": "wind"}
SWISS_FIELDS = {"gre000z0": "ghi", "ods000z0": "dhi", "tre200s0": "temp", "fu3010z0": "wind"}
DAY = pd.Timedelta(days=1)
MIDPOINT = pd.Timedelta(minutes=5)


def geosphere_catalog(load, today):
    metadata = load(GEOSPHERE + "/metadata", "metadata.json", 86400)
    for row in metadata["stations"]:
        if row["type"] != "COMBINED" or not row["has_global_radiation"]:
            continue
        first = pd.Timestamp(row["valid_from"]).date()
        last = min(today, pd.Timestamp(row["valid_to"]).date())
        yield ("geosphere", str(row["id"]), row["name"], "GeoSphere Austria",
               row["lat"], row["lon"], row["altitude"], first, last)


def geosphere_observations(identifier, first, stop, load):
    chunks = []
    fields = (*AUSTRIAN_FIELDS, *(key + "_flag" for key in AUSTRIAN_FIELDS))
    if stop < pd.Timestamp("1992-05-01", tz="UTC"):
        return merge_observations([])
    first = max(first, pd.Timestamp("1992-05-01", tz="UTC"))
    month = first.normalize().replace(month=((first.month - 1) // 3) * 3 + 1, day=1)
    while month < stop:
        end = month + pd.DateOffset(months=3)
        query = urlencode({"station_ids": identifier, "parameters": ",".join(fields),
                           "start": month.isoformat(), "end": end.isoformat()})
        name = f"{identifier}-{month:%Y%m}.json"
        age = 86400 if end > pd.Timestamp.now(tz="UTC") - 90 * DAY else None
        response = load(GEOSPHERE + "?" + query, name, age)
        if response["features"] and response["timestamps"]:
            data = response["features"][0]["properties"]["parameters"]
            stamps = pd.to_datetime(response["timestamps"], utc=True)
            rows = pd.DataFrame({field: value["data"] for field, value in data.items()}, index=stamps)
            for field in AUSTRIAN_FIELDS:
                if field in rows and field + "_flag" in rows:
                    # An edited or original reviewed reading is valid. Undefined
                    # or unreviewed archive values do not qualify for training.
                    rows[field] = rows[field].where(rows[field + "_flag"].isin([10, 11, 12, 20, 21, 22]))
            rows = rows.reindex(columns=list(AUSTRIAN_FIELDS)).rename(columns=AUSTRIAN_FIELDS)
            rows.index -= MIDPOINT
            chunks.append(rows)
        month = end
    return merge_observations(chunks)


def swiss_catalog(load, today):
    metadata = pd.read_csv(BytesIO(load(SWISS_DATA + "/ogd-smn_meta_stations.csv", "stations.csv", 86400)), sep=";", encoding="latin-1")
    inventory = pd.read_csv(BytesIO(load(SWISS_DATA + "/ogd-smn_meta_datainventory.csv", "inventory.csv", 86400)), sep=";", encoding="latin-1")
    radiation = inventory.loc[inventory.parameter_shortname.eq("gre000z0")]
    started = pd.to_datetime(radiation.data_since, format="%d.%m.%Y %H:%M", errors="coerce").dt.date
    ended = pd.to_datetime(radiation.data_till, format="%d.%m.%Y %H:%M", errors="coerce").dt.date
    spans = radiation.assign(first=started, last=ended.fillna(today)).groupby("station_abbr").agg(
        first=("first","min"), last=("last","max")).dropna()
    for row in metadata.itertuples():
        if row.station_abbr not in spans.index:
            continue
        first, last = spans.loc[row.station_abbr]
        yield ("meteoswiss", row.station_abbr, row.station_name, "MeteoSchweiz",
               row.station_coordinates_wgs84_lat, row.station_coordinates_wgs84_lon,
               row.station_height_masl, first, min(today, last))


def swiss_observations(identifier, first, stop, load_json, load):
    key = identifier.lower()
    assets = load_json(f"{SWISS_STAC}/{key}", f"{key}.json", 3600)["assets"]
    chunks = []
    now = pd.Timestamp.now(tz="UTC")
    current_year = pd.Timestamp(f"{now.year}-01-01", tz="UTC")
    recent_name = f"ogd-smn_{key}_t_recent.csv"
    for name, item in assets.items():
        historic = re.fullmatch(rf"ogd-smn_{key}_t_historical_(\d{{4}})-(\d{{4}})\.csv", name)
        recent = name == recent_name
        if historic:
            start_year, end_year = map(int, historic.groups())
            if (end_year < first.year or start_year > stop.year
                    or (first >= current_year and recent_name in assets)):
                continue
        elif not recent or stop < current_year - DAY:
            continue
        rows = pd.read_csv(BytesIO(load(item["href"], name, 12 * 3600 if recent else 7 * 86400)),
                           sep=";", usecols=lambda col: col in ("reference_timestamp", *SWISS_FIELDS))
        rows.index = pd.to_datetime(rows.pop("reference_timestamp"), format="%d.%m.%Y %H:%M", utc=True)
        rows = rows.rename(columns=SWISS_FIELDS)
        if "wind" in rows:
            rows["wind"] = pd.to_numeric(rows.wind, errors="coerce").div(3.6)
        df = rows.reindex(columns=list(SWISS_FIELDS.values()))
        df.index -= MIDPOINT
        if recent:
            chunks.insert(0, df.loc[first:stop])
        else:
            chunks.append(df.loc[first:stop])
    return merge_observations(chunks)


def merge_observations(chunks):
    if not chunks:
        return pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"))
    rows = pd.concat(chunks).sort_index(kind="stable")
    return rows.loc[~rows.index.duplicated(keep="first")]
