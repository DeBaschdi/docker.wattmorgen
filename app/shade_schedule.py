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
        self.active_job = None
        self.last_seen_slot = _day(saved.get("last_seen_slot")) or self.last_complete_slot
        self.checks = {}
        for item in saved.get("queue", ()):
            if (isinstance(item, dict) and item.get("status") == "waiting"
                    and (day := _day(item.get("day"))) is not None):
                self.checks[day] = item.copy()

    def due(self, now, *, needs_training, request_id=None, completed_day=None):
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
        for day in job.days:
            state = self.checks.setdefault(day, {"day": day.isoformat(), "status": "waiting", "attempts": 0,
                                                 "windows": None})
            state.update(attempts=state["attempts"] + 1, retry_at=self.next_retry.isoformat())
        return self.snapshot()

    def finished(self, job, now, *, complete, trained_at=None):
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
            "queue": [self.checks[day].copy() for day in sorted(self.checks, reverse=True)],
        }

