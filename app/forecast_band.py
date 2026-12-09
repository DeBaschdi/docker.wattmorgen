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

"""Ensemble-derived bounds for the combined and weather-only PV forecasts."""
from dataclasses import dataclass
import logging

import numpy as np
import pandas as pd

from data_sources import FORECAST, FORECAST_GRID, TZ, WEATHER_COLUMNS, get_json, line, weather_params
import forecast_audit as audit
from pv_model import on_index, predict
from weather_models import ENSEMBLE_API, MODELS, VARS, weather_choices

SHORT_LEADS = (5, 10, 15, 30)
EXTENDED_LEADS = (60, 180, 360, 720, 1440, 2880, 5760, 8640)
MAX_AGE = pd.Timedelta(hours=3)
QUARTER = pd.Timedelta(minutes=15)


@dataclass(frozen=True)
class EnsembleBand:
    model: str
    step: int
    received: pd.Timestamp
    members: int
    below: pd.DataFrame
    above: pd.DataFrame
    run: pd.Timestamp | None = None
    lower: pd.DataFrame | None = None
    upper: pd.DataFrame | None = None


def member_weather(block, step):
    fields = VARS.split(",")
    first = fields[0]
    suffixes = sorted(k[len(first):] for k in block if k == first or k.startswith(first + "_member"))
    if len(suffixes) < 2:
        raise ValueError("Zu wenige Ensemblemitglieder")
    frame = pd.DataFrame(block)
    frame.index = pd.to_datetime(frame.pop("time"), unit="s", utc=True) - pd.Timedelta(minutes=step)
    columns = [field + suffix for suffix in suffixes for field in fields]
    frame = frame[columns].dropna()
    if frame.empty:
        raise ValueError("Keine vollständigen Ensembleintervalle")
    # Radiation is the mean over the preceding interval. Retain the hour's
    # mean when evaluating hourly products at the four quarter-hour midpoints.
    quarters = pd.concat([frame.set_axis(frame.index + offset * QUARTER) for offset in range(step // 15)]).sort_index()
    return [quarters[[field + suffix for field in fields]].set_axis(
        [WEATHER_COLUMNS[field] for field in fields], axis=1) for suffix in suffixes]


def ensemble_range(members, model, step, received, profile, percentile, *, run=None, published_members=None):
    power = []
    for member in members:
        midpoint = member.set_axis(member.index + QUARTER / 2)
        _, estimated = predict(midpoint, profile)
        estimate_total = estimated.sum(axis=1, min_count=estimated.shape[1])
        power.append(estimated.assign(gesamt=estimate_total).set_axis(member.index))
    estimated = np.stack([result.to_numpy() for result in power])
    if published_members is None:
        low, middle, high = np.percentile(estimated, [percentile, 50, 100 - percentile], axis=0)
    else:
        low, middle, high = estimated
    schema = {"index": power[0].index, "columns": power[0].columns}
    lower = upper = None
    if model == MODELS["d2"].ensemble.name:
        # Match the deterministic D2 series: calculate power at interval midpoints,
        # then sample each member on the configured output grid before taking quantiles.
        midpoints = power[0].index + QUARTER / 2
        interval = pd.Timedelta(minutes=FORECAST["weather_step"])
        start = max(received.floor(interval) + interval, midpoints[0].ceil(interval))
        targets = pd.date_range(start, midpoints[-1], freq=interval, inclusive="left")
        coverage = midpoints.get_indexer(targets, method="nearest", tolerance=QUARTER / 2) >= 0
        targets = targets[coverage]
        if not targets.empty:
            samples = np.stack([on_index(member.set_axis(midpoints), targets).to_numpy() for member in power])
            d2_low, d2_high = np.percentile(samples, [percentile, 100 - percentile], axis=0)
            lower = pd.DataFrame(d2_low, index=targets, columns=power[0].columns)
            upper = pd.DataFrame(d2_high, index=targets, columns=power[0].columns)
    return EnsembleBand(model, step, received, published_members or len(members),
                        pd.DataFrame(np.maximum(middle - low, 0), **schema),
                        pd.DataFrame(np.maximum(high - middle, 0), **schema), run, lower, upper)


def refresh(now, profile, weather=None):
    stop = (now.tz_convert(TZ).normalize() + pd.DateOffset(days=FORECAST["weather_days"] + 1)).tz_convert("UTC")
    choices = dict.fromkeys((*weather_choices(FORECAST["weather_model"]), "d2"))
    percentile = FORECAST["band_percentile"]
    bands = {}
    params = weather_params()
    params.update(latitude=FORECAST_GRID["latitude"], longitude=FORECAST_GRID["longitude"],
                  elevation=FORECAST_GRID["elevation_m"], cell_selection="nearest",
                  past_days=1)
    for selected in choices:
        model = MODELS[selected]
        source = model.ensemble
        if source is None or source.fixed_percentile not in (None, percentile):
            continue
        resolution = "minutely_15" if source.step == 15 else "hourly"
        days = min(model.max_days, FORECAST["weather_days"] + 2)
        call = {**params, "models": source.name, "forecast_days": days, resolution: VARS + ",cloud_cover"}
        run = None
        try:
            if source.read is not None:
                if weather is None or not weather["weather_model"].eq(model.api_model).any():
                    continue
                members, raw, run = source.read(FORECAST_GRID, weather, now, stop, percentile)
                call = {key: params[key] for key in ("latitude", "longitude", "elevation")}
            else:
                raw = get_json(ENSEMBLE_API, call, timeout=20)
                members = member_weather(raw[resolution], source.step)
            received = pd.Timestamp.now(tz="UTC")
            members = [member.loc[(member.index >= now.floor("h")) & (member.index < stop)] for member in members]
            if members[0].empty:
                raise ValueError("Lauf deckt den aktuellen Prognosezeitraum nicht ab")
            band = ensemble_range(members, source.name, source.step, received, profile, percentile, run=run,
                                  published_members=source.members if source.fixed_percentile else None)
            audit.archive("weather_ensemble", f"{source.name}:{received.isoformat()}", received,
                          {"input": call, "response": raw, "members": band.members,
                           "source_step_min": band.step, "percentile": percentile,
                           "published_quantiles": source.fixed_percentile is not None},
                          band.below.index.min(), band.below.index.max())
            bands[selected] = band
        except (OSError, KeyError, ValueError) as error:
            audit.problem(f"weather_ensemble_{source.name}", error, now)
            logging.warning("Ensemble %s konnte nicht ausgewertet werden: %s", source.name, error)
            continue
    return bands


def bound_points(lower, upper, band, issued, model):
    available = lower.notna() & upper.notna()
    return [
        line("forecast_band", {"scope": scope, "model": model},
             {"lower_w": float(lower.at[stamp, scope]), "upper_w": float(upper.at[stamp, scope]),
              "percentile": FORECAST["band_percentile"], "issued_s": int(issued.timestamp()),
              "weather_model": band.model, "weather_interval_min": band.step,
              "ensemble_members": band.members,
              "ensemble_issued_s": int((band.run or band.received).timestamp())}, stamp)
        for stamp, row in available.iterrows()
        for scope in row.index[row]
    ]


def d2_points(band):
    """Write the D2 ensemble's own quantiles, without recentering them."""
    if band is None or band.lower is None or band.upper is None:
        return []
    future = band.lower.index > band.received.floor("min")
    return bound_points(band.lower.loc[future], band.upper.loc[future], band, band.received, "d2")


def points(predicted, now, bands, weather_models=None):
    """Center the ensemble deviations on the combined forecast."""
    remaining = predicted.index[predicted.index > now.floor("min")]
    result = []
    ordered = [choice for choice in weather_choices(FORECAST["weather_model"]) if choice in bands]
    available_bands = [(MODELS[choice], bands[choice]) for choice in ordered]
    # Prefer the ensemble matching the weather at each point, then use an
    # available ensemble from the selected chain for remaining intervals.
    passes = [(model, band, exact) for exact in ((True, False) if weather_models is not None else (False,))
              for model, band in available_bands if exact or model.ensemble.fallback]
    for model, band, exact in passes:
        source = model.ensemble
        if (now - band.received > MAX_AGE or
                (band.run is not None and now - band.run > pd.Timedelta(hours=source.max_run_age_hours))):
            continue
        candidates = remaining
        if exact:
            candidates = remaining[weather_models.reindex(remaining).eq(model.api_model)]
        offset = band.below.index.get_indexer(candidates, method="pad", tolerance=QUARTER-pd.Timedelta(seconds=1))
        selected = candidates[offset >= 0]
        if selected.empty:
            continue
        source = band.below.index[offset[offset >= 0]]
        below = band.below.loc[source].set_axis(selected)
        above = band.above.loc[source].set_axis(selected)
        power = predicted.loc[selected]
        lower = (power - below).clip(lower=0)
        upper = power + above
        result.extend(bound_points(lower, upper, band, now, "prognose"))
        remaining = remaining.difference(selected)
    return result
