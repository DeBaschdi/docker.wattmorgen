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

"""Verify partial station coverage and temperature-aware shade prediction."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

import data_sources
import pv_model
from pvlib.location import Location

import station_weather
import satellite_weather
from training_recommendation import paired_coverage, recommend
from shade_settings import shade_profile_path
from pv_model import apply_observations
from settings import normalize
from shade_profile import weather_power
from shade_settings import shade_profile_path, site_directory
from start_profile import thermal_factor


class StationTrainingTest(unittest.TestCase):
    def setUp(self):
        self.times = pd.date_range("2025-05-11 10:00", periods=4, freq="10min", tz="UTC")
        self.roof = {"kwp":4, "azimuth":180, "tilt":35, "temperature_coefficient_pct":-.35}

    def test_partial_csv_and_real_pv_days(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            directory = root / "weather-stations"
            directory.mkdir()
            (directory/"station.csv").write_text(
                "time,ghi_w_m2,dhi_w_m2,temp_c,wind_m_s\n"
                "2025-05-11T10:25:00Z,310,248,14,2\n"
                "2025-05-12T10:25:00Z,360,260,15,2\n", encoding="utf-8")
            spec = {"provider":"csv","file":"station.csv"}
            cfg = {"training_station":spec}
            spans = [{"from":"2025-05-10T00:00:00Z","to":"2025-05-13T23:59:00Z"}]
            with patch.object(station_weather,"ROOT",root), patch.object(
                    station_weather, "pv_days", return_value={self.times[0].normalize()}):
                status = station_weather.coverage(cfg, spans)
                rows = station_weather.observations(spec,self.times[0],self.times[-1])
        self.assertEqual(status["days"],1)
        self.assertEqual(status["fields"]["ghi"]["samples"],1)
        self.assertEqual(rows["temp"].dropna().to_list(),[14])
        measured = station_weather.aligned(rows,self.times)
        self.assertEqual(measured.ghi.dropna().tolist(),[310,310])
        self.assertTrue(pd.isna(measured.ghi.iloc[0]))

    def test_station_csv_converts_different_iso8601_offsets_and_precisions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            station_dir = root / "weather-stations"
            station_dir.mkdir()
            (station_dir / "station.csv").write_text(
                "time,ghi_w_m2\n"
                "2026-03-29T01:55:00+01:00,210\n"
                "2026-03-29T03:05+02:00,240\n"
                "2026-03-29T01:15:00.500Z,270\n", encoding="utf-8")
            first = pd.Timestamp("2026-03-29T00:50Z")
            stop = pd.Timestamp("2026-03-29T01:20Z")
            with patch.object(station_weather, "ROOT", root):
                rows = station_weather.read_csv("station.csv", first, stop)
            self.assertEqual(rows.index.tolist(), [
                pd.Timestamp("2026-03-29T00:55Z"),
                pd.Timestamp("2026-03-29T01:05Z"),
                pd.Timestamp("2026-03-29T01:15:00.500Z"),
            ])
            self.assertEqual(rows.ghi.tolist(), [210, 240, 270])

    def test_temperature_and_radiation_fall_back_per_field(self):
        loc = Location(50,8,tz="UTC")
        sun = loc.get_solarposition(self.times)
        weather = loc.get_clearsky(self.times).assign(temp=20.,wind=1.)
        sample = pd.DataFrame({"ghi":[400.],"dhi":[200.],"temp":[10.],"wind":[float("nan")]},
                              index=self.times[2:3])
        mixed = apply_observations(weather,sample,sun)
        pd.testing.assert_series_equal(mixed.temp,pd.Series([20.,20.,10.,20.],index=self.times,name="temp"))
        self.assertEqual(mixed.wind.to_list(),[1,1,1,1])
        self.assertEqual(mixed.ghi.iloc[2],400)
        self.assertEqual(mixed.ghi.iloc[0],weather.ghi.iloc[0])
        cold = thermal_factor(sun,self.roof,weather,0.,1.)
        hot = thermal_factor(sun,self.roof,weather,30.,1.)
        self.assertTrue((cold>hot).all())

    def test_surplus_requires_direct_sun_in_forecast(self):
        points = lambda n: pd.Series([float(n)])
        args = tuple(map(points,(1200,850,150,0,180)))
        self.assertEqual(weather_power(*args,direct_surplus=True).iat[0],180)
        self.assertGreater(weather_power(*args).iat[0],180)
        self.assertEqual(weather_power(*map(points,(1200,850,150,850,150)),direct_surplus=True).iat[0],1200)

    def test_setting_preserves_site_and_accepts_restricted_sources(self):
        plant = {"latitude":50,"longitude":8,"influx":{"url":"http://influxdb:8086"},
                 "train_from":"2023-07-01","strings":[{"id":"south","name":"South","geometry":self.roof,
                                                       "db":"sma","measurement":"pv","field":"w"}]}
        before = normalize(plant)
        after = normalize({**plant,"training_station":{"provider":"dwd","id":"3287"}})
        self.assertEqual(after["training_station"]["id"],"03287")
        self.assertEqual(before["strings"][0]["geometry"],self.roof)
        self.assertEqual(site_directory(before),site_directory(after))
        manual = normalize({**plant, "use_training_weather": False,
                            "training_station": {"provider": "dwd", "id": "3287"}})
        self.assertEqual(manual["training_station"], {"provider": "dwd", "id": "03287"})
        self.assertFalse(manual["use_training_weather"])
        self.assertEqual(shade_profile_path(site_directory(manual), manual).name, "schattenprofil-station.json")
        self.assertEqual(site_directory(before), site_directory(manual))
        self.assertNotEqual(shade_profile_path(site_directory(before), before),
                            shade_profile_path(site_directory(manual), manual))
        with self.assertRaisesRegex(ValueError,"CSV"):
            normalize({**plant,"training_station":{"provider":"csv","file":"../settings.csv"}})

    def test_pv_only_training_skips_archive_and_station(self):
        day = pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta(days=1)
        index = pd.date_range(day + pd.Timedelta(hours=10), periods=12, freq="15min")
        history = pd.DataFrame({scope: 1200. for scope in pv_model.STRING_IDS}, index=index)
        for scope in pv_model.STRING_IDS:
            history["count_" + scope] = 15
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = {**pv_model.CFG, "use_training_weather": False, "training_station": None,
                      "train_from": day.date().isoformat()}
            with patch.object(data_sources, "CFG", config), patch.object(data_sources, "STATE", root), patch.object(
                    data_sources, "actual", return_value=history), patch.object(
                    data_sources, "get_json", side_effect=AssertionError("weather archive called")):
                rows, weather = data_sources.training_inputs()
            self.assertIsNone(weather)
            self.assertEqual(len(rows), len(history))
            with patch.object(pv_model, "CFG", config), patch.object(pv_model, "STATE", root), patch.object(
                    pv_model, "PROFILE", shade_profile_path(root, config)), patch.object(
                    pv_model, "training_inputs", return_value=(rows, weather)), patch.object(
                    station_weather, "observations", side_effect=AssertionError("station called")), patch.object(
                    pv_model, "minute_measurements", return_value=()), patch.object(
                    pv_model, "build_profile", wraps=pv_model.build_profile) as build:
                pv_model.train()
            self.assertIsNone(build.call_args.kwargs["weather_hourly"])
            self.assertIsNone(build.call_args.kwargs["observations"])

    def test_nearby_station_wins_only_at_comparable_elevation(self):
        text = ("header\n----\n"
                "03287 20150101 20261210 453 50.0000 8.0000 Higher Station   Hessen   Frei\n"
                "12345 20260101 20261210 212 50.0300 8.0300 Nearby Low Station   Hessen   Frei\n")
        measured = {"global_days": 365, "paired_days": 365, "seasons": 4}
        with patch.object(station_weather,"download",return_value=text.encode()), patch.object(
                station_weather, "dwd_radiation_counts", return_value=measured):
            rows=station_weather.nearby(50,8,200,"2025-01-01")
        self.assertEqual(rows[0]["id"],"12345")
        self.assertTrue(rows[0]["recommended"])
        self.assertFalse(rows[1]["recommended"])

    def test_sunshine_duration_is_not_solar_irradiance(self):
        product = BytesIO()
        with ZipFile(product, "w") as archive:
            archive.writestr("Metadaten_Parameter_04411.txt",
                             "4411;20040123;20230711;Station;SD_10;Sunshine duration;hours")
        first = pd.Timestamp("2023-07-01", tz="UTC")
        stop = pd.Timestamp("2025-01-01", tz="UTC")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"training-weather"/"dwd").mkdir(parents=True)
            with patch.object(station_weather, "ROOT", root), patch.object(
                    station_weather, "download", return_value=product.getvalue()), patch.object(
                    station_weather, "dwd_product") as observations:
                summary = station_weather.dwd_radiation_counts("04411", first, stop, "UTC")
            observations.assert_not_called()
        self.assertEqual(summary, {"global_days":0, "paired_days":0, "seasons":0})

    def test_era5_switch_is_independent_of_station_provider(self):
        from settings import load
        plant = load()
        for archive in (False, True):
            for spec in (None, {"provider": "satellite"}, {"provider": "dwd", "id": "03287"},
                         {"provider": "geosphere", "id": "105"}, {"provider": "meteoswiss", "id": "BER"},
                         {"provider": "csv", "file": "measurements.csv"}):
                with self.subTest(archive=archive, station=spec):
                    result = normalize({**plant, "use_training_weather": archive, "training_station": spec})
                    self.assertEqual(result["training_station"], spec)
                    self.assertIs(result["use_training_weather"], archive)

    def test_satellite_matches_native_intervals_and_preserves_gaps(self):
        starts = pd.date_range("2025-05-11 10:00", periods=3, freq="30min", tz="UTC")
        def intervals(end, step, model, globals_):
            return satellite_weather.intervals({"time": [int(t.timestamp()) for t in end],
                "shortwave_radiation": globals_, "diffuse_radiation": [90] * len(end),
                "direct_normal_irradiance": [700] * len(end)}, step, model)
        coarse = intervals(starts + pd.Timedelta(minutes=30), 30, "coarse", [500, 300, None])
        ends = pd.date_range(starts[0] + pd.Timedelta(minutes=10), periods=6, freq="10min")
        fine = intervals(ends, 10, "fine", [510, 520, 530, 310, 320, 330])
        selected = satellite_weather.select_intervals([coarse, fine])
        targets = pd.DatetimeIndex([starts[0], starts[0] + pd.Timedelta(minutes=10), starts[-1]])
        matched = station_weather.aligned(selected, targets)
        self.assertEqual(selected.source.to_list(), ["fine"] * 6)
        self.assertEqual(matched.ghi.iloc[:2].to_list(), [510, 520])
        self.assertTrue(pd.isna(matched.ghi.iloc[-1]))
        fallback = satellite_weather.select_intervals([coarse, fine.iloc[:-1]])
        self.assertEqual(fallback.source.to_list(), ["coarse"] * 2)
        custom = satellite_weather.select_intervals([coarse, fine], ["coarse", "fine"])
        self.assertEqual(custom.source.to_list(), ["coarse"] * 2)
        self.assertEqual(paired_coverage(selected, {starts[0].normalize()})["days"], 1)
        self.assertEqual(paired_coverage(selected, {starts[0].normalize() + pd.Timedelta(days=1)})["days"], 0)
        self.assertEqual(paired_coverage(fine.iloc[:-1], {starts[0].normalize()})["days"], 0)

    def test_station_recommendation_checks_distance_height_and_overlap(self):
        stations = [
            {"id":"1","name":"Near without pairs","provider":"dwd","distance_km":1,"delta_m":0,"days":12},
            {"id":"2","name":"High","provider":"dwd","distance_km":2,"delta_m":150,"days":100},
            {"id":"3","name":"Distant","provider":"dwd","distance_km":20,"delta_m":0,"days":100},
        ]
        satellites = [
            {"id":"fine","name":"Fine","interval_min":10,"days":71,"minutes":7100,"fine_minutes":7100},
            {"id":"archive","name":"Archive","interval_min":30,"days":80,"minutes":8000,"fine_minutes":0},
        ]
        chain = {"days":100,"minutes":10000,"fine_minutes":7300}
        self.assertEqual(recommend(100, stations, satellites, chain)["reason"], "chain")
        self.assertEqual(recommend(100, stations, satellites, {"days":82,"minutes":8100,"fine_minutes":0})
                         ["source"]["sources"], ["archive"])
        self.assertEqual(recommend(100, stations, satellites, {"days":82,"minutes":8100,"fine_minutes":7000})
                         ["reason"], "chain")
        stations.extend([
            {"id":"4","name":"Nearest eligible","provider":"dwd","distance_km":5,"delta_m":95,"days":81},
            {"id":"5","name":"Lower height difference","provider":"dwd","distance_km":8,"delta_m":0,"days":90},
        ])
        self.assertEqual(recommend(100, stations, satellites, chain)["source"]["id"], "4")
        self.assertEqual(recommend(100, [], satellites, {"days":35})["reason"], "low_coverage")

    def test_custom_satellite_configuration_keeps_site_and_separate_profile(self):
        from settings import load
        plant = load()
        automatic = normalize({**plant,"training_station":{"provider":"satellite"}})
        custom = normalize({**plant,"training_station":{"provider":"satellite","sources":list(reversed(satellite_weather.SOURCE_IDS))}})
        self.assertEqual(site_directory(automatic), site_directory(custom))
        self.assertNotEqual(shade_profile_path(Path("."),automatic), shade_profile_path(Path("."),custom))
        with self.assertRaises(ValueError):
            normalize({**plant,"training_station":{"provider":"satellite","sources":[satellite_weather.DWD_MTG]*2}})

    def test_registered_csv_station_is_selectable_without_dwd_catalog(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            directory = root / "weather-stations"
            directory.mkdir()
            (directory / "stations.json").write_text(
                '[{"file":"local.csv","name":"Local roof","source":"Local network",'
                '"latitude":50.01,"longitude":8,"elevation_m":183},'
                '{"file":"missing.csv","name":"Missing","source":"Local network",'
                '"latitude":50.01,"longitude":8,"elevation_m":183}]', encoding="utf-8")
            (directory / "local.csv").write_text(
                "time,temp_c\n2025-01-02T10:00:00Z,8\n2025-02-28T23:30:00Z,9\n", encoding="utf-8")
            with patch.object(station_weather, "ROOT", root), patch.object(
                    station_weather, "download", side_effect=OSError("DWD unavailable")):
                rows = station_weather.nearby(50, 8, 200, "2025-02-01", "Europe/Berlin")
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["provider"], rows[0]["id"], rows[0]["source"]),
                         ("csv", "local.csv", "Local network"))
        self.assertFalse(rows[0]["recommended"])
        self.assertEqual(rows[0]["radiation"]["global_days"], 0)
        self.assertEqual((rows[0]["from"], rows[0]["to"]), ("2025-03-01", "2025-03-01"))
