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


"""Check time bounds, measurement filters and weighting of confirmed site weather."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

import pv_model
from test_solar_training_windows import ClearSky


class ClearReportFitTest(unittest.TestCase):
    def setUp(self):
        self.spec = {"id": "a", "name": "Roof A", "db": "pv", "inverter_limit_w": 3000,
                     "geometry": {"kwp": 5., "tilt": 55, "azimuth": 90}}
        self.config = {"train_from": "2021-01-01", "timezone": "Europe/Berlin", "strings": [self.spec]}
        self.position = ClearSky()
        changes = patch.multiple(pv_model, STRINGS=[self.spec], STRING_IDS=["a"], MEASURED=[self.spec],
                                 POSITION=self.position, CFG=self.config, TZ=self.config["timezone"])
        changes.start()
        self.addCleanup(changes.stop)

    def test_only_elapsed_full_quarters_of_the_local_date_are_reported(self):
        extra_future = {"2026-03-29": "2026-03-29T22:00:00+00:00"}
        now = pd.Timestamp("2026-03-29T16:07Z")
        spans = pv_model.clear_report_spans(extra_future, now)
        self.assertEqual(spans, {"2026-03-29": (pd.Timestamp("2026-03-28T23:00Z"),
                                               pd.Timestamp("2026-03-29T16:00Z"))})
        centers = pd.date_range("2026-03-29T15:22:30Z", periods=5, freq="15min")
        rows = pd.DataFrame({"a": 900., "count_a": 15, "ac_a": 1100.}, index=centers)
        history = pv_model.inspect_history(rows, [self.spec], "Europe/Berlin")
        accepted = pv_model.reported_training_selection(rows, history, spans)
        self.assertEqual(list(accepted.index), list(centers[:3]))
        self.assertTrue(accepted.a.all())

    def test_report_does_not_override_clipping_bad_power_snow_or_missing_counts(self):
        start = pd.Timestamp("2026-03-29T12:00Z")
        centers = pd.date_range(start + pv_model.HALF_QUARTER, periods=8, freq="15min")
        weather = pd.DataFrame({"snow": [0., .05]}, index=pd.date_range(start, periods=2, freq="h"))
        rows = pd.DataFrame({"a": 900., "count_a": 15, "ac_a": 1100.}, index=centers)
        rows.loc[centers[0], "ac_a"] = 3000.
        rows.loc[centers[1], "count_a"] = 5
        rows.loc[centers[2], "a"] = 10000.
        spans = {"2026-03-29": (start, start + pd.Timedelta(hours=2))}
        history = pv_model.inspect_history(rows, [self.spec], "Europe/Berlin")
        accepted = pv_model.reported_training_selection(rows, history, spans, thermal=weather)
        self.assertEqual(list(accepted.index[accepted.a]), [centers[3]])
        with patch.object(pv_model, "POSITION", ClearSky(elevation=5)):
            terrain = pv_model.reported_training_selection(rows, history, spans)
            self.assertFalse(terrain.a.any())

    def test_calendar_representative_weights_the_reported_median_without_duplicate_rows(self):
        slots = range(500, 741)
        ordinary = pd.DataFrame({"calendar_day": 42, "minute": slots, "watts": 1000., "reported": False})
        reported = ordinary.assign(watts=550., reported=True)
        records = pd.concat([ordinary, ordinary, ordinary, reported], ignore_index=True)
        candidates = ordinary.assign(watts=1100.)
        ordinary_matrix, *_ = pv_model.day_grid(records.assign(reported=False), candidates)
        weighted_matrix, *_ = pv_model.day_grid(records, candidates)
        self.assertEqual(weighted_matrix[42, 600], 662)
        self.assertGreater(ordinary_matrix[42, 600], 900)
        self.assertEqual(len(records), 4 * len(slots))

    def test_newest_clear_report_replaces_old_watts_and_thermal_confidence_only_where_measured(self):
        baseline = pd.DataFrame({"calendar_day": 42, "minute": range(500, 741),
                                 "watts": 1000., "reported": False,
                                 "date": pd.Timestamp("2024-02-12"), "report_certainty": 1.})
        older = baseline.assign(watts=900., date=pd.Timestamp("2025-02-12"), reported=True)
        newer = baseline.loc[baseline.minute.between(570, 610)].assign(
            watts=600., date=pd.Timestamp("2026-02-12"), report_certainty=.8, reported=True)
        trained, *_ = pv_model.day_grid(pd.concat([newer, baseline, older], ignore_index=True))
        self.assertEqual(trained[42, 600], 760)
        self.assertEqual(trained[42, 620], 925)
        after_removal, *_ = pv_model.day_grid(pd.concat([baseline, older], ignore_index=True))
        self.assertEqual(after_removal[42, 600], 925)

    def test_large_calendar_gaps_do_not_spread_a_report_across_the_season(self):
        baseline = pd.DataFrame([
            (day, slot, 800., False) for day in (20, 200) for slot in range(500, 741)
        ], columns=["calendar_day", "minute", "watts", "reported"])
        report = baseline.loc[baseline.calendar_day.eq(20)].assign(calendar_day=100, watts=400., reported=True)
        fit, *_ = pv_model.day_grid(pd.concat([baseline, report]))
        self.assertEqual(fit[100, 600], 500)
        self.assertGreater(fit[103, 600], 500)
        self.assertEqual(fit[107, 600], 800)
        self.assertEqual(fit[70, 600], 800)

    def test_report_tapers_to_the_nearest_independent_observation(self):
        baseline = pd.DataFrame([
            (day, slot, 800., False) for day in (20, 102, 200) for slot in range(500, 741)
        ], columns=["calendar_day", "minute", "watts", "reported"])
        report = baseline.loc[baseline.calendar_day.eq(20)].assign(calendar_day=100, watts=400., reported=True)
        fit, *_ = pv_model.day_grid(pd.concat([baseline, report]))
        self.assertEqual(fit[100, 600], 500)
        self.assertEqual(fit[101, 600], 650)
        self.assertEqual(fit[102, 600], 800)
        self.assertEqual(fit[103, 600], 800)

    def test_build_counts_only_stable_real_report_minutes(self):
        baseline = pd.date_range("2025-03-29T08:00Z", periods=600, freq="min")
        confirmed = pd.date_range("2026-03-29T08:00Z", periods=600, freq="min")
        times = baseline.append(confirmed)
        centers = times.floor("15min").unique() + pv_model.HALF_QUARTER
        minutes = pd.DataFrame({"a": 1000.}, index=times)
        minutes.loc[confirmed, "a"] = 550.
        minutes.loc[confirmed[75:90], "a"] = 4000.
        quarter = pd.DataFrame({"a": 550.}, index=centers)
        eligible = pd.DataFrame({"a": centers.year == 2025}, index=centers)
        manual = pd.DataFrame({"a": centers.year == 2026}, index=centers)
        manual.loc[confirmed[75] + pv_model.HALF_QUARTER, "a"] = False

        with (TemporaryDirectory() as work, patch.object(pv_model, "STATE", Path(work)),
              patch.object(pv_model, "solar_minutes", side_effect=lambda sun: sun.index.hour * 60 + sun.index.minute)):
            learned = pv_model.build_profile(quarter, eligible, iter([minutes]), reported=manual)
        scope = learned["strings"]["a"]
        row = pv_model.calendar_days(confirmed[:1])[0]
        self.assertEqual(scope["tiles"]["power_w"][row][600], 764)
        self.assertEqual(scope["clear_report_days"], ["2026-03-29"])
        self.assertEqual(learned["clear_report_quarters"], {"2026-03-29": 39})
        self.assertLess(scope["training_minutes"], 1200)

    def test_report_fetches_real_pv_quarters_newer_than_weather_archive_and_tracks_gaps(self):
        cutoff = pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta(days=1) + pd.Timedelta(hours=15)
        start = cutoff - pd.Timedelta(hours=3)
        day = start.tz_convert(self.config["timezone"]).date().isoformat()
        request = {day: cutoff.isoformat()}
        quarter_starts = pd.date_range(start, cutoff, freq="15min", inclusive="left")
        live = pd.DataFrame({"a": 900., "count_a": 15, "ac_a": 1100.}, index=quarter_starts[:-1])
        met = pd.DataFrame(columns=["ghi", "dhi", "dni", "temp", "wind", "snow", "cloud_cover"],
                           index=pd.DatetimeIndex([], tz="UTC"))
        seen = {}

        def fit(quarter, eligible, months, candidates, **kwargs):
            self.assertEqual(list(quarter.index), list(live.index + pv_model.HALF_QUARTER))
            self.assertEqual(kwargs["reported"].a.sum(), len(live))
            self.assertFalse(eligible.a.any())
            return {"strings": {"a": {"tiles": {"power_w": [[12]]}}}}

        with (TemporaryDirectory() as work, patch.object(pv_model, "STATE", Path(work)),
              patch.object(pv_model, "PROFILE", Path(work) / "profile.json"),
              patch.object(pv_model, "load_reports", return_value=request),
              patch.object(pv_model, "training_inputs", return_value=(live.iloc[:0], met)),
              patch.object(pv_model, "actual", return_value=live) as actual,
              patch.object(pv_model, "recent_training_weather", side_effect=OSError("offline")),
              patch.object(pv_model, "minute_measurements", return_value=iter(())),
              patch.object(pv_model, "build_profile", side_effect=fit)):
            result = pv_model.train(day=(start - pd.Timedelta(days=1), start), reports=request, report_outcome=seen.update)
            self.assertEqual(seen, {day: (False, len(live))})
            self.assertEqual(result["clear_reports"], request)
            self.assertEqual(actual.call_args.args[1], cutoff)

    def test_concurrent_withdrawal_prevents_saving_the_old_fit(self):
        cutoff = pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta(days=1) + pd.Timedelta(hours=15)
        day = cutoff.tz_convert(self.config["timezone"]).date().isoformat()
        request = {day: cutoff.isoformat()}
        start = cutoff - pd.Timedelta(hours=1)
        quarters = pd.date_range(start + pv_model.HALF_QUARTER, cutoff, freq="15min", inclusive="left")
        rows = pd.DataFrame({"a": 900., "count_a": 15, "ac_a": 1100.}, index=quarters)
        blank = pd.DataFrame(False, index=quarters, columns=["a"])
        history = pv_model.inspect_history(rows, [self.spec], "Europe/Berlin")

        with TemporaryDirectory() as work:
            profile = Path(work) / "profile.json"
            with (patch.object(pv_model, "STATE", Path(work)), patch.object(pv_model, "PROFILE", profile),
                  patch.object(pv_model, "load_reports", return_value={}),
                  patch.object(pv_model, "training_inputs", return_value=(rows, None)),
                  patch.object(pv_model, "training_selection", return_value=(rows, history, blank, blank, blank, None)),
                  patch.object(pv_model, "minute_measurements", return_value=iter(())),
                  patch.object(pv_model, "build_profile", return_value={"strings": {"a": {"tiles": {"power_w": [[12]]}}}})):
                result = pv_model.train(day=(start, cutoff), reports=request)
            self.assertFalse(profile.exists())
            self.assertFalse(result["strings"])


if __name__ == "__main__":
    unittest.main()
