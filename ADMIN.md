<!--
Copyright (C) 2026 Bastian Kleinschmidt
SPDX-License-Identifier: AGPL-3.0-only

This file is part of Wattmorgen.

Wattmorgen is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as published by
the Free Software Foundation, version 3 of the License.

Wattmorgen is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with Wattmorgen. If not, see <https://www.gnu.org/licenses/>.
-->

# Wattmorgen administration guide

[Deutsch](ADMIN_de.md)

[Setup](#setup) · [Restore](#restoring-the-state-volume) · [Training](#how-the-first-clear-sky-profile-is-learned) · [Forecasts](#forecast-horizons) · [InfluxDB](#influxdb-output) · [Grafana](#grafana-and-forecast-evaluation) · [Troubleshooting](#troubleshooting)

## Running the container

Before updating the image, back up the entire volume or host directory mounted at `/state`. It contains the site configuration, InfluxDB credentials, trained profiles, manual shade corrections and the audit archive. Store the backup where access is restricted. You can briefly stop the service to make a consistent copy. InfluxDB stores the measurements separately.

To update an install that uses a rolling tag, run `docker compose pull` followed by `docker compose up -d`. For a pinned install, choose the new tag in `PV_IMAGE` first. Keep the Compose project name or the mounted appdata path so Wattmorgen can reuse its state. Local build instructions are in the [development guide](DEVELOPMENT.md#3-running-and-debugging-locally).

At startup, the container sets the owner of the state directory to `USER_ID:GROUP_ID` and runs the Python service with those IDs. Before changing IDs, make sure the new user can access existing files and subdirectories. When using Docker's `--user` option, prepare the volume for those IDs before starting. The standard IDs are `10001:10001`.

`TIMEZONE` sets the container's time zone and the default for new sites in the setup interface. Saved sites use their own time zone for calendar days and shade corrections. If `PV_TIMEZONE` is set, it takes precedence as the site default.

### Restoring the state volume

1. Stop Wattmorgen. Keep the existing volume or directory available for rollback. Locate the backup of `/state` and the saved Docker settings, including the image tag, user and group IDs, and any separate password file.
2. Restore the backup into an empty volume or host directory. The root must contain `config.json` and, for an existing trained installation, the `sites/` directory. Mount that root as `/state`. In Unraid, change the host path for `/state` in **Edit**. With Compose, point the `forecast-data` volume at the restored volume. If you also lost InfluxDB, restore its backup before restarting Wattmorgen.
3. Give the configured user and group read and write access to the data, including when you start the container with `--user`. Start with the Wattmorgen version used for the backup. For a Compose installation run `docker compose up -d` with the restored volume configured.
4. Open the Web UI and check the strings, a saved manual shade correction and the training status. In Grafana, confirm that a newly issued forecast appears for the restored installation. Once those checks pass, you can update the image normally.

## Setup

Follow [First setup](README.md#first-setup) for the required fields. The running version appears next to the language selector in the upper-right corner. When upgrading, complete the rated DC capacity, azimuth and tilt for any existing strings that are missing them.

| Your installation | Source and destination |
| --- | --- |
| New system without recorded PV power | Leave **InfluxDB measurement source** blank and enter each string's module data. Under **InfluxDB output**, select **Separate forecast connection** and enter a writable destination. The calculated profile supplies the initial forecasts. |
| Existing PV data in InfluxDB 1.x, forecasts in 2.x | Under **InfluxDB measurement source**, select 1.x and map the W or kW fields. Set **Measurements from** to the first date you want to use for training. Enable **Separate forecast connection**, select 2.x and enter the organisation, token and destination DBRP name. Run **Test writing** before saving. |

### Authentication and embedding

The browser prompts for a username and password by default. The interface starts in English. Use the language selector in the upper right to switch to German. The browser remembers the choice and keeps your current inputs when you change languages. The question mark at each setting explains its purpose and accepts taps on touchscreens.

`PV_SETUP_USERNAME` defaults to `admin`. Set the password with `PV_SETUP_PASSWORD` or a file referenced by `PV_SETUP_PASSWORD_FILE`. Set `PV_SETUP_AUTH=false` to disable the password prompt. To embed the page, set `PV_SETUP_FRAME_ORIGINS` to a space-separated list of allowed parent origins, such as `https://openhab.example.net`. The browser blocks embedding when the list is empty. If you disable sign-in, restrict access through your proxy or network.

### Starting without measurements and adding strings

The starting profile computes irradiance on each module surface and converts it to power at one-minute intervals. The weather forecast calculates direct, diffuse and reflected irradiance on that surface and accounts for temperature and wind. It uses this calculation even when the shade profile has full measurement coverage. Where measured power falls below the simulated output of an unshaded roof, the model reduces the direct component first. This allows a shaded surface to produce power from diffuse light on cloudy days. If strings share an inverter, give them the same inverter name and AC power limit. Wattmorgen allocates that limit proportionally across their calculated output. [pvlib irradiance on a tilted surface](https://pvlib-python.readthedocs.io/en/stable/reference/generated/pvlib.irradiance.get_total_irradiance.html)

A new string begins with its calculated profile. Where training finds enough usable sunny measurements, it blends in the measured curve. When you extend the installation, Wattmorgen reuses profiles for existing strings whose measurement mappings match. You can add a measurement source later.

### Combining InfluxDB versions

Select the source version under **InfluxDB measurement source**. To use a different server or InfluxDB version for forecasts, enable **Separate forecast connection** under **InfluxDB output**. Either version can serve as source or destination. Custom exports can use a third connection.

- **InfluxDB 1.x** uses a username and password if the server requires authentication.
- **InfluxDB 2.x** uses an organisation and API token. The source selector uses an InfluxQL database name. A DBRP mapping links that name to the default bucket. If the bucket is missing from the list, check the mapping and the token's read permissions. [InfluxDB DBRP mappings](https://docs.influxdata.com/influxdb/v2/query-data/influxql/dbrp/)
- For InfluxDB 2.x output, Wattmorgen uses existing mappings or creates the required buckets and mappings. The defaults are `pv_prognose` for daily reference data and `pv_prognose/laufzeit` for time series. Give the token the required organisation, bucket and DBRP permissions. Preconfigured buckets and mappings retain their retention settings.

### Measurement requirements for training

- Supply instantaneous electrical PV power per string as a numeric historical field. Convert cumulative energy counters in Wh or kWh to power before use.
- Prefer one reading per minute. Training requires at least six readings per 15-minute window and enough sunny windows. Measurements across multiple seasons improve coverage.
- Provide read permissions on the source and write permissions on a separate forecast database. If the token cannot create databases or retention policies, create them in InfluxDB first.

## Saving and training duration

**Save and start** checks module settings and measurement mappings and applies the configuration. Saving without changes does not start another training run. Changes to module geometry, the forecast horizon, export settings or manual shade points reuse the trained profile. For a new profile, training time depends on the number of strings, the length of the history, InfluxDB and the weather archive. The progress bar tracks the data batches and strings. The elapsed time appears when training completes.

To rebuild the profile manually, open **Edit shade profile** and select **Retrain shade profile**. This is available after a container update as well. The status shows whether training is queued, its current phase and progress, and the result. Forecasts use the current profile during training. Saved corrections take precedence in the new profile.

## How the first clear-sky profile is learned

1. Wattmorgen reads historical power measurements from the selected start date. It groups them into 15-minute windows for quality checks and loads minute-level readings to build the profile.
2. For each string, it compares each window with high measured output at a similar time of year and solar time. Historical weather provides information on irradiance, cloud and snow. Sunny mornings and afternoons can contribute on their own. If an AC limit is configured, Wattmorgen discards measurements from periods when the inverter was limited.
3. When power drops at the same time on multiple well-lit strings, the filter discards the dip as a shared irradiance disturbance. It compares short dips with nearby minutes and checks longer transitions against the brighter side. A dip on a single roof surface remains a candidate for local shade.
4. Each string has a grid of 366 calendar days and 1,440 solar-time positions. The model uses the median of confirmed measurements for each position. It interpolates missing days between the nearest sunny windows before and after the date, including across New Year.
5. Wattmorgen then looks for the highest plausible historical reading for each string, calendar day and solar minute. That reading can raise an interpolated value or a lower median derived from confirmed measurements. The neighbouring readings and the shape of the profile help reject isolated spikes. A minute with virtually no useful historical data can remain at 0 W.
6. For short dips, the service checks for brighter readings on both sides of the calendar date. Several readings must support the higher output across the whole interval. To assess peaks, it compares their shape and height across similar days. If enough evidence from both sides shows that a peak is untypical, it interpolates a smooth curve through the surrounding points. Recurring shade edges and dips keep their minute resolution. At a confirmed falling edge, the service smooths brief increases.

The twilight model uses historical output at low solar elevations, grouped by season. It evaluates morning and evening separately. As the sun rises, the output gradually blends into the main shade profile.

## Shade profile updates and live correction

- **Shade profile.** Each day after 02:00 in the site time zone, Wattmorgen checks for new usable sunny windows. Training runs once the historical weather archive includes those windows and the measurements pass the quality checks. The weather archive is about six days behind. The next forecast uses the new profile after training succeeds.
- **Live correction.** Recent complete inverter readings influence the combined forecast for the next hour. They have full weight for the first 15 minutes. Their influence then fades until the curve returns to the weather-based forecast at minute 60. Later output comes from the weather data and the shade profile. Forecast errors are recorded for analysis.

Weather-model inputs are used as published. Wattmorgen archives forecasts, measurements and available satellite and station observations for evaluation.

## Editing the shade profile manually

Open **Edit shade profile** and select a saved string and calendar day. Add the data points you need. The form shows the learned output at each time. Enter the desired output under **Corrected power (W)**. The preview shows both curves. Hover over the chart to read the time and both values. With the chart focused, use the arrow keys to move one minute at a time. Use **×** to remove individual points. Click **Save corrections** to apply your changes. To restore the learned profile for a day, remove all that day's corrections and save.

Corrections recur each year on the same calendar day and at the same time in the site's time zone. Between points up to one hour apart, the difference from the learned curve varies linearly. A single point fades into the learned curve over 30 minutes on either side. A 29 February correction applies in leap years.

Wattmorgen stores corrections separately and applies them after interpolating the learned profile. They survive retraining and are used for both forecast curves in subsequent calculations. Archived forecasts remain available. The setup preview shows the exact minute. InfluxDB shows the effect at the configured output interval.

### Editing shade across several days

Open **Edit shade profile → Edit a date range** and choose the string. Enter the start and end of the shade period with the expected watt values on both the first and last day. Wattmorgen interpolates the times and power values on the days between them. Use **Add data point** to add matching control points on both boundary dates. The power correction follows a smooth curve through the points for each day. Corrections for an individual day take precedence. The date range repeats each year and can span New Year.

## Forecast horizons

| Series | Horizon | Output interval |
| --- | --- | --- |
| Clear-sky potential | Today plus 0–365 days. Default 365. | 15, 30 or 60 minutes. Default 60 minutes. |
| Weather forecast | Today plus 0–6 days. Default 1 day. | 5, 15, 30 or 60 minutes. Default 5 minutes. |

The clear-sky curve uses the calculated, learned and manually corrected parts of the site profile. The weather forecast converts direct, diffuse and reflected irradiance to power on each module surface, taking shade into account. It ends where the weather data ends. A smaller output interval provides more chart points at the same weather model resolution.

Under **Weather model**, pick a country profile. At each target time, Wattmorgen uses the first model in the selected order with complete weather data.

| Profile | Model order |
| --- | --- |
| DE · Germany | ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |
| AT · Austria | C-LAEF AlpeAdria → ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |
| CH · Switzerland | ICON-CH1 → ICON-CH2 → ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |

The setup interface recommends a country profile based on the site coordinates and selects it for new installations. To change the model for an existing installation, select it and save. Local country boundaries determine the recommendation. A separate weather point changes where Wattmorgen requests the weather. The list also includes individual models and the ICON-D2 → ICON-EU combination. The tooltip shows run times, grid resolution, forecast range and ensemble size. [Natural Earth](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-admin-0-countries/)

C-LAEF supplies hourly values at 1 km resolution for up to 60 hours, CH1 at 1 km for 33 hours and CH2 at 2.1 km for 120 hours. Each forecast point identifies the model and its time resolution. [GeoSphere Austria](https://data.hub.geosphere.at/dataset/nwp-v2-1h-1km) · [MeteoSwiss](https://opendatadocs.meteoswiss.ch/de/e-forecast-data/e2-e3-numerical-weather-forecasting-model) · [DWD models in Open-Meteo](https://open-meteo.com/en/docs/dwd-api)

**Check weather data** reports which selected models provide complete irradiance and weather data for the site or the separate weather point. The setup interface also checks before saving. If the preferred model lacks data for that point, Wattmorgen checks locations 8 and 24 km away. **Use suggested weather point** fills in the weather coordinates. The original site coordinates still determine sun position and shade. Weather providers receive the queried coordinates. PV readings are processed in your installation. The setup interface reports a temporary provider outage separately from missing coverage.

## InfluxDB output

The standard output goes to the selected forecast database. Time series are written to `laufzeit`, which has 90-day retention. Historical daily results and training statistics use the database's default retention policy.

| Measurement | Key fields | Contents |
| --- | --- | --- |
| `laufzeit.forecast` | `w`, `issued_s`, `weather_model`, `weather_interval_min` | Combined power forecast with inverter-based live correction when available. `model=prognose` |
| `laufzeit.weather_power` | `w`, `issued_s`, `weather_model` | Deterministic ICON-D2 power forecast before live correction. `model=d2` |
| `laufzeit.forecast_band` | `lower_w`, `upper_w`, `percentile`, `weather_model`, `weather_interval_min`, `ensemble_members`, `ensemble_issued_s`, `issued_s` | Combined forecast bounds at `model=prognose` and direct ICON-D2 ensemble quantiles at `model=d2` |
| `laufzeit.actual` | `w` | Measured PV power |
| `laufzeit.clear_power` | `w`, `issued_s` | Clear-sky power |
| `laufzeit.daily_forecast` | `kwh`, `issued_s`, `weather_model` | Daily yield from the weather-based curve when weather data covers the whole day |
| `laufzeit.clear_daily` | `kwh`, `issued_s` | Clear-sky daily yield |
| `laufzeit.forecast_runs` | `w`, `issued_s`, `source_issued_s` | Saved short-term forecasts and hourly samples up to six days ahead |
| `laufzeit.day_ahead` | `kwh`, `issued_s`, `weather_model` | First complete daily forecast from 06:00 for each lead time in days |
| `laufzeit.scores` | `abs_error_w`, `predicted_w`, `actual_w` | Errors in sampled power forecasts |
| `daily` | `kwh` | Measured daily yield and the reference forecast issued the previous day |
| `daily_scores` / `training` | `error_kwh` / training statistics | Daily error and the scope and period of profile training |

The point timestamp is the target time. `issued_s` is the publication time in Unix seconds. `scope` contains the string ID or `gesamt`. Filter by `model` to select the forecast variant. Archived forecast samples include a `lead` tag such as `15m` or `1d`.

In `forecast_band`, `lower_w` and `upper_w` are in watts. If `percentile` is `10`, they represent the lower P10 and upper P90 bounds. Filter on `model=d2` for the raw ICON-D2 ensemble bounds. Filter on `model=prognose` for bounds centered on the combined forecast, which includes inverter-based live correction when available. `ensemble_issued_s` records the ensemble run time in Unix seconds, or its receipt time if the source omits the run time.

### Custom output

Select **Custom** to export selected series to your own schema alongside the standard output. The export can use its own server, credentials, database and retention policy. You can map measurement, field and tag names. Existing names appear as suggestions. Choose W or kW for power, Wh or kWh for energy, and choose individual strings, the whole installation or both.

For example, to use an existing Grafana setup, map the forecast and measured PV power to a single measurement called `solar`, with `w` mapped to `prognose_w` and `ist_w` respectively. The model tag also identifies the kind of data. **Preview data and queries** shows example InfluxDB Line Protocol and matching InfluxQL queries.

The write test adds a point to `pv_output_test`. New retention policies use the configured duration. The setup uses existing policies and reports the affected field if the types conflict.

## Grafana and forecast evaluation

Download the Grafana dashboard JSON under **InfluxDB output**. Import it into Grafana and select an InfluxQL data source for your standard database or custom export destination. For InfluxDB 2.x, use the DBRP database name and token at the InfluxQL endpoint. If using a custom export, enable the series you want before downloading the dashboard.

Use **Dachfläche** to select a string or the whole installation. The time range applies to the whole dashboard. **Heute**, **Morgen** and **Übermorgen** each show a complete calendar day in the dashboard time zone. **1 Tag** shows the last 24 hours. **3 Tage** is the default and shows yesterday through tomorrow. **7 Tage** includes the two previous days, today and the next four days. **1 Monat** shows approximately one month starting today. The clear-sky profile extends beyond the weather forecast horizon.

- **PV-Leistung** shows the combined forecast, the clear-sky profile, ICON-D2 without live correction, observed power and both forecast bounds.
- **Tagesertrag** shows the current forecast, clear-sky potential, measured yield and prior-day forecast for each date. A column appears when its data is available in the selected range. A dash means a value is missing. Measured yield is available for finished days with enough readings to calculate the full day. Missing readings in darkness can count as zero.
- **Grundlage des Schönwetterprofils** shows the calculated, learned and manually adjusted portions of the profile. For the whole installation, Grafana shows the average across all strings.
- **Fehler der Kurzfristprognose** shows the percentage error at 15 minutes of lead time. Positive values indicate overestimates and negative values indicate underestimates. The chart needs a saved forecast and a corresponding measurement, with the sun above 5° and measured power above zero. Gaps are expected where those conditions are missing.

The first training run reads historic PV power to build the clear-sky profile. The evaluation charts accumulate data as Wattmorgen publishes forecasts and records observations.

### Forecast bounds

InfluxDB stores both power forecasts and both sets of bounds per string and for `scope=gesamt`. The D2 bounds use the same output grid as the deterministic D2 forecast. The deterministic value may fall outside the ensemble range. A new run updates future timestamps covered by the run, starting at the next configured output interval.

**Lower percentile (%)** sets both bounds. The default of 10 produces P10 and P90. Wattmorgen calculates a PV curve for each ensemble member with the same shade profile, then transfers the distance from each quantile to the ensemble median onto the combined forecast. In the RUC segment, hourly direct and diffuse irradiance comes from the DWD's 20 original ensemble members. Temperature and wind come from the deterministic RUC forecast. Wattmorgen checks for updates every 15 minutes and reads previously processed GRIB values from memory. If RUC members are missing for an interval, D2, EU or Global ensembles can supply the bounds. Bounds require ensemble coverage. [DWD RUC-EPS](https://opendata.dwd.de/weather/nwp/v1/m/icon-d2-ruc-eps/) · [Open-Meteo Ensemble API](https://open-meteo.com/en/docs/ensemble-api)

CH1 and CH2 provide 11 and 21 members respectively for calculating any selectable percentile. C-LAEF supplies three fixed percentiles of global irradiance through the GeoSphere point API. Wattmorgen converts these to approximate PV bounds at the percentile setting of 10. For other settings, the Austrian country profile uses ensembles further down the model chain when available. Selecting C-LAEF alone produces new bounds only at the percentile setting of 10. [GeoSphere Austria](https://data.hub.geosphere.at/de/dataset/ensemble-v2-1h-1km)

To evaluate a previously published forecast, compare `forecast_runs` or `day_ahead` with actual measurements at the same target time. The current `forecast` can change with each weather run. The local SQLite archive stores inputs, published values and model versions for later analysis.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The InfluxDB lists are empty | Confirm the server URL is reachable from the container and refresh the list. For 2.x, check the standard DBRP mapping for the source bucket and the token's permissions. |
| Training found few usable windows | Run **Check measurement history**. Check the first date, field, units and sampling frequency for each string. Open the profile preview to see the result and the training status. |
| The exported dashboard shows no forecast | Run **Test writing** and check the container log. In Grafana, select an InfluxQL data source for the database that receives the forecast. |
| The forecast bounds disappear for some dates | Check ensemble coverage for the selected weather model and target time. The forecast curve can extend beyond the bounds if ensemble data ends first. |

## Automated setup

See [config.example.json](config.example.json) for the format of `/state/config.json`. To supply basic values through the environment, set `PV_LATITUDE`, `PV_LONGITUDE`, `PV_ELEVATION`, `PV_TIMEZONE`, `PV_TRAIN_FROM`, `PV_STRINGS_JSON`, `PV_OUTPUT_DB`, `INFLUX_URL`, `INFLUX_USER` and `INFLUX_PASSWORD` as applicable. For an InfluxDB 2.x source, use `INFLUX_VERSION=2`, `INFLUX_ORG` and `INFLUX_TOKEN`. To use a separate forecast connection, set `output_influx` in the configuration file with the same fields as `influx`. For InfluxDB 2.x these are `version`, `url`, `org` and `token`. Use `export.influx` to set a separate export connection.

`PV_SETUP_PASSWORD` protects the interface. Alternatively, `PV_SETUP_PASSWORD_FILE` can point to a password file readable inside the container. `PV_SETUP_BIND` and `PV_SETUP_PORT` set the Compose port binding. Back up the data volume before moving the container.

## Development

For the module map, interfaces and testing procedures, see the [development guide](DEVELOPMENT.md).
