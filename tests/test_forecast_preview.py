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
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Wattmorgen. If not, see <https://www.gnu.org/licenses/>.

import unittest
from unittest.mock import patch

import pandas as pd

from forecast_preview import ForecastPreviewUnavailable, forecast_preview


FORECAST = {"clear_days": 180, "weather_days": 3, "clear_step": 60, "weather_step": 15, "band_percentile": 20}
CONFIG = {
    "timezone": "Europe/Berlin",
    "strings": [{"id": "east"}, {"id": "west"}],
    "influx": {"url": "http://source", "user": "source_user", "password": "source-password"},
    "output_influx": {"version": "2", "url": "http://canonical", "org": "example", "token": "private-token"},
    "output_db": "main",
    "forecast": FORECAST,
    "export": {"mode": "custom", "influx": {"url": "http://extra"}, "database": "custom"},
}


class ForecastPreviewTest(unittest.TestCase):
    def test_reads_canonical_curves_and_keeps_real_zero_and_internal_gaps(self):
        first = int(pd.Timestamp("2025-03-01T00:00:00+01:00").timestamp())
        samples = (
            [{"columns": ["time", "w"], "values": [[first, 0], [first + 7200, 40]]}],
            [{"columns": ["time", "w"], "values": [[first, 0], [first + 300, 30], [first + 900, 45]]}],
            [{"columns": ["time", "lower_w", "upper_w"], "values": [[first, 0, 0], [first + 1800, 20, 70]]}],
        )
        with patch("forecast_preview.influx_query", side_effect=samples) as query:
            result = forecast_preview(CONFIG, "west", "0", now="2025-03-01T12:05Z")

        calls = query.call_args_list
        self.assertEqual(len(calls), 3)
        clear, weather, bounds = [call.args[1] for call in calls]
        self.assertIn('FROM "laufzeit"."clear_power"', clear)
        self.assertIn('FROM "laufzeit"."weather_forecast"', weather)
        self.assertIn('FROM "laufzeit"."weather_forecast_bounds"', bounds)
        self.assertIn("\"model\" = 'klar'", clear)
        self.assertIn("\"model\" = 'weather'", weather)
        self.assertIn("\"model\" = 'weather'", bounds)
        self.assertIn('"ensemble_members" > 0 AND "percentile" = 20', bounds)
        for call in calls:
            self.assertEqual(call.args[0], CONFIG["output_influx"])
            self.assertEqual(call.kwargs, {"db": "main", "precision": "s", "timeout": 5})
            self.assertIn('"scope" = \'west\'', call.args[1])
            self.assertIn(f"time >= {first}s AND time < {first + 86400}s", call.args[1])

        self.assertEqual(result["horizons"], {"clear": 180, "weather": 3})
        self.assertEqual(result["percentile"], 20)
        self.assertEqual(result["scope"], "west")
        self.assertEqual(result["day"], 0)
        self.assertEqual(result["timezone"], "Europe/Berlin")
        self.assertEqual(result["date"], "2025-03-01")
        series = result["series"]
        self.assertEqual(series["weather"], [["2025-03-01T00:00:00+01:00", 0], ["2025-03-01T00:15:00+01:00", 45]])
        self.assertEqual(series["clear"][1], ["2025-03-01T01:00:00+01:00", None])
        self.assertEqual(series["lower"][0], ["2025-03-01T00:00:00+01:00", 0])
        self.assertEqual(series["upper"][1], ["2025-03-01T00:15:00+01:00", None])

    def test_calendar_offsets_include_dst_changes_and_keep_midnight_in_site_timezone(self):
        with patch("forecast_preview.influx_query", return_value=[]):
            spring = forecast_preview(CONFIG, "gesamt", 1, now="2025-03-29T13:00Z")
            autumn = forecast_preview(CONFIG, "gesamt", 0, now="2025-10-25T22:30Z")
            chatham = forecast_preview({**CONFIG, "timezone": "Pacific/Chatham"}, "gesamt", 2,
                                       now="2025-03-03T11:35Z")
        self.assertEqual(spring["start"], "2025-03-30T00:00:00+01:00")
        self.assertEqual(spring["end"], "2025-03-31T00:00:00+02:00")
        self.assertEqual(autumn["start"], "2025-10-26T00:00:00+02:00")
        self.assertEqual(autumn["end"], "2025-10-27T00:00:00+01:00")
        self.assertEqual(chatham["start"], "2025-03-06T00:00:00+13:45")

    def test_empty_curves_and_configured_limits_do_not_pass_stale_data(self):
        cfg = {**CONFIG, "forecast": {**FORECAST, "weather_days": 1}}
        with patch("forecast_preview.influx_query", return_value=[]) as query:
            result = forecast_preview(cfg, "gesamt", "2", now="2025-03-01T12:05Z")
        self.assertEqual(result["series"], {"clear": [], "weather": [], "lower": [], "upper": []})
        query.assert_called_once()
        self.assertIn("clear_power", query.call_args.args[1])

    def test_unsupported_scope_and_day_never_reach_database(self):
        with patch("forecast_preview.influx_query") as query:
            for scope, day in (("bad' OR true", 0), ("east", True), ("east", "-1"), ("east", "3")):
                with self.subTest(scope=scope, day=day), self.assertRaises(ValueError):
                    forecast_preview(CONFIG, scope, day)
            query.assert_not_called()

    def test_database_error_does_not_expose_source_credentials(self):
        secret = "http://private-token@localhost:8086/"
        with patch("forecast_preview.influx_query", side_effect=ValueError(secret)), self.assertLogs(
                "wattmorgen.forecast.preview", "WARNING") as logs:
            with self.assertRaises(ForecastPreviewUnavailable) as failure:
                forecast_preview(CONFIG, "gesamt", 0, now="2025-03-01T12:05Z")
        self.assertNotIn(secret, str(failure.exception))
        self.assertNotIn(secret, " ".join(logs.output))


if __name__ == "__main__":
    unittest.main()
