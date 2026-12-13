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
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Wattmorgen. If not, see <https://www.gnu.org/licenses/>.

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from weakref import ref

import numpy as np
import pandas as pd

import pv_model


class TrainingMemoryTest(unittest.TestCase):
    def test_snapshot_releases_old_months_and_reads_the_source_once(self):
        refs = []

        def monthly_source():
            for month in range(1, 5):
                times = pd.date_range(f"2025-{month:02}-01", periods=2, freq="min", tz="UTC")
                frame = pd.DataFrame({"roof": [month + .25, np.nan]}, index=times)
                refs.append(ref(frame))
                yield frame
                if month >= 3:
                    self.assertIsNone(refs[-3]())

        with tempfile.TemporaryFile() as handle:
            spool = pv_model.TrainingSpool(handle)
            for _ in spool.snapshot_months(monthly_source()):
                pass
            for month, frame in enumerate(spool.frames("minutes"), 1):
                times = pd.date_range(f"2025-{month:02}-01", periods=2, freq="min", tz="UTC")
                expected = pd.DataFrame({"roof": [month + .25, np.nan]}, index=times)
                pd.testing.assert_frame_equal(frame, expected)
                spool.append(("confirmed", "roof"), frame)

            self.assertEqual(len(refs), 4)
            observed = spool.combine(("confirmed", "roof"))
            self.assertEqual(observed.roof.dropna().tolist(), [1.25, 2.25, 3.25, 4.25])

    def test_fit_reducers_receive_exact_chronological_values(self):
        frames = [
            pd.DataFrame({"calendar_day": [167, 168], "minute": [310, 311], "watts": [734.12, 2223.3]}),
            pd.DataFrame({"calendar_day": [167, 168], "minute": [310, 311], "watts": [761.22, 2004.3]}),
            pd.DataFrame({"calendar_day": [167, 168], "minute": [310, 311], "watts": [748.13, 1844.7]}),
        ]
        with tempfile.TemporaryFile() as handle:
            spool = pv_model.TrainingSpool(handle)
            for frame in frames:
                spool.append(("confirmed", "roof"), frame.iloc[:1])
                spool.append(("candidates", "roof"), frame.iloc[1:])
            for key, selection, reducer in (("confirmed", 0, "median"), ("candidates", 1, "max")):
                actual = spool.combine((key, "roof"))
                expected = pd.concat([frame.iloc[[selection]] for frame in frames], ignore_index=True)
                pd.testing.assert_frame_equal(actual, expected)
                actual = actual.groupby(["calendar_day", "minute"]).watts.agg(reducer)
                expected = expected.groupby(["calendar_day", "minute"]).watts.agg(reducer)
                pd.testing.assert_series_equal(actual, expected)
            self.assertTrue(spool.combine(("confirmed", "unknown")).empty)

    def test_failure_closes_and_removes_the_training_scratch_file(self):
        seen_handles = []

        def fail(spool, *_args, **_kwargs):
            spool.append("minutes", pd.DataFrame({"east": [.1, .2]}))
            seen_handles.append(spool.handle)
            raise RuntimeError("Training failed")

        with tempfile.TemporaryDirectory() as state:
            with (patch.object(pv_model, "STATE", Path(state)), patch.object(pv_model, "_build_profile", fail),
                  self.assertRaisesRegex(RuntimeError, "Training failed")):
                pv_model.build_profile(None, None, ())
            self.assertTrue(seen_handles[0].closed)
            self.assertEqual(list(Path(state).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
