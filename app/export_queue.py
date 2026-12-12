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

"""Persist custom InfluxDB points until the destination acknowledges them."""
from contextlib import closing
from hashlib import sha256
import json
import logging
import sqlite3

from outputs import Point, write_points

LOG = logging.getLogger("wattmorgen.influx.export")
BATCH_SIZE = 2000


class ExportQueue:
    def __init__(self, path, config):
        self.path = path
        self.config = config
        link = config["influx"]
        destination = [link["version"], link["url"], link.get("org"), config["database"], config["retention"]]
        self.destination = sha256(json.dumps(destination).encode()).hexdigest()

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=15)
        conn.execute("""CREATE TABLE IF NOT EXISTS export_queue (
            target TEXT NOT NULL, measurement TEXT NOT NULL, tags TEXT NOT NULL, stamp INTEGER NOT NULL,
            fields TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (target, measurement, tags, stamp)
        )""")
        return conn

    def add(self, points):
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            for point in points:
                tags = json.dumps(point.tags, sort_keys=True, separators=(",", ":"))
                identity = self.destination, point.measurement, tags, point.timestamp
                old = conn.execute("""SELECT fields FROM export_queue
                    WHERE target=? AND measurement=? AND tags=? AND stamp=?""", identity).fetchone()
                fields = (json.loads(old[0]) if old else {}) | point.fields
                conn.execute("""INSERT INTO export_queue(target,measurement,tags,stamp,fields)
                    VALUES(?,?,?,?,?) ON CONFLICT(target,measurement,tags,stamp)
                    DO UPDATE SET fields=excluded.fields, revision=export_queue.revision+1""",
                             (*identity, json.dumps(fields, allow_nan=False, separators=(",", ":"))))

    def flush(self):
        with closing(self.connect()) as conn:
            batch = conn.execute("""SELECT measurement,tags,stamp,fields,revision FROM export_queue
                WHERE target=? ORDER BY rowid LIMIT ?""", (self.destination, BATCH_SIZE)).fetchall()
            if not batch:
                return
            points = [Point(measurement,json.loads(tags),json.loads(fields),stamp)
                      for measurement,tags,stamp,fields,_ in batch]
            write_points(self.config["influx"], self.config["database"], self.config["retention"], points, timeout=8)
            with conn:
                conn.executemany("""DELETE FROM export_queue
                    WHERE target=? AND measurement=? AND tags=? AND stamp=? AND revision=?""",
                                 [(self.destination, measurement,tags,stamp,revision)
                                  for measurement,tags,stamp,_,revision in batch])
            LOG.info("Zusatzexport abgeschlossen · %s Punkte", len(points))

