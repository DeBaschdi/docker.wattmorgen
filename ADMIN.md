# Wattmorgen administration guide

[Deutsch](ADMIN_de.md)

[Setup](#setup) · [Restore](#restoring-the-state-volume) · [Training](#how-the-first-clear-sky-profile-is-learned) · [Forecasts](#forecast-horizons) · [InfluxDB](#influxdb-output) · [Home automation](#home-automation) · [Grafana](#grafana-and-forecast-evaluation) · [Troubleshooting](#troubleshooting)

## Running the container

Before updating the image, back up the entire volume or host directory mounted at `/state`. It contains the site configuration, InfluxDB credentials, trained profiles, manual shade corrections and the audit archive. Store the backup where access is restricted. You can briefly stop the service to make a consistent copy. InfluxDB stores the measurements separately.

To update an install that uses a rolling tag, run `docker compose pull` followed by `docker compose up -d`. For a pinned install, choose the new tag in `PV_IMAGE` first. Keep the Compose project name or the mounted appdata path so Wattmorgen can reuse its state. Local build instructions are in the [development guide](DEVELOPMENT.md#3-running-and-debugging-locally).

At startup, the container sets the owner of the state directory to `USER_ID:GROUP_ID` and runs the Python service with those IDs. Before changing IDs, make sure the new user can access existing files and subdirectories. When using Docker's `--user` option, prepare the volume for those IDs before starting. The standard IDs are `10001:10001`.

The Docker log shows the Wattmorgen version and the donation link when the service starts.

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
| New system without recorded PV power | Leave **Read PV measurements (optional)** blank and enter each string's module data. Under **InfluxDB → Store forecasts**, enter a writable destination. The calculated profile supplies the initial forecasts. |
| Existing PV data in InfluxDB 1.x, forecasts in 2.x | Under **Read PV measurements (optional)**, select 1.x and map the W or kW fields. Set **Use PV readings from** to the first date you want to use for training. Enable **Separate forecast connection**, select 2.x and enter the organisation, token and destination DBRP name. Run **Test writing** before saving. |

### Authentication and embedding

The browser prompts for a username and password by default. The interface starts in English. Use the language selector in the upper right to switch to German. The browser remembers the choice and keeps your current inputs when you change languages. The question mark at each setting explains its purpose and accepts taps on touchscreens.

`PV_SETUP_USERNAME` defaults to `admin`. Set the password with `PV_SETUP_PASSWORD` or a file referenced by `PV_SETUP_PASSWORD_FILE`. Set `PV_SETUP_AUTH=false` to disable the password prompt. To embed the page, set `PV_SETUP_FRAME_ORIGINS` to a space-separated list of allowed parent origins, such as `https://openhab.example.net`. The browser blocks embedding when the list is empty. If you disable sign-in, restrict access through your proxy or network.

### Starting without measurements and adding strings

The starting profile computes irradiance on each module surface and converts it to power at one-minute intervals. The weather forecast calculates direct, diffuse and reflected irradiance on that surface and accounts for temperature and wind. It uses this calculation even when the shade profile has full measurement coverage. Where measured power falls below the simulated output of an unshaded roof, the model reduces the direct component first. This allows a shaded surface to produce power from diffuse light on cloudy days. If strings share an inverter, give them the same inverter name and AC power limit. Wattmorgen allocates that limit proportionally across their calculated output. [pvlib irradiance on a tilted surface](https://pvlib-python.readthedocs.io/en/stable/reference/generated/pvlib.irradiance.get_total_irradiance.html)

A new string begins with its calculated profile. Where training finds enough usable sunny measurements, it blends in the measured curve. When you extend the installation, Wattmorgen reuses profiles for existing strings whose measurement mappings match. You can add a measurement source later.

Wattmorgen interpolates monthly NASA POWER averages at the installation coordinates to get typical air temperature and wind for each day. Those conditions are used for the clear-sky curve. The PV weather forecast uses the temperature and wind from the selected weather model. When its temperature is missing for an interval, Wattmorgen uses the daily local average. [NASA POWER climatology](https://power.larc.nasa.gov/docs/services/api/temporal/climatology/)

### Combining InfluxDB versions

Select the source version under **Read PV measurements (optional)**. To use a different server or InfluxDB version for forecasts, enable **Separate forecast connection** under **InfluxDB → Store forecasts**. Either version can serve as source or destination. Custom exports can use a third connection.

- **InfluxDB 1.x** uses a username and password if the server requires authentication.
- **InfluxDB 2.x** uses an organisation and API token. The source selector uses an InfluxQL database name. A DBRP mapping links that name to the default bucket. If the bucket is missing from the list, check the mapping and the token's read permissions. [InfluxDB DBRP mappings](https://docs.influxdata.com/influxdb/v2/query-data/influxql/dbrp/)
- For InfluxDB 2.x output, Wattmorgen uses existing mappings or creates the required buckets and mappings. The defaults are `pv_prognose` for daily reference data and `pv_prognose/laufzeit` for time series. Give the token the required organisation, bucket and DBRP permissions. Preconfigured buckets and mappings retain their retention settings.

#### Terrain horizon

In the **Location** tab, choose **Fetch horizon from PVGIS** and check the elevations in the preview. **Save and start** applies the horizon to the site. Wattmorgen sends the latitude and longitude shown in the form to PVGIS for this request. It stores the returned skyline and uses it offline. Fetch a new profile if you move the site. To disable terrain shading, choose **Remove horizon** and save. [PVGIS terrain horizon](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/using-pvgis-5/pvgis-5-tools/horizon-profile_en)

The horizon represents hills and mountains. When the sun is behind it, the calculation removes direct sunlight and keeps the diffuse and reflected components. Local obstacles still belong in the learned profile and manual corrections. Manual watt corrections take precedence. Enabling or replacing the horizon starts new training if you have assigned PV readings. Disabling it reuses a compatible profile for the previous setting if one exists.

When the sun crosses the terrain horizon within a quarter hour, Wattmorgen averages the predicted minute values for the published clear-sky profile. This accounts for the minutes with direct sunlight when calculating the displayed power and daily yield.

## Measurement requirements for training

- Supply instantaneous electrical PV power per string as a numeric historical field. Convert cumulative energy counters in Wh or kWh to power before use.
- Prefer one reading per minute. Training requires at least six readings per 15-minute window and enough sunny windows. Measurements across multiple seasons improve coverage.
- Provide read permissions on the source and write permissions on a separate forecast database. If the token cannot create databases or retention policies, create them in InfluxDB first.

### Weather data for shade training

Under **Training → Shade training data**, the ERA5 switch and weather station selector are independent. With ERA5 off and no station selected, Wattmorgen uses only PV readings and solar position. With ERA5 on and no station, Wattmorgen adds historical weather for your site. Choose a DWD, GeoSphere Austria, MeteoSwiss or CSV station with either ERA5 setting. When both are enabled, measured station values supplement ERA5. In station-only mode, Wattmorgen uses local irradiance to select training periods and fits direct-light transmission where suitable irradiance, temperature and wind readings overlap. Where station readings are missing, it uses PV readings and solar position.

New setups with PV history preselect **Satellite irradiance at the PV site** and ERA5. The same choice is available under **Configure training weather sources → Additional weather data**. This is most useful when one string or several similarly oriented strings see the same sky. A stable sunny morning or afternoon can supply training data on an otherwise cloudy day. Wattmorgen checks the direct light on each roof before using those intervals. Wattmorgen retrieves global and diffuse irradiance at the plant coordinates. It uses DWD Meteosat (10 minutes), EUMETSAT LSA SAF (15 minutes) or SARAH‑3 (30 minutes), depending on the dates and the coverage. With ERA5 enabled, satellite irradiance takes priority where available. ERA5 still supplies air temperature, wind and snow, and bridges gaps in irradiance. With ERA5 disabled, satellite values help select sunny training windows. The direct-light fit also needs suitable air temperature and wind data. The overlap check reports days with satellite and PV readings. The forecast tab controls future weather forecasts separately. [Satellite archive and data providers](https://open-meteo.com/en/docs/satellite-radiation-api)

Clouds smaller than the satellite grid, snow, unmetered inverter curtailment and shared shade can produce similar PV readings. The trainer uses independent irradiance, repeat observations at a similar solar position and inverter telemetry where supplied. Areas with little historical support lean more heavily on the calculated profile. Check recurring edges with clear-day PV data or enter manual corrections if the available observations cannot resolve them.

Fine irradiance measurements help identify recurring shade and sections of the clear-sky profile that are too high or too low. Half-hour observations can corroborate sustained differences when fine observations also support them. Raising the curve on this basis requires additional agreement across days and sufficient light on the roof.

If shade changes, for example after a tree is trimmed, Wattmorgen can prefer recent measurements. It needs at least four independently verified sunny days from the latest season spread before and after the target calendar date. The new pattern must differ from the earlier sunny measurements for at least 20 consecutive minutes, with irradiance data to support the change.

After adjusting the profile, Wattmorgen checks the remaining short reversals against complete sunny windows on separate days. When those windows agree that a feature is an artefact, Wattmorgen reconnects the adjacent segments. The diffuse-light adjustment requires multiple days with steady irradiance and little direct sunlight on the roof.

A single patch in the learned direct-light map can introduce a short dip in the forecast. Wattmorgen reduces its influence when the surrounding positions on the sun's path and the profile learned from PV power measurements both support a steadier curve. A nearby terrain edge or a matching dip in the learned PV profile preserves the shade.

An existing setup with a different training source gets a one-time notice. **Apply and retrain** updates the weather sources for training and starts a fresh profile. **Dismiss notice** keeps the saved selection. When a later image changes the profile format, Wattmorgen retrains saved PV sources in the background. Ordinary image restarts reuse the current profile. If satellite observations are temporarily unavailable, Wattmorgen keeps a compatible profile learned with satellite data. An initial run can use the remaining weather and PV data.

**Satellite sources** offers automatic selection, a single source or an ordered list. Automatic selection uses the source that covers the most valid minutes each hour and prefers the finer resolution when coverage is equal. With a custom order, your preference breaks ties and a fallback can fill an incomplete hour. Set only the first source to use it on its own.

**Find suitable weather data** checks the selected PV history, the satellite archives and the ten nearest station candidates. A day counts if it has PV readings and at least 60 minutes with both global and diffuse irradiance at a global irradiance of at least 80 W/m². Wattmorgen prefers the nearest qualifying station within 10 km and 120 m of elevation difference. It must cover at least 60% of the PV days and at least 80% of the days covered by the automatic satellite chain. Otherwise, where satellite coverage is sufficient, it recommends the finest single source that retains at least 95% of the chain's covered days, valid minutes and minutes with 10- or 15-minute data. Otherwise it recommends the chain. The report lists each candidate, its checked overlap and either station distance and elevation or satellite resolution. A failed archive check is marked separately. **Use the recommendation** fills the form. **Save and start** applies the selection.

**Find nearby stations** compares distance, elevation and available irradiance in the chosen training period. A recommendation requires 90 days with global and diffuse radiation across four seasons, within 35 km and 150 m of site elevation. **Match station data against PV history** reports actual overlap separately for each measured variable. CSV entries can be registered in `/state/weather-stations/stations.json`. Forecast weather has its own setting. Station sources are [DWD Open Data](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/), [GeoSphere Austria, CC BY 4.0](https://data.hub.geosphere.at/en/dataset/klima-v2-10min) and [MeteoSwiss Open Data](https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations).

For CSV input, place the comma-separated UTF-8 file in `/state/weather-stations/` and enter its filename. Column `time` uses ISO 8601 with an offset, for example `2025-05-11T09:05:00Z`. Include one or more of `ghi_w_m2`, `dhi_w_m2`, `temp_c` and `wind_m_s`. For mean readings, use the interval midpoint. Station observations are matched within five minutes. Temperature and wind can supplement the archive independently. Paired global and diffuse irradiance can corroborate sunny windows. Consecutive averages from 1 to 15 minutes can also support the direct-light profile. Wattmorgen matches PV power to the same observation interval and confirms each solar position on at least three independent days. Consistently clear hours from the local weather archive also support the direct-light profile when minute-level PV data agrees on at least five independent days. Wattmorgen prefers verified short station intervals for overlapping solar positions. Hourly station files and global irradiance without diffuse readings remain useful for checking the weather context.

With ERA5 enabled, training estimates historical module temperature from irradiance, air temperature and wind, and normalises recorded PV power to 25 °C. With a station alone, suitable station temperatures and wind are used when estimating direct-light transmission. Set the optional power temperature coefficient per string to the datasheet value in %/°C. The default is −0.4. The forecast still uses the model's predicted temperature and wind.

## Saving and training duration

While training runs, the header shows the current stage and overall progress. In **Shade training** you also see the inputs in use and a separate progress bar for the current stage. Wattmorgen lists only the configured stages, such as ERA5, satellite or station data, and the saved PVGIS horizon.

**Save and start** tells you whether the settings stayed the same, Wattmorgen can use an existing profile, or shade training is starting. Changes to the site, mapped PV history, measured string geometry or historical weather sources require training if there is no compatible saved profile. The forecast horizon, export settings and manual shade points reuse the trained profile. A system without mapped measurements uses its calculated profile. During training, the status shows the queue, the current step and the percentage completed. At the end it shows the elapsed time or the cause of an error.

A manual retrain refreshes cached PV readings for older months. When the geometry, measurement mapping or weather source changes, the affected strings use their calculated profile until new measurements support a learned profile.

To rebuild the profile, open **Shade training** and select **Retrain shade profile**. Save at least one string with a PV measurement series first. The button uses the saved settings and shows when training is queued, how far it has progressed and whether it succeeded. Forecasts use the current profile during training. Saved corrections take precedence in the new profile.

## How the first clear-sky profile is learned

1. Wattmorgen reads historical power measurements from the selected start date. It groups them into 15-minute windows for quality checks and loads minute-level readings to build the profile.
2. For each string, it compares each window with high measured output at a similar time of year and solar time. Historical weather provides information on irradiance, cloud and snow. When the sun is low, fine irradiance measurements can confirm a sunny spell from sustained direct light and a low diffuse fraction. Sunny mornings and afternoons can contribute on their own. If an AC limit is configured, Wattmorgen discards measurements from periods when the inverter was limited.
3. When power drops at the same time on multiple well-lit strings, the filter discards the dip as a shared irradiance disturbance. It compares short dips with nearby minutes and checks longer transitions against the brighter side. A dip on a single roof surface remains a candidate for local shade.
4. Each string has a grid of 366 calendar days and 1,440 solar-time positions. The model uses the median of confirmed measurements for each position. It interpolates missing days between the nearest sunny windows before and after the date, including across New Year.
5. Wattmorgen then looks for the highest plausible historical reading for each string, calendar day and solar minute. That reading can raise an interpolated value or a lower median derived from confirmed measurements. The neighbouring readings and the shape of the profile help reject isolated spikes. A minute with virtually no useful historical data can remain at 0 W.
6. For short dips, the service checks for brighter readings on both sides of the calendar date. Several readings must support the higher output across the whole interval. To assess peaks, it compares their shape and height across similar days. If enough evidence from both sides shows that a peak is untypical, it interpolates a smooth curve through the surrounding points. Recurring shade edges and dips keep their minute resolution. At a confirmed falling edge, the service smooths brief increases.

The twilight model uses historical output at low solar elevations, grouped by season. It evaluates morning and evening separately. As the sun rises, the output gradually blends into the main shade profile. Stable, measured direct light can support learning in this transition. Well-observed dates count separately across years. If several nearby dates show consistently low output during measured sunlight, that evidence limits high candidates or interpolation in the shaded interval. With only PV readings, the calculated profile continues to contribute where Wattmorgen cannot corroborate historic sunlight. For a single string or several strings facing the same way, use compatible satellite or station data when available.

Wattmorgen excludes sustained power far above what the configured roof can produce at that sun position. This can catch an old measurement from the wrong roof even with a single configured string. A sharp drop on one calendar date can be raised when nearby dates before and after it repeatedly show stronger output under measured sunlight. The increase is limited by those measurements. Two independent low readings on the target calendar date can preserve the drop.

## Shade profile updates and live correction

- **Shade profile.** Wattmorgen checks the day's data one hour after local sunset. It can use recent PV readings with fine-grained satellite or station irradiance while ERA5 catches up. When ERA5 is enabled, recent temperature, wind and snow depth from Open-Meteo supplement the archive. Confirmation of sunlight comes from measured irradiance. With ERA5 as the sole weather source, the archive delay is about six days. The queue retains incomplete checks across restarts and retries after an hour. It removes completed days, including cloudy days with full data. It logs and removes a still incomplete entry once it is more than eight days behind the latest completed daylight day. The normal historical check can still pick up data that arrives later. The next forecast uses a successfully updated profile.
- **Memory during training.** Wattmorgen keeps intermediate fit data in a temporary file in its state directory. Leave free disk space on the `/state` volume for the training cache and that file. The monthly and per-string statistics use the same calculations. The forecasts continue to use the previous compatible profile while training runs.
- **Live correction.** Recent complete inverter readings influence the weather forecast with live correction for the next hour. They have full weight for the first 15 minutes. Their influence then fades until the curve returns to the weather-based forecast at minute 60. Later output comes from the weather data and the shade profile. Forecast errors are recorded for analysis.

Weather-model inputs are used as published. Wattmorgen archives forecasts, measurements and available satellite and station observations for evaluation.

## Editing the shade profile manually

In **Shade corrections**, select a saved string and calendar day. Add the data points you need. The form shows the learned output at each time. Enter the desired output under **Corrected power (W)**. The preview shows both curves. Hover over the chart to read the time and both values. With the chart focused, use the arrow keys to move one minute at a time. Use **×** to remove individual points. Click **Save corrections** to apply your changes. To restore the learned profile for a day, remove all that day's corrections and save.

Corrections recur each year on the same calendar day and at the same time in the site's time zone. Between points up to one hour apart, the difference from the learned curve varies linearly. A single point fades into the learned curve over 30 minutes on either side. A 29 February correction applies in leap years.

Wattmorgen gives manual observations and confirmed sunny-day measurements up to three times the weight of ordinary readings at the same solar minute. It looks up temperature and wind for the observation date in the historical measurements or archive, then in a forecast saved before the observation, then in the site's climate averages. Uncertain thermal inputs reduce the effect. For older manual points without an observation year, the site average is the reference. A correction fades toward the next independent reading, up to seven calendar days on either side. Wattmorgen retains the original corrections and applies the current rules automatically after an update.

Saving or removing a correction schedules a rebuild for strings with PV history. The correction also applies to the next forecast while the rebuild runs. An installation with module data alone applies it to the calculated curve. The setup preview shows the minute. InfluxDB shows the effect at the configured output interval.

#### Upgrading from 1.1.0 to 1.2.0

If you use historical PV measurements, Wattmorgen starts rebuilding the V11 profile as V12 after the image upgrade. Your existing settings, correction points and clear-day reports carry over. Wattmorgen starts using V12 as soon as the training finishes. Check the progress in **Shade training**. A later container restart reuses the saved V12 profile.

## Reporting a clear day

Open **Shade corrections → Report a sunny day** and select today or yesterday. The preview compares the current underlying clear-sky profile, measured PV power and an estimate with the proposed weighting. Manually entered watt corrections still apply to the generated forecast. It reads the selected day's measurements. Review the curves and confirm that there was no significant cloud cover, snow on the modules or other disruption during the reported period. **Preview today** covers the day through the last complete 15-minute interval. You can extend it by submitting again later. **Preview yesterday** covers the entire day in the site time zone.

After confirmation, Wattmorgen queues a training run and gives the eligible PV readings more weight. The resulting annual profile also uses the rest of the PV history and can differ from the preview. When reports from different years cover the same calendar day and solar minute, the newest eligible report supplies that minute. Older reports still supply minutes the newer report does not cover. A reported value gets three times the weight of the median of other suitable readings, equivalent to up to 75% of the blend when both exist. The influence fades toward the next independent measurement or within seven calendar days on either side. PV quality checks still apply. The report list shows how many quarter-hour windows qualified for the fitted profile. **View curve** selects that date in the shade correction chart above and adds the string's measured PV power up to the confirmed time. Missing measurements appear as gaps. **Withdraw report** queues a rebuild without its extra weight. A withdrawal that still affects the active profile stays pending across restarts. A new report with missing measurements can fall back to the regular historical check after nine days. Saving or deleting a manual watt correction recalculates the forecast directly.

### Editing shade across several days

Open **Edit shade profile → Edit a date range** and choose the string. Enter the start and end of the shade period with the expected watt values on both the first and last day. Wattmorgen interpolates the times and power values on the days between them. Use **Add data point** to add matching control points on both boundary dates. The power correction follows a smooth curve through the points for each day. Corrections for an individual day take precedence. The date range repeats each year and can span New Year.

## PV forecast in the Web UI

Open **PV forecast** and choose **Today**, **Tomorrow** or **Day after tomorrow**. Select the whole PV system or one roof. The chart can show the clear-sky profile, the weather forecast without live correction and both ensemble bounds without live correction. Toggle the curves independently. Point at the chart or use the arrow keys to inspect the power and the local time.

The Web UI reads the forecast from the standard output in your configured InfluxDB destination. A custom export may write additional series. Missing points and missing ensemble intervals appear as gaps. If a day exceeds the saved range, adjust it under **Forecast settings**. If the chart reports a connection failure, check the output under **InfluxDB**.

## Forecast horizons

| Series | Horizon | Output interval |
| --- | --- | --- |
| Clear-sky potential | Today plus 0–365 days. Default 365. | 15, 30 or 60 minutes. Default 60 minutes. |
| Weather forecast | Today plus 0–6 days. Default 1 day. | 5, 15, 30 or 60 minutes. Default 5 minutes. |

The clear-sky curve uses the calculated, learned and manually corrected parts of the site profile. Wattmorgen also recalculates yesterday's clear-sky curve and daily potential so the comparison uses the current profile on both sides of midnight. The weather forecast converts direct, diffuse and reflected irradiance to power on each module surface, taking shade into account. It ends where the weather data ends. A smaller output interval provides more chart points at the same weather model resolution.

Under **Weather model**, pick a country profile. At each target time, Wattmorgen uses the first model in the selected order with complete weather data.

| Profile | Model order |
| --- | --- |
| DE · Germany | ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |
| AT · Austria | C-LAEF AlpeAdria → ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |
| CH · Switzerland | ICON-CH1 → ICON-CH2 → ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |

The setup interface recommends a country profile based on the site coordinates and selects it for new installations. To change the model for an existing installation, select it and save. Local country boundaries determine the recommendation. A separate weather point changes where Wattmorgen requests the weather. The list also includes individual models and the ICON-D2 → ICON-EU combination. The **Weather model** tooltip lists all available models. It includes the run interval, grid, horizon and ensemble details where supplied. When you set a custom chain, each slot also explains the model selected there. [Natural Earth](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-admin-0-countries/)

C-LAEF supplies hourly values at 1 km resolution for up to 60 hours, CH1 at 1 km for 33 hours and CH2 at 2.1 km for 120 hours. Each forecast point identifies the model and its time resolution. [GeoSphere Austria](https://data.hub.geosphere.at/dataset/nwp-v2-1h-1km) · [MeteoSwiss](https://opendatadocs.meteoswiss.ch/de/e-forecast-data/e2-e3-numerical-weather-forecasting-model) · [DWD models in Open-Meteo](https://open-meteo.com/en/docs/dwd-api)

**Check weather data** reports which selected models provide complete irradiance and weather data for the site or the separate weather point. The setup interface also checks before saving. If the preferred model lacks data for that point, Wattmorgen checks locations 8 and 24 km away. **Use suggested weather point** fills in the weather coordinates. The original site coordinates still determine sun position and shade. Weather providers receive the queried coordinates. PV readings are processed in your installation. The setup interface reports a temporary provider outage separately from missing coverage.

### Custom weather chain

Under **Forecast → Weather model**, select **Custom weather chain**. Choose a model each for short, medium and long range. Wattmorgen uses the first model with complete data for each target time. The coverage of the available runs determines the transition. You can pick the same model for all three slots. Wattmorgen fetches it once per refresh.

If a new run arrives at 11:00 with data starting at 12:00, it takes over from 12:00. Elapsed intervals keep their stored forecast. Bounds use the ensemble of the active model where available. If there is no ensemble mean for that model and interval, the main run supplies the value.

The catalogue also includes AROME France, ARPEGE Europe, DMI and KNMI HARMONIE-AROME, CHMI ALADIN/ALARO, ECMWF IFS HRES, ECMWF AIFS Single, Met Office Global and iLMeteo WRF, IRIE and IRIE-AIFS. Wattmorgen loads the iLMeteo GRIB files in the background. AICON needs radiation data before Wattmorgen can use it for PV forecasting. [Open-Meteo](https://open-meteo.com/en/docs) · [iLMeteo](https://meteo3-aws.ilmeteo.it/IRIE/) · [DWD AICON fields](https://opendata.dwd.de/weather/nwp/v1/m/aicon/p/)

Open-Meteo Best Match selects weather models automatically for the weather point. NOAA GFS Global, Canada GEM Global, CMA GFS GRAPES, ECMWF IFS 0.25° and ARPEGE World are available as separate sources. DWD MOSMIX-L uses the nearest available forecast station with global irradiance within 75 km. Wattmorgen estimates direct and diffuse irradiance from the hourly MOSMIX global irradiance. The weather check displays the station and distance. [Open-Meteo model catalogue](https://open-meteo.com/en/docs) · [DWD MOSMIX-L](https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX_L/single_stations/)

### Model updates and ensembles

Wattmorgen checks main runs and ensembles near their separate publication windows, using provider metadata where available. It keeps recent usable data while waiting for a delayed run. Repeated failures increase the retry delay. Forecast and benchmark jobs at the same weather point share the fetched run. [Model availability](https://open-meteo.com/en/docs/model-updates)

Supported irradiance ensembles include ICON, IFS, AIFS, GFS, GEM and Met Office. For IFS HRES the global IFS ensemble fills gaps in European coverage. Intervals need at least 80% of the expected members. C-LAEF provides published quantiles. If ensemble data is missing for the selected model, site or time, the ensemble mean uses the main run for that slot and the bounds remain open. [Ensemble API](https://open-meteo.com/en/docs/ensemble-api)

### Kachelmannwetter Premium

Select **Kachelmannwetter Premium · Paid** on its own or in a chain. Register your weather point in the subscription portal, create an API key and enter it on the **Forecast settings** tab. Select **Check weather data** to verify the point and key, then save. Private Plus subscriptions cover non-commercial use. Use an appropriate business subscription for commercial installations. The key stays in the persistent configuration and is omitted from the configuration API response, forecast archive and exports.

The official Advanced Forecast API provides global radiation. The provider chooses the model and grid at the registered point. The API offers hourly data up to 24 hours, three-hour totals up to 120 hours and six-hour totals up to 240 hours. Wattmorgen prefers the finer data where intervals overlap and distributes longer radiation totals by solar position. [Kachelmannwetter API](https://api.kachelmannwetter.com/v02/_doc.html) · [Meteologix account portal](https://accounts.meteologix.com/subscriptions)

Wattmorgen checks the hourly and three-hour grids each hour. For forecasts that need the six-hour grid, it checks that grid once per day. This uses 49 requests in 24 hours at the full horizon. Forecast and setup requests share a local limit of 50 calls per API key in any rolling 24-hour period. Wattmorgen reserves room for the hourly grid, defers coarser requests if needed and keeps each grid's last usable response across restarts. It respects the provider's retry header. [Kachelmannwetter API](https://api.kachelmannwetter.com/v02/)

### Site benchmark

**Tip.** Use the benchmark to find out which weather model predicts PV yield best at your selected weather location. Give it several comparable days before switching models. Wattmorgen shows this tip once per installation when you open **Forecast settings** with the benchmark disabled.

Enable **Weather model benchmarking** on the **Forecast settings** tab after mapping a measurement series for each PV string. Wattmorgen starts collecting forecasts for all available providers at the configured weather point. The benchmark runs for freely available models without credentials. Expand **Kachelmannwetter Premium · Paid** and save an API key to include that provider. Every model uses the same PV configuration and shade profile. The benchmark uses main runs without inverter correction. New runs take over future intervals as they do for the normal forecast.

Use **Save and start** to begin collecting data. Once the benchmark is active, **View ranking** in **Forecast settings** opens the weather model comparison below the **PV forecast** chart. The top five cover the whole installation over the entire recorded period, whatever day or roof you select in the chart. While there is no qualifying day, Wattmorgen shows the earliest possible ranking date in the site time zone. The date can move if data is missing. Use the Grafana weather model comparison to inspect individual days or longer calendar periods.

After enabling the benchmark, export and import the Grafana dashboard again. **Comparison period** switches between day, week, month, year and all recorded time. The **Reference date** starts at **Yesterday**. Pick a date to show its day, Monday-to-Sunday week, month or year in the site time zone. Switching the period keeps the selected date. The summary shows the actual date range and how many completed days could be compared. Use **Ranking** to switch between the top five rows and all models.

A completed day qualifies when at least two models can be compared on the same daylight intervals, with at least four quarters and 90% of expected daylight quarters covered. Longer periods use common qualifying days. **Forecast** and **Measured** sum the same intervals for the ranked models. **Error** is signed. A positive value means the model forecast too much energy.

Use **Sort ranking by** in Wattmorgen or Grafana to rank by **Overall score**, **Yield accuracy**, or **Peak and dip detection**. Higher percentages are better.

- **Yield accuracy** subtracts the sum of absolute daily errors as a percentage of the total measured yield from 100%, with a floor of 0%. For example, forecasts of 8 and 12 kWh on two 10 kWh days give 80% accuracy and a signed error of 0%.
- **Peak and dip detection** compares sustained changes relative to the site's clear-sky potential. It uses 15-minute intervals and looks for changes of at least 20% lasting at least 30 minutes. Low light and missing quarters break the comparison. A forecast event can match one observed event of the same kind within the configured time tolerance, 60 minutes by default. Timing, duration and strength affect the percentage. Missed events and false alarms lower it.
- **Overall score** combines the percentages with a default weight of 60% for yield and 40% for events. Set the yield weight and event time tolerance under **Advanced forecast settings**. If the common comparison has no event evidence, the overall score uses yield accuracy. Archived events can be scored again when you change the tolerance.

Today can show preliminary values and forecast coverage. It qualifies for a rank after the day closes if the data coverage is sufficient. A dash means the metric is unavailable.

For custom output, select `weather_benchmark_ranking`. Wattmorgen keeps the date range and all-time result in a compact daily archive on the data volume, which preserves older evaluations after individual quarter-hour records expire.

## InfluxDB output

See the [changelog](CHANGELOG.md) for the previous measurement names and their replacements.

The standard output goes to the selected forecast database. Time series are written to `laufzeit`, which has 90-day retention. Historical daily results and training statistics use the database's default retention policy.

| Measurement | Key fields | Contents |
| --- | --- | --- |
| `laufzeit.weather_forecast_live` | `w`, `issued_s`, `weather_model`, `weather_interval_min` | Weather forecast with inverter correction for the first hour when readings are available. `model=weather_live` |
| `laufzeit.weather_forecast` | `w`, `issued_s`, `weather_model` | Power forecast from the selected weather chain before live correction. Uses `model=weather` tag. |
| `laufzeit.ensemble_mean_live` | `w`, `issued_s`, `weather_model`, `ensemble_members` | Ensemble mean with the same inverter correction as the weather forecast. `model=ens_mean_live` |
| `laufzeit.ensemble_mean` | `w`, `issued_s`, `weather_model`, `weather_interval_min`, `ensemble_members`, `ensemble_issued_s`, `ensemble_run_s` | Mean PV power across the individual ensemble members. Uses `model=ens_mean`. |
| `laufzeit.weather_forecast_bounds` | `lower_w`, `upper_w`, `percentile`, `weather_model`, `weather_interval_min`, `ensemble_members`, `ensemble_issued_s`, `issued_s` | Live-corrected bounds at `model=weather_live` and direct ensemble quantiles at `model=weather` |
| `weather_benchmark_ranking` | `rank`, `rank_overall`, `rank_yield`, `rank_events`, `overall_accuracy_pct`, `yield_accuracy_pct`, `event_accuracy_pct`, `event_days_comparable`, `event_hits`, `event_misses`, `event_false_alarms`, `forecast_kwh`, `measured_kwh`, `error_pct`, `rank_error_pct`, `days_comparable`, `days_completed`, `paired_intervals`, `window_start_s`, `window_end_s`, `window_open`, `models_ranked`, `model_available`, `forecast_coverage_pct`, `ranking_anchor` | Grafana ranking by `model`, `period` (`day`, `week`, `month`, `year`, `all`) and `ranking_window`. Daily rows carry `ranking_anchor` for the date selector. Read the local period bounds from `window_start_s` and `window_end_s` in Unix seconds. Missing ranks use `2147483647`, missing energy or coverage uses `-1`, and missing error uses `-1e25`. |
| `weather_benchmark_overview` | `rank`, `forecast_kwh`, `measured_kwh`, `error_pct`, `forecast_coverage_pct`, `paired_intervals` | Current forecast and percentage comparison by `model` and `period` (`day`, `week`, `month`, `year`). Time marks the start of the period. Missing values use `2147483647` for rank, `-1` for measured yield and `-1e25` for percentage error. |
| `weather_benchmark` | `rank`, `mae_w`, `forecast_kwh`, `measured_kwh`, `error_kwh`, `paired_intervals`, `model_intervals`, `measured_intervals`, `updated_s` | Site benchmark with `model` and `period` tags. Period is `day`, `week`, `month` or `year`. Time marks the start of the period. Uses the default retention policy. |
| `laufzeit.actual` | `w` | Measured PV power |
| `laufzeit.clear_power` | `w`, `issued_s` | Clear-sky power |
| `laufzeit.weather_forecast_daily` | `kwh`, `issued_s`, `weather_model` | Daily yield from the weather-based curve when weather data covers the whole day |
| `laufzeit.forecast_daily_by_curve` | `kwh`, `issued_s`, `complete` | Daily energy for `weather_live`, `weather`, `ens_mean`, `ens_mean_live`, `weather_live_lower`, `weather_live_upper`, `weather_lower`, `weather_upper`. Filter on `complete > 0`. |
| `laufzeit.forecast_overview` | `issued_s` and the metric fields listed below | Current forecast metrics per `scope` and `model`. Peak times are Unix milliseconds. |
| `laufzeit.clear_daily` | `kwh`, `issued_s` | Clear-sky daily yield |
| `laufzeit.weather_forecast_live_runs` | `w`, `issued_s`, `source_issued_s` | Saved short-term forecasts and hourly samples up to six days ahead |
| `laufzeit.weather_forecast_day_ahead` | `kwh`, `issued_s`, `weather_model` | First complete daily forecast from 06:00 for each lead time in days |
| `laufzeit.scores` | `abs_error_w`, `predicted_w`, `actual_w` | Errors in sampled power forecasts |
| `daily` | `kwh` | Measured daily yield and the reference forecast issued the previous day |
| `daily_scores` / `training` | `error_kwh` / training statistics | Daily error and the scope and period of profile training |

The point timestamp is the target time. `issued_s` is the publication time in Unix seconds. `scope` contains the string ID or `gesamt`. Filter by `model` to select the forecast variant. Archived forecast samples include a `lead` tag such as `15m` or `1d`.

In `weather_forecast_bounds`, `lower_w` and `upper_w` are in watts. If `percentile` is `10`, they represent the lower P10 and upper P90 bounds. Filter on `model=weather` for direct ensemble bounds from the active model. Add `ensemble_members > 0` to exclude points without matching ensemble coverage. Filter on `model=weather_live` for the same bounds shifted by the inverter adjustment during the first hour. `ensemble_issued_s` records the ensemble run time in Unix seconds, or its receipt time if the source omits the run time.

The ensemble mean follows the configured model order at each timestamp. Wattmorgen converts each member to PV power before averaging it. If individual members are unavailable for a model, its main run takes their place and sets `ensemble_members=0`. `ensemble_run_s` is the model run time in Unix seconds, or zero when the source has no run time. A new run updates future timestamps within its coverage. Historical points keep their published values.

### Custom output

Select **Custom** to export selected series to your own schema alongside the standard output. The export can use its own server, credentials, database and retention policy. You can map measurement, field and tag names. Existing names appear as suggestions. Choose W or kW for power, Wh or kWh for energy, and choose individual strings, the whole installation or both.

For example, to use an existing Grafana setup, map the forecast and measured PV power to a single measurement called `solar`, with `w` mapped to `prognose_w` and `ist_w` respectively. The model tag also identifies the kind of data. **Preview data and queries** shows example InfluxDB Line Protocol and matching InfluxQL queries.

The write test adds a point to `pv_output_test`. New retention policies use the configured duration. The setup uses existing policies and reports the affected field if the types conflict.

Before saving, **Test writing** reports the standard destination and any configured custom export separately. The custom export retries from the data volume after a temporary failure. In benchmark series, reserve the tag `period` for the timeframe.

## MQTT output

For a tile showing tomorrow's yield, select the matching metric. For a chart, select **Standard forecast → Weather power curve → Daily series**, then download your Home Assistant or openHAB template. The series gives forecast power in watts for today and each available forecast day without live inverter adjustment.

In the **MQTT** tab, enable output and enter your broker URL, for example `mqtt://broker:1883` or `mqtts://broker:8883` with a trusted server certificate. Enter broker credentials if required. Select **Test MQTT connection**, then **Save and start**. The test checks the connection and login. The broker account needs write permission for the chosen topics. Use distinct prefixes for multiple installations.

Choose **MQTT refresh interval** (1, 5, 15, 30 or 60 minutes, default 5). Wattmorgen republishes every available selected topic on each cycle, including unchanged values. Under **MQTT topics**, choose the scopes and expand each group to select individual state topics, daily series and metrics. The question marks explain the groups and each topic.

The default selection uses the weather forecast without inverter correction. It includes expected energy today, for the rest of today, tomorrow, this hour and next hour, plus power now, peak times today and tomorrow, and the complete power series for each available forecast day. **Restore defaults** applies this selection to both topic tabs. Save to activate the change. Existing saved topic selections are preserved on update.

- **Standard forecast (recommended)** uses the weather and PV system model for forecasts. It also offers actual PV readings for evaluating accuracy later. The optional power forecasts at 1, 12 and 24 hours can be selected individually.
- **Forecast with live inverter correction** includes forecasts and metrics influenced by recent inverter readings, along with their archived runs and forecast errors. The near-term values already incorporate measurements, so use the standard forecast for an independent comparison with actuals. The live topics start deselected, including when upgrading a configuration created before this choice was available.

**Select all in this tab** and **Deselect all in this tab** apply to the active tab. Saving stores both selections. To clear previously retained messages when deselecting a topic, the broker account also needs subscription access to that topic.

### Topics and JSON format

Messages use QoS 1 and are retained. Replace `wattmorgen` with your configured prefix. `<scope>` is `gesamt` for the whole installation or the PV string ID. `<measurement>` and `<model>` use the standard InfluxDB names in this guide. A missing model or lead uses `default`. Archived forecasts can have a lead such as `15m` or `1d`.

| Topic | Payload |
| --- | --- |
| `wattmorgen/availability` | Plain-text `online` or `offline` |
| `wattmorgen/status` | Current service and forecast state, version, training progress and data freshness |
| `wattmorgen/metadata` | Schema version, site time zone, string IDs, names and units |
| `wattmorgen/<scope>/state/<measurement>/<model>/<lead>` | One JSON object containing the next forecast value, today's forecast yield or the latest measurement for the topic |
| `wattmorgen/<scope>/series/<measurement>/<model>/<lead>/<date>` | JSON document with ordered points for one calendar day in the site time zone |
| `wattmorgen/<scope>/forecast/<curve>/<metric>` | JSON object with the calculation `time`, `value` and `unit` |

`time` is an ISO 8601 UTC timestamp. `issued_s` is the issue time in Unix seconds. Field names and units match the standard InfluxDB output. For ensemble means, `ensemble_members: 0` denotes a main-run fallback. For forecast bounds, it denotes missing ensemble coverage. Use InfluxDB to retrieve older history.

The status object contains `time`, `service` (running or stopped), `version`, `forecast_status` (waiting, ready, stale or error), `forecast_published_at`, `weather_received_at`, `training_status`, `training_percent` and `live_measurement`. Use the separate `availability` topic to detect an unexpected disconnect.

A state message might contain `{"time":"2026-12-12T08:00:00Z","w":3850.0,"ensemble_members":20}`. For tomorrow's total, read the first point in tomorrow's `forecast_daily_by_curve` document and take its `kwh` field.

Each metric is available for the eight `forecast_daily_by_curve` models and `klar` (clear-sky profile). For example, `wattmorgen/gesamt/forecast/weather/tomorrow_kwh` might hold `{"time":"2026-12-12T08:00:00Z","value":12.3,"unit":"kWh"}`. In openHAB use `JSONPATH($.value)`. Home Assistant discovery registers numeric and timestamp sensors when enabled. A missing metric has `value: null`.

| Metric | Meaning |
| --- | --- |
| `today_kwh`, `tomorrow_kwh` | Expected yield for the full local calendar day |
| `remaining_today_kwh` | Expected energy from calculation time to local midnight. Partial intervals are prorated. |
| `current_hour_kwh`, `next_hour_kwh` | Expected energy for the current and next complete local clock hours |
| `power_now_w`, `power_1h_w`, `power_12h_w`, `power_24h_w` | Power at the forecast grid interval covering now or the requested number of elapsed hours ahead |
| `peak_today_ms`, `peak_tomorrow_ms` | Earliest interval of peak power on the local calendar day. MQTT uses an ISO 8601 UTC timestamp under `value`. |

Today's full-day estimates use the forecast points already saved for elapsed intervals. A gap during daylight leaves the affected sum or peak unavailable. A curve with no positive power has no peak time.

Example from `wattmorgen/gesamt/series/ensemble_mean_live/ens_mean_live/default/2026-12-12`.

```json
{
  "schema": 1,
  "date": "2026-12-12",
  "points": [
    {"time": "2026-12-12T08:00:00Z", "w": 3850.0, "ensemble_members": 20},
    {"time": "2026-12-12T08:05:00Z", "w": 3920.0, "ensemble_members": 20}
  ]
}
```

Use `time` as the chart's x-axis and select `w`, `lower_w`, `upper_w` or `kwh` from each point.

When you disable MQTT or change the broker or a prefix, Wattmorgen removes the corresponding retained entries on the old connection. It retries when the old broker is unavailable. The old broker account needs read and write access to the relevant topics.

## Home automation

Under **MQTT → Home automation templates**, download the ZIP for your system. It contains every selected topic for every checked array, including the whole installation if checked. Global topics such as availability are included once. The ZIP reflects the current form, including unsaved edits. Wattmorgen fills in the saved MQTT password if the broker and username match. The downloaded broker file can contain the password in plain text. Save in Wattmorgen to publish that selection. After changing topics or arrays, export again and replace the old configuration files. `topics.txt` lists the subscriptions.

Connect Wattmorgen and your home automation system to the same MQTT broker. In Wattmorgen select **MQTT → Standard forecast (recommended)** and enable **Yield tomorrow** under **Weather forecast · Metrics** and **Daily series** under **Weather power curve**. The examples use the prefix `wattmorgen` and the whole installation (`gesamt`). Use a string ID in place of `gesamt` for one roof.

The metric topic is `wattmorgen/gesamt/forecast/weather/tomorrow_kwh`. Power points come from `wattmorgen/gesamt/series/weather_forecast/weather/default/+`. The MQTT wildcard `+` collects all date suffixes. Each message contains one day, with `points[].time` as the target time and `points[].w` as the forecast in watts. Set **Weather · days ahead** to **6** for today and up to six additional days, depending on weather model coverage. The time series use the forecast timestamps from these messages.

### openHAB

#### Import the ZIP

1. Extract the ZIP and install the MQTT Binding and JSONPath Transformation. Reuse an existing MQTT Broker Thing. If you need a new one, copy `broker.things`, when present, to `$OPENHAB_CONF/things/`. It already contains the broker host, port, TLS setting and any credentials from Wattmorgen. If the broker Thing's UID differs from `mqtt:broker:mosquitto`, update the bridge reference in `things/wattmorgen.things`. If you also change the Generic Thing's UID, update the channel links in `items/wattmorgen.items`.
2. Copy `things/wattmorgen.things` and `items/wattmorgen.items` to the corresponding folders inside `$OPENHAB_CONF`, when present. openHAB loads them automatically. Under **Settings → Items**, use the labels to find the Wattmorgen Items you want to display.
3. If the ZIP includes daily series, install JavaScript Scripting and configure InfluxDB Persistence. With InfluxDB 1.x, change `REPLACE` to `ADD` in `automation/js/wattmorgen-weather.js` before copying it into the matching configuration folder. Create a Chart page in MainUI and paste the YAML for your array and series from `charts/` into its Code tab.

Install the **MQTT Binding** and **JSONPath Transformation**. Under **Settings → Things → Add Thing**, create an **MQTT Broker** Thing for the same broker as Wattmorgen, with its host, port and credentials. If it already exists, use its UID. The example uses `mqtt:broker:mosquitto`. Create a **Generic MQTT Thing** on that bridge and add the two read-only channels below. For file-based setup, save the same configuration in `$OPENHAB_CONF/things/wattmorgen.things`. Use the actual Thing UID in the Item links. [MQTT Things and channels](https://www.openhab.org/addons/bindings/mqtt/) · [JSONPath Transformation](https://www.openhab.org/addons/transformations/jsonpath/)

<!-- mqtt-example: things -->

```java
Thing mqtt:topic:mosquitto:wattmorgen "Wattmorgen" (mqtt:broker:mosquitto) {
    Channels:
        Type number : tomorrow "PV yield tomorrow" [
            stateTopic="wattmorgen/gesamt/forecast/weather/tomorrow_kwh",
            transformationPattern="JSONPATH($.value)", unit="kWh"
        ]
        Type string : weatherDays "PV forecast day JSON" [
            stateTopic="wattmorgen/gesamt/series/weather_forecast/weather/default/+", qos=1
        ]
}
```

Add the Items in `$OPENHAB_CONF/items/wattmorgen.items`. When creating the Thing in MainUI, link the Items to the respective channels there. The forecast power Item is populated through persistence in the chart example.

<!-- mqtt-example: items -->

```java
Number:Energy WattmorgenTomorrow "PV yield tomorrow [%.2f kWh]" { channel="mqtt:topic:mosquitto:wattmorgen:tomorrow", unit="kWh" }
String WattmorgenWeatherDay { channel="mqtt:topic:mosquitto:wattmorgen:weatherDays" }
Number WattmorgenWeatherPower "PV power forecast [%.0f W]"
```

#### Example 1 · One value from `forecast/weather`

Add a **Label Card** to a MainUI page and select `WattmorgenTomorrow` as its Item. The number channel reads `$.value` from the MQTT payload and displays the expected full-day yield for tomorrow in kWh. [MainUI Label Card](https://www.openhab.org/docs/ui/components/oh-label-card)

<!-- mqtt-example: label -->

```yaml
component: oh-label-card
config:
  title: PV yield tomorrow
  item: WattmorgenTomorrow
```

#### Example 2 · All available days from the weather series

Install **JavaScript Scripting** and **InfluxDB Persistence**. Under **Settings → Other Services → InfluxDB Persistence Service**, select a writable openHAB database or bucket. It can use the same InfluxDB server as Wattmorgen. Save the rule as `$OPENHAB_CONF/automation/js/wattmorgen-weather.js`. It reads each incoming daily document and persists its points as a batch at their target times. With InfluxDB 2.x, a new copy of the day replaces the points in the supplied time range. With InfluxDB 1.x, use `ADD` instead of `REPLACE` in the script. Values at matching timestamps are overwritten and timestamps omitted from the new packet remain stored. A fixed output interval keeps the timestamps aligned. [JavaScript Scripting and time series](https://www.openhab.org/addons/automation/jsscripting/) · [InfluxDB Persistence setup](https://www.openhab.org/addons/persistence/influxdb/)

<!-- mqtt-example: rule -->

```javascript
const { items, rules, time, triggers } = require('openhab');

rules.JSRule({
  name: 'Wattmorgen weather forecast',
  triggers: [triggers.ItemStateUpdateTrigger('WattmorgenWeatherDay')],
  execute: event => {
    let day;
    try {
      day = JSON.parse(String(event.receivedState));
    } catch {
      return;
    }
    if (!Array.isArray(day?.points)) return;
    const points = day.points.filter(point =>
      typeof point?.time === 'string' &&
      Number.isFinite(Date.parse(point.time)) &&
      Number.isFinite(point.w)
    );
    if (!points.length) return;

    const series = new items.TimeSeries('REPLACE');
    for (const point of points) {
      series.add(time.toZDT(point.time), String(point.w));
    }
    items.getItem('WattmorgenWeatherPower').persistence.persist(series, 'influxdb');
  }
});
```

Under **Settings → Pages**, create a **Chart** page. Paste this configuration into the page's **Code** tab. The chart reads the forecast Item from InfluxDB. Its two-week window includes all of today and the next six days, regardless of the time you open it. After creating the rule, the chart fills at the next Wattmorgen MQTT update. [openHAB Chart Pages](https://www.openhab.org/docs/ui/chart-pages.html) · [Chart time range](https://www.openhab.org/docs/ui/components/oh-chart-page.html) · [Time series options](https://www.openhab.org/docs/ui/components/oh-time-series)

<!-- mqtt-example: chart -->

```yaml
component: oh-chart-page
config:
  label: Wattmorgen PV forecast
  period: 2W
  future: 0.75
slots:
  grid:
    - component: oh-chart-grid
      config:
        containLabel: true
  xAxis:
    - component: oh-time-axis
  yAxis:
    - component: oh-value-axis
      config:
        name: W
  series:
    - component: oh-time-series
      config:
        name: PV weather forecast
        item: WattmorgenWeatherPower
        service: influxdb
        type: line
        noBoundary: true
        noItemState: true
  tooltip:
    - component: oh-chart-tooltip
      config:
        show: true
```

### Home Assistant

#### Import the ZIP

1. Extract the ZIP. Under **Settings → Devices & services → MQTT**, enter the values from `broker-settings.json`, including the username and password if present. For a trusted TLS certificate, select **Auto** under **Other settings → Broker certificate validation**. Reuse an existing connection to the same broker. With Wattmorgen Discovery enabled, use the matching Discovery prefix and import the additional sensors from `mqtt-sensors-discovery.yaml` if present. For manual setup, use `mqtt-sensors.yaml`. Merge one of these files' `mqtt:` lists into `configuration.yaml`. [Home Assistant MQTT broker setup](https://www.home-assistant.io/integrations/mqtt/#broker-configuration)
2. If present, merge the `template:` list from `forecast-series.yaml` into `configuration.yaml`. It collects packets by date for each selected daily series. Set Home Assistant to the site time zone. You can merge the optional `recorder-exclude.yaml` filter to keep these frequently refreshed series out of Recorder.
3. Check the configuration and restart Home Assistant. Use an Entity card for an individual value. For charts, install ApexCharts Card and paste the YAML for your array and series from `charts/` under **Add card → Manual**. If Home Assistant assigned a different entity ID, update it in the card.

Add the **MQTT integration** under **Settings → Devices & services** and connect it to the same broker. In Wattmorgen enable **Home Assistant Discovery** in the **MQTT** tab, use the same discovery prefix as Home Assistant (`homeassistant` by default), then save. Home Assistant creates MQTT sensors for the selected individual values and metrics. Daily series are available for charts through the templates. When you deselect a value, Wattmorgen removes its retained Discovery configuration on reconnect. The MQTT user needs read and write access to the configured Discovery prefix. Check the actual entity ID in **Settings → Devices & services → MQTT**. [Home Assistant MQTT discovery](https://www.home-assistant.io/integrations/mqtt/#mqtt-discovery)

#### Example 1 · One value from `forecast/weather`

With Discovery, select the sensor for **Yield tomorrow** from the standard weather forecast and add it to an **Entity** card. To define the same sensor manually, add the following to `configuration.yaml` under the existing `mqtt:` key, if present. Use either the discovered or the manual sensor on the card. [MQTT Sensor](https://www.home-assistant.io/integrations/sensor.mqtt/)

<!-- mqtt-example: sensor -->

```yaml
mqtt:
  - sensor:
      name: PV yield tomorrow
      unique_id: wattmorgen_manual_weather_tomorrow
      default_entity_id: sensor.wattmorgen_pv_yield_tomorrow
      state_topic: "wattmorgen/gesamt/forecast/weather/tomorrow_kwh"
      value_template: "{{ value_json.value }}"
      device_class: energy
      unit_of_measurement: kWh
```

After adding the manual sensor, check the configuration and restart Home Assistant. Use the actual entity ID in the card if Home Assistant has assigned a different one.

<!-- mqtt-example: entity -->

```yaml
type: entity
entity: sensor.wattmorgen_pv_yield_tomorrow
name: PV yield tomorrow
```

#### Example 2 · All available days from the weather series

Install [ApexCharts Card](https://github.com/RomRider/apexcharts-card#installation). Add the following trigger-based sensor to `configuration.yaml`. Merge it into the existing `template:` list if you already use it. It keeps one set of points per date and replaces that date when another MQTT message arrives. It drops past dates at midnight using Home Assistant's time zone. Set that time zone to the installation's zone. [Template integration](https://www.home-assistant.io/integrations/template/#trigger-based-template-entities) · [MQTT trigger fields](https://www.home-assistant.io/docs/automation/trigger-data/#mqtt-triggers)

<!-- mqtt-example: series -->

```yaml
template:
  - triggers:
      - trigger: mqtt
        topic: "wattmorgen/gesamt/series/weather_forecast/weather/default/+"
        qos: 1
      - trigger: time
        at: "00:00:00"
    sensor:
      - name: Wattmorgen weather chart
        unique_id: wattmorgen_weather_chart
        default_entity_id: sensor.wattmorgen_weather_chart
        state: "{{ now().isoformat() }}"
        attributes:
          days: >-
            {% set first = now().date() | string %}
            {% set last = (now().date() + timedelta(days=6)) | string %}
            {% set date_key = trigger.topic.split('/')[-1] if trigger.platform == 'mqtt' else '' %}
            {% set document = trigger.payload_json | default({}) %}
            {% set valid = document is mapping and document.get('date') == date_key
              and document.get('points') is sequence and document.get('points') is not string %}
            {% set replace = valid or (trigger.platform == 'mqtt' and trigger.payload == '') %}
            {% set previous = this.attributes.get('days', {}) if this is defined and this is not none else {} %}
            {% set ns = namespace(days=[]) %}
            {% for day, points in previous.items() %}
              {% if first <= day <= last and (not replace or day != date_key) %}
                {% set ns.days = ns.days + [(day, points)] %}
              {% endif %}
            {% endfor %}
            {% if valid and first <= date_key <= last %}
              {% set ns.days = ns.days + [(date_key, document.points)] %}
            {% endif %}
            {{ dict(ns.days) }}
```

Check the configuration and restart Home Assistant. In dashboard edit mode, select **Add card → Manual** and paste the YAML below. Replace the entity ID if Home Assistant assigned another one. The chart starts at local midnight and uses the data from all received days in the seven-day window. An optional [Recorder exclusion](https://www.home-assistant.io/integrations/recorder/#configure-filter) for `sensor.wattmorgen_weather_chart` keeps repeated forecast snapshots out of the history database. [ApexCharts Card data generator](https://github.com/RomRider/apexcharts-card#data_generator)

<!-- mqtt-example: apex -->

```yaml
type: custom:apexcharts-card
header:
  show: true
  title: Wattmorgen PV forecast
graph_span: 7d
span:
  start: day
series:
  - entity: sensor.wattmorgen_weather_chart
    name: PV weather forecast
    unit: W
    type: line
    extend_to: false
    data_generator: |
      return Object.values(entity.attributes.days ?? {}).flat()
        .filter(point => Number.isFinite(point?.w))
        .map(point => [Date.parse(point.time), point.w])
        .filter(([timestamp]) => Number.isFinite(timestamp))
        .sort(([a], [b]) => a - b);
```

## Grafana and forecast evaluation

To set up Grafana from the saved Wattmorgen connection, open **InfluxDB → Store forecasts → Download Grafana package with data source**. Copy the YAML file to `datasources/wattmorgen.yaml` inside Grafana's configured provisioning directory, restart Grafana, and import the enclosed dashboard JSON. The data source points to the saved standard or custom output and uses the matching InfluxDB 1.x login or InfluxDB 2.x token. The provisioning file can contain credentials in plain text. [Grafana provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/#data-sources)

Download the Grafana dashboard JSON under **InfluxDB → Store forecasts**. Import it into Grafana and select an InfluxQL data source for your standard database or custom export destination. For InfluxDB 2.x, use the DBRP database name and token at the InfluxQL endpoint. If using a custom export, enable the series you want before downloading the dashboard.

Use **Dachfläche** to select a string or the whole installation. **Kennzahlen & Ertrag** selects the forecast curve for the current metrics and daily yield table. The default is **Wetter · ohne Live**, the weather forecast without inverter correction. The metrics show the latest available snapshot. The time range covers the charts and daily table. **Heute**, **Morgen** and **Übermorgen** each show a complete calendar day in the dashboard time zone. **1 Tag** shows the last 24 hours. **3 Tage** is the default and shows yesterday through tomorrow. **7 Tage** includes the two previous days, today and the next four days. **1 Monat** shows approximately one month starting today. The clear-sky profile extends beyond the weather forecast horizon.

- **PV-Leistung** shows the weather forecast with live correction, the clear-sky profile, the deterministic weather forecast, the ensemble mean, observed power and the forecast bounds. The deterministic curve and the ensemble mean use weather inputs without live correction.
- **Tagesertrag** shows the selected forecast, clear-sky potential and measured yield. Today's totals use saved power points and the latest forecasts for the rest of the day. Missing daylight intervals leave the total blank. Missing dark intervals can count as zero. For bounds, the table sums interval power percentiles over the day.
- **Grundlage des Schönwetterprofils** shows the calculated, learned and manually adjusted portions of the profile. For the whole installation, Grafana shows the average across all strings.

### Forecast bounds

- **Weather forecast bounds.** Wattmorgen uses the ensemble of the model that provides the weather forecast at each timestamp. It applies the same site and shade profile to each member, then takes percentiles of the resulting PV power. These bounds use weather inputs without live inverter correction.
- **Weather forecast bounds with live correction.** Wattmorgen adds the inverter adjustment to both direct ensemble bounds, flooring the results at zero. From minute 60 onward, the bounds match.

InfluxDB stores both power forecasts and both sets of bounds per string and for `scope=gesamt`. The weather line and its bounds use the same model and output grid per point. The deterministic value may fall outside the ensemble range. The first model with usable data covers each timestamp. If a run received at 11:00 starts at 12:00, it updates the covered points from 12:00. Past and uncovered points retain their previous forecasts.

**Lower percentile (%)** sets both bounds. The default of 10 produces P10 and P90. Wattmorgen calculates a PV curve for each ensemble member with the same shade profile, applies the inverter adjustment to the live-corrected bounds. In the RUC segment, hourly direct and diffuse irradiance comes from the DWD's 20 original ensemble members. Temperature and wind come from the deterministic RUC forecast. The main runs and ensembles follow their own publication schedules. Wattmorgen reuses GRIB values processed earlier in the same run. Bounds appear where the ensemble of the active weather model covers the interval. [DWD RUC-EPS](https://opendata.dwd.de/weather/nwp/v1/m/icon-d2-ruc-eps/) · [Open-Meteo Ensemble API](https://open-meteo.com/en/docs/ensemble-api)

CH1 and CH2 provide 11 and 21 members respectively for calculating any selectable percentile. C-LAEF supplies three fixed percentiles of global irradiance through the GeoSphere point API. Wattmorgen converts these to approximate PV bounds at the percentile setting of 10. C-LAEF intervals have bounds at the percentile setting of 10. [GeoSphere Austria](https://data.hub.geosphere.at/de/dataset/ensemble-v2-1h-1km)

To evaluate a previously published forecast, compare `laufzeit.weather_forecast_live_runs` or `laufzeit.weather_forecast_day_ahead` with actual measurements at the same target time. New weather runs update the future points in `laufzeit.weather_forecast` and `laufzeit.weather_forecast_live` that they cover. The local SQLite archive stores inputs, published values and model versions for later analysis.

## Debug log

Open **Debug** to inspect data retrieval, forecasting, training, database writes and MQTT publication. Use **Filter log** to show everything or only Info, Warning or Error entries. The filter applies to the list and older pages. Both downloads include all retained entries. The log defaults to seven days. Use **Enable logging** and **Retention (days)**, then **Save log settings**. Turning the log off stops new entries. Older entries stay until their retention period ends.

**Download original** exports the stored entries as newline-delimited JSON. **Download anonymized log** also masks URLs, network addresses and current site identifiers such as string names, coordinates and InfluxDB names. Known credentials are masked before storage. Review the anonymized file before sharing it if an upstream error can contain other identifying text.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The InfluxDB lists are empty | Confirm the server URL is reachable from the container and refresh the list. For 2.x, check the standard DBRP mapping for the source bucket and the token's permissions. |
| Training found few usable windows | Use **Training → Check available PV readings**. Check the first date, field, units and sampling frequency for each string. Open the profile preview to see the result and the training status. |
| The exported dashboard shows no forecast | Run **Test writing** and check the container log. In Grafana, select an InfluxQL data source for the database that receives the forecast. |
| The forecast bounds disappear for some dates | Check ensemble coverage for the selected weather model and target time. The forecast curve can extend beyond the bounds if ensemble data ends first. |

## Automated setup

See [config.example.json](config.example.json) for the format of `/state/config.json`. To supply basic values through the environment, set `PV_LATITUDE`, `PV_LONGITUDE`, `PV_ELEVATION`, `PV_TIMEZONE`, `PV_TRAIN_FROM`, `PV_STRINGS_JSON`, `PV_OUTPUT_DB`, `INFLUX_URL`, `INFLUX_USER` and `INFLUX_PASSWORD` as applicable. For an InfluxDB 2.x source, use `INFLUX_VERSION=2`, `INFLUX_ORG` and `INFLUX_TOKEN`. To use a separate forecast connection, set `output_influx` in the configuration file with the same fields as `influx`. For InfluxDB 2.x these are `version`, `url`, `org` and `token`. Use `export.influx` to set a separate export connection.

`PV_SETUP_PASSWORD` protects the interface. Alternatively, `PV_SETUP_PASSWORD_FILE` can point to a password file readable inside the container. `PV_SETUP_BIND` and `PV_SETUP_PORT` set the Compose port binding. Back up the data volume before moving the container.

## Development

For the module map, interfaces and testing procedures, see the [development guide](DEVELOPMENT.md).
