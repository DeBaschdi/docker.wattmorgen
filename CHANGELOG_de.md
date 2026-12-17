# Änderungsprotokoll

[English](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/CHANGELOG.md)

## 1.2.0

Änderungen gegenüber 1.1.0.

### Neu

- Der Wettermodellvergleich lässt sich nach Ertragsgenauigkeit, erkannten länger anhaltenden Spitzen und Einbrüchen oder einer Gesamtwertung sortieren. Voreingestellt sind 60 % für den Ertrag, 40 % für Spitzen und Einbrüche sowie eine Zeittoleranz von 60 Minuten. Wattmorgen und der Grafana-Export verwenden dieselbe Bewertung.

### Geändert

- Das Schönwetterprofil wechselt von V11 auf V12. Nach dem Image-Upgrade trainiert Wattmorgen die eingerichteten PV-Messquellen im Hintergrund neu. Bis dahin verwendet es das passende gespeicherte Profil. Sobald V12 fertig ist, übernimmt es das Profil automatisch. Korrekturen und Schönwettermeldungen bleiben erhalten.
- Die Schönwetterkurve verwendet Klimamittel vom Anlagenstandort. Diese ergänzen auch fehlende Temperatur- oder Windwerte. Für die Wetterprognose gelten weiterhin die verfügbaren Modellwerte des jeweiligen Vorhersagezeitpunkts.
- Das Training nutzt unabhängig bestätigte Sonne auch bei niedrigem Sonnenstand und erkennt damit Änderungen der Verschattung zwischen Saisons. Es prüft unplausible Leistungen, kurze Spitzen und Sprünge zwischen benachbarten Kalendertagen anhand der verfügbaren Strahlungsdaten. Bei Übergängen im Geländeschatten mittelt es die Leistung über das Ausgabeintervall.
- Schönwettertage lassen sich unter **Schattenkorrektur** melden. Decken mehrere geeignete Meldungen dieselbe Kalenderminute ab, hat die neuere Messung Vorrang. Bestehende Punktkorrekturen fließen mit Datum und Temperaturbezug in denselben Trainingsablauf ein.
- Die Kachelmannwetter-Prognose wird stündlich innerhalb des abrufbaren Kontingents aktualisiert. Bei überlappender Abdeckung hat das feinere Raster Vorrang. Stundenwerte reichen bis 24 Stunden, Drei-Stunden-Werte bis fünf Tage und Sechs-Stunden-Werte bis zehn Tage.

### Behoben

- Die Umrechnung der horizontalen Direkt- und Diffusstrahlung für GeoSphere-Prognosen wurde korrigiert.

## 1.1.0

Änderungen gegenüber 1.0.0.

### Neu

- Wettermodelle getrennt nach Prognosezeitraum wählen oder ein vorhandenes Länderprofil nutzen. Neu in der Auswahl sind unter anderem AROME, ARPEGE, HARMONIE-AROME, ALADIN/ALARO, IFS, AIFS, iLMeteo, GFS, GEM, GRAPES, Met Office Global, Open-Meteo Best Match, DWD MOSMIX-L und die kostenpflichtige Kachelmannwetter-Option. Neue Strahlungsensembles stehen für IFS, AIFS, GFS, GEM und Met Office zur Verfügung. Verfügbare Modelle anhand der Anlagenmesswerte vergleichen. In Grafana Tag, Woche, Monat, Jahr oder den gesamten aufgezeichneten Zeitraum auswählen und sehen, wie viele Tage vergleichbar sind. Ist der Vergleich deaktiviert, weisen die Prognose-Einstellungen einmal darauf hin. Bei aktivem Vergleich stehen unter dem Diagramm im Reiter **PV-Prognose** die besten fünf Modelle für die Gesamtanlage oder der frühestmögliche Auswertungstermin.
- Satellitenstrahlung, Stationsdaten von DWD, GeoSphere Austria oder MeteoSchweiz und eigene CSV-Dateien beim Schattentraining verwenden. Wattmorgen prüft die zeitliche Überlappung mit den PV-Messungen und kann eine Quelle empfehlen. Der optionale PVGIS-Geländehorizont berücksichtigt Hügel und Berge im Training und in der Prognose.
- Schönwetterleistung, Wetterprognose und Ensemblegrenzen ohne Wechselrichterkorrektur für heute, morgen und übermorgen anzeigen. Der Reiter **PV-Prognose** liest die konfigurierte InfluxDB-Ausgabe und bietet Gesamtanlage und einzelne Dachflächen zur Auswahl. Unter der Prognose kannst du Wattmorgen per PayPal unterstützen.
- Ensemble-Mittel, untere und obere Grenzen, Tageserträge, kurzfristige Leistung und Spitzenzeit je Prognosekurve und Dachfläche abrufen. Fehlt das Ensemble, verwendet die Reihe für das Mittel den Hauptlauf und meldet `ensemble_members=0`.
- Ausgewählte Leistungsreihen, Prognosekennzahlen und Dienststatus alle 1, 5, 15, 30 oder 60 Minuten über MQTT senden. Voreingestellt sind acht Kennzahlen und die vollständige Wetter-Leistungsreihe ohne Wechselrichterkorrektur. Die WebUI exportiert Broker und Topics für openHAB und Home Assistant. Home Assistant Discovery ist optional. Das Grafana-Paket enthält das Dashboard und die konfigurierte InfluxDB-Datenquelle. [Admin-Handbuch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md)
- Debug-Protokoll nach Schweregrad filtern und als JSONL im Original oder anonymisiert herunterladen. Es ist standardmäßig aktiv und bewahrt Einträge sieben Tage auf.

- Einen beobachteten Schönwettertag melden, damit geeignete PV-Messwerte beim Schattentraining stärker zählen. Vor der Bestätigung zeigt die Vorschau aktuelles Profil, geschätzte Änderung und gemessene Leistung. Eine Meldung lässt sich zurücknehmen.

### Geändert

- Hauptläufe und Ensembles in ihren jeweiligen Veröffentlichungsfenstern abrufen. Verspätete Läufe erneut prüfen, Abrufe mit dem Standortvergleich teilen und Kachelmannwetter auf 50 Anfragen je Schlüssel innerhalb von 24 Stunden begrenzen. Neue Läufe aktualisieren die künftigen Zeitpunkte, die sie abdecken.
- Historische PV-Daten auf doppelte Messreihen und unplausible Werte prüfen. Unabhängig bestätigte Sonnenfenster und Modultemperatur berücksichtigen, um direkten Schatten getrennt vom Diffuslicht zu lernen. Neue Anlagen mit PV-Historie verwenden standardmäßig Satellitenstrahlung und ERA5. Bestehende Anlagen mit anderer Trainingsgrundlage können die Empfehlung einmalig übernehmen und danach neu trainieren.
- Eine Stunde nach lokalem Sonnenuntergang auf neue Sonnenfenster prüfen. Die WebUI zeigt Trainingsschritt, Fortschritt, offene Tage und den nächsten Versuch. Unvollständige Prüfungen werden nach einer Stunde wiederholt und überstehen Neustarts. Abgearbeitete Tage verlassen die Warteschlange. Monatsdaten und Zwischenergebnisse werden vorübergehend auf der Festplatte gespeichert, um RAM zu sparen.
- Das vorhandene Schattenprofil bei Änderungen an Prognose- oder Ausgabeeinstellungen weiterverwenden. Bei geänderten Trainingsdaten oder neuer Profilversion neu trainieren. Manuelles Neutraining ruft zwischengespeicherte PV-Messwerte erneut ab.
- Optionale Einstellungen in eigene Reiter gruppieren. Das Grafana-Dashboard startet mit der Wetterprognose ohne Livekorrektur. Die Tagesertragstabelle vergleicht ausgewählte Prognose, Istwert und Schönwetterpotenzial. Die Spalte für die Vortagsprognose und der Reiter für Prognosefehler entfallen in diesem Dashboard.

### Korrigiert

- Ausstehende Rücknahmen von Schönwettermeldungen über Neustarts behalten. Ein durch eine neuere Meldung überholter Trainingslauf kann das aktive Profil nicht ersetzen. Schattentraining und Stations-CSV bleiben auf ARMv7 mit pandas 1.5 kompatibel.

- Wettergrenzen getrennt von der Wechselrichterkorrektur speichern und das Ensemble des jeweils passenden Modells aus der Kette verwenden. Fehlen geeignete Ensemblewerte, bleibt eine Lücke. Die vorhandene Livekorrektur wirkt einheitlich auf Wetterkurve, Ensemble-Mittel und Grenzen der Liveprognose.
- Fehlgeschlagene InfluxDB-Zusatzexporte mit dem ursprünglichen Zeitstempel wiederholen. Beide Ausgabeziele prüfen und kollidierende Ausgabenamen ablehnen.
- MQTT-Topics und Home Assistant Discovery mit der aktuellen Auswahl abgleichen. Gespeicherte MQTT-Nachrichten beim Abwählen, Brokerwechsel oder Abschalten entfernen.
- Prognosekurven an der konfigurierten AC-Grenze begrenzen. Bei Zeitumstellungen angebrochene Stunden in der Ertragsberechnung berücksichtigen.
- Die WebUI bei beschädigter Einstellungsdatei erreichbar halten und Zugangsdaten aus lokalen Prüfsnapshots entfernen.

### InfluxDB-Migration

Aktualisiere externe Dashboards und Abfragen, die diese Standard-Messreihen verwenden. Alte Daten folgen der eingestellten Aufbewahrungsregel. Beim Zusatzexport bleiben benutzerdefinierte Messreihen- und Feldnamen erhalten. Passe auch Filter auf `model` an. In Version 1.0.0 verwendete `laufzeit.weather_power` den Wert `d2`. Die übrigen aufgeführten Messreihen verwendeten `prognose`. Beim Update von 1.0.1 wird bei den Prognosegrenzen aus `d2` der Tag `weather` und aus `prognose` der Tag `weather_live`.

| Messreihe in 1.0.0 | Messreihe in 1.1.0 | `model` in 1.1.0 |
| --- | --- | --- |
| `laufzeit.forecast` | `laufzeit.weather_forecast_live` | `weather_live` |
| `laufzeit.weather_power` | `laufzeit.weather_forecast` | `weather` |
| `laufzeit.forecast_band` | `laufzeit.weather_forecast_bounds` | `weather`, `weather_live` |
| `laufzeit.daily_forecast` | `laufzeit.weather_forecast_daily` | `weather` |
| `laufzeit.forecast_runs` | `laufzeit.weather_forecast_live_runs` | `weather_live` |
| `laufzeit.day_ahead` | `laufzeit.weather_forecast_day_ahead` | `weather` |

Neu sind unter anderem `laufzeit.ensemble_mean`, `laufzeit.ensemble_mean_live`, `laufzeit.forecast_daily_by_curve` und `laufzeit.forecast_overview`. [InfluxDB-Ausgabefelder](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#influxdb-ausgabe)

## 1.0.0

### Neu

- Erstveröffentlichung. PV-Strings in der WebUI konfigurieren, wiederkehrende Schatten aus PV-Messungen lernen und Leistung sowie Tagesertrag mit den ausgewählten Wettermodellen prognostizieren.
- InfluxDB 1.x und 2.x sowie ein herunterladbares Grafana-Dashboard.
