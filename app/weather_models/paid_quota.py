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

"""Cross-process request budget for one API credential."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

DAY = 86400
HOURLY_RESERVE = 24

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (credential TEXT NOT NULL, stamp REAL NOT NULL);
CREATE INDEX IF NOT EXISTS calls_by_credential ON calls(credential, stamp);
CREATE TABLE IF NOT EXISTS blocked (credential TEXT PRIMARY KEY, ends REAL NOT NULL);
CREATE TABLE IF NOT EXISTS hourly_calls (credential TEXT NOT NULL, stamp REAL NOT NULL);
CREATE INDEX IF NOT EXISTS hourly_calls_by_credential ON hourly_calls(credential, stamp);
CREATE TABLE IF NOT EXISTS forecast_grids (
    credential TEXT NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL, hours INTEGER NOT NULL,
    window INTEGER NOT NULL, payload TEXT,
    PRIMARY KEY (credential, latitude, longitude, hours)
);
"""


class QuotaLimit(ValueError):
    def __init__(self, when):
        super().__init__("Kachelmannwetter: API-Abruflimit erreicht.")
        self.retry_at = when


class PaidQuota:
    def __init__(self, path, limit=50):
        self.path = Path(path)
        self.limit = limit

    def connection(self):
        conn = sqlite3.connect(self.path, timeout=5)
        conn.executescript(SCHEMA)
        return conn

    @staticmethod
    def fingerprint(credential):
        return sha256(credential.encode()).hexdigest()

    def reserve(self, credential, now, *, grid=None, window=None, hourly=False):
        key = self.fingerprint(credential)
        with closing(self.connection()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if grid is not None:
                cached = conn.execute("""SELECT window FROM forecast_grids
                    WHERE credential=? AND latitude=? AND longitude=? AND hours=?""", (key, *grid)).fetchone()
                if cached and cached[0] >= window:
                    return False
            conn.execute("DELETE FROM calls WHERE stamp <= ?", (now-DAY,))
            conn.execute("DELETE FROM hourly_calls WHERE stamp <= ?", (now-DAY,))
            blocked = conn.execute("SELECT ends FROM blocked WHERE credential=?", (key,)).fetchone()
            if blocked and blocked[0] > now:
                raise QuotaLimit(blocked[0])
            count, earliest = conn.execute("SELECT count(*), min(stamp) FROM calls WHERE credential=?", (key,)).fetchone()
            if count >= self.limit:
                raise QuotaLimit(earliest+DAY)
            if grid is not None and not hourly:
                hourly_count, = conn.execute("SELECT count(*) FROM hourly_calls WHERE credential=?", (key,)).fetchone()
                if count - hourly_count >= self.limit - min(HOURLY_RESERVE + 1, self.limit - 1):
                    raise QuotaLimit(earliest+DAY)
            conn.execute("INSERT INTO calls VALUES(?, ?)", (key, now))
            if hourly:
                conn.execute("INSERT INTO hourly_calls VALUES(?, ?)", (key, now))
            if grid is not None:
                conn.execute("""INSERT INTO forecast_grids VALUES(?, ?, ?, ?, ?, NULL)
                    ON CONFLICT(credential, latitude, longitude, hours)
                    DO UPDATE SET window=excluded.window""", (key, *grid, window))
            return True

    def cached_grid(self, credential, grid):
        key = self.fingerprint(credential)
        with closing(self.connection()) as conn:
            row = conn.execute("""SELECT payload FROM forecast_grids
                WHERE credential=? AND latitude=? AND longitude=? AND hours=?""", (key, *grid)).fetchone()
        return json.loads(row[0]) if row and row[0] is not None else None

    def save_grid(self, credential, grid, window, payload):
        key = self.fingerprint(credential)
        with closing(self.connection()) as conn, conn:
            conn.execute("""UPDATE forecast_grids SET payload=?
                WHERE credential=? AND latitude=? AND longitude=? AND hours=? AND window=?""",
                (json.dumps(payload, separators=(",", ":")), key, *grid, window))

    def block(self, credential, until):
        key = self.fingerprint(credential)
        with closing(self.connection()) as conn, conn:
            conn.execute("""INSERT INTO blocked VALUES(?, ?) ON CONFLICT(credential)
                            DO UPDATE SET ends=max(ends,excluded.ends)""", (key, until))

