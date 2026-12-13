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


"""Exercise local nightly cutoffs, immediate jobs, delayed sources and restarts."""
from datetime import UTC, date, datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from shade_schedule import TrainingSchedule, read_training_schedule


def utc(value):
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


class ShadeScheduleTest(unittest.TestCase):
    def setUp(self):
        self.schedule = TrainingSchedule("Europe/Berlin")

    def test_initial_and_explicit_retraining_are_immediate(self):
        before_cutoff = utc("2026-12-13T00:50")
        initial = self.schedule.due(before_cutoff, needs_training=True)
        self.assertEqual((initial.kind, initial.slot, initial.force), ("initial", date(2026, 12, 12), False))
        self.schedule.finished(initial, before_cutoff, complete=False)
        self.assertIsNone(self.schedule.due(before_cutoff, needs_training=True))
        manual = self.schedule.due(before_cutoff, needs_training=True, request_id="fixture")
        self.assertEqual((manual.kind, manual.request_id, manual.force), ("manual", "fixture", True))

    def test_quiet_until_local_02_then_check_once_per_day(self):
        previous = utc("2026-12-12T01:00")
        job = self.schedule.due(previous, needs_training=False)
        self.schedule.finished(job, previous, complete=True)
        self.assertIsNone(self.schedule.due(utc("2026-12-13T00:59"), needs_training=False))
        cutoff = utc("2026-12-13T01:00")
        job = self.schedule.due(cutoff, needs_training=False)
        self.assertEqual((job.kind, job.slot), ("nightly", date(2026, 12, 13)))
        self.schedule.finished(job, cutoff, complete=True)
        self.assertIsNone(self.schedule.due(utc("2026-12-13T23:59"), needs_training=False))

    def test_cutoff_handles_short_and_long_days(self):
        previous = utc("2026-03-28T01:00")
        self.schedule.finished(self.schedule.due(previous, needs_training=False), previous, complete=True)
        self.assertIsNone(self.schedule.due(utc("2026-03-29T00:59"), needs_training=False))
        spring = utc("2026-03-29T01:00")
        job = self.schedule.due(spring, needs_training=False)
        self.assertEqual(job.slot, date(2026, 3, 29))
        self.schedule.finished(job, spring, complete=True)

        first_02 = utc("2026-10-25T00:00")
        fall = self.schedule.due(first_02, needs_training=False)
        self.assertEqual(fall.slot, date(2026, 10, 25))
        self.schedule.finished(fall, first_02, complete=True)
        self.assertIsNone(self.schedule.due(utc("2026-10-25T01:00"), needs_training=False))

    def test_waiting_and_failure_retry_after_restart(self):
        now = utc("2026-12-13T04:30")
        job = self.schedule.due(now, needs_training=False)
        state = self.schedule.finished(job, now, complete=False)
        self.assertEqual(state["last_checked"], now.isoformat())
        self.assertIsNone(state["last_complete_slot"])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "training-schedule.json"
            path.write_text(json.dumps(state), encoding="utf-8")
            schedule = TrainingSchedule("Europe/Berlin", read_training_schedule(path))
            self.assertIsNone(schedule.due(utc("2026-12-13T05:29"), needs_training=False))
            retry = schedule.due(utc("2026-12-13T05:30"), needs_training=False)
            self.assertEqual(retry, job)
            state = schedule.finished(retry, utc("2026-12-13T05:40"), complete=True,
                                      trained_at="2026-12-13T05:39:10+00:00")
            path.write_text(json.dumps(state), encoding="utf-8")
            schedule = TrainingSchedule("Europe/Berlin", read_training_schedule(path))
            self.assertIsNone(schedule.due(utc("2026-12-13T08:30"), needs_training=False))
            self.assertEqual(state["last_trained"], "2026-12-13T05:39:10+00:00")
            self.assertEqual(state["last_checked"], "2026-12-13T05:40:00+00:00")
            path.write_text("invalid", encoding="utf-8")
            self.assertEqual(read_training_schedule(path), {})

    def test_check_without_new_profile_does_not_change_train_timestamp(self):
        previous = utc("2026-12-12T01:00")
        job = self.schedule.due(previous, needs_training=False)
        self.schedule.finished(job, previous, complete=True, trained_at=previous.isoformat())
        now = utc("2026-12-13T01:00")
        job = self.schedule.due(now, needs_training=False)
        state = self.schedule.finished(job, now, complete=True)
        self.assertEqual(state["last_complete_slot"], "2026-12-13")
        self.assertEqual(state["last_trained"], previous.isoformat())

    def test_supplied_daylight_cutoff_checks_each_pv_day_once(self):
        same_day = date(2026, 12, 13)
        before_dusk = utc("2026-12-13T14:00")
        yesterday = date(2026, 12, 12)
        previous = self.schedule.due(before_dusk, needs_training=False, completed_day=yesterday)
        self.schedule.finished(previous, before_dusk, complete=True)
        self.assertIsNone(self.schedule.due(before_dusk, needs_training=False, completed_day=yesterday))

        after_dusk = utc("2026-12-13T17:00")
        job = self.schedule.due(after_dusk, needs_training=False, completed_day=same_day)
        self.assertEqual(job.slot, same_day)
        self.schedule.finished(job, after_dusk, complete=True)
        self.assertIsNone(self.schedule.due(utc("2026-12-14T05:00"), needs_training=False, completed_day=same_day))
        later = self.schedule.due(utc("2026-12-14T17:00"), needs_training=False, completed_day=date(2026, 12, 14))
        self.assertEqual(later.slot, date(2026, 12, 14))

    def test_a_job_started_before_cutoff_preserves_the_new_nightly_slot(self):
        started = utc("2026-12-13T00:55")
        active = self.schedule.due(started, needs_training=False, request_id="before-cutoff")
        after = utc("2026-12-13T01:15")
        self.schedule.finished(active, after, complete=True)
        self.assertEqual(self.schedule.due(after, needs_training=False).slot, date(2026, 12, 13))

    def test_a_changed_training_basis_resets_the_old_retry_delay(self):
        before = TrainingSchedule("Europe/Berlin", basis={"east": "past"})
        now = utc("2026-12-13T01:25")
        state = before.finished(before.due(now, needs_training=True), now, complete=False)
        after = TrainingSchedule("Europe/Berlin", state, basis={"east": "current"})
        self.assertEqual(after.due(now, needs_training=True).kind, "initial")

    def test_completed_dates_leave_queue_and_other_days_survive_a_restart(self):
        first = date(2026, 12, 12)
        next_day = date(2026, 12, 13)
        before = utc("2026-12-12T18:00")
        job = self.schedule.due(before, needs_training=False, completed_day=first)
        self.schedule.started(job, before)
        state = self.schedule.finished(job, before, complete={first: (False, 1)})
        self.assertEqual([(item["day"], item["attempts"]) for item in state["queue"]],
                         [(first.isoformat(), 1)])
        after = utc("2026-12-13T18:00")
        schedule = TrainingSchedule("Europe/Berlin", state)
        job = schedule.due(after, needs_training=False, completed_day=next_day)
        self.assertEqual(job.days, (first, next_day))
        schedule.started(job, after)
        state = schedule.finished(job, after, complete={first: (True, 4), next_day: (False, 0)})
        self.assertEqual([item["day"] for item in state["queue"]], [next_day.isoformat()])
        retry = schedule.due(after + timedelta(hours=1), needs_training=False, completed_day=next_day)
        self.assertEqual(retry.days, (next_day,))
        self.assertEqual(schedule.finished(retry, after, complete={next_day: (True, 0)})["queue"], [])

    def test_interrupted_job_keeps_deadline_and_does_not_repeat_immediately(self):
        now = utc("2026-12-13T19:00")
        day = date(2026, 12, 13)
        job = self.schedule.due(now, needs_training=True, completed_day=day, request_id="same")
        state = self.schedule.started(job, now)
        resumed = TrainingSchedule("Europe/Berlin", state)
        self.assertIsNone(resumed.due(now + timedelta(minutes=3), needs_training=True,
                                     completed_day=day, request_id="same"))
        later = now + timedelta(hours=1)
        self.assertEqual(resumed.due(later, needs_training=True, completed_day=day, request_id="same"), job)

    def test_expired_waiting_days_do_not_keep_reappearing(self):
        first = date(2026, 12, 1)
        now = utc("2026-12-01T20:00")
        self.schedule.due(now, needs_training=False, completed_day=first)
        after = utc("2026-12-13T20:00")
        with self.assertLogs(level="WARNING"):
            job = self.schedule.due(after, needs_training=False, completed_day=after.date())
        self.assertNotIn(first, job.days)
        self.assertEqual(len(job.days), 9)

    def test_old_unattempted_report_and_withdrawal_are_still_scheduled(self):
        noon = utc("2026-12-13T12:00")
        previous = utc("2026-12-02T18:00")
        slot = noon.date()
        report = {"id":"late", "updated":previous.isoformat(), "reports":{"2026-12-02":previous.isoformat()}}
        job = self.schedule.due(noon, needs_training=False, completed_day=slot, clear_report=report)
        self.assertEqual(job.report_id, "late")
        self.schedule.started(job, noon)
        finished = self.schedule.finished(job, noon, complete=True, clear_report_result=("late", False, {}))
        restart = TrainingSchedule("Europe/Berlin", finished)
        self.assertIsNone(restart.due(noon + timedelta(hours=1), needs_training=False,
                                      completed_day=slot, clear_report=report))
        self.assertEqual(restart.deferred_report, "late")
        self.assertIsNone(restart.completed_report)
        undo = {"id":"old-withdrawal", "updated":previous.isoformat(), "reports":{}}
        job = restart.due(noon, needs_training=False, completed_day=slot, clear_report=undo,
                          model_reports=report["reports"])
        self.assertEqual(job.report_id, "old-withdrawal")
        restart.started(job, noon)
        snapshot = restart.finished(job, noon, complete=True, clear_report_result=("old-withdrawal", False, {}))
        later = noon + timedelta(hours=2)
        after = TrainingSchedule("Europe/Berlin", snapshot)
        job = after.due(later, needs_training=False, completed_day=slot, clear_report=undo,
                        model_reports=report["reports"])
        self.assertEqual(job.report_id, "old-withdrawal")

    def test_partial_queue_entry_does_not_stop_scheduler(self):
        now = utc("2026-12-13T18:00")
        saved = {"last_seen_slot":"2026-12-13", "queue":[None, {"day":"2026-12-13","status":"waiting"}]}
        loaded = TrainingSchedule("Europe/Berlin", saved)
        job = loaded.due(now, needs_training=False, completed_day=now.date())
        self.assertEqual(job.days, (now.date(),))


if __name__ == "__main__":
    unittest.main()

