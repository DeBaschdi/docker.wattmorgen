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

"""Ensemble PV means and bounds for the configured weather models."""
from dataclasses import dataclass
import hashlib
import json
import logging

import numpy as np
import pandas as pd

from data_sources import FORECAST, FORECAST_GRID, TZ, WEATHER_COLUMNS, get_json, line, weather_params
import forecast_audit as audit
from output_config import ENSEMBLE_MEAN_LIVE, EXTENDED_LEADS, FORECAST_BOUNDS, SHORT_LEADS, WEATHER, WEATHER_LIVE
from pv_model import on_weather_grid, predict
from weather_models import ENSEMBLE_API, MODELS, VARS, weather_choices
from weather_schedule import RUNS, plan_for

MAX_AGE = pd.Timedelta(hours=3)
BAND_CACHE = {}
QUARTER = pd.Timedelta(minutes=15)


@dataclass(frozen=True)
class EnsembleBand:
    model: str
    step: int
    received: pd.Timestamp
    members: int
    lower: pd.DataFrame
    upper: pd.DataFrame
    run: pd.Timestamp | None = None
    mean: pd.DataFrame | None = None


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
    interval = pd.Timedelta(minutes=FORECAST["weather_step"])
    starts = members[0].index
    targets = pd.date_range(starts[0].ceil(interval), starts[-1] + QUARTER,
                            freq=interval, inclusive="left")
    for member in members:
        midpoint = member.set_axis(member.index + QUARTER / 2)
        _, estimated = predict(midpoint, profile)
        estimate_total = estimated.sum(axis=1, min_count=estimated.shape[1])
        power.append(on_weather_grid(estimated.assign(gesamt=estimate_total), targets))
    estimated = np.stack([result.to_numpy() for result in power])
    if published_members is None:
        low, high = np.percentile(estimated, [percentile, 100 - percentile], axis=0)
    else:
        low, _, high = estimated
    schema = {"index": targets, "columns": power[0].columns}
    return EnsembleBand(model, step, received, published_members or len(members),
                        pd.DataFrame(low, **schema), pd.DataFrame(high, **schema), run,
                        pd.DataFrame(estimated.mean(axis=0), **schema) if published_members is None else None)


def refresh(now, profile, weather=None):
    stop = (now.tz_convert(TZ).normalize() + pd.DateOffset(days=FORECAST["weather_days"] + 1)).tz_convert("UTC")
    choices = weather_choices(FORECAST["weather_model"], FORECAST.get("weather_chain"))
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
        if source.read is not None:
            if weather is None or not weather["weather_model"].eq(model.api_model).any():
                continue
            call = {key: params[key] for key in ("latitude", "longitude", "elevation")}

        def download():
            run = None
            if source.read is not None:
                members, raw, run = source.read(FORECAST_GRID, weather, now, stop, percentile)
            else:
                raw = get_json(ENSEMBLE_API, call, timeout=20)
                members = member_weather(raw[resolution], source.step)
            if not members or not any(stamp >= now.floor("h") for stamp in members[0].index):
                raise ValueError("Lauf deckt den aktuellen Prognosezeitraum nicht ab")
            signature = hashlib.sha256(json.dumps(raw.get(resolution, raw), sort_keys=True).encode()).hexdigest()
            return (members, raw, run, pd.Timestamp.now(tz="UTC")), signature, 0 if raw.get("incomplete") else None

        key = ("ensemble", selected, tuple(sorted(call.items())))
        try:
            result = RUNS.latest(key, f"ensemble/{selected}", plan_for(model, source), download)
            if result is None:
                continue
            members, raw, run, received = result
            version = (received, profile.get("published"), percentile)
            if BAND_CACHE.get(key) == version:
                continue
            members = [member.loc[(member.index >= now.floor("h")) & (member.index < stop)] for member in members]
            if members[0].empty:
                continue
            band = ensemble_range(members, source.name, source.step, received, profile, percentile, run=run,
                                  published_members=source.members if source.fixed_percentile else None)
            audit.archive("weather_ensemble", f"{source.name}:{received.isoformat()}", received,
                          {"input": call, "response": raw, "members": band.members,
                           "source_step_min": band.step, "percentile": percentile,
                           "published_quantiles": source.fixed_percentile is not None},
                          band.lower.index.min(), band.lower.index.max())
            BAND_CACHE[key] = version
            bands[selected] = band
        except (OSError, KeyError, ValueError) as error:
            audit.problem(f"weather_ensemble_{source.name}", error, now)
            logging.warning("Ensemble %s konnte nicht ausgewertet werden: %s", source.name, error)
            continue
    return bands


def current_band(band, source, now):
    if band is None or source is None or now - band.received > max(MAX_AGE, pd.Timedelta(hours=2*(source.update_hours or 0))):
        return None
    if band.run is not None and now - band.run > pd.Timedelta(hours=source.max_run_age_hours):
        return None
    return band


def mean_points(targets, now, bands, *, deterministic=None, weather_models=None, live_delta=None):
    """Choose the ensemble mean or the main run within each model in the chain."""
    remaining = targets[targets > now]
    measurement, model = ("ensemble_mean", "ens_mean") if live_delta is None else (ENSEMBLE_MEAN_LIVE, "ens_mean_live")
    points = []
    for key in weather_choices(FORECAST["weather_model"], FORECAST.get("weather_chain")):
        provider = MODELS[key]
        band = current_band(bands.get(key), provider.ensemble, now)
        available = []
        if band is not None and band.mean is not None:
            candidates = remaining
            if weather_models is not None:
                candidates = remaining[weather_models.reindex(remaining).eq(provider.api_model).to_numpy()]
            mean = band.mean.reindex(candidates).dropna()
            available.append((mean, {"weather_model": band.model, "weather_interval_min": band.step,
                                     "ensemble_members": band.members,
                                     "ensemble_issued_s": int((band.run or band.received).timestamp()),
                                     "ensemble_run_s": int(band.run.timestamp()) if band.run is not None else 0}))
            remaining = remaining.difference(mean.index)
        if deterministic is not None:
            selected = weather_models.reindex(remaining).eq(provider.api_model).to_numpy()
            main = deterministic.reindex(remaining[selected]).dropna(how="all")
            available.append((main, {"weather_model": provider.api_model, "weather_interval_min": provider.step,
                                     "ensemble_members": 0, "ensemble_issued_s": 0, "ensemble_run_s": 0}))
            remaining = remaining.difference(main.index)
        for power, fields in available:
            if live_delta is not None:
                power = (power + live_delta.reindex_like(power).fillna(0)).clip(lower=0)
            fields["issued_s"] = int(now.timestamp())
            points.extend(line(measurement, {"scope": scope, "model": model}, {**fields, "w": float(value)}, stamp)
                          for stamp, row in power.iterrows() for scope, value in row.dropna().items())
        if remaining.empty:
            break
    return points


def points(predicted, now, bands, weather_models, *, live_delta=None):
    """Write the ensemble quantiles with the optional inverter adjustment."""
    model = WEATHER if live_delta is None else WEATHER_LIVE
    predicted = predicted.loc[predicted.index > now]
    weather_models = weather_models.reindex(predicted.index)
    available_bands = {MODELS[key].api_model: (MODELS[key].ensemble, bands[key])
                       for key in weather_choices(FORECAST["weather_model"], FORECAST.get("weather_chain")) if key in bands}
    result = []
    for weather_model, stamps in weather_models.groupby(weather_models, sort=False):
        index = stamps.index
        power = predicted.loc[index]
        source, band = available_bands.get(weather_model, (None, None))
        band = current_band(band, source, now)
        if band is not None:
            lower = band.lower.reindex(index)
            upper = band.upper.reindex(index)
            if live_delta is not None:
                delta = live_delta.reindex_like(power)
                lower = (lower + delta).clip(lower=0)
                upper = (upper + delta).clip(lower=0)
            valid = lower.notna() & upper.notna()
        for stamp, row in power.iterrows():
            for scope in row.dropna().index:
                # A duplicate InfluxDB point merges fields. The zero count hides
                # older bounds when the new weather has no matching ensemble.
                fields = {"issued_s": int(now.timestamp()), "ensemble_members": 0}
                if band is not None and valid.at[stamp, scope]:
                    fields.update(lower_w=float(lower.at[stamp, scope]), upper_w=float(upper.at[stamp, scope]),
                                  percentile=FORECAST["band_percentile"], weather_model=band.model,
                                  weather_interval_min=band.step, ensemble_members=band.members,
                                  ensemble_issued_s=int((band.run or band.received).timestamp()))
                result.append(line(FORECAST_BOUNDS, {"scope": scope, "model": model}, fields, stamp))
    return result
