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

[English](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README.md) · [Docker Hub](https://hub.docker.com/r/debaschdi/wattmorgen)

![Wattmorgen-Banner mit Sonnenaufgang und PV-Modulen](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/assets/wattmorgen-banner.png)

Wattmorgen ist ein selbst betriebener Docker-Dienst für PV-Leistung in W oder kW und Tageserträge in kWh. Die Prognosen gibt es für bis zu 16 einzelne Strings und für die Gesamtanlage.

[Installation](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README_de.md#voraussetzungen) · [Erste Einrichtung](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README_de.md#erste-einrichtung) · [Admin-Handbuch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md)

## Was Wattmorgen kann

- **Schönwetterpotenzial bis zu einem Jahr im Voraus berechnen.** Jeder String startet mit einem Profil aus Nennleistung, Ausrichtung und Neigung. So kannst du die Prognose direkt nach der Einrichtung nutzen.
- **Wiederkehrende Verschattung lernen.** Aus historischen Stringleistungen lernt Wattmorgen, wann Gebäude oder andere Hindernisse die Leistung mindern. Der Dienst prüft neue Messungen auf brauchbare sonnige Abschnitte und aktualisiert das Profil. In der WebUI kannst du einzelne Punkte und Zeiträume korrigieren oder das Training neu starten. Deine Korrekturen bleiben dabei erhalten.
- **Mit Wettermodellen prognostizieren.** Länderprofile für Deutschland, Österreich und die Schweiz wählen je nach Abdeckung ein passendes Modell. Die Wetterprognose reicht bei verfügbaren Daten bis zu sechs Tage im Voraus. Ensemble-Daten liefern eine mögliche Spanne um die kombinierte Prognose, zum Beispiel P10 bis P90.
- **Die nächste Stunde mit aktuellen Messwerten abgleichen.** Aktuelle Wechselrichterwerte passen die kombinierte Prognose an die Lichtverhältnisse an. Die ICON-D2-Prognose und ihre Ensemblegrenzen speichert Wattmorgen separat vor der Livekorrektur.
- **Daten in InfluxDB schreiben und in Grafana anzeigen.** Quelle und Ziel können unabhängig InfluxDB 1.x oder 2.x verwenden. Für den Export lassen sich Messreihen, Feldnamen, Tags und Einheiten festlegen. Das mitgelieferte Grafana-Dashboard zeigt Leistung, Tageserträge, Profilgrundlage und Prognosefehler.

## Screenshots

Die WebUI zeigt Beispieldaten. Die Grafana-Bilder stammen aus einer laufenden Anlage mit Ansichten in Tabs. Das herunterladbare Dashboard enthält die entsprechenden Panels.

<details open>
<summary><strong>Anlagenstandort und InfluxDB</strong></summary>

![Anlagenstandort und InfluxDB](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/01-einrichtung.png)

</details>

<details>
<summary><strong>PV-Strings und Messreihen</strong></summary>

![PV-Strings und Messreihen](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/02-pv-strings.png)

</details>

<details>
<summary><strong>Prognose und Ausgabe</strong></summary>

![Prognose und Ausgabe](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/03-prognose-und-ausgabe.png)

</details>

<details>
<summary><strong>Schattenprofil korrigieren</strong></summary>

![Schattenprofil korrigieren](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/04-schattenprofil.png)

</details>

<details>
<summary><strong>Grafana · PV-Leistungsprognose</strong></summary>

![PV-Leistung mit kombinierter Prognose, Schönwetterprofil, Wettermodell und Prognosegrenzen](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/05-grafana-leistung.png)

</details>

<details>
<summary><strong>Grafana · Tagesertrag</strong></summary>

![Tagesertrag mit aktueller Prognose, Schönwetterpotenzial und Prognose vom Vortag](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/06-grafana-tagesertrag.png)

</details>

## Voraussetzungen

- Docker auf AMD64, ARMv7 oder ARM64. Für den Start mit Compose brauchst du das Docker-Compose-Plugin.
- Eine erreichbare InfluxDB 1.x oder 2.x für die Ausgabe. Für das Schattentraining brauchst du historische Leistungsmesswerte der jeweiligen Strings. Ohne Messwerte verwendet Wattmorgen das berechnete Profil.
- Internetzugriff des Containers auf die gewählten Wetteranbieter. Grafana ist optional und zeigt die Werte über das exportierbare Dashboard.

## Docker-Tags

Mit `latest` wählt Docker das Image für deinen Prozessor automatisch aus. Mit einem versionierten Tag bleibst du bei einer bestimmten Ausgabe.

| Plattform | Update-Tag | Fest auf 1.0.0 |
| --- | --- | --- |
| x86-64 (AMD64) | `amd64` | `amd64-1.0.0` |
| 32-Bit ARMv7 | `arm32v7` | `arm32v7-1.0.0` |
| 64-Bit ARM | `arm64v8` | `arm64v8-1.0.0` |

Die Tags gehören zum Image `debaschdi/wattmorgen`. [Tags auf Docker Hub](https://hub.docker.com/r/debaschdi/wattmorgen/tags)

## Docker Compose

Kopiere `.env.example` nach `.env` und setze `PV_SETUP_PASSWORD`. Compose lädt das veröffentlichte Image und legt ein persistentes Volume an. Trage unter `PV_IMAGE` in `.env` einen versionierten Tag ein, wenn du bei dieser Version bleiben möchtest.

```sh
cp .env.example .env
# Kennwort in .env setzen, dann den Container starten.
docker compose up -d
```

## Docker-GUI-Einstellungen für Synology, Unraid und OpenMediaVault

Übernimm Image, Umgebungsvariablen, Port und Volume aus dem Beispiel in deine Container-Verwaltung. Ersetze das Beispielkennwort vor dem Start.

```sh
docker run -d \
  -e USER_ID="99" \
  -e GROUP_ID="100" \
  -e TIMEZONE="Europe/Berlin" \
  -e PV_SETUP_PASSWORD="durch-ein-sicheres-kennwort-ersetzen" \
  -p 127.0.0.1:8090:8090 \
  -v pv-prognose-data:/state \
  --name wattmorgen \
  --restart unless-stopped \
  debaschdi/wattmorgen:latest
```

Für den Zugriff von einem anderen Gerät im Heimnetz binde Port 8090 an die LAN-Adresse des Docker-Hosts. In der Docker-Oberfläche ist das die Host-IP der Portzuordnung.

### Ports und Volumes

| Containerziel | Standard | Verwendung |
| --- | --- | --- |
| `8090/tcp` | `127.0.0.1:8090` bei Compose | WebUI und JSON-API. Mit `PV_SETUP_BIND` und `PV_SETUP_PORT` änderst du die Host-Bindung der Compose-Datei. |
| `/state` | Benanntes Docker-Volume | Konfiguration, trainierte Profile, Korrekturen und Prüfarchiv. Alternativ kannst du einen Hostordner einbinden. |

### Umgebungsvariablen

| Variable | Standard | Verwendung |
| --- | --- | --- |
| `USER_ID` | `10001` | Numerische Benutzer-ID für den Dienst. Die Unraid-Vorlage verwendet `99`. |
| `GROUP_ID` | `10001` | Numerische Gruppen-ID für den Dienst. Die Unraid-Vorlage verwendet `100`. |
| `TIMEZONE` | `Europe/Berlin` | IANA-Zeitzone des Containers und Vorgabe für eine neue Anlage. |
| `PV_SETUP_AUTH` | `true` | Aktiviert die Anmeldung an der WebUI. |
| `PV_SETUP_USERNAME` | `admin` | Benutzername für die WebUI. |
| `PV_SETUP_PASSWORD` | leer | Kennwort bei aktiver Anmeldung. Alternativ den Pfad zur Kennwortdatei über `PV_SETUP_PASSWORD_FILE` angeben. |
| `PV_SETUP_FRAME_ORIGINS` | leer | Erlaubte Origins für die Einbettung, getrennt durch Leerzeichen. |

Wenn Docker bereits einen Benutzer per `--user` festlegt, arbeitet der Dienst mit dessen IDs. Hinweise zu Besitzerwechsel, Zugriff und Aktualisierung stehen im [Admin-Handbuch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#container-betreiben).

## Erste Einrichtung

1. **WebUI öffnen.** Auf dem Docker-Host erreichst du sie unter `http://127.0.0.1:8090/`. Bei einem NAS verwendest du dessen LAN-Adresse und den freigegebenen Port. Melde dich mit `admin` und dem von dir gesetzten Kennwort an oder verwende deinen konfigurierten Benutzernamen.
2. **Standort angeben und Wettermodell prüfen.** Koordinaten und Zeitzone bestimmen den Sonnenstand und die Grenzen des örtlichen Kalendertags. Vom Standort hängt auch die Modellempfehlung ab. Über **Wetterdaten prüfen** siehst du die Abdeckung. Bei Bedarf kannst du für den Wetterabruf einen eigenen Ort wählen.
3. **Jeden String beschreiben.** Trage Name, gesamte Modul-Nennleistung in kWp, Ausrichtung (0° Nord, 90° Ost, 180° Süd, 270° West) und Neigung gegenüber der Horizontalen ein. kWp, Ausrichtung und Neigung sind Pflicht. Daraus berechnet Wattmorgen das Startprofil und rechnet die vorhergesagte Einstrahlung in elektrische Leistung für die jeweilige Dachfläche um. Das braucht der Dienst auch bei vorhandenem Schattenprofil.
4. **Vorhandene String-Messwerte zuordnen.** Gib unter **InfluxDB-Messquelle** die Serveradresse, falls nötig den Zugang und das Startdatum einer brauchbaren Messhistorie ein. Klicke **InfluxDB-Auswahl aktualisieren** und wähle je String Datenbank, Messreihe, Leistungsfeld und Einheit. Verwende Momentanleistung in W oder kW, möglichst minütlich. Zwei Strings können zum Beispiel die Felder `PV.Leistung1` und `PV.Leistung2` derselben Messreihe verwenden. Aus der Historie lernt Wattmorgen die Verschattung je String. Aktuelle Werte derselben Reihe dienen der Livekorrektur. Sind noch keine Messwerte vorhanden, lass Quelle und Feldzuordnung leer. Du kannst sie später ergänzen, auch für neu installierte Strings.
5. **Ziel für die Prognosedaten wählen.** Lege unter **InfluxDB-Ausgabe** eine Zieldatenbank oder den DBRP-Namen für InfluxDB 2.x fest. Wenn Quelle und Ziel denselben Server und Zugang nutzen, kannst du die Verbindung für eine separate Prognosedatenbank wiederverwenden. Ohne Messquelle oder bei einem anderen Server aktiviere **Eigene Verbindung für die Prognosedaten**. Mit **Schreibtest** prüfst du das Ziel vor dem Speichern.
6. **Speichern und Ergebnis prüfen.** Klicke **Speichern und starten**. Wenn du historische Messreihen zugeordnet hast, zeigt die WebUI den Trainingsfortschritt. Klicke unter **InfluxDB-Ausgabe** auf **Grafana-Dashboard herunterladen**, importiere die JSON-Datei in Grafana und wähle die InfluxQL-Datenquelle des Ziels.

Das [Admin-Handbuch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#welche-daten-braucht-das-training) erklärt die Messdatenanforderungen, Prognosehorizonte und die Prüfung von Training und Ausgabe.

### Beispiel mit zwei PV-Strings

Die [Beispielkonfiguration](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/config.example.json) beschreibt eine Ost-West-Anlage mit 9,6 kWp. Der Container erreicht in diesem Beispiel InfluxDB 1.x unter `http://influxdb:8086`. Die Datenbank `energiedaten` enthält bereits beide Leistungsfelder.

| Bereich der WebUI | Beispielwerte |
| --- | --- |
| Standort | Breitengrad `50.1`, Längengrad `8.7`, Höhe `115 m`, Zeitzone `Europe/Berlin` |
| Messquelle | InfluxDB 1.x, URL `http://influxdb:8086`, Messdaten ab `2023-07-01` |
| Prognose | Länderprofil Deutschland, 6 weitere Wettertage im 5-Minuten-Raster, 365 weitere Schönwettertage im 60-Minuten-Raster, unteres Perzentil 10 |
| InfluxDB-Ausgabe | Verbindung der Messquelle übernehmen, Zieldatenbank `pv_prognose`, Standardausgabe |

| String | Leistung | Ausrichtung | Neigung | Datenbank | Messreihe | Feld | Einheit |
| --- | ---: | ---: | ---: | --- | --- | --- | --- |
| Ostdach | 4,8 kWp | 90° | 35° | `energiedaten` | `pv_leistung` | `ost` | W |
| Westdach | 4,8 kWp | 270° | 35° | `energiedaten` | `pv_leistung` | `west` | W |

Jedes Feld enthält die Leistung eines Strings. Beide Tag-Filter bleiben leer. Wattmorgen lernt ein Schattenprofil für Ost und eins für West und veröffentlicht zusätzlich die Summe. Über **Historie prüfen** siehst du den verfügbaren Messzeitraum pro Feld. Führe den **Schreibtest** aus und klicke dann **Speichern und starten**.

Übernimm für deine Anlage deren Koordinaten, Stringdaten und Feldnamen. Der Datenbankzugang braucht in diesem Beispiel Leserechte für `energiedaten` und Schreibrechte für `pv_prognose`. Falls der Server eine Anmeldung verlangt, hinterlege die Zugangsdaten.

## Unraid-Vorlage

Die Vorlage liegt unter [Templates/Unraid/my-Wattmorgen.xml](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/Templates/Unraid/my-Wattmorgen.xml). Kopiere sie nach `/boot/config/plugins/dockerMan/templates-user/` und wähle sie im Docker-Tab über **Container hinzufügen**. Vergib das WebUI-Kennwort und prüfe den Appdata-Pfad. Für einen lokalen Build ersetze im Feld **Repository** den Registry-Tag durch `wattmorgen:local`.

## Dokumentation und Lizenz

- [Admin-Handbuch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md) beschreibt Betrieb, Datensicherung, Training, Wettermodelle und Grafana.
- [Entwicklungsleitfaden](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/DEVELOPMENT_de.md) dokumentiert den Code, Tests und Plattform-Builds.
- [LICENSE](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/LICENSE) enthält die GNU Affero General Public License Version 3. Copyright © 2026 Bastian Kleinschmidt.

Die mitgelieferten Ländergrenzen helfen der WebUI, das passende Wettermodell vorzuschlagen. Für diesen Datensatz gilt die [PDDL-1.0](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/LICENSES/PDDL-1.0.txt). Die [Quellenangabe](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/app/weather_models/country-borders.json.license) nennt seine Herkunft.

[Über PayPal spenden](https://www.paypal.com/paypalme/debaschdi)
