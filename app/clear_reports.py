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

"""Persist operator confirmations of clear site weather."""
from datetime import UTC, date, datetime, time, timedelta
from contextlib import contextmanager
import json
import math
import os
from uuid import uuid4
from zoneinfo import ZoneInfo


FILENAME = "clear-reports.json"
INVALID_STATE = "Gespeicherte Schönwettermeldungen sind beschädigt. Prüfe die Datei clear-reports.json."


def read_report_state(directory):
    try:
        data = json.loads((directory / FILENAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError:
        raise ValueError(INVALID_STATE) from None
    if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not isinstance(data.get("reports"), dict):
        raise ValueError(INVALID_STATE)
    for day, stop in data["reports"].items():
        try:
            if date.fromisoformat(day).isoformat() != day or datetime.fromisoformat(stop).utcoffset() is None:
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError(INVALID_STATE) from None
    return data


@contextmanager
def locked_report_state(directory):
    """Order forecast profile publication and report edits across processes."""
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "report.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def load_reports(directory):
    return read_report_state(directory).get("reports", {})


def report_rows(reports):
    return [{"day": day, "through": reports[day]} for day in sorted(reports, reverse=True)]


def measured_preview(config, source, day, through):
    """Align the observed PV minute series to the preview's exact UTC instants."""
    from shade_profile import preview_times
    from settings import influx_query, quoted, tag_filter

    times = preview_times(day, config["timezone"])
    if times.empty or "db" not in source:
        return []
    start = int(times[0].timestamp())
    end = int(datetime.fromisoformat(through).timestamp())
    if end <= start:
        return [None] * len(times)
    where = f"time >= {start}s AND time < {end}s"
    if tag := tag_filter(source):
        where += " AND " + tag
    unit = 1000 if source["unit"] == "kW" else 1
    statement = (f'SELECT mean({quoted(source["field"])}) FROM {quoted(source["measurement"])} '
                 f"WHERE {where} GROUP BY time(1m) fill(none)")
    data = influx_query(config["influx"], statement, db=source["db"], precision="s", timeout=10)
    values = {int(stamp): round(float(value) * unit, 1)
              for series in data for stamp, value in series["values"]
              if isinstance(value, (int, float)) and math.isfinite(value)}
    return [values.get(int(stamp.timestamp())) for stamp in times]


def report_projection(config, source, profile, day, through):
    """Estimate the local shape adjustment using only this date's PV measurements."""
    import numpy as np
    import pandas as pd
    import pvlib

    from climate_reference import local_weather
    from clear_report_projection import project_clear_report
    from manual_shade import archive_thermal_inputs, fitting_weather, thermal_certainty
    from settings import influx_query, quoted
    from shade_profile import learned_power, model_entries, power_curves, preview_times
    from shade_settings import site_directory
    from solar_training_windows import direct_exposure
    from start_profile import thermal_factor
    from training_quality import QUARTER_LIMIT

    zone = config["timezone"]
    times = preview_times(day, zone)
    measured = measured_preview(config, source, day, through)
    rating = source["geometry"]["kwp"] * 1000
    power = pd.Series(measured, index=times, dtype=float)
    quarter = times.floor("15min")
    valid_power = power.between(0, rating * QUARTER_LIMIT, inclusive="right")
    valid = valid_power & valid_power.groupby(quarter).transform("sum").ge(6)

    if limit := source.get("inverter_limit_w"):
        start, stop = int(times[0].timestamp()), int(datetime.fromisoformat(through).timestamp())
        statement = (f'SELECT max({quoted(source["ac_field"])}) FROM {quoted(source["ac_measurement"])} '
                     f"WHERE time >= {start}s AND time < {stop}s GROUP BY time(15m) fill(none)")
        result = influx_query(config["influx"], statement, db=source["db"], precision="s", timeout=10)
        allowed = {stamp for series in result for stamp, value in series["values"]
                   if isinstance(value, (int, float)) and abs(value) < limit * .975}
        valid &= quarter.isin(pd.to_datetime(list(allowed), unit="s", utc=True))

    position = pvlib.location.Location(config["latitude"], config["longitude"], tz="UTC",
                                       altitude=config["elevation_m"])
    sun = position.get_solarposition(times + pd.Timedelta(seconds=30))
    exposed = direct_exposure(sun, position, {source["id"]:source["geometry"]},
                              terrain_horizon=config.get("terrain_horizon"))
    valid &= exposed[source["id"]].to_numpy()
    scope = source["id"]
    models = model_entries(config, profile)
    model = models[scope]
    tiles = model.get("tiles", {})
    grid_sun = position.get_solarposition(times)
    terrain = config.get("terrain_horizon")
    def climate(index):
        return local_weather(index, config)

    state = site_directory(config) if "influx" in config else None
    options = {"terrain_horizon": terrain, "climate": climate, "manual_context": (config, state),
               "overrides": config.get("shade_overrides"), "periods": config.get("shade_periods")}
    before, _, _, _ = power_curves(grid_sun, models, position, zone, **options)
    before = before[scope].clip(lower=0, upper=source.get("inverter_limit_w"))
    reference = before.to_numpy()
    roof = model["geometry"]
    clear = position.get_clearsky(times, solar_position=grid_sun)
    reference_weather = climate(times)
    reference_factor = thermal_factor(grid_sun, roof, clear, reference_weather.temp, reference_weather.wind).to_numpy()
    if "power_w" in tiles:
        reference = learned_power(grid_sun, np.asarray(tiles["power_w"]), position, zone, tiles.get("twilight_w"))
        if model.get("temperature_normalized"):
            reference = reference * reference_factor
    matched_sun = sun.loc[valid.to_numpy()]
    projected = power.to_numpy(copy=True)
    certainty = np.ones(len(times))
    if not matched_sun.empty:
        archive = archive_thermal_inputs(matched_sun.index, state)
        radiation, thermal = fitting_weather(position, matched_sun, config, state, archive=archive)
        observed_factor = thermal_factor(matched_sun, roof, radiation, thermal.temp, thermal.wind).to_numpy()
        projected[valid] *= np.divide(reference_factor[valid], observed_factor, out=np.ones(len(observed_factor)),
                                      where=(observed_factor >= .65) & (observed_factor <= 1.4))
        certainty[valid] = thermal_certainty(thermal)
    adjusted, used = project_clear_report(reference, projected, valid.to_numpy(), certainty=certainty)
    after, _, _, _ = power_curves(grid_sun, models, position, zone, **options,
                                  report_preview={scope: np.asarray(adjusted) - reference})
    after = after[scope].clip(lower=0, upper=source.get("inverter_limit_w")).round(1)
    labels = times.tz_convert(zone).strftime("%H:%M")
    return {
        "curve": [[label, old, new] for label, old, new in zip(labels, before.round(1), after)],
        "measured": measured,
        "quarters": len(quarter[used].unique()),
    }


def change_reports(state, body, config, now):
    """Apply one confirmed date or undo and allocate a durable revision for training."""
    reports = state.get("reports", {}).copy()
    if "remove" in body:
        try:
            day = date.fromisoformat(body["remove"]).isoformat()
        except (TypeError, ValueError):
            raise ValueError("Ungültiges Datum der Schönwettermeldung.") from None
        reports.pop(day, None)
    else:
        if body.get("day") not in ("today", "yesterday"):
            raise ValueError("Wähle heute oder gestern für die Schönwettermeldung.")
        if body.get("confirmed") is not True:
            raise ValueError("Bestätige die Wetterbedingungen für den gewählten Tag.")
        zone = ZoneInfo(config["timezone"])
        today = now.astimezone(zone).date()
        if body["day"] == "today":
            reported = today
            through = now.astimezone(UTC)
            through = through.replace(minute=through.minute // 15 * 15, second=0, microsecond=0)
            if through.astimezone(zone).date() != reported:
                raise ValueError("Für heute ist noch keine vollständige Viertelstunde vergangen.")
        else:
            reported = today - timedelta(days=1)
            through = datetime.combine(today, time.min, tzinfo=zone).astimezone(UTC)
        if reported < date.fromisoformat(config["train_from"]):
            raise ValueError("Der gemeldete Tag liegt vor dem Beginn der PV-Historie.")
        day = reported.isoformat()
        through = through.isoformat()
        if day not in reports or reports[day] < through:
            reports[day] = through
    if reports == state.get("reports", {}):
        return state
    return {"id": uuid4().hex, "updated": now.astimezone(UTC).isoformat(), "reports": reports}

