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

"""Persistent and bounded operation log shared by setup and forecast workers."""
from contextlib import closing
from datetime import datetime, timezone
from ipaddress import ip_address
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urlsplit

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    enabled INTEGER NOT NULL DEFAULT 1,
    days INTEGER NOT NULL DEFAULT 7
);
INSERT OR IGNORE INTO settings(singleton) VALUES(1);
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stamp INTEGER NOT NULL,
    level TEXT NOT NULL,
    operation TEXT NOT NULL,
    message TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS entry_time ON entries(stamp);
"""
LOGGER = logging.getLogger("wattmorgen")


class DebugLog:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as conn, conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)

    def connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def write(self, stamp, level, operation, message):
        with closing(self.connect()) as conn, conn:
            conn.execute("""INSERT INTO entries(stamp, level, operation, message)
                            SELECT ?, ?, ?, ? FROM settings WHERE singleton=1 AND enabled=1""",
                         (stamp, level, operation, message))

    def options(self):
        with closing(self.connect()) as conn:
            enabled, days = conn.execute("SELECT enabled, days FROM settings WHERE singleton=1").fetchone()
        return {"enabled": bool(enabled), "retention_days": days}

    def update(self, enabled, days):
        if type(enabled) is not bool or type(days) is not int or not 1 <= days <= 365:
            raise ValueError("Debug-Protokoll: Aufbewahrung zwischen 1 und 365 Tagen einstellen.")
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE settings SET enabled=?, days=? WHERE singleton=1", (enabled, days))
        self.prune()
        return self.options()

    def prune(self):
        with closing(self.connect()) as conn, conn:
            conn.execute("DELETE FROM entries WHERE stamp < ? - 86400 * (SELECT days FROM settings)",
                         (int(time.time()),))

    def export(self, anonymize=False, identifiers=()):
        with closing(self.connect()) as conn:
            rows = conn.execute("""SELECT stamp, level, operation, message FROM entries
                                   WHERE stamp >= ? - 86400 * (SELECT days FROM settings) ORDER BY id""",
                                (int(time.time()),))
            for stamp, level, operation, message in rows:
                if anonymize:
                    message = anonymized(message, identifiers)
                line = {"time": datetime.fromtimestamp(stamp, timezone.utc).isoformat(),
                        "level": level, "operation": operation, "message": message}
                yield json.dumps(line, ensure_ascii=False).encode("utf-8") + b"\n"

    def read(self, before=None, level=None):
        if level not in (None, "INFO", "WARNING", "ERROR"):
            raise ValueError("Ungültige Protokollstufe.")
        levels = ("ERROR", "CRITICAL") if level == "ERROR" else (level, level)
        with closing(self.connect()) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""SELECT id, stamp, level, operation, message FROM entries
                                  WHERE (? IS NULL OR id < ?) AND
                                        (? IS NULL OR level IN (?, ?)) AND
                                        stamp >= ? - 86400 * (SELECT days FROM settings)
                                  ORDER BY id DESC LIMIT 201""",
                                (before, before, level, *levels, int(time.time()))).fetchall()
        entries = [dict(row) for row in rows[:200]]
        for row in entries:
            row["time"] = datetime.fromtimestamp(row.pop("stamp"), timezone.utc).isoformat()
        return {**self.options(), "entries": entries, "before": entries[-1]["id"] if len(rows) > 200 else None}


AUTH_PARAMETER = re.compile(r"(?i)(\b(?:api[_-]?key|token|password|authorization)=)[^&\s,'\"]+")
USER_INFO = re.compile(r"(://)[^/@\s]+:[^/@\s]+@")


URL = re.compile(r"(?:https?|mqtts?|ssh)://[^\s,;\"]+", re.I)
ADDRESS = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b|(?<![\w:])(?:[\da-f]{0,4}:){2,}[\da-f:]*(?![\w:])", re.I)


def mask_address(match):
    address = match.group()
    try:
        ip_address(address)
    except ValueError:
        return address
    return "[address]"


def anonymized(message, identifiers):
    message = ADDRESS.sub(mask_address, URL.sub("[url]", message))
    for value in sorted(identifiers, key=len, reverse=True):
        message = re.sub(r"(?<!\w)" + re.escape(value) + r"(?!\w)", "[site]", message)
    return message


def credentials(config):
    for key, value in config.items():
        if isinstance(value, dict):
            yield from credentials(value)
        elif key in ("token", "password", "broker_password", "api_key", "kachelmann_key") and isinstance(value, str) and value:
            yield value


def private_identifiers(config):
    values = {str(config.get(key, "")) for key in ("latitude", "longitude", "elevation_m")}
    grid = config.get("forecast_weather_grid") or {}
    values.update(str(grid.get(key, "")) for key in ("latitude", "longitude", "elevation_m"))
    values.update(row[key] for row in config.get("strings", ())
                  for key in ("id", "name", "db", "measurement", "field", "tag_value") if row.get(key))
    for connection in (config.get("influx"), config.get("output_influx"), config.get("mqtt"),
                       (config.get("export") or {}).get("influx")):
        if not isinstance(connection, dict):
            continue
        host = urlsplit(connection.get("url", "")).hostname
        values.update(filter(None, (host, connection.get("user"), connection.get("org"), connection.get("prefix"))))
    values.update(filter(None, (config.get("output_db"), (config.get("training_station") or {}).get("file"))))
    return {str(value) for value in values if value is not None and len(str(value)) >= 2}


class DebugHandler(logging.Handler):
    def __init__(self, log, secrets=()):
        super().__init__(logging.INFO)
        self.log = log
        self.secrets = ()
        self.remember(secrets)

    def remember(self, secrets):
        with self.lock:
            self.secrets = tuple(sorted(set(self.secrets) | {str(value) for value in secrets if value},
                                        key=len, reverse=True))

    def emit(self, record):
        try:
            message = record.getMessage()
            if record.exc_info:
                error = record.exc_info[1]
                if str(error) not in message:
                    message += f" · {type(error).__name__}: {error}"
            message = USER_INFO.sub(r"\1[redacted]@", AUTH_PARAMETER.sub(r"\1[redacted]", message))
            for secret in self.secrets:
                message = message.replace(secret, "[redacted]")
            self.log.write(int(record.created), record.levelname, getattr(record, "operation", record.name), message[:4000])
        except (OSError, sqlite3.Error):
            self.handleError(record)


def configure(path, secrets=()):
    log = DebugLog(path)
    logging.getLogger().addHandler(DebugHandler(log, secrets))
    return log


def remember_credentials(config):
    for handler in logging.getLogger().handlers:
        if isinstance(handler, DebugHandler):
            handler.remember(credentials(config))


def log_operation(name, operation, *args):
    context = {"operation": name}
    LOGGER.info("Gestartet", extra=context)
    try:
        result = operation(*args)
    except Exception:
        LOGGER.error("Fehlgeschlagen", extra=context, exc_info=True)
        raise
    LOGGER.info("Abgeschlossen", extra=context)
    return result

