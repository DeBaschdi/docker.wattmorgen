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

"""Regression tests for the settings summary of weather model rankings."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from benchmark_ranking import ARCHIVE, enabled_models, ranking_snapshot
from weather_benchmark import SCHEMA, expected_daylight, ranking_tables
from weather_models import MODELS


class BenchmarkRankingSnapshotTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.archive = Path(temporary.name) / ARCHIVE
        self.config = {"forecast": {"weather_benchmark": True}, "timezone": "Europe/Berlin",
                       "latitude": 50.1, "longitude": 8.7, "elevation_m": 115}
        self.day = pd.Timestamp("2026-12-13", tz=self.config["timezone"])

    def test_disabled_and_empty_archive_do_not_create_state(self):
        disabled = {**self.config, "forecast": {"weather_benchmark": False}}
        noon = self.day + pd.Timedelta(hours=12)
        self.assertEqual(ranking_snapshot(self.archive, disabled, noon)["state"], "disabled")
        result = ranking_snapshot(self.archive, self.config, noon)
        self.assertEqual((result["state"], result["earliest_day"]), ("waiting", "2026-12-15"))
        self.assertFalse(self.archive.exists())
        before_dawn = self.day + pd.Timedelta(hours=3)
        self.assertEqual(ranking_snapshot(self.archive, self.config, before_dawn)["earliest_day"], "2026-12-14")

    def test_before_target_forecasts_preserve_earliest_date_when_late_in_day(self):
        today = self.day
        tomorrow = today + pd.DateOffset(days=1)
        slots = [int(stamp) for stamp in expected_daylight(today, tomorrow)]
        with closing(sqlite3.connect(self.archive)) as conn:
            conn.execute("CREATE TABLE forecasts (stamp INTEGER, model TEXT, issued INTEGER, watts REAL)")
            with conn:
                conn.executemany("INSERT INTO forecasts VALUES (?, ?, ?, ?)",
                                 [(stamp, model, stamp - 1, 200.) for stamp in slots for model in ("ruc", "d2")])
            # This older archive can inform the date before the worker adds the new ranking tables.
            now = today + pd.Timedelta(hours=21)
            result = ranking_snapshot(self.archive, self.config, now)
            self.assertEqual((result["state"], result["earliest_day"]), ("waiting", "2026-12-14"))
            with conn:
                conn.execute("UPDATE forecasts SET issued = stamp WHERE model = 'ruc'")
            self.assertEqual(ranking_snapshot(self.archive, self.config, now)["earliest_day"], "2026-12-15")

    def test_summary_matches_the_grafana_all_time_window(self):
        keys = enabled_models(self.config)[:6]
        earlier = self.day - pd.DateOffset(days=3)
        recent = self.day - pd.DateOffset(days=1)
        with closing(sqlite3.connect(self.archive)) as conn:
            conn.executescript(SCHEMA)
            with conn:
                for day, watts in ((earlier, 10.), (recent, 30.)):
                    stamp = int(day.timestamp())
                    conn.execute("INSERT INTO ranking_days VALUES(?, ?, ?)", (stamp, watts, 32))
                    conn.executemany("INSERT INTO ranking_daily_forecasts VALUES(?, ?, ?)",
                                     [(stamp, model, watts * (1 + 0.1 * (rank + 1)))
                                      for rank, model in enumerate(keys)])
            metrics = next(rows for (period, start, end), rows in ranking_tables(
                conn, self.day, enabled_models(self.config)).items() if period == "all")
        result = ranking_snapshot(self.archive, self.config, self.day + pd.Timedelta(hours=12))
        self.assertEqual((result["state"], result["days_comparable"]), ("ready", 2))
        self.assertEqual((result["first_day"], result["last_day"]), ("2026-12-10", "2026-12-12"))
        self.assertIsNone(result["earliest_day"])
        self.assertEqual(len(result["rows"]), 5)
        for key, row in zip(keys, result["rows"]):
            self.assertEqual(row["model"], MODELS[key].label)
            for column in ("rank", "rank_error_pct", "error_pct", "forecast_kwh", "measured_kwh"):
                self.assertEqual(row[column], metrics[key][column])

    def test_corrupt_archive_is_an_error_not_an_empty_ranking(self):
        self.archive.write_text("invalid database", encoding="utf-8")
        with self.assertRaises(sqlite3.DatabaseError):
            ranking_snapshot(self.archive, self.config, self.day)


if __name__ == "__main__":
    unittest.main()
