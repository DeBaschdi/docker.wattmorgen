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

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from clear_reports import FILENAME, change_reports, measured_preview, report_projection
from shade_schedule import TrainingJob, TrainingSchedule
import service


CONFIG = {"timezone": "Europe/Berlin", "train_from": "2024-01-01"}


class ClearReportTest(unittest.TestCase):
    def test_requires_confirmation_and_uses_local_day_and_elapsed_quarter(self):
        now = datetime(2026, 12, 12, 23, 22, tzinfo=UTC)
        with self.assertRaisesRegex(ValueError, "Bestätige"):
            change_reports({}, {"day": "today", "confirmed": "true"}, CONFIG, now)
        payload = {"day": "today", "confirmed": True}
        result = change_reports({}, payload, CONFIG, now)
        self.assertEqual(result["reports"], {"2026-12-13": "2026-12-12T23:15:00+00:00"})
        self.assertIs(change_reports(result, payload, CONFIG, now), result)
        later = change_reports(result, payload, CONFIG, now + timedelta(minutes=15))
        self.assertNotEqual(later["id"], result["id"])
        self.assertEqual(later["reports"], {"2026-12-13": "2026-12-12T23:30:00+00:00"})

    def test_yesterday_on_clock_change_and_removing_a_report(self):
        now = datetime(2026, 10, 26, 11, 5, tzinfo=UTC)
        result = change_reports({}, {"day": "yesterday", "confirmed": True}, CONFIG, now)
        self.assertEqual(result["reports"], {"2026-10-25": "2026-10-25T23:00:00+00:00"})
        undo = change_reports(result, {"remove": "2026-10-25"}, CONFIG, now)
        self.assertEqual(undo["reports"], {})
        self.assertNotEqual(undo["id"], result["id"])
        self.assertIs(change_reports(undo, {"remove": "2026-10-25"}, CONFIG, now), undo)

    def test_observed_preview_aligns_both_occurrences_of_clock_change_hour(self):
        first = datetime(2026, 10, 25, 0, 15, tzinfo=UTC)
        twice = [(int(first.timestamp()), 0), (int(first.timestamp()) + 3600, 1.25)]
        source = {"db":"solar", "measurement":"inverter", "field":"Watts", "unit":"kW",
                  "tag":"host", "tag_value":"roof"}
        config = {**CONFIG, "influx": {"url":"http://unit.test"}}
        with patch("settings.influx_query", return_value=[{"values":twice}]) as query:
            curve = measured_preview(config, source, date(2026, 10, 25), "2026-10-25T02:00:00+00:00")
        self.assertEqual(len(curve), 1500)
        self.assertEqual(curve[135], 0)
        self.assertEqual(curve[195], 1250)
        self.assertIsNone(curve[136])
        self.assertIsNone(curve[1460])
        self.assertIn("time < 1792893600s", query.call_args.args[1])
        self.assertIn('"host" = \'roof\'', query.call_args.args[1])

    def test_report_revision_uses_cached_training_and_retries_current_version(self):
        now = datetime(2026, 12, 13, 14, tzinfo=UTC)
        day = date(2026, 12, 12)
        report = {"id":"confirmed", "updated":now.isoformat()}
        schedule = TrainingSchedule("Europe/Berlin")
        options = {"needs_training":False, "completed_day":day, "clear_report":report}
        job = schedule.due(now, **options)
        self.assertEqual(job.kind, "clear_report")
        self.assertFalse(job.force)
        snapshot = schedule.started(job, now)
        resumed = TrainingSchedule("Europe/Berlin", snapshot)
        self.assertIsNone(resumed.due(now + timedelta(minutes=5), **options))
        later = now + timedelta(hours=1)
        retry = resumed.due(later, **options)
        self.assertEqual(retry.report_id, job.report_id)
        finished = resumed.finished(retry, later, complete={day: (True, 16)},
                                    clear_report_result=("confirmed", True, {"2026-12-12":16}))
        self.assertEqual(finished["completed_report"], "confirmed")
        self.assertEqual(finished["report_counts"], {"2026-12-12":16})
        self.assertIsNone(resumed.due(later, **options))
        self.assertEqual(resumed.due(later, **{**options, "clear_report":{**report,"id":"undone"}}).report_id, "undone")

    def test_projection_reads_only_reported_day_and_leaves_clipping_and_future_untouched(self):
        source = {"id":"south", "db":"solar", "measurement":"inverter", "field":"Watts", "unit":"W",
                  "geometry":{"kwp":5., "tilt":40, "azimuth":180}, "inverter_limit_w":3000,
                  "ac_measurement":"feed", "ac_field":"ac"}
        config = {**CONFIG, "latitude":52.5, "longitude":13.4, "elevation_m":36,
                  "influx":{"url":"http://unit.test"}, "strings":[source]}
        start = int(datetime(2026, 6, 15, 10, tzinfo=UTC).timestamp())
        through = "2026-06-15T11:00:00+00:00"
        baseline = [["12:00", 600., 600., 100., 0.]] * 1440
        minutes = {"values":[[start + 60 * i, 1200.] for i in range(60)]}
        quarters = {"values":[[start, 1000.], [start + 900, 2999.],
                              [start + 1800, 1000.], [start + 2700, 1000.]]}
        with (patch("shade_profile.preview", return_value=baseline),
              patch("settings.influx_query", side_effect=[[minutes], [quarters]]) as query):
            output = report_projection(config, source, {}, date(2026, 6, 15), through)
        self.assertEqual(output["quarters"], 3)
        self.assertGreater(output["curve"][728][2], 700)
        self.assertEqual(output["curve"][741][2], 600)
        self.assertEqual(output["measured"][741], 1200)
        self.assertEqual(output["curve"][787][2], 600)
        self.assertIsNone(output["measured"][787])
        for call in query.call_args_list:
            self.assertIn(f"time < {start + 3600}s", call.args[1])

    def test_worker_preserves_active_profile_if_report_changed_before_publication(self):
        days = {"2026-03-07":"2026-03-07T23:00:00+00:00"}
        added = {"id":"added", "reports":days}
        withdrawn = {"id":"withdrawn", "reports":{}}
        day = date(2026, 3, 7)
        with TemporaryDirectory() as work:
            directory = Path(work)
            path = directory / "profile.json"
            original = b'{"published":"previous","strings":{}}'
            path.write_bytes(original)
            service.atomic_json(directory / FILENAME, added)

            def fit_before_withdrawal(force, *, publish, **options):
                service.atomic_json(directory / FILENAME, withdrawn)
                self.assertFalse(publish({"published":"stale-add","strings":{},"clear_reports":days}))
                return {"published":"previous","strings":{}}

            def fit_after_withdrawal(force, *, publish, **options):
                current = {"published":"withdrew","strings":{},"clear_reports":{}}
                self.assertTrue(publish(current))
                return current

            with (patch.object(service, "PROFILE", path),
                  patch.object(service, "clear_report_directory", return_value=directory)):
                with patch.object(service, "train", side_effect=fit_before_withdrawal):
                    result = service.run_training(TrainingJob("clear_report", day, report_id="added"), None, added)
                self.assertEqual(result, (None, {}, None))
                self.assertEqual(path.read_bytes(), original)
                with patch.object(service, "train", side_effect=fit_after_withdrawal):
                    result, _, check = service.run_training(
                        TrainingJob("clear_report", day, report_id="withdrawn"), None, withdrawn)
                self.assertEqual(result["published"], "withdrew")
                self.assertEqual(check, ("withdrawn", True, {}))


if __name__ == "__main__":
    unittest.main()

