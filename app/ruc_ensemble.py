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

"""Solar irradiance at one native ICON-D2-RUC-EPS grid point."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import logging
from threading import local
from urllib.parse import quote

import eccodes as grib
import numpy as np
import pandas as pd
import requests

from data_sources import FORECAST_GRID, FORECAST_REQUIRED
from pv_model import sun_data
from weather_models.dwd import RUC_MODEL
from weather_models.model import minimum_members

BASE = "https://opendata.dwd.de/weather/nwp/v1/m"
MODEL = "icon-d2-ruc-eps"
FIELDS = ("ASWDIR_S", "ASWDIFD_S")
MEMBERS = range(1, 21)
HOUR = pd.Timedelta(hours=1)
QUARTER = pd.Timedelta(minutes=15)
HORIZON = 27
PUBLICATION_DELAY = pd.Timedelta(minutes=50)
HTTP = local()


def grib_url(model, field, run, lead, member=None):
    stamp = quote(run.strftime("%Y-%m-%dT%H:00"), safe="")
    ensemble = f"/e/{member:02}" if member is not None else ""
    return f"{BASE}/{model}/p/{field}/r/{stamp}{ensemble}/s/PT{lead:03}H00M.grib2"


def message(url):
    if not hasattr(HTTP, "session"):
        HTTP.session = requests.Session()
        HTTP.session.headers["User-Agent"] = "PV-Prognose/1.0"
    response = HTTP.session.get(url, timeout=(5, 15))
    response.raise_for_status()
    return grib.codes_new_from_message(response.content)


@lru_cache(maxsize=2)
def nearest_cell(run, latitude, longitude):
    coords = []
    for field in ("CLAT", "CLON"):
        handle = message(grib_url("icon-d2-ruc", field, run, 0))
        try:
            grid = grib.codes_get_string(handle, "uuidOfHGrid")
            values = grib.codes_get_values(handle)
            unit = grib.codes_get(handle, "units").lower()
            if unit in ("deg", "degree", "degrees", "degree n", "degree e", "degree_east", "degree_north"):
                values = np.deg2rad(values)
            elif unit not in ("rad", "radian", "radians"):
                raise ValueError(f"Unbekannte ICON-Gittereinheit: {unit}")
            coords.append((grid, values))
        finally:
            grib.codes_release(handle)
    (grid, lat), (longitude_grid, lon) = coords
    if grid != longitude_grid or len(lat) != len(lon):
        raise ValueError("ICON-Koordinaten gehören zu verschiedenen Gittern")
    phi, lam = np.deg2rad([latitude, longitude])
    distance = np.sin((lat - phi) / 2) ** 2 + np.cos(lat) * np.cos(phi) * np.sin((lon - lam) / 2) ** 2
    return grid, int(np.argmin(distance))


@lru_cache(maxsize=2 * HORIZON * len(MEMBERS) * len(FIELDS))
def cumulative_radiation(run, member, field, lead, grid, cell):
    handle = message(grib_url(MODEL, field, run, lead, member))
    try:
        # Older ecCodes versions expose these DWD intervals in minutes by default.
        grib.codes_set(handle, "stepUnits", 1)
        if (grib.codes_get_string(handle, "uuidOfHGrid") != grid
                or grib.codes_get(handle, "stepType") != "avg"
                or grib.codes_get(handle, "startStep") != 0
                or grib.codes_get(handle, "endStep") != lead
                or grib.codes_get(handle, "stepUnits") != 1):
            raise ValueError("Unerwartetes Gitter oder Zeitintervall in ICON-D2-RUC-EPS")
        # GRIB stores mean power since the model start. Multiply by lead
        # hours before subtracting the previous accumulated irradiation.
        return lead * float(grib.codes_get_elements(handle, "values", [cell])[0])
    finally:
        grib.codes_release(handle)


def load_irradiation(run, starts, daylight, grid, cell):
    leads = sorted({lead for start in starts[daylight] for lead in (start, start + 1) if lead})
    jobs = [(member, field, lead) for member in MEMBERS for field in FIELDS for lead in leads]

    def read(job):
        try:
            return cumulative_radiation(run, *job, grid, cell)
        except (OSError, ValueError, grib.CodesInternalError):
            return np.nan

    if not jobs:
        return np.zeros((len(MEMBERS), len(FIELDS), len(starts)))
    with ThreadPoolExecutor(max_workers=8) as pool:
        values = dict(zip(jobs, pool.map(read, jobs)))
    if any(not np.isfinite(value) for value in values.values()):
        logging.warning("ICON-D2-RUC-EPS %s ist für einzelne Stunden unvollständig", run)

    result = np.zeros((len(MEMBERS), len(FIELDS), len(starts)))
    for offset in np.flatnonzero(daylight):
        start = starts[offset]
        for i, member in enumerate(MEMBERS):
            for j, field in enumerate(FIELDS):
                previous = values[(member, field, start)] if start else 0
                result[i, j, offset] = max(values[(member, field, start + 1)] - previous, 0)
    return result


def radiation_members(now, stop, weather, *, grid=None):
    grid = FORECAST_GRID if grid is None else grid
    run = (now - PUBLICATION_DELAY).floor("h")
    base = weather.loc[weather["weather_model"].eq(RUC_MODEL), ["temp", "wind"]].copy()
    base.index -= QUARTER / 2
    base = base.loc[(base.index >= max(run, now.floor("h"))) &
                    (base.index < min(stop, run + HORIZON * HOUR))]
    if base.empty:
        raise ValueError("Keine ICON-D2-RUC-Intervalle für das Ensemble")
    sun = sun_data(base.index + QUARTER / 2).set_axis(base.index)
    starts = base.index.floor("h")
    hours = starts.unique()
    daylight = sun["elevation"].gt(-6).groupby(starts).any().reindex(hours).to_numpy()
    leads = ((hours - run) / HOUR).astype(int).to_numpy()
    try:
        grid_id, cell = nearest_cell(run, grid["latitude"], grid["longitude"])
    except grib.CodesInternalError as error:
        raise ValueError("ICON-D2-RUC-Gitter konnte nicht gelesen werden") from error
    radiation = load_irradiation(run, leads, daylight, grid_id, cell)
    complete = np.isfinite(radiation).all(axis=1)
    enough = complete.sum(axis=0) >= minimum_members(len(MEMBERS))
    if not enough.any():
        raise ValueError("Keine ICON-D2-RUC-EPS-Stunden mit genügend vollständigen Mitgliedern")

    good_hours = hours[enough]
    keep = starts.isin(good_hours)
    positions = good_hours.get_indexer(starts[keep])
    cosine = np.cos(np.deg2rad(sun.loc[keep, "zenith"].to_numpy()))
    members = []
    for direct, diffuse in radiation[:, :, enough]:
        beam = direct[positions]
        dni = np.divide(beam, cosine, out=np.zeros_like(beam), where=cosine > 0.02).clip(0, 1400)
        members.append(base.loc[keep].assign(ghi=beam + diffuse[positions], dni=dni, dhi=diffuse[positions])
                       .dropna(subset=FORECAST_REQUIRED))
    archive_values = radiation[:, :, enough]
    raw = {"source": BASE, "grid": grid_id, "cell": cell, "run": run.isoformat(),
           "hour_start": [stamp.isoformat() for stamp in good_hours], "incomplete": not bool(complete.all()),
           "fields": list(FIELDS), "irradiance_w_m2": np.where(np.isfinite(archive_values), archive_values, None).tolist()}
    return members, raw, run
