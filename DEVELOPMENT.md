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

# Wattmorgen development guide

[Deutsch](DEVELOPMENT_de.md)

Use the [README](README.md) to install Wattmorgen and the [administration guide](ADMIN.md) to configure and operate it. This guide maps changes to the relevant modules and documents the interfaces, formats and checks to run.

## Contents

- [1. Scope and runtime](#1-scope-and-runtime)
- [2. Project structure](#2-project-structure)
- [3. Running and debugging locally](#3-running-and-debugging-locally)
- [4. Configuration and site state](#4-configuration-and-site-state)
- [5. Forecasting and training](#5-forecasting-and-training)
- [6. InfluxDB and Grafana](#6-influxdb-and-grafana)
- [7. Web interface and HTTP API](#7-web-interface-and-http-api)
- [8. Data sources and audit archive](#8-data-sources-and-audit-archive)
- [9. Testing and releasing changes](#9-testing-and-releasing-changes)
- [10. Troubleshooting](#10-troubleshooting)

## 1. Scope and runtime

The container calculates a clear-sky profile from module settings or learns it from PV power measurements per string. An InfluxDB measurement source is optional. The service writes forecasts, reference values and error statistics to the configured destination database. The same container serves the setup interface.

- AMD64 and ARM64 use Python 3.12 on Debian Bookworm with [requirements.lock](app/requirements.lock). ARMv7 uses Python 3.11 on Debian Bookworm with the distribution's NumPy, pandas, h5py and ecCodes packages. SciPy 1.15.3 comes from a piwheels ARMv7 wheel pinned by its SHA-256 digest. The ARMv7 Dockerfile sets the path to the ecCodes system library. Additional Python packages are listed in [requirements.arm32v7.lock](app/requirements.arm32v7.lock).
- Both InfluxDB versions use InfluxQL with the appropriate retention policies or buckets. For new form settings, add help in both languages to `fieldHelp`. Attach `data-help` to dynamic fields. `uiMessage()` and `uiAttribute()` update runtime text and placeholders on language changes. The selected language does not alter saved values or requests. Test touch and keyboard input, including a language switch with unsaved values. Grafana is optional.
- The [entry point](root/usr/local/bin/pv-prognose-entrypoint) sets `TZ` from `TIMEZONE` and runs Python with `USER_ID:GROUP_ID`. The default is `10001:10001`. If Docker supplies an explicit user, its UID and GID apply. The service needs write access to the state directory.

## 2. Project structure

| Area | Files | Responsibility |
| --- | --- | --- |
| Images, port and volume | [Dockerfile](Dockerfile), [Dockerfile.amd64](Dockerfile.amd64), [Dockerfile.arm32v7](Dockerfile.arm32v7), [Dockerfile.arm64v8](Dockerfile.arm64v8), [docker-compose.yml](docker-compose.yml), [.env.example](.env.example) | Platform builds, setup port and persistent volume |
| Distribution | [multi-arch-manifest.yaml](multi-arch-manifest.yaml), [Unraid template](Templates/Unraid/my-Wattmorgen.xml) | Registry tags, multi-platform manifest and container settings in Unraid |
| Configuration and source selectors | [settings.py](app/settings.py), [config.example.json](config.example.json) | Configuration normalisation, string validation, InfluxQL and live field selectors |
| Saving, authentication and service startup | [setup_server.py](app/setup_server.py) | HTTP endpoints, atomic writes, worker supervision and training status |
| Setup interface | [setup.html](app/setup.html), [setup_locale.js](app/setup_locale.js), [branding assets](docs/assets/) | Setup, preview, shade editing and Grafana export. The server embeds the locale catalogue at request time. |
| Calculated starting profile | [start_profile.py](app/start_profile.py) | Irradiance, module and AC power, and historical data coverage |
| PV and weather data | [data_sources.py](app/data_sources.py) | InfluxDB reads, ICON, historical weather, caching and output |
| Weather models and location checks | [weather_models](app/weather_models), [setup_weather.py](app/setup_weather.py) | Providers, country profiles, interface metadata and coverage at the weather point |
| Automatic shade training | [pv_model.py](app/pv_model.py) | Window selection, common cloud filtering, minute profiles and progress reporting |
| Manual shade corrections | [shade_settings.py](app/shade_settings.py), [shade_profile.py](app/shade_profile.py) | Site folders, correction validation, interpolation and previews |
| Forecast bounds | [forecast_band.py](app/forecast_band.py), [ruc_ensemble.py](app/ruc_ensemble.py), [geosphere.py](app/weather_models/geosphere.py) | Convert ensembles and published irradiance quantiles to PV power bounds |
| Scheduling and forecasting | [service.py](app/service.py) | Training, weather retrieval, annual profile, daily yields, live correction and forecast scoring |
| InfluxDB 2.x buckets | [influx_v2.py](app/influx_v2.py) | Organisation lookup, bucket creation and DBRP mappings |
| Output and Grafana | [output_config.py](app/output_config.py), [outputs.py](app/outputs.py) | Standard series, custom export, Line Protocol, retention and dashboard JSON |
| Forecast audit | [forecast_audit.py](app/forecast_audit.py) | SQLite archive, model checkpoints, additional observations and the audit CLI |

## 3. Running and debugging locally

Use a fresh checkout or working copy with its own Compose project name. Set a test password and `PV_SETUP_PORT=18090` in the local `.env`. In the setup interface, use test measurements or a copy of the historical data and a separate destination database. Make sure the container can reach the InfluxDB URL.

```sh
cp .env.example .env
# Set PV_SETUP_PASSWORD and PV_SETUP_PORT=18090 in .env.
docker build -t wattmorgen:local .
PV_IMAGE=wattmorgen:local docker compose -p pv-prognose-dev up -d --pull never
docker compose -p pv-prognose-dev logs -f pv-prognose
curl --user admin http://127.0.0.1:18090/api/status
```

Open `http://127.0.0.1:18090/` to configure the service. In Windows, use `Copy-Item` and `curl.exe` for the copy and HTTP request. `docker compose -p pv-prognose-dev down` stops the test instance and preserves its volume.

`setup_access.py` handles authentication. The container reads the HTTP Basic settings and allowed embedding origins at startup. A reverse proxy can apply its own access controls to the embedded setup page.

The HTTP server and the supervised worker in `service.py` log to the same container. When settings change, the server checks the destination and starts the worker with the new configuration while continuing to serve the interface. Check `/api/status` for service and training status. A recent `issued_s` in InfluxDB or the matching audit output confirms that the forecast was published.

## 4. Configuration and site state

Add configuration options in `settings.normalize()`. Horizons and output mappings belong in `output_config.py`. For a new setting in the setup interface, check `loadOutput()` and `payload()` in `setup.html` and update the example configuration. String IDs appear in database tags, profiles, corrections and Grafana queries.

| Container path | Contents |
| --- | --- |
| `/state/config.json` | Site, sources, destination, horizons, mappings and manual shade points. May contain InfluxDB credentials. |
| `/state/sites/<site-id>/schattenprofil.json` | Trained calendar profile per string and metadata for the latest windows used in training |
| `/state/sites/<site-id>/training/` | Cached blocks of 15-minute power readings and historical weather responses |
| `/state/sites/<site-id>/training-minutes/` | Cache of minute-level PV measurements for completed months |
| `/state/sites/<site-id>/training-progress.json` | Progress, phase, elapsed time and status. The interface displays progress for the current process. |
| `/state/sites/<site-id>/training-request.json` and `training-result.json` | Manual retraining requests and acknowledgements per site. Pending requests survive process and container restarts. |
| `/state/sites/<site-id>/prognose-audit.sqlite3` | Weather runs, published forecasts and model checkpoints for comparison |

`shade_settings.site_directory()` derives the site ID. Module settings, horizons, output mappings and manual corrections preserve this ID. On startup, the setup service can adopt a directory generated by the previous ID calculation, which included module settings. Changes to the site, measurement mapping or training start date can create a new profile directory. `PROFILE_VERSION` in `pv_model.py` determines when an existing profile needs retraining.

`PV_SETUP_AUTH` and `PV_SETUP_USERNAME` set the authentication mode and username. Set the password with `PV_SETUP_PASSWORD` or `PV_SETUP_PASSWORD_FILE`. `PV_HOME` and `PV_CONFIG` override the state directory and configuration file respectively. The supervisor passes the resolved `PV_CONFIG` and `PV_STATE` paths to the forecast worker. See `settings.py` and the [administration guide](ADMIN.md#running-the-container) for precedence.

## 5. Forecasting and training

### 5.1 Initial training and profile updates

1. `data_sources.training_inputs()` reads 15-minute PV values, sample counts and historical weather in batches. `pv_model.training_windows()` identifies suitable windows and additional candidates per string.
2. `minute_measurements()` loads readings for the minute profile. `common_cloud_minutes()` checks short shared dips and longer changes in brightness separately. For long transitions, it compares power with each flank. `build_profile()` collects plausible values per string.
3. `day_grid()` takes the median of confirmed measurements for each calendar day and solar minute and interpolates gaps across the year boundary. A plausible high reading from a confirmed or shorter sunny window can raise the interpolated result or median at the corresponding solar minute and day. Nearby raw readings and adjacent cells limit isolated spikes.
4. `supported_valleys()` checks short dips against readings from up to 18 calendar days on either side. An increase needs support from at least two calendar days on each side. Using a shared lower bound across the entire segment avoids creating new single-minute spikes. Repeated low readings limit the increase.
5. `interpolate_daylight()` uses PCHIP between representative points 15 minutes apart. `cap_unconfirmed_peaks()` limits local peaks using upper quantiles of minute readings from the two adjacent two-week windows. `unsupported_peak_interiors()` compares peak height with its flanks and needs at least four days with enough data on each side. If the shape recurs in fewer than one third of cases on both sides, PCHIP omits ordinary control points within the peak. Confirmed shade points take precedence. On falling shade edges, decreasing isotonic regression smooths short increases. [SciPy peak detection](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.find_peaks.html) · [SciPy isotonic regression](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.isotonic_regression.html)
6. `train()` writes the result atomically and reports progress for data batches, monthly windows and strings. The interface shows the elapsed time at the end of initial training.

The worker checks for new usable windows after 02:00 in the site's time zone. It compares `eligible_end` and `candidate_end` in the current data with the saved profile. Saving identical settings or changing the output format reuses the saved profile. A manual request rebuilds it even without new windows. Training runs alongside weather retrieval. On success, the worker applies the saved correction points to the new profile and publishes new forecasts. If training fails, it continues with the previous profile and reports the cause.

`pv_model.twilight_profile()` groups measurements by season, solar elevation and morning or evening. `shade_profile.learned_power()` blends into the minute profile between 4° and 7° of solar elevation. Compare sunrise and sunset against historical readings after changes to the profile.

### Calculated starting profile and site changes

`settings.normalize()` requires `strings[].geometry` with `kwp`, `azimuth` and `tilt` for each string. `inverter` and `ac_limit_w` are optional. The setup interface exposes older configurations so users can fill in missing module settings. `physical_components()` projects irradiance to the roof plane, calculates PVWatts power with Faiman cell temperature and separates direct and diffuse components. The diffuse component includes ground reflections. The clear-sky model uses fixed temperature and wind assumptions. A shared inverter limits combined string power.

`shade_profile.weather_power()` uses the learned or manually corrected clear-sky profile even with full measurement coverage. If learned output falls below simulated clear-sky output, it reduces direct irradiance first, then the diffuse component. The resulting shade factors apply to the corresponding components of the weather data. If measured output exceeds the simulation, the model scales the excess with the forecast power, up to the measured excess. The forecast and each ensemble member share this path.

For strings with measurements, training records `coverage_pct` for each calendar day and solar quarter-hour. `support_grid()` assesses at least six measured minutes per quarter-hour and weights nearby days. Preview and output use the same weights to blend learned and calculated power. The starting profile supplies output wherever there is no suitable historical window. Installations with no source can start with `influx: null` and configure `output_influx`.

When extending a site, `setup_server.reusable_profile()` can reuse profiles of strings with the same measurements, provided the location, time zone, history start date and source connection match. The new site directory receives the matching profiles and is retrained. The API stores those profiles before saving the configuration so the worker can load them immediately.

### 5.2 Manual corrections and weather

`shade_overrides` stores watt values by string ID, `MM-DD` calendar date and local time. `shade_profile.string_power()` computes the difference from the learned curve and blends that difference between nearby correction points or back into the original curve. It applies manual corrections after mixing the learned and calculated profiles. `shade_periods` stores recurring date ranges per string with `first` and `last` in `MM-DD` format and two to 24 matching time and watt pairs in both `at_start` and `at_end`. `period_points()` interpolates the pairs across calendar days. Within each day, PCHIP connects the power adjustments at the control points. Individual-day corrections take precedence. The preview uses the same calculation as `pv_model.predict()`. The tooltip shows time and both power values from the API row nearest the pointer. The arrow keys move one minute at a time in the focused chart.

Saved modes `auto`, `auto_at` and `auto_ch` select the DE, AT and CH country profiles. The worker, location check and setup interface use `weather_models` to resolve the model order. `weather_from_snapshot()` includes intervals with all required PV weather fields. The model name and time resolution accompany each point. `refresh_dwd()` calculates PV power from the weather data and shade profile. The separate D2 curve uses the same calculation. When D2 covers only part of the combined run, Wattmorgen uses a stored D2 response or a separate D2 request for the reference curve. `apply_live_power()` adjusts the combined curve using recent complete PV measurements and fades into the weather-based forecast by minute 60. The adjustment is calculated for the current publication only.

#### Adding a weather model

1. Add a provider module under `app/weather_models/` that exports `MODELS` with a `WeatherModel` per model. Register it in `weather_models/__init__.py`. The configuration stores the stable `key`. Forecast points carry the provider's API model name.
2. Specify the endpoint, model ID, grid resolution, run interval and horizon. Providers with a different API can supply `fetch(params, timeout)`. The worker and coverage check expect the same Open-Meteo-compatible response, with UTC timestamps, irradiance in W/m² and wind in m/s. Irradiance refers to the interval before the timestamp. Raise `OutsideModelGrid` when the location is outside the grid. The tooltip and individual-model selector read the model metadata.
3. For ensembles, set the Open-Meteo Ensemble API model name in `EnsembleSource`. A custom reader receives the weather point, current weather series, UTC time range and percentile. Return equally indexed quarter-hour series with `ghi`, `dni`, `dhi`, `temp` and `wind`, plus the raw response and model run time for the archive. Index values indicate the start of the interval. For published fixed quantiles, return lower bound, median and upper bound in that order and set `fixed_percentile`. Temperature is in °C and wind in m/s.
4. Where needed, extend `COUNTRY_PRESETS` with the model order, German and English labels, and a polygon in `country-borders.json`. The setup interface uses the site coordinates to recommend a country profile. Test complete data, coverage at the grid edge and transitions to the next model. [Natural Earth boundaries via geo-countries](https://github.com/datasets/geo-countries/tree/72f7d8069cbeef76757b3a49a1c38f8a7b5b5fd0)

Time series use UTC internally. Calendar boundaries and shade correction times use the site time zone. Power uses W and daily energy uses kWh. For changes to time handling, test 23- and 25-hour daylight saving days and 29 February. Treat missing measurements as gaps unless the calculation supports a value of 0 W.

## 6. InfluxDB and Grafana

`output_config.SERIES` defines the series available for output mapping. The service writes the standard series first. The custom output uses an additional write path with separate retention, an optional separate server and configurable names for measurements, fields and tags. `influx` is the measurement source, `output_influx` is the optional separate forecast connection and `export.influx` is the optional separate export connection. `data_sources.actual()` reads from the source. Reference and error queries read from the forecast destination. InfluxDB 2.x uses the 1.x compatibility endpoint for queries and writes. The native 2.x API resolves organisations and sets up buckets and DBRP mappings.

The standard names, units, field types and tags are part of the interface for Grafana and other consumers. `clear_power`, `weather_power` and `forecast` also write `calculated_pct`, `learned_pct` and `manual_pct` for the underlying clear-sky profile. When changing a measurement, check the producer in `service.py`, its entry in `SERIES`, the mapping in `outputs.py`, the exported dashboard and the admin guide together. Keep units consistent between write conversion and Grafana field settings.

Forecast evaluation uses two time axes. The timestamp is the target time and `issued_s` is publication time in Unix seconds. `forecast` and `daily_forecast` contain the continuously refreshed forecast. Use `forecast_runs` and `day_ahead` to compare earlier publications. `clear_power` and `clear_daily` use the shade profile even outside weather coverage. `weather_power` uses ICON-D2 and the shade profile. If ICON-EU or Global is selected on its own, Wattmorgen requests D2 separately for comparison.

`forecast_band.refresh()` checks ensemble sources in the selected model chain every 15 minutes. For RUC, `ruc_ensemble.py` reads the nearest grid point using ecCodes and DWD's native GRIB2 files. For all 20 members, it subtracts successive cumulative readings of `ASWDIR_S` and `ASWDIFD_S`. It loads the daylight hours required and caches point values for each run in memory. The earliest fetch is 50 minutes after model initialisation. Temperature and wind come from deterministic RUC. If an hour lacks any members, the service can use bounds from the next available ensemble. D2, EU and Global ensembles use the Open-Meteo Ensemble API.

CH1 and CH2 also use the Open-Meteo Ensemble API. For C-LAEF, GeoSphere's point API provides P10, P50 and P90 for global irradiance based on 17 runs. The provider uses the Erbs decomposition with temperature and wind from the control run to project the three scenarios to the module plane. Irradiance values represent means for the preceding hour. The C-LAEF band is available at the published percentiles.

All members use the same site settings and shade profile. Wattmorgen sums plant power per member before NumPy calculates quantiles. `forecast_band.points()` favours the ensemble associated with the model at each weather point. It applies the distances from the median to the combined forecast and floors the lower bound at zero. `forecast_band` records the model, interval and member count. `ensemble_issued_s` is the model run time for RUC and C-LAEF and the fetch time for the other models. `service.py` scores forecast-observation pairs above 5° of solar elevation. The dashboard excludes incomplete pairs and measured zeroes.

`outputs.grafana_dashboard()` generates InfluxQL for default and custom measurements. At import, Grafana binds `DS_PV` to the chosen data source. `scope` selects a string or the whole installation. `GRAFANA_RANGES` defines common presets in the exported `timepicker.quick_ranges`. The Today, Tomorrow and Day After Tomorrow presets round start and end to the local calendar day with `now/d`, `now+1d/d` and `now+2d/d` respectively. The one-day range covers the last 24 hours. `GRAFANA_DEFAULT_RANGE` uses yesterday through tomorrow. The seven-day preset includes two previous and four upcoming days. The one-month preset starts today and ends at `now+1M-1d/d`.

The daily yield panel reads up to four InfluxQL tables with distinct field aliases. The `joinByField` transformation joins them on `Time` in time-series `outer` mode. Each timestamp with data produces one row. The `organize` transformation orders the columns and labels the date column. After a change, test a mix of past and future dates, a single future day and days with incomplete series.

The error chart calculates `100 × (mean forecast − mean measurement) / mean measurement` for each display window using pairs with a 15-minute lead time. The query follows the output field mapping and uses measurements above zero. Weather forecasts and bounds use `first()` in the configured weather interval to avoid pulling in intermediate points from an older, finer resolution.

`forecast_band.d2_points()` writes the standalone D2 ensemble under `model=d2`. The worker interpolates each member's PV power to the configured weather output grid before calculating the quantiles. The first target is the next output interval after receipt. The combined band uses `model=prognose` in the same measurement and is calculated in `forecast_band.points()`. The worker also requests the D2 ensemble separately when the selected chain omits it.

## 7. Web interface and HTTP API

When HTTP Basic authentication is enabled, all routes require the configured username and password. The default username is `admin`. POST requests use JSON. The server checks the browser origin to reject requests from other sites. The configuration response indicates whether a password or token is stored. An empty field retains a saved secret if the version, URL and username or organisation still match.

| Route | Purpose |
| --- | --- |
| `GET /` | Setup page |
| `GET /assets/wattmorgen-banner.png` and `GET /assets/wattmorgen-icon.png` | Setup header and favicon from `docs/assets/` |
| `GET /api/config` | Saved settings with secret values omitted |
| `GET /api/status` | Application version in `version`, service status, training phase and pending manual request |
| `GET /api/schema` | Available measurements and fields |
| `GET /api/weather-models` | Model metadata, country profiles and boundaries for recommendations and tooltips |
| `POST /api/options` | List databases, measurements, fields, tags or retention policies |
| `POST /api/weather-check` | Check `grid` and `model`. Return coverage by model and, when needed, a checked suggestion 8 or 24 km away. |
| `POST /api/check` | Check available historical power readings for each source |
| `POST /api/config` | Check coverage for a new weather point or model, prepare the destination and save the configuration |
| `POST /api/preview` | Generate Line Protocol, sample queries and Grafana JSON |
| `POST /api/output-test` | Check destination and field types and write a point to `pv_output_test` |
| `POST /api/shade-preview` | Return the profile with saved or draft corrections |
| `POST /api/shade` | Save corrections for the selected string and day |
| `POST /api/retrain-shade` | Request manual retraining. A repeated request returns the same acceptance status while a request is pending. |

The shade endpoints accept `scope` and `date` in `YYYY-MM-DD` format. `points` contains objects with `time` and `w`. Saving an empty point list removes that day's corrections. The response includes `points` and `curve` with rows in the form `[time, learned_W, corrected_W]`.

## 8. Data sources and audit archive

| Source | Purpose |
| --- | --- |
| Site InfluxDB | Historical and current PV power and optional AC power for training quality checks |
| Open-Meteo `/v1/dwd-icon` | Current model data for the weather forecast |
| Open-Meteo `/v1/ensemble` | Ensemble irradiance and cloud cover. The audit archive stores the raw responses under `weather_ensemble`. |
| DWD Open Data `/weather/nwp/v1/m/icon-d2-ruc-eps/` | Direct and diffuse irradiance for 20 RUC members. The archive stores point values, grid ID and run time under `weather_ensemble`. |
| Open-Meteo `/v1/archive` | Historical weather for training |
| EUMETSAT WMS, Open-Meteo satellite archive, Bright Sky | Observation and status data in the audit archive |

The forecast uses the published weather-model inputs. The inverter adjustment is recalculated from recent measurements for the first hour of the current forecast. Station and satellite observations are stored for evaluation.

In SQLite, `snapshots` holds compressed inputs and results with time bounds and a checksum. Saved forecasts link their weather run and model checkpoint. The checkpoint includes the shade profile, manual corrections and code involved in the forecast. New weather records store raw inputs and the PV power calculated from them. Historical records can also contain the calibrated output from older versions. Update the file list in `model_checkpoint()` when introducing a module involved in forecast calculations. `audit_status` records the most recent attempt, success and error for each source.

Use installation-neutral test fixtures and log excerpts in public contributions. `PV_LOCAL_AUDIT` is an optional hook for site-specific archives. The source distribution contains the project and example configuration. Keep private archives, credentials and local extensions with the installation.

For checks in a running container, use the actual directory under `/state/sites`. `--date` refers to the local date on which the weather data was retrieved.

```sh
docker compose -p pv-prognose-dev exec -e PV_STATE=/state/sites/SITE_ID pv-prognose python -m forecast_audit
docker compose -p pv-prognose-dev exec -e PV_STATE=/state/sites/SITE_ID pv-prognose python -m forecast_audit --verify
```

## 9. Testing and releasing changes

1. Build the image from the project directory so its code matches the source distribution.
2. With an empty volume, check sign-in, source selection, saving and the transition from initial training to published output. Changes to settings or models also need a check with an existing volume and profile.
3. For training changes, compare a sunny reference day with stable shade and a shared cloud dip. For interpolation changes, also test isolated peaks, recurring short shade and winter days with sparse data. For manual editing, check adding and removing points, the tooltip, keyboard navigation and recurrence the following year.
4. For output changes, check timestamp, field type, unit and retention at the destination. Verify the default output and custom mappings. For connection changes, test each mixed direction between InfluxDB 1.x and 2.x. For Grafana changes, import the generated JSON and switch between an individual string and the whole installation. Test the D2 coverage range, extreme percentile values and ranges without enough reference data.
5. Update the English and German versions of **README**, **ADMIN** and **DEVELOPMENT** together. Keep the installation steps, operating guide, interfaces and data formats aligned. Update `config.example.json` or `.env.example` when settings change.
6. Verify that the source archive contains both documentation languages, agent instructions, licences, platform builds, the Unraid template, example configuration, tests and source. Add the AGPL notice to new project files. Record third-party data separately. The country boundary attribution is in [country-borders.json.license](app/weather_models/country-borders.json.license), and [PDDL-1.0.txt](LICENSES/PDDL-1.0.txt) contains the text for that bundled dataset.

The synthetic regression tests use the example installation and run without an InfluxDB instance.

```sh
docker build -t pv-prognose-dev .
docker run --rm --entrypoint python -e PYTHONPATH=/app -e PV_CONFIG=/project/config.example.json -v "$PWD:/project:ro" pv-prognose-dev -m unittest discover -s /project/tests
```

### Publishing platform images

Set the release version in [app/version.py](app/version.py) before building the images. Update the versioned tags in `multi-arch-manifest.yaml` to match. The server uses the same version for the Web UI header and `/api/status`.

For each platform, check startup, UID and GID mapping and GRIB2 processing. Build from the release commit. After the checks, publish each versioned tag, point the corresponding rolling tag at the same image and assemble `latest` from the versioned tags.

```sh
repo=debaschdi/wattmorgen
version=$(sed -n 's/^VERSION = "\([^"]*\)"/\1/p' app/version.py)
for spec in 'amd64 linux/amd64' 'arm32v7 linux/arm/v7' 'arm64v8 linux/arm64/v8'; do
  set -- $spec
  docker buildx build --platform "$2" -f "Dockerfile.$1" \
    --label "org.opencontainers.image.version=$version" \
    --provenance=false -t "$repo:$1-$version" -t "$repo:$1" --push .
done
manifest-tool push from-spec multi-arch-manifest.yaml
```

The standard Dockerfile supports local builds on AMD64 and ARM64. Apply changes for those two platforms there as well. On ARMv7, build locally with `docker build -f Dockerfile.arm32v7 -t wattmorgen:local .`.

## 10. Troubleshooting

| Symptom | First checks |
| --- | --- |
| Setup page responds, forecast is missing | Check `/api/status`, container logs and `issued_s` in InfluxDB. After an update, complete any missing module settings. Check the starting profile preview and destination connection. |
| No usable sunny windows | Check the start date, power unit, field mapping and sampling rate. Use `training-progress.json` and the logs to identify the training phase or error. |
| The profile retrained after a change | Compare the site ID, the existing profile directory and `PROFILE_VERSION`. |
| Weather curve ends early | Check the model, fetch status and `weather_model` on the last output points. The configured horizon is the maximum. |
| The chart still shows later points after shortening the horizon | Check the target timestamp and `issued_s`. Retention determines how long previously written points remain available. |
| Power appears but daily forecast is missing | `daily_energy()` requires complete intervals for the day. Check weather coverage and the local day boundary. |
| InfluxDB 2.x returns no databases | Check the token and the default DBRP mapping for the source bucket. |
| Standard data arrives but custom output is missing | Run the write test and check destination, retention policy, field types and the selected series. The log shows failed export writes. |
| A correction appears in the preview but looks smoothed in the chart | The preview shows minute values. Check the InfluxDB output interval, selected string and site time zone. |
