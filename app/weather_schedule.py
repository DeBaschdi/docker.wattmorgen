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

"""Model publication windows, shared results and bounded retries."""
from dataclasses import dataclass
import logging
from threading import Lock
import time

import requests

from weather_models.ilmeteo import PUBLICATION_DELAY_HOURS

LOG = logging.getLogger("wattmorgen.weather")
META = "https://api.open-meteo.com/data"
RETRIES = (300, 600, 900, 1800)
META_KEYS = {
    "gfs_global": "ncep_gfs025", "gfs025": "ncep_gefs025",
    "gem_global": "cmc_gem_gdps", "gem_global_ensemble": "cmc_gem_geps",
    "meteofrance_arome_france": "meteofrance_arome_france0025",
    "meteofrance_arpege_world": "meteofrance_arpege_world025",
    "ecmwf_aifs025_single": "ecmwf_aifs025_single",
    "icon_d2": "dwd_icon_d2_eps_native", "icon_eu": "dwd_icon_eu_eps_native",
    "icon_global": "dwd_icon_global_eps_native",
}
# Fallback delays after the UTC model start when availability metadata is unavailable.
DELAYS = {
    "ruc": 45, "d2": 75, "eu": 170, "global": 320, "claef": 120, "ch1": 125, "ch2": 210,
    "arome": 245, "arpege": 250, "arpege_world": 280, "alaro": 280, "harmonie_dmi": 155,
    "harmonie_knmi": 150, "ifs": 365, "ifs025": 415, "aifs": 410, "ukmo": 415,
    "gfs": 330, "gem": 380, "grapes": 420, "mosmix": 235,
}
ENSEMBLE_DELAYS = {
    "ruc": 50, "d2": 105, "eu": 195, "global": 230, "claef": 120, "ch1": 120, "ch2": 205,
    "ifs": 300, "ecmwf_ifs025_ensemble": 475, "aifs": 485, "gfs": 340, "gem": 385, "ukmo": 550,
}


@dataclass(frozen=True)
class Plan:
    seconds: int
    delay: int
    metadata: str | None = None
    run_hours: tuple = ()

    def next_window(self, now):
        if self.run_hours:
            midnight = int(now) // 86400 * 86400
            return min(day + hour * 3600 + self.delay for day in (midnight-86400, midnight, midnight+86400)
                       for hour in self.run_hours if day + hour * 3600 + self.delay > now)
        return ((int(now) - self.delay) // self.seconds + 1) * self.seconds + self.delay


def plan_for(model, source=None):
    if source is not None:
        interval = source.update_hours or model.update_hours or 4
        domain = None if source.read is not None else META_KEYS.get(source.name, source.name)
        delay = ENSEMBLE_DELAYS.get(source.name, ENSEMBLE_DELAYS.get(model.key, 120))
        return Plan(interval * 3600, delay * 60, domain, source.run_hours)
    interval = model.update_hours or (4 if model.paid else 3)
    domain = None if model.paid or model.background or model.key in ("mosmix", "open_meteo", "claef", "aifs") else (
        META_KEYS.get(model.api_model, model.api_model))
    delay = PUBLICATION_DELAY_HOURS * 60 if model.background else DELAYS.get(model.key, 15)
    return Plan(interval * 3600, delay * 60, domain)


def metadata(domain):
    response = requests.get(f"{META}/{domain}/static/meta.json", timeout=(2, 4))
    response.raise_for_status()
    data = response.json()
    run = int(data["last_run_initialisation_time"])
    available = int(data["last_run_availability_time"])
    interval = int(data["update_interval_seconds"])
    if run <= 0 or available < run or not 1800 <= interval <= 86400:
        raise ValueError("Ungültige Laufmetadaten")
    return run, available, interval


class Entry:
    def __init__(self):
        self.lock = Lock()
        self.pending = 0
        self.failures = 0
        self.value = None
        self.signature = None
        self.run = None
        self.partial = False
        self.received = 0


class RunCache:
    def __init__(self):
        self.entries = {}
        self.lock = Lock()

    def entry(self, key):
        with self.lock:
            return self.entries.setdefault(key, Entry())

    def latest(self, key, label, plan, loader, *, now=None):
        now = time.time() if now is None else now
        cell = self.entry(key)
        with cell.lock:
            if now < cell.pending:
                return self.usable(cell, now, plan)
            context = {"operation": label}
            try:
                run, available, interval = self.available_run(plan, now)
                if (run is not None and cell.run is not None and
                        (run < cell.run or (run == cell.run and not cell.partial))):
                    return self.retry(cell, now, plan, context, "Anbieter meldet noch den bisherigen Lauf")
                if available and now < available + 600:
                    cell.pending = available + 600
                    LOG.info("Neuer Lauf gemeldet · Abruf ab %s UTC",
                             time.strftime("%H:%M", time.gmtime(cell.pending)), extra=context)
                    return self.usable(cell, now, plan)
                LOG.info("Lauf wird abgerufen", extra=context)
                loaded = loader()
                value, signature = loaded[:2]
                retry_at = loaded[2] if len(loaded) > 2 else None
                if signature is not None and signature == cell.signature:
                    return self.retry(cell, now, plan, context, "Antwort enthält weiterhin dieselben Wetterdaten",
                                      retry_at or 0)
            except (OSError, ValueError, KeyError, TypeError) as error:
                self.retry(cell, now, plan, context, str(error), getattr(error, "retry_at", 0))
                if self.usable(cell, now, plan) is None:
                    return None
                return cell.value
            cell.value, cell.signature, cell.received = value, signature, now
            cell.partial = retry_at is not None
            if run is not None:
                cell.run = run
            if retry_at is not None:
                return self.retry(cell, now, plan, context, "Teillauf übernommen. Weitere Daten fehlen", retry_at)
            cell.failures = 0
            next_window = plan.next_window(now)
            if available and not plan.run_hours and 0 <= now - available < interval:
                next_window = max(now + 600, available + interval - 600)
            cell.pending = next_window
            LOG.info("Neuer Lauf übernommen · nächste Prüfung %s UTC",
                     time.strftime("%H:%M", time.gmtime(cell.pending)), extra=context)
            return value

    @staticmethod
    def available_run(plan, now):
        if plan.metadata:
            try:
                run, available, interval = metadata(plan.metadata)
                if now - available < 3 * interval:
                    return run, available, interval
                LOG.warning("Laufmetadaten für %s sind %.1f Stunden alt · Anbieterzeitfenster verwenden",
                            plan.metadata, (now - available) / 3600)
            except (OSError, ValueError, KeyError, TypeError) as error:
                LOG.warning("Laufmetadaten für %s nicht nutzbar (%s: %s) · Anbieterzeitfenster verwenden",
                            plan.metadata, type(error).__name__, error)
        return None, None, plan.seconds

    @staticmethod
    def usable(cell, now, plan):
        return cell.value if now - cell.received <= max(2 * plan.seconds, 10800) else None

    def retry(self, cell, now, plan, context, reason, retry_at=0):
        index = min(cell.failures, len(RETRIES) - 1)
        cell.failures += 1
        cell.pending = max(now + min(RETRIES[index], plan.seconds / 2), retry_at)
        # Back off to the next expected publication window after repeated misses.
        if cell.failures > len(RETRIES):
            cell.pending = max(cell.pending, plan.next_window(now))
        LOG.warning("%s · erneute Prüfung %s UTC", reason,
                    time.strftime("%H:%M", time.gmtime(cell.pending)), extra=context)
        return self.usable(cell, now, plan)


RUNS = RunCache()

