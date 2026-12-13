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


"""Progress snapshots describe the work that is actually in progress."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pandas as pd

import data_sources
import pv_model
import station_weather


class TrainingProgressTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.progress_path = self.root / "training-progress.json"
        month = pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta(days=20)
        self.when = month.replace(day=1) + pd.Timedelta(hours=11)
        self.quarters = pd.DataFrame({"value": [1000.]}, index=pd.DatetimeIndex([self.when]))
        self.config = {**pv_model.CFG, "train_from": self.when.date().isoformat(),
                       "use_training_weather": True, "training_station": {"provider": "satellite"},
                       "terrain_horizon": {"source": "pvgis", "latitude": pv_model.CFG["latitude"],
                                           "longitude": pv_model.CFG["longitude"],
                                           "points": [[0, 0], [90, 0], [180, 0], [270, 0]]}}

    def test_quarter_stage_precedes_reads_and_weather_has_its_own_stage(self):
        trace = []

        def read_quarters(*args, **kwargs):
            self.assertEqual(trace[-1][0], "pv_quarters")
            return self.quarters

        def read_weather(*args, **kwargs):
            self.assertEqual(trace[-1][0], "era5")
            return {"hourly": {"cloud_cover": [0.]}}

        with (patch.object(data_sources, "CFG", self.config),
              patch.object(data_sources, "STATE", self.root),
              patch.object(data_sources, "actual", side_effect=read_quarters),
              patch.object(data_sources, "get_json", side_effect=read_weather),
              patch.object(data_sources, "as_weather", return_value=self.quarters)):
            rows, weather = data_sources.training_inputs(stage_progress=lambda *event: trace.append(event))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows.index[0], self.when + pd.Timedelta(minutes=7, seconds=30))
        self.assertFalse(weather.empty)
        self.assertEqual([(key, percent) for key, percent, *_ in trace],
                         [("pv_quarters", 0), ("pv_quarters", 100), ("era5", 0), ("era5", 100)])

    def test_empty_pv_skips_archive_and_pv_only_plan_omits_external_stages(self):
        trace = []
        with (patch.object(data_sources, "CFG", self.config),
              patch.object(data_sources, "STATE", self.root),
              patch.object(data_sources, "actual", return_value=self.quarters.iloc[:0]),
              patch.object(data_sources, "get_json", side_effect=AssertionError("unexpected archive read"))):
            rows, weather = data_sources.training_inputs(stage_progress=lambda *event: trace.append(event))
        self.assertTrue(rows.empty and weather.empty)
        self.assertEqual({key for key, *_ in trace}, {"pv_quarters"})
        pv_only = {"use_training_weather": False}
        self.assertEqual(list(pv_model.planned_training_stages(pv_only)),
                         ["prepare", "pv_quarters", "windows", "pv_minutes", "fit", "save"])

    def test_minute_stage_reports_month_before_loading_it(self):
        trace = []
        start = pd.Timestamp("2024-01-15T00:00Z")
        stop = pd.Timestamp("2024-03-05T00:00Z")

        def read_month(first, end, interval):
            self.assertEqual(interval, "1m")
            self.assertEqual(trace[-1][0], "pv_minutes")
            self.assertIn(f"Monat {len(trace)} von 3", trace[-1][2])
            return self.quarters

        with (patch.object(pv_model, "STATE", self.root),
              patch.object(pv_model, "actual", side_effect=read_month)):
            frames = list(pv_model.minute_measurements(start, stop, stage_progress=lambda *event: trace.append(event)))
        self.assertEqual(len(frames), 3)
        self.assertEqual([complete for _, complete, _ in trace], [0, 16, 33])

    def test_complete_run_keeps_old_fields_and_reports_real_stage_sources(self):
        trace = []
        real_write = pv_model.atomic_json
        scope = pv_model.MEASURED[0]["id"]
        observed = station_weather.empty().reindex(pd.DatetimeIndex([self.when]))
        observed = observed.assign(source="fixture", ghi=460., dhi=60.)

        def save(path, data):
            if path == self.progress_path:
                trace.append(data)
            real_write(path, data)

        def fake_inputs(*, refresh_pv, stage_progress):
            stage_progress("pv_quarters", 0)
            stage_progress("pv_quarters", 100)
            stage_progress("era5", 0)
            stage_progress("era5", 100)
            return self.quarters, self.quarters

        def fake_profile(*args, stage_progress, **kwargs):
            stage_progress("pv_minutes", 100)
            stage_progress("fit", 0, source="PV-Messwerte · Direkteinstrahlung")
            stage_progress("fit", 100)
            return {"strings": {scope: {"tiles": {"power_w": [[12]]}}}}

        profile_path = self.root / "profile.json"
        source = pv_model.MEASURED[0]
        self.config["strings"] = [source]
        flags = pd.DataFrame({scope: True}, index=self.quarters.index)
        training_data = (self.quarters, SimpleNamespace(events=[]), flags, flags, flags, observed)

        with (patch.object(pv_model, "CFG", self.config), patch.object(pv_model, "STATE", self.root),
              patch.object(pv_model, "PROFILE", profile_path), patch.object(pv_model, "MEASURED", [source]),
              patch.object(pv_model, "atomic_json", side_effect=save), patch.object(pv_model, "stored_profile", return_value={}),
              patch.object(pv_model, "training_inputs", side_effect=fake_inputs), patch.object(
                  station_weather, "observations", return_value=observed), patch.object(
                  pv_model, "training_selection", return_value=training_data), patch.object(
                  pv_model, "build_profile", side_effect=fake_profile)):
            pv_model.train(force=True)
        self.assertEqual(list(dict.fromkeys(row["stage"]["id"] for row in trace)),
                         ["prepare", "pv_quarters", "era5", "observations", "terrain", "windows", "pv_minutes", "fit", "save"])
        self.assertEqual([row["percent"] for row in trace], sorted(row["percent"] for row in trace))
        self.assertEqual([row["stage"]["number"] for row in trace], sorted(row["stage"]["number"] for row in trace))
        self.assertTrue(all(row["stage"]["total"] == 9 for row in trace))
        stages = {row["stage"]["id"]: row["stage"] for row in trace}
        self.assertEqual(stages["observations"]["source"], "Satellitenarchiv")
        self.assertEqual(stages["terrain"]["source"], "PVGIS")
        self.assertEqual(stages["fit"]["source"], "PV-Messwerte · Direkteinstrahlung")
        self.assertEqual(stages["windows"]["source"], "PV-Messwerte · Open-Meteo (ERA5) · Satellitenarchiv · PVGIS")
        final = json.loads(self.progress_path.read_text(encoding="utf-8"))
        self.assertEqual(final["status"], "done")
        self.assertEqual(final["percent"], 100)
        self.assertEqual(final["stage"]["percent"], 100)
        self.assertEqual(final["message"], "Schattenprofil fertig")
        self.assertTrue(final["pid"] > 0 and final["seconds"] >= 0 and final["initial"])

    def test_error_retains_current_stage_and_overall_position(self):
        def fake_inputs(*, refresh_pv, stage_progress):
            stage_progress("pv_quarters", 100)
            stage_progress("era5", 30)
            raise OSError("fixture stopped during ERA5")

        with (patch.object(pv_model, "CFG", self.config), patch.object(pv_model, "STATE", self.root),
              patch.object(pv_model, "stored_profile", return_value={}),
              patch.object(pv_model, "training_inputs", side_effect=fake_inputs)):
            with self.assertRaises(OSError):
                pv_model.train(force=True)
        final = json.loads(self.progress_path.read_text(encoding="utf-8"))
        self.assertEqual(final["status"], "error")
        self.assertEqual(final["stage"]["id"], "era5")
        self.assertEqual(final["stage"]["percent"], 30)
        self.assertLess(final["percent"], 100)


if __name__ == "__main__":
    unittest.main()

