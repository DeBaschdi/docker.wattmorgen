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

"""Keep operational credentials out of model checkpoints and migrate old archives."""
from contextlib import closing
import gzip
import hashlib
import json
import logging
import sqlite3

ARCHIVE_NAME = "prognose-audit.sqlite3"
MIGRATION = "checkpoint-plant-allowlist"
LOG = logging.getLogger("wattmorgen.archive")
PLANT_FIELDS = ("latitude", "longitude", "elevation_m", "timezone", "train_from", "use_training_weather")
GRID_FIELDS = ("latitude", "longitude", "elevation_m")
STRING_FIELDS = ("name", "id", "unit", "db", "measurement", "field", "tag", "tag_value",
                 "inverter_limit_w", "ac_measurement", "ac_field")
GEOMETRY_FIELDS = ("kwp", "azimuth", "tilt", "temperature_coefficient_pct", "inverter", "ac_limit_w")
FORECAST_FIELDS = ("clear_days", "clear_step", "weather_days", "weather_model", "weather_benchmark",
                   "weather_step", "band_percentile")
CHAIN_FIELDS = ("short", "medium", "long")
STATION_FIELDS = ("provider", "id", "file")


def fields(source, keys):
    return {key: source[key] for key in keys if key in source}


def checkpoint_plant(config):
    """Retain the geometry, measurement mapping and options used to replay a forecast."""
    plant = fields(config, PLANT_FIELDS)
    if "strings" in config:
        plant["strings"] = [
            {**fields(row, STRING_FIELDS), "geometry": fields(row.get("geometry", {}), GEOMETRY_FIELDS)}
            for row in config["strings"]
        ]
    if "forecast_weather_grid" in config:
        plant["forecast_weather_grid"] = fields(config["forecast_weather_grid"], GRID_FIELDS)
    if isinstance(config.get("terrain_horizon"), dict):
        from terrain_horizon import normalise_horizon
        plant["terrain_horizon"] = normalise_horizon(config["terrain_horizon"], config["latitude"], config["longitude"])
    if "forecast" in config:
        forecast = config["forecast"]
        plant["forecast"] = fields(forecast, FORECAST_FIELDS)
        if "weather_chain" in forecast:
            plant["forecast"]["weather_chain"] = fields(forecast["weather_chain"], CHAIN_FIELDS)
    if "training_station" in config:
        station = config["training_station"]
        plant["training_station"] = fields(station, STATION_FIELDS) if station is not None else None
        if station is not None and "sources" in station:
            plant["training_station"]["sources"] = [source for source in station["sources"] if isinstance(source, str)]
    return plant


def encoded(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode()


def purge_wal(conn):
    busy, _, _ = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    if busy:
        raise sqlite3.OperationalError("WAL des Prognosearchivs konnte nicht bereinigt werden.")


def migrate_checkpoints(path):
    if not path.is_file() or path.is_symlink():
        return 0
    with closing(sqlite3.connect(path, timeout=15)) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='snapshots'").fetchone():
            return 0
        with conn:
            conn.execute("CREATE TABLE IF NOT EXISTS archive_migrations (name TEXT PRIMARY KEY)")
        if conn.execute("SELECT 1 FROM archive_migrations WHERE name=?", (MIGRATION,)).fetchone():
            return 0
        conn.execute("PRAGMA secure_delete=ON")
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute("SELECT key, payload, sha256 FROM snapshots WHERE kind='model' ORDER BY key")
            changed = 0
            for key, payload, digest in rows:
                raw = gzip.decompress(payload)
                if hashlib.sha256(raw).hexdigest() != digest:
                    raise ValueError(f"Prüfsumme stimmt nicht: model/{key}")
                checkpoint = json.loads(raw)
                original = checkpoint.get("plant")
                if not isinstance(original, dict):
                    continue
                plant = checkpoint_plant(original)
                if plant == original:
                    continue
                revised = encoded({**checkpoint, "plant": plant})
                conn.execute("UPDATE snapshots SET payload=?, sha256=? WHERE kind='model' AND key=?",
                             (gzip.compress(revised, compresslevel=3, mtime=0), hashlib.sha256(revised).hexdigest(), key))
                changed += 1
        purge_wal(conn)
        # Rebuild files with old free pages left by earlier versions without secure_delete.
        if conn.execute("PRAGMA freelist_count").fetchone()[0]:
            conn.execute("VACUUM")
            purge_wal(conn)
        with conn:
            conn.execute("INSERT OR IGNORE INTO archive_migrations(name) VALUES(?)", (MIGRATION,))
        if changed:
            LOG.info("%s Modellstände im Prognosearchiv bereinigt", changed)
        return changed


def migrate_site_archives(root):
    paths = [root / ARCHIVE_NAME]
    sites = root / "sites"
    if not sites.is_symlink():
        paths.extend(site / ARCHIVE_NAME for site in sites.glob("*") if site.is_dir() and not site.is_symlink())
    for path in paths:
        try:
            migrate_checkpoints(path)
        except (OSError, sqlite3.Error, ValueError, EOFError, TypeError, KeyError) as error:
            LOG.error("Modellstände konnten nicht bereinigt werden (%s): %s", path.parent.name, type(error).__name__)

