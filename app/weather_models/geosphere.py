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

"""GeoSphere Austria forecast and published C-LAEF radiation quantiles."""
from .model import EnsembleSource, WeatherModel

ENSEMBLE_POINT = "https://dataset.api.hub.geosphere.at/v1/timeseries/forecast/ensemble-v2-1h-1km"
FIELDS = ("ssrd_p10", "ssrd_p50", "ssrd_p90")


def radiation_quantiles(grid, weather, now, stop, percentile):
    import pandas as pd
    from pvlib.irradiance import erbs

    from data_sources import get_json
    from pv_model import sun_data

    query = {"lat_lon": f'{grid["latitude"]},{grid["longitude"]}', "parameters": ",".join(FIELDS)}
    response = get_json(ENSEMBLE_POINT, query, timeout=15)
    run = pd.Timestamp(response["reference_time"])
    quarter = pd.Timedelta(minutes=15)
    base = weather.loc[weather["weather_model"].eq("geosphere_claef_austria"), ["temp", "wind"]].copy()
    base.index -= quarter / 2
    base = base.loc[(base.index >= now.floor("h")) & (base.index < stop)]
    values = response["features"][0]["properties"]["parameters"]
    ends = pd.to_datetime(response["timestamps"], utc=True)
    irradiance = pd.DataFrame({field: values[field]["data"] for field in FIELDS}, index=ends).dropna()
    radiation = irradiance.reindex(base.index.floor("h") + pd.Timedelta(hours=1)).set_axis(base.index).dropna()
    if radiation.empty:
        raise ValueError("Keine passenden C-LAEF-Strahlungsperzentile")
    zenith = sun_data(radiation.index + quarter / 2)["zenith"].to_numpy()
    samples = []
    for field in FIELDS:
        ghi = radiation[field].clip(lower=0).to_numpy()
        parts = erbs(ghi=ghi, zenith=zenith, datetime_or_doy=radiation.index + quarter / 2)
        samples.append(base.loc[radiation.index].assign(
            ghi=ghi, dni=parts["dni"].to_numpy(), dhi=parts["dhi"].to_numpy()))
    return samples, {"request": query, "response": response, "source": ENSEMBLE_POINT}, run


MODELS = (
    WeatherModel("claef", "C-LAEF AlpeAdria", "geosphere_claef_austria", 60, 4, 1, 60, 3,
                 EnsembleSource("geosphere_claef_eps_p10_p90", 60, 17, read=radiation_quantiles,
                                fixed_percentile=10, max_run_age_hours=12),
                 availability=("GeoSphere liefert Globalstrahlung und feste P10/P50/P90. Direkt- und Diffusstrahlung werden daraus berechnet.",
                               "GeoSphere provides global irradiance and fixed P10/P50/P90. Direct and diffuse radiation are derived from it.")),
)
