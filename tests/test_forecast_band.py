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

"""Regression tests for weather forecasts, live corrections and ensemble bands."""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from weather_models import VARS, weather_choices
from weather_models.dwd import DWD_MODEL, RUC_MODEL
from forecast_band import EnsembleBand, d2_points, ensemble_range, member_weather, points
from ruc_ensemble import load_irradiation
import service


class ForecastBandTest(unittest.TestCase):
    def test_weather_forecast_and_d2_reference_use_modelled_power(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        stamps = pd.date_range(now, periods=2, freq="15min")
        d2_weather = pd.DataFrame({"weather_model": DWD_MODEL}, index=stamps)
        d2_power = pd.DataFrame(250., index=stamps, columns=service.STRING_IDS)

        for model in (DWD_MODEL, RUC_MODEL):
            with self.subTest(model=model):
                weather = d2_weather.assign(weather_model=model)
                power = d2_power if model == DWD_MODEL else d2_power + 50
                snapshot = {"received_at": now.isoformat(), "parameters": {"models": model}}
                replies = [(weather, snapshot), d2_weather]
                with (
                    patch.object(service, "live_weather", side_effect=replies),
                    patch.object(service, "predict", side_effect=[(None, power), (None, d2_power)]),
                    patch.object(service.audit, "model_checkpoint", return_value="profile"),
                    patch.object(service.audit, "archive_weather", return_value="weather") as archive,
                    patch.object(service, "publish_d2") as publish,
                ):
                    _, baseline, _, _, _ = service.refresh_dwd({})

                pd.testing.assert_frame_equal(baseline, service.with_total(power))
                pd.testing.assert_frame_equal(archive.call_args.args[1], baseline)
                pd.testing.assert_frame_equal(publish.call_args.args[1], service.with_total(d2_power))

    def test_live_inverter_values_only_change_the_first_hour(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        targets = now + pd.to_timedelta([5, 30, 60, 1440], unit="min")
        weather = pd.DataFrame({"ghi": 500., "weather_model": DWD_MODEL,
                                "weather_interval_min": 15}, index=targets)
        baseline = pd.DataFrame(300., index=targets, columns=service.STRING_IDS)
        measurement = pd.DataFrame(100., index=[now - pd.Timedelta(minutes=1)],
                                   columns=service.STRING_IDS)

        def clear_curve(local_weather, profile, clear=False):
            return None, pd.DataFrame(1000., index=local_weather.index, columns=service.STRING_IDS)

        with patch.object(service, "predict", side_effect=clear_curve):
            result = service.apply_live_power(now, targets, weather, baseline, measurement, {})

        string = service.STRING_IDS[0]
        self.assertAlmostEqual(result.iloc[0][string], 100.)
        self.assertAlmostEqual(result.iloc[1][string], 300. - 200. * 30 / 45)
        self.assertEqual(result.iloc[2:][string].tolist(), [300., 300.])

    def test_hourly_radiation_becomes_four_intervals_for_each_member(self):
        time = 1781517600
        reply = {"time": [time, time + 3600]}
        for field in VARS.split(","):
            reply[field] = [100, None]
            reply[field + "_member01"] = [175, None]
        members = member_weather(reply, 60)

        self.assertEqual(len(members), 2)
        self.assertEqual(members[0].index[0], pd.Timestamp(time - 3600, unit="s", tz="UTC"))
        self.assertEqual(members[0]["ghi"].tolist(), [100] * 4)
        self.assertEqual(members[1]["ghi"].tolist(), [175] * 4)

    def test_ensemble_quantiles_use_whole_plant_for_each_member(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        member = pd.DataFrame(index=[now], data={"ghi": [100]})
        first = pd.DataFrame({"east": [100], "west": [300]}, index=[now + pd.Timedelta(minutes=7.5)])
        second = pd.DataFrame({"east": [300], "west": [100]}, index=first.index)
        with patch("forecast_band.predict", side_effect=[(None, first), (None, second)]):
            band = ensemble_range([member, member], "icon_d2", 15, now, {}, 10)
        self.assertEqual(band.members, 2)
        self.assertEqual(band.above.at[now, "east"], 80)
        self.assertEqual(band.above.at[now, "gesamt"], 0)

    def test_effective_d2_horizon_then_eu_bounds_centered_on_combined_forecast(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        stamps = pd.date_range(now + pd.Timedelta(minutes=15), periods=5, freq="15min")
        predicted = pd.DataFrame({"gesamt": [500, 300, 30, np.nan, 700]}, index=stamps)
        def band(model, step, members, index, lower, upper):
            return EnsembleBand(model, step, now, members,
                                pd.DataFrame({"gesamt": lower}, index=index),
                                pd.DataFrame({"gesamt": upper}, index=index))
        data = {"d2": band("icon_d2", 15, 20, stamps[:2], 100, 160),
                "eu": band("icon_eu", 60, 40, stamps[:4], 150, 200)}
        rows = [point.fields for point in points(predicted, now, data)]
        self.assertEqual([row["weather_model"] for row in rows], ["icon_d2", "icon_d2", "icon_eu"])
        self.assertEqual([(row["lower_w"], row["upper_w"]) for row in rows],
                         [(400, 660), (200, 460), (0, 230)])
        self.assertEqual(weather_choices("d2_eu"), ("d2", "eu"))
        self.assertEqual(weather_choices("auto"), ("ruc", "d2", "eu", "global"))
        self.assertEqual(weather_choices("auto_at")[:2], ("claef", "ruc"))
        self.assertEqual(weather_choices("auto_ch")[:2], ("ch1", "ch2"))
        self.assertEqual(points(predicted, now, {}), [])

    def test_d2_quantiles_use_future_points_on_the_forecast_grid(self):
        issued = pd.Timestamp("2026-06-15T12:00:00Z")
        stamps = pd.date_range(issued - pd.Timedelta(minutes=15), periods=4, freq="15min")
        member = pd.DataFrame({"ghi": [100] * len(stamps)}, index=stamps)
        centers = stamps + pd.Timedelta(minutes=7.5)
        east = pd.DataFrame({"east": [100., 100., 250., 400.], "west": [300.] * 4}, index=centers)
        west = pd.DataFrame({"east": [300., 300., 450., 600.], "west": [100.] * 4}, index=centers)
        with patch("forecast_band.predict", side_effect=[(None, east), (None, west)]), \
                patch.dict("forecast_band.FORECAST", weather_step=5, band_percentile=10):
            band = ensemble_range([member, member], "icon_d2", 15, issued, {}, 10)
            rows = d2_points(band)
        self.assertTrue(all(row.tags["model"] == "d2" for row in rows))
        first = int((issued + pd.Timedelta(minutes=5)).timestamp())
        self.assertEqual(min(row.timestamp for row in rows), first)
        row = next(row for row in rows if row.timestamp == first and row.tags["scope"] == "east")
        self.assertEqual((row.fields["lower_w"], row.fields["upper_w"]), (120., 280.))
        self.assertEqual(row.fields["issued_s"], int(issued.timestamp()))

    def test_ruc_bounds_follow_the_ruc_weather_and_fill_gaps_from_d2(self):
        now = pd.Timestamp("2026-06-15T10:00:00Z")
        stamps = pd.date_range(now + pd.Timedelta(minutes=15), periods=3, freq="15min")
        predicted = pd.DataFrame({"gesamt": [500, 300, 30]}, index=stamps)
        weather = pd.Series([RUC_MODEL, DWD_MODEL, RUC_MODEL], index=stamps)
        ruc = EnsembleBand("icon-d2-ruc-eps", 60, now, 20, predicted.iloc[:2], predicted.iloc[:2],
                           now - pd.Timedelta(hours=1))
        d2 = EnsembleBand("icon_d2", 15, now, 20, predicted, predicted)
        rows = {point.timestamp: point.fields["weather_model"]
                for point in points(predicted, now, {"ruc": ruc, "d2": d2}, weather)}
        self.assertEqual(list(rows.values()), ["icon-d2-ruc-eps", "icon_d2", "icon_d2"])

    def test_ruc_uses_differences_of_cumulative_radiation_and_skips_dark_hours(self):
        run = pd.Timestamp("2026-06-15T10:00:00Z")
        with patch("ruc_ensemble.cumulative_radiation", side_effect=lambda *args: args[3] * 100) as fetch:
            data = load_irradiation(run, np.array([3,4,5]), np.array([True,True,False]), "grid", 0)
        self.assertEqual(fetch.call_count, 20 * 2 * 3)
        self.assertEqual(data.shape, (20, 2, 3))
        np.testing.assert_array_equal(data[0, 0], [100, 100, 0])
