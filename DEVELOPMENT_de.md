# Wattmorgen-Entwicklungsleitfaden

[English](DEVELOPMENT.md)

Die [README_de.md](README_de.md) führt durch Installation und Ersteinrichtung. [ADMIN_de.md](ADMIN_de.md) beschreibt Konfiguration und Betrieb. Die Projektstruktur unten zeigt, in welcher Datei die jeweilige Funktion liegt.

## Inhaltsverzeichnis

- [1. Geltungsbereich und Laufzeit](#1-geltungsbereich-und-laufzeit)
- [2. Projektstruktur](#2-projektstruktur)
- [3. Lokal starten und debuggen](#3-lokal-starten-und-debuggen)
- [4. Konfiguration und Anlagenzustand](#4-konfiguration-und-anlagenzustand)
- [5. Prognose und Training](#5-prognose-und-training)
- [6. InfluxDB und Grafana](#6-influxdb-und-grafana)
- [7. WebUI und HTTP-Schnittstelle](#7-webui-und-http-schnittstelle)
- [8. Datenquellen und Prüfarchiv](#8-datenquellen-und-prüfarchiv)
- [9. Änderungen prüfen und veröffentlichen](#9-änderungen-prüfen-und-veröffentlichen)
- [10. Fehlersuche](#10-fehlersuche)

---

## 1. Geltungsbereich und Laufzeit

Der Container berechnet das Schönwetterprofil aus Moduldaten oder lernt es aus PV-Leistung je String. Eine InfluxDB-Messquelle ist optional. Prognosen, Vergleichswerte und Fehlerkennzahlen erscheinen in der konfigurierten Zieldatenbank. Die Einrichtung erfolgt über eine WebUI im selben Container.

- AMD64 und ARM64 verwenden Python 3.12 auf Debian Bookworm mit [requirements.lock](app/requirements.lock). ARMv7 verwendet Python 3.11 auf Debian Bookworm mit den Debian-Paketen für NumPy, Pandas, h5py und ecCodes. SciPy 1.15.3 kommt als ARMv7-Wheel von piwheels mit festgelegter SHA-256-Prüfsumme. Die ARMv7-Datei setzt den Pfad zur Systembibliothek von ecCodes explizit. Die zusätzlich installierten Python-Pakete stehen in [requirements.arm32v7.lock](app/requirements.arm32v7.lock).
- InfluxDB 1.x und 2.x über InfluxQL und die zum Datenmodell passende Einrichtung von Aufbewahrung oder Buckets. Die Oberfläche benötigt einen Browser mit Unterstützung für die verwendeten Standard-Web-APIs. Bei neuen Formulareingaben erhält der Feldname einen Eintrag in `fieldHelp` mit Erklärung in beiden Sprachen. `data-help` ordnet dynamische Felder zu. `uiMessage()` und `uiAttribute()` halten Laufzeittexte und Platzhalter beim Sprachwechsel aktuell. Speichern und Abrufe verwenden unveränderte Feldwerte. Prüfe neue Eingaben mit Tipp, Tastatur und ungespeicherten Werten in beiden Sprachen. Grafana ist für Anzeige und Import des Beispiel-Dashboards optional.
- Das [Startskript](root/usr/local/bin/pv-prognose-entrypoint) setzt `TZ` aus `TIMEZONE` und startet Python mit `USER_ID:GROUP_ID`. Der Standard ist `10001:10001`. Bei einem expliziten Docker-Benutzer greift dessen UID/GID. Das Zustandsverzeichnis muss für den Dienst schreibbar sein.

## 2. Projektstruktur

| Wenn du daran arbeitest | Datei | Zuständigkeit |
| --- | --- | --- |
| Images, Port und Volume | [Dockerfile](Dockerfile), [Dockerfile.amd64](Dockerfile.amd64), [Dockerfile.arm32v7](Dockerfile.arm32v7), [Dockerfile.arm64v8](Dockerfile.arm64v8), [docker-compose.yml](docker-compose.yml), [.env.example](.env.example) | Plattform-Builds, WebUI-Port und persistentes Volume |
| Distribution | [multi-arch-manifest.yaml](multi-arch-manifest.yaml), [Unraid-Vorlage](Templates/Unraid/my-Wattmorgen.xml) | Registry-Tags, gemeinsames Plattformmanifest und Container-Einstellungen in Unraid |
| Konfiguration und Quellenauswahl | [settings.py](app/settings.py), [config.example.json](config.example.json) | Konfiguration vereinheitlichen, Strings validieren, InfluxQL und Live-Auswahllisten |
| Speichern, Anmeldung und Prozessstart | [setup_server.py](app/setup_server.py) | HTTP-Endpunkte, atomarer Schreibvorgang, Prozessüberwachung und Trainingsstatus |
| Prognosevorschau | [forecast_preview.py](app/forecast_preview.py) | Standardreihen für einen Tag in der Anlagenzeitzone aus InfluxDB lesen und Lücken erhalten |
| Oberfläche | [setup.html](app/setup.html), [setup_locale.js](app/setup_locale.js), [Grafiken](docs/assets/) | Einrichtung, Vorschau, Schattenkorrektur und Grafana-Download. Der Server bettet beim Abruf der Seite den Sprachkatalog ein. |
| Geländeschatten | [terrain_horizon.py](app/terrain_horizon.py) | PVGIS-5.3-Antwort prüfen, Winkel umrechnen und den gespeicherten Horizont kreisförmig interpolieren |
| Berechnetes Startprofil | [start_profile.py](app/start_profile.py) | Einstrahlung, Modul- und AC-Leistung sowie Abdeckung durch historische Daten |
| Klimareferenz je Tag | [climate_reference.py](app/climate_reference.py) | Gespeicherte NASA-POWER-Monatsmittel, Interpolation in der Anlagenzeitzone und thermische Ersatzwerte |
| PV- und Wetterdaten | [data_sources.py](app/data_sources.py) | InfluxDB-Lesezugriff, ICON, Wetterhistorie, Cache und Ausgabepfad |
| Wettermodelle und Standortprüfung | [weather_models](app/weather_models), [setup_weather.py](app/setup_weather.py) | Wetteranbieter, Länderprofile, UI-Metadaten und Prüfung am Wetterpunkt |
| Historische Stationsdaten | [station_weather.py](app/station_weather.py), [alpine_stations.py](app/alpine_stations.py) | DWD, GeoSphere Austria, MeteoSchweiz und CSV, Cache, Zeitzuordnung und verfügbare Messzeiträume |
| Historische Satellitenstrahlung | [satellite_weather.py](app/satellite_weather.py) | Strahlungsintervalle, Quellenwahl, Cache und Abgleich mit den PV-Messzeiten |
| Empfehlung für Trainingsdaten | [training_recommendation.py](app/training_recommendation.py) | Überlappung mit den PV-Messungen, Stationsentfernung, Höhe und Datenabdeckung |
| Automatisches Schattentraining | [pv_model.py](app/pv_model.py), [beam_shade.py](app/beam_shade.py), [training_quality.py](app/training_quality.py), [solar_training_windows.py](app/solar_training_windows.py) | Quellen prüfen, Sonnenfenster erkennen, unverschattete Leistung kalibrieren und Minutenprofile lernen |
| Manuelle Schattenkorrektur | [shade_settings.py](app/shade_settings.py), [shade_profile.py](app/shade_profile.py) | Profilordner, Validierung der Korrekturpunkte, Interpolation und Vorschau |
| Prognosegrenzen | [forecast_band.py](app/forecast_band.py), [ruc_ensemble.py](app/ruc_ensemble.py), [geosphere.py](app/weather_models/geosphere.py) | Ensembles und publizierte Strahlungsquantile in Spannen der PV-Leistung umrechnen |
| Taktung und Prognoseberechnung | [service.py](app/service.py) | Training, Wetterabruf, Jahresprofil, Tageserträge, Kurzfristkorrektur und Soll-Ist-Abgleich |
| Buckets unter InfluxDB 2.x | [influx_v2.py](app/influx_v2.py) | Organisation, Bucket-Anlage und DBRP-Zuordnung |
| Messreihen und Grafana | [output_config.py](app/output_config.py), [outputs.py](app/outputs.py) | Standardreihen, benutzerdefinierte Ausgabe, Line Protocol, Aufbewahrung und Dashboard-JSON |
| Prüfprotokoll | [forecast_audit.py](app/forecast_audit.py) | SQLite-Archiv, Modellstände, zusätzliche Beobachtungsdaten und Prüfwerkzeug |

## 3. Lokal starten und debuggen

Verwende einen frischen Checkout oder eine Arbeitskopie mit einem eigenen Compose-Projektnamen. Setze in der lokalen `.env` ein Testkennwort und `PV_SETUP_PORT=18090`. Weise in der WebUI Testmessreihen oder eine Kopie der Historie und eine eigene Zieldatenbank zu. Die InfluxDB-URL muss aus dem Container erreichbar sein.

```sh
cp .env.example .env
# In .env PV_SETUP_PASSWORD und PV_SETUP_PORT=18090 setzen.
docker build -t wattmorgen:local .
PV_IMAGE=wattmorgen:local docker compose -p pv-prognose-dev up -d --pull never
docker compose -p pv-prognose-dev logs -f pv-prognose
curl --user admin http://127.0.0.1:18090/api/status
```

Öffne `http://127.0.0.1:18090/` für die Einrichtung. Unter Windows heißen die entsprechenden Kopier- und HTTP-Befehle `Copy-Item` und `curl.exe`. `docker compose -p pv-prognose-dev down` beendet die Testinstanz und erhält deren Volume.

Die Zugriffskontrolle liegt in `setup_access.py`. Der Modus für HTTP Basic und die zulässigen Einbettungs-Origins werden beim Containerstart geladen. Ein vorgeschalteter Proxy kann die eingebettete Seite mit der eigenen Zugriffskontrolle schützen.

Der HTTP-Server und der überwachte Prozess `service.py` schreiben in dasselbe Containerlog. Bei neuen Einstellungen prüft der Server die Zieldatenbank und startet den Prognoseprozess mit der neuen Konfiguration. Der Webserver bleibt erreichbar. `/api/status` zeigt den Dienst- und Trainingsstatus. Ob eine Prognose angekommen ist, lässt sich an einem frischen `issued_s` in InfluxDB oder an der entsprechenden Ausgabe im Prüfarchiv erkennen.

## 4. Konfiguration und Anlagenzustand

Einstiegspunkt für neue Optionen ist `settings.normalize()`. Prognosehorizonte und Ausgabemapping gehören in `output_config.py`. Bei einer neuen Option für die WebUI prüfe auch `loadOutput()` und `payload()` in `setup.html` sowie die gespeicherte Beispielkonfiguration. String-IDs werden in Datenbank-Tags, Profilen, Korrekturen und Grafana-Abfragen verwendet.

| Pfad im Container | Inhalt |
| --- | --- |
| `/state/config.json` | Standort, Quellen, Ziel, Horizonte, Ausgabezuordnung und manuelle Schattenpunkte. Enthält gegebenenfalls InfluxDB-Zugangsdaten. |
| `/state/sites/<Anlagenkennung>/schattenprofil.json`, `schattenprofil-station.json`, `schattenprofil-pv.json` | Kalenderprofile je String für ERA5, Station allein und PV allein. Jedes speichert die Metadaten der Trainingsfenster. |
| `/state/sites/<Anlagenkennung>/training/` | Viertelstundenwerte und historische Wetterantworten blockweise im Cache |
| `/state/sites/<Anlagenkennung>/training-minutes/` | Cache der PV-Minutenwerte für abgeschlossene Monate |
| `/state/clear-reports/<Standortkennung>/clear-reports.json` | Bestätigte Schönwettertage mit UTC-Stichtag und Trainingsrevision. Koordinaten und Zeitzone bestimmen die Standortkennung. |
| `/state/sites/<Anlagenkennung>/training-progress.json` | Prozent, Phase, Laufzeit und Status des Trainingsprozesses. Die WebUI zeigt nur den zum aktuellen Prozess gehörenden Stand. |
| `/state/sites/<Anlagenkennung>/training-request.json` und `training-result.json` | Ausgelöstes und quittiertes manuelles Neutraining je Anlage. Ein offener Auftrag übersteht einen Prozess- oder Containerneustart. |
| `/state/sites/<Anlagenkennung>/prognose-audit.sqlite3` | Wetter- und Prognoseläufe sowie Modellstände zum Abgleich |

`shade_settings.site_directory()` berechnet die Anlagenkennung. Bei Änderungen an Moduldaten, Horizonten, benutzerdefiniertem Export und manuellen Korrekturen bleibt die Kennung gleich. Beim ersten Start übernimmt der Setup-Dienst gegebenenfalls den Ordner mit der früheren Kennung, die Moduldaten einbezog. Standort, Messquellenzuordnung und Trainingsbeginn können einen neuen Profilordner erzeugen. Auch die Standard-Zieldatenbank, der Wetterpunkt für die Prognose und Stringnamen beeinflussen den Ordner. Stimmen die Trainingsdaten überein, kann der Setup-Dienst ein passendes Profil in den neuen Ordner übernehmen. `shade_settings.profile_needs_training()` prüft Profilversion und Trainingssignatur beim Speichern und beim Start des Prognosedienstes nach denselben Regeln.

`PV_SETUP_AUTH` und `PV_SETUP_USERNAME` wählen den Modus und Benutzer. `PV_SETUP_PASSWORD` oder `PV_SETUP_PASSWORD_FILE` setzt das Kennwort. `PV_HOME` und `PV_CONFIG` überschreiben bei Bedarf das Zustandsverzeichnis beziehungsweise die Konfigurationsdatei. Der überwachende Prozess gibt dem Prognosedienst die konkreten Pfade als `PV_CONFIG` und `PV_STATE` mit. Zusammensetzung und Vorrang der weiteren Variablen stehen in `settings.py` und im [Admin-Handbuch](ADMIN_de.md#container-betreiben).

## 5. Prognose und Training

### 5.1 Ersttraining und Nachlernen

1. `data_sources.training_inputs()` liest PV-Viertelstunden, Anzahl der Messwerte und historische Wetterwerte in Blöcken. `pv_model.training_windows()` markiert geeignete Messfenster je String und weitere Kandidaten.
2. `minute_measurements()` lädt die Auflösung für das Minutenprofil. `common_cloud_minutes()` prüft kurze gemeinsame Einbrüche und längere Helligkeitswechsel getrennt. Bei langen Übergängen vergleicht der Filter die Leistung mit jeder Flanke einzeln. `build_profile()` sammelt plausible Werte je String.
3. `day_grid()` bildet den Median bestätigter Messwerte je Kalendertag und Sonnenminute. Es interpoliert fehlende Tage zyklisch über den Jahreswechsel. Der höchste plausible Kandidat aus bestätigten und kürzeren sonnigen Fenstern kann an derselben Jahres- und Sonnenminute die Interpolation oder den Median anheben. Der Minutenverlauf im Rohsignal und benachbarte Zellen begrenzen Einzelspitzen.
4. `supported_valleys()` prüft kurze Täler gegen Messwerte der bis zu 18 Kalendertage davor und danach. Je Seite stützen mindestens zwei Kalendertage die Anhebung. Eine gemeinsame Untergrenze für den ganzen Abschnitt vermeidet neue Spitzen an einzelnen Minuten. Wiederholt niedrige Vergleichswerte begrenzen die Anhebung.
5. `interpolate_daylight()` interpoliert mit PCHIP zwischen repräsentativen Stützpunkten im 15-Minuten-Abstand. `cap_unconfirmed_peaks()` begrenzt lokale Hochpunkte anhand der oberen Quantile vorhandener Minutenwerte in den beiden Zweiwochenfenstern. `unsupported_peak_interiors()` vergleicht den relativen Höhenunterschied zu den Flanken. Mindestens vier ausreichend belegte Tage pro Seite sind nötig. Wiederholt sich die Form auf keiner Seite in mindestens einem Drittel der Fälle, lässt PCHIP die regulären Stützpunkte im Inneren des Abschnitts aus. Bestätigte Schattenpunkte behalten Vorrang. Bei ausschließlich fallenden Kanten glättet eine monoton fallende Regression kurze Gegenbewegungen. [SciPy zum Finden lokaler Hochpunkte](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.find_peaks.html) · [SciPy zur monotonen Regression](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.isotonic_regression.html)
6. `reconcile_calendar()` prüft Abweichungen zur selben Sonnenminute an benachbarten Kalendertagen. Stimmen die benachbarten Kurven überein, können mindestens zwei durch Strahlungsdaten gestützte Tage pro Seite eine Anhebung belegen. `bracketed_sun_gain()` begrenzt sie auf die gemessene Leistung und verlangt Belege aus aufeinanderfolgenden Fünfminutenabschnitten. Zwei unabhängige sonnige Beobachtungen am Zielkalendertag können die Abweichung bestätigen. `reconcile_shape()` prüft danach kurze Richtungswechsel innerhalb eines Tages. Bestätigte Schönwettermeldungen werden anschließend berücksichtigt.
7. `train()` speichert das Ergebnis atomar und meldet den Fortschritt aus Datenblöcken, Monatsfenstern und Strings. Nach dem Ersttraining zeigt die WebUI zusätzlich die gemessene Laufzeit.

Während des Trainings liefert `GET /api/status` in `training.stage` den aktuellen Schritt, die Gesamtanzahl, den Schrittfortschritt, die Bezeichnung und die verwendeten Quellen. `training.percent` enthält den Gesamtfortschritt. Die Schritte richten sich nach den gespeicherten Quellen. Ältere Fortschrittsdateien ohne diese Felder bleiben lesbar.

Bei überlappenden Schönwettermeldungen wählt `day_grid()` je Kalendertag und Sonnenminute die jüngste Beobachtung mit ihrem Leistungswert und dem Gewicht der zugehörigen Wetterdaten. Ältere Meldungen ergänzen offene Minuten und können nach Rücknahme einer neueren Meldung wieder stärker zählen.

Der Dienst schließt den Trainingstag eine Stunde nach Sonnenuntergang am Standort. `shade_schedule.py` speichert ausstehende Tage vor dem Start in `training-schedule.json`. Mehrere fällige Tage teilen sich einen Datenlauf. Offene Tage bleiben bei einem Fehler oder Neustart vorgemerkt. Ein abgearbeiteter Tag verlässt die Warteschlange. `pv_model.py` vergleicht `eligible_end`, `candidate_end` und die einzelnen zuletzt akzeptierten Zeitfenster. So kann auch ein verspäteter Messwert vor dem bisherigen letzten Fenster ein Training auslösen. In der Lücke bis ERA5 reichen aktuelle Temperatur-, Wind- und Schneehöhenwerte allein für die Auswahl nicht aus. Ein vollständig erfasstes, stabiles Strahlungsfenster muss die Sonneneinstrahlung auf der Modulfläche belegen. Die Berechnung legt PV-Monatsdaten und exakte Zwischenergebnisse in einer temporären Datei im Standort-Datenverzeichnis ab. Beim unveränderten Speichern und bei Änderungen am Ausgabeformat bleibt das vorhandene Profil erhalten. Manuelles Neutraining baut das Profil auch ohne neue Messfenster neu. Nach einem Image-Update mit neuer Profilversion trainiert Wattmorgen konfigurierte Messreihen automatisch. Bis zum Abschluss verwendet es das passende bisherige Profil weiter. Ein Update mit gleicher Profilversion verwendet den gespeicherten Stand. Der Job läuft im Prognoseprozess neben dem Wetterabruf. Bei Erfolg übernimmt der Dienst das neue Profil mit den gespeicherten Korrekturpunkten und veröffentlicht neue Prognosen. Bei einem Trainingsfehler bleibt das bisherige Profil im Einsatz und der Status zeigt die Ursache.

`use_training_weather: false` schaltet ERA5 ab. Die Station wird separat ausgewählt. Mit Station speichert der Dienst `schattenprofil-station.json`, ohne Station `schattenprofil-pv.json`. Beide Betriebsarten nutzen Messwerte bis zum letzten abgeschlossenen UTC-Tag. Anlagen-ID und PV-Cache bleiben gemeinsam. `alpine_stations.py` liest Klimastationen von GeoSphere Austria und SwissMetNet-Archive von MeteoSchweiz.

Optionale Stationswerte ergänzen das Wetterarchiv feldweise. DWD-Strahlungssummen in J/cm² werden zu 10-Minuten-Mitteln in W/m² mit dem Zeitstempel der Intervallmitte. Im ERA5-Modus vergleicht und speichert das Training auf 25 °C Modultemperatur bezogene PV-Leistung. Jedes Profil speichert die Trainingssignatur und, sofern vorhanden, die Anzahl der Stationsmesswerte. Die Stationseinstellung verwendet denselben Anlagenordner und dieselben manuellen Korrekturen. Der prognostizierte Direktanteil begrenzt die Übernahme eines Schönwetterüberschusses.

`training_station` mit `{"provider":"satellite"}` wählt Satellitenstrahlung als Beobachtungsquelle. Anlagen-ID und manuelle Korrekturen gelten weiter. Das Profil heißt `schattenprofil-satellit-era5.json` oder `schattenprofil-satellit.json`. [satellite_weather.py](app/satellite_weather.py) lädt DWD MTG, LSA SAF und SARAH‑3 im jeweiligen 10-, 15- oder 30-Minuten-Raster. Der Leser verschiebt rückwärts gemittelte Werte zur Intervallmitte und wählt je UTC-Stunde die Quelle mit den meisten gültigen Minuten. Bei gleicher Abdeckung gewinnt die feinere Quelle. PV-Minuten werden nur innerhalb verfügbarer Strahlungsintervalle zugeordnet. Abgeschlossene Zeitblöcke werden unter `/state/training-weather/satellite/` je Koordinaten und Anbieter gespeichert. Mit aktivem ERA5 bestimmt die Satellitenstrahlung die lokalen Strahlungsfilter und das Direktlichtprofil. ERA5 liefert die thermischen Eingangsgrößen. Das Profil erfasst die Anzahl der Werte je Satellitenquelle. [Open-Meteo-Satelliten-API und Anbieterangaben](https://open-meteo.com/en/docs/satellite-radiation-api)

`training_station.sources` nimmt optional eine geordnete Liste von einer bis drei unterschiedlichen Satellitenmodell-IDs an. Die Reihenfolge entscheidet bei gleicher Stundenabdeckung. Eigene Auswahlen erhalten einen Profilzusatz aus der geordneten Liste. Anlagen-ID und Strahlungscache bleiben gemeinsam. `GET /api/config` liefert den Katalog für die Auswahl. `POST /api/training-recommendation` nimmt die Einrichtungsdaten entgegen. [training_recommendation.py](app/training_recommendation.py) prüft die PV-Tage bis zum Trainingsstichtag und gibt die Strahlungsabdeckung der Einzelquellen, der automatischen Kette und von bis zu zehn Stationen zurück. Die Antwort enthält die Empfehlung und die verwendeten Schwellenwerte. Der Endpunkt speichert keine Einstellungen.

`POST /api/stations` listet nahe Stationen von DWD, GeoSphere Austria und MeteoSchweiz sowie lokal hinterlegte CSV-Stationen. Um eine Station zu hinterlegen, ergänze im JSON-Array in `/state/weather-stations/stations.json` ein Objekt mit `file`, `name`, `source`, `latitude`, `longitude` und `elevation_m`. Unter `file` steht der CSV-Dateiname aus diesem Ordner. Der Messzeitraum ergibt sich aus gültigen Werten innerhalb des Trainingszeitraums. Die Auswahl speichert den Anbieter und die Stationskennung beziehungsweise den CSV-Dateinamen. Der Abgleich prüft anschließend, an welchen Tagen tatsächlich PV- und Stationsmessungen vorliegen.

Für die Dämmerung sammelt `pv_model.twilight_profile()` Messwerte nach Jahreszeit, Sonnenhöhe und Tageshälfte. `shade_profile.learned_power()` blendet zwischen 4° und 7° Sonnenhöhe auf das Minutenprofil über. Prüfe Sonnenaufgang und Sonnenuntergang bei Profiländerungen mit historischen Messwerten.

Das Profil speichert je String optional `beam_transmission` als sortierte Paare aus Sonnenstandszelle und Durchlass in Promille. Die Zellen haben eine halbe Gradbreite in Azimut und Höhe. Pro Höhenzeile gibt es 720 Azimutzellen. Für berechnete Archivwerte müssen mindestens fünf Tage übereinstimmen, für fein aufgelöste Messungen drei. Eine Zelle bündelt Messungen bei passendem Azimut und höchstens 1,5° Höhenunterschied. `observed_beam_cells` kennzeichnet Zellen, die unabhängige feine Strahlungsmessungen stützen. Bei wiederholt geringer Direktleistung können sie das Gewicht einer zu hohen gelernten Schönwetterkurve reduzieren. `diffuse_calibration` speichert optionale Faktoren für klaren und bedeckten Himmel aus stabilen Abschnitten mit wenig direktem Licht auf der Dachfläche. Die Wetterprognose skaliert Direkt- und Diffusanteil getrennt. Manuelle Leistungskorrekturen haben Vorrang.

`beam_projection()` verwendet denselben Direktlichtdurchlass für Schönwetterkurve und Wetterprognose. `guard_attenuation_islands()` begrenzt einen starken, kurzen Verlust, wenn der Median der Abschattung auf beiden Seiten deutlich niedriger ist. Die Vergleichspunkte liegen 5, 7,5 und 10 Minuten vor und nach dem Zeitstempel. Die gelernte Wattkurve braucht eine gute Messabdeckung und darf an dieser Stelle keinen passenden Einbruch zeigen. Verdeckt das Gelände in einem Prüffenster von ±20 Minuten die Sonne, bleibt die gelernte Abschattung erhalten. Die Prüfung folgt dem tatsächlichen Sonnenpfad und funktioniert bei Einzelwerten und Zeitreihen. Sie verwendet die bestehenden Profilfelder.

`training_quality.py` prüft die Historie auf länger nahezu identische Messwerte unterschiedlich ausgerichteter oder dimensionierter Strings und auf unplausible Leistungen. Anhaltend zu hohe Leistungen erkennt der Filter anhand der konfigurierten Modulfläche bei freiem Horizont und einheitlicher Zelltemperatur. Die Toleranz berücksichtigt kurze Strahlungsspitzen, kalte Module und geschätzte Dachwinkel. Die Ausschlüsse gelten für Trainingsviertelstunden und die zugehörigen Minuten. Das Profil speichert die Meldungen unter `history_quality`. Das Debug-Protokoll nennt Dachflächen und Zeitraum. Rohdaten und Zwischenspeicher behalten ihre ursprünglichen Werte.

`solar_training_windows.py` prüft zusammenhängende Strahlungsintervalle und die direkte Einstrahlung je Dachfläche. Anhaltende Direktstrahlung und ein geringer Diffusanteil können fein aufgelöste Messfenster bestätigen, wenn die Globalstrahlung vom berechneten Wert abweicht. Diese Prüfung greift ab 4° Sonnenhöhe. Über 16° steigt die nötige Direktstrahlung mit der berechneten Direktkomponente. Grobe Messungen von 16 bis 30 Minuten stützen zusammenpassende PV-Viertelstunden. In minutengenaue Direktlichtzellen gehen sie nicht ein. Die tägliche Trainingsprüfung verwendet dieselbe Bestätigung für feine Intervalle. `tiles.coverage_pct` zählt unterschiedliche, ausreichend belegte Messtage auch über mehrere Jahre einzeln. `tiles.irradiance_coverage_pct` hält fest, welche davon fein aufgelöste Strahlungsdaten bestätigen. Mit PV-Daten allein liegt das Gewicht bei höchstens 60 %, sofern ein manuell gemeldetes Fenster keine stärkere Grundlage liefert. `calibration_samples()` berechnet den Leistungsfaktor bei unverschatteten Modulen über mehrere Tage und Sonnenstandssektoren. Die optionale `calibration` skaliert die berechneten Direkt- und Diffusanteile einmalig. Gelernte Wattwerte und manuelle Korrekturen bleiben absolute Leistungen.

Nach der Glättung vergleicht `reconcile_observations()` das Profil in Fünfminutenabschnitten mit Tagesmedianen aus unabhängig belegten Sonnenfenstern innerhalb von sieben Kalendertagen. `irradiance_reference()` gleicht die Einstrahlung auf der Dachfläche begrenzt ab, damit systematische Unterschiede zur berechneten Strahlung die gemessene Leistung nicht verzerren. Mindestens vier Tage und eine übereinstimmende Mehrheit sind nötig. Halbstündliche Messungen können länger anhaltende Abweichungen bestätigen.

`newer_shade_slots()` kann die jüngste Saison bevorzugen, wenn die Messungen innerhalb der jüngeren und älteren Gruppe jeweils übereinstimmen und sich die Gruppen über längere Zeit unterscheiden. Je Fünfminutenabschnitt braucht der Vergleich mindestens vier jüngere sonnige Tage im Umkreis von sieben Kalendertagen, verteilt auf beide Seiten des Zieldatums. Für jeden Tag sind mindestens drei PV-Minuten mit fein aufgelöster Strahlungsmessung nötig. Hinzu kommen vier ältere, unabhängig belegte Sonnentage. Für diese können auch gröbere Strahlungsdaten genügen. Mindestens 75 % jeder Gruppe müssen zum jeweiligen Median passen. Die Abweichung muss vier Abschnitte in Folge in dieselbe Richtung gehen, 18 % des höheren Medians und das Doppelte der Rauschschwelle überschreiten und mit einer Änderung des Verhältnisses von Messleistung zu erwarteter Leistung um mindestens 0,15 einhergehen. In der verschatteten Gruppe muss das Verhältnis unter 0,78 liegen. Dezember- und Januarmessungen können zur selben Saison gehören. Greift diese Prüfung nicht, können zwei übereinstimmende jüngere Saisons einen älteren Verlauf weiterhin überwiegen. Wattmorgen 1.2.0 aktualisiert das gespeicherte Profil von V11 auf V12. Beim Start prüft der Dienst sowohl die Profilversion als auch die Kennung des Rechenstands, bevor er frühere Trainingsergebnisse übernimmt.

Danach prüft `reconcile_shape()` kurze Richtungswechsel in vollständig gemessenen Fünfminutenfenstern verschiedener Sonnentage innerhalb von 14 Kalendertagen. Wiederkehrende Formen bleiben erhalten. Bestätigte Schönwettermessungen werden anschließend eingearbeitet.

`GET /api/config` liefert `training_default_offer` für bestehende Anlagen mit anderer Trainingswetterquelle. `POST /api/training-default-recommendation` speichert die Annahme oder Ablehnung im Datenverzeichnis. Beim Übernehmen ändert Wattmorgen nur die Wetterquellen fürs Training und plant ein Neutraining.

### Geländehorizont

`POST /api/terrain-horizon` lädt den optionalen Horizont für die übergebenen Anlagenkoordinaten. PVGIS setzt null Grad im Süden an. In `terrain_horizon` stehen `source`, `latitude`, `longitude` und `points` als Paare aus Azimut im Uhrzeigersinn ab Norden und Höhenwinkel. Der Dienst liest die gespeicherte Horizontlinie aus der Konfiguration. Beim Veröffentlichen von Prognosen fragt er PVGIS dafür nicht ab. Anlagenordner und PV-Daten-Cache bleiben gleich. Profilname und Trainingssignatur berücksichtigen die Horizontpunkte. Beim Umschalten kann Wattmorgen passende vorhandene Profile weiterverwenden.

`power_curves()` wendet den Geländehorizont einmal auf die berechneten Direktanteile an. Unterhalb der Horizontlinie begrenzt es die aus Messungen gelernte Grundkurve auf den berechneten Diffus- und Reflexionsanteil. Der gelernte Direktlicht-Durchlass wirkt auf das verbleibende Direktlicht. Direktlichttraining und Kalibrierung der unverschatteten Leistung schließen durch Gelände verdeckte Messungen aus. Aktive manuelle Wattwerte können die Geländeberechnung korrigieren. Modellstände im Prüfarchiv enthalten den validierten Horizont. [PVGIS-Horizont-Endpunkt](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/using-pvgis-5/api-non-interactive-service_en#3-horizon-profile)

`publish_clear()` übergibt `clear_interval_minutes=15` an `prediction_curves()`. Die Eingabezeitpunkte liegen in der Intervallmitte. `crossing_minutes()` prüft die Sichtbarkeit zur Mitte jeder Minute. Enthält ein Intervall sowohl Minuten mit direkter Sonne als auch Minuten im Geländeschatten, mittelt `power_curves()` die berechnete Leistung sowie den gelernten und manuellen Anteil. Daraus berechnet `publish_clear()` die Anzeigewerte und Tageserträge. Die übrigen Schönwetterintervalle verwenden den Wert in der Intervallmitte. Wetterprognosen und manuelle Vorschauen verwenden Punktwerte.

### Berechnetes Startprofil und Anlagenänderungen

`settings.normalize()` verlangt `strings[].geometry` mit `kwp`, `azimuth` und `tilt` für alle Strings. `inverter` und `ac_limit_w` sind optional. Alte Konfigurationen ohne Moduldaten bleiben zum Ergänzen in der WebUI sichtbar. `physical_components()` projiziert die Modellstrahlung auf die Dachfläche, berechnet PVWatts-Leistung mit Faiman-Zelltemperatur und teilt die Leistung auf direkte und diffuse Anteile auf. Der diffuse Anteil enthält auch die Bodenreflexion. Die angezeigte Schönwetterkurve verwendet Monatmittel, interpoliert auf den Kalendertag am Standort. Die Wetterrechnung verwendet für die Übertragung der Schattenwirkung eine feste Referenz, damit die Prognose mit vollständigen Wetterdaten unabhängig von der Darstellung bleibt. Fehlende Prognosetemperaturen ersetzt das Klimamittel. Ein gemeinsamer Wechselrichter begrenzt die Summe der berechneten Strings.

`shade_profile.weather_power()` verwendet das gelernte oder manuell korrigierte Schönwetterprofil auch bei voller Messabdeckung. Im Vergleich zur simulierten klaren Dachfläche mindert ein Defizit zuerst den Direktanteil und danach den Diffusanteil. Die so bestimmten Faktoren wirken auf die entsprechenden ICON-Anteile. Ein Überschuss gegenüber der Simulation ist durch das Verhältnis der gesamten Einstrahlung und das Verhältnis der direkten Einstrahlung begrenzt. Der Pfad gilt für die ICON-Linie und alle Ensemblemitglieder.

Für Strings mit einer Messreihe speichert das Training `coverage_pct` je Kalendertag und Sonnenviertelstunde. `support_grid()` bewertet mindestens sechs gemessene Minuten je Viertelstunde und gewichtet benachbarte Tage. Die Vorschau und Ausgabe mischen mit demselben Gewicht gelernte und berechnete Leistung. Ohne passendes Messfenster bleibt das Startprofil aktiv. Reine Startanlagen benötigen keine Quelldatenbank und starten mit `influx: null` und `output_influx`. Ob genügend sonnige Messpunkte für das gelernte Profil vorliegen, entscheidet das Training.

`setup_server.reusable_profile()` übernimmt bei einer Erweiterung den gelernten Stand unveränderter Strings, wenn Standort, Zeitzone, Historienbeginn und Messverbindung übereinstimmen. Das geänderte Anlagenverzeichnis erhält nur die passenden gelernten Profile und wird neu trainiert. Die API schreibt einen übernommenen Stand vor der Konfiguration, damit der Prognosedienst die bestehenden Strings sofort laden kann.

### 5.2 Manuelle Korrektur und Wetter

`shade_overrides` speichert Wattwerte je String-ID, `MM-TT` und lokaler Uhrzeit. `shade_periods` speichert wiederkehrende Zeiträume im Format `MM-TT` mit zwei bis 24 zugehörigen Wattankern an beiden Randtagen. Bei neu bearbeiteten Beobachtungen kommt `date` im Format `JJJJ-MM-TT` hinzu. `manual_shade.py` ordnet das damalige Wetter zu und bereinigt beide Randtage vor der Interpolation in `period_points()`. `apply_overrides()` wendet manuelle Korrekturen einmal beim Berechnen der Kurve an. Ein bearbeiteter oder gelöschter Punkt bleibt dadurch nicht zusätzlich im Profilraster. Gewichtung 3:1 und Auslaufen zu Nachbartagen sind mit `apply_clear_reports()` geteilt. V12 speichert die unabhängigen Stützminuten als Bitmaske und `manual_shade_signature`. Ein altes Format oder eine veränderte Signatur plant das Training für gemessene Strings ein. Schönwettermeldungen werden aus der gespeicherten Warteschlange erneut berücksichtigt. Der Prognosedienst übernimmt das Ergebnis im laufenden Container.

Der Dienst liest die gewählte Modellfolge aus `weather_models`. `weather_from_snapshot()` übernimmt nur Intervalle mit sämtlichen PV-Wetterfeldern. Wetterlinie und Kurve mit Livekorrektur verwenden je Zeitpunkt das erste verfügbare Modell. `on_weather_grid()` übernimmt abgedeckte Viertelstunden und interpoliert zwischen benachbarten Werten desselben Modells. `apply_live_power()` passt die Kurve mit Livekorrektur anhand aktueller PV-Messungen an. Bis Minute 60 fällt deren Einfluss auf null.

#### Wettermodell ergänzen

1. Lege im Verzeichnis `app/weather_models/` ein Anbietermodul an und exportiere `MODELS` mit einem `WeatherModel` je Modell. Registriere das Modul in `weather_models/__init__.py`. Die stabile ID `key` wird in der Konfiguration gespeichert. Der API-Modellname geht in die Prognosedaten ein.
2. Gib Endpunkt, Modell-ID, Raster, Laufintervall und Reichweite an. Für eine andere API kannst du `fetch(params, timeout)` bereitstellen. Laufzeit und Standortcheck erwarten dieselbe Open-Meteo-kompatible Antwort mit UTC-Zeitstempeln in Unix-Sekunden, Strahlung in W/m² und Wind in m/s. Die Wetterstrahlung bezieht sich auf das Intervall vor dem Zeitstempel. `OutsideModelGrid` meldet dem Standortcheck den bestätigten Fall außerhalb des Gitters. Tooltip und Einzelmodellauswahl lesen die Modellmetadaten.
3. Für Ensembledaten gib den Modellnamen der Open-Meteo-Ensemble-API in `EnsembleSource` an. Ein eigener Leser erhält Wetterpunkt, aktive Wetterdaten, UTC-Zeitgrenzen und Perzentil. Er liefert eine Liste gleich indizierter Viertelstundenreihen mit `ghi`, `dni`, `dhi`, `temp` und `wind`, dazu die archivierte Rohantwort und den Modellstart. Die Indizes markieren den Intervallanfang. Bei fest veröffentlichten Perzentilen liefert er genau die Reihenfolge untere Grenze, Median, obere Grenze und gibt `fixed_percentile` an. Die Temperatur und der Wind sind in °C und m/s.
4. Ergänze bei Bedarf `COUNTRY_PRESETS` mit der Modellfolge, der deutschen und englischen Bezeichnung sowie einem Polygon in `country-borders.json`. Die vorhandenen Grenzen stammen aus [Natural Earth über geo-countries](https://github.com/datasets/geo-countries/tree/72f7d8069cbeef76757b3a49a1c38f8a7b5b5fd0). Die WebUI schlägt das Länderprofil anhand der Anlagenkoordinaten vor. Teste vollständige Daten, Abdeckung am Modellrand und den Übergang zum nächsten Modell.

Intern verwenden Zeitreihen UTC. Tagesgrenzen und Korrekturzeitpunkte liegen in der Anlagenzeitzone. Leistung wird intern in W geführt, Tagesenergie in kWh. Prüfe bei Änderungen der Zeitrechnung die Sommerzeit mit 23 und 25 Stunden sowie den 29. Februar. Eine fehlende Messung bleibt eine Lücke, solange es keine fachliche Grundlage für 0 W gibt.

DWD MOSMIX-L verwendet das mitgelieferte [DWD-Stationsverzeichnis](app/weather_models/mosmix-stations.json.license). Übernimm zur Aktualisierung ID, Namen und Koordinaten der Zeilen, deren `Rad1h`-Kennung aus `+` und `o` besteht. Rechne Winkelminuten in Dezimalgrad um und erhalte die Quellenangabe. Zur Laufzeit lädt Wattmorgen die aktuellen KMZ-Vorhersagen der infrage kommenden Stationen.

`weather_models.normalize_chain()` prüft die eigene Kette. `weather_choices()` erhält die Reihenfolge der drei Felder und ruft gleiche Modelle nur einmal ab. `data_sources.model_run()` lädt iLMeteo-GRIB-Dateien im Hintergrund. Zugangsdaten kostenpflichtiger Anbieter werden getrennt übergeben. Weder `CFG` noch das Archiv oder die Konfigurationsantwort enthalten den API-Schlüssel. Die Tests prüfen, dass ein Teillauf zukünftige Punkte übernimmt und das Ensemble zum gewählten Modell gehört.

`weather_benchmark.py` speichert in `/state/sites/<site-id>/weather-benchmark.sqlite3` die vor dem Intervall verfügbare Prognose und den gemessenen Viertelstundenmittelwert. Ein neuer Lauf kann nur künftige Intervalle ersetzen. Die Rohwerte laufen nach einem Jahr ab. `ranking_days` und `ranking_daily_forecasts` halten gemeinsame Tagesauswertungen für längere Vergleiche vor. `refresh_rankings()` veröffentlicht Kalenderzeiträume und den Gesamtzeitraum als `weather_benchmark_ranking`. Das Datum stammt aus `ranking_anchor` auf den Tageszeilen. `window_start_s` und `window_end_s` bestimmen den dazugehörigen Zeitraum.

`benchmark_ranking.py` liest das Tagesarchiv und berechnet die gemeinsamen Kennzahlen für Grafana und die WebUI. `GET /api/weather-benchmark-ranking` liest das Archiv des gespeicherten Standorts und liefert die ersten fünf Zeilen der Rangliste über den gesamten Zeitraum. Die Anfrage ändert das Archiv nicht und löst keinen Wetterabruf aus. Im Wartezustand gibt sie den frühestmöglichen Termin in der Anlagenzeitzone an, sofern genügend Prognosen und Messwerte vorliegen. Der Reiter **PV-Prognose** lädt die Rangliste getrennt vom Diagramm, das den gewählten Tag und die gewählte Dachfläche abfragt. Der Query-Parameter `ranking` akzeptiert `overall`, `yield` und `events`. `ranking_event_patterns` speichert die Ereignisse abgeschlossener Tage je Modell. `ranking_event_days` hält fest, welche Tage nachberechnet wurden. Für die Ereigniswertung zählen gemeinsame Tage der bewerteten Modelle. Dieselben Funktionen berechnen die Ränge für beide Oberflächen. Ändert sich die Zeittoleranz, werden die gespeicherten Ereignisse neu gewertet.

`outputs.add_benchmark_ranking()` erstellt Datumsauswahl, Übersicht und Rangliste. Die Grafana-Zeitauswahl steuert die Prognosediagramme. Der Vergleich nutzt den Stichtag und die gewählte Zeitraumart, einschließlich der mitwandernden Auswahl **Gestern** (`ranking_window=-1`). Diese Messreihe verwendet einen festen Zeitstempel. Dadurch überschreibt eine neue Auswertung dieselbe Zeile auch dann, wenn der Kalenderzeitraum vor der Aufbewahrungsgrenze der Ausgabe beginnt. Die sichtbaren Datumsgrenzen stehen in `window_start_s` und `window_end_s`. `weather_benchmark_overview` und `weather_benchmark` bleiben für bestehende Dashboards verfügbar.

## 6. InfluxDB und Grafana

`output_config.SERIES` definiert die Messreihen für das Ausgabemapping. Die bestehenden Standardreihen werden zuerst geschrieben. Die benutzerdefinierte Ausgabe ist ein zusätzlicher Schreibpfad mit eigener Aufbewahrung, optional eigenem Server und eigenen Namen für Messreihen, Felder und Tags. `influx` benennt die Messquelle, `output_influx` die optionale separate Prognoseverbindung und `export.influx` die optionale Exportverbindung. `data_sources.actual()` liest immer aus der Quelle, Referenz- und Fehlerabfragen lesen aus dem Prognoseziel. Für InfluxDB 2.x bleiben die Datenabfragen und Schreibvorgänge am 1.x-Kompatibilitätsendpunkt. Der native 2.x-API-Zugriff richtet Organisationszuordnung, Buckets und DBRP ein.

Bestehende Standardnamen, Einheiten, Influx-Feldtypen und Tags sind eine Schnittstelle für Grafana und andere Auswertungen. Die Kurven `clear_power`, `weather_forecast` und `weather_forecast_live` schreiben zusätzlich `calculated_pct`, `learned_pct` und `manual_pct` als Prozentwerte. Die Anteile beschreiben das Schönwetterprofil, auf dem die jeweilige Prognose beruht. Bei der Änderung einer Messreihe prüfe den Erzeuger in `service.py`, die Registrierung in `SERIES`, das Mapping in `outputs.py`, das exportierte Dashboard und das Admin-Handbuch gemeinsam. Neue Maßeinheiten müssen in der Schreibkonvertierung und den Grafana-Feldeinstellungen übereinstimmen.

Die Punktzeit ist die Zielzeit. `issued_s` ist die Ausgabezeit in Unixsekunden. `weather_forecast_live` und `weather_forecast_daily` enthalten die laufend aktualisierte Prognose. `weather_forecast_live_runs` und `weather_forecast_day_ahead` halten frühere Ausgaben fest. `clear_power` und `clear_daily` verwenden das Schattenprofil. `weather_forecast` gibt die eingestellte Modellfolge vor der Livekorrektur aus. Das Feld `weather_model` identifiziert die Quelle je Punkt. Der bestehende Speichertag lautet `model=weather`.

`forecast_band.refresh()` prüft alle zehn Minuten die Ensemblequellen in der gewählten Modellfolge. Für RUC liest `ruc_ensemble.py` den nächstgelegenen Gitterpunkt mit ecCodes aus den nativen DWD-GRIB2-Dateien. Der Dienst zieht für alle 20 Mitglieder aufeinanderfolgende kumulierte Werte von `ASWDIR_S` und `ASWDIFD_S` voneinander ab. Er lädt die dafür benötigten Stunden bei Tageslicht und hält die Punktwerte je Modelllauf im Arbeitsspeicher. Als frühesten Abrufzeitpunkt setzt er Modellstart plus 50 Minuten an. Temperatur und Wind kommen aus der deterministischen RUC-Serie. Stunden bleiben verwendbar, wenn mindestens 80 % der erwarteten Mitglieder vollständig sind. Jeder Punkt enthält die verwendete Mitgliederzahl. D2, EU und Global kommen aus der Open-Meteo Ensemble API.

CH1 und CH2 kommen ebenfalls aus der Open-Meteo Ensemble API. Für C-LAEF gibt die GeoSphere-Punkt-API die Globalstrahlung als P10, P50 und P90 aus 17 Läufen aus. Mit dem Erbs-Modell und dem Sonnenzenitwinkel zur Mitte der Viertelstunde teilt Wattmorgen jeden Globalstrahlungswert in direkte und diffuse Strahlung auf. Anschließend rechnet es die drei Szenarien mit Temperatur und Wind aus dem Kontrolllauf auf die Modulebene um. Die Strahlungswerte sind Mittel der vorangehenden Stunde. Bei anderen Perzentilen wird die C-LAEF-Spanne übersprungen.

Alle Mitglieder verwenden denselben Anlagen- und Schattenstand. Die Gesamtanlage wird je Mitglied summiert, bevor NumPy die Quantile berechnet. `forecast_band.points()` verwendet die zum jeweiligen Wetterpunkt passende Ensemblequelle. Es addiert die Wechselrichterkorrektur zu beiden Grenzen und begrenzt die Ergebnisse auf mindestens null. Modell, Raster und Mitgliederzahl gehen in `weather_forecast_bounds` ein. `ensemble_issued_s` enthält für RUC und C-LAEF den Modellstart, für die übrigen Modelle die Abrufzeit. `service.py` berechnet Soll-Ist-Paare nur bei einer Sonnenhöhe über 5°. Das Dashboard schließt Intervalle ohne verwertbare Paare und Messwerte von null aus.

`forecast_band.mean_points()` verwendet je Zeitstempel den ersten verfügbaren Mittelwert aus der eingestellten Kette. Der Mittelwert entsteht aus den Leistungen der Einzelmitglieder im Ausgaberaster. Nur künftige Punkte werden nach `ensemble_mean` geschrieben. Fehlen Mitglieder, verwendet die Reihe den Hauptlauf des Modells. `ensemble_mean_live` verwendet dieselbe Wechselrichterkorrektur wie die Wetterprognose mit Livekorrektur. `daily_curve_points()` verbindet vergangene InfluxDB-Punkte mit neuen Prognosepunkten und summiert jede Kurve im eingestellten Raster über den Kalendertag der Anlage. Bei fehlender Abdeckung im Tageslicht blendet `complete=0` einen gegebenenfalls noch gespeicherten alten Summenwert aus. `weather_forecast_daily` liefert weiterhin den wetterbasierten Tageswert für bestehende Anbindungen.

`outputs.grafana_dashboard()` erzeugt InfluxQL-Abfragen für Standard- oder Exportmessreihen. Beim Import wird die Variable `DS_PV` an die passende Datenquelle gebunden. Die Variable `scope` wählt String oder Gesamtanlage. `GRAFANA_RANGES` definiert gemeinsame Zeitraumvorgaben im exportierten `timepicker.quick_ranges`. Die Schnellbereiche Heute, Morgen und Übermorgen runden Start und Ende mit `now/d`, `now+1d/d` beziehungsweise `now+2d/d` auf die Grenzen des lokalen Kalendertags. 1 Tag zeigt die letzten 24 Stunden. `GRAFANA_DEFAULT_RANGE` setzt den Standard auf gestern bis morgen. 7 Tage umfasst zwei zurückliegende und vier kommende Tage. Die Monatsvorschau beginnt heute und endet bei `now+1M-1d/d`.

Das Tagesertragspanel liest bis zu elf InfluxQL-Tabellen mit eindeutigen Feldaliasen. `joinByField` verbindet sie über `Time` im Modus `outer` für Zeitreihen. So erhält jeder Zeitstempel mit mindestens einem Wert genau eine Zeile. `organize` ordnet die Spalten und benennt die Zeitspalte als Datum. Prüfe bei Änderungen eine Mischung aus vergangenen und kommenden Tagen, einen einzelnen Zukunftstag und Tage mit lückenhaften Messreihen.

Die Fehlerkurve berechnet je Anzeigefenster `100 × (Mittelwert der Prognose − Mittelwert der Messung) / Mittelwert der Messung` aus den Soll-Ist-Paaren mit 15 Minuten Vorlauf. Die Abfrage verwendet das konfigurierte Feldmapping und Messwerte über null. Wetterprognose und Grenzen werden mit `first()` im konfigurierten Wetterraster gelesen. Dadurch mischt die Anzeige bei einem früher feineren Ausgaberaster keine alten Zwischenpunkte ein.

Der Dienst bringt die PV-Leistung jedes Mitglieds vor der Perzentilberechnung auf das Wetter-Ausgaberaster. Die Grafana-Reihe **Wetterprognose** liest die direkten Modellgrenzen unter `model=weather`. Die Wetterprognose ohne Livekorrektur gibt die Zeitpunkte, Strings und Modellabdeckung für diese Grenzen vor. Änderungen an Wechselrichter-Livewerten wirken nur auf die kombinierten Grenzen unter `model=weather_live`. Ein Abruf kann abgedeckte künftige Punkte ändern. `publish_weather_changes()` erhält die Ausgabezeit unveränderter Punkte der Anbieterantwort. Grafana filtert mit `ensemble_members > 0`, damit bei fehlendem passendem Ensemble keine älteren Grenzen für den Punkt erscheinen.

**Prognosekennzahlen.** `service.publish_overview()` liest die gespeicherten Leistungskurven einschließlich vergangener Intervalle des heutigen Tags. Die Berechnung verwendet je Kurve das Ausgaberaster und die Anlagenzeitzone. `output_config.OVERVIEW_FIELDS` definiert die Felder und Einheiten für InfluxDB, MQTT und Grafana. Der Grafana-Export verwendet die Variable `curve` für die Kennzahlen und die kompakte Ertragstabelle.

**MQTT.** `mqtt_output.MqttOutput` übernimmt Standardpunkte nach dem InfluxDB-Schreibvorgang. Der Publisher sendet in jedem eingestellten Intervall alle ausgewählten Topic-Familien. `GET /api/mqtt-topics` liefert den vollständigen Topic-Katalog mit Hilfetexten. `GET /api/config` enthält den kürzeren Katalog, damit sich die Antwort weiterhin zur Validierung einreichen lässt. Bei abgewählten Topics löscht der Publisher die gespeicherten Werte, sobald der Broker sie zurückliefert. `POST /api/mqtt-test` prüft den Broker mit den Formulardaten und speichert keine Einstellungen. Einstellungen für MQTT und zukünftiges Wetter gehören nicht zur Trainingssignatur. [Format und Topics](ADMIN_de.md#mqtt-ausgabe)

`mqtt_topics.py` definiert die Topic-Schlüssel, beide Reiter und die zweisprachigen Hilfetexte je Gruppe und Topic. `DEFAULT_TOPIC_KEYS` bestimmt die anfängliche Auswahl, die Vorlagen und den Rücksetzbutton. `disabled_topics` erhält ausdrücklich gespeicherte Auswahlen. `enabled_live_topics` wählt Topics mit WR-Livekorrektur aus und ist auch bei bestehenden Konfigurationen standardmäßig leer. Der Publisher verwendet dieselbe Auswahl beim Laden aus InfluxDB und für neue Punkte.

`mqtt_templates.py` wendet die Auswahlregel des MQTT-Publishers auf den Topic-Katalog und die gewählten Dachflächen an. Es erzeugt Abonnements, Sensoren oder Items und Diagramme für gewählte Tagesreihen. Die ZIP enthält die Importanleitung aus dem Admin-Handbuch unter `/docs/`. Der Datumsspeicher für Home Assistant verwendet den Block `mqtt-example: series`. Lass seine Markierung beim Ändern stehen. `mqtt_data()` übernimmt ein gespeichertes Kennwort nur bei gleichem Broker und Benutzer. Die Zugangsdaten stehen in `broker.things` für openHAB oder in `broker-settings.json` für die MQTT-Integration von Home Assistant. `data-admin` verweist auf das Handbuch in der gewählten Sprache.

`outputs.grafana_package()` verwendet das von `setup_server.destination()` ausgewählte gespeicherte Ausgabeziel. URL, Organisation und Datenbank bestimmen die UID der Datenquelle. Die zur InfluxDB-Version passenden Zugangsdaten stehen in `secureJsonData`. Das Dashboard referenziert die UID. Die ZIP-Downloads verwenden die POST-Endpunkte mit Origin-Prüfung und `Cache-Control: no-store`. Die Konfigurationsantwort und der reine Dashboard-Export lassen Zugangsdaten aus.

## 7. WebUI und HTTP-Schnittstelle

Bei aktivierter HTTP-Basic-Authentifizierung verlangen alle Routen den konfigurierten Benutzer und das Kennwort. Standardmäßig heißt der Benutzer `admin`. POST-Anfragen verwenden JSON. Der Server prüft dabei den mitgesendeten Origin und blockiert Browseranfragen von fremden Sites. Die Konfigurationsantwort gibt an, ob ein Kennwort oder Token hinterlegt ist. Ein leeres Feld behält den vorhandenen Wert, wenn Version, URL und Benutzer beziehungsweise Organisation übereinstimmen.

| Route | Aufgabe |
| --- | --- |
| `GET /` | Einrichtungsseite |
| `GET /assets/wattmorgen-banner.png` und `GET /assets/wattmorgen-icon.png` | Banner und Favicon aus `docs/assets/` |
| `GET /api/config` | Gespeicherte Einstellungen ohne InfluxDB-Kennwörter |
| `GET /api/status` | Anwendungsversion, Prognose- und Trainingsstatus, offene manuelle Anforderung und ausstehende Tagesprüfungen in `queue` |
| `GET /api/schema` | Auswählbare Messreihen und Felder |
| `POST /api/options` | Datenbanken, Messreihen, Felder, Tags oder Aufbewahrung abrufen |
| `POST /api/weather-check` | `grid` und `model` prüfen. Gibt den Status je Modell und bei Bedarf einen überprüften Vorschlag in 8 oder 24 km Entfernung zurück. |
| `GET /api/weather-models` | Modellmetadaten, Länderprofile und Grenzen für Auswahl, Empfehlung und Tooltips |
| `POST /api/mqtt-template` | ZIP-Datei für `platform`, `language`, `prefix` und `scopes` mit der Topic- und Dachflächenauswahl der MQTT-Einstellungen. Der Aufruf übernimmt außerdem Broker-Adresse, Anlagenzeitzone, Horizonte und optional das Discovery-Präfix. |
| `POST /api/check` | Historische Leistungsmesswerte und optionale Stationsabdeckung prüfen |
| `POST /api/stations` | Nahe Stationen von DWD, GeoSphere Austria, MeteoSchweiz und aus hinterlegten CSV-Dateien suchen |
| `POST /api/station-check` | Messfelder, Raster und Überlappung mit Tagen mit PV-Messungen prüfen |
| `POST /api/config` | Einstellungen prüfen. Ohne Änderung lautet die Antwort `changed: false`. Bei Änderungen kommen `changed: true` und `training` mit `queued`, `reused` oder `calculated` zurück. |
| `POST /api/preview` | Vorschau für Line Protocol, Beispielabfragen und Grafana-JSON erzeugen |
| `POST /api/grafana-package` | ZIP mit Dashboard und vorausgefüllter Datenquelle für das gespeicherte InfluxDB-Ausgabeziel |
| `POST /api/output-test` | Ziel und Feldtypen prüfen und einen Punkt in `pv_output_test` schreiben |
| `POST /api/shade-preview` | Profil mit gespeicherten oder als Entwurf mitgeschickten Korrekturen anzeigen. `observed: true` fordert zusätzlich PV-Messwerte bis zum bestätigten Zeitpunkt an. |
| `POST /api/clear-report-preview` | Lokale Auswirkung für `day` mit `today` oder `yesterday` schätzen. `cancel` mit der Vorschau-ID verwirft den Entwurf. |
| `POST /api/clear-report-curve` | Aktuelle, geschätzte und gemessene Leistung für einen anderen `scope` derselben Vorschau `id` abrufen. |
| `POST /api/clear-report` | Geprüfte Vorschau mit `id`, `scope` und `confirmed: true` melden oder mit `remove: YYYY-MM-DD` zurücknehmen. |
| `POST /api/shade` | Korrekturpunkte für den ausgewählten String und Tag speichern |
| `GET /api/forecast-preview?scope=gesamt&day=0` | Schönwetterprofil, Wetterkurve und Ensemblegrenzen ohne Livekorrektur aus der gespeicherten Standardausgabe lesen. Der Tag richtet sich nach der Anlagenzeitzone. `day` kann 0, 1 oder 2 sein. |
| `POST /api/retrain-shade` | Manuelles Neutraining aus dem Reiter Schattentraining anfordern. Bei bereits offenem Auftrag liefert der Endpoint denselben Annahmestatus. |

Die Schönwettervorschau liest die PV-Eingangsdaten eines lokalen Tages und verwendet dieselbe Gewichtung von 3:1 wie das Training. Die vorgeschlagene Änderung fließt durch die bestehende Schönwetterberechnung für direktes und diffuses Licht. Das Training wendet die Meldung auf das regulär gelernte Jahresprofil an und lässt ihren Einfluss bis zur nächsten unabhängigen Messung oder spätestens nach sieben Kalendertagen auslaufen. Entwürfe liegen bis zu 30 Minuten im Speicher. Bei der Bestätigung prüft der Server den zuvor angezeigten String, die Trainingsgrundlage und das aktive Profil. Gespeicherte Meldungen verwenden dieselbe Trainingswarteschlange wie bisher.

Die Schattenendpunkte nehmen `scope` und `date` im Format `JJJJ-MM-TT` entgegen. `points` enthält Objekte mit `time` und `w`. Eine leere Punktliste beim Speichern löscht die Korrektur dieses Tages. Die Antwort enthält `points` und `curve` mit Zeilen der Form `[Uhrzeit, gelernt_W, korrigiert_W]`.

Der Reiter **Debug** liest `GET /api/debug-log` mit optionalem Cursor `before` und Filter `level`. `POST /api/debug-log` speichert seine Einstellungen. Beide Downloads nutzen `GET /api/debug-log/download`, der anonymisierte zusätzlich `anonymous=1`. WebUI und Prognosedienst schreiben nach `/state/debug-log.sqlite3`. `log_operation()` protokolliert Start, Abschluss und Fehler neuer Hintergrundaufgaben.

## 8. Datenquellen und Prüfarchiv

IFS HRES verwendet das europäische IFS-Ensemble, wo es verfügbar ist. Das globale IFS-Ensemble kann die übrigen Intervalle abdecken. Die separaten Ensembles für AROME und ARPEGE setzen ein Météo-France-Konto voraus. Die aktuelle Anbindung verwendet für beide Modelle den Hauptlauf. [AROME-Ensemble](https://www.data.gouv.fr/dataservices/api-modele-arome-prevision-densemble) · [ARPEGE-Ensemble](https://www.data.gouv.fr/dataservices/api-modele-arpege-prevision-densemble)

`audit_privacy.py` übernimmt für Modellstände nur freigegebene Anlagendaten. Beim Start bereinigt der Container die lokalen Archive. Er erhält die Schlüssel der Modellstände und aktualisiert die Prüfsummen. Bereits heruntergeladene Dateien werden von der Migration nicht erfasst.

`weather_schedule.py` steuert den Abruf anhand der Veröffentlichungsfenster und Laufmetadaten. Prognose und Standortvergleich teilen Hauptläufe je Modell und Wetterpunkt. Ensembles folgen eigenen Zeitplänen. `weather_models.kachelmann.fetch()` reserviert in `/state/paid-weather-quota.sqlite3` je Wetterpunkt, Raster und UTC-Fenster einen kostenpflichtigen Abruf. In derselben Datenbank speichert es die letzte brauchbare Antwort je Raster. Standortprüfung und Prognosedienst teilen sich Kontingent und Zwischenspeicher auch über Prozessgrenzen hinweg. Für das Stundenraster bleibt Kontingent reserviert. Verspätete oder fehlgeschlagene gröbere Abrufe lassen den Stundenplan weiterlaufen.

| Quelle | Verwendung |
| --- | --- |
| InfluxDB der Anlage | Historische und aktuelle PV-Leistung sowie optionale AC-Leistung für die Qualitätsprüfung |
| Open-Meteo `/v1/dwd-icon` | Live-Modelldaten für die Wetterprognose |
| Open-Meteo `/v1/ensemble` | Einstrahlung und Bewölkung der Ensemblemitglieder, mit Rohantwort unter `weather_ensemble` im Prüfarchiv |
| DWD Open Data `/weather/nwp/v1/m/icon-d2-ruc-eps/` | Direkte und diffuse Strahlung aller 20 RUC-Mitglieder. Punktwerte, Gitterkennung und Modellstart werden unter `weather_ensemble` archiviert. |
| Open-Meteo `/v1/archive` | Wetterhistorie für das Training |
| EUMETSAT WMS, Open-Meteo Satellitenarchiv, Bright Sky | Beobachtungs- und Statusdaten im Prüfarchiv |

Die Prognose verwendet die veröffentlichten Daten der Wettermodelle. Der Abgleich mit den letzten Wechselrichtermessungen wird für die erste Stunde der jeweils aktuellen Prognose neu berechnet. Stations- und Satellitenbeobachtungen werden für die Auswertung gespeichert.

Im SQLite-Archiv enthält `snapshots` komprimierte Eingaben und Ergebnisse samt Zeitgrenzen und Prüfsumme. Archivierte Prognosen verweisen auf Wetterabruf und Modellstand. Der Modellstand enthält Schattenprofil, manuelle Schattenkorrekturen und den Code der beteiligten Module. Neue Wetterläufe speichern Rohdaten und daraus berechnete PV-Leistung. Ältere Archivdatensätze können zusätzlich die damalige kalibrierte Leistung enthalten. Ergänze in `model_checkpoint()` die Dateiliste, wenn ein neues Modul direkt an der Berechnung beteiligt ist. `audit_status` zeigt letzten Versuch, Erfolg und Fehler je Quelle.

Fixturen und Logauszüge für öffentliche Beiträge müssen installationsneutral sein. `PV_LOCAL_AUDIT` ist der optionale Einstiegspunkt für installationsspezifische Archive. Die portable Ausgabe besteht aus dem Projekt und der Beispielkonfiguration. Private Archive, Zugangsdaten und solche Erweiterungen bleiben in der jeweiligen Installation.

Zum Prüfen im laufenden Container verwende den tatsächlichen Anlagenpfad unter `/state/sites`. `--date` bezieht sich auf das lokale **Abrufdatum**.

```sh
docker compose -p pv-prognose-dev exec -e PV_STATE=/state/sites/ANLAGENKENNUNG pv-prognose python -m forecast_audit
docker compose -p pv-prognose-dev exec -e PV_STATE=/state/sites/ANLAGENKENNUNG pv-prognose python -m forecast_audit --verify
```

## 9. Änderungen prüfen und veröffentlichen

1. Baue das Image aus dem Projektverzeichnis. Die öffentlichen Dateien beschreiben denselben Stand wie das gebaute Image.
2. Prüfe beim Start mit leerem Volume Anmeldung, Quellenauswahl, Speichern und den Wechsel vom Ersttraining zur ersten Ausgabe. Für Änderungen an Konfiguration oder Modell prüfe zusätzlich ein vorhandenes Volume und den erwarteten Umgang mit dem dortigen Profil.
3. Vergleiche bei Änderungen am Training eine sonnige Referenz mit stabilem Schatten und einen gemeinsamen Wolkeneinbruch. Prüfe bei der Interpolation zusätzlich isolierte Spitzen, wiederkehrende kurze Schatten und schwach belegte Wintertage. Prüfe manuelle Korrektur mit Hinzufügen, Löschen, Tooltip, Tastaturnavigation und Wiederholung im Folgejahr.
4. Prüfe bei Ausgabeänderungen Zeit, Feldtyp, Einheit und Aufbewahrung in der Zieldatenbank. Kontrolliere Standardausgabe, benutzerdefiniertes Mapping und bei Verbindungsänderungen beide Mischrichtungen mit InfluxDB 1.x und 2.x. Importiere bei Grafana-Änderungen das erzeugte JSON und wechsle zwischen Gesamtanlage und String. Prüfe die eingestellte Modellfolge, Modellübergänge in Wetterlinie und Grenzen, Aktualisierungen für Teilzeiträume und Punkte ohne passendes Ensemble.
5. Halte die englischen und deutschen Fassungen von **README**, **ADMIN** und **DEVELOPMENT** im selben Änderungssatz aktuell. Die README führt durch Installation und Ersteinrichtung. Das Admin-Handbuch erklärt Bedienung, Einstellungen und Ausgaben. Der Development Guide folgt Modulgrenzen, API, Datenformaten und Prüfschritten. Passe `config.example.json` oder `.env.example` an, wenn sich die zugehörigen Angaben ändern.
6. Prüfe ein Quellarchiv auf die erwarteten Dateien. Es enthält die drei Handbücher, Agentenanweisungen, Lizenzen, Plattform-Builds, Unraid-Vorlage, Beispielkonfiguration, Tests und Programmcode. Füge bei neuen Quelldateien den AGPL-Hinweis am Anfang hinzu. Die Herkunft der Ländergrenzen steht in `country-borders.json.license`.

Die synthetischen Regressionstests laufen mit der Beispielanlage und benötigen keine InfluxDB.

```sh
docker build -t pv-prognose-dev .
docker run --rm --entrypoint python -e PYTHONPATH=/app -e PV_CONFIG=/project/config.example.json -v "$PWD:/project:ro" pv-prognose-dev -m unittest discover -s /project/tests
```

Die optionalen Netzwerktests in `tests/test_audit_network.py` brauchen zwei kurzlebige InfluxDB-1.x-Instanzen unter `audit-primary:8086` und `audit-extra:8086` sowie Mosquitto unter `audit-mqtt:1883`. Verwende dafür ein privates Docker-Netz ohne Authentifizierung bei den Testdiensten. Ergänze den Testbefehl um `--network <Testnetz>` und `-e WM_AUDIT_NETWORK=1`. Die Tests erstellen und leeren Testdatenbanken und gespeicherte MQTT-Topics.

### Plattform-Images veröffentlichen

Setze die Release-Version vor dem Build in [app/version.py](app/version.py). Aktualisiere die versionierten Tags mit `python scripts/release_manifest.py --write`. Vor dem Veröffentlichen vergleicht der Release-Schritt die Digests der rollierenden und der versionierten Tags und erzeugt das Manifest mit Digest-Referenzen. Der Server zeigt sie in der WebUI und unter `/api/status` an.

Prüfe für jede Plattform den Containerstart, die UID/GID-Zuordnung und die GRIB2-Verarbeitung. Baue aus dem Release-Commit. Veröffentliche nach den Prüfungen die versionierten Tags, setze die zugehörigen Update-Tags auf dieselben Images und erstelle `latest` aus den festen Tags.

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

Das Standard-Dockerfile bleibt für lokale Builds auf AMD64 und ARM64 nutzbar. Änderungen an diesen beiden Varianten müssen auch dort einfließen. ARMv7 nutzt die dafür vorgesehene Datei.

Die Images prüfen ihre Prognosebereitschaft lokal über `/healthz`. Bei gespeicherter Anlage braucht der Dienst einen aktuellen Heartbeat und veröffentlichte Wetterabdeckung. `/api/status` zeigt `forecast.ready`.

Der Zusatzexport speichert zu sendende Punkte in `/state/influx-export.sqlite3`. Der Prognosedienst versucht den Versand getrennt von der Standardausgabe alle 15 Sekunden. Erst eine bestätigte Übertragung löscht die gesendete Revision. Der MQTT-Start liest nur ausgewählte Reihen in begrenzten Zeitabschnitten. Die Prozessaufsicht hält alte MQTT-Verbindungen in einer geschützten Datei vor, bis der Broker die Bereinigung bestätigt.

## 10. Fehlersuche

| Symptom | Erste Prüfung |
| --- | --- |
| WebUI antwortet, Prognose fehlt | `/api/status`, Containerlog und `issued_s` in InfluxDB prüfen. Nach einem Update fehlende Moduldaten je String ergänzen. Startprofil-Vorschau und Zielverbindung prüfen. |
| Kein passendes sonniges Fenster | Trainingsbeginn, Einheit, Feldzuordnung und Abtastung prüfen. `training-progress.json` und das Log zeigen den Fortschritt beziehungsweise den konkreten Trainingsfehler. |
| Profil wurde nach einer Änderung neu gelernt | Anlagenkennung vor und nach der Änderung, vorhandenen Profilordner und `PROFILE_VERSION` vergleichen. |
| Wetterkurve endet früh | Wettermodell, Abrufstatus und `weather_model` in den letzten Punkten prüfen. Der konfigurierte Horizont ist die Obergrenze. |
| Nach einer Verkürzung sind im Diagramm noch spätere Punkte sichtbar | Zielzeit und `issued_s` vergleichen. Die Aufbewahrungsregel bestimmt, wie lange bereits gespeicherte Zukunftspunkte verfügbar bleiben. |
| Tagesprognose fehlt, Leistungskurve ist vorhanden | `daily_energy()` benötigt vollständige Intervalle für den betreffenden Tag. Prüfe Wetterabdeckung und lokale Tagesgrenze. |
| InfluxDB 2.x meldet keine Datenbanken | Token und Standard-DBRP-Zuordnung des Quell-Buckets prüfen. |
| Standardwerte kommen an, Export bleibt leer | Schreibtest, Zieldatenbank, Aufbewahrungsregel, Feldtypen und ausgewählte Messreihe vergleichen. Das Log meldet fehlgeschlagene Export-Schreibvorgänge. |
| Korrektur sichtbar, Diagramm wirkt geglättet | Die Vorschau zeigt Minutenwerte. Prüfe in InfluxDB das eingestellte Ausgaberaster, den String und die Anlagenzeitzone. |
