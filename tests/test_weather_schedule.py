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

"""Run scheduling and paid request-budget regressions."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from weather_models import MODELS
from weather_models.paid_quota import PaidQuota, QuotaLimit
from weather_schedule import Plan, RunCache, plan_for


class ScheduleTest(unittest.TestCase):
    def test_chain_and_benchmark_share_a_run_until_next_publication(self):
        cache = RunCache()
        plan = Plan(3600, 2700)
        calls = []

        def forecast():
            calls.append(True)
            return len(calls), str(len(calls))

        key = ("forecast", "ruc", 50.1, 8.7)
        self.assertEqual(cache.latest(key, "ruc", plan, forecast, now=2800), 1)
        for now in range(2850, 6300, 60):
            self.assertEqual(cache.latest(key, "ruc", plan, forecast, now=now), 1)
        self.assertEqual(cache.latest(key, "ruc", plan, forecast, now=6300), 2)
        self.assertEqual(len(calls), 2)

    def test_metadata_delays_forecast_call_and_old_payload_retries(self):
        cache = RunCache()
        plan = Plan(3600, 0, "test_model")
        signature = "first"

        def forecast():
            return signature, signature

        def latest(now):
            return cache.latest("test", "test", plan, forecast, now=now)

        with patch("weather_schedule.metadata", return_value=(3600, 4000, 3600)) as meta:
            self.assertIsNone(latest(4500))
            self.assertEqual(latest(4600), "first")
            self.assertEqual(latest(6900), "first")
            self.assertEqual(meta.call_count, 2)
            self.assertEqual(latest(7000), "first")
            self.assertEqual(meta.call_count, 3)
            meta.return_value = (7200, 7330, 3600)
            self.assertEqual(latest(7300), "first")
            self.assertEqual(cache.entry("test").pending, 7930)
            self.assertEqual(latest(7930), "first")
            self.assertEqual(cache.entry("test").pending, 8530)
            signature = "new"
            self.assertEqual(latest(8530), "new")
            self.assertEqual(meta.call_count, 6)

    def test_partial_run_can_gain_coverage_before_next_release(self):
        cache = RunCache()
        plan = Plan(3600, 0)
        self.assertEqual(cache.latest("ruc", "ruc", plan, lambda: ("partial", "hours-1", 0), now=20),
                         "partial")
        self.assertEqual(cache.entry("ruc").pending, 320)
        self.assertEqual(cache.latest("ruc", "ruc", plan, lambda: ("full", "hours-2"), now=319),
                         "partial")
        self.assertEqual(cache.latest("ruc", "ruc", plan, lambda: ("full", "hours-2"), now=320),
                         "full")
        self.assertEqual(cache.entry("ruc").pending, 3600)

    def test_error_and_provider_retry_header_preserve_cached_run(self):
        cache = RunCache()
        plan = Plan(7200, 0)
        self.assertEqual(cache.latest("paid", "paid", plan, lambda: ("old", "r1"), now=5), "old")

        def limited():
            raise QuotaLimit(12000)

        self.assertEqual(cache.latest("paid", "paid", plan, limited, now=7200), "old")
        self.assertEqual(cache.entry("paid").pending, 12000)
        self.assertEqual(cache.latest("paid", "paid", plan, lambda: ("early", "r2"), now=11999), "old")
        self.assertEqual(cache.latest("paid", "paid", plan, lambda: ("new", "r2"), now=12000), "new")

    def test_main_and_ensemble_have_independent_run_windows(self):
        ruc = MODELS["ruc"]
        self.assertNotEqual(plan_for(ruc).delay, plan_for(ruc, ruc.ensemble).delay)
        icon = MODELS["global"]
        self.assertEqual(plan_for(icon).seconds, 21600)
        self.assertEqual(plan_for(icon, icon.ensemble).seconds, 43200)
        ifs = MODELS["ifs"]
        plan = plan_for(ifs, ifs.ensemble)
        self.assertEqual(plan.next_window(6*3600), 11*3600)
        self.assertEqual(plan.next_window(11*3600), 29*3600)


class PaidQuotaTest(unittest.TestCase):
    def test_paid_grids_reserve_space_for_hourly_forecasts(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "quota.sqlite3"
            quota = PaidQuota(path)
            for hour in range(25):
                self.assertTrue(quota.reserve("fixture", 100, grid=(49, 8, 3), window=hour))
            for hour in range(24):
                now = 100 + hour * 3600
                with self.assertRaises(QuotaLimit):
                    quota.reserve("fixture", now, grid=(49, 8, 6), window=0)
                self.assertTrue(quota.reserve("fixture", now, grid=(49, 8, 1), window=hour, hourly=True))
                self.assertFalse(PaidQuota(path).reserve(
                    "fixture", now, grid=(49, 8, 1), window=hour, hourly=True))
            self.assertTrue(quota.reserve("fixture", 100 + 86400, grid=(49, 8, 6), window=1))

    def test_quota_is_atomic_shared_and_released_after_24_hours(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "quota.sqlite3"

            def reserve(_):
                try:
                    PaidQuota(path).reserve("test-credential", now=100)
                except QuotaLimit:
                    return False
                return True

            with ThreadPoolExecutor(max_workers=8) as pool:
                self.assertEqual(sum(pool.map(reserve, range(60))), 50)
            with self.assertRaises(QuotaLimit) as error:
                PaidQuota(path).reserve("test-credential", 101)
            self.assertEqual(error.exception.retry_at, 86500)
            self.assertNotIn(b"test-credential", path.read_bytes())
            quota = PaidQuota(path)
            quota.block("test-credential", until=90000)
            with self.assertRaises(QuotaLimit) as error:
                PaidQuota(path).reserve("test-credential", 87000)
            self.assertEqual(error.exception.retry_at, 90000)
            quota.reserve("test-credential", 90000)

