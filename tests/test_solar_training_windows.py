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


"""Exercise solar training evidence without a live weather service."""
import unittest
from unittest.mock import patch

import pandas as pd

import pv_model
from solar_training_windows import covered_spans, direct_exposure, sunny_intervals


EAST = {"tilt": 55, "azimuth": 90}
WEST = {"tilt": 55, "azimuth": 270}


class ClearSky:
    """Hold geometry still to expose the time alignment and eligibility rules."""

    def __init__(self, *, elevation=40, azimuth=90):
        self.elevation = elevation
        self.azimuth = azimuth

    def get_solarposition(self, index):
        return pd.DataFrame({"elevation": self.elevation, "apparent_zenith": 90-self.elevation,
                             "azimuth": self.azimuth}, index=index)

    def get_clearsky(self, index, solar_position=None):
        return pd.DataFrame({"ghi": 600., "dni": 800., "dhi": 85.77}, index=index)


def select_readings(rows, position, plans, observations=None, reference=1000., archive=None):
    # Exercise the production selection with a fixed historical reference so
    # a measurement cannot corroborate the same fixture through the PV envelope.
    specs = [{"id": name, "geometry": {**roof, "kwp": 5.}} for name, roof in plans.items()]
    history = pd.DataFrame(reference, index=rows.index, columns=list(plans))
    with (patch.multiple(pv_model, STRINGS=specs, MEASURED=specs, STRING_IDS=list(plans),
                         POSITION=position, CFG={}, TZ="UTC"),
          patch.object(pv_model, "local_reference", return_value=history)):
        return pv_model.training_selection(rows, archive, observations)


class SunnyWindowTest(unittest.TestCase):
    def setUp(self):
        self.position = ClearSky()
        self.morning = pd.date_range("2026-05-19T07:05Z", periods=30, freq="10min")
        self.roofs = {"east": EAST, "west": WEST}

    def weather(self):
        # A single bright sample among clouds, followed by 70 minutes of stable sun.
        data = pd.DataFrame({"ghi": 190., "dhi": 155., "duration": 10, "source": "site"}, index=self.morning)
        data.loc[self.morning[11:18], ["ghi", "dhi"]] = (550., 80.)
        data.loc[self.morning[3], ["ghi", "dhi"]] = (560., 60.)
        return data

    def test_selects_sunny_part_without_requiring_a_clear_day(self):
        weather = self.weather()
        expected = self.morning[12:17]
        trusted = sunny_intervals(weather, self.position)
        pd.testing.assert_index_equal(trusted.index, expected)

        sun = self.position.get_solarposition(self.morning)
        exposure = direct_exposure(sun, self.position, self.roofs, trusted, span=pd.Timedelta(minutes=15))
        self.assertEqual(list(exposure.index[exposure.east]), list(self.morning[13:16]))
        self.assertFalse(exposure.west.any())

    def test_rejects_partly_covered_windows_even_when_center_is_sunny(self):
        trusted = sunny_intervals(self.weather(), self.position)
        trusted = trusted.drop(self.morning[14])
        sample = pd.DatetimeIndex([self.morning[13] + pd.Timedelta(minutes=3)])
        sun = self.position.get_solarposition(sample)
        single = direct_exposure(sun, self.position, self.roofs, trusted)
        whole = direct_exposure(sun, self.position, self.roofs, trusted, span=pd.Timedelta(minutes=15))
        self.assertTrue(single.east.iloc[0])
        self.assertFalse(whole.east.iloc[0])

    def test_filters_source_boundaries_coarse_intervals_and_gaps(self):
        weather = self.weather()
        weather.loc[self.morning[14]:, "source"] = "fallback"
        self.assertEqual(list(sunny_intervals(weather, self.position).index),
                         [self.morning[12], self.morning[15], self.morning[16]])
        coarse_index = pd.date_range("2026-05-20T07:15Z", periods=8, freq="30min")
        coarse = pd.DataFrame({"ghi": 550., "dhi": 80., "duration": 30}, index=coarse_index)
        self.assertTrue(sunny_intervals(coarse, self.position).empty)
        gaps = self.weather().drop(self.morning[14])
        self.assertEqual(list(sunny_intervals(gaps, self.position).index),
                         [self.morning[12], self.morning[16]])

    def test_accepts_station_only_with_consecutive_matching_fine_intervals(self):
        weather = self.weather().drop(columns=["source", "duration"])
        trusted = sunny_intervals(weather, self.position)
        self.assertTrue(trusted.duration.eq(10).all())
        self.assertEqual(len(trusted), 5)
        invalid = weather.assign(dhi=weather.ghi+5)
        self.assertTrue(sunny_intervals(invalid, self.position).empty)
        self.assertTrue(sunny_intervals(weather[["ghi"]], self.position).empty)
        self.assertTrue(sunny_intervals(None, self.position).empty)

    def test_sustained_low_sun_does_not_depend_on_the_horizontal_model(self):
        position = ClearSky(elevation=7)
        when = pd.date_range("2025-12-15T12:52:30Z", periods=10, freq="15min")
        observed = pd.DataFrame({"ghi": 95., "dhi": 23., "temp": 10., "wind": 2., "duration": 15,
                                 "source": "satellite"}, index=when)
        observed.loc[when[5], "dhi"] = 83.
        observed.loc[when[8], "ghi"] = 200.
        windows = sunny_intervals(observed, position)
        pd.testing.assert_index_equal(windows.index, when[[1, 2, 3]])
        self.assertTrue(sunny_intervals(observed, ClearSky(elevation=3)).empty)

        # Both genuine local shade and high output are useful in the same
        # independently confirmed sun window. The opposite roof has no beam.
        rows = pd.DataFrame({"east": 200., "count_east": 15, "west": 400., "count_west": 15}, index=when)
        rows.loc[when[2], "east"] = 1400.
        _, _, selected, candidates, _, _ = select_readings(rows, position, self.roofs, observed, reference=5000.)
        pd.testing.assert_index_equal(selected.index[selected.east], windows.index)
        pd.testing.assert_index_equal(candidates.index[candidates.east], windows.index)
        self.assertFalse(selected.west.any())
        sun = position.get_solarposition(when)
        terrain = {"points": [[0, 0], [90, 8], [180, 0], [270, 0]]}
        self.assertFalse(direct_exposure(sun, position, self.roofs, windows, terrain_horizon=terrain).east.any())

    def test_coarse_sunlight_can_corroborate_only_a_sustained_existing_pv_signal(self):
        position = ClearSky(elevation=7)
        observed_times = pd.date_range("2025-12-25T12:15Z", periods=8, freq="30min")
        observed = pd.DataFrame({"ghi": 95., "dhi": 23., "temp": 10., "wind": 2., "duration": 30,
                                 "source": "satellite"}, index=observed_times)
        when = pd.date_range("2025-12-25T12:07:30Z", periods=16, freq="15min")
        pv = pd.DataFrame({"east": 200., "count_east": 15}, index=when)
        pv.loc[when[4:8], "east"] = 1100.
        pv.loc[when[10], "east"] = 1100.
        archive = pd.DataFrame({"ghi": 70., "dhi": 50., "dni": 150., "temp": 10., "wind": 2.,
                                "snow": 0., "cloud_cover": 25.}, index=when)
        _, _, selected, candidates, _, fine = select_readings(pv, position, {"east": EAST}, observed, archive=archive)
        self.assertTrue(fine.empty)
        pd.testing.assert_index_equal(selected.index[selected.east], when[4:8])
        self.assertFalse(selected.loc[when[10], "east"])
        self.assertFalse(candidates.loc[when[10], "east"])
        _, _, snowy, _, _, _ = select_readings(pv, position, {"east": EAST}, observed,
                                               archive=archive.assign(snow=.02))
        self.assertFalse(snowy.east.any())

    def test_strong_stable_beam_can_confirm_a_shaded_roof_above_early_sun(self):
        position = ClearSky(elevation=19)
        when = pd.date_range("2026-07-12T05:07:30Z", periods=12, freq="15min")
        observed = pd.DataFrame({"ghi": 300., "dhi": 90., "temp": 18., "wind": 1.,
                                 "duration": 15, "source": "satellite"}, index=when)
        observed.loc[when[5], "dhi"] = 275.
        observed.loc[when[9:], ["ghi", "dhi"]] = (145., 50.)
        pv = pd.DataFrame({"east": 350., "count_east": 15}, index=when)
        modeled = pd.DataFrame({"ghi": 218., "dni": 800., "dhi": 35.}, index=when)
        with patch.object(position, "get_clearsky", return_value=modeled):
            _, _, accepted, _, _, _ = select_readings(pv, position, {"east": EAST}, observed, reference=2000.)
        self.assertTrue(accepted.loc[when[2], "east"])
        self.assertFalse(accepted.loc[when[5], "east"])
        self.assertFalse(accepted.loc[when[10], "east"])

    def test_sibling_on_wrong_roof_cannot_corroborate_a_drop(self):
        sun = self.position.get_solarposition(self.morning[:1])
        exposure = direct_exposure(sun, self.position, self.roofs)
        self.assertTrue(exposure.east.iloc[0])
        self.assertFalse(exposure.west.iloc[0])
        low_sun = ClearSky(elevation=4)
        exposure = direct_exposure(low_sun.get_solarposition(self.morning[:1]), low_sun, self.roofs)
        self.assertFalse(exposure.any(axis=None))

    def test_missing_evidence_does_not_confirm_either_string_during_a_shared_drop(self):
        trusted = sunny_intervals(self.weather(), self.position)
        when_cloudy = self.morning[8]
        sun = self.position.get_solarposition(pd.DatetimeIndex([when_cloudy]))
        exposure = direct_exposure(sun, self.position, {"a": EAST, "b": EAST}, trusted)
        self.assertFalse(exposure.any(axis=None))
        when_sunny = self.morning[13]
        sun = self.position.get_solarposition(pd.DatetimeIndex([when_sunny]))
        exposure = direct_exposure(sun, self.position, {"a": EAST, "b": EAST}, trusted)
        self.assertTrue(exposure.all(axis=None))

    def test_exact_pv_boundaries_accept_contiguous_coverage(self):
        time = self.morning[12]
        trusted = sunny_intervals(self.weather(), self.position).iloc[:2]
        first = time + pd.Timedelta(minutes=2, seconds=30)
        last = time + pd.Timedelta(minutes=7, seconds=30)
        second = pd.Timedelta(seconds=1)
        samples = pd.DatetimeIndex([first-second, first, last, last+second])
        admitted = direct_exposure(self.position.get_solarposition(samples), self.position,
                                  self.roofs, trusted, span=pd.Timedelta(minutes=15))
        self.assertEqual(admitted.east.tolist(), [False, True, True, False])

    def test_coverage_compares_utc_instants_across_timezones_and_resolutions(self):
        centers = pd.date_range("2026-03-29T00:55Z", periods=2, freq="10min")
        # Pandas 1.5 represents every datetime at nanosecond resolution.
        # On newer versions, exercise a different underlying storage unit.
        if hasattr(centers, "as_unit"):
            centers = centers.as_unit("s")
        intervals = pd.DataFrame({"duration":10}, index=centers)
        edge = pd.Timestamp("2026-03-29T00:57:30Z")
        samples = pd.DatetimeIndex([edge-pd.Timedelta(nanoseconds=1), edge, edge+pd.Timedelta(minutes=5)])
        covered = covered_spans(samples.tz_convert("Europe/Berlin"), intervals, pd.Timedelta(minutes=15))
        self.assertEqual(covered.tolist(), [False, True, True])

    def test_sun_after_a_cloud_keeps_only_the_correctly_oriented_roof(self):
        morning = self.weather()
        evening = morning.set_axis(morning.index + pd.Timedelta(hours=8))
        weather = pd.concat([morning, evening])
        evidence = sunny_intervals(weather, self.position)
        morning_time, evening_time = morning.index[13], evening.index[13]
        time = pd.DatetimeIndex([morning_time, evening_time])
        sun = self.position.get_solarposition(time)
        sun.loc[evening_time, "azimuth"] = 270
        admitted = direct_exposure(sun, self.position, self.roofs, evidence, span=pd.Timedelta(minutes=15))
        self.assertEqual(admitted.east.tolist(), [True, False])
        self.assertEqual(admitted.west.tolist(), [False, True])
        self.assertNotIn(morning.index[3], evidence.index)
        self.assertNotIn(evening.index[3], evidence.index)

    def test_duplicate_weather_rows_cannot_supply_a_sunny_interval_twice(self):
        source = self.weather()
        duplicate = source.iloc[[14]].assign(source="second")
        evidence = sunny_intervals(pd.concat([source, duplicate]), self.position)
        pd.testing.assert_index_equal(evidence.index, self.morning[[12, 16]])

    def test_low_sun_has_to_clear_the_terrain_in_its_actual_direction(self):
        horizon = {"points":[[0, 0], [90, 13], [180, 0], [270, 4]]}
        position = ClearSky(elevation=9)
        times = self.morning[[12, 13]]
        sun = position.get_solarposition(times)
        sun.loc[times[1], "azimuth"] = 270
        observations = pd.DataFrame({"dni":640., "duration":10}, index=times)
        clear = direct_exposure(sun, position, self.roofs, observations)
        masked = direct_exposure(sun, position, self.roofs, observations, terrain_horizon=horizon)
        self.assertEqual(clear.east.tolist(), [True, False])
        self.assertEqual(clear.west.tolist(), [False, True])
        self.assertEqual(masked.east.tolist(), [False, False])
        self.assertEqual(masked.west.tolist(), [False, True])

    def test_short_independent_window_adds_qualifying_quarters_for_small_arrays(self):
        # The confirmed sun covers only two PV quarters, below the old
        # three-quarter requirement, and the readings sit near local shade.
        weather = self.weather().assign(temp=13., wind=2.)
        weather.loc[self.morning[16:18], ["ghi", "dhi"]] = (190., 155.)
        times = pd.date_range("2026-05-19T08:37:30Z", periods=8, freq="15min")
        configure = (
            ({"east": EAST}, {"east": (500., 15)}, {"east": [2, 3]}),
            ({"east": EAST, "east2": {"tilt":54, "azimuth":97}},
             {"east": (500., 15), "east2": (550., 15)}, {"east": [2, 3], "east2": [2, 3]}),
            (self.roofs, {"east": (500., 15), "west": (500., 15)}, {"east": [2, 3], "west": []}),
            (self.roofs, {"east": (500., 15), "west": (float("nan"), 0)}, {"east": [2, 3], "west": []}),
        )
        for plans, values, supported in configure:
            with self.subTest(plans=plans, values=values):
                columns = {key: power for key,(power,_) in values.items()}
                columns.update({f"count_{key}": count for key,(_,count) in values.items()})
                rows = pd.DataFrame(columns,index=times)
                _, _, selected, candidates, _, _ = select_readings(rows, self.position, plans, weather)
                for key, positions in supported.items():
                    pd.testing.assert_index_equal(selected.index[selected[key]], times[positions])
                    # The verified 15-minute sections enter both training paths.
                    self.assertTrue(candidates.loc[times[positions], key].all())

    def test_cooriented_moderate_power_cannot_create_two_clear_sky_votes(self):
        times = pd.date_range("2026-05-19T11:07:30Z", periods=6, freq="15min")
        rows = pd.DataFrame({"east":900., "sibling":890., "count_east":15, "count_sibling":15}, index=times)
        position = ClearSky(azimuth=180)
        _, _, selected, _, _, _ = select_readings(rows, position, {"east":EAST, "sibling":EAST})
        self.assertFalse(selected.any(axis=None))
        _, _, selected, _, _, _ = select_readings(rows, position, {"east":EAST, "sibling":WEST})
        self.assertTrue(selected.all(axis=None))

    def test_history_quarantine_wins_over_independent_sunshine(self):
        weather_times = pd.date_range("2026-05-19T06:02:30Z", periods=100, freq="5min")
        weather = pd.DataFrame({"ghi":550., "dhi":80., "temp":13., "wind":2., "duration":5,
                                "source":"satellite"},index=weather_times)
        times = pd.date_range("2026-05-19T06:07:30Z", periods=26, freq="15min")
        power = [400.+95*i for i in range(len(times))]
        rows = pd.DataFrame({"east":power, "west":power, "count_east":15, "count_west":15},index=times)
        cleaned, history, selected, candidates, valid, evidence = select_readings(
            rows, self.position, self.roofs, weather, reference=4000.)
        self.assertFalse(evidence.empty)
        self.assertFalse(selected.any(axis=None))
        self.assertFalse(candidates.any(axis=None))
        self.assertFalse(valid.any(axis=None))
        self.assertTrue(cleaned[["east","west"]].isna().all(axis=None))
        self.assertTrue(rows[["east","west"]].notna().all(axis=None))
        self.assertEqual(history.events[0]["reason"], "duplicate_power")


if __name__ == "__main__":
    unittest.main()

