# Wattmorgen

[Deutsch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README_de.md) · [Docker Hub](https://hub.docker.com/r/debaschdi/wattmorgen)

![Wattmorgen banner with sunrise and a solar array](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/assets/wattmorgen-banner.png)

Wattmorgen is a self-hosted Docker service for solar power (W or kW) and daily energy (kWh) forecasts. It works with up to 16 PV strings and shows both individual strings and the whole installation.

[Installation](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README.md#requirements) · [First setup](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README.md#first-setup) · [Admin guide](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md) · [Changelog](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/CHANGELOG.md)

## What Wattmorgen does

- **Estimate clear-sky output for up to a year ahead.** Each string starts with a profile calculated from its rated capacity, orientation and tilt. Wattmorgen can start forecasting as soon as the installation is configured.
- **Learn recurring shade.** Wattmorgen uses historical string power to learn when buildings or other obstacles reduce output. It checks new measurements for usable sunny periods and updates the profile. You can override individual points or date ranges and retrain from the Web UI. Your corrections survive retraining.
- **Forecast with weather data.** The country presets for Germany, Austria and Switzerland select from regional models based on coverage. Weather forecasts extend up to six days ahead where data is available. Grafana shows model ensemble bounds, such as P10–P90, for the weather forecast and the weather forecast with live correction. The ensemble mean shows the average PV output across member forecasts.
- **Set your own weather chain.** Choose models for short, medium and long range, or use a country profile. Kachelmannwetter Premium is available with a paid API key.
- **Compare forecasts with measured PV yield.** The optional site benchmark ranks available models in Grafana. Pick a day, week, month, year or the full recorded period.
- **Adjust the next hour with live measurements.** Recent inverter readings adjust the weather forecast with live correction as light conditions change. Wattmorgen stores the weather forecast and ensemble bounds before live correction. Both follow the selected weather model chain.
- **Write to InfluxDB and display in Grafana.** Read and write using InfluxDB 1.x or 2.x independently. Export selected series with your own measurement names, fields, tags and units. The downloadable dashboard shows forecast curves, current yield and power estimates, peak times and a daily yield table.

- **Publish forecasts over MQTT.** Choose metrics, daily series and service status per string or for the whole installation. Home Assistant can discover the sensors automatically. The MQTT tab exports Home Assistant and openHAB configuration for every selected topic and array. [MQTT format](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#mqtt-output) · [Home automation templates](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#home-automation)

## How Wattmorgen learns shade

Wattmorgen starts with a calculated clear-sky curve for each roof. Site coordinates give the sun position. Module capacity, tilt and azimuth determine how much of that light the panels can receive. Typical temperature and wind for the location determine the conditions shown in the clear-sky curve. With a PVGIS terrain horizon, Wattmorgen accounts for hills and mountains from the first day. A quarter-hour that contains a terrain crossing uses the average of its minute values.

1. **Check the PV history.** Wattmorgen reads power measurements from InfluxDB for the period you select. It checks the quarter-hour readings for missing or implausible values and for stretches where differently oriented arrays report almost identical power. It compares sustained high readings with the output the configured roof could receive in full sunlight. It leaves out suspect intervals during training and keeps the original measurements.
2. **Find usable sunlight.** ERA5 provides historical weather and helps account for temperature, wind and snow. With fine satellite or station data, Wattmorgen can recognise stable direct sunlight even when the sun is low and measured horizontal irradiance differs from the calculated reference. A sunny morning or afternoon can be enough. A differently oriented string helps when both roofs could receive direct light. With PV readings alone, the learned curve has lower confidence.
3. **Learn at the sun position.** Wattmorgen checks minute-level PV readings inside usable windows. Where the data supports it, it calibrates the expected unshaded output and estimates how much direct light reaches each string. A repeated dip at a similar sun position on independent days is stronger evidence of shade than a single drop. The forecast applies that evidence to direct light and accounts for diffuse light separately.
4. **Build the annual profile.** Wattmorgen compares repeated sunny windows at similar sun positions after accounting for the irradiance on each roof. It checks short bumps within a day and broad jumps between neighbouring calendar days against measured sunny windows. It interpolates only where the observations support the change. Four consistent sunny days with fine irradiance measurements can establish a changed shade pattern in the same season when the older measurements show a clear difference. Where measurements provide enough evidence, Wattmorgen learns separate adjustments for direct and diffuse light.

After local sunset, Wattmorgen checks the day for new usable windows. With suitable satellite or station measurements, a clear spell can enter training that evening, while ERA5 is still catching up. The **Shade training** tab lists days with outstanding data and when they will be checked again. A day disappears from the list when its check finishes. Under **Shade corrections**, you can report clear weather for today or yesterday to give eligible PV readings more weight. If two reports cover the same calendar minute, the newer eligible reading takes priority. Open the reported day in the shade preview to compare the learned curve with measured power.

Repeated observations improve the profile. A small cloud, snow on the modules or an unmeasured power limit can still resemble shade. The **Shade training** tab shows the active phase, the data being used and both progress indicators. [Training data and operation](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#measurement-requirements-for-training)

## Clear-sky profile accuracy

In a 48-day holdout test using the full measurement history, the five-string installation achieved **90.35% curve agreement with Wattmorgen 1.1.0 (V11)** and **89.45% with 1.2.0 (V12)**. V12 scored higher in all 15 single- and two-string cases. The report lists each result and explains the test. [Clear-sky profile comparison](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ACCURACY.md)

### Help Wattmorgen learn shade

Confirm a sunny day under **Shade corrections → Report a sunny day**. Wattmorgen gives eligible readings more weight, which can help it learn the shade pattern sooner. You can report today or yesterday. Choose periods with steady sunshine, snow-free modules and normal operation. [How to report a sunny day](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#reporting-a-clear-day)

## Screenshots

<details>
<summary><strong>PV forecast in the Web UI</strong></summary>

![Interactive PV forecast and whole-system weather model ranking with example data](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/12-pv-prognose.png)

</details>

All screenshots use sample data.

<details>
<summary><strong>MQTT output</strong></summary>

![MQTT topic selection for the standard forecast](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/09-mqtt.png)

![Optional MQTT topics for forecasts with live inverter correction](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/10-mqtt-live.png)

</details>

<details open>
<summary><strong>Site location</strong></summary>

![Site coordinates, elevation and time zone](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/01-einrichtung.png)

</details>

<details>
<summary><strong>InfluxDB source and output</strong></summary>

![InfluxDB connection, forecast database and export settings](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/07-influxdb.png)

</details>

<details>
<summary><strong>PV strings and measurement series</strong></summary>

![PV string configuration for the east and west roofs](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/02-pv-strings.png)

</details>

<details>
<summary><strong>Shade training data</strong></summary>

![Manual shade training and historical weather sources](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/08-training.png)

</details>

<details>
<summary><strong>Forecast settings</strong></summary>

![Forecast settings and the shortcut to the weather model ranking](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/03-prognose-und-ausgabe.png)

</details>

<details>
<summary><strong>Edit a shade profile</strong></summary>

![Shade profile preview and correction controls](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/04-schattenprofil.png)

</details>

<details>
<summary><strong>Grafana · PV power forecast</strong></summary>

![Current yield, power and peak times above the PV forecast and measured output](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/05-grafana-leistung.png)

</details>

<details>
<summary><strong>Grafana · Daily energy yield</strong></summary>

![Daily energy yield table with measured yield, the selected forecast and clear-sky potential](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/06-grafana-tagesertrag.png)

</details>

<details>
<summary><strong>Debug log</strong></summary>

![Log controls and original or anonymized download](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/11-debug.png)

</details>

## Requirements

- Docker on AMD64, ARMv7 or ARM64. Install the Docker Compose plugin to use Compose.
- An InfluxDB 1.x or 2.x instance that the container can reach to write forecast data. To learn shade, add historical power measurements for each string you want to train. A string without measurements uses its calculated profile.
- Internet access from the container to the selected weather providers. Grafana is optional and can display the data with the exported dashboard.

## Docker image tags

The `latest` tag selects the image for your CPU automatically. Choose a versioned tag to stay on a specific release.

| Platform | Update tag | Versioned tag format |
| --- | --- | --- |
| x86-64 (AMD64) | `amd64` | `amd64-<version>` |
| 32-bit ARMv7 | `arm32v7` | `arm32v7-<version>` |
| 64-bit ARM | `arm64v8` | `arm64v8-<version>` |

Use the tags with `debaschdi/wattmorgen`. [Docker Hub tags](https://hub.docker.com/r/debaschdi/wattmorgen/tags)

## Docker Compose

Copy `.env.example` to `.env` and set `PV_SETUP_PASSWORD`. Compose pulls the published image and creates a persistent volume. Set `PV_IMAGE` in `.env` to pin a tag.

```sh
cp .env.example .env
# Set the password in .env before starting the container.
docker compose up -d
```

## Docker GUI settings for Synology, Unraid and OpenMediaVault

Use the image, environment variables, port and volume from this example in your container manager. Replace the sample password before starting the container.

```sh
docker run -d \
  -e USER_ID="99" \
  -e GROUP_ID="100" \
  -e TIMEZONE="Europe/Berlin" \
  -e PV_SETUP_PASSWORD="replace-with-a-strong-password" \
  -p 127.0.0.1:8090:8090 \
  -v pv-prognose-data:/state \
  --name wattmorgen \
  --restart unless-stopped \
  debaschdi/wattmorgen:latest
```

To reach the Web UI from another device on your network, bind port 8090 to the host’s LAN address. In a Docker GUI this is the host IP for the port mapping.

### Ports and volumes

| Container target | Default | Purpose |
| --- | --- | --- |
| `8090/tcp` | `127.0.0.1:8090` with Compose | Web interface and JSON API. Set `PV_SETUP_BIND` and `PV_SETUP_PORT` to configure the Compose host binding. |
| `/state` | Named Docker volume | Configuration, trained profiles, corrections and audit archive. You can also mount a directory from the host. |

### Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `USER_ID` | `10001` | Numeric service user ID. The Unraid template uses `99`. |
| `GROUP_ID` | `10001` | Numeric service group ID. The Unraid template uses `100`. |
| `TIMEZONE` | `Europe/Berlin` | IANA time zone for the container and the default for new installations. |
| `PV_SETUP_AUTH` | `true` | Enables authentication for the setup interface. |
| `PV_SETUP_USERNAME` | `admin` | Username for the setup interface. |
| `PV_SETUP_PASSWORD` | Empty | Password when authentication is enabled. You can supply a file using `PV_SETUP_PASSWORD_FILE`. |
| `PV_SETUP_FRAME_ORIGINS` | Empty | Allowed origins for embedding, separated by spaces. |

If Docker sets a user with `--user`, the service runs with those IDs. The admin guide describes access, ownership changes and updates. [Running the container](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#running-the-container)

## First setup

When you first open Wattmorgen, the setup overview points to the three required areas. The tabs share one **Save and start** button.

1. **Open the Web UI.** On the Docker host, go to `http://127.0.0.1:8090/`. On a NAS, use its LAN address and the published port. Use the username and password you configured if sign-in is enabled.
2. **Enter the site.** Under **Location**, enter coordinates, elevation and time zone. Wattmorgen uses them to calculate the sun’s position, align the forecast with local time and recommend a weather model. If hills or mountains block the sun, fetch the optional terrain horizon under **Location**. [Terrain horizon setup](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#terrain-horizon)
3. **Describe each PV string.** Under **PV strings → Module details**, enter the name, rated DC power in kWp, azimuth (0° north, 90° east, 180° south, 270° west) and tilt from horizontal. Wattmorgen uses these values to calculate the starting profile and convert the weather model’s irradiance into power on each array.
4. **Connect the forecast destination.** Under **InfluxDB → Store forecasts**, enter the connection and a destination database or InfluxDB 2.x DBRP name. When forecasts and PV readings use the same credentials and server, reuse the reading connection with a separate forecast database. Use **Test writing** to check the destination.
5. **Add existing PV readings if available.** Under **InfluxDB → Read PV measurements (optional)**, connect the source and click **Check PV data source and load fields**. Under **PV strings → Assign PV readings (optional)**, select a database, measurement, power field and unit for each array. Use instantaneous power in W or kW, ideally at one-minute intervals. With these readings, Wattmorgen can learn when each string is shaded and adjust the near-term forecast from recent readings. Under **Shade training**, choose the first date when the measurements match your current layout. During initial setup, Wattmorgen preselects satellite irradiance and ERA5 when you link PV history. Existing installations can accept the recommendation under **Shade training**. This helps it use sunny parts of the day even with one string or several strings facing the same way. **Find suitable weather data** checks whether satellite or station observations cover those PV dates. Configure ERA5 and any additional source under **Configure training weather sources**.
6. **Check the model and save.** Under **Forecast settings**, use **Check weather data** to verify coverage. Click **Save and start**. The status shows whether Wattmorgen will use the calculated or existing profile or start training. To rebuild the profile later, use **Shade training → Retrain shade profile**. To visualize the forecast, download the dashboard under **InfluxDB** and import it into Grafana.

Open **PV forecast** to compare the clear-sky curve, weather curve and forecast bounds for today and the next two days. The chart reads from the saved InfluxDB destination. [Using the forecast chart](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#pv-forecast-in-the-web-ui)

The [admin guide](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#measurement-requirements-for-training) explains measurement requirements, forecast horizons and how to verify training and output. Open [Debug](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#debug-log) for recent operations and downloadable logs.

### Example with two PV strings

The [sample configuration](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/config.example.json) describes a 9.6 kWp east–west system. In this example, the container can reach InfluxDB 1.x at `http://influxdb:8086`. The database `energiedaten` already contains both power fields.

| Web UI section | Example values |
| --- | --- |
| Site | Latitude `50.1`, longitude `8.7`, elevation `115 m`, time zone `Europe/Berlin` |
| Measurement source | InfluxDB 1.x, URL `http://influxdb:8086`, measurements from `2023-07-01` |
| Forecast | Germany country preset, 6 additional weather days at 5-minute intervals, 365 additional clear-sky days at 60-minute intervals, lower percentile 10 |
| InfluxDB output | Reuse the source connection, destination database `pv_prognose`, standard output |

| String | Capacity | Azimuth | Tilt | Database | Measurement | Field | Unit |
| --- | ---: | ---: | ---: | --- | --- | --- | --- |
| East roof | 4.8 kWp | 90° | 35° | `energiedaten` | `pv_leistung` | `ost` | W |
| West roof | 4.8 kWp | 270° | 35° | `energiedaten` | `pv_leistung` | `west` | W |

Each field contains power for one string. Leave both tag filters blank. Wattmorgen learns an east and a west shade profile and publishes a combined result as well. In the **Shade training** tab, choose **Check available PV readings** to see the available period for each field. Run **Test writing**, then click **Save and start**.

For your own system, substitute its coordinates, string specifications and field names. The database account needs read access to `energiedaten` and write access to `pv_prognose` in this example. Add credentials if your server requires them.

## Unraid template

Copy the [Unraid template](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/Templates/Unraid/my-Wattmorgen.xml) to `/boot/config/plugins/dockerMan/templates-user/` and select it through **Add Container** on the Docker tab. Set the setup password and check the appdata path. For a local build, set **Repository** to `wattmorgen:local`.

## Documentation and licence

[Changelog](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/CHANGELOG.md)

- [Admin guide](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md) covers operation, backups, training, weather models and Grafana.
- [Development guide](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/DEVELOPMENT.md) covers the code, tests and platform builds.
- [LICENSE](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/LICENSE) contains the GNU Affero General Public License, version 3. Copyright © 2026 Bastian Kleinschmidt.

Wattmorgen uses the bundled country boundaries to recommend a weather model. The boundary dataset is distributed under [PDDL-1.0](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/LICENSES/PDDL-1.0.txt). See its [source attribution](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/app/weather_models/country-borders.json.license).

[Donate via PayPal](https://www.paypal.com/donate/?hosted_button_id=CZLBELZ8NE9L4)
