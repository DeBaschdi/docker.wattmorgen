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

"""Project direct and diffuse irradiance onto each roof."""
import numpy as np
import pandas as pd
from pvlib import irradiance, pvsystem, temperature
from scipy.ndimage import convolve1d

QUARTERS = 96
MINUTES_PER_QUARTER = 15
CALENDAR_DAYS = 366


def support_grid(samples, *, radius=21):
    """Use separately covered observation dates to weigh each solar quarter."""
    by_slot = samples.assign(quarter=samples["minute"] // MINUTES_PER_QUARTER)
    counts = by_slot.groupby(["calendar_day", "date", "quarter"])["minute"].nunique()
    covered = counts[counts.ge(6)].groupby(level=["calendar_day", "quarter"]).size()
    grid = np.zeros((CALENDAR_DAYS, QUARTERS))
    days, quarters = covered.index.get_level_values(0), covered.index.get_level_values(1)
    grid[days, quarters] = covered.to_numpy()
    # Three well-covered observations in the vicinity support the learned
    # profile. The tapered seasonal window and time filter soften boundaries.
    days_away = np.arange(-radius, radius+1)
    seasonal = (1 - abs(days_away) / (radius+1)) ** 2
    coverage = convolve1d(grid, seasonal, axis=0, mode="wrap")
    coverage = np.clip(coverage / 3, 0, 1)
    return np.rint(convolve1d(coverage, [.15, .7, .15], axis=1, mode="nearest") * 100).astype(np.uint8)


def roof_conditions(sun, roof, radiation, ambient, wind):
    components = irradiance.get_total_irradiance(
        roof["tilt"], roof["azimuth"], sun["apparent_zenith"], sun["azimuth"],
        radiation["dni"].clip(lower=0), radiation["ghi"].clip(lower=0),
        radiation["dhi"].clip(lower=0))
    poa = components["poa_global"].clip(lower=0)
    cell = temperature.faiman(poa, ambient, wind)
    return poa, components["poa_direct"], cell


def coefficient(roof):
    return roof.get("temperature_coefficient_pct", -.4) / 100


def thermal_factor(sun, roof, radiation, ambient, wind):
    _, _, cell = roof_conditions(sun, roof, radiation, ambient, wind)
    return 1 + coefficient(roof) * (cell-25)


def inverter_groups(parameters):
    groups = {}
    for scope, roof in parameters.items():
        if group := roof.get("inverter"):
            _, scopes = groups.setdefault(group, (roof["ac_limit_w"], []))
            scopes.append(scope)
    return groups.values()


def limit_inverter_power(power, parameters):
    """Scale simultaneous string output to its shared AC limit."""
    result = power.copy()
    for watts, scopes in inverter_groups(parameters):
        active = [scope for scope in scopes if scope in result]
        if not active:
            continue
        total = result[active].sum(axis=1, min_count=1)
        scale = watts / total.clip(lower=watts)
        result[active] = result[active].mul(scale, axis=0)
    return result


def cap_inverter_quantiles(power, parameters):
    """Cap each quantile with its own feasible electrical ceiling."""
    result = power.copy()
    groups = inverter_groups(parameters)
    for watts, scopes in groups:
        active = [scope for scope in scopes if scope in result]
        result[active] = result[active].clip(upper=watts)
    if "gesamt" in result and parameters and all(roof.get("inverter") for roof in parameters.values()):
        result["gesamt"] = result["gesamt"].clip(upper=sum(watts for watts, _ in groups))
    return result


def physical_components(sun, position, parameters, weather=None, *, clip_inverter=True,
                        clear_weather=None, fallback_temperature=20):
    """Return direct and diffuse electrical power, including reflected light."""
    radiation = position.get_clearsky(sun.index, solar_position=sun) if weather is None else weather
    if weather is None:
        ambient, wind = (20, 1) if clear_weather is None else (clear_weather["temp"], clear_weather["wind"])
    else:
        ambient = weather["temp"].fillna(fallback_temperature)
        wind = weather["wind"].fillna(1).clip(lower=0)
    power = {}
    beam_fraction = {}
    for scope, roof in parameters.items():
        poa, direct, cell = roof_conditions(sun, roof, radiation, ambient, wind)
        dc = pvsystem.pvwatts_dc(poa, cell, roof["kwp"] * 1000, coefficient(roof))
        power[scope] = (.96 * dc).clip(lower=0).where(sun["elevation"] > 0, 0)
        beam_fraction[scope] = direct.div(
            poa.where(poa > 0)).fillna(0).clip(0, 1)
    result = pd.DataFrame(power, index=sun.index)
    if clip_inverter:
        result = limit_inverter_power(result, parameters)
    beam = result * pd.DataFrame(beam_fraction, index=sun.index)
    return beam, result - beam


def physical_power(sun, position, parameters, weather=None):
    """Return total calculated power on each roof."""
    beam, diffuse = physical_components(sun, position, parameters, weather)
    return beam + diffuse
