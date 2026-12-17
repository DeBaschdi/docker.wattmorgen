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
| Forecast preview | [forecast_preview.py](app/forecast_preview.py) | Read the canonical InfluxDB curves for one site-local day and preserve gaps |
| Setup interface | [setup.html](app/setup.html), [setup_locale.js](app/setup_locale.js), [branding assets](docs/assets/) | Setup, preview, shade editing and Grafana export. The server embeds the locale catalogue at request time. |
| Terrain shading | [terrain_horizon.py](app/terrain_horizon.py) | PVGIS 5.3 response validation, compass conversion and cyclic interpolation of the saved horizon |
| Calculated starting profile | [start_profile.py](app/start_profile.py) | Irradiance, module and AC power, and historical data coverage |
| Daily climate reference | [climate_reference.py](app/climate_reference.py) | Cached NASA POWER monthly averages, site-local interpolation and thermal fallback |
| PV and weather data | [data_sources.py](app/data_sources.py) | InfluxDB reads, ICON, historical weather, caching and output |
| Weather models and location checks | [weather_models](app/weather_models), [setup_weather.py](app/setup_weather.py) | Providers, country profiles, interface metadata and coverage at the weather point |
| Historical station inputs | [station_weather.py](app/station_weather.py), [alpine_stations.py](app/alpine_stations.py) | DWD, GeoSphere Austria, MeteoSwiss and CSV observations, cache, timestamp alignment and overlap report |
| Historical satellite irradiance | [satellite_weather.py](app/satellite_weather.py) | Native Open-Meteo satellite intervals, coverage selection, cache and alignment to PV measurements |
| Training source recommendation | [training_recommendation.py](app/training_recommendation.py) | Overlap with actual PV days, source coverage, station distance, elevation and selection rules |
| Automatic shade training | [pv_model.py](app/pv_model.py), [beam_shade.py](app/beam_shade.py), [training_quality.py](app/training_quality.py), [solar_training_windows.py](app/solar_training_windows.py) | Source validation, observed sunshine, unshaded calibration, direct-light transmission and minute profiles |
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
| `/state/sites/<site-id>/schattenprofil.json`, `schattenprofil-station.json`, `schattenprofil-pv.json` | Calendar profiles per string for training with ERA5, with a station alone and from PV alone. Each stores the training window metadata. |
| `/state/sites/<site-id>/training/` | Cached blocks of 15-minute power readings and historical weather responses |
| `/state/sites/<site-id>/training-minutes/` | Cache of minute-level PV measurements for completed months |
| `/state/clear-reports/<location-id>/clear-reports.json` | Site-local clear-day confirmations with a UTC cutoff and a training revision. The location ID depends on coordinates and time zone. |
| `/state/sites/<site-id>/training-progress.json` | Progress, phase, elapsed time and status. The interface displays progress for the current process. |
| `/state/sites/<site-id>/training-request.json` and `training-result.json` | Manual retraining requests and acknowledgements per site. Pending requests survive process and container restarts. |
| `/state/sites/<site-id>/prognose-audit.sqlite3` | Weather runs, published forecasts and model checkpoints for comparison |

`shade_settings.site_directory()` derives the site ID. Module settings, horizons, custom export mappings and manual corrections preserve this ID. On startup, the setup service can adopt a directory generated by the previous ID calculation, which included module settings. Changes to the site, measurement mapping or training start date can create a new profile directory. The canonical output database, forecast grid point and string labels also affect the directory. When the measured inputs match, setup can copy a compatible profile into the new directory. `shade_settings.profile_needs_training()` applies the same version and training-signature checks during save and worker startup.

`PV_SETUP_AUTH` and `PV_SETUP_USERNAME` set the authentication mode and username. Set the password with `PV_SETUP_PASSWORD` or `PV_SETUP_PASSWORD_FILE`. `PV_HOME` and `PV_CONFIG` override the state directory and configuration file respectively. The supervisor passes the resolved `PV_CONFIG` and `PV_STATE` paths to the forecast worker. See `settings.py` and the [administration guide](ADMIN.md#running-the-container) for precedence.

## 5. Forecasting and training

### 5.1 Initial training and profile updates

1. `data_sources.training_inputs()` reads 15-minute PV values, sample counts and historical weather in batches. `pv_model.training_windows()` identifies suitable windows and additional candidates per string.
2. `minute_measurements()` loads readings for the minute profile. `common_cloud_minutes()` checks short shared dips and longer changes in brightness separately. For long transitions, it compares power with each flank. `build_profile()` collects plausible values per string.
3. `day_grid()` takes the median of confirmed measurements for each calendar day and solar minute and interpolates gaps across the year boundary. A plausible high reading from a confirmed or shorter sunny window can raise the interpolated result or median at the corresponding solar minute and day. Nearby raw readings and adjacent cells limit isolated spikes.
4. `supported_valleys()` checks short dips against readings from up to 18 calendar days on either side. An increase needs support from at least two calendar days on each side. Using a shared lower bound across the entire segment avoids creating new single-minute spikes. Repeated low readings limit the increase.
5. `interpolate_daylight()` uses PCHIP between representative points 15 minutes apart. `cap_unconfirmed_peaks()` limits local peaks using upper quantiles of minute readings from the two adjacent two-week windows. `unsupported_peak_interiors()` compares peak height with its flanks and needs at least four days with enough data on each side. If the shape recurs in fewer than one third of cases on both sides, PCHIP omits ordinary control points within the peak. Confirmed shade points take precedence. On falling shade edges, decreasing isotonic regression smooths short increases. [SciPy peak detection](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.find_peaks.html) · [SciPy isotonic regression](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.isotonic_regression.html)
6. `reconcile_calendar()` checks changes at the same solar minutes on adjacent calendar days. Where the neighboring curves agree, at least two irradiance-supported dates on each side can corroborate an increase. `bracketed_sun_gain()` limits the increase to the measured level and requires support across consecutive five-minute bins. Two independent sunny observations on the target calendar date can preserve a deviation. `reconcile_shape()` then checks for short reversals within each day. Confirmed user observations are applied afterwards.
7. `train()` writes the result atomically and reports progress for data batches, monthly windows and strings. The interface shows the elapsed time at the end of initial training.

Through `GET /api/status`, the worker reports the current stage in `training.stage`, including its number, total number of stages, completion percentage, label and inputs. Overall progress remains available in `training.percent`. The stage plan follows the saved sources. The setup page can read older progress files that lack the stage fields.

For overlapping sunny-day reports, `day_grid()` uses the latest observation date per calendar day and solar minute. That observation supplies the measured power and the weight based on its temperature and wind data. Older reports supply uncovered minutes and can regain their weight if a newer report is withdrawn.

The worker closes the training day one hour after site sunset. `shade_schedule.py` persists outstanding dates in `training-schedule.json` before dispatch. Multiple due dates share one data pass. A retry or restart keeps incomplete dates pending, and a completed date leaves the queue. `pv_model.py` compares `eligible_end`, `candidate_end` and recent window identities so that a late window earlier in the day can still trigger training. In the gap before ERA5, recent temperature, wind and snow depth alone never qualify a PV sample. A fully covered, stable irradiance interval must establish sunlight on its module plane. The fit spools monthly PV data and exact intermediate samples to a temporary file under the site state directory. Saving identical settings or changing the output format reuses the saved profile. A manual request rebuilds it even without new windows. An image update retrains configured measured arrays when the profile format version increases. Keep the compatible previous model in use until the replacement finishes. A rebuild with the same profile format reuses the saved model. Training runs alongside weather retrieval. On success, the worker applies the saved correction points to the new profile and publishes new forecasts. If training fails, it continues with the previous profile and reports the cause.

`pv_model.twilight_profile()` groups measurements by season, solar elevation and morning or evening. `shade_profile.learned_power()` blends into the minute profile between 4° and 7° of solar elevation. Compare sunrise and sunset against historical readings after changes to the profile.

Setting `use_training_weather` to `false` disables ERA5. The station selector is independent. With a station, training reads its observations and saves `schattenprofil-station.json`. Without a station it saves `schattenprofil-pv.json`. Both modes use measurements through the last complete UTC day and share the site ID and PV cache. `alpine_stations.py` reads GeoSphere Austria climate station data and MeteoSwiss SwissMetNet archives.

An optional station supplies field-by-field observations. DWD 10-minute radiation sums in J/cm² become midpoint-labelled means in W/m². CSV timestamps give the interval midpoint. Station temperatures and wind supplement archive values. Paired irradiance observations can corroborate sunny windows. In ERA5 mode the trainer compares and stores PV power normalised to 25 °C module temperature. Each profile records the training signature and station sample counts when applicable. The station setting keeps the same site directory and overrides. Forecasts limit learned clear-sky surplus by the direct irradiance component.

Set `training_station` to `{"provider":"satellite"}` to select satellite irradiance with the existing observation-source setting. The site ID and manual corrections still apply. The selected profile is `schattenprofil-satellit-era5.json` or `schattenprofil-satellit.json`. `satellite_weather` loads DWD MTG, LSA SAF and SARAH‑3 in their native 10-, 15- and 30-minute resolutions. It shifts trailing averages to their interval centres and chooses the source with the most valid minutes each UTC hour, preferring the finer source when coverage is equal. The matcher joins PV minutes only inside a returned interval. Completed date blocks are cached under `/state/training-weather/satellite/` by coordinates and provider. With ERA5 enabled, the satellite irradiance drives the local sky filter and the direct-light fit. ERA5 supplies the thermal inputs. The profile records sample counts per satellite source. [Open-Meteo satellite API and upstream attribution](https://open-meteo.com/en/docs/satellite-radiation-api)

An optional `training_station.sources` list contains one to three unique satellite model IDs. The order breaks ties in hourly coverage. Custom selections have a profile suffix derived from the ordered list. The site ID and irradiation cache are shared. `GET /api/config` includes the catalogue for the selector. `POST /api/training-recommendation` accepts the setup form, checks PV days through the training cutoff, and reports paired irradiance coverage for individual sources, the automatic chain and up to ten nearby stations. It returns a recommendation and the thresholds used. The handler does not save settings.

`POST /api/stations` lists nearby DWD, GeoSphere Austria, MeteoSwiss and registered local CSV stations. To register a local station, add an object with `file`, `name`, `source`, `latitude`, `longitude` and `elevation_m` to the JSON array in `/state/weather-stations/stations.json`. `file` is the CSV filename in that directory. The search derives dates from valid rows within the configured training period. The selection stores the provider and station ID or CSV filename. The overlap check then compares the actual station rows with available PV days.

s’s optional `beam_transmission` as sorted pairs of solar-position cell and transmission in per mille. The cell uses half-degree azimuth and elevation, with 720 azimuth cells per elevation row. The trainer needs at least five agreeing dates for modeled archive cells and three for fine observations. Each cell pools evidence at the same azimuth and within 1.5° of elevation. `observed_beam_cells` identifies cells supported by independent fine irradiance measurements. These can reduce the weight of an unusually high learned clear-sky curve when repeated beam attenuation supports a lower result. `diffuse_calibration` stores optional clear and overcast multipliers fitted from stable intervals with little direct light on the roof. The weather forecast scales the direct and diffuse terms separately. Manual watt corrections take precedence.

`beam_projection()` uses the same directional transmission for clear and weather power. `guard_attenuation_islands()` limits a strong isolated loss only when the median angular loss is lower on each side of the current time, sampled 5, 7.5 and 10 minutes away. The independent minute watt curve needs good coverage and must show no matching dip. Where a saved terrain horizon blocks direct light within the tested ±20-minute window, the directional loss retains its original weight. The checks use the actual solar path and work for individual timestamps as well as a batch. This uses the existing profile fields.

Before training, `training_quality.py` flags sustained nearly identical measurements between differently oriented or sized PV arrays and checks the physical range for each string. It also checks for sustained power excess against the configured roof plane using an open-horizon clear-sky projection at a common cell temperature. The allowance covers brief irradiance peaks, cold modules and approximate roof settings. The masks cover PV quarters and their minute readings. The profile stores a diagnostic summary under `history_quality` and the debug log lists the affected scopes and dates. The source data and caches keep their original values.

`solar_training_windows.py` verifies continuous irradiance and exposure on each module plane. Sustained direct irradiance and a low diffuse fraction can confirm short measured windows when horizontal irradiance is outside the modeled band. The measured path starts at 4° solar elevation. Above 16° its minimum direct irradiance also scales with the modeled direct component. Coarse 16–30 minute readings supplement groups of consistent PV quarters. They do not feed minute-level beam cells. The nightly checks use the same fine-interval confirmation. `tiles.coverage_pct` counts adequately sampled observation dates separately, including repeated dates across years. `tiles.irradiance_coverage_pct` records the subset corroborated by fine measured irradiance. With only PV readings, coverage is capped at 60% unless a user-reported window provides more support. `calibration_samples()` estimates the unshaded gain across several days and solar-angle sectors. The optional `calibration` scales calculated direct and diffuse power once. Learned and manually corrected watts remain absolute.

After smoothing, `reconcile_observations()` compares the five-minute profile with per-day medians from independently verified sunshine within seven calendar days. `irradiance_reference()` adjusts these readings within a bounded range to prevent systematic differences in modeled irradiance from biasing measured power. At least four days and an agreeing majority are needed. Half-hour observations can corroborate sustained differences. Raising the profile on that basis requires additional days and enough irradiance on the roof.

`newer_shade_slots()` can give the latest season precedence when recent and earlier readings agree within their own groups but show a sustained change between them. For each five-minute bin it needs at least four recent sunny dates within seven days of the target calendar date, with dates on both sides and at least three PV minutes backed by fine irradiance per date. It also needs four earlier independently verified sunny dates, which can include coarser irradiance. At least 75% of each group must agree with its own median. The difference must run in the same direction for four consecutive bins, exceed 18% of the higher median and twice the noise floor, and coincide with a shift of at least 0.15 in the measured-to-expected power ratio. The shaded group must have a ratio below 0.78. December and January readings can belong to the same season. Where this test does not qualify, two agreeing recent seasons can still outweigh an older pattern. Wattmorgen 1.2.0 upgrades the stored profile from V11 to V12. Startup checks both the profile version and its revision marker before reusing prior training results.

`reconcile_shape()` then checks short reversals against covered five-minute bins from distinct sunny days within 14 calendar days. Each observation must cover the entire feature. Agreement on a recurring feature protects it. The trainer applies reported observations after both checks.

`GET /api/config` includes `training_default_offer` for saved installations with alternative training sources. `POST /api/training-default-recommendation` records either acceptance or dismissal in the state directory. Acceptance updates only the selected training weather sources and schedules retraining.

### Terrain horizon

`POST /api/terrain-horizon` fetches the optional horizon for the submitted site coordinates. PVGIS uses zero at south. The stored `terrain_horizon` object records `source`, `latitude`, `longitude` and `points` as north-based, clockwise azimuth and elevation pairs. The runtime reads the snapshot from configuration. It does not retrieve the horizon while publishing forecasts. The site directory and raw PV cache are shared. The profile filename and training signature depend on the horizon points, so profiles for different horizons stay reusable when switching settings.

`power_curves()` applies the terrain mask once to the calculated direct components. At hidden positions the measured-base curve can contribute up to the diffuse and reflected reference. Physically learned direct transmission acts on the remaining direct light. The direct-light fit and unshaded calibration exclude terrain-hidden measurements. Active manual watt corrections can override a terrain estimate. The model checkpoint stores the validated horizon with its other forecast inputs. [PVGIS horizon endpoint](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/using-pvgis-5/api-non-interactive-service_en#3-horizon-profile)

`publish_clear()` passes `clear_interval_minutes=15` to `prediction_curves()`. The input timestamps mark interval centres. `crossing_minutes()` checks terrain visibility at the centre of each minute. In intervals containing both sunlit and terrain-shaded minutes, `power_curves()` averages the resulting power and learned and manual shares before `publish_clear()` aggregates the display values and daily yields. Other clear-sky intervals use their centre values. Weather forecasts and manual previews use point values.

### Calculated starting profile and site changes

`settings.normalize()` requires `strings[].geometry` with `kwp`, `azimuth` and `tilt` for each string. `inverter` and `ac_limit_w` are optional. The setup interface exposes older configurations so users can fill in missing module settings. `physical_components()` projects irradiance to the roof plane, calculates PVWatts power with Faiman cell temperature and separates direct and diffuse components. The diffuse component includes ground reflections. The displayed clear-sky curve uses monthly climatology interpolated to the local calendar day. The forecast's internal shade transfer uses a fixed reference to keep fully specified weather calculations independent of that display setting. A missing forecast temperature uses the local climatology. A shared inverter limits combined string power.

`shade_profile.weather_power()` uses the learned or manually corrected clear-sky profile even with full measurement coverage. If learned output falls below simulated clear-sky output, it reduces direct irradiance first, then the diffuse component. The resulting shade factors apply to the corresponding components of the weather data. If measured output exceeds the simulation, the surplus is bounded by the total and the direct irradiance ratios. The forecast and each ensemble member share this path.

For strings with measurements, training records `coverage_pct` for each calendar day and solar quarter-hour. `support_grid()` assesses at least six measured minutes per quarter-hour and weights nearby days. Preview and output use the same weights to blend learned and calculated power. The starting profile supplies output wherever there is no suitable historical window. Installations with no source can start with `influx: null` and configure `output_influx`.

When extending a site, `setup_server.reusable_profile()` can reuse profiles of strings with the same measurements, provided the location, time zone, history start date and source connection match. The new site directory receives the matching profiles and is retrained. The API stores those profiles before saving the configuration so the worker can load them immediately.

### 5.2 Manual corrections and weather

`shade_overrides` stores watt values by string ID, `MM-DD` and local time. `shade_periods` stores recurring ranges in `MM-DD` format with two to 24 matching time and watt anchors at each endpoint. Newly edited observations also carry the original `date` as `YYYY-MM-DD`. `manual_shade.py` matches archived weather and normalises both endpoints before `period_points()` interpolates the dates. `apply_overrides()` renders the adjustment once, so editing or removing a point does not leave a second copy in the fitted array. It shares the 3:1 adjustment and seasonal taper with `apply_clear_reports()`. V12 stores a packed mask of the independent reference minutes and the `manual_shade_signature`. A changed signature or older format schedules training for measured strings. Reports are read again from the persistent queue. The forecast worker activates the result and recalculates without a container restart.

The worker resolves the configured chain through `weather_models`. `weather_from_snapshot()` includes intervals with all required PV weather fields. The weather-only and curve with live corrections share the first available model at each timestamp. `on_weather_grid()` samples covered quarters and interpolates between adjacent values from the same model. `apply_live_power()` adjusts the curve with live correction using recent PV measurements and fades into the weather forecast by minute 60.

#### Adding a weather model

1. Add a provider module under `app/weather_models/` that exports `MODELS` with a `WeatherModel` per model. Register it in `weather_models/__init__.py`. The configuration stores the stable `key`. Forecast points carry the provider's API model name.
2. Specify the endpoint, model ID, grid resolution, run interval and horizon. Providers with a different API can supply `fetch(params, timeout)`. The worker and coverage check expect the same Open-Meteo-compatible response, with UTC timestamps, irradiance in W/m² and wind in m/s. Irradiance refers to the interval before the timestamp. Raise `OutsideModelGrid` when the location is outside the grid. The tooltip and individual-model selector read the model metadata.
3. For ensembles, set the Open-Meteo Ensemble API model name in `EnsembleSource`. A custom reader receives the weather point, current weather series, UTC time range and percentile. Return equally indexed quarter-hour series with `ghi`, `dni`, `dhi`, `temp` and `wind`, plus the raw response and model run time for the archive. Index values indicate the start of the interval. For published fixed quantiles, return lower bound, median and upper bound in that order and set `fixed_percentile`. Temperature is in °C and wind in m/s.
4. Where needed, extend `COUNTRY_PRESETS` with the model order, German and English labels, and a polygon in `country-borders.json`. The setup interface uses the site coordinates to recommend a country profile. Test complete data, coverage at the grid edge and transitions to the next model. [Natural Earth boundaries via geo-countries](https://github.com/datasets/geo-countries/tree/72f7d8069cbeef76757b3a49a1c38f8a7b5b5fd0)

Time series use UTC internally. Calendar boundaries and shade correction times use the site time zone. Power uses W and daily energy uses kWh. For changes to time handling, test 23- and 25-hour daylight saving days and 29 February. Treat missing measurements as gaps unless the calculation supports a value of 0 W.

DWD MOSMIX-L selects stations from the bundled [DWD station index](app/weather_models/mosmix-stations.json.license). To refresh the index, extract ID, name, latitude and longitude for rows with `Rad1h` flags composed of `+` and `o`. Convert DWD degree-minute coordinates to decimal degrees. Keep the source notice with the derived data. Runtime fetches the latest KMZ for candidate stations.

The custom chain is validated in `weather_models.normalize_chain()` and expanded by `weather_choices()`. Keep the slot order stable and deduplicate model fetches. `data_sources.model_run()` keeps iLMeteo GRIB fetches off the main forecast path. Paid providers authenticate through a separate credential parameter. Keep keys out of `CFG`, archived requests and the config API response. Tests cover a partial run taking over future intervals and the selected ensemble at each point.

`weather_benchmark.py` stores the forecast available before each interval and the observed quarter-hour mean in `/state/sites/<site-id>/weather-benchmark.sqlite3`. New runs only replace future intervals. The raw records expire after a year. `ranking_days` and `ranking_daily_forecasts` store common daily evaluations for longer comparisons. `refresh_rankings()` publishes calendar periods and the all-time comparison to `weather_benchmark_ranking`. The selector uses `ranking_anchor` on daily rows and `window_start_s` / `window_end_s` to find the corresponding period.

`benchmark_ranking.py` reads the daily archive and computes the scores shared by Grafana and the setup interface. `GET /api/weather-benchmark-ranking` reads the saved site's archive and returns the first five rows of the all-time ranking. The request makes no changes to the archive and runs no weather fetches. Its waiting state gives the earliest possible ranking date in the site time zone, subject to forecast and measurement coverage. The **PV forecast** tab requests the ranking separately from the chart, which queries a selected day and roof. The query parameter `ranking` accepts `overall`, `yield` and `events`. `ranking_event_patterns` stores the event shapes for each closed day and model, and `ranking_event_days` records the backfill. Event scores use only days shared by the ranked models. Both interfaces calculate ranks from the same functions, and archived event shapes allow re-scoring after a change to the timing tolerance.

`outputs.add_benchmark_ranking()` builds the date controls, summary and table. The dashboard time picker controls the forecast charts. The comparison queries use the selected period and reference date, including the moving yesterday alias (`ranking_window=-1`). InfluxDB uses a fixed timestamp for this measurement so a new aggregate overwrites the same tagged row even when the calendar window predates the output retention period. `window_start_s` and `window_end_s` hold the displayed bounds. `weather_benchmark_overview` and `weather_benchmark` remain available to existing dashboards.

## 6. InfluxDB and Grafana

`output_config.SERIES` defines the series available for output mapping. The service writes the standard series first. The custom output uses an additional write path with separate retention, an optional separate server and configurable names for measurements, fields and tags. `influx` is the measurement source, `output_influx` is the optional separate forecast connection and `export.influx` is the optional separate export connection. `data_sources.actual()` reads from the source. Reference and error queries read from the forecast destination. InfluxDB 2.x uses the 1.x compatibility endpoint for queries and writes. The native 2.x API resolves organisations and sets up buckets and DBRP mappings.

The standard names, units, field types and tags are part of the interface for Grafana and other consumers. `clear_power`, `weather_forecast` and `weather_forecast_live` also write `calculated_pct`, `learned_pct` and `manual_pct` for the underlying clear-sky profile. When changing a measurement, check the producer in `service.py`, its entry in `SERIES`, the mapping in `outputs.py`, the exported dashboard and the admin guide together. Keep units consistent between write conversion and Grafana field settings.

Forecast evaluation uses the target timestamp and `issued_s`, the publication time in Unix seconds. `weather_forecast_live` and `weather_forecast_daily` contain the continuously refreshed forecast. Use `weather_forecast_live_runs` and `weather_forecast_day_ahead` to compare earlier publications. `clear_power` and `clear_daily` use the shade profile. `weather_forecast` publishes the configured chain before live correction. `weather_model` identifies each point's source. `model=weather` remains the storage tag for the weather-only series.

`forecast_band.refresh()` checks ensemble sources in the selected model chain every ten minutes. For RUC, `ruc_ensemble.py` reads the nearest grid point using ecCodes and DWD's native GRIB2 files. For all 20 members, it subtracts successive cumulative readings of `ASWDIR_S` and `ASWDIFD_S`. It loads the daylight hours required and caches point values for each run in memory. The earliest fetch is 50 minutes after model initialisation. Temperature and wind come from deterministic RUC. Hours are kept when at least 80% of the expected members are complete. Each point records the number used. D2, EU and Global ensembles use the Open-Meteo Ensemble API.

CH1 and CH2 also use the Open-Meteo Ensemble API. For C-LAEF, GeoSphere's point API provides P10, P50 and P90 for global irradiance based on 17 runs. The provider splits each global irradiance value into direct and diffuse irradiance using Erbs and the solar zenith angle at the quarter-hour midpoint. It then projects the three scenarios to the module plane with temperature and wind from the control run. Irradiance values represent means for the preceding hour. The C-LAEF band is available at the published percentiles.

All members use the same site settings and shade profile. Wattmorgen sums plant power per member before NumPy calculates quantiles. `forecast_band.points()` uses the ensemble associated with the model at each weather point. It adds the inverter adjustment to both bounds and floors the results at zero. `weather_forecast_bounds` records the model, interval and member count. `ensemble_issued_s` is the model run time for RUC and C-LAEF and the fetch time for the other models. `service.py` scores forecast-observation pairs above 5° of solar elevation. The dashboard excludes incomplete pairs and measured zeroes.

`forecast_band.mean_points()` uses the first available member mean per time in the selected chain. The mean is calculated from member power on the output grid and written under `ensemble_mean` for future points. The mean uses the main run when members are unavailable. `ensemble_mean_live` uses the same inverter adjustment as the weather forecast with live correction. `daily_curve_points()` combines elapsed InfluxDB points with the new forecast points and integrates each curve at the configured resolution over the site's calendar day. Incomplete daylight coverage writes `complete=0` so an older merged field cannot appear as a current total. `weather_forecast_daily` continues to expose the weather-run total for existing clients.

`outputs.grafana_dashboard()` generates InfluxQL for default and custom measurements. At import, Grafana binds `DS_PV` to the chosen data source. `scope` selects a string or the whole installation. `GRAFANA_RANGES` defines common presets in the exported `timepicker.quick_ranges`. The Today, Tomorrow and Day After Tomorrow presets round start and end to the local calendar day with `now/d`, `now+1d/d` and `now+2d/d` respectively. The one-day range covers the last 24 hours. `GRAFANA_DEFAULT_RANGE` uses yesterday through tomorrow. The seven-day preset includes two previous and four upcoming days. The one-month preset starts today and ends at `now+1M-1d/d`.

The daily yield panel reads up to eleven InfluxQL tables with distinct field aliases. The `joinByField` transformation joins them on `Time` in time-series `outer` mode. Each timestamp with data produces one row. The `organize` transformation orders the columns and labels the date column. After a change, test a mix of past and future dates, a single future day and days with incomplete series.

The error chart calculates `100 × (mean forecast − mean measurement) / mean measurement` for each display window using pairs with a 15-minute lead time. The query follows the output field mapping and uses measurements above zero. Weather forecasts and bounds use `first()` in the configured weather interval to avoid pulling in intermediate points from an older, finer resolution.

The worker samples each ensemble member on the configured output grid before computing quantiles. The Grafana series labelled **Wetterprognose** reads the raw bounds from `model=weather`. The two bounds use the weather-only power series to select timestamps, scopes and model coverage. Changing inverter readings affects only the combined bounds under `model=weather_live`. On refresh, covered future points can change. `publish_weather_changes()` preserves the issue time of unchanged points in a provider's response. Grafana filters on `ensemble_members > 0` to hide previous bounds when a matching ensemble has no forecast for the point.

**Forecast metrics.** `service.publish_overview()` reads the persisted power curves, including past slots for today. It reduces each curve independently using the grid and time zone of the installation. `output_config.OVERVIEW_FIELDS` defines the fields and units for InfluxDB, MQTT and Grafana. The Grafana export uses the `curve` variable for the metrics and the compact daily table.

**MQTT.** `mqtt_output.MqttOutput` caches standard points after the InfluxDB write. Its publisher sends a snapshot of all selected topic families at the configured interval. `GET /api/mqtt-topics` provides the full topic catalog and tooltips. `GET /api/config` includes the shorter catalog so its response can still be submitted for validation. The publisher accepts only topic keys in the catalogue. It clears older retained benchmark states and disabled topics with empty retained messages. `POST /api/mqtt-test` checks the broker using the form settings without saving them. MQTT and future weather settings do not belong to the training signature. [Format and topics](ADMIN.md#mqtt-output)

`mqtt_topics.py` defines the topic keys, both tab groups and bilingual help for each group and topic. `DEFAULT_TOPIC_KEYS` is shared by the initial selection, template exports and the Web UI reset button. `disabled_topics` preserves explicit saved selections. `enabled_live_topics` selects inverter-corrected topics and defaults to an empty list for existing configurations as well. The publisher applies the same selection when restoring data from InfluxDB and handling new points.

`mqtt_templates.py` expands the MQTT catalog across the selected scopes and shares the topic-selection rule with the publisher. It generates subscriptions, native sensor or Item bindings and charts for the selected daily series. The ZIP takes its instructions from the packaged admin guide under `/docs/`. Home Assistant's date cache reuses the `mqtt-example: series` block. Retain the marker when editing that example. The download uses `mqtt_data()` to resolve a saved password only for the same broker and user. Broker credentials go in `broker.things` for openHAB or `broker-settings.json` for Home Assistant's MQTT integration. `data-admin` links resolve to the GitHub guide in the selected language.

`outputs.grafana_package()` uses the saved destination selected by `setup_server.destination()`. URL, organisation and database determine the data source UID. The provisioning file uses the corresponding version's credentials in `secureJsonData`. The dashboard references the UID. ZIP downloads use the same-origin POST routes and return `Cache-Control: no-store`. The configuration response and dashboard-only export omit credentials.

## 7. Web interface and HTTP API

When the forecast settings tab opens with benchmarking disabled, `POST /api/weather-benchmark-tip` claims the optional tip once per installation. The setup server checks the saved setting under `SAVE_LOCK` and records the claim in `weather-benchmark-tip.json` next to the configuration. The request makes no changes to forecast settings.

When HTTP Basic authentication is enabled, all routes require the configured username and password. The default username is `admin`. POST requests use JSON. The server checks the browser origin to reject requests from other sites. The configuration response indicates whether a password or token is stored. An empty field retains a saved secret if the version, URL and username or organisation still match.

| Route | Purpose |
| --- | --- |
| `GET /` | Setup page |
| `GET /assets/wattmorgen-banner.png` and `GET /assets/wattmorgen-icon.png` | Setup header and favicon from `docs/assets/` |
| `GET /api/config` | Saved settings with secret values omitted |
| `GET /api/status` | Application version, forecast and training state, pending manual request and outstanding daily checks in `queue` |
| `GET /api/schema` | Available measurements and fields |
| `GET /api/weather-models` | Model metadata, country profiles and boundaries for recommendations and tooltips |
| `POST /api/mqtt-template` | Return a ZIP for `platform`, `language`, `prefix` and `scopes` using the same topic and scope selection keys as the MQTT configuration. The request also carries the broker endpoint, time zone, horizons and optional Discovery prefix. |
| `POST /api/options` | List databases, measurements, fields, tags or retention policies |
| `POST /api/weather-check` | Check `grid` and `model`. Return coverage by model and, when needed, a checked suggestion 8 or 24 km away. |
| `POST /api/check` | Check historical PV power and optional station coverage |
| `POST /api/stations` | Find nearby stations from DWD, GeoSphere Austria, MeteoSwiss and registered CSV files |
| `POST /api/station-check` | Check readings, cadence and overlap with days containing PV input |
| `POST /api/config` | Validate settings. An identical configuration returns `changed: false`. A changed configuration returns `changed: true` and `training` set to `queued`, `reused` or `calculated`. |
| `POST /api/preview` | Generate Line Protocol, sample queries and Grafana JSON |
| `POST /api/grafana-package` | ZIP with a dashboard and a provisioned data source for the saved InfluxDB destination |
| `POST /api/output-test` | Check destination and field types and write a point to `pv_output_test` |
| `POST /api/shade-preview` | Return the profile with saved or draft corrections. `observed: true` also requests the PV input series through the saved clear-day cutoff. |
| `POST /api/clear-report-preview` | Estimate the local effect of reporting `day` of `today` or `yesterday`. Pass `cancel` with the preview ID to discard it. |
| `POST /api/clear-report-curve` | Request the active, projected and measured power for a different `scope` of the same preview `id`. |
| `POST /api/clear-report` | Confirm the reviewed `id` and `scope` with `confirmed: true`, or withdraw a saved report with `remove: YYYY-MM-DD`. |
| `POST /api/shade` | Save corrections for the selected string and day |
| `GET /api/forecast-preview?scope=gesamt&day=0` | Read clear sky, weather and ensemble bounds without live correction from the canonical InfluxDB destination. The local date uses the site's time zone and `day` can be 0, 1 or 2. |
| `POST /api/retrain-shade` | Request manual retraining. A repeated request returns the same acceptance status while a request is pending. |

The clear-day preview reads only one local day's PV input. It estimates the change to the learned minute grid with the same 3:1 report weight as training. The preview runs that change through the existing direct and diffuse clear-sky calculation. Training applies the report after constructing the ordinary calendar profile and tapers its influence toward an independent observation or at most seven calendar days away. Drafts are held in memory for up to 30 minutes. Confirmation checks the previously displayed string, training basis and active profile before saving a report revision. It uses the same scheduler as other saved reports.

The shade endpoints accept `scope` and `date` in `YYYY-MM-DD` format. `points` contains objects with `time` and `w`. Saving an empty point list removes that day's corrections. The response includes `points` and `curve` with rows in the form `[time, learned_W, corrected_W]`.

The **Debug** tab reads `GET /api/debug-log` with an optional `before` cursor and `level` filter, then saves its own options through `POST /api/debug-log`. Downloads use `GET /api/debug-log/download` with optional `anonymous=1`. Both app processes append to `/state/debug-log.sqlite3`. Use `log_operation()` to record start, result or error of new background tasks.

## 8. Data sources and audit archive

IFS HRES uses the European IFS ensemble where available and the global IFS ensemble for remaining intervals. The separate AROME and ARPEGE ensembles require a Météo-France account. The current provider uses their deterministic forecasts. [AROME ensemble](https://www.data.gouv.fr/dataservices/api-modele-arome-prevision-densemble) · [ARPEGE ensemble](https://www.data.gouv.fr/dataservices/api-modele-arpege-prevision-densemble)

`weather_schedule.py` gates requests by publication window and availability metadata. Forecasts and benchmarks share the main-run cache by model and location. Ensembles follow independent schedules. `weather_models.kachelmann.fetch()` claims one request per point, grid and UTC window in `/state/paid-weather-quota.sqlite3` before calling the paid endpoint. It stores the most recent usable response for each grid in the same database. The setup check and forecast worker share the rolling request budget and grid cache across processes. The hourly grid has reserved capacity. A delayed or failed coarse request leaves the hourly schedule in effect.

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

`audit_privacy.py` keeps only allowlisted plant data in model checkpoints. At startup it migrates each local archive in place, preserving snapshot keys and updating payload checksums. Previously downloaded files are outside the migration.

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
4. For output changes, check timestamp, field type, unit and retention at the destination. Verify the default output and custom mappings. For connection changes, test each mixed direction between InfluxDB 1.x and 2.x. For Grafana changes, import the generated JSON and switch between an individual string and the whole installation. Test the configured model order, model transitions in the forecast and both bounds, partial updates to future timestamps, and intervals without matching ensemble coverage.
5. Update the English and German versions of **README**, **ADMIN** and **DEVELOPMENT** together. Keep the installation steps, operating guide, interfaces and data formats aligned. Update `config.example.json` or `.env.example` when settings change.
6. Verify that the source archive contains both documentation languages, agent instructions, licences, platform builds, the Unraid template, example configuration, tests and source. Add the AGPL notice to new source files. Record third-party data separately. The country boundary attribution is in [country-borders.json.license](app/weather_models/country-borders.json.license), and [PDDL-1.0.txt](LICENSES/PDDL-1.0.txt) contains the text for that bundled dataset.

The synthetic regression tests use the example installation and run without an InfluxDB instance.

```sh
docker build -t pv-prognose-dev .
docker run --rm --entrypoint python -e PYTHONPATH=/app -e PV_CONFIG=/project/config.example.json -v "$PWD:/project:ro" pv-prognose-dev -m unittest discover -s /project/tests
```

The optional network tests in `tests/test_audit_network.py` use two disposable InfluxDB 1.x instances at `audit-primary:8086` and `audit-extra:8086`, plus a Mosquitto broker at `audit-mqtt:1883`. Use a private Docker network with those aliases and no authentication on the fixture services. Run the same command with `--network <test-network>` and `-e WM_AUDIT_NETWORK=1`. The tests create and reset their test databases and retained MQTT topics.

### Publishing platform images

Set the release version in [app/version.py](app/version.py) before building the images. Run `python scripts/release_manifest.py --write` to update the versioned tags. The release step compares each rolling tag to its versioned digest before generating a digest-pinned manifest. The server uses the same version for the Web UI header and `/api/status`.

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
python scripts/release_manifest.py --check
python scripts/release_manifest.py --verify-registry > manifest.verified.yaml
manifest-tool push from-spec manifest.verified.yaml
```

The standard Dockerfile supports local builds on AMD64 and ARM64. Apply changes for those two platforms there as well. On ARMv7, build locally with `docker build -f Dockerfile.arm32v7 -t wattmorgen:local .`.

The image health check calls the loopback route `/healthz`. A configured installation needs a fresh worker heartbeat and published weather coverage to report healthy. The normal status endpoint exposes the same forecast readiness in `forecast.ready`.

`export_queue.py` stores mapped points in `/state/influx-export.sqlite3`, keyed by destination and InfluxDB point identity. After an acknowledgement it removes only the revision that was sent. The forecast worker retries the queue every 15 seconds independently of standard publishing. MQTT startup reads only selected families in bounded time ranges. The supervisor retains retired MQTT connections in a private file until the broker acknowledges cleanup.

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
