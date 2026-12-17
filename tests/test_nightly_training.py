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

"""Exercise late radiation delivery from PV quarters to the persisted profile."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

import pv_model
import service
from shade_schedule import TrainingSchedule
from shade_settings import PROFILE_VERSION_FIELDS
from solar_training_windows import sunny_intervals
from test_solar_training_windows import ClearSky


class NightlyTrainingTest(unittest.TestCase):
    def setUp(self):
        day = pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta(days=1)
        self.first = day + pd.Timedelta(hours=12)
        self.stop = self.first + pd.Timedelta(hours=3)
        quarters = pd.date_range(self.first, self.stop, freq="15min", inclusive="left")
        self.rows = pd.DataFrame({"a": 800., "count_a": 15}, index=quarters)
        weather_index = pd.date_range(self.first + pd.Timedelta(minutes=2.5), self.stop,
                                      freq="5min", inclusive="left")
        self.weather = pd.DataFrame({"ghi": 200., "dhi": 160., "temp": float("nan"),
                                     "wind": float("nan"), "duration": 5, "source": "site"},
                                    index=weather_index)
        self.weather.loc[weather_index[12:22], ["ghi", "dhi"]] = (550., 80.)
        self.weather.loc[weather_index[30], ["ghi", "dhi"]] = (610., 40.)
        hours = pd.date_range(self.first.floor("h"), self.stop, freq="h")
        self.thermal = pd.DataFrame({"temp": 12., "wind": 2., "snow": 0.}, index=hours)
        self.spec = {"id": "a", "name": "Roof A", "db": "pv",
                     "geometry": {"kwp": 5., "tilt": 55, "azimuth": 90}}
        self.config = {"train_from": (day - pd.Timedelta(days=30)).date().isoformat(),
                       "timezone": "UTC", "training_station": {"provider": "satellite"},
                       "strings": [self.spec]}
        self.empty_weather = pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"),
                                          columns=["ghi", "dhi", "dni", "temp", "wind", "snow", "cloud_cover"])
        position = ClearSky()
        patcher = patch.multiple(pv_model, STRINGS=[self.spec], STRING_IDS=["a"], MEASURED=[self.spec],
                                 POSITION=position, CFG=self.config, TZ="UTC")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.position = position

    def test_only_complete_stable_sun_enters_recent_training(self):
        rows = self.rows.set_axis(self.rows.index + pv_model.HALF_QUARTER)
        quality = pv_model.inspect_history(rows, [self.spec], "UTC")
        windows = sunny_intervals(self.weather, self.position)
        accepted = pv_model.recent_training_selection(rows, quality, self.weather, self.thermal, windows)
        self.assertEqual(list(accepted.index[accepted.a]), list(rows.index[5:7]))
        self.assertFalse(accepted.loc[rows.index[10], "a"])

        for thermal in (self.thermal.assign(snow=.02), self.thermal.assign(snow=float("nan")),
                        self.thermal.assign(temp=float("nan")), self.thermal.assign(wind=float("nan"))):
            flags = pv_model.recent_training_selection(rows, quality, self.weather, thermal, windows)
            self.assertFalse(flags.a.any())

    def test_cloudy_weather_requires_data_to_mark_a_day_checked(self):
        rows = self.rows.set_axis(self.rows.index + pv_model.HALF_QUARTER)
        clouds = self.weather.assign(ghi=170., dhi=155.)
        self.assertTrue(pv_model.recent_day_ready(self.first, self.stop, rows, clouds))
        self.assertFalse(pv_model.recent_day_ready(self.first, self.stop, rows, clouds.iloc[:-4]))
        self.assertFalse(pv_model.recent_day_ready(self.first, self.stop, rows, clouds.drop(clouds.index[6])))
        self.assertFalse(pv_model.recent_day_ready(self.first, self.stop, rows.iloc[:-1], clouds))
        self.assertTrue(sunny_intervals(clouds, self.position).empty)

    def test_low_sun_uses_observations_and_waits_for_missing_late_readings(self):
        position = ClearSky(elevation=7)
        rows = self.rows.set_axis(self.rows.index + pv_model.HALF_QUARTER)
        weather = self.weather.assign(ghi=92., dhi=22.)
        history = pv_model.inspect_history(rows, [self.spec], "UTC")
        windows = sunny_intervals(weather, position)
        with patch.object(pv_model, "POSITION", position):
            flags = pv_model.recent_training_selection(rows, history, weather, self.thermal, windows)
            self.assertTrue(flags.a.iloc[1:-1].all())
            self.assertFalse(flags.a.iloc[0])
            self.assertFalse(flags.a.iloc[-1])
            self.assertTrue(pv_model.recent_day_ready(self.first, self.stop, rows, weather))
            self.assertFalse(pv_model.recent_day_ready(self.first, self.stop, rows, weather.iloc[:-1]))
            span = {self.first.date(): (self.first, self.stop)}
            reported = pv_model.reported_training_selection(rows, history, span, measured_sun=windows)
            pd.testing.assert_frame_equal(reported, flags)

    def test_later_arriving_valid_window_applies_once_then_leaves_queue(self):
        day = self.first.date()
        when = self.stop + pd.Timedelta(hours=2)
        schedule = TrainingSchedule("UTC")
        outcome = {}

        def fit(quarter, selected, months, candidates, **kwargs):
            self.assertGreater(selected.a.sum(), 0)
            self.assertTrue(selected.equals(candidates))
            self.assertTrue(kwargs["weather_hourly"].ghi.isna().all())
            self.assertEqual(quarter.index[0], self.first + pv_model.HALF_QUARTER)
            publish = {"published": when.isoformat(), **PROFILE_VERSION_FIELDS,
                       "eligible_end": pv_model.eligible_end(selected),
                       "candidate_end": pv_model.eligible_end(candidates)}
            return {**publish, "strings": {"a": {"tiles": {"power_w": [[12]]}}}}

        with TemporaryDirectory() as work:
            folder = Path(work)
            with (patch.object(pv_model, "STATE", folder), patch.object(pv_model, "PROFILE", folder / "test.json"),
                  patch.object(pv_model, "training_inputs", return_value=(self.rows.iloc[:0], self.empty_weather)),
                  patch.object(pv_model, "actual", return_value=self.rows.copy()),
                  patch.object(pv_model, "minute_measurements", return_value=iter(())),
                  patch.object(pv_model.station_weather, "observations", return_value=self.weather),
                  patch.object(pv_model, "recent_training_weather", return_value=self.thermal),
                  patch.object(pv_model, "build_profile", side_effect=fit) as build):
                job = schedule.due(when, needs_training=True, completed_day=day)
                result = pv_model.train(day=(self.first, self.stop), checks=((self.first, self.stop),),
                                        report=outcome.update)
                self.assertEqual(outcome, {day: (True, 2)})
                self.assertEqual(pv_model.stored_profile()["published"], result["published"])
                state = schedule.finished(job, when, complete=outcome, trained_at=result["published"])
                self.assertEqual(state["queue"], [])
                self.assertIsNone(schedule.due(when + pd.Timedelta(hours=1),
                                               needs_training=False, completed_day=day))
                # Simulate another service start or a queue for an older date.
                # No new accepted windows means no replacement profile.
                pv_model.actual.return_value = self.rows.copy()
                result2 = pv_model.train(day=(self.first, self.stop), checks=((self.first, self.stop),),
                                         report=outcome.update)
                self.assertEqual(result2, result)
                build.assert_called_once()

    def test_late_earlier_window_detectable_with_identical_end_timestamp(self):
        times = self.rows.index + pv_model.HALF_QUARTER
        flags = pd.DataFrame({"a": False}, index=times)
        flags.loc[times[6], "a"] = True
        old = pv_model.recent_window_keys(flags, flags, self.first)
        old_end = pv_model.eligible_end(flags)
        flags.loc[times[5], "a"] = True
        current = pv_model.recent_window_keys(flags, flags, self.first)
        self.assertEqual(pv_model.eligible_end(flags), old_end)
        self.assertTrue(pv_model.has_new_windows(current, old))
        self.assertFalse(pv_model.has_new_windows(old, current))

    def test_site_cutoff_is_after_sunset_on_the_same_calendar_day(self):
        with patch.object(service, "TZ", "Europe/Berlin"):
            service.training_day_span.cache_clear()
            self.addCleanup(service.training_day_span.cache_clear)
            earlier = pd.Timestamp("2026-12-13T14:00Z")
            later = pd.Timestamp("2026-12-13T20:00Z")
            day, _ = service.finished_day(earlier)
            self.assertEqual(day.isoformat(), "2026-12-12")
            day, (first, stop) = service.finished_day(later)
            self.assertEqual(day.isoformat(), "2026-12-13")
            self.assertEqual(first, pd.Timestamp("2026-12-12T23:00Z"))
            self.assertLess(stop, later)


if __name__ == "__main__":
    unittest.main()

