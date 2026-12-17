# Changelog

[Deutsch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/CHANGELOG_de.md)

## 1.2.0

Changes since 1.1.0.

### Added

- Sort the weather model comparison by yield accuracy, detection of sustained peaks and dips, or a weighted combination. The default weights are 60% for yield and 40% for peaks and dips, with a matching tolerance of 60 minutes. The Wattmorgen ranking and the Grafana export use the same scores.

### Changed

- Upgrade the clear-sky profile from V11 to V12. Wattmorgen retrains configured PV measurement sources in the background after the image upgrade. It uses the compatible saved profile during training and switches to V12 as soon as the new profile is ready. Existing corrections and clear-day reports are retained.
- Use site-specific climate averages for the clear-sky curve and to fill missing temperature and wind values. Weather forecasts continue to use weather model data for the target time where available.
- Use independently confirmed sunlight to learn at low sun angles and to resolve changes in shade between seasons. Check implausible PV readings, unreliable spikes and abrupt jumps between neighbouring calendar days against the available irradiance data. Average terrain shade crossings over the output interval.
- Group clear-day reports under **Shade corrections**. When eligible reported days cover the same calendar minute, the more recent measurement has priority. Existing point corrections use the same dated, temperature-aware training path.
- Refresh the Kachelmannwetter forecast hourly, within its rolling request budget. Prefer finer grids when their coverage overlaps. The hourly grid covers up to 24 hours, the three-hour grid up to five days and the six-hour grid up to ten days.

### Fixed

- Correct the conversion of horizontal direct and diffuse radiation in GeoSphere forecasts.

## 1.1.0

Changes since 1.0.0.

### Added

- Choose a weather model for each forecast range or use an existing country preset. The expanded catalogue includes AROME, ARPEGE, HARMONIE-AROME, ALADIN/ALARO, IFS, AIFS, iLMeteo, GFS, GEM, GRAPES, Met Office Global, Open-Meteo Best Match, DWD MOSMIX-L and optional paid Kachelmannwetter. Use new irradiance ensembles for IFS, AIFS, GFS, GEM and Met Office. Compare available models against site measurements in Grafana. Select a day, week, month, year or the full recorded period, and see how many days could be compared. A one-time tip in Forecast settings points to the comparison while it is disabled. Open the site's top five models under the **PV forecast** chart, with an earliest possible date while the data is still incomplete.
- Use satellite irradiance, station data from DWD, GeoSphere Austria or MeteoSwiss, or a CSV file for shade training. Wattmorgen checks how well the source covers existing PV measurements and can recommend one. The optional PVGIS terrain horizon accounts for hills and mountains in training and forecasts.
- View clear-sky power, weather-based power and ensemble bounds without inverter correction for today, tomorrow and the following day. The **PV forecast** tab reads the configured InfluxDB output and lets you select the entire installation or an individual roof. A PayPal link below the forecast lets you support Wattmorgen.
- View ensemble mean, lower and upper bounds, daily yield, near-term power and peak times by forecast curve and roof. The ensemble mean falls back to the main run when ensemble data is unavailable, with `ensemble_members=0`.
- Publish selected power series, forecast metrics and service status over MQTT at 1, 5, 15, 30 or 60 minute intervals. Defaults include eight metrics and the full weather power series without inverter correction. Export broker and topic settings for openHAB and Home Assistant, or use optional Home Assistant discovery. Download the Grafana dashboard with the configured InfluxDB data source. [Admin guide](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md)
- Filter the diagnostic log by severity and download it as original or anonymized JSONL. It is enabled by default with seven-day retention.

- Report a clear day to give its eligible PV readings more weight in shade training. Compare the current profile, estimated change and measured power before confirming. Withdraw a saved report to recalculate without its extra weight.

### Changed

- Fetch main runs and ensembles in their respective publication windows. Retry delayed runs, share requests with the benchmark and limit Kachelmannwetter requests to 50 per key in a rolling 24-hour window. New runs update the future intervals they cover.
- Check historical PV data for duplicate series and implausible readings. Use independently confirmed sunny intervals and account for module temperature when learning direct shade separately from diffuse light. New sites with measured PV history use satellite irradiance plus ERA5 by default. Existing sites with other training sources can accept that recommendation once and retrain.
- Check for new sunny intervals an hour after local sunset. Show the training phase and progress in the Web UI, along with outstanding days and their next retry. Incomplete checks retry after an hour and survive restarts. Completed days leave the queue. Store exact monthly inputs and fitting intermediates on disk to reduce memory use.
- Reuse the current shade profile when forecast or output settings change. Retrain after a change to the training inputs or profile format. Manual retraining refreshes cached PV readings.
- Group optional settings in their own tabs. The Grafana dashboard starts with the weather forecast without live correction. The daily yield table compares the selected curve, measured yield and clear-sky potential. The previous day's forecast column and forecast error tab are removed from that dashboard.

### Fixed

- Preserve outstanding report withdrawals across restarts and prevent a superseded training result from replacing the active profile. Keep ARMv7 training and station CSV parsing compatible with pandas 1.5.

- Store weather bounds independently of inverter correction and use the ensemble for the corresponding model in the chain. Leave gaps where suitable ensemble data is unavailable. Apply the existing live adjustment consistently to the live weather curve, ensemble mean and bounds.
- Retry failed custom InfluxDB exports at the original timestamps. Validate both output connections and reject conflicting output aliases.
- Keep MQTT topics and Home Assistant discovery in sync with the current selections. Clear retained messages on deselection, broker changes or disabling MQTT.
- Cap the forecast curves at the configured AC limit and account for partial hours during daylight-saving transitions when calculating yield.
- Keep the setup page accessible when the settings file is damaged. Omit connection secrets from local audit snapshots.

### InfluxDB migration

Update external dashboards and queries that use the standard measurements below. Older measurements follow their configured retention policy. The update preserves configured measurement and field aliases in custom output. Update filters on `model` as well. In 1.0.0, `laufzeit.weather_power` used `d2` and the other listed measurements used `prognose`. If you are upgrading from 1.0.1, the bounds' `d2` tag becomes `weather` and their `prognose` tag becomes `weather_live`.

| 1.0.0 measurement | 1.1.0 measurement | `model` in 1.1.0 |
| --- | --- | --- |
| `laufzeit.forecast` | `laufzeit.weather_forecast_live` | `weather_live` |
| `laufzeit.weather_power` | `laufzeit.weather_forecast` | `weather` |
| `laufzeit.forecast_band` | `laufzeit.weather_forecast_bounds` | `weather`, `weather_live` |
| `laufzeit.daily_forecast` | `laufzeit.weather_forecast_daily` | `weather` |
| `laufzeit.forecast_runs` | `laufzeit.weather_forecast_live_runs` | `weather_live` |
| `laufzeit.day_ahead` | `laufzeit.weather_forecast_day_ahead` | `weather` |

New series include `laufzeit.ensemble_mean`, `laufzeit.ensemble_mean_live`, `laufzeit.forecast_daily_by_curve` and `laufzeit.forecast_overview`. [InfluxDB output fields](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#influxdb-output)

## 1.0.0

### Added

- Initial release. Configure PV strings in the Web UI, learn recurring shade from PV measurements, and forecast power and daily yield using the selected weather models.
- Support InfluxDB 1.x and 2.x and provide a downloadable Grafana dashboard.
