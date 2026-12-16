/*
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
*/

const setupLanguageStorage = "pv-prognose-language";

const english = {
  "Datengrundlage fürs Schattentraining": "Shade training data",
  "Eine Station in der Nähe kann Sonne, Wolken und Temperatur zum Zeitpunkt deiner PV-Messungen besser erfassen als ein regionales Wetterarchiv. Wattmorgen kann damit sonnige Abschnitte besser erkennen und Leistungsunterschiede durch warme oder kalte Module beim Lernen berücksichtigen.": "A nearby station can capture sunshine, clouds and temperature at the time of your PV readings more accurately than a regional archive. Wattmorgen uses this information to identify sunny periods and account for the difference in power between warm and cool modules.",
  "Wattmorgen lernt die Verschattung aus deinen historischen PV-Messwerten. Wähle, welche Wetterdaten das Training zusätzlich verwenden soll.": "Wattmorgen learns shade from your historical PV measurements. Choose which weather data to add to training.",
  "ERA5-Wetterarchiv über Open-Meteo verwenden": "Use the ERA5 weather archive via Open-Meteo",
  "Beobachtungsquelle": "Observation source",
  "Trainingsquelle empfehlen": "Recommend a training source",
  "Empfehlung übernehmen": "Use the recommendation",
  "Geprüfte Stationen und Satellitenquellen": "Checked stations and satellite sources",
  "Satellitenauswahl": "Satellite sources",
  "Automatische Satellitenkette": "Automatic satellite chain",
  "Einzelquelle oder eigene Reihenfolge": "Single source or custom order",
  "Bevorzugte Satellitenquelle": "Preferred satellite source",
  "Erste Ersatzquelle": "First fallback source",
  "Zweite Ersatzquelle": "Second fallback source",
  "Keine Ersatzquelle": "No fallback source",
  "Wähle jede Satellitenquelle höchstens einmal.": "Select each satellite source at most once.",
  "Wähle mindestens eine Satellitenquelle und verwende jede Quelle nur einmal.": "Select at least one satellite source and use each source only once.",
  "Für die Empfehlung wird eine PV-Messreihe mit Trainingsbeginn benötigt.": "A PV measurement series and a training start date are required for the recommendation.",
  "Wir empfehlen eine nahe Wetterstation mit ausreichender Strahlungsabdeckung.": "We recommend a nearby station with sufficient irradiance coverage.",
  "Wir empfehlen eine einzelne Satellitenquelle am Anlagenstandort.": "We recommend a single satellite source at the PV site.",
  "Wir empfehlen die automatische Satellitenkette am Anlagenstandort.": "We recommend the automatic satellite chain at the PV site.",
  "Nächste Station mit ausreichender Abdeckung": "Nearest station with sufficient coverage",
  "im 10- oder 15-Minuten-Raster": "in 10- or 15-minute intervals",
  "Im gewählten Zeitraum wurden noch keine PV-Messtage gefunden.": "No days with PV readings were found in the selected period.",
  "Die geprüften Beobachtungsquellen decken zu wenige PV-Messtage ab. Trainiere zunächst mit PV-Daten und optional ERA5.": "The checked observation sources overlap with too few PV days. Start with PV readings and optionally use ERA5.",
  "Vorläufige Empfehlung bei weniger als 30 PV-Tagen.": "Provisional recommendation with fewer than 30 PV days.",
  "Einige Archive konnten nicht vollständig geprüft werden.": "Some archives could not be fully checked.",
  "passende PV-Tage": "matching PV days",
  "Archiv nicht vollständig geprüft": "Archive check incomplete",
  "Geprüfter PV-Zeitraum": "PV period checked",
  "Station bevorzugt bis": "Prefer a station up to",
  "Höhenunterschied": "elevation difference",
  "mindestens": "at least",
  "Vergleicht PV-Historie, Stationen und Satellitenarchive …": "Comparing PV history, stations and satellite archives …",
  "Die Datenbasis wurde geändert. Starte die Prüfung erneut.": "The input data changed. Run the check again.",
  "Empfehlung ausgewählt. Übernimm sie mit „Speichern und starten“.": "Recommendation selected. Choose Save and start to apply it.",
  "Keine zusätzliche Beobachtungsquelle": "No additional observations",
  "Satellitenstrahlung am Anlagenstandort": "Satellite irradiance at the PV site",
  "Ein sonniger Vormittag oder Nachmittag kann fürs Training reichen. Wattmorgen prüft dafür aufeinanderfolgende Messungen im Raster von höchstens 15 Minuten und ob direktes Sonnenlicht auf die Modulfläche fällt. Fehlen Satellitendaten, kann Wattmorgen mit PV-Messungen und, falls aktiviert, dem Wetterarchiv ERA5 starten.": "A sunny morning or afternoon can be enough for training. Wattmorgen checks consecutive readings at intervals of 15 minutes or less and whether direct sunlight reaches the panels. If satellite data is missing, Wattmorgen can start with PV readings and use ERA5 if enabled.",
  "Satellitenstrahlung mit PV-Historie abgleichen": "Check satellite irradiance against PV history",
  "Satellitenarchiv wird geprüft …": "Checking the satellite archive …",
  "Tage mit Satellitenstrahlung und PV-Messungen": "Days with satellite irradiance and PV readings",
  "Für den gewählten Zeitraum gibt es keine passenden Satelliten- und PV-Werte.": "There are no matching satellite and PV readings in the selected period.",
  "Satellitenstrahlung am Anlagenstandort laden": "Loading satellite irradiance at the PV site",
  "Keine Satellitenstrahlung am Anlagenstandort im gewählten Zeitraum.": "No satellite irradiance at the site in the selected period.",
  "Die Wetterquelle fürs Training braucht mindestens eine PV-Messreihe.": "The training weather source requires at least one PV measurement series.",
  "Wetterstation": "Weather station",
  "Keine Wetterstation": "No weather station",
  "DWD (Deutschland)": "DWD (Germany)",
  "GeoSphere Austria (Österreich)": "GeoSphere Austria (Austria)",
  "MeteoSchweiz (Schweiz)": "MeteoSwiss (Switzerland)",
  "Eigene Stationsdatei (CSV)": "Custom station file (CSV)",
  "Stationskennung": "Station ID",
  "ERA5 liefert historische Wetterdaten für deinen Standort, damit Wattmorgen sonnige Stunden erkennt und den Einfluss der Temperatur berücksichtigt.": "ERA5 supplies historical weather for your site to identify sunny hours and account for temperature.",
  "Wattmorgen verwendet die Wetterstation gemeinsam mit deinen PV-Messwerten. Für Lücken lernt es aus PV-Leistung und Sonnenstand.": "Wattmorgen uses the weather station alongside your PV readings. In gaps it learns from PV power and solar position.",
  "Wattmorgen lernt den Schattenverlauf aus deiner PV-Leistung und dem Sonnenstand. Wetterarchiv und Wetterstation sind für dieses Training abgeschaltet. Die Wetterprognose hat ihre eigene Einstellung.": "Wattmorgen learns shade from your PV measurements and the sun position. This mode skips the weather archive and station data. The weather forecast uses its own settings.",
  "Wattmorgen lernt immer aus deinen historischen PV-Messwerten. ERA5 liefert historische Wetterdaten für deinen Standort. Damit kann Wattmorgen sonnige Stunden erkennen und den Einfluss der Temperatur berücksichtigen.": "Wattmorgen always learns from your historical PV measurements. ERA5 supplies historical weather for your site. This helps Wattmorgen identify sunny hours and account for temperature.",
  "Tage": "days",
  "Die Suche prüft die Strahlungsmessungen im gewählten Trainingszeitraum. Vergleiche Entfernung, Höhe und Tage mit Global- und Diffusstrahlung. Der Abgleich nach der Auswahl berücksichtigt deine vorhandenen PV-Messungen.": "The search checks irradiance observations in the selected training period. Compare distance, elevation and days with both global and diffuse irradiance. After selection, the overlap check uses your actual PV readings.",
  "Tage mit Globalstrahlung": "days with global irradiance",
  "Tage mit Global- und Diffusstrahlung": "days with global and diffuse irradiance",
  "Strahlungsarchiv nicht erreichbar": "Irradiance archive unavailable",
  "Keine verwertbare Strahlung": "No usable irradiance",
  "Lege den Stationsexport im Container unter /state/weather-stations/ ab und gib den tatsächlichen Dateinamen ein. Bei der Auswahl einer hinterlegten Station wird er automatisch übernommen.": "Place the station export in /state/weather-stations/ in the container and enter its actual filename. Selecting a registered station fills it in for you.",
  "CSV-Format und Beispiel": "CSV format and example",
  "Bei Mittelwerten gibst du die Mitte des Messintervalls an. Lass Messspalten weg, die deine Station nicht liefert.": "For averages, use the midpoint of the measurement interval. Omit columns your station does not measure.",
  "Wattmorgen verwendet Stationswerte, wo sie vorliegen. ERA5 ergänzt fehlende Zeiträume und Messgrößen.": "Wattmorgen uses station readings where available. ERA5 supplies missing dates and variables.",
  "Stationsdaten mit PV-Historie abgleichen": "Match station data against PV history",
  "Tage mit Stationswerten und PV-Messungen": "Days with station and PV readings",
  "Für den gewählten Zeitraum gibt es keine passenden Stationswerte. Prüfe Stationsnummer, CSV-Zeitstempel und den Beginn deiner PV-Messdaten.": "No station readings match the selected PV period. Check the station ID, CSV timestamps and the start date of your PV readings.",
  "Vergleiche Entfernung, Höhenlage und Messzeitraum. Prüfe danach, welche Messgrößen mit deiner PV-Historie zusammenpassen.": "Compare distance, elevation and measurement dates. Then check which station variables overlap your PV readings.",
  "Aus älteren Messungen lernt Wattmorgen die Verschattung. Die jüngsten Messwerte ermöglichen die Livekorrektur. Hast du noch keine Messwerte, lass die Messquelle frei und richte nur die InfluxDB-Ausgabe ein.": "Wattmorgen learns shade from historical readings and uses the latest readings for live correction. If you have no readings yet, leave the source blank and set up InfluxDB output.",
  "Speichere die Datei als UTF-8-CSV mit Kommas und Dezimalpunkt. Die erste Zeile enthält die Spaltennamen. time ist Pflicht, dazu kommt mindestens eine Messspalte.": "Save the file as UTF-8 CSV using commas as separators and a decimal point. The first row contains the headers. Include time and at least one measurement column.",
  "time · ISO-8601-Zeitpunkt mit UTC (Z) oder Zeitversatz": "time · ISO 8601 timestamp with UTC (Z) or an offset",
  "ghi_w_m2 · Globalstrahlung auf die Horizontale (W/m²)": "ghi_w_m2 · Global horizontal irradiance (W/m²)",
  "dhi_w_m2 · Diffusstrahlung auf die Horizontale (W/m²)": "dhi_w_m2 · Diffuse horizontal irradiance (W/m²)",
  "temp_c · Lufttemperatur (°C)": "temp_c · Air temperature (°C)",
  "wind_m_s · Windgeschwindigkeit (m/s)": "wind_m_s · Wind speed (m/s)",
  "Keine Station mit Messdaten im gewählten Zeitraum gefunden.": "No station found with readings in the selected period.",
  "Aus PV-Messungen lernen": "Learn from PV readings",
  "Wattmorgen kann sofort mit den Moduldaten rechnen. Wenn du im Reiter PV-Strings eine Leistungsreihe zuordnest, lernt es zusätzlich, wann die Dachfläche bei Sonne im Schatten liegt.": "Wattmorgen can calculate a forecast from module settings right away. Map a power series in PV strings to teach it when each roof is shaded on sunny days.",
  "Wattmorgen vergleicht die Leistung jedes Strings in sonnigen Abschnitten. Daraus lernt es, wann im Jahresverlauf etwa ein Gebäude die Sonne verdeckt und welche Leistung bei klarem Himmel zu erwarten ist. Wähle als Start das Datum, ab dem die Messungen zur heutigen Modulbelegung passen.": "Wattmorgen compares each string’s output during sunny periods. This shows when an obstacle such as a building shades the roof over the course of the year and how much power to expect under clear skies. Start from the date when the readings first match your current module layout.",
  "PV-Messdaten verwenden ab": "Use PV readings from",
  "Verfügbare PV-Messungen prüfen": "Check available PV readings",
  "Trage die Koordinaten und die Höhe deiner PV-Anlage ein. Daraus berechnet Wattmorgen den Sonnenstand für jede Dachfläche.": "Enter the coordinates and elevation of your PV system. Wattmorgen uses the location to calculate the sun position for each roof.",
  "Gib die Adresse der InfluxDB an, in der deine PV-Leistung bereits gespeichert wird. Klicke dann auf „InfluxDB-Auswahl aktualisieren“ und wähle unter „PV-Strings“ pro Dachfläche das Feld mit der Momentanleistung in W oder kW.": "Enter the URL of the InfluxDB instance that already holds your PV power readings. Click “Refresh InfluxDB options”, then select the instantaneous power field in W or kW for each roof under “PV strings”.",
  "Wähle die Datenbank, in die Wattmorgen seine Prognosen für Grafana oder andere Anwendungen schreibt.": "Choose the database where Wattmorgen writes forecasts for Grafana or other applications.",
  "Hinterlege für jeden String seine Modulleistung, Dachausrichtung und Neigung. Mit der passenden Leistungsreihe in W oder kW kann Wattmorgen zusätzlich aus Messdaten lernen.": "Enter the rated capacity, roof azimuth and pitch for each string. Map a power series in W or kW to learn from readings.",
  "Die Wetterprognose zeigt den erwarteten Ertrag mit dem gewählten Wettermodell. Das Schönwetterprofil zeigt das Potenzial bei klarem Himmel.": "The weather forecast estimates generation using the selected model. The clear-sky profile shows the potential under a clear sky.",
  "Wähle einen String und den Tag der Beobachtung. Deine Wattwerte erhalten beim Lernen mehr Gewicht. Die Korrektur wiederholt sich jedes Jahr und kann auch benachbarte Tage beeinflussen.": "Choose a string and the observation date. Wattmorgen gives these power readings more weight when learning. The correction repeats every year and can affect nearby days.",
  "Wattmorgen-Einstellungen": "Wattmorgen settings",
  "Wattmorgen zum ersten Mal einrichten": "Set up Wattmorgen",
  "Trage den Standort und die Moduldaten ein. Wähle dann unter InfluxDB, wo Wattmorgen die Prognose speichern soll.": "Enter your site and module details, then choose where Wattmorgen should store its forecasts in InfluxDB.",
  "Mit deinen bisherigen PV-Messungen kann Wattmorgen zusätzlich lernen, wann die Module im Schatten liegen.": "If you have PV readings, Wattmorgen can also learn when your modules are shaded.",
  "Standort eintragen": "Enter site details",
  "PV-Strings erfassen": "Add PV strings",
  "InfluxDB verbinden": "Connect InfluxDB",
  "Schattentraining": "Shade training",
  "Trage die Koordinaten und die Höhe deiner PV-Anlage ein. Daraus berechnet Wattmorgen den Sonnenstand für jede Dachfläche.": "Enter the coordinates and elevation of your PV site. Wattmorgen uses them to calculate the sun’s position for each array.",
  "PV-Messwerte lesen (optional)": "Read PV measurements (optional)",
  "Optional. Verbinde die Datenbank mit deiner bisherigen PV-Leistung und ordne unter PV-Strings je Dachfläche ein Leistungsfeld in W oder kW zu. Wattmorgen nutzt die Messungen zum Schattentraining und für die Livekorrektur.": "Connect the database that holds your PV readings and assign a power field in W or kW to each array under PV strings. Wattmorgen uses these readings to learn shade and adjust the live forecast.",
  "Messquelle prüfen und Felder laden": "Check PV data source and load fields",
  "Zu den PV-Strings": "Go to PV strings",
  "Prognosen speichern": "Store forecasts",
  "Wattmorgen braucht eine InfluxDB zum Speichern der Prognosen. Trage die Verbindung und eine Zieldatenbank ein, zum Beispiel pv_prognose. Für PV-Messungen kannst du weiter unten eine Quelle verbinden.": "Wattmorgen needs InfluxDB to store forecasts. Enter the connection and a destination database such as pv_prognose. To use your PV readings, connect their source below.",
  "Zusätzliche InfluxDB-Ausgabe": "Additional InfluxDB output",
  "Bei Bedarf kannst du weitere Messreihennamen, Einheiten oder ein separates Ziel einstellen.": "Set custom series names, units or a separate destination for an additional export.",
  "Eigene Verbindung für den zusätzlichen Export": "Use a separate connection for the additional export",
  "Lege für jede Gruppe mit eigener Ausrichtung, Neigung oder Messreihe einen PV-String an. Name, Modulleistung, Ausrichtung und Neigung reichen für das berechnete Startprofil.": "Add a PV string for each array with its own orientation, tilt or readings. Wattmorgen uses the name, rated power, orientation and tilt to build a starting profile.",
  "PV-Messquelle verbinden": "Connect a PV data source",
  "Moduldaten": "Module details",
  "Wechselrichtergrenze (optional)": "Inverter limit (optional)",
  "PV-Messwerte zuordnen (optional)": "Assign PV readings (optional)",
  "Messwerte nach Tag filtern (optional)": "Filter readings by tag (optional)",
  "Aus sonnigen Abschnitten deiner PV-Messungen lernt Wattmorgen, wann ein String im Schatten liegt.": "Wattmorgen uses your PV readings from sunny periods to learn when a string is shaded.",
  "Lädt den Trainingsstatus …": "Loading training status…",
  "Neutraining wird angefordert …": "Requesting retraining…",
  "Das Training verwendet die gespeicherten Einstellungen und übernimmt manuelle Schattenkorrekturen.": "Training uses the saved settings and keeps your manual shade corrections.",
  "Ordne mindestens einem PV-String eine Messreihe zu und speichere die Einstellungen, um ein Training zu starten.": "Assign a measurement series to at least one PV string and save your settings to enable training.",
  "Wähle das erste Datum, ab dem die Messwerte zu deiner heutigen Modulbelegung passen.": "Choose the first date when the readings match your current module layout.",
  "PV-Messdaten verwenden ab": "Use PV readings from",
  "Verfügbare PV-Messungen prüfen": "Check available PV readings",
  "Historisches Wetter fürs Training": "Historical weather for training",
  "Für den Einstieg empfehlen wir Satellitenstrahlung am Anlagenstandort. Sie hilft, Wolken und Schatten am Dach auseinanderzuhalten, besonders bei einem oder zwei Strings oder ähnlich ausgerichteten Modulflächen.": "We recommend starting with satellite irradiance at your PV site. It helps tell clouds from shade on the roof, especially with one or two strings or panels that face in similar directions.",
  "Passende Wetterdaten finden": "Find suitable weather data",
  "Empfohlene Wetterdaten fürs Schattentraining": "Recommended weather data for shade training",
  "Satellitenstrahlung am Anlagenstandort hilft, sonnige Messabschnitte zu erkennen. Die Empfehlung verwendet die automatische Satellitenauswahl zusammen mit ERA5. Wenn du sie übernimmst, trainiert Wattmorgen das Schattenprofil mit den gespeicherten PV-Messreihen neu.": "Satellite irradiance helps identify sunny periods at your PV site. The recommended settings use automatic satellite selection with ERA5. Applying them starts shade training with your saved PV measurement sources.",
  "Übernehmen und neu trainieren": "Apply and retrain",
  "Hinweis ausblenden": "Dismiss",
  "Speichert die Auswahl …": "Saving your choice…",
  "Die empfohlenen Wetterdaten sind bereits eingestellt.": "The recommended weather data is already selected.",
  "Ausstehende Trainingsprüfungen": "Pending training checks",
  "Schönwettertag melden": "Report a sunny day",
  "Geeignete PV-Messwerte aus dem gemeldeten Zeitraum bekommen beim Training mehr Gewicht. Prüfe die Änderung am Profil in der Vorschau.": "Training gives eligible PV readings from the reported period more weight. Preview the change to your shade profile before confirming.",
  "Geeignete Messwerte aus der Meldung zählen dreifach gegenüber vergleichbaren historischen Messwerten. Gibt es für denselben Kalendertag und dieselbe Sonnenzeit Meldungen aus mehreren Jahren, haben geeignete Messwerte aus dem jüngsten dieser Jahre Vorrang. Der Einfluss auf benachbarte Tage nimmt innerhalb einer Woche ab. Falsche Meldungen können das Profil verfälschen.": "Eligible readings from the report carry three times the weight of comparable historical readings. If reports from different years cover the same calendar day and solar time, eligible readings from the most recent year take precedence. The influence on nearby days fades within one week. Inaccurate reports can distort the profile.",
  "Eine Meldung für heute reicht bis zur letzten vollständigen Viertelstunde und lässt sich später verlängern. Eine Meldung für gestern umfasst den ganzen Tag.": "A report for today covers the time up to the last complete 15-minute interval. You can extend it later. A report for yesterday covers the whole day.",
  "Ich bestätige, dass es am Anlagenstandort im gemeldeten Zeitraum keine nennenswerte Bewölkung gab und dass weder Schnee auf den Modulen noch andere Störungen die PV-Leistung beeinträchtigt haben.": "I confirm that there was no significant cloud cover at the PV site during the reported period and that neither snow on the panels nor other disruptions affected PV output.",
  "Heute prüfen": "Preview today",
  "Gestern prüfen": "Preview yesterday",
  "Vergleich der Schattenprofile": "Compare shade profiles",
  "Vergleich der Profilkurven. Mit den Pfeiltasten Minuten auswählen.": "Compare the profile curves. Use the arrow keys to select a minute.",
  "Bisheriges Schönwetterprofil": "Current clear-sky profile",
  "Profil mit Meldung (Vorschau)": "Profile with report (preview)",
  "Für diese Dachfläche sind keine Messwerte abrufbar.": "No readings could be retrieved for this array.",
  "Die Vorschau schätzt die Änderung aus dem aktiven Profil und den Messwerten. Nach dem Bestätigen berechnet das Training das Jahresprofil neu.": "The preview estimates the change from the active profile and measured power. Once you confirm, training recalculates the annual profile.",
  "Meldung übernehmen": "Apply the report",
  "Kurven erneut laden": "Reload the curves",
  "Vorschau verwerfen": "Discard preview",
  "Lädt die Profilkurven …": "Loading the profile curves…",
  "Die Profilvorschau konnte nicht geladen werden.": "Could not load the profile preview.",
  "Die PV-Messwerte für die Vorschau konnten nicht geladen werden.": "Could not load the PV readings for the preview.",
  "Die Vorschau ist nicht mehr aktuell. Wähle den Tag erneut.": "The preview is out of date. Select the day again.",
  "Größte Änderung in dieser Vorschau": "Largest change in this preview",
  "Änderung": "Change",
  "Die Profilkurven sind in dieser Vorschau deckungsgleich.": "The two profile curves are identical in this preview.",
  "Für diesen Zeitraum liegen keine geeigneten Messwerte vor.": "There are no suitable readings for this period.",
  "Für die Bestätigung braucht die Vorschau geeignete PV-Messwerte.": "The preview needs suitable PV readings before you can confirm.",
  "{count} geeignete Viertelstunden": "{count} usable 15-minute intervals",
  "Gemeldete Schönwettertage": "Reported sunny days",
  "Ganzer Tag": "Whole day",
  "Gemeldet bis {time}": "Reported until {time}",
  "Bis {time}": "Until {time}",
  "{count} Viertelstunden im Training": "{count} 15-minute intervals used in training",
  "Auswertung ausstehend": "Awaiting training",
  "Wartet auf Messwerte aus dem Archiv": "Waiting for archived measurements",
  "Gespeicherte Schönwettermeldungen sind beschädigt. Prüfe die Datei clear-reports.json.": "Saved clear-day reports are damaged. Check clear-reports.json.",
  "Kurve ansehen": "View curve",
  "Meldung zurücknehmen": "Withdraw report",
  "Speichert die Meldung …": "Saving the report…",
  "Schönwettermeldung gespeichert. Neutraining eingeplant.": "Sunny day report saved. Retraining is queued.",
  "Diese Meldung ist schon gespeichert.": "This report is already saved.",
  "Meldung zurückgenommen. Neutraining eingeplant.": "Report withdrawn. Retraining is queued.",
  "Für diesen Tag ist keine Meldung gespeichert.": "There is no report for this day.",
  "Die blaue Linie zeigt PV-Messwerte aus dem gemeldeten Zeitraum.": "The blue line shows PV readings from the reported period.",
  "Für diesen String liegen im gemeldeten Zeitraum keine PV-Messwerte vor.": "This string has no PV readings for the reported period.",
  "Die PV-Messwerte für den gemeldeten Tag konnten nicht geladen werden.": "PV readings for the reported day could not be loaded.",
  "Ungültiges Datum der Schönwettermeldung.": "The sunny day report date is invalid.",
  "Wähle heute oder gestern für die Schönwettermeldung.": "Choose today or yesterday for the sunny day report.",
  "Bestätige die Wetterbedingungen für den gewählten Tag.": "Confirm the weather conditions for the selected day.",
  "Für heute ist noch keine vollständige Viertelstunde vergangen.": "Today has no complete 15-minute interval yet.",
  "Der gemeldete Tag liegt vor dem Beginn der PV-Historie.": "The reported day is before the start of the PV measurement history.",
  "Schönwettermeldung konnte nicht gespeichert werden.": "Could not save the sunny day report.",
  "Wartet auf erneute Prüfung": "Waiting for another check",
  "Versuche": "Attempts",
  "Keine bestätigten Sonnenfenster": "No confirmed sunny periods",
  "Bestätigte Viertelstunden": "Confirmed 15-minute periods",
  "Nächste Prüfung": "Next check",
  "Wetterquellen fürs Training einstellen": "Configure training weather sources",
  "Wetterarchiv verwenden (ERA5)": "Use weather archive (ERA5)",
  "Gespeicherte Konfiguration ist beschädigt. Prüfe die Einstellungen und speichere sie erneut.": "The saved configuration is damaged. Check your settings and save them again.",
  "Gespeicherte Konfiguration konnte nicht gelesen werden.": "The saved configuration could not be read.",
  "Schreibtest fehlgeschlagen": "Write test failed",
  "Zusatzexport": "Custom export",
  "Standardausgabe": "Standard output",
  "Prognosedienst wird neu gestartet": "Forecast worker is restarting",
  "Schattenprofil teilweise gelernt. Fehlende Strings verwenden das Startprofil.": "Some strings use the learned shade profile. The other strings use the calculated profile.",
  "Zusätzliche Wetterdaten": "Additional weather data",
  "Keine zusätzlichen Wetterdaten": "No additional weather data",
  "Zum Schattentraining": "Go to shade training",
  "Bereit zum Trainieren.": "Ready to train.",
  "Zum Trainieren brauchst du eine gespeicherte PV-Messreihe.": "Training requires a saved PV measurement series.",
  "Wähle, welche Wetterdaten Wattmorgen für deine PV-Prognose verwendet.": "Choose the weather data Wattmorgen uses for your PV forecast.",
  "Erweiterte Prognoseoptionen": "Advanced forecast settings",
  "Das Schönwetterprofil zeigt das Leistungspotenzial bei klarem Himmel. Hier stellst du den Zeitraum dafür, die Abstände der Ausgabepunkte und die Prognosespanne ein.": "The clear-sky profile shows potential power under clear skies. Set its horizon, the output intervals and the forecast band here.",
  "Sende PV-Prognosen an deine Hausautomation, etwa Home Assistant oder openHAB. Dafür brauchst du einen erreichbaren MQTT-Broker.": "Send PV forecasts to home automation systems such as Home Assistant or openHAB. Wattmorgen needs a connection to an MQTT broker.",
  "Debug-Protokoll": "Debug log",
  "Aufbewahrung (Tage)": "Retention (days)",
  "Zeigt die Vorgänge rund um Datenabruf, Training, Prognose und Ausgabe. Die Aufbewahrungsdauer gilt für alle gespeicherten Einträge.": "Review data retrieval, training, forecasting and publishing. The retention period applies to all saved entries.",
  "Protokollierung aktivieren": "Enable logging",
  "Protokolleinstellungen speichern": "Save log settings",
  "Protokoll aktualisieren": "Refresh log",
  "Original herunterladen": "Download original",
  "Anonymisiert herunterladen": "Download anonymized log",
  "Protokolleinträge": "Log entries",
  "Protokoll filtern": "Filter log",
  "Alles": "All",
  "Warnung": "Warning",
  "Fehler": "Error",
  "Keine Einträge für diese Protokollstufe.": "No entries at this level.",
  "Ungültige Protokollstufe.": "Invalid log level.",
  "Ältere Einträge laden": "Load older entries",
  "Noch keine Protokolleinträge.": "No log entries yet.",
  "Protokolleinstellungen gespeichert.": "Log settings saved.",
  "Debug-Protokoll nicht verfügbar.": "Debug log is unavailable.",
  "Debug-Protokoll: Aufbewahrung zwischen 1 und 365 Tagen einstellen.": "Set debug log retention to between 1 and 365 days.",
  "Standort": "Location",
  "Schattenkorrektur": "Shade corrections",
  "Historie": "History",
  "Für das Training einem PV-String eine Messreihe zuordnen.": "Assign a power measurement to a PV string to enable training.",
  "Wetterstation für das Schattentraining": "Weather station for shade training",
  "Eigene Wetterkette": "Custom weather chain",
  "Kurzfristig": "Short range",
  "Mittelfristig": "Medium range",
  "Langfristig": "Long range",
  "Kostenpflichtig": "Paid",
  "Kachelmannwetter API-Schlüssel": "Kachelmannwetter API key",
  "Gespeicherten Schlüssel entfernen": "Remove saved API key",
  "Kachelmannwetter API-Standorte und Schlüssel verwalten": "Manage Kachelmannwetter API locations and keys",
  "Wettermodellvergleich aktivieren": "Enable weather model benchmarking",
  "Tipp": "Tip",
  "Zur Einstellung": "Go to setting",
  "Aktiviere den Wettermodellvergleich, um anhand deiner PV-Messwerte zu sehen, welches Modell für den eingestellten Wetterstandort besser passt.": "Enable weather model benchmarking to see which model fits your selected weather location better, based on your PV measurements.",
  "Kachelmannwetter Premium · Kostenpflichtig": "Kachelmannwetter Premium · Paid",
  "Der Vergleich der frei verfügbaren Modelle startet ohne API-Schlüssel. Trage einen Schlüssel ein, wenn Kachelmannwetter teilnehmen soll.": "The benchmark runs for freely available models without an API key. Enter a key to include Kachelmannwetter.",
  "Wettermodellvergleich": "Weather model benchmark",
  "Vergleicht die Wetterprognosen mit den Messwerten der Gesamtanlage.": "Compares weather forecasts with measured system output.",
  "Top 5 der Gesamtanlage · gesamter Aufzeichnungszeitraum": "Whole-system top 5 · entire recorded period",
  "Rangliste ansehen": "View ranking",
  "Aktiviere den Wettermodellvergleich in den Prognose-Einstellungen.": "Enable weather model benchmarking in Forecast settings.",
  "Wattmorgen unterstützen": "Support Wattmorgen",
  "Wenn dir Wattmorgen hilft, deine PV-Erzeugung besser einzuschätzen und ohne kostenpflichtigen Prognosedienst auszukommen, freue ich mich über eine kleine Spende. Damit unterstützt du mich bei der Weiterentwicklung. Danke!": "If Wattmorgen helps you estimate your solar generation and do without a paid forecasting service, I’d appreciate a small donation. It helps me keep developing Wattmorgen. Thank you!",
  "Über PayPal spenden": "Donate via PayPal",
  "Rang": "Rank",
  "Sortieren nach": "Sort by",
  "Gesamtwertung": "Overall score",
  "Ertragsgenauigkeit": "Yield accuracy",
  "Spitzen- und Einbruchserkennung": "Peak and dip detection",
  "Gewichtung der Ertragsgenauigkeit (%)": "Yield accuracy weight (%)",
  "Spitzen- und Einbruchserkennung zählt zu {weight}.": "Peak and dip detection accounts for {weight}.",
  "Zeittoleranz für Spitzen und Einbrüche (Minuten)": "Peak and dip timing tolerance (minutes)",
  "Keine Wertung": "No score available",
  "Für diese Sortierung gibt es noch keine Wertungen.": "There are no scores for this sort order yet.",
  "1 vergleichbarer Tag": "1 comparable day",
  "{count} vergleichbare Tage": "{count} comparable days",
  "Rangliste wird geladen …": "Loading rankings …",
  "Wähle „Speichern und starten“, damit Wattmorgen Vergleichsdaten sammelt.": "Choose Save and start to let Wattmorgen collect benchmark data.",
  "Die Rangliste ist vorübergehend nicht verfügbar.": "The rankings are temporarily unavailable.",
  "Eine erste Rangliste ist frühestens am {date} möglich.": "The earliest possible date for the first rankings is {date}.",
  "Für die erste Rangliste braucht Wattmorgen genügend Prognosen und PV-Messwerte für denselben abgeschlossenen Tag.": "Wattmorgen needs enough forecasts and solar measurements from the same completed day to rank the models.",
  "Weitere Auswertungen nach Zeitraum findest du im Grafana-Prognosedashboard.": "The Grafana forecast dashboard shows rankings for individual time periods.",
  "Wattmorgen bevorzugt Kurzfrist vor Mittelfrist vor Langfrist. Jedes Modell übernimmt, sobald für einen künftigen Zeitpunkt Daten vorliegen. Du kannst dasselbe Modell mehrfach wählen.": "Wattmorgen prioritises short range, then medium range, then long range. Each model takes over when it has data for a future interval. You can select the same model more than once.",
  "API-Schlüssel, Standort oder Abonnement prüfen": "Check the API key, registered location and subscription",
  "Wetterpunkt im API-Abo prüfen": "Check the weather point registered with the API subscription",
  "API-Abruflimit erreicht": "API request limit reached",
  "Für den Wettermodellvergleich braucht jeder PV-String eine Messreihe.": "Weather model benchmarking requires a measurement series for each PV string.",
  "Kachelmannwetter: API-Schlüssel, Standort oder Abonnement prüfen.": "Kachelmannwetter: check the API key, registered location and subscription.",
  "Ungültiger Kachelmannwetter API-Schlüssel": "Invalid Kachelmannwetter API key",
  "Ungültige Wettermodellkette": "Invalid weather model chain",
  "Unbekanntes Modell in der Wettermodellkette": "Unknown model in the weather model chain",
  "Wattmorgen ruft Wetterdaten zum erwarteten Veröffentlichungszeitpunkt ab. Bei Verzögerungen oder Fehlern versucht es den Abruf erneut.": "Wattmorgen requests weather data near the expected publication time. It retries when a run is delayed or a request fails.",
  "Laufintervall": "Run interval",
  "Historische Wetterquelle": "Historical weather source",
  "Wetterarchiv": "Weather archive",
  "DWD-Station": "DWD station",
  "Eigene Stations-CSV": "Custom station CSV",
  "DWD-Stationsnummer": "DWD station ID",
  "Stationsdatei": "Station file",
  "Stationen in der Nähe suchen": "Find nearby stations",
  "Stationen in der Nähe": "Nearby stations",
  "Stationshistorie prüfen": "Check station history",
  "Stationshistorie wird geprüft …": "Checking station history…",
  "Tage mit verwertbaren Stationsdaten im PV-Zeitraum": "Days with usable station readings in the PV period",
  "Keine geeigneten Stationsdaten im PV-Zeitraum gefunden.": "No suitable station readings found in the PV period.",
  "Empfehlungen berücksichtigen Entfernung und Höhenunterschied.": "Recommendations account for distance and the elevation difference.",
  "Keine Station mit ähnlicher Höhenlage gefunden. Eine eigene Stations-CSV ist möglich.": "No station found at a similar elevation. You can use a custom station CSV.",
  "Globalstrahlung": "Global horizontal irradiance",
  "Diffusstrahlung": "Diffuse horizontal irradiance",
  "Lufttemperatur": "Air temperature",
  "Windgeschwindigkeit": "Wind speed",
  "Messwerte": "readings",
  "Temperaturkoeffizient (%/°C)": "Power temperature coefficient (%/°C)",
  "Stationsdatei fehlt unter /state/weather-stations.": "Station file missing in /state/weather-stations.",
  "Stations-CSV braucht time und mindestens eine Wettermessspalte.": "Station CSV requires time and at least one weather column.",
  "Stationszeit braucht ISO 8601 mit UTC oder Zeitversatz.": "Station timestamps must use ISO 8601 with UTC or an offset.",
  "Stationszeitpunkte müssen eindeutig sein.": "Station timestamps must be unique.",
  "DWD-Stationsarchiv konnte nicht gelesen werden.": "The DWD station archive could not be read.",
  "Ungültige Zeitzone für die Stationssuche.": "Invalid time zone for the station search.",
  "DWD-Stationsnummer muss numerisch sein.": "The DWD station ID must be numeric.",
  "Für die Stationsdatei einen einfachen CSV-Dateinamen angeben.": "Enter a plain CSV filename for the station file.",
  "Wattmorgen einrichten": "Set up Wattmorgen",
  "Lädt den Dienststatus …": "Loading service status…",
  "Fortschritt des Schattenprofiltrainings": "Shade profile training progress",
  "Fortschritt im aktuellen Trainingsschritt": "Progress within the current training stage",
  "Schritt": "Stage",
  "gesamt": "overall",
  "Daten": "Data",
  "PV-Viertelstundenwerte laden": "Loading PV quarter-hour readings",
  "Historisches Wetter laden": "Loading historical weather",
  "Stationsmessungen laden": "Loading weather station readings",
  "Gespeicherten Geländehorizont verwenden": "Applying the saved terrain horizon",
  "PV-Minutenwerte und Kalibrierung": "Loading minute readings and calibrating",
  "Schattenprofile je String berechnen": "Building the shade profile for each string",
  "Satellitenarchiv": "Satellite archive",
  "CSV-Datei": "CSV file",
  "PV-Messwerte": "PV measurements",
  "Direkteinstrahlung": "Direct irradiance",
  "MeteoSchweiz": "MeteoSwiss",
  "Anlagenstandort": "System location",
  "Breitengrad": "Latitude",
  "Längengrad": "Longitude",
  "Höhe (m)": "Elevation (m)",
  "Zeitzone": "Time zone",
  "Geländehorizont (optional)": "Terrain horizon (optional)",
  "PVGIS liefert den Höhenwinkel des umliegenden Geländes. Wattmorgen berücksichtigt damit, wann Hügel oder Berge direktes Sonnenlicht abschirmen. Für Bäume und Gebäude stehen das Schattentraining und manuelle Korrekturen zur Verfügung.": "PVGIS provides the angle of the surrounding terrain above the horizon. Wattmorgen accounts for hills or mountains when they block direct sunlight. Use shade training or manual corrections for trees and buildings.",
  "Horizont von PVGIS abrufen": "Fetch horizon from PVGIS",
  "Horizont entfernen": "Remove horizon",
  "Norden": "North",
  "Osten": "East",
  "Süden": "South",
  "Westen": "West",
  "Höchster Punkt": "Highest point",
  "Azimut": "azimuth",
  "Ruft den Geländehorizont von PVGIS ab …": "Fetching terrain horizon from PVGIS …",
  "Die Anlagenkoordinaten wurden geändert. Ohne neuen Abruf wird das Geländeprofil beim Speichern entfernt.": "The system coordinates changed. Fetch a new horizon to use terrain shading at the new location. Saving now removes the old profile.",
  "Das gespeicherte Geländeprofil ist aktiv.": "The saved terrain profile is active.",
  "Die Geländekorrektur ist ausgeschaltet.": "Terrain shading is off.",
  "PVGIS hat kein Geländeprofil für diese Koordinaten geliefert.": "PVGIS did not return a terrain profile for these coordinates.",
  "Geländeprofil abgerufen. Speichere die Einstellungen, um es zu verwenden.": "Terrain profile fetched. Save settings to use it.",
  "Geländeprofil entfernt. Speichere die Einstellungen, um die Geländekorrektur auszuschalten.": "Terrain profile removed. Save settings to turn terrain shading off.",
  "PVGIS-Geländehorizont derzeit nicht verfügbar.": "The PVGIS terrain horizon is currently unavailable.",
  "Der Geländehorizont wird noch abgerufen.": "The terrain horizon is still loading.",
  "Abweichenden Wetterpunkt verwenden": "Use a different weather grid point",
  "Wetterdaten prüfen": "Check weather data",
  "Wetterpunkt übernehmen": "Use suggested weather point",
  "Daten verfügbar": "Data available",
  "Kein Modellgitter am Wetterpunkt": "Outside the model grid",
  "Unvollständige Wetterdaten": "Incomplete weather data",
  "Wetterdienst nicht erreichbar": "Weather provider unavailable",
  "Prüft die Wetterdaten …": "Checking weather data …",
  "Erstes verfügbares Modell": "First available model",
  "Ländervorauswahl": "Country presets",
  "Weitere Auswahl": "Other choices",
  "Empfohlen": "Recommended",
  "Modellstart alle": "Model run every",
  "Modellraster": "Model grid",
  "Mitglieder": "members",
  "Ohne Ensemble in Wattmorgen": "No ensemble in Wattmorgen",
  "Aktuelle Auswahl": "Current selection",
  "Bis zu": "Up to",
  "Zeitauflösung": "Time resolution",
  "Ein Länderprofil verwendet je Zeitpunkt das erste Modell mit vollständigen Wetterdaten.": "Each country preset uses the first model with complete weather data at each forecast time.",
  "Der Container prüft alle 10 Minuten auf neue Wetterdaten.": "The container checks for new weather data every 10 minutes.",
  "Geprüfter Wetterpunkt in der Nähe": "Verified nearby weather point",
  "Wetterdaten konnten gerade nicht geprüft werden.": "Weather data could not be checked right now.",
  "Breitengrad, Längengrad und Höhe des Wetterpunkts angeben.": "Enter the latitude, longitude and elevation of the weather point.",
  "Die gewählten Wettermodelle liefern an diesem Punkt keine vollständigen PV-Wetterdaten.": "The selected models do not provide complete PV weather data at this point.",
  "Unbekanntes Wettermodell oder ungültiger Wetterpunkt": "Unknown weather model or invalid weather point",
  "InfluxDB-Messquelle": "InfluxDB measurement source",
  "Benutzer": "Username",
  "Kennwort": "Password",
  "Organisation (Name oder ID)": "Organisation (name or ID)",
  "Messdaten ab": "Measurements from",
  "InfluxDB-Auswahl aktualisieren": "Refresh InfluxDB options",
  "PV-Strings": "PV strings",
  "String hinzufügen": "Add string",
  "Prognose": "Forecast",
  "PV-Prognose": "PV forecast",
  "Prognose-Einstellungen": "Forecast settings",
  "Aktualisieren": "Refresh",
  "Heute": "Today",
  "Morgen": "Tomorrow",
  "Übermorgen": "Day after tomorrow",
  "Gesamtanlage": "Whole system",
  "Kurven": "Curves",
  "Uhrzeit in der PV-Prognose": "Time in the PV forecast",
  "Zeige auf die Kurve, tippe darauf oder wähle mit den Pfeiltasten einen Zeitpunkt.": "Point at the chart, tap it or use the arrow keys to select a time.",
  "Standorteinstellungen öffnen": "Open location settings",
  "PV-String-Einstellungen öffnen": "Open PV string settings",
  "Wähle eine gespeicherte Dachfläche und einen verfügbaren Tag.": "Select a saved array and an available day.",
  "InfluxDB-Einstellungen öffnen": "Open InfluxDB settings",
  "Prognose-Einstellungen öffnen": "Open forecast settings",
  "Lädt Prognosedaten …": "Loading forecast data …",
  "Speichere zuerst den Standort, mindestens eine Dachfläche und das InfluxDB-Ausgabeziel.": "Save the site, at least one array and the InfluxDB output first.",
  "Prüfe die gespeicherten Einstellungen und speichere sie erneut.": "Check the saved settings and save them again.",
  "Die Prognosen konnten nicht aus der InfluxDB-Ausgabe gelesen werden. Prüfe die Verbindung unter InfluxDB.": "Could not read forecasts from the InfluxDB output. Check the connection under InfluxDB.",
  "Prognosedaten konnten nicht geladen werden. Versuche es erneut.": "Could not load forecast data. Try again.",
  "Für diesen Tag sind noch keine Prognosedaten verfügbar.": "No forecast data is available for this day yet.",
  "Dieser Tag liegt außerhalb des eingestellten Prognosezeitraums.": "This day is outside the configured forecast horizon.",
  "Dieser Tag liegt außerhalb des eingestellten Wetterzeitraums.": "This day is outside the configured weather forecast horizon.",
  "Wähle mindestens eine Kurve aus.": "Select at least one curve.",
  "Für die ausgewählten Kurven liegen an diesem Tag keine Daten vor.": "The selected curves have no data for this day.",
  "Für diesen Tag fehlen Daten zu folgenden Kurven": "Curves with no data for this day",
  "Schönwetter · weitere Tage": "Clear sky · days ahead",
  "Schönwetterauflösung": "Clear-sky interval",
  "Wetter · weitere Tage": "Weather · days ahead",
  "Wettermodell": "Weather model",
  "Unteres Perzentil (%)": "Lower percentile (%)",
  "Ausgaberaster Wetter": "Weather output interval",
  "Automatisch · RUC → D2 → EU → Global": "Automatic · RUC → D2 → EU → Global",
  "Automatisch · ICON-D2 → EU": "Automatic · ICON-D2 → EU",
  "5 Minuten": "5 minutes",
  "15 Minuten": "15 minutes",
  "30 Minuten": "30 minutes",
  "60 Minuten": "60 minutes",
  "InfluxDB-Ausgabe": "InfluxDB output",
  "MQTT-Ausgabe": "MQTT output",
  "Anleitung": "Guide",
  "Home Assistant einrichten": "Home Assistant setup",
  "openHAB einrichten": "openHAB setup",
  "Vorlagen für die Hausautomation": "Home automation templates",
  "Die ZIP-Datei übernimmt die ausgewählten Topics, Dachflächen und die Zugangsdaten des MQTT-Brokers.": "The ZIP includes the selected topics, arrays and MQTT broker credentials.",
  "Ungültige Anlagenzeitzone": "Invalid site time zone",
  "MQTT-Broker als mqtt://host:1883 oder mqtts://host:8883 angeben": "Enter the MQTT broker as mqtt://host:1883 or mqtts://host:8883",
  "Keine MQTT-Topics für den Export ausgewählt.": "Select at least one MQTT topic to export.",
  "Home Assistant herunterladen": "Download Home Assistant template",
  "openHAB herunterladen": "Download openHAB template",
  "Vorlage konnte nicht heruntergeladen werden.": "Could not download the template.",
  "Smart-Home-Vorlage gerade nicht verfügbar.": "Home automation template is currently unavailable.",
  "Ungültige MQTT-Dachfläche": "Invalid MQTT array",
  "MQTT-Topic-Präfix: Buchstaben, Zahlen, Punkt, Unterstrich, Bindestrich und Schrägstrich verwenden": "MQTT topic prefix can use letters, digits, dots, underscores, hyphens and slashes",
  "Wattmorgen veröffentlicht aktuelle Werte und Prognosereihen je PV-String und für die Gesamtanlage als JSON.": "Wattmorgen publishes live readings and forecast series as JSON for each PV string and the whole installation.",
  "MQTT-Ausgabe aktivieren": "Enable MQTT output",
  "MQTT-Broker": "MQTT broker",
  "MQTT-Benutzer": "MQTT username",
  "MQTT-Kennwort": "MQTT password",
  "MQTT-Topic-Präfix": "MQTT topic prefix",
  "MQTT-Aktualisierungsintervall": "MQTT refresh interval",
  "1 Minute": "1 minute",
  "1 Stunde": "1 hour",
  "MQTT-Topics": "MQTT topics",
  "Normale Prognose (empfohlen)": "Standard forecast (recommended)",
  "Prognose mit WR-Livekorrektur": "Forecast with live inverter correction",
  "MQTT-Prognoseauswahl": "MQTT forecast selection",
  "Wattmorgen sendet in jedem Intervall alle ausgewählten Topics für die angehakten Dachflächen.": "Wattmorgen sends every selected topic for the checked arrays at each interval.",
  "Alle im Reiter auswählen": "Select all in this tab",
  "Alle im Reiter abwählen": "Deselect all in this tab",
  "Standardwerte": "Restore defaults",
  "Standard-Topics ausgewählt. Speichere die Einstellungen, um die Auswahl zu übernehmen.": "Default topics selected. Save the settings to apply the selection.",
  "Home Assistant Discovery-Präfix": "Home Assistant discovery prefix",
  "MQTT-Verbindung testen": "Test MQTT connection",
  "Prüft die MQTT-Verbindung …": "Checking MQTT connection …",
  "MQTT-Broker erreichbar. Anmeldung erfolgreich.": "MQTT broker reachable. Connection accepted.",
  "Keine Verbindung zum MQTT-Broker": "Could not connect to the MQTT broker",
  "Eigene Verbindung für die Prognosedaten": "Separate forecast connection",
  "Zieldatenbanken aktualisieren": "Refresh destination databases",
  "Zieldatenbank": "Destination database",
  "Ausgabeformat": "Output format",
  "Benutzerdefiniert": "Custom",
  "Eigene Verbindung für den zusätzlichen Export": "Separate export connection",
  "Aufbewahrungsregel": "Retention policy",
  "Aufbewahrung neuer Regel (Tage)": "New policy retention (days)",
  "Umfang": "Export scope",
  "Gesamtanlage und Strings": "Whole system and strings",
  "Nur Gesamtanlage": "Whole system only",
  "Nur Strings": "Strings only",
  "Leistung": "Power",
  "Energie": "Energy",
  "Tag-Namen": "Tag names",
  "Dachfläche": "Array or string",
  "Reihe / Modell": "Series / model",
  "Vorlauf": "Lead time",
  "Auswahl aus InfluxDB aktualisieren": "Refresh export options",
  "Schreibtest": "Test writing",
  "Daten und Abfragen ansehen": "Preview data and queries",
  "Grafana-Dashboard herunterladen": "Download Grafana dashboard",
  "Grafana-Paket mit Datenquelle herunterladen": "Download Grafana package with data source",
  "Das Grafana-Paket verwendet das gespeicherte InfluxDB-Ausgabeziel samt Zugangsdaten.": "The Grafana package includes the saved InfluxDB output connection and its credentials.",
  "Historie prüfen": "Check measurement history",
  "Speichern und starten": "Save and start",
  "Schattenprofil korrigieren": "Edit shade profile",
  "PV-String": "PV string",
  "Kalendertag": "Calendar day",
  "Schönwetterprofil und korrigierte Leistung im Tagesverlauf. Mit den Pfeiltasten Minuten auswählen.": "Clear-sky and corrected power throughout the day. Use the arrow keys to select a minute.",
  "Schönwetterprofil": "Clear-sky profile",
  "Mit Korrektur": "With correction",
  "Einzelkorrektur für den gewählten Kalendertag": "Single-day correction",
  "Messpunkt hinzufügen": "Add data point",
  "Mehrere Tage korrigieren": "Edit a date range",
  "Schattenzeitraum hinzufügen": "Add shade period",
  "Korrekturen speichern": "Save corrections",
  "Schattenprofil neu trainieren": "Retrain shade profile",
  "Stringname": "String name",
  "Pflichtangaben zur Modulfläche": "Required array specifications",
  "Modulleistung (kWp)": "Rated DC power (kWp)",
  "Ausrichtung": "Azimuth",
  "Neigung": "Tilt",
  "Ausrichtung (°)": "Azimuth (°)",
  "180 für Süd": "180 for south",
  "Neigung (°)": "Tilt (°)",
  "0 für flach": "0 for flat",
  "AC-Leistungsgrenze": "AC power limit",
  "Wechselrichtername": "Inverter name",
  "Gleicher Name für gemeinsame Grenze": "Same name for a shared limit",
  "AC-Leistungsgrenze (W)": "AC power limit (W)",
  "Messreihe für Training und Livekorrektur": "Measurements for training and live correction",
  "Datenbank": "Database",
  "Messreihe": "Measurement",
  "Leistungsfeld": "Power field",
  "Einheit": "Unit",
  "Optionaler Tag-Filter": "Optional tag filter",
  "Tag-Schlüssel": "Tag key",
  "Tag-Wert": "Tag value",
  "String entfernen": "Remove string",
  "Gespeichert": "Saved",
  "Anfrage fehlgeschlagen": "Request failed",
  "Auswählen": "Select",
  "Alle Werte": "All values",
  "Diese Messreihe hat keine numerischen Felder.": "This measurement has no numeric fields.",
  "Mindestens ein String muss eingerichtet sein.": "Configure at least one string.",
  "Zuerst die InfluxDB-Adresse eingeben.": "Enter the InfluxDB server URL first.",
  "Lädt Datenbanken aus InfluxDB …": "Loading InfluxDB databases…",
  "InfluxDB-Auswahl aktualisiert.": "InfluxDB options updated.",
  "Der Zugang meldet keine Datenbanken.": "This connection returned no databases.",
  "Ausgeben": "Export",
  "Zuerst die InfluxDB-Adresse für das Prognoseziel eingeben.": "Enter the forecast database server URL first.",
  "Schreibtest erfolgreich": "Write test passed",
  "vorhandene Laufzeit": "existing retention",
  "Prüft Moduldaten und ausgewählte Messreihen …": "Checking module data and selected measurements…",
  "Berechnetes Startprofil": "Calculated initial profile",
  "Startprofil mit Nachlernen": "Initial profile with ongoing learning",
  "Messquelle nicht erreichbar": "Measurement source unavailable",
  "Gespeichert. Der Prognosedienst übernimmt die Einrichtung.": "Saved. The forecast service is applying the settings.",
  "Einrichtung geprüft.": "Settings checked.",
  "Gelernt": "Learned",
  "Berechnet": "Calculated",
  "Manuell korrigiert": "Manually corrected",
  "Ohne Korrektur": "Uncorrected",
  "Leistung (W)": "Power (W)",
  "Zwischenpunkt": "Intermediate point",
  "Zwischenpunkt an beiden Tagen entfernen": "Remove this point from both days",
  "Erster Tag": "First day",
  "Letzter Tag": "Last day",
  "Datum": "Date",
  "Schattenbeginn": "Shade begins",
  "Schattenende": "Shade ends",
  "Zeitraum entfernen": "Remove period",
  "Uhrzeit": "Time",
  "Tag": "Day",
  "Schönwetter": "Clear sky",
  "Neu (W)": "Corrected power (W)",
  "Messpunkt entfernen": "Remove data point",
  "Gespeichert. Die Prognose wird neu berechnet.": "Saved. Recalculating the forecast.",
  "Ungespeicherte Korrekturen verwerfen?": "Discard unsaved corrections?",
  "Lade Schattenprofil …": "Loading shade profile…",
  "Zuerst einen PV-String speichern.": "Save a PV string first.",
  "Neutraining eingeplant.": "Retraining queued.",
  "Ersttraining": "Initial training",
  "Training fehlgeschlagen": "Training failed",
  "Dienststatus vorübergehend nicht verfügbar.": "Service status is temporarily unavailable.",
  "Schattenprofil geladen": "Shade profile loaded",
  "Berechnetes Startprofil aktiv": "Calculated initial profile active",
  "Einrichtung offen": "Setup required",
  "Prognosedienst läuft": "Forecast service running",
  "Einstellungen gespeichert. Prognosedienst übernimmt sie.": "Settings saved. The forecast service is applying them.",
  "Änderungen gespeichert. Schattentraining startet.": "Changes saved. Shade training is starting.",
  "Ensemble-Mittel ohne Livekorrektur": "Ensemble mean without live correction",
  "Ensemble-Mittel mit Livekorrektur": "Ensemble mean with live correction",
  "Tagesertrag je Prognosekurve": "Daily yield for each forecast curve",
  "Änderungen gespeichert. Das vorhandene Schattenprofil wird verwendet.": "Changes saved. The existing shade profile will be used.",
  "Änderungen gespeichert. Wattmorgen verwendet das berechnete Startprofil.": "Changes saved. Wattmorgen will use the calculated starting profile.",
  "Einstellungen unverändert.": "Settings are unchanged.",
  "Schattentraining eingeplant.": "Shade training is queued.",
  "Quellen für das Schattenprofil prüfen": "Checking shade profile sources",
  "Startprofil aktiv. Warte auf historische PV-Messwerte.": "Initial profile active. Waiting for historical PV measurements.",
  "Startprofil aktiv. Warte auf Messdaten im Wetterarchiv.": "Initial profile active. Waiting for data in the weather archive.",
  "Startprofil aktiv. Warte auf geeignete sonnige Messdaten.": "Initial profile active. Waiting for measurements from sunny periods.",
  "Sonnige Messfenster erkennen": "Finding sunny measurement periods",
  "Bestätigte Schönwettermeldung": "Confirmed sunny day report",
  "Schönwettermeldungen wurden während des Trainings geändert.": "Sunny day reports changed during training.",
  "Unverschattete Leistung je String kalibrieren": "Calibrating unshaded power for each string",
  "Satellitenstrahlung fehlt. Vorhandenes Schattenprofil bleibt aktiv.": "Satellite irradiance is unavailable. The current shade profile stays active.",
  "Minutenprofile und Schattenkanten berechnen": "Calculating minute profiles and shade transitions",
  "Schattenprofil aktuell. Keine neuen geeigneten Messfenster.": "Shade profile is up to date. No new qualifying measurements.",
  "Warte auf vollständige Messdaten für die nächste Trainingsprüfung.": "Waiting for complete measurements before checking again.",
  "Temperatur, Wind und Schnee": "Temperature, wind and snow",
  "Fertiges Schattenprofil speichern": "Saving the completed shade profile",
  "Schattenprofil fertig": "Shade profile ready",
  "PV-Prognose · Tagesertrag": "PV forecast · daily yield",
  "Wetterprognose ohne Livekorrektur": "Weather forecast without live correction",
  "Prognoseintervall": "Forecast interval",
  "Gemessene PV-Leistung": "Measured PV power",
  "Schönwetterpotenzial · Leistung": "Clear-sky potential · power",
  "Schönwetterpotenzial · Tagesertrag": "Clear-sky potential · daily yield",
  "Frühere Kurzfristprognosen": "Archived short-term forecasts",
  "Frühere Tagesprognosen": "Archived daily forecasts",
  "Gemessener Tagesertrag und Referenzprognose": "Measured daily yield and reference forecast",
  "Abweichung der Kurzfristprognose": "Short-term forecast error",
  "Abweichung beim Tagesertrag": "Daily yield forecast error",
  "Trainingsstatistik": "Training statistics",
  "PV-Leistung": "PV power",
  "Wetterprognose mit Livekorrektur": "Weather forecast with live correction",
  "Wetterprognose ohne Livekorrektur · Tagesertrag aus dem Wetterlauf": "Weather forecast without live correction · daily yield from the weather run",
  "Wetterprognose mit Livekorrektur · Frühere Läufe": "Weather forecast with live correction · past runs",
  "Wetterprognose ohne Livekorrektur · Frühere Tagesprognosen": "Weather forecast without live correction · past daily forecasts",
  "Untere Prognosegrenze": "Lower forecast bound",
  "Obere Prognosegrenze": "Upper forecast bound",
  "Gemessen": "Measured",
  "Berechnet (%)": "Calculated (%)",
  "Gelernt (%)": "Learned (%)",
  "Manuell korrigiert (%)": "Manually corrected (%)",
  "Aktuelle Wetterprognose": "Current weather forecast",
  "Schönwetterpotenzial": "Clear-sky potential",
  "Gemessener Tagesertrag": "Measured daily yield",
  "Prognose vom Vortag": "Forecast from the previous day",
  "15 Minuten Vorlauf": "15-minute lead time",
  "Bitte anmelden": "Sign in to continue",
  "Ungültige InfluxDB-Verbindung": "Invalid InfluxDB connection",
  "InfluxDB-URL mit http:// oder https:// angeben": "Enter an InfluxDB URL starting with http:// or https://.",
  "Unbekanntes Wettermodell": "Unknown weather model",
  "Unzulässige Zeitauflösung": "Unsupported time interval",
  "Bitte einen gespeicherten PV-String auswählen.": "Select a saved PV string.",
  "Für das Training zuerst mindestens eine PV-Messreihe zuordnen.": "Assign at least one PV measurement before training.",
  "Beide Randtage brauchen gleich viele Messpunkte": "Use the same number of points on both dates.",
  "Messpunkte an beiden Tagen nach Uhrzeit eintragen": "Enter points in time order on both dates.",
  "Schattenzeiträume desselben Strings dürfen sich nicht überschneiden": "Shade periods for the same string must not overlap.",
  "Ungültige String-Zuordnung": "Invalid string measurement mapping",
  "Für einen Tag-Filter Schlüssel und Wert auswählen": "Select both a tag key and a tag value.",
  "Ungültige Moduldaten": "Invalid module data",
  "IANA-Zeitzone und Messbeginn im Format JJJJ-MM-TT angeben": "Enter an IANA time zone and use YYYY-MM-DD for the measurement start date.",
  "Messbeginn muss in der Vergangenheit liegen": "The measurement start date must be in the past.",
  "Zwischen einem und 16 Strings einrichten": "Configure between one and 16 strings.",
  "Ungültiger PV-String": "Invalid PV string",
  "Ungültige String-ID. Kleinbuchstaben, Zahlen, - oder _ verwenden": "Invalid string ID. Use lowercase letters, digits, hyphens, or underscores.",
  "Die Leistungseinheit muss W oder kW sein": "Select W or kW as the power unit.",
  "String-IDs müssen eindeutig sein": "String IDs must be unique.",
  "Eine Messquelle ist mehreren Strings zugeordnet": "The same measurement source is assigned to multiple strings.",
  "Messbeginn für die zugeordneten Messreihen angeben": "Enter a start date for the selected measurement series.",
  "Ungültige InfluxDB-Messquelle": "Invalid InfluxDB measurement source",
  "InfluxDB-Verbindung für die gewählten Messreihen fehlt": "Configure an InfluxDB connection for the selected measurements.",
  "InfluxDB-Verbindung für die Prognoseausgabe angeben": "Configure an InfluxDB connection for forecast output.",
  "Für Prognosen eine separate Zieldatenbank verwenden": "Use a separate destination database for forecasts.",
  "InfluxDB-Version 1 oder 2 auswählen": "Select InfluxDB version 1 or 2.",
  "Ungültige Prognose-Einstellungen": "Invalid forecast settings",
  "Ungültige Ausgabe-Einstellungen": "Invalid output settings",
  "Unbekanntes Ausgabeformat": "Unknown output format",
  "Ungültige Auswahl für Strings oder Einheiten": "Invalid string or unit selection",
  "Tag-Namen der Ausgabe müssen eindeutig sein": "Output tag names must be unique.",
  "Unbekannte Messreihe in der Ausgabe": "Unknown measurement in the output configuration",
  "Ungültige Feldzuordnung": "Invalid field mapping",
  "Mindestens eine Datenreihe für die benutzerdefinierte Ausgabe auswählen": "Select at least one series for custom output.",
  "Für die Ausgabe in derselben Datenbank eine eigene Aufbewahrungsregel wählen": "Use a separate retention policy when exporting to the same database.",
  "Für den Export eine andere Datenbank als die Messquelle wählen": "Use a different database from the measurement source for export.",
  "Eine Liste mit Messpunkten ist erforderlich.": "Provide a list of data points.",
  "Jeder Messpunkt braucht eine Uhrzeit im Format HH:MM.": "Enter each point’s time in HH:MM format.",
  "Ungültige Schattenkorrekturen.": "Invalid shade corrections.",
  "Ungültige Schattenkorrekturen für den String.": "Invalid shade corrections for this string.",
  "Kalendertag im Format MM-TT erwartet.": "Enter a date in MM-DD format.",
  "Zeitraum im Format MM-TT angeben": "Enter the dates in MM-DD format.",
  "Bis zu 24 Schattenzeiträume je String angeben": "Use up to 24 shade periods per string.",
  "Ungültiger Schattenzeitraum": "Invalid shade period",
  "Für einen einzelnen Kalendertag die Korrekturpunkte verwenden": "Use single-day corrections for an individual date.",
  "Zwischen zwei und 24 Messpunkte je Randtag angeben": "Enter between two and 24 points on each boundary date.",
  "Keine bestätigten sonnigen SMA-Minuten": "No SMA minute readings passed the sunny-period checks.",
  "ungültiger Wert": "invalid value",
  "fehlt": "is required",
  "Zahl fehlt": "enter a number",
  "Wert außerhalb des zulässigen Bereichs": "value outside the allowed range",
  "ganze Zahl erwartet": "enter a whole number",
  "Reservierter oder leerer InfluxDB-Name": "reserved or empty InfluxDB name",
  "reservierter Messreihenname": "reserved measurement name",
};

const fieldHelp = {
  mqtt_enabled: ["Veröffentlicht die Standardwerte zusätzlich zu InfluxDB als einzelne JSON-Nachrichten und Tagesreihen.", "Publishes the standard values as individual JSON messages and daily series alongside InfluxDB."],
  mqtt_url: ["Broker-Adresse mit Port. Nutze mqtt:// für Klartext oder mqtts:// für TLS mit vertrauenswürdigem Serverzertifikat.", "Broker address with port. Use mqtt:// for plain MQTT or mqtts:// for TLS with a trusted server certificate."],
  mqtt_user: ["MQTT-Benutzer mit Schreibrechten für das gewählte Topic-Präfix und gegebenenfalls für Discovery.", "MQTT user with write access to the selected topic prefix and, if enabled, discovery topics."],
  mqtt_password: ["Kennwort des MQTT-Benutzers. Ein leeres Feld verwendet das gespeicherte Kennwort bei unverändertem Broker und Benutzer.", "Password for the MQTT user. Leave this blank to keep the saved password for the same broker and user."],
  mqtt_prefix: ["Basis aller Wattmorgen-Topics. Verwende pro Anlage ein eigenes Präfix, wenn mehrere Anlagen denselben Broker nutzen.", "Base of all Wattmorgen topics. Use a unique prefix for each site sharing the same broker."],
  mqtt_interval_minutes: ["Wattmorgen sendet alle ausgewählten Topics in diesem Abstand erneut, auch wenn ihre Werte gleich bleiben.", "Wattmorgen resends all selected topics this often, even when their values stay the same."],
  mqtt_home_assistant: ["Registriert die aktuellen Leistungs- und Ertragswerte automatisch als MQTT-Sensoren. Die JSON-Prognosereihen bleiben auf ihren eigenen Topics.", "Registers current power and yield values as MQTT sensors. JSON forecast series remain on their own topics."],
  mqtt_discovery_prefix: ["Discovery-Präfix aus der MQTT-Integration in Home Assistant. Die Voreinstellung ist homeassistant.", "Discovery prefix from the MQTT integration in Home Assistant. The default is homeassistant."],
  use_training_weather: ["Ruft historische Wetterdaten für den Anlagenstandort ab. Du kannst ERA5 allein, zusammen mit einer Station oder gar nicht verwenden.", "Fetches historical weather for the site. Use ERA5 on its own, with a station, or leave it disabled."],
  station_provider: ["Bei der Ersteinrichtung mit PV-Messreihe ist Satellitenstrahlung vorausgewählt. Hier kannst du stattdessen eine Wetterstation wählen oder zusätzliche Wetterdaten abschalten. ERA5 lässt sich unabhängig davon einstellen.", "Satellite irradiance is preselected when you first set up PV readings. You can choose a weather station or turn off additional observations. Set ERA5 separately."],
  satellite_mode: ["Automatik bevorzugt je Stunde die vollständiger abgedeckte Quelle und bei Gleichstand die feinere Auflösung. Mit eigener Reihenfolge bestimmst du die Priorität bei gleich vollständigen Quellen.", "Automatic selection prefers more complete hourly coverage and breaks ties by resolution. A custom order gives priority to your chosen source when coverage is equal."],
  satellite_first: ["Diese Quelle hat bei gleicher Abdeckung Vorrang. Lass die Ersatzquellen leer, um ausschließlich diese Quelle zu verwenden.", "This source takes priority when coverage is equal. Leave the fallbacks blank to use only this source."],
  satellite_second: ["Optionale Ersatzquelle für Stunden, die die bevorzugte Quelle nicht vollständig abdeckt.", "Optional fallback for hours that are not fully covered by the preferred source."],
  satellite_third: ["Optionale weitere Ersatzquelle für Lücken in beiden zuvor ausgewählten Quellen.", "Optional second fallback for gaps in both of the previous sources."],
  station_id: ["Kennung der Station im gewählten Messnetz. Beispiele sind 05906 für DWD, 105 für GeoSphere Austria und BER für MeteoSchweiz.", "Station ID in the selected network. Examples are 05906 for DWD, 105 for GeoSphere Austria and BER for MeteoSwiss."],
  station_file: ["CSV-Name im Ordner /state/weather-stations. Zeitstempel bilden die Messmitte ab und benötigen UTC oder einen Zeitversatz.", "CSV filename in /state/weather-stations. Timestamps represent the middle of the observation interval and require UTC or an offset."],
  station_choice: ["Wähle anhand von Entfernung, Höhenlage und Messzeitraum. Prüfe anschließend die Stationshistorie.", "Choose by distance, elevation and measurement dates. Then check station history."],
  temperature_coefficient_pct: ["Änderung der Modulleistung pro Grad Zelltemperatur laut Datenblatt. Leer verwendet −0,4 %/°C.", "Change in module power per degree of cell temperature from the datasheet. Blank uses −0.4%/°C."],
  latitude: ["Breitengrad der Anlage in Dezimalgrad. Bestimmt Sonnenstand und Einstrahlung am Dach.", "System latitude in decimal degrees. Sets the sun position and irradiance at the roof."],
  longitude: ["Längengrad der Anlage in Dezimalgrad. Bestimmt die lokale Sonnenzeit.", "System longitude in decimal degrees. Sets local solar time."],
  elevation_m: ["Höhe der Anlage über dem Meeresspiegel. Geht in die Einstrahlungsberechnung ein.", "System elevation above sea level. Used to calculate irradiance."],
  timezone: ["IANA-Zeitzone, zum Beispiel Europe/Berlin. Sie bestimmt Tagesgrenzen und die Uhrzeit deiner Korrekturpunkte.", "IANA time zone, for example Europe/Berlin. Sets day boundaries and the clock times of your corrections."],
  weather_latitude: ["Breitengrad eines anderen Wetterpunkts in Dezimalgrad. Leer übernimmt den Anlagenstandort.", "Latitude of a different weather grid point, in decimal degrees. Leave blank to use the system location."],
  weather_longitude: ["Längengrad des Wetterpunkts in Dezimalgrad. Leer übernimmt den Anlagenstandort.", "Longitude of the weather grid point in decimal degrees. Leave blank to use the system location."],
  weather_elevation: ["Höhenlage des Wetterpunkts in Metern über dem Meeresspiegel. Wirkt auf den Wetterabruf.", "Elevation of the weather grid point in metres above sea level. Used when requesting the weather forecast."],
  version: ["Wähle die Version des InfluxDB-Servers. Bei 1.x gelten Benutzer und Kennwort, bei 2.x Organisation und API-Token.", "Select the InfluxDB version. Version 1.x uses a username and password. Version 2.x uses an organisation and API token."],
  url: ["Adresse der InfluxDB mit den PV-Messwerten, erreichbar aus dem Wattmorgen-Container. Verwende http:// oder https://. Ohne Messwerte bleibt das Feld leer.", "URL of the InfluxDB instance holding the PV readings, reachable from the Wattmorgen container. Use http:// or https://. Leave it blank if you have no readings."],
  destination_url: ["Basisadresse dieses InfluxDB-Ziels mit http:// oder https://. Die Datenbank legst du im Feld darunter fest.", "Base URL of this InfluxDB destination, starting with http:// or https://. Choose the database in the field below."],
  user: ["InfluxDB-1.x-Benutzer dieser Verbindung. Die Rechte müssen zum Lesen oder Schreiben am jeweiligen Ziel passen.", "InfluxDB 1.x username for this connection. The account needs read or write permissions for the respective database."],
  password: ["Kennwort des InfluxDB-1.x-Benutzers. Ein leeres Feld behält das gespeicherte Kennwort bei unveränderter Verbindung.", "Password for this InfluxDB 1.x user. Leaving it blank keeps the saved password if the connection is unchanged."],
  org: ["Name oder ID der InfluxDB-2.x-Organisation, der die verwendeten Buckets gehören.", "Name or ID of the InfluxDB 2.x organisation that owns the buckets."],
  token: ["API-Token mit den benötigten Lese- oder Schreibrechten für diese InfluxDB-2.x-Verbindung.", "API token with the required read or write permissions for this InfluxDB 2.x connection."],
  debug_enabled: ["Wenn aktiv, speichert Wattmorgen neue Einträge. Beim Ausschalten bleiben bisherige Einträge bis zum Ende ihrer Aufbewahrung erhalten.", "When enabled, Wattmorgen stores new entries. Disabling logging keeps existing entries until their retention period ends."],
  debug_level: ["Filtert die Liste nach Schweregrad. Beide Downloads enthalten alle gespeicherten Einträge.", "Filters the list by severity. Both downloads include all retained entries."],
  debug_days: ["Einträge, die älter als diese Anzahl Tage sind, werden gelöscht. Voreinstellung sind sieben Tage.", "Entries older than this number of days are deleted. The default is seven days."],
  train_from: ["Wähle das erste Datum, ab dem die Messwerte zu deiner aktuellen Modulbelegung passen. Ältere Werte, etwa vor einem Umbau, fließen dann nicht ins Schattentraining ein.", "Choose the first date when your readings match the current module layout. Older readings, for example from before an extension, are excluded from shade training."],
  clear_days: ["Anzahl zusätzlicher Kalendertage für das Schönwetterprofil. Heute ist immer enthalten. Bis zu 365 Tage sind möglich.", "Additional calendar days for the clear-sky forecast. Today is included. Up to 365 days are supported."],
  clear_step: ["Abstand der gespeicherten Leistungspunkte für das Schönwetterprofil. Ein kleineres Raster schreibt mehr Punkte.", "Time between stored clear-sky power points. A shorter interval writes more data points."],
  weather_days: ["Anzahl zusätzlicher Tage für die Wetterprognose. Heute ist enthalten. Die Kurve endet mit den verfügbaren Modelldaten.", "Additional days for the weather forecast. Today is included. The curve ends when model data runs out."],
  weather_model: () => weatherModelHelp(),
  weather_short: () => weatherSlotHelp("short", ["Dieses Modell hat Vorrang, solange es am jeweiligen Zeitpunkt vollständige Wetterdaten liefert.", "This model takes priority wherever it supplies complete data for the target time."]),
  weather_medium: () => weatherSlotHelp("medium", ["Füllt Zeitpunkte ohne Daten des Kurzfristmodells. Ein neuer Kurzfristlauf kann künftige Punkte übernehmen.", "Fills target times without short-range data. A new short-range run can take over future points."]),
  weather_long: () => weatherSlotHelp("long", ["Füllt die verbleibenden Zeitpunkte bis zum Ende der verfügbaren Wetterdaten.", "Fills remaining target times up to the end of the available weather data."]),
  kachelmann_key: ["Nur für Kachelmannwetter erforderlich. Registriere den Wetterpunkt im Aboportal. Leer lassen, um den gespeicherten Schlüssel zu behalten.", "Required only for Kachelmannwetter. Register the weather point in the subscription portal. Leave blank to keep the saved key."],
  kachelmann_clear: ["Entfernt den gespeicherten Schlüssel beim Speichern. Wähle vorher eine Kette ohne Kachelmannwetter.", "Removes the saved key on save. Select a chain without Kachelmannwetter first."],
  weather_benchmark: [
    "Wattmorgen prüft, welches Wettermodell deinen Solarertrag am besten vorhersagt. Dafür braucht jeder PV-String eigene Messwerte.",
    "Wattmorgen checks which weather model predicts your solar yield best. It needs power readings from each PV string."
  ],
  weather_benchmark_ranking: [
    "Je höher der Prozentwert, desto besser. Die Ertragsgenauigkeit zeigt, wie nah die prognostizierten Tageserträge an den Messwerten lagen. Bei 100 kWh gemessenem Ertrag und insgesamt 10 kWh Tagesfehlern liegt sie bei 90 %.\n\nDie Spitzen- und Einbruchserkennung bewertet, wie gut die Prognose markante Änderungen im Tagesverlauf trifft. Die Gesamtwertung gewichtet beide Werte so, wie du es in den erweiterten Prognoseoptionen einstellst. Wattmorgen wertet abgeschlossene Tage mit genügend Daten aus.",
    "Higher percentages are better. Yield accuracy shows how close the daily forecasts were to the measured yields. If your system generates 100 kWh and the daily errors add up to 10 kWh, yield accuracy is 90%.\n\nPeak and dip detection scores how well the forecast captures distinct changes throughout the day. The overall score weights both figures according to your advanced forecast settings. Wattmorgen scores completed days with enough data."
  ],
  "weather-benchmark-ranking-order": [
    "Zeigt die fünf besten Wettermodelle nach dem gewählten Wert. Platz 1 hat den höchsten Prozentwert.",
    "Shows the top five weather models for the selected score. The model with the highest percentage ranks first."
  ],
  benchmark_yield_weight: [
    "Bestimmt, wie stark die Genauigkeit des Tagesertrags in die Gesamtwertung eingeht. Die restlichen Prozent zählen für richtig erkannte Spitzen und Einbrüche. Bei 60 % zählen Tageserträge zu 60 % und der Tagesverlauf zu 40 %.",
    "Controls how much daily yield accuracy contributes to the overall score. The remaining weight goes to peak and dip detection. At 60%, daily yields account for 60% and peak and dip detection for 40%."
  ],
  benchmark_event_tolerance_minutes: [
    "Maximaler Zeitabstand, bei dem eine vorhergesagte Spitze oder ein Einbruch noch zum gemessenen Ereignis passt. Voreinstellung sind 60 Minuten. Wattmorgen wertet Ereignisse aus, die mindestens 30 Minuten dauern.",
    "Maximum time difference allowed between a forecast peak or dip and the measured event. The default is 60 minutes. Wattmorgen evaluates events lasting at least 30 minutes."
  ],
  band_percentile: ["Legt die Wetterspanne für die Prognosen mit und ohne Livekorrektur fest. Bei 10 % liegen die Grenzen bei P10 und P90. Kleinere Werte ergeben eine breitere Spanne. C-LAEF stellt P10 und P90 bereit. Bei anderen Werten fehlen die Grenzen in den C-LAEF-Abschnitten.", "Sets the weather band for forecasts with and without live correction. At 10%, the limits are P10 and P90. Smaller values make the band wider. C-LAEF provides P10 and P90. At other values, bounds are unavailable for the C-LAEF segments."],
  weather_step: ["Abstand der gespeicherten Punkte für die Wetterprognose und ihre Grenzen. Das Raster verändert die ursprüngliche Modellauflösung nicht.", "Time between stored weather forecasts and bounds. This setting does not change the model’s native resolution."],
  output_separate: ["Schreibt die Standard-Prognosedaten über eine eigene InfluxDB-Verbindung. Ohne Haken verwendet der Dienst die Messquellenverbindung.", "Writes standard forecast data through a separate InfluxDB connection. Otherwise, the service uses the measurement source connection."],
  output_db: ["Datenbank oder DBRP-Name für die Standard-Prognosedaten. Verwende eine andere Datenbank als für die Rohmessungen.", "Database or DBRP name for the standard forecast data. Use a different database from the raw measurements."],
  export_mode: ["Standard schreibt die eingebauten Messreihen. Benutzerdefiniert schreibt zusätzlich die unten gewählten Daten mit eigenen Namen und Einheiten.", "Standard writes the built-in measurements. Custom also writes the selected data with your own names and units."],
  export_separate: ["Verwendet für den zusätzlichen Export eine eigene InfluxDB-Verbindung statt des Standardziels.", "Uses a separate InfluxDB connection for the additional export instead of the standard destination."],
  export_database: ["Zieldatenbank oder DBRP-Name für die benutzerdefinierte Ausgabe. Die Standard-Prognose bleibt in ihrer eigenen Datenbank.", "Destination database or DBRP name for custom output. The standard forecast stays in its own database."],
  export_retention: ["Name der Aufbewahrungsregel oder DBRP-Zuordnung für die zusätzlichen Daten.", "Retention policy or DBRP mapping for the additional data."],
  export_days: ["Aufbewahrungsdauer in Tagen, wenn der Dienst eine neue Regel anlegt. Eine vorhandene Regel behält ihre Laufzeit.", "Retention in days for a newly created policy. An existing policy keeps its current duration."],
  export_scope: ["Legt fest, ob die zusätzlichen Daten für die Gesamtanlage, einzelne Strings oder beide ausgegeben werden.", "Controls whether the additional export includes the whole system, individual strings, or both."],
  export_watt: ["Einheit der zusätzlichen Leistungsdaten. Die Umrechnung erfolgt beim Schreiben.", "Unit for additional power values. Values are converted before writing."],
  export_energy: ["Einheit der zusätzlichen Energiewerte, etwa für den Tagesertrag. Die Umrechnung erfolgt beim Schreiben.", "Unit for additional energy values such as daily yield. Values are converted before writing."],
  tag_scope: ["Name des Tags, der in der Ausgabedatenbank die Gesamtanlage und einzelne Strings unterscheidet.", "Tag name that identifies the whole system and individual strings in the destination database."],
  tag_model: ["Name des Tags für Reihen wie Wetterprognose, Schönwetterprofil oder Istwert.", "Tag name for series such as weather forecast, clear-sky profile, or measured power."],
  tag_lead: ["Name des Tags für den zeitlichen Vorlauf einer früheren Prognose oder Fehlerauswertung.", "Tag name for the lead time of an archived forecast or its verification data."],
  enable_export: ["Schaltet diese Messreihe in der zusätzlichen Ausgabe ein. Die interne Standardreihe bleibt verfügbar.", "Includes this measurement in the additional export. The internal standard measurement remains available."],
  export_measurement: ["Name unter dem diese Messreihe im benutzerdefinierten Ziel gespeichert wird.", "Measurement name used to write this data to the custom destination."],
  export_field: ["Name des Feldes für {field} in der zusätzlichen Ausgabereihe. Lass den Vorgabewert stehen, wenn kein anderer Name nötig ist.", "Name of the {field} field in the additional export. Keep the default unless you need a different name."],
  name: ["Name der Modulfläche in Vorschau und Dashboard.", "Array name shown in the preview and dashboard."],
  kwp: ["Summe der DC-Nennleistungen der Module dieses Strings in kWp. Pflichtangabe für Startprofil und Wetterprognose.", "Sum of the modules’ rated DC power in kWp. Required for the initial profile and weather forecast."],
  azimuth: ["Pflichtangabe für die Einstrahlung auf die Dachfläche. 0° ist Nord, 90° Ost, 180° Süd und 270° West.", "Required to project irradiance onto the array. 0° is north, 90° east, 180° south, and 270° west."],
  tilt: ["Neigung gegenüber der Horizontalen. 0° ist flach, 90° senkrecht. Pflichtangabe auch bei vorhandener Messhistorie.", "Tilt above horizontal. 0° is flat, 90° is vertical. Required even with historical measurements."],
  inverter: ["Vergib denselben Namen für Strings, die sich eine AC-Leistungsgrenze am Wechselrichter teilen.", "Use the same name for strings that share an inverter’s AC power limit."],
  ac_limit_w: ["Optionales AC-Leistungslimit des Wechselrichters in Watt. Begrenzt die berechnete Leistung der zugehörigen Strings zusammen.", "Optional AC power limit of the inverter in watts. Caps the calculated output of its strings together."],
  db: ["Datenbank oder DBRP-Name, aus der dieser String seine historischen und aktuellen Messwerte bezieht.", "Database or DBRP name containing the historical and current readings for this string."],
  measurement: ["InfluxDB-Messreihe, die die Leistung dieser Modulfläche enthält.", "InfluxDB measurement that contains the power readings for this array."],
  field: ["Numerisches Feld mit der momentanen Stringleistung. Wähle eine Leistungsreihe in W oder kW.", "Numeric field with instantaneous string power. Select a power series in W or kW."],
  unit: ["Einheit des ausgewählten Leistungsfeldes in der Quelle. Eine falsche Auswahl verfälscht das Training.", "Unit of the selected source power field. Choosing the wrong unit distorts training."],
  tag: ["Optionales Tag zur Auswahl des Strings, wenn mehrere Serien dieselbe Messreihe und dasselbe Feld teilen.", "Optional tag that selects the string when multiple series share a measurement and field."],
  tag_value: ["Wert des Tags, der genau die Messwerte für diesen String auswählt.", "Tag value that selects the readings for this string."],
  "shade-scope": ["Wählt die Modulfläche, deren Schönwetterprofil du ansiehst oder korrigierst.", "Selects the array whose clear-sky profile you want to view or correct."],
  "shade-date": ["Wählt den Kalendertag der Vorschau. Korrekturen für diesen Tag gelten jährlich in der Anlagenzeitzone.", "Selects the day to preview. Corrections for this date repeat annually in the system time zone."],
  shade_time: ["Uhrzeit des Messpunkts in der Anlagenzeitzone. Zwischen benachbarten Punkten wird der Verlauf geglättet.", "Time of the point in the system time zone. The curve is smoothed between nearby points."],
  shade_watts: ["Beobachtete PV-Leistung in Watt zu dieser Uhrzeit. Wattmorgen gewichtet den Wert stärker als reguläre Messungen und berücksichtigt das Wetter am Beobachtungstag.", "Observed PV power in watts at this time. Wattmorgen gives it more weight than ordinary readings and accounts for the weather on the observation date."],
  period_date: ["Datum der Beobachtung am Anfang oder Ende des Schattenzeitraums. Wattmorgen nutzt das Jahr, um die damalige Temperatur und den Wind zuzuordnen.", "Observation date at the start or end of the shade period. Wattmorgen uses the year to match the temperature and wind at the time."],
  period_time: ["Uhrzeit dieses Schattenpunkts am gewählten Randtag. Die Uhrzeit wird zwischen den beiden Tagen interpoliert.", "Time of this shade point on the selected boundary date. The time is interpolated between the two dates."],
  period_watts: ["Erwartete Leistung in Watt am Randtag und zur angegebenen Uhrzeit. Zwischen beiden Randtagen wird sie täglich interpoliert.", "Expected power in watts at this time on the boundary date. The value is interpolated for each day between the two dates."],
};

const localePicker = document.querySelector("#setup-language");
const tooltip = document.querySelector("#setting-tooltip");
const originals = new WeakMap();
const attributeSources = new WeakMap();
const renderers = new WeakMap();
const helpCaptions = new WeakMap();
const localizableAttributes = ["aria-label", "placeholder", "title"];
let setupLanguage = "en";
try {
  if (localStorage.getItem(setupLanguageStorage) === "de") setupLanguage = "de";
} catch (_) {}
let activeHelp = null;

function uiText(source="") {
  if (setupLanguage === "de") return source;
  const text = source.trim();
  if (Object.hasOwn(english, text)) return source.replace(text, english[text]);
  const block = text.match(/^(PV-Viertelstundenwerte laden|Historisches Wetter laden) · Block (\d+) von (\d+)$/);
  if (block) return english[block[1]]+" · block "+block[2]+" of "+block[3];
  const unit = text.match(/^(Minutenmessungen|Minutenprofile) auswerten · Monat (\d+) von (\d+)$/);
  if (unit) return (unit[1] === "Minutenprofile" ? "Analysing minute profiles" : "Analysing minute readings")
    + " · month " + unit[2] + " of " + unit[3];
  const string = text.match(/^Schattenprofil berechnen · String (\d+) von (\d+)$/);
  if (string) return "Building shade profile · string " + string[1] + " of " + string[2];
  const duplicate = text.match(/^Uhrzeit ([0-9:]+) ist doppelt eingetragen\.$/);
  if (duplicate) return "The time " + duplicate[1] + " is listed twice.";
  const detail = text.match(/^(.+): ([^:]+)$/);
  if (detail && Object.hasOwn(english, detail[2])) return uiText(detail[1]) + ": " + english[detail[2]];
  return source;
}

function sourceOption(text, value=text) {
  const option = new Option(text, value);
  option.dataset.rawText = "";
  return option;
}

function uiMessage(element, render) {
  element.dataset.localMessage = "";
  renderers.set(element, render);
  element.textContent = render();
}

function uiAttribute(element, attribute, source, dynamic=false) {
  const values = attributeSources.get(element) || {};
  if (dynamic) {
    values[attribute] = source;
  } else if (values[attribute] === undefined && Object.hasOwn(english, source)) {
    values[attribute] = source;
  }
  if (values[attribute] !== undefined) {
    attributeSources.set(element, values);
    element.setAttribute(attribute, uiText(values[attribute]));
  }
}

function translateUI(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      return node.parentElement?.closest("script,style,[data-raw-text],[data-local-message]")
        ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
    },
  });
  for (let node=walker.nextNode(); node; node=walker.nextNode()) {
    if (!originals.has(node) && Object.hasOwn(english, node.data.trim())) originals.set(node, node.data);
    if (originals.has(node)) node.data = uiText(originals.get(node));
  }
  const attributes = root.querySelectorAll("[aria-label],[placeholder],[title],[data-local-message]");
  for (const element of attributes) {
    for (const attr of localizableAttributes) {
      if (element.hasAttribute(attr)) uiAttribute(element, attr, element.getAttribute(attr));
    }
    const render = renderers.get(element);
    if (render) element.textContent = render();
  }
}

function tooltipText(help) {
  const text = typeof help.text === "function" ? help.text() : help.text[setupLanguage === "de" ? 0 : 1];
  return help.field ? text.replace("{field}", help.field) : text;
}

function positionHelp() {
  if (!activeHelp) return;
  const rect = activeHelp.button.getBoundingClientRect();
  const gap = 8;
  const {clientWidth, clientHeight} = document.documentElement;
  tooltip.style.maxWidth = Math.min(410, clientWidth - 2 * gap) + "px";
  const left = Math.min(Math.max(rect.left, gap), clientWidth - tooltip.offsetWidth - gap);
  const top = rect.bottom + gap + tooltip.offsetHeight <= clientHeight
    ? rect.bottom + gap : Math.max(gap, rect.top - tooltip.offsetHeight - gap);
  tooltip.style.left = left + "px";
  tooltip.style.top = top + "px";
}

function closeHelp() {
  if (!activeHelp) return;
  activeHelp.button.setAttribute("aria-expanded", "false");
  activeHelp.button.removeAttribute("aria-describedby");
  activeHelp = null;
  tooltip.hidden = true;
}

function showHelp(button, help, pinned=false) {
  closeHelp();
  activeHelp = {button, help, pinned};
  tooltip.textContent = tooltipText(help);
  button.setAttribute("aria-expanded", "true");
  button.setAttribute("aria-describedby", tooltip.id);
  tooltip.hidden = false;
  tooltip.scrollTop = 0;
  positionHelp();
}

function settingHelpLabel(button) {
  const caption = helpCaptions.get(button);
  button.setAttribute("aria-label", (setupLanguage === "de" ? "Hilfe für " : "Help for ") + caption());
}

function settingHelpButton(help, caption) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "setting-help-button";
  button.textContent = "?";
  button.setAttribute("aria-expanded", "false");
  helpCaptions.set(button, caption);
  settingHelpLabel(button);
  button.addEventListener("pointerenter", event => {
    if (event.pointerType === "mouse" && !activeHelp?.pinned) showHelp(button, help);
  });
  button.addEventListener("pointerleave", () => {
    if (activeHelp?.button === button && !activeHelp.pinned) closeHelp();
  });
  button.addEventListener("blur", () => {
    if (activeHelp?.button === button && !activeHelp.pinned) closeHelp();
  });
  button.addEventListener("keydown", event => {
    if (activeHelp?.button !== button || !activeHelp.pinned) return;
    const offsets = {ArrowDown:40, ArrowUp:-40, PageDown:tooltip.clientHeight, PageUp:-tooltip.clientHeight};
    if (!(event.key in offsets)) return;
    event.preventDefault();
    tooltip.scrollTop += offsets[event.key];
  });
  button.addEventListener("click", event => {
    event.preventDefault();
    event.stopPropagation();
    if (activeHelp?.button === button && activeHelp.pinned) closeHelp();
    else showHelp(button, help, true);
  });
  return button;
}

function addFieldHelp(root) {
  for (const control of root.querySelectorAll("label > input, label > select")) {
    if (control === localePicker || control.dataset.helpReady) continue;
    const name = control.name || control.id || control.dataset.field || "";
    let key = control.dataset.help || name;
    let field;
    if (name.startsWith("enable_")) key = "enable_export";
    else if (name.startsWith("measurement_")) key = "export_measurement";
    else if (name.startsWith("field_")) {
      key = "export_field";
      field = control.dataset.exportField;
    } else if (/^(output|export)_(version|user|password|org|token)$/.test(name)) {
      key = name.split("_")[1];
    } else if (name === "export_url" || name === "output_url") key = "destination_url";
    if (!Object.hasOwn(fieldHelp, key)) continue;

    const label = control.parentElement;
    const checkbox = control.type === "checkbox";
    const caption = document.createElement("span");
    caption.className = "setting-caption";
    const labelNodes = [...label.childNodes].filter(node =>
      (node.nodeType === Node.TEXT_NODE && node.textContent.trim()) || node.nodeName === "SPAN");
    for (const node of labelNodes) caption.append(node);
    label.insertBefore(caption, checkbox ? control.nextSibling : control);
    const captionText = caption.textContent.trim();

    const wrap = document.createElement("div");
    wrap.className = "setting-with-help" + (checkbox ? " setting-checkbox" : "");
    wrap.classList.toggle("wide", label.classList.contains("wide"));
    label.replaceWith(wrap);
    wrap.append(label, settingHelpButton({text:fieldHelp[key],field}, () => uiText(captionText)));
    control.dataset.helpReady = key;
  }
  updateHelpLabels(root);
}

function updateHelpLabels(root) {
  for (const button of root.querySelectorAll(".setting-help-button")) {
    settingHelpLabel(button);
  }
}

function applyLanguage() {
  document.documentElement.lang = setupLanguage;
  localePicker.value = setupLanguage;
  localePicker.setAttribute("aria-label", setupLanguage === "de" ? "Sprache" : "Language");
  translateUI(document);
  for (const link of document.querySelectorAll("a[data-admin]")) {
    const german=setupLanguage==="de";
    const anchor=link.dataset.admin.split(" ")[german ? 1 : 0];
    const file=german ? "ADMIN_de.md" : "ADMIN.md";
    link.href="https://github.com/DeBaschdi/docker.wattmorgen/blob/main/"+file+"#"+encodeURIComponent(anchor);
  }
  updateHelpLabels(document);
  if (activeHelp) {
    tooltip.textContent = tooltipText(activeHelp.help);
    positionHelp();
  }
}

localePicker.addEventListener("change", () => {
  setupLanguage = localePicker.value;
  try { localStorage.setItem(setupLanguageStorage,setupLanguage); } catch (_) {}
  applyLanguage();
  document.dispatchEvent(new Event("setup-language-change"));
});

document.addEventListener("pointerdown", event => {
  if (activeHelp && !activeHelp.button.contains(event.target) && !tooltip.contains(event.target)) closeHelp();
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape") closeHelp();
});
window.addEventListener("resize", positionHelp);
window.addEventListener("scroll", () => {
  if (activeHelp?.pinned) positionHelp(); else closeHelp();
}, {passive: true});

addFieldHelp(document);
applyLanguage();
