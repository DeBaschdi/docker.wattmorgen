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

# Wattmorgen

[Deutsch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README_de.md) · [Docker Hub](https://hub.docker.com/r/debaschdi/wattmorgen)

![Wattmorgen banner with sunrise and a solar array](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/assets/wattmorgen-banner.png)

Wattmorgen is a self-hosted Docker service for solar power (W or kW) and daily energy (kWh) forecasts. It works with up to 16 PV strings and shows both individual strings and the whole installation.

[Installation](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README.md#requirements) · [First setup](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README.md#first-setup) · [Admin guide](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md)

## What Wattmorgen does

- **Estimate clear-sky output for up to a year ahead.** Each string starts with a profile calculated from its rated capacity, orientation and tilt. Wattmorgen can start forecasting as soon as the installation is configured.
- **Learn recurring shade.** Wattmorgen uses historical string power to learn when buildings or other obstacles reduce output. It checks new measurements for usable sunny periods and updates the profile. You can override individual points or date ranges and retrain from the Web UI. Your corrections survive retraining.
- **Forecast with weather data.** The country presets for Germany, Austria and Switzerland select from regional models based on coverage. Weather forecasts extend up to six days ahead where data is available. Model ensembles can show an uncertainty band around the combined forecast, such as P10–P90.
- **Adjust the next hour with live measurements.** Recent inverter readings adjust the combined forecast as light conditions change. Wattmorgen stores the ICON-D2 forecast and its ensemble bounds separately, before live correction.
- **Write to InfluxDB and display in Grafana.** Read and write using InfluxDB 1.x or 2.x independently. Export selected series with your own measurement names, fields, tags and units. Import the generated Grafana dashboard to view forecasts, daily yields, the profile's data sources and forecast errors.

## Screenshots

The Web UI screenshots use sample data. The Grafana screenshots show a live installation with a tabbed layout. The downloadable dashboard includes the corresponding panels.

<details open>
<summary><strong>Site location and InfluxDB</strong></summary>

![Site location and InfluxDB measurement source](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/01-einrichtung.png)

</details>

<details>
<summary><strong>PV strings and measurement series</strong></summary>

![PV string configuration for the east and west roofs](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/02-pv-strings.png)

</details>

<details>
<summary><strong>Forecast and output settings</strong></summary>

![Forecast horizons, weather model and InfluxDB output](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/03-prognose-und-ausgabe.png)

</details>

<details>
<summary><strong>Edit a shade profile</strong></summary>

![Shade profile chart and manual correction points](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/04-schattenprofil.png)

</details>

<details>
<summary><strong>Grafana · PV power forecast</strong></summary>

![PV power chart with the combined forecast, clear-sky profile, weather model and forecast bounds](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/05-grafana-leistung.png)

</details>

<details>
<summary><strong>Grafana · Daily energy yield</strong></summary>

![Daily energy yield table with current forecast, clear-sky potential and the previous day's forecast](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/06-grafana-tagesertrag.png)

</details>

## Requirements

- Docker on AMD64, ARMv7 or ARM64. Install the Docker Compose plugin to use Compose.
- An InfluxDB 1.x or 2.x instance that the container can reach to write forecast data. To learn shade, add historical power measurements for each string you want to train. A string without measurements uses its calculated profile.
- Internet access from the container to the selected weather providers. Grafana is optional and can display the data with the exported dashboard.

## Docker image tags

The `latest` tag selects the image for your CPU automatically. Choose a versioned tag to stay on a specific release.

| Platform | Update tag | Pin to 1.0.0 |
| --- | --- | --- |
| x86-64 (AMD64) | `amd64` | `amd64-1.0.0` |
| 32-bit ARMv7 | `arm32v7` | `arm32v7-1.0.0` |
| 64-bit ARM | `arm64v8` | `arm64v8-1.0.0` |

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

1. **Open the Web UI.** On the Docker host, go to `http://127.0.0.1:8090/`. Use the host’s LAN address and exposed port if you run the container on a NAS. Sign in as `admin` with the password you set, or use your configured username.
2. **Enter the site and check the weather model.** Latitude, longitude and time zone determine the sun’s position and the hours of the local calendar day. The location also determines the recommended model. Use **Check weather data** to verify coverage. A separate weather point is optional and changes where the model is sampled.
3. **Describe every string.** Enter its name, total module capacity in kWp, azimuth (0° north, 90° east, 180° south, 270° west) and tilt from horizontal. Capacity, azimuth and tilt are required. Wattmorgen uses them to calculate the starting profile and turn the model’s irradiance into electrical power on each roof surface, including when a trained profile already exists.
4. **Map any existing string power measurements.** Under **InfluxDB measurement source**, enter the server URL, credentials if required and the first date of suitable history. Click **Refresh InfluxDB options** and choose the database, measurement, power field and unit for each string. Use instantaneous power in W or kW, ideally sampled once a minute. For example, two strings may use `PV.Leistung1` and `PV.Leistung2` in the same measurement. These readings let Wattmorgen learn when each string is shaded. Recent readings from the same mappings feed the live correction. With no measurements, leave the source and field mappings empty. You can add them later, including for newly installed strings.
5. **Choose where to write forecasts.** Under **InfluxDB output**, set a destination database or InfluxDB 2.x DBRP name. When the measurement and forecast databases use the same server and credentials, reuse that connection with a separate forecast database. Without a measurement source, or when writing to another server, use **Separate forecast connection**. **Test writing** checks the destination before you save.
6. **Save and check the result.** Click **Save and start**. If you mapped historical measurements, the Web UI shows training progress. Under **InfluxDB output**, use **Download Grafana dashboard**, import the JSON into Grafana and select the InfluxQL data source for your destination.

The [admin guide](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#measurement-requirements-for-training) explains measurement requirements, forecast horizons and how to verify training and output.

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

Each field contains power for one string. Leave both tag filters blank. Wattmorgen learns an east and a west shade profile and publishes a combined result as well. Choose **Check measurement history** to see the available period for each field. Run **Test writing**, then click **Save and start**.

For your own system, substitute its coordinates, string specifications and field names. The database account needs read access to `energiedaten` and write access to `pv_prognose` in this example. Add credentials if your server requires them.

## Unraid template

Copy the [Unraid template](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/Templates/Unraid/my-Wattmorgen.xml) to `/boot/config/plugins/dockerMan/templates-user/` and select it through **Add Container** on the Docker tab. Set the setup password and check the appdata path. For a local build, set **Repository** to `wattmorgen:local`.

## Documentation and licence

- [Admin guide](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md) covers operation, backups, training, weather models and Grafana.
- [Development guide](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/DEVELOPMENT.md) covers the code, tests and platform builds.
- [LICENSE](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/LICENSE) contains the GNU Affero General Public License, version 3. Copyright © 2026 Bastian Kleinschmidt.

Wattmorgen uses the bundled country boundaries to recommend a weather model. The boundary dataset is distributed under [PDDL-1.0](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/LICENSES/PDDL-1.0.txt). See its [source attribution](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/app/weather_models/country-borders.json.license).

[Donate via PayPal](https://www.paypal.com/paypalme/debaschdi)
