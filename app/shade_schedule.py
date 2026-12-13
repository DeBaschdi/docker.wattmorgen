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


"""Schedule shade training against completed local days."""
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
import json
import logging
from zoneinfo import ZoneInfo

NIGHTLY_HOUR = 2
RETRY_DELAY = timedelta(hours=1)
RETRY_DAYS = 9


@dataclass(frozen=True)
class TrainingJob:
    kind: str
    slot: date
    request_id: str | None = None
    days: tuple[date, ...] = ()
    report_id: str | None = None

    @property
    def force(self):
        return self.kind == "manual"


def read_training_schedule(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _day(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _instant(value):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else None


class TrainingSchedule:
    def __init__(self, timezone, saved=None, *, basis=None):
        self.zone = ZoneInfo(timezone)
        self.basis = basis
        saved = saved or {}
        if saved.get("basis") != basis:
            saved = {}
        self.last_complete_slot = _day(saved.get("last_complete_slot"))
        self.last_checked = _instant(saved.get("last_checked"))
        self.last_trained = _instant(saved.get("last_trained"))
        self.next_retry = _instant(saved.get("next_retry"))
        self.started_request = saved.get("started_request")
        self.started_report = saved.get("started_report")
        self.report_retry = _instant(saved.get("report_retry"))
        self.checked_report = saved.get("checked_report")
        self.deferred_report = saved.get("deferred_report")
        self.completed_report = saved.get("completed_report")
        counts = saved.get("report_counts")
        self.report_counts = counts if isinstance(counts, dict) else {}
        self.active_job = None
        self.last_seen_slot = _day(saved.get("last_seen_slot")) or self.last_complete_slot
        self.checks = {}
        queue = saved.get("queue")
        for item in queue if isinstance(queue, list) else ():
            if (isinstance(item, dict) and item.get("status") == "waiting"
                    and (day := _day(item.get("day"))) is not None):
                attempts = item.get("attempts")
                retry = _instant(item.get("retry_at"))
                windows = item.get("windows")
                self.checks[day] = {"day": day.isoformat(), "status": "waiting",
                                    "attempts": max(0, attempts) if type(attempts) is int else 0,
                                    "retry_at": retry.isoformat() if retry else None,
                                    "windows": windows if type(windows) is int and windows >= 0 else None}

    def due(self, now, *, needs_training, request_id=None, completed_day=None, clear_report=None, model_reports=None):
        """Describe a job for the given closed daylight day or the nightly cutoff."""
        slot = completed_day
        if slot is None:
            local = now.astimezone(self.zone)
            slot = local.date()
            if local.hour < NIGHTLY_HOUR:
                slot -= timedelta(days=1)
        oldest = slot - timedelta(days=RETRY_DAYS - 1)
        first = max(oldest, self.last_seen_slot + timedelta(days=1)) if self.last_seen_slot else slot
        for offset in range((slot - first).days + 1):
            day = first + timedelta(days=offset)
            self.checks[day] = {"day": day.isoformat(), "status": "waiting", "attempts": 0,
                                "retry_at": None, "windows": None}
        self.last_seen_slot = max(slot, self.last_seen_slot or slot)
        for day in list(self.checks):
            if day < oldest:
                logging.warning("Trainingsprüfung vom %s aus der Warteschlange entfernt · Messdaten blieben unvollständig", day)
                del self.checks[day]
        waiting = tuple(day for day, state in sorted(self.checks.items())
                        if day <= slot and (request_id or (_instant(state["retry_at"]) or now) <= now))
        if request_id:
            if request_id == self.started_request and self.next_retry is not None and now < self.next_retry:
                return None
            return TrainingJob("manual", slot, request_id, waiting)
        wanted = (clear_report or {}).get("reports", {})
        undo = any(wanted.get(day, "") < through for day, through in (model_reports or {}).items())
        if (clear_report and (revision := clear_report.get("id"))
                and (revision != self.completed_report or undo)):
            updated = _instant(clear_report.get("updated"))
            can_retry = revision != self.started_report or self.report_retry is None or now >= self.report_retry
            if can_retry and (revision != self.deferred_report or undo):
                if (not undo and revision == self.checked_report and updated is not None
                        and now - updated >= timedelta(days=RETRY_DAYS)):
                    logging.warning("Schönwettermeldung bleibt gespeichert · erneute Prüfung im regulären Training")
                    self.deferred_report = revision
                else:
                    return TrainingJob("clear_report", slot, days=waiting, report_id=revision)
        if needs_training and (self.next_retry is None or now >= self.next_retry):
            return TrainingJob("initial", slot, days=waiting)
        if waiting:
            return TrainingJob("nightly", slot, days=waiting)
        return None

    def started(self, job, now):
        self.active_job = job
        self.next_retry = now.astimezone(UTC) + RETRY_DELAY
        if job.request_id:
            self.started_request = job.request_id
        if job.report_id:
            if self.started_report != job.report_id:
                self.report_counts = {}
            self.started_report = job.report_id
            self.report_retry = self.next_retry
        for day in job.days:
            state = self.checks.setdefault(day, {"day": day.isoformat(), "status": "waiting", "attempts": 0,
                                                 "windows": None})
            state.update(attempts=state["attempts"] + 1, retry_at=self.next_retry.isoformat())
        return self.snapshot()

    def finished(self, job, now, *, complete, trained_at=None, clear_report_result=None):
        """Record a completed check while retaining the last actual profile update."""
        if self.active_job != job:
            self.started(job, now)
        self.active_job = None
        self.started_request = None
        self.last_checked = now.astimezone(UTC)
        trained = _instant(trained_at)
        if trained is not None:
            self.last_trained = trained
        retry = self.last_checked + RETRY_DELAY
        if job.report_id:
            self.report_retry = retry
        if clear_report_result is not None:
            revision, ready, counts = clear_report_result
            self.checked_report = revision
            if self.started_report == revision or ready:
                self.report_counts = counts
            if ready:
                self.started_report = revision
                self.completed_report = revision
                self.report_retry = None
                if self.deferred_report == revision:
                    self.deferred_report = None
        if isinstance(complete, bool):
            complete = {day: (complete, None) for day in job.days or (job.slot,)}
        for day, (ready, windows) in complete.items():
            if ready:
                self.checks.pop(day, None)
                self.last_complete_slot = max(day, self.last_complete_slot or day)
            else:
                state = self.checks.setdefault(day, {"day": day.isoformat(), "attempts": 0})
                state.update(status="waiting", retry_at=retry.isoformat(), windows=windows)
        self.next_retry = retry if job.kind == "initial" or any(not ready for ready, _ in complete.values()) else None
        return self.snapshot()

    def snapshot(self):
        return {
            "basis": self.basis,
            "last_seen_slot": self.last_seen_slot.isoformat() if self.last_seen_slot else None,
            "last_complete_slot": self.last_complete_slot.isoformat() if self.last_complete_slot else None,
            "last_checked": self.last_checked.isoformat() if self.last_checked else None,
            "last_trained": self.last_trained.isoformat() if self.last_trained else None,
            "next_retry": self.next_retry.isoformat() if self.next_retry else None,
            "started_request": self.started_request,
            "started_report": self.started_report,
            "report_retry": self.report_retry.isoformat() if self.report_retry else None,
            "checked_report": self.checked_report,
            "deferred_report": self.deferred_report,
            "completed_report": self.completed_report,
            "report_counts": self.report_counts,
            "queue": [self.checks[day].copy() for day in sorted(self.checks, reverse=True)],
        }

