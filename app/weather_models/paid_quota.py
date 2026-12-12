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
from pathlib import Path
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (credential TEXT NOT NULL, stamp REAL NOT NULL);
CREATE INDEX IF NOT EXISTS calls_by_credential ON calls(credential, stamp);
CREATE TABLE IF NOT EXISTS blocked (credential TEXT PRIMARY KEY, ends REAL NOT NULL);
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

    def reserve(self, credential, now):
        key = self.fingerprint(credential)
        with closing(self.connection()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM calls WHERE stamp <= ?", (now-86400,))
            blocked = conn.execute("SELECT ends FROM blocked WHERE credential=?", (key,)).fetchone()
            if blocked and blocked[0] > now:
                raise QuotaLimit(blocked[0])
            count, earliest = conn.execute("SELECT count(*), min(stamp) FROM calls WHERE credential=?", (key,)).fetchone()
            if count >= self.limit:
                raise QuotaLimit(earliest+86400)
            conn.execute("INSERT INTO calls VALUES(?, ?)", (key, now))

    def block(self, credential, until):
        key = self.fingerprint(credential)
        with closing(self.connection()) as conn, conn:
            conn.execute("""INSERT INTO blocked VALUES(?, ?) ON CONFLICT(credential)
                            DO UPDATE SET ends=max(ends,excluded.ends)""", (key, until))

