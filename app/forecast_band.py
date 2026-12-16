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

from climate_reference import has_climate
from data_sources import CFG, STRINGS, FORECAST, FORECAST_GRID, FORECAST_REQUIRED, TZ, WEATHER_COLUMNS, get_json, line, weather_params
import forecast_audit as audit
from output_config import ENSEMBLE_MEAN_LIVE, EXTENDED_LEADS, FORECAST_BOUNDS, SHORT_LEADS, WEATHER, WEATHER_LIVE
from pv_model import on_weather_grid, predict
from start_profile import cap_inverter_quantiles, limit_inverter_power
from weather_models import ENSEMBLE_API, MODELS, VARS, weather_choices
from weather_models.model import minimum_members
from weather_schedule import RUNS, plan_for

MAX_AGE = pd.Timedelta(hours=3)
BAND_CACHE = {}
QUARTER = pd.Timedelta(minutes=15)
GEOMETRIES = {row["id"]: row["geometry"] for row in STRINGS if "geometry" in row}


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
    member_counts: pd.Series | None = None

    def members_at(self, stamp):
        return self.members if self.member_counts is None else int(self.member_counts.loc[stamp])


def member_weather(block, step, expected_members=None):
    fields = VARS.split(",")
    first = fields[0]
    suffixes = sorted(k[len(first):] for k in block if k == first or k.startswith(first + "_member"))
    minimum = minimum_members(expected_members or len(suffixes))
    if len(suffixes) < minimum:
        raise ValueError("Zu wenige Ensemblemitglieder")
    frame = pd.DataFrame(block)
    frame.index = pd.to_datetime(frame.pop("time"), unit="s", utc=True) - pd.Timedelta(minutes=step)
    members = [frame.reindex(columns=[field + suffix for field in fields])
               .set_axis(list(WEATHER_COLUMNS.values()), axis=1).dropna(subset=FORECAST_REQUIRED)
               for suffix in suffixes]
    complete = pd.concat([pd.Series(1, index=member.index) for member in members], axis=1).count(axis=1)
    if not complete.ge(minimum).any():
        raise ValueError("Keine Ensembleintervalle mit genügend vollständigen Mitgliedern")
    # Solar radiation is the mean over the preceding interval.
    return [pd.concat([member.set_axis(member.index + offset * QUARTER) for offset in range(step // 15)])
            .sort_index() for member in members]


def ensemble_range(members, model, step, received, profile, percentile, *, run=None, published_members=None,
                   expected_members=None):
    power = []
    interval = pd.Timedelta(minutes=FORECAST["weather_step"])
    starts = [member.index for member in members if not member.empty]
    if not starts:
        raise ValueError("Ensemble deckt den Prognosezeitraum nicht ab")
    first = min(index.min() for index in starts)
    last = max(index.max() for index in starts)
    targets = pd.date_range(first.ceil(interval), last + QUARTER, freq=interval, inclusive="left")
    for member in members:
        if member.empty:
            continue
        midpoint = member.set_axis(member.index + QUARTER / 2)
        _, estimated = predict(midpoint, profile)
        estimate_total = estimated.sum(axis=1, min_count=estimated.shape[1])
        power.append(on_weather_grid(estimated.assign(gesamt=estimate_total), targets))
    estimated = np.stack([result.to_numpy() for result in power])
    complete = np.isfinite(estimated).all(axis=2)
    counts = complete.sum(axis=0)
    if published_members is None:
        usable = counts >= minimum_members(expected_members or len(members))
        if not usable.any():
            raise ValueError("Keine Ensembleintervalle mit genügend vollständigen Mitgliedern")
        estimates = estimated[:, usable]
        if complete[:, usable].all():
            low, high = np.percentile(estimates, [percentile, 100 - percentile], axis=0)
            mean = estimates.mean(axis=0)
        else:
            estimates = np.where(complete[:, usable, None], estimates, np.nan)
            low, high = np.nanpercentile(estimates, [percentile, 100 - percentile], axis=0)
            mean = np.nanmean(estimates, axis=0)
    else:
        if len(power) != 3:
            raise ValueError("Drei vollständige veröffentlichte Perzentilreihen erforderlich")
        usable = complete.all(axis=0)
        low, _, high = estimated[:, usable]
        mean = None
    if not usable.any():
        raise ValueError("Keine Ensembleintervalle mit genügend vollständigen Mitgliedern")
    schema = {"index": targets[usable], "columns": power[0].columns}
    return EnsembleBand(model, step, received, published_members or len(members),
                        pd.DataFrame(low, **schema), pd.DataFrame(high, **schema), run,
                        pd.DataFrame(mean, **schema) if mean is not None else None,
                        None if published_members is not None else pd.Series(counts[usable], index=targets[usable]))


def source_key(model, source):
    return model.key if source is model.ensemble else (model.key, source.name)


def refresh(now, profile, weather=None):
    stop = (now.tz_convert(TZ).normalize() + pd.DateOffset(days=FORECAST["weather_days"] + 1)).tz_convert("UTC")
    choices = weather_choices(FORECAST["weather_model"], FORECAST.get("weather_chain"))
    percentile = FORECAST["band_percentile"]
    available = {}
    params = weather_params()
    params.update(latitude=FORECAST_GRID["latitude"], longitude=FORECAST_GRID["longitude"],
                  elevation=FORECAST_GRID["elevation_m"], cell_selection="nearest", past_days=1)
    for selected in choices:
        model = MODELS[selected]
        for source in model.ensemble_sources:
            if source.fixed_percentile not in (None, percentile):
                continue
            if source.read is not None and (weather is None or not weather["weather_model"].eq(model.api_model).any()):
                continue
            try:
                band = current_band(read_band(now, stop, profile, weather, params, model, source, percentile),
                                    source, now)
                if band is not None:
                    available[source_key(model, source)] = band
                    if covers_weather(band, model, weather, now, stop):
                        break
            except (OSError, KeyError, ValueError) as error:
                audit.problem(f"weather_ensemble_{source.name}", error, now)
                logging.warning("Ensemble %s konnte nicht ausgewertet werden: %s", source.name, error)
    return available


def covers_weather(band, model, weather, now, stop):
    if weather is None:
        return True
    targets = pd.date_range(now.ceil(f'{FORECAST["weather_step"]}min'), stop,
                            freq=f'{FORECAST["weather_step"]}min', inclusive="left")
    centers = targets.floor("15min") + QUARTER / 2
    relevant = weather["weather_model"].reindex(centers).eq(model.api_model).to_numpy()
    return targets[relevant].isin(band.lower.index).all()


def read_band(now, stop, profile, weather, params, model, source, percentile):
    resolution = "minutely_15" if source.step == 15 else "hourly"
    days = min(model.max_days, FORECAST["weather_days"] + 2)
    if source.read is None:
        call = {**params, "models": source.name, "forecast_days": days, resolution: VARS + ",cloud_cover"}
    else:
        call = {key: params[key] for key in ("latitude", "longitude", "elevation")}

    def download():
        run = None
        if source.read is not None:
            members, raw, run = source.read(FORECAST_GRID, weather, now, stop, percentile)
        else:
            raw = get_json(ENSEMBLE_API, call, timeout=20)
            members = member_weather(raw[resolution], source.step, source.members)
        if not any((member.index >= now.floor("h")).any() for member in members):
            raise ValueError("Lauf deckt den aktuellen Prognosezeitraum nicht ab")
        signature = hashlib.sha256(json.dumps(raw.get(resolution, raw), sort_keys=True).encode()).hexdigest()
        return (members, raw, run, pd.Timestamp.now(tz="UTC")), signature, 0 if raw.get("incomplete") else None

    # A globally shared source, such as IFS 0.25°, needs only one raw API request.
    key = ("ensemble", source.name, tuple(sorted(call.items())))
    result = RUNS.latest(key, f"ensemble/{model.key}/{source.name}", plan_for(model, source), download)
    if result is None:
        return None
    members, raw, run, received = result
    climate_available = any(member["temp"].isna().any() for member in members) and has_climate(CFG)
    version = (received, profile.get("published"), percentile, climate_available)
    previous = BAND_CACHE.get(key)
    if previous is not None and previous[0] == version:
        return previous[1]
    members = [member.loc[(member.index >= now.floor("h")) & (member.index < stop)] for member in members]
    band = ensemble_range(members, source.name, source.step, received, profile, percentile, run=run,
                          published_members=source.members if source.fixed_percentile else None,
                          expected_members=source.members)
    audit.archive("weather_ensemble", f"{source.name}:{received.isoformat()}", received,
                  {"input": call, "response": raw, "members": band.members,
                   "source_step_min": band.step, "percentile": percentile,
                   "published_quantiles": source.fixed_percentile is not None},
                  band.lower.index.min(), band.lower.index.max())
    BAND_CACHE[key] = (version, band)
    return band


def current_band(band, source, now):
    if band is None or now - band.received > max(MAX_AGE, pd.Timedelta(hours=2*(source.update_hours or 0))):
        return None
    if band.run is not None and now - band.run > pd.Timedelta(hours=source.max_run_age_hours):
        return None
    return band


def active_bands(bands, now):
    return {
        key: band for model in MODELS.values() for source in model.ensemble_sources
        if (key := source_key(model, source)) in bands
        if (band := current_band(bands[key], source, now)) is not None
    }


def cap_live_mean(power):
    power = limit_inverter_power(power, GEOMETRIES)
    strings = list(GEOMETRIES)
    if strings and "gesamt" in power and all(scope in power for scope in strings):
        power["gesamt"] = power[strings].sum(axis=1, min_count=len(strings))
    return cap_inverter_quantiles(power, GEOMETRIES)


def mean_points(targets, now, bands, *, deterministic=None, weather_models=None, live_delta=None):
    """Choose the ensemble mean or the main run within each model in the chain."""
    remaining = targets[targets > now]
    measurement, model = ("ensemble_mean", "ens_mean") if live_delta is None else (ENSEMBLE_MEAN_LIVE, "ens_mean_live")
    points = []
    for key in weather_choices(FORECAST["weather_model"], FORECAST.get("weather_chain")):
        provider = MODELS[key]
        available = []
        for source in provider.ensemble_sources:
            band = current_band(bands.get(source_key(provider, source)), source, now)
            if band is None or band.mean is None:
                continue
            candidates = remaining
            if weather_models is not None:
                candidates = remaining[weather_models.reindex(remaining).eq(provider.api_model).to_numpy()]
            mean = band.mean.reindex(candidates).dropna()
            available.append((mean, {"weather_model": band.model, "weather_interval_min": band.step,
                                     "ensemble_issued_s": int((band.run or band.received).timestamp()),
                                     "ensemble_run_s": int(band.run.timestamp()) if band.run is not None else 0}, band))
            remaining = remaining.difference(mean.index)
        if deterministic is not None:
            selected = weather_models.reindex(remaining).eq(provider.api_model).to_numpy()
            main = deterministic.reindex(remaining[selected]).dropna(how="all")
            available.append((main, {"weather_model": provider.api_model, "weather_interval_min": provider.step,
                                     "ensemble_issued_s": 0, "ensemble_run_s": 0}, None))
            remaining = remaining.difference(main.index)
        for power, fields, band in available:
            if live_delta is not None:
                power = cap_live_mean((power + live_delta.reindex_like(power).fillna(0)).clip(lower=0))
            fields["issued_s"] = int(now.timestamp())
            for stamp, row in power.iterrows():
                row_fields = {**fields, "ensemble_members": band.members_at(stamp) if band is not None else 0}
                points.extend(line(measurement, {"scope": scope, "model": model}, {**row_fields, "w": float(value)}, stamp)
                              for scope, value in row.dropna().items())
        if remaining.empty:
            break
    return points


def points(predicted, now, bands, weather_models, *, live_delta=None):
    """Write quantiles for the matching ensemble or invalidate the previous value."""
    output_model = WEATHER if live_delta is None else WEATHER_LIVE
    predicted = predicted.loc[predicted.index > now]
    weather_models = weather_models.reindex(predicted.index)
    providers = {MODELS[key].api_model: MODELS[key]
                 for key in weather_choices(FORECAST["weather_model"], FORECAST.get("weather_chain"))}
    issued = int(now.timestamp())
    result = []
    for weather_model, stamps in weather_models.groupby(weather_models, sort=False):
        index = stamps.index
        power = predicted.loc[index]
        provider = providers.get(weather_model)
        limits = []
        for source in provider.ensemble_sources if provider is not None else ():
            band = current_band(bands.get(source_key(provider, source)), source, now)
            if band is None:
                continue
            lower = band.lower.reindex(index)
            upper = band.upper.reindex(index)
            if live_delta is not None:
                delta = live_delta.reindex_like(power).fillna(0)
                lower = cap_inverter_quantiles((lower + delta).clip(lower=0), GEOMETRIES)
                upper = cap_inverter_quantiles((upper + delta).clip(lower=0), GEOMETRIES)
            limits.append((band, lower, upper, lower.notna() & upper.notna()))
        for stamp, row in power.iterrows():
            for scope in row.dropna().index:
                fields = {"issued_s": issued, "ensemble_members": 0}
                for band, lower, upper, valid in limits:
                    if valid.at[stamp, scope]:
                        fields.update(lower_w=float(lower.at[stamp, scope]), upper_w=float(upper.at[stamp, scope]),
                                      percentile=FORECAST["band_percentile"], weather_model=band.model,
                                      weather_interval_min=band.step, ensemble_members=band.members_at(stamp),
                                      ensemble_issued_s=int((band.run or band.received).timestamp()))
                        break
                result.append(line(FORECAST_BOUNDS, {"scope": scope, "model": output_model}, fields, stamp))
    return result
