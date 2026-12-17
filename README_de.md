# Wattmorgen

[English](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README.md) · [Docker Hub](https://hub.docker.com/r/debaschdi/wattmorgen)

![Wattmorgen-Banner mit Sonnenaufgang und PV-Modulen](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/assets/wattmorgen-banner.png)

Wattmorgen ist ein selbst betriebener Docker-Dienst für PV-Leistung in W oder kW und Tageserträge in kWh. Die Prognosen gibt es für bis zu 16 einzelne Strings und für die Gesamtanlage.

[Installation](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README_de.md#voraussetzungen) · [Erste Einrichtung](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README_de.md#erste-einrichtung) · [Admin-Handbuch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md) · [Änderungsprotokoll](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/CHANGELOG_de.md)

## Was Wattmorgen kann

- **Schönwetterpotenzial bis zu einem Jahr im Voraus berechnen.** Jeder String startet mit einem Profil aus Nennleistung, Ausrichtung und Neigung. So kannst du die Prognose direkt nach der Einrichtung nutzen.
- **Wiederkehrende Verschattung lernen.** Aus historischen Stringleistungen lernt Wattmorgen, wann Gebäude oder andere Hindernisse die Leistung mindern. Der Dienst prüft neue Messungen auf brauchbare sonnige Abschnitte und aktualisiert das Profil. In der WebUI kannst du einzelne Punkte und Zeiträume korrigieren oder das Training neu starten. Deine Korrekturen bleiben dabei erhalten.
- **Eine eigene Wetterkette zusammenstellen.** Wähle Modelle für kurz, mittel und lang oder verwende ein Länderprofil. Kachelmannwetter Premium steht mit einem kostenpflichtigen API-Schlüssel zur Auswahl.
- **Prognosen am eigenen Standort vergleichen.** Der optionale Vergleich bewertet die Wettermodelle anhand der gemessenen Erzeugung. Wähle in Grafana einen Tag, eine Woche, einen Monat, ein Jahr oder den gesamten aufgezeichneten Zeitraum.
- **Mit Wettermodellen prognostizieren.** Länderprofile für Deutschland, Österreich und die Schweiz wählen je nach Abdeckung ein passendes Modell. Die Wetterprognose reicht bei verfügbaren Daten bis zu sechs Tage im Voraus. Grafana zeigt Grenzen aus dem Ensemble, etwa P10 bis P90, für die Wetterprognose und die Wetterprognose mit Livekorrektur. Das Ensemble-Mittel zeigt die durchschnittliche PV-Leistung über die Modellmitglieder.
- **Die nächste Stunde mit aktuellen Messwerten abgleichen.** Aktuelle Wechselrichterwerte passen die Wetterprognose mit Livekorrektur an die Lichtverhältnisse an. Wattmorgen speichert die Wetterprognose und ihre Ensemblegrenzen vor der Livekorrektur. Beide folgen der gewählten Modellfolge.
- **Daten in InfluxDB schreiben und in Grafana anzeigen.** Quelle und Ziel können unabhängig InfluxDB 1.x oder 2.x verwenden. Für den Export lassen sich Messreihen, Feldnamen, Tags und Einheiten festlegen. Das mitgelieferte Grafana-Dashboard zeigt die Prognosekurven, aktuelle Ertrags- und Leistungswerte, Spitzenzeiten und eine Ertragstabelle.

- **Prognosen per MQTT ausgeben.** Wähle Kennzahlen, Tagesreihen und Dienststatus je String oder für die Gesamtanlage. Home Assistant kann die Sensoren automatisch erkennen. Im MQTT-Reiter kannst du die Konfiguration für Home Assistant und openHAB mit allen gewählten Topics und Dachflächen herunterladen. [MQTT-Format](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#mqtt-ausgabe) · [Vorlagen für die Hausautomation](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#hausautomation)

## Wie Wattmorgen Verschattung lernt

Wattmorgen berechnet zuerst eine Schönwetterkurve je Dachfläche. Aus dem Standort folgt der Sonnenstand. Modulleistung, Neigung und Ausrichtung bestimmen, wie viel Licht auf die Module fällt. Für die Schönwetterkurve verwendet Wattmorgen die am Standort übliche Temperatur und Windgeschwindigkeit. Mit einem geladenen PVGIS-Geländehorizont berücksichtigt die Berechnung Hügel und Berge ab dem ersten Tag. Wenn die Sonne innerhalb einer Viertelstunde hinter dem Gelände verschwindet oder wieder sichtbar wird, mittelt Wattmorgen die Minutenwerte dieses Intervalls.

1. **PV-Historie prüfen.** Wattmorgen liest Leistungsmesswerte aus InfluxDB für den gewählten Zeitraum. Es prüft die Viertelstundenwerte auf Lücken, unplausible Leistungen und längere Zeiträume, in denen unterschiedlich ausgerichtete Dachflächen fast dieselben Werte melden. Anhaltend hohe Messwerte gleicht es mit der möglichen Leistung der jeweiligen Dachfläche bei voller Sonne ab. Verdächtige Intervalle bleiben beim Training außen vor. Die Originaldaten bleiben erhalten.
2. **Sonnenfenster finden.** ERA5 liefert historische Wetterdaten und hilft, Temperatur, Wind und Schnee zu berücksichtigen. Mit fein aufgelösten Satelliten- oder Stationsdaten erkennt Wattmorgen stabile direkte Sonne auch bei niedrigem Sonnenstand und wenn die gemessene Globalstrahlung vom berechneten Wert abweicht. Ein sonniger Vormittag oder Nachmittag kann reichen. Ein anders ausgerichteter String hilft, wenn beide Flächen direktes Licht bekommen könnten. Ein Profil aus PV-Messwerten allein bekommt weniger Gewicht.
3. **Schatten am Sonnenstand lernen.** In geeigneten Fenstern wertet Wattmorgen PV-Minutenwerte aus. Bei ausreichender Datenlage kalibriert es die erwartete unverschattete Leistung und schätzt, wie viel direktes Licht jeden String erreicht. Ein Einbruch, der sich bei ähnlichem Sonnenstand an unabhängigen Tagen wiederholt, liefert mehr Hinweise auf Schatten als ein einzelner. Die Prognose berücksichtigt gewöhnliche Diffusstrahlung getrennt.
4. **Jahresprofil aufbauen.** Wattmorgen vergleicht wiederholt sonnige Zeitfenster bei ähnlichem Sonnenstand und berücksichtigt dabei die Einstrahlung auf der jeweiligen Dachfläche. Es prüft kurze Spitzen innerhalb eines Tages und größere Sprünge zwischen benachbarten Kalendertagen anhand sonniger Messfenster. Die Kurve wird dort nur angepasst, wenn die Messungen das stützen. Vier übereinstimmende, fein aufgelöste Sonnentage können einen neuen Schattenverlauf in derselben Saison belegen, wenn sich der frühere Verlauf davon deutlich unterscheidet. Bei ausreichender Messgrundlage lernt Wattmorgen getrennt für direktes und diffuses Licht.

Nach Sonnenuntergang am Anlagenstandort prüft Wattmorgen den Tag auf neue geeignete Fenster. Mit passenden Satelliten- oder Stationsmessungen kann ein sonniger Abschnitt am gleichen Abend ins Training einfließen, während ERA5 noch auf sich warten lässt. Im Reiter **Schattentraining** siehst du, für welche Tage Messdaten fehlen und wann die nächste Prüfung folgt. Abgearbeitete Tage verschwinden aus der Liste. Unter **Schattenkorrektur** kannst du heute oder gestern als sonnig melden, damit geeignete PV-Messungen mehr Gewicht erhalten. Decken zwei Meldungen dieselbe Minute im Jahresprofil ab, hat der neuere geeignete Messwert Vorrang. In der Vorschau zum gemeldeten Tag kannst du die gemessene Leistung mit der gelernten Kurve vergleichen.

Wiederholte Beobachtungen verbessern die Datengrundlage. Kleine Wolken, Schnee auf den Modulen oder eine ungemessene Abregelung können trotzdem wie Schatten aussehen. Im Reiter **Schattentraining** siehst du die laufende Phase, die verwendeten Daten und den Fortschritt im Schritt und im Gesamtlauf. [Trainingsdaten und Betrieb](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#welche-daten-braucht-das-training)

## Wie genau ist das Schönwetterprofil?

Im Rücktest mit 48 ausgesparten Prüftagen erreichte die Fünf-String-Anlage mit voller Historie **90,35 % mit Wattmorgen 1.1.0 (V11)** und **89,45 % mit 1.2.0 (V12)**. V12 lag in allen 15 Rücktests mit einem oder zwei Strings vor V11. Die einzelnen Ergebnisse und die Prüfmethode stehen im Vergleich. [Schönwetterprofile im Vergleich](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ACCURACY_de.md)

### Hilf Wattmorgen beim Schattentraining

Bestätige einen sonnigen Tag unter **Schattenkorrektur → Schönwettertag melden**. Wattmorgen gewichtet die geeigneten Messwerte stärker und kann den Schattenverlauf damit früher lernen. Heute und gestern stehen zur Auswahl. Melde Zeiträume mit stabiler Sonne, schneefreien Modulen und regulärem Anlagenbetrieb. [Anleitung zur Schönwettermeldung](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#einen-schönwettertag-melden)

## Screenshots

<details>
<summary><strong>PV-Prognose in der WebUI</strong></summary>

![Interaktive PV-Prognose und Wettermodell-Rangliste der Gesamtanlage mit Beispieldaten](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/12-pv-prognose.png)

</details>

Alle Screenshots verwenden Beispieldaten.

<details>
<summary><strong>MQTT-Ausgabe</strong></summary>

![MQTT-Topic-Auswahl für die normale Prognose](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/09-mqtt.png)

![Optionale MQTT-Topics für die Prognose mit WR-Livekorrektur](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/10-mqtt-live.png)

</details>

<details open>
<summary><strong>Anlagenstandort</strong></summary>

![Anlagenkoordinaten, Höhe und Zeitzone](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/01-einrichtung.png)

</details>

<details>
<summary><strong>InfluxDB-Messquelle und Ausgabe</strong></summary>

![InfluxDB-Verbindung, Prognosedatenbank und Export](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/07-influxdb.png)

</details>

<details>
<summary><strong>PV-Strings und Messreihen</strong></summary>

![PV-Strings und Messreihen](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/02-pv-strings.png)

</details>

<details>
<summary><strong>Datengrundlage fürs Schattentraining</strong></summary>

![Manueller Trainingsstart und historische Wetterquellen](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/08-training.png)

</details>

<details>
<summary><strong>Prognose</strong></summary>

![Prognose-Einstellungen und Sprung zur Wettermodell-Rangliste](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/03-prognose-und-ausgabe.png)

</details>

<details>
<summary><strong>Schattenprofil korrigieren</strong></summary>

![Schattenprofil korrigieren](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/04-schattenprofil.png)

</details>

<details>
<summary><strong>Grafana · PV-Leistungsprognose</strong></summary>

![Aktueller Ertrag, Leistung und Spitzenzeiten über der PV-Prognose und den Messwerten](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/05-grafana-leistung.png)

</details>

<details>
<summary><strong>Grafana · Tagesertrag</strong></summary>

![Tagesertrag mit Istwert, gewählter Prognose und Schönwetterpotenzial](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/06-grafana-tagesertrag.png)

</details>

<details>
<summary><strong>Debug-Protokoll</strong></summary>

![Aufbewahrung des Protokolls und Download im Original oder anonymisiert](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/docs/screenshots/11-debug.png)

</details>

## Voraussetzungen

- Docker auf AMD64, ARMv7 oder ARM64. Für den Start mit Compose brauchst du das Docker-Compose-Plugin.
- Eine erreichbare InfluxDB 1.x oder 2.x für die Ausgabe. Für das Schattentraining brauchst du historische Leistungsmesswerte der jeweiligen Strings. Ohne Messwerte verwendet Wattmorgen das berechnete Profil.
- Internetzugriff des Containers auf die gewählten Wetteranbieter. Grafana ist optional und zeigt die Werte über das exportierbare Dashboard.

## Docker-Tags

Mit `latest` wählt Docker das Image für deinen Prozessor automatisch aus. Mit einem versionierten Tag bleibst du bei einer bestimmten Ausgabe.

| Plattform | Update-Tag | Format für feste Versionen |
| --- | --- | --- |
| x86-64 (AMD64) | `amd64` | `amd64-<version>` |
| 32-Bit ARMv7 | `arm32v7` | `arm32v7-<version>` |
| 64-Bit ARM | `arm64v8` | `arm64v8-<version>` |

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

Beim ersten Öffnen zeigt Wattmorgen, welche drei Bereiche du einrichten musst. Die Reiter haben einen gemeinsamen Button **Speichern und starten**.

1. **WebUI öffnen.** Auf dem Docker-Host erreichst du sie unter `http://127.0.0.1:8090/`. Bei einem NAS verwendest du dessen LAN-Adresse und den freigegebenen Port. Falls die Anmeldung aktiv ist, nutze den von dir konfigurierten Benutzernamen und das Kennwort.
2. **Standort angeben.** Unter **Standort** trägst du Koordinaten, Höhe und Zeitzone ein. Daraus berechnet Wattmorgen den Sonnenstand und die Ortszeit der Prognose. Der Standort bestimmt auch die Wettermodellempfehlung. Wenn Hügel oder Berge die Sonne verdecken, kannst du unter **Standort** den Geländehorizont abrufen. [Geländehorizont einrichten](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#gel%C3%A4ndehorizont)
3. **PV-Strings erfassen.** Trage unter **PV-Strings → Moduldaten** je Dachfläche Name, DC-Nennleistung in kWp, Ausrichtung (0° Nord, 90° Ost, 180° Süd, 270° West) und Neigung zur Waagerechten ein. Wattmorgen braucht diese Angaben für das Startprofil und um die vorhergesagte Einstrahlung in Leistung auf jeder Modulfläche umzurechnen.
4. **InfluxDB-Ziel verbinden.** Gib unter **InfluxDB → Prognosen speichern** die Verbindung und eine Zieldatenbank oder den DBRP-Namen für InfluxDB 2.x ein. Liegen deine PV-Messungen auf demselben Server und nutzen denselben Zugang, kannst du die Verbindung für eine eigene Prognosedatenbank wiederverwenden. Der **Schreibtest** prüft das Ziel.
5. **Vorhandene PV-Messwerte ergänzen.** Verbinde unter **InfluxDB → PV-Messwerte lesen (optional)** die Quelle und klicke **Messquelle prüfen und Felder laden**. Wähle unter **PV-Strings → PV-Messwerte zuordnen (optional)** für jede Dachfläche Datenbank, Messreihe, Leistungsfeld und Einheit. Verwende Momentanleistung in W oder kW, möglichst minütlich. Damit lernt Wattmorgen, wann ein String verschattet ist, und kann die kurzfristige Prognose anhand aktueller Messwerte anpassen. Wähle im **Schattentraining** das erste Datum, ab dem die Werte zur heutigen Modulbelegung passen. Bei der Ersteinrichtung wählt Wattmorgen Satellitenstrahlung und ERA5 vor, sobald du PV-Historie zuordnest. Bestehende Anlagen können die Empfehlung unter **Schattentraining** übernehmen. So kann es auch mit einem String oder gleich ausgerichteten Strings sonnige Abschnitte auswerten. **Passende Wetterdaten finden** prüft, welche Satelliten- oder Stationsdaten zu diesen PV-Messungen vorliegen. ERA5 und zusätzliche Quellen stellst du unter **Wetterquellen fürs Training einstellen** ein.
6. **Modell prüfen und speichern.** Unter **Prognose-Einstellungen** prüfst du mit **Wetterdaten prüfen** die Abdeckung. Klicke **Speichern und starten**. Der Status zeigt, ob Wattmorgen das berechnete oder vorhandene Profil verwendet oder ein Training startet. Später kannst du unter **Schattentraining → Schattenprofil neu trainieren** ein neues Training anfordern. Für die Visualisierung lädst du unter **InfluxDB** das Dashboard herunter und importierst es in Grafana.

Im Reiter **PV-Prognose** vergleichst du Schönwetterprofil, Wetterkurve und Prognosegrenzen für heute, morgen und übermorgen. Das Diagramm liest aus der gespeicherten InfluxDB-Ausgabe. [Prognosediagramm verwenden](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#pv-prognose-in-der-webui)

Das [Admin-Handbuch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#welche-daten-braucht-das-training) erklärt die Messdatenanforderungen, Prognosehorizonte und die Prüfung von Training und Ausgabe. Im Reiter [Debug](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#debug-protokoll) findest du aktuelle Vorgänge und kannst das Protokoll herunterladen.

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

Jedes Feld enthält die Leistung eines Strings. Beide Tag-Filter bleiben leer. Wattmorgen lernt ein Schattenprofil für Ost und eins für West und veröffentlicht zusätzlich die Summe. Unter **Training → Verfügbare PV-Messungen prüfen** siehst du den verfügbaren Messzeitraum pro Feld. Führe den **Schreibtest** aus und klicke dann **Speichern und starten**.

Übernimm für deine Anlage deren Koordinaten, Stringdaten und Feldnamen. Der Datenbankzugang braucht in diesem Beispiel Leserechte für `energiedaten` und Schreibrechte für `pv_prognose`. Falls der Server eine Anmeldung verlangt, hinterlege die Zugangsdaten.

## Unraid-Vorlage

Die Vorlage liegt unter [Templates/Unraid/my-Wattmorgen.xml](https://raw.githubusercontent.com/DeBaschdi/docker.wattmorgen/main/Templates/Unraid/my-Wattmorgen.xml). Kopiere sie nach `/boot/config/plugins/dockerMan/templates-user/` und wähle sie im Docker-Tab über **Container hinzufügen**. Vergib das WebUI-Kennwort und prüfe den Appdata-Pfad. Für einen lokalen Build ersetze im Feld **Repository** den Registry-Tag durch `wattmorgen:local`.

## Dokumentation und Lizenz

[Änderungsprotokoll](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/CHANGELOG_de.md)

- [Admin-Handbuch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md) beschreibt Betrieb, Datensicherung, Training, Wettermodelle und Grafana.
- [Entwicklungsleitfaden](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/DEVELOPMENT_de.md) dokumentiert den Code, Tests und Plattform-Builds.
- [LICENSE](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/LICENSE) enthält die GNU Affero General Public License Version 3. Copyright © 2026 Bastian Kleinschmidt.

Die mitgelieferten Ländergrenzen helfen der WebUI, das passende Wettermodell vorzuschlagen. Für diesen Datensatz gilt die [PDDL-1.0](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/LICENSES/PDDL-1.0.txt). Die [Quellenangabe](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/app/weather_models/country-borders.json.license) nennt seine Herkunft.

[Über PayPal spenden](https://www.paypal.com/donate/?hosted_button_id=CZLBELZ8NE9L4)
