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
| Oberfläche | [setup.html](app/setup.html), [setup_locale.js](app/setup_locale.js), [Grafiken](docs/assets/) | Einrichtung, Vorschau, Schattenkorrektur und Grafana-Download. Der Server bettet beim Abruf der Seite den Sprachkatalog ein. |
| Berechnetes Startprofil | [start_profile.py](app/start_profile.py) | Einstrahlung, Modul- und AC-Leistung sowie Abdeckung durch historische Daten |
| PV- und Wetterdaten | [data_sources.py](app/data_sources.py) | InfluxDB-Lesezugriff, ICON, Wetterhistorie, Cache und Ausgabepfad |
| Wettermodelle und Standortprüfung | [weather_models](app/weather_models), [setup_weather.py](app/setup_weather.py) | Wetteranbieter, Länderprofile, UI-Metadaten und Prüfung am Wetterpunkt |
| Automatisches Schattentraining | [pv_model.py](app/pv_model.py) | Messfenster bewerten, Wolkendurchzüge filtern, Minutenprofil bilden und Trainingsfortschritt melden |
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
| `/state/sites/<Anlagenkennung>/schattenprofil.json` | Trainiertes Kalenderprofil pro String und Metadaten der jüngsten verwendeten Messfenster |
| `/state/sites/<Anlagenkennung>/training/` | Viertelstundenwerte und historische Wetterantworten blockweise im Cache |
| `/state/sites/<Anlagenkennung>/training-minutes/` | Cache der PV-Minutenwerte für abgeschlossene Monate |
| `/state/sites/<Anlagenkennung>/training-progress.json` | Prozent, Phase, Laufzeit und Status des Trainingsprozesses. Die WebUI zeigt nur den zum aktuellen Prozess gehörenden Stand. |
| `/state/sites/<Anlagenkennung>/training-request.json` und `training-result.json` | Ausgelöstes und quittiertes manuelles Neutraining je Anlage. Ein offener Auftrag übersteht einen Prozess- oder Containerneustart. |
| `/state/sites/<Anlagenkennung>/prognose-audit.sqlite3` | Wetter- und Prognoseläufe sowie Modellstände zum Abgleich |

`shade_settings.site_directory()` berechnet die Anlagenkennung. Bei Änderungen an Moduldaten, Horizonten, Ausgabemapping und manuellen Korrekturen bleibt die Kennung gleich. Beim ersten Start übernimmt der Setup-Dienst gegebenenfalls den Ordner mit der früheren Kennung, die Moduldaten einbezog. Änderungen am Standort, der Messquellenzuordnung oder dem Trainingsbeginn können einen neuen Profilordner erzeugen. `PROFILE_VERSION` in `pv_model.py` steuert, wann ein vorhandenes Profil neu trainiert wird.

`PV_SETUP_AUTH` und `PV_SETUP_USERNAME` wählen den Modus und Benutzer. `PV_SETUP_PASSWORD` oder `PV_SETUP_PASSWORD_FILE` setzt das Kennwort. `PV_HOME` und `PV_CONFIG` überschreiben bei Bedarf das Zustandsverzeichnis beziehungsweise die Konfigurationsdatei. Der überwachende Prozess gibt dem Prognosedienst die konkreten Pfade als `PV_CONFIG` und `PV_STATE` mit. Zusammensetzung und Vorrang der weiteren Variablen stehen in `settings.py` und im [Admin-Handbuch](ADMIN_de.md#container-betreiben).

## 5. Prognose und Training

### 5.1 Ersttraining und Nachlernen

1. `data_sources.training_inputs()` liest PV-Viertelstunden, Anzahl der Messwerte und historische Wetterwerte in Blöcken. `pv_model.training_windows()` markiert geeignete Messfenster je String und weitere Kandidaten.
2. `minute_measurements()` lädt die Auflösung für das Minutenprofil. `common_cloud_minutes()` prüft kurze gemeinsame Einbrüche und längere Helligkeitswechsel getrennt. Bei langen Übergängen vergleicht der Filter die Leistung mit jeder Flanke einzeln. `build_profile()` sammelt plausible Werte je String.
3. `day_grid()` bildet den Median bestätigter Messwerte je Kalendertag und Sonnenminute. Es interpoliert fehlende Tage zyklisch über den Jahreswechsel. Der höchste plausible Kandidat aus bestätigten und kürzeren sonnigen Fenstern kann an derselben Jahres- und Sonnenminute die Interpolation oder den Median anheben. Der Minutenverlauf im Rohsignal und benachbarte Zellen begrenzen Einzelspitzen.
4. `supported_valleys()` prüft kurze Täler gegen Messwerte der bis zu 18 Kalendertage davor und danach. Je Seite stützen mindestens zwei Kalendertage die Anhebung. Eine gemeinsame Untergrenze für den ganzen Abschnitt vermeidet neue Spitzen an einzelnen Minuten. Wiederholt niedrige Vergleichswerte begrenzen die Anhebung.
5. `interpolate_daylight()` interpoliert mit PCHIP zwischen repräsentativen Stützpunkten im 15-Minuten-Abstand. `cap_unconfirmed_peaks()` begrenzt lokale Hochpunkte anhand der oberen Quantile vorhandener Minutenwerte in den beiden Zweiwochenfenstern. `unsupported_peak_interiors()` vergleicht den relativen Höhenunterschied zu den Flanken. Mindestens vier ausreichend belegte Tage pro Seite sind nötig. Wiederholt sich die Form auf keiner Seite in mindestens einem Drittel der Fälle, lässt PCHIP die regulären Stützpunkte im Inneren des Abschnitts aus. Bestätigte Schattenpunkte behalten Vorrang. Bei ausschließlich fallenden Kanten glättet eine monoton fallende Regression kurze Gegenbewegungen. [SciPy zum Finden lokaler Hochpunkte](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.find_peaks.html) · [SciPy zur monotonen Regression](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.isotonic_regression.html)
6. `train()` speichert das Ergebnis atomar und meldet den Fortschritt aus Datenblöcken, Monatsfenstern und Strings. Nach dem Ersttraining zeigt die WebUI zusätzlich die gemessene Laufzeit.

Der Dienst prüft nach 02:00 Uhr Anlagenzeit, ob neue geeignete Zeitfenster vorliegen. Er vergleicht dazu `eligible_end` und `candidate_end` des vorhandenen Profils mit dem aktuellen Stand. Beim unveränderten Speichern und bei Änderungen am Ausgabeformat bleibt das vorhandene Profil erhalten. Manuelles Neutraining baut das Profil auch ohne neue Messfenster neu. Der Job läuft im Prognoseprozess neben dem Wetterabruf. Bei Erfolg übernimmt der Dienst das neue Profil mit den gespeicherten Korrekturpunkten und veröffentlicht neue Prognosen. Bei einem Trainingsfehler bleibt das bisherige Profil im Einsatz und der Status zeigt die Ursache.

Für die Dämmerung sammelt `pv_model.twilight_profile()` Messwerte nach Jahreszeit, Sonnenhöhe und Tageshälfte. `shade_profile.learned_power()` blendet zwischen 4° und 7° Sonnenhöhe auf das Minutenprofil über. Prüfe Sonnenaufgang und Sonnenuntergang bei Profiländerungen mit historischen Messwerten.

### Berechnetes Startprofil und Anlagenänderungen

`settings.normalize()` verlangt `strings[].geometry` mit `kwp`, `azimuth` und `tilt` für alle Strings. `inverter` und `ac_limit_w` sind optional. Alte Konfigurationen ohne Moduldaten bleiben zum Ergänzen in der WebUI sichtbar. `physical_components()` projiziert die Modellstrahlung auf die Dachfläche, berechnet PVWatts-Leistung mit Faiman-Zelltemperatur und teilt die Leistung auf direkte und diffuse Anteile auf. Der diffuse Anteil enthält auch die Bodenreflexion. Ohne Wetterdaten gelten das Clear-Sky-Modell und feste Temperatur- und Windannahmen. Ein gemeinsamer Wechselrichter begrenzt die Summe der berechneten Strings.

`shade_profile.weather_power()` verwendet das gelernte oder manuell korrigierte Schönwetterprofil auch bei voller Messabdeckung. Im Vergleich zur simulierten klaren Dachfläche mindert ein Defizit zuerst den Direktanteil und danach den Diffusanteil. Die so bestimmten Faktoren wirken auf die entsprechenden ICON-Anteile. Ein gemessener Überschuss gegenüber der Simulation wird proportional zur Wetterleistung ergänzt, höchstens in der gemessenen Höhe. Der Pfad gilt für die ICON-Linie und alle Ensemblemitglieder.

Für Strings mit einer Messreihe speichert das Training `coverage_pct` je Kalendertag und Sonnenviertelstunde. `support_grid()` bewertet mindestens sechs gemessene Minuten je Viertelstunde und gewichtet benachbarte Tage. Die Vorschau und Ausgabe mischen mit demselben Gewicht gelernte und berechnete Leistung. Ohne passendes Messfenster bleibt das Startprofil aktiv. Reine Startanlagen benötigen keine Quelldatenbank und starten mit `influx: null` und `output_influx`. Ob genügend sonnige Messpunkte für das gelernte Profil vorliegen, entscheidet das Training.

`setup_server.reusable_profile()` übernimmt bei einer Erweiterung den gelernten Stand unveränderter Strings, wenn Standort, Zeitzone, Historienbeginn und Messverbindung übereinstimmen. Das geänderte Anlagenverzeichnis erhält nur die passenden gelernten Profile und wird neu trainiert. Die API schreibt einen übernommenen Stand vor der Konfiguration, damit der Prognosedienst die bestehenden Strings sofort laden kann.

### 5.2 Manuelle Korrektur und Wetter

`shade_overrides` speichert Wattwerte je String-ID, Kalendertag `MM-TT` und lokaler Uhrzeit. `shade_profile.string_power()` berechnet die Änderung zur gelernten Kurve und lässt sie zwischen nahen Punkten beziehungsweise zur unberührten Kurve auslaufen. Die manuellen Korrekturen werden nach der Mischung aus berechnetem und gelerntem Profil angewendet. `shade_periods` speichert pro String wiederkehrende Zeiträume mit `first` und `last` im Format MM-TT sowie je zwei bis 24 korrespondierenden Uhrzeit- und Wattankern in `at_start` und `at_end`. `period_points()` interpoliert die Anker über die Kalendertage. Innerhalb eines Tages verbindet PCHIP die Leistungsabweichungen der Stützpunkte. Einzelne Tageskorrekturen werden anschließend darüber angewendet. Die WebUI ruft für die Vorschau dieselbe Berechnung auf, die `pv_model.predict()` für die Ausgabe verwendet. Das automatisch gelernte Raster bleibt die Grundlage. Der Tooltip in Setup zeigt die Zeit und beide Leistungswerte aus der ausgewählten API-Zeile. Die Position der Maus wählt relativ zur Zeichenfläche den nächstliegenden Index, die Pfeiltasten jeweils eine Minute.

Die gespeicherten Modi `auto`, `auto_at` und `auto_ch` wählen die Länderprofile DE, AT und CH. Laufzeit, Standortcheck und WebUI beziehen ihre Modellfolge aus `weather_models`. `weather_from_snapshot()` übernimmt nur Intervalle mit sämtlichen PV-Wetterfeldern. Modellname und Zeitauflösung folgen jedem Wetterpunkt. `refresh_dwd()` berechnet die erwartete PV-Leistung aus dem Schönwetterprofil und den Wetterdaten. Derselbe Berechnungspfad liefert auch die separate D2-Linie. Wenn D2 nur für einen Teil der kombinierten Kurve zum Einsatz kommt, bildet eine vorhandene D2-Rohantwort oder ein einzelner D2-Abruf weiterhin die Referenz. `apply_live_power()` verwendet die jüngsten vollständigen PV-Messungen für die Live-Korrektur der kombinierten Kurve und blendet bis Minute 60 auf die wetterbasierte PV-Leistung über. Die Korrektur wird nur für die aktuelle Veröffentlichung berechnet.

#### Wettermodell ergänzen

1. Lege im Verzeichnis `app/weather_models/` ein Anbietermodul an und exportiere `MODELS` mit einem `WeatherModel` je Modell. Registriere das Modul in `weather_models/__init__.py`. Die stabile ID `key` wird in der Konfiguration gespeichert. Der API-Modellname geht in die Prognosedaten ein.
2. Gib Endpunkt, Modell-ID, Raster, Laufintervall und Reichweite an. Für eine andere API kannst du `fetch(params, timeout)` bereitstellen. Laufzeit und Standortcheck erwarten dieselbe Open-Meteo-kompatible Antwort mit UTC-Zeitstempeln in Unix-Sekunden, Strahlung in W/m² und Wind in m/s. Die Wetterstrahlung bezieht sich auf das Intervall vor dem Zeitstempel. `OutsideModelGrid` meldet dem Standortcheck den bestätigten Fall außerhalb des Gitters. Tooltip und Einzelmodellauswahl lesen die Modellmetadaten.
3. Für Ensembledaten gib den Modellnamen der Open-Meteo-Ensemble-API in `EnsembleSource` an. Ein eigener Leser erhält Wetterpunkt, aktive Wetterdaten, UTC-Zeitgrenzen und Perzentil. Er liefert eine Liste gleich indizierter Viertelstundenreihen mit `ghi`, `dni`, `dhi`, `temp` und `wind`, dazu die archivierte Rohantwort und den Modellstart. Die Indizes markieren den Intervallanfang. Bei fest veröffentlichten Perzentilen liefert er genau die Reihenfolge untere Grenze, Median, obere Grenze und gibt `fixed_percentile` an. Die Temperatur und der Wind sind in °C und m/s.
4. Ergänze bei Bedarf `COUNTRY_PRESETS` mit der Modellfolge, der deutschen und englischen Bezeichnung sowie einem Polygon in `country-borders.json`. Die vorhandenen Grenzen stammen aus [Natural Earth über geo-countries](https://github.com/datasets/geo-countries/tree/72f7d8069cbeef76757b3a49a1c38f8a7b5b5fd0). Die WebUI schlägt das Länderprofil anhand der Anlagenkoordinaten vor. Teste vollständige Daten, Abdeckung am Modellrand und den Übergang zum nächsten Modell.

Intern verwenden Zeitreihen UTC. Tagesgrenzen und Korrekturzeitpunkte liegen in der Anlagenzeitzone. Leistung wird intern in W geführt, Tagesenergie in kWh. Prüfe bei Änderungen der Zeitrechnung die Sommerzeit mit 23 und 25 Stunden sowie den 29. Februar. Eine fehlende Messung bleibt eine Lücke, solange es keine fachliche Grundlage für 0 W gibt.

## 6. InfluxDB und Grafana

`output_config.SERIES` definiert die Messreihen für das Ausgabemapping. Die bestehenden Standardreihen werden zuerst geschrieben. Die benutzerdefinierte Ausgabe ist ein zusätzlicher Schreibpfad mit eigener Aufbewahrung, optional eigenem Server und eigenen Namen für Messreihen, Felder und Tags. `influx` benennt die Messquelle, `output_influx` die optionale separate Prognoseverbindung und `export.influx` die optionale Exportverbindung. `data_sources.actual()` liest immer aus der Quelle, Referenz- und Fehlerabfragen lesen aus dem Prognoseziel. Für InfluxDB 2.x bleiben die Datenabfragen und Schreibvorgänge am 1.x-Kompatibilitätsendpunkt. Der native 2.x-API-Zugriff richtet Organisationszuordnung, Buckets und DBRP ein.

Bestehende Standardnamen, Einheiten, Influx-Feldtypen und Tags sind eine Schnittstelle für Grafana und andere Auswertungen. Die Kurven `clear_power`, `weather_power` und `forecast` schreiben zusätzlich `calculated_pct`, `learned_pct` und `manual_pct` als Prozentwerte. Die Anteile beschreiben das Schönwetterprofil, auf dem die jeweilige Prognose beruht. Bei der Änderung einer Messreihe prüfe den Erzeuger in `service.py`, die Registrierung in `SERIES`, das Mapping in `outputs.py`, das exportierte Dashboard und das Admin-Handbuch gemeinsam. Neue Maßeinheiten müssen in der Schreibkonvertierung und den Grafana-Feldeinstellungen übereinstimmen.

Behalte bei der Prognosekontrolle die beiden Zeitachsen im Blick. Die Punktzeit ist die Zielzeit. `issued_s` ist die Ausgabezeit in Unixsekunden. `forecast` und `daily_forecast` geben die laufend aktualisierte Prognose aus. `forecast_runs` und `day_ahead` erlauben den Vergleich mit früher ausgegebenen Werten. `clear_power` und `clear_daily` kommen aus dem Schattenprofil auch außerhalb der Wetterabdeckung. `weather_power` kommt aus dem D2-Anteil vor der Livekorrektur. Bei explizit gewähltem ICON-EU oder Global fragt der Dienst D2 für den Vergleich separat ab.

`forecast_band.refresh()` prüft alle 15 Minuten die Ensemblequellen in der gewählten Modellfolge. Für RUC liest `ruc_ensemble.py` den nächstgelegenen Gitterpunkt mit ecCodes aus den nativen DWD-GRIB2-Dateien. Der Dienst zieht für alle 20 Mitglieder aufeinanderfolgende kumulierte Werte von `ASWDIR_S` und `ASWDIFD_S` voneinander ab. Er lädt die dafür benötigten Stunden bei Tageslicht und hält die Punktwerte je Modelllauf im Arbeitsspeicher. Als frühesten Abrufzeitpunkt setzt er Modellstart plus 50 Minuten an. Temperatur und Wind kommen aus der deterministischen RUC-Serie. Stunden mit fehlenden Mitgliedern werden ausgelassen. Die Prognosegrenzen können dort vom nächsten verfügbaren Ensemble stammen. D2, EU und Global kommen aus der Open-Meteo Ensemble API.

CH1 und CH2 kommen ebenfalls aus der Open-Meteo Ensemble API. Für C-LAEF gibt die GeoSphere-Punkt-API die Globalstrahlung als P10, P50 und P90 aus 17 Läufen aus. Der Anbieterleser projiziert diese drei Szenarien mithilfe der Erbs-Zerlegung und der Temperatur und des Winds aus dem Kontrolllauf. Er verwendet die Strahlungswerte als Mittel der vorangehenden Stunde. Bei anderen Perzentilen wird die C-LAEF-Spanne übersprungen.

Alle Mitglieder verwenden denselben Anlagen- und Schattenstand. Die Gesamtanlage wird je Mitglied summiert, bevor NumPy die Quantile berechnet. `forecast_band.points()` bevorzugt die zum jeweiligen Wetterpunkt passende Ensemblequelle. Es überträgt den Abstand zum Median auf die kombinierte Prognose und begrenzt die Untergrenze auf null. Modell, Raster und Mitgliederzahl gehen in `forecast_band` ein. `ensemble_issued_s` enthält für RUC und C-LAEF den Modellstart, für die übrigen Modelle die Abrufzeit. `service.py` berechnet Soll-Ist-Paare nur bei einer Sonnenhöhe über 5°. Das Dashboard schließt Intervalle ohne verwertbare Paare und Messwerte von null aus.

`outputs.grafana_dashboard()` erzeugt InfluxQL-Abfragen für Standard- oder Exportmessreihen. Beim Import wird die Variable `DS_PV` an die passende Datenquelle gebunden. Die Variable `scope` wählt String oder Gesamtanlage. `GRAFANA_RANGES` definiert gemeinsame Zeitraumvorgaben im exportierten `timepicker.quick_ranges`. Die Schnellbereiche Heute, Morgen und Übermorgen runden Start und Ende mit `now/d`, `now+1d/d` beziehungsweise `now+2d/d` auf die Grenzen des lokalen Kalendertags. 1 Tag zeigt die letzten 24 Stunden. `GRAFANA_DEFAULT_RANGE` setzt den Standard auf gestern bis morgen. 7 Tage umfasst zwei zurückliegende und vier kommende Tage. Die Monatsvorschau beginnt heute und endet bei `now+1M-1d/d`.

Das Tagesertragspanel liest bis zu vier InfluxQL-Tabellen mit eindeutigen Feldaliasen. `joinByField` verbindet sie über `Time` im Modus `outer` für Zeitreihen. So erhält jeder Zeitstempel mit mindestens einem Wert genau eine Zeile. `organize` ordnet die Spalten und benennt die Zeitspalte als Datum. Prüfe bei Änderungen eine Mischung aus vergangenen und kommenden Tagen, einen einzelnen Zukunftstag und Tage mit lückenhaften Messreihen.

Die Fehlerkurve berechnet je Anzeigefenster `100 × (Mittelwert der Prognose − Mittelwert der Messung) / Mittelwert der Messung` aus den Soll-Ist-Paaren mit 15 Minuten Vorlauf. Die Abfrage verwendet das konfigurierte Feldmapping und Messwerte über null. Wetterprognose und Grenzen werden mit `first()` im konfigurierten Wetterraster gelesen. Dadurch mischt die Anzeige bei einem früher feineren Ausgaberaster keine alten Zwischenpunkte ein.

`forecast_band.d2_points()` schreibt das eigenständige D2-Band unter `model=d2`. Der Dienst interpoliert die PV-Leistung jedes Mitglieds auf das eingestellte Wetter-Ausgaberaster und ermittelt daraus die Perzentile. Der erste Zielzeitpunkt ist das nächste Ausgabeintervall nach dem Empfang. Für das kombinierte Band in derselben Messreihe berechnet `forecast_band.points()` weiterhin die Werte unter `model=prognose`. Der Dienst ruft das D2-Ensemble auch separat ab, wenn es in der gewählten Modellfolge fehlt.

## 7. WebUI und HTTP-Schnittstelle

Bei aktivierter HTTP-Basic-Authentifizierung verlangen alle Routen den konfigurierten Benutzer und das Kennwort. Standardmäßig heißt der Benutzer `admin`. POST-Anfragen verwenden JSON. Der Server prüft dabei den mitgesendeten Origin und blockiert Browseranfragen von fremden Sites. Die Konfigurationsantwort gibt an, ob ein Kennwort oder Token hinterlegt ist. Ein leeres Feld behält den vorhandenen Wert, wenn Version, URL und Benutzer beziehungsweise Organisation übereinstimmen.

| Route | Aufgabe |
| --- | --- |
| `GET /` | Einrichtungsseite |
| `GET /assets/wattmorgen-banner.png` und `GET /assets/wattmorgen-icon.png` | Banner und Favicon aus `docs/assets/` |
| `GET /api/config` | Gespeicherte Einstellungen ohne InfluxDB-Kennwörter |
| `GET /api/status` | Anwendungsversion in `version`, Dienststatus, Trainingsphase und offene manuelle Anforderung |
| `GET /api/schema` | Auswählbare Messreihen und Felder |
| `POST /api/options` | Datenbanken, Messreihen, Felder, Tags oder Aufbewahrung abrufen |
| `POST /api/weather-check` | `grid` und `model` prüfen. Gibt den Status je Modell und bei Bedarf einen überprüften Vorschlag in 8 oder 24 km Entfernung zurück. |
| `GET /api/weather-models` | Modellmetadaten, Länderprofile und Grenzen für Auswahl, Empfehlung und Tooltips |
| `POST /api/check` | Vorhandene historische Leistungsmesswerte je Quelle prüfen |
| `POST /api/config` | Bei einem neuen Wetterpunkt oder Modell die Abdeckung prüfen, Ziel vorbereiten und Konfiguration speichern. |
| `POST /api/preview` | Vorschau für Line Protocol, Beispielabfragen und Grafana-JSON erzeugen |
| `POST /api/output-test` | Ziel und Feldtypen prüfen und einen Punkt in `pv_output_test` schreiben |
| `POST /api/shade-preview` | Profil mit gespeicherten oder als Entwurf mitgeschickten Korrekturen anzeigen |
| `POST /api/shade` | Korrekturpunkte für den ausgewählten String und Tag speichern |
| `POST /api/retrain-shade` | Manuelles Neutraining anfordern. Bei bereits offenem Auftrag liefert der Endpoint denselben Annahmestatus. |

Die Schattenendpunkte nehmen `scope` und `date` im Format `JJJJ-MM-TT` entgegen. `points` enthält Objekte mit `time` und `w`. Eine leere Punktliste beim Speichern löscht die Korrektur dieses Tages. Die Antwort enthält `points` und `curve` mit Zeilen der Form `[Uhrzeit, gelernt_W, korrigiert_W]`.

## 8. Datenquellen und Prüfarchiv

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
4. Prüfe bei Ausgabeänderungen Zeit, Feldtyp, Einheit und Aufbewahrung in der Zieldatenbank. Kontrolliere Standardausgabe, benutzerdefiniertes Mapping und bei Verbindungsänderungen beide Mischrichtungen mit InfluxDB 1.x und 2.x. Importiere bei Grafana-Änderungen das erzeugte JSON und wechsle zwischen Gesamtanlage und String. Prüfe die Reihen mit D2-Abdeckung, bei Grenzwerten von Perzentilen und ohne ausreichende Vergleichspunkte.
5. Halte die englischen und deutschen Fassungen von **README**, **ADMIN** und **DEVELOPMENT** im selben Änderungssatz aktuell. Die README führt durch Installation und Ersteinrichtung. Das Admin-Handbuch erklärt Bedienung, Einstellungen und Ausgaben. Der Development Guide folgt Modulgrenzen, API, Datenformaten und Prüfschritten. Passe `config.example.json` oder `.env.example` an, wenn sich die zugehörigen Angaben ändern.
6. Prüfe ein Quellarchiv auf die erwarteten Dateien. Es enthält die drei Handbücher, Agentenanweisungen, Lizenzen, Plattform-Builds, Unraid-Vorlage, Beispielkonfiguration, Tests und Programmcode. Füge bei neuen Projektdateien den AGPL-Hinweis am Anfang hinzu. Die Herkunft der Ländergrenzen steht in `country-borders.json.license`.

Die synthetischen Regressionstests laufen mit der Beispielanlage und benötigen keine InfluxDB.

```sh
docker build -t pv-prognose-dev .
docker run --rm --entrypoint python -e PYTHONPATH=/app -e PV_CONFIG=/project/config.example.json -v "$PWD:/project:ro" pv-prognose-dev -m unittest discover -s /project/tests
```

### Plattform-Images veröffentlichen

Setze die Release-Version vor dem Build in [app/version.py](app/version.py). Verwende dieselbe Version für die festen Tags in `multi-arch-manifest.yaml`. Der Server zeigt sie in der WebUI und unter `/api/status` an.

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
manifest-tool push from-spec multi-arch-manifest.yaml
```

Das Standard-Dockerfile bleibt für lokale Builds auf AMD64 und ARM64 nutzbar. Änderungen an diesen beiden Varianten müssen auch dort einfließen. ARMv7 nutzt die dafür vorgesehene Datei.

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
