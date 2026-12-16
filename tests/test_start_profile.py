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

"""Check cold start, published ancestry and mixed historical strings."""
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import pvlib

import pv_model
from settings import normalize
from shade_profile import model_entries, period_points, power_curves, preview, weather_power
from shade_settings import correction_periods, site_directory
from start_profile import physical_components, physical_power, support_grid


class StartProfileTest(unittest.TestCase):
    def setUp(self):
        self.plant = dict(latitude=50.1, longitude=8.7, elevation_m=115, timezone="Europe/Berlin",
                          influx=None, output_influx={"url": "http://influxdb:8086"})
        self.east = dict(id="east", name="Ost", geometry=dict(kwp=4, tilt=30, azimuth=90))
        self.west = dict(id="west", name="West", geometry=dict(kwp=4, tilt=30, azimuth=270))
        self.archive = dict(id="archive", name="Seit 2023", db="actual", measurement="pv", field="w",
                            geometry={"kwp":4, "tilt":0, "azimuth":0})
        self.site = pvlib.location.Location(50.1, 8.7, altitude=115, tz="UTC")
        self.times = pd.date_range("2026-06-05", periods=1440, freq="min", tz="UTC")
        self.sun = self.site.get_solarposition(self.times)

    def test_terrain_blocks_direct_light_and_retains_diffuse_light(self):
        from terrain_horizon import direct_visibility
        roof = self.east["geometry"]
        horizon = {"points":[[0,0],[90,42],[180,0],[270,0]]}
        sun = self.sun
        weather = self.site.get_clearsky(self.times, solar_position=sun).assign(temp=20., wind=1.)
        beam, diffuse = physical_components(sun,self.site,{"east":roof},weather,clip_inverter=False)
        model = {"east":{"geometry":roof}}
        reference = power_curves(sun,model,self.site,"UTC",weather=weather)
        affected = power_curves(sun,model,self.site,"UTC",weather=weather,terrain_horizon=horizon)
        visible = direct_visibility(sun,horizon)
        self.assertGreater(int((~visible & beam["east"].gt(50)).sum()),30)
        for dimension in (0,1):
            np.testing.assert_allclose(affected[dimension].east[~visible],diffuse.east[~visible])
            np.testing.assert_allclose(affected[dimension].east[visible],reference[dimension].east[visible])
        overcast = weather.assign(ghi=180.,dhi=180.,dni=0.)
        flat = power_curves(sun,model,self.site,"UTC",weather=overcast)
        behind = power_curves(sun,model,self.site,"UTC",weather=overcast,terrain_horizon=horizon)
        np.testing.assert_allclose(flat[1].east,behind[1].east)

    def test_terrain_and_learned_shade_do_not_remove_diffuse_twice(self):
        from beam_shade import angle_cells
        stamp = pd.Timestamp("2026-06-05T07:00Z")
        sun = self.sun.loc[[stamp]]
        weather = self.site.get_clearsky(sun.index,solar_position=sun).assign(temp=20.,wind=1.)
        roof = self.east["geometry"]
        horizon = {"points":[[0,80],[90,80],[180,80],[270,80]]}
        cell = int(angle_cells(sun)[0])
        cells = [[key,300] for key in (cell-721,cell-720,cell-719,cell-1,cell,cell+1,cell+719,cell+720,cell+721)]
        model = {"east":{"geometry":roof,"beam_transmission":cells,
                         "tiles":{"power_w":np.full((366,1440),3000)}}}
        _, diffuse = physical_components(sun,self.site,{"east":roof},weather,clip_inverter=False)
        curves = power_curves(sun,model,self.site,"UTC",weather=weather,terrain_horizon=horizon)
        self.assertAlmostEqual(curves[0].east.iat[0],diffuse.east.iat[0])
        self.assertAlmostEqual(curves[1].east.iat[0],diffuse.east.iat[0])
        manual = {"east":{"06-05":[{"time":"07:00","w":1100}]}}
        corrected = power_curves(sun,model,self.site,"UTC",manual,weather,terrain_horizon=horizon)
        blended = .75 * 1100 + .25 * diffuse.east.iat[0]
        self.assertAlmostEqual(corrected[0].east.iat[0],blended)
        self.assertAlmostEqual(corrected[1].east.iat[0],blended)

    def test_new_measured_configuration_presets_satellite_and_respects_opt_out(self):
        plant = {**self.plant, "influx": {"url": "http://measurements:8086"},
                 "train_from": "2023-01-01", "strings": [self.archive]}
        self.assertEqual(normalize(plant, default_training_satellite=True)["training_station"],
                         {"provider": "satellite"})
        self.assertIsNone(normalize({**plant, "training_station":None},
                                    default_training_satellite=True)["training_station"])
        self.assertIsNone(normalize(plant)["training_station"])
        self.assertIsNone(normalize({**self.plant, "strings":[self.east]},
                                    default_training_satellite=True)["training_station"])

    def test_calibrated_roof_scales_calculated_and_weather_power_once(self):
        times = self.times[600:960]
        sun = self.sun.loc[times]
        roof = self.west["geometry"]
        radiation = self.site.get_clearsky(times, solar_position=sun)
        weather = radiation.assign(temp=20., wind=1.)
        base = power_curves(sun, {"west":{"geometry":roof}}, self.site, "UTC", weather=weather)
        fit = power_curves(sun, {"west":{"geometry":roof,"calibration":{"gain":.9}}}, self.site, "UTC",
                           weather=weather)
        for column in (0, 1):
            np.testing.assert_allclose(fit[column]["west"], base[column]["west"] * .9)
        self.assertEqual(roof["kwp"], 4)

    def test_kWp_azimuth_and_tilt_are_required_even_with_history(self):
        empty_input = normalize({**self.plant, "strings": [self.east, self.west]})
        self.assertIsNone(empty_input["influx"])
        self.assertIsNone(empty_input["train_from"])
        plant = {**self.plant, "influx": {"url": "http://measurements:8086"}, "train_from": "2023-01-01"}
        mixed = normalize({**plant, "strings": [self.archive, self.west]})
        self.assertEqual(mixed["strings"][0]["geometry"], self.archive["geometry"])
        self.assertNotIn("db", mixed["strings"][1])
        for field in ("kwp", "azimuth", "tilt"):
            for value in (None, ""):
                row = {**self.archive, "geometry": {**self.archive["geometry"], field: value}}
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "Seit 2023.*Zahl fehlt"):
                    normalize({**plant, "strings": [row]})
        with self.assertRaisesRegex(ValueError, "Modulleistung"):
            normalize({**self.plant, "strings": [{"name": "Erweiterung"}]})
        updated = {**self.archive, "geometry": {**self.archive["geometry"], "kwp": 5}}
        self.assertEqual(site_directory(mixed), site_directory(normalize({**plant, "strings": [updated, self.west]})))

    def test_calculated_series_has_a_point_every_minute_for_real_orientations(self):
        cfg = normalize({**self.plant, "strings": [self.east, self.west]})
        east = preview({}, cfg, "east", date(2026, 6, 5), [])
        west = preview({}, cfg, "west", date(2026, 6, 5), [])
        self.assertEqual(len(east), 1440)
        self.assertEqual(len(west), 1440)
        self.assertEqual(east[0][1:], [0, 0, 0, 0])
        self.assertGreater(east[9*60][1], west[9*60][1])
        self.assertGreater(west[18*60][1], east[18*60][1])
        changed = preview({}, cfg, "east", date(2026, 6, 5), [{"time": "12:00", "w": 1234}])
        learned, adjusted, learned_pct, manual_pct = changed[12*60][1:]
        self.assertAlmostEqual(adjusted, learned + .7 * (1234 - learned), delta=.15)
        self.assertEqual([learned_pct, manual_pct], [0, 100])
        older_profile = {"strings": {"east": {"tiles": {"daily": [[1]], "season": [[1]]}}}}
        self.assertEqual(preview(older_profile, cfg, "east", date(2026, 6, 5), []), east)

    def test_period_interpolates_four_points_and_daily_override_wins(self):
        def points(start, stop, watts):
            return [{"time":start, "w":watts},{"time":stop, "w":watts+100}]
        options = [dict(first="06-01",last="06-29",
                        at_start=points("10:00","13:00",400),
                        at_end=points("11:00","14:00",600))]
        intervals = correction_periods(options)
        dates = period_points(intervals)
        self.assertEqual(len(dates),29)
        self.assertEqual(dates["06-15"],points("10:30","13:30",500))
        cfg = normalize({**self.plant, "strings": [self.east]})
        rows = preview({},cfg,"east",date(2027,6,15),[],intervals)
        self.assertAlmostEqual(rows[630][2], rows[630][1] + .7 * (500 - rows[630][1]), delta=.15)
        self.assertAlmostEqual(rows[810][2], rows[810][1] + .7 * (600 - rows[810][1]), delta=.15)
        self.assertEqual(rows[630][3:], [0, 100])
        self.assertEqual(rows[720][4], 100)
        self.assertEqual(rows[900][4], 0)
        fixed = preview({},cfg,"east",date(2027,6,15),[{"time":"10:30","w":350}],intervals)
        self.assertAlmostEqual(fixed[630][2], rows[630][2] + .7 * (350 - rows[630][2]), delta=.15)
        period = correction_periods([{**options[0],"first":"12-29","last":"01-04"}])
        self.assertEqual(len(period_points(period)),7)
        three = {"first":"06-01", "last":"06-29",
                 "at_start":[options[0]["at_start"][0],{"time":"11:00","w":130},options[0]["at_start"][1]],
                 "at_end":[options[0]["at_end"][0],{"time":"12:00","w":170},options[0]["at_end"][1]]}
        extra = correction_periods([three])
        curve = preview({},cfg,"east",date(2027,6,15),[],extra)
        self.assertAlmostEqual(curve[690][2], curve[690][1] + .7 * (150 - curve[690][1]), delta=.15)
        self.assertEqual(curve[690][3:], [0, 100])
        with self.assertRaisesRegex(ValueError, "gleich viele"):
            correction_periods([{**three,"at_end":options[0]["at_end"]}])
        with self.assertRaisesRegex(ValueError, "überschneiden"):
            correction_periods(options * 2)

    def test_group_limit_and_dimmer_weather_reduce_calculated_power(self):
        params = {spec["id"]: {**spec["geometry"], "inverter": "A", "ac_limit_w": 3000}
                  for spec in (self.east, self.west)}
        clear = physical_power(self.sun, self.site, params)
        self.assertAlmostEqual(clear.sum(axis=1).max(), 3000)
        weather = self.site.get_clearsky(self.times, solar_position=self.sun) * .2
        weather = weather.assign(temp=20., wind=1.)
        models = {scope: {"geometry": roof} for scope, roof in params.items()}
        _, forecast, _, _ = power_curves(self.sun, models, self.site, "Europe/Berlin", weather=weather)
        self.assertTrue(np.isfinite(forecast.to_numpy()).all())
        self.assertLess(forecast.sum().sum(), clear.sum().sum())

    def test_fully_learned_profile_distinguishes_direct_and_diffuse_light(self):
        points = self.sun.loc[["2026-06-05T08:00:00Z"]]
        roof = self.east["geometry"]
        tiles = {"power_w": np.full((366, 1440), 300)}
        models = {"east": {"geometry": roof, "tiles": tiles}}
        clear_beam, clear_diffuse = physical_components(points, self.site, {"east": roof})
        self.assertGreater(clear_beam["east"].iloc[0], 300)
        daylight = self.site.get_clearsky(points.index, solar_position=points)
        weather = daylight.assign(temp=20., wind=1.)
        clear, reference, learned, _ = power_curves(points, models, self.site, "Europe/Berlin", weather=weather)
        self.assertEqual(learned["east"].iloc[0], 100)
        self.assertAlmostEqual(reference["east"].iloc[0], clear["east"].iloc[0])
        direct = weather.assign(ghi=200., dni=200./np.cos(np.deg2rad(points["apparent_zenith"])), dhi=0.)
        diffuse = weather.assign(ghi=200., dni=0., dhi=200.)
        forecast_direct = power_curves(points, models, self.site, "Europe/Berlin", weather=direct)[1]
        forecast_diffuse = power_curves(points, models, self.site, "Europe/Berlin", weather=diffuse)[1]
        self.assertGreater(forecast_diffuse["east"].iloc[0], 2 * forecast_direct["east"].iloc[0])

    def test_weather_changes_neither_the_profile_nor_nan_propagation(self):
        series = pd.Series
        value = series([60., 170., 250., 0.])
        clear_beam, clear_diffuse = series([140., 140., 140., 0.]), series([60., 60., 60., 0.])
        self.assertEqual(list(weather_power(value, clear_beam, clear_diffuse, clear_beam, clear_diffuse)),
                         [60., 170., 250., 0.])
        overcast = weather_power(value, clear_beam, clear_diffuse, series([0., 0., 0., 0.]),
                                 series([120., 120., 120., np.nan]))
        self.assertEqual(list(overcast.iloc[:3]), [120., 120., 150.])
        self.assertTrue(pd.isna(overcast.iloc[3]))
        dawn = weather_power(series([30.]), series([.01]), series([.01]),
                             series([0.]), series([10.]))
        self.assertAlmostEqual(dawn.iloc[0], 39.98)

    def test_learned_evidence_overrides_physics_only_where_observed(self):
        sample_minutes = np.arange(600, 660)
        calendar_days = np.arange(120, 147)
        dates = pd.Timestamp("2024-01-01") + pd.to_timedelta(calendar_days, unit="D")
        actual = pd.DataFrame({"calendar_day": np.repeat(calendar_days, len(sample_minutes)),
                               "date": np.repeat(dates, len(sample_minutes)),
                               "minute": np.tile(sample_minutes, 27)})
        grid = support_grid(actual)
        self.assertEqual(grid[132, 41], 100)
        self.assertEqual(grid[200, 41], 0)
        self.assertEqual(grid[132, 80], 0)
        old_model = {"tiles": {"power_w": np.full((366, 1440), 2000, dtype=np.int16)}}
        model = {**old_model, "tiles":{**old_model["tiles"], "coverage_pct": grid}}
        models = model_entries({"strings": [self.archive, self.east, self.west]},
                               {"strings": {"archive": old_model, "east": model}})
        points = self.site.get_solarposition(pd.DatetimeIndex(["2026-05-12T09:50Z","2026-07-20T09:50Z"]))
        power, _, learned, _ = power_curves(points, models, self.site, "Europe/Berlin")
        self.assertEqual(list(learned["archive"]), [100, 100])
        self.assertEqual(list(learned["east"]), [100, 0])
        self.assertEqual(list(learned["west"]), [0, 0])
        self.assertEqual(list(power["archive"]), [2000, 2000])
        self.assertEqual(power["east"].iloc[0], 2000)
        self.assertGreater(power["east"].iloc[1], 0)

    def test_support_counts_distinct_years_and_does_not_pool_partial_days(self):
        minutes = np.arange(600, 615)
        dates = pd.to_datetime(["2023-12-15", "2024-12-15", "2025-12-15"])
        data = pd.DataFrame({"calendar_day": 349, "date": np.repeat(dates, len(minutes)),
                             "minute": np.tile(minutes, len(dates))})
        full = support_grid(data)
        one_day = support_grid(data.iloc[:len(minutes)])
        duplicate = support_grid(pd.concat([data.iloc[:len(minutes)]] * 3, ignore_index=True))
        sparse = support_grid(data.iloc[[0, 1, 2, 18, 19, 20, 36, 37, 38]])
        self.assertEqual(full[349, 40], 70)
        self.assertEqual(one_day[349, 40], 23)
        np.testing.assert_array_equal(one_day, duplicate)
        self.assertFalse(sparse.any())

    def test_pv_only_support_is_provisional_and_sunny_observations_are_recorded(self):
        starts = pd.DatetimeIndex(["2023-12-15T08:00Z", "2024-12-15T08:00Z", "2025-12-15T08:00Z"])
        times = starts[:0]
        for start in starts:
            times = times.append(pd.date_range(start, periods=300, freq="min"))
        centers = times.floor("15min").unique() + pv_model.HALF_QUARTER
        minutes = pd.DataFrame({"archive": 350.}, index=times)
        quarters = pd.DataFrame({"archive": 350.}, index=centers)
        suitable = quarters.notna()
        measurements = pd.DataFrame({"ghi": 200., "dhi": 40., "dni": 700., "duration": 15.},
                                    index=centers)
        roof = {**self.archive, "geometry": {"kwp": 4, "tilt": 45, "azimuth": 180}}
        with (TemporaryDirectory() as work,
              patch.multiple(pv_model, STATE=Path(work), CFG={"train_from": "2023-01-01"},
                             STRING_IDS=["archive"], MEASURED=[roof], POSITION=self.site,
                             TZ="Europe/Berlin")):
            provisional = pv_model.build_profile(quarters, suitable, [minutes])
            measured = pv_model.build_profile(quarters, suitable, [minutes],
                                               observations=measurements, trustworthy=measurements)
        provisional_tiles = provisional["strings"]["archive"]["tiles"]
        measured_tiles = measured["strings"]["archive"]["tiles"]
        self.assertEqual(np.max(provisional_tiles["coverage_pct"]), 60)
        self.assertNotIn("irradiance_coverage_pct", provisional_tiles)
        self.assertEqual(np.max(measured_tiles["coverage_pct"]), 100)
        self.assertEqual(np.max(measured_tiles["irradiance_coverage_pct"]), 100)


if __name__ == "__main__":
    unittest.main()
