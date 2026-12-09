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
  "Wattmorgen einrichten": "Set up Wattmorgen",
  "Lädt den Dienststatus …": "Loading service status…",
  "Fortschritt des Schattenprofiltrainings": "Shade profile training progress",
  "Anlagenstandort": "System location",
  "Breitengrad": "Latitude",
  "Längengrad": "Longitude",
  "Höhe (m)": "Elevation (m)",
  "Zeitzone": "Time zone",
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
  "Quellen für das Schattenprofil prüfen": "Checking shade profile sources",
  "Startprofil aktiv. Warte auf Messdaten im Wetterarchiv.": "Initial profile active. Waiting for data in the weather archive.",
  "Startprofil aktiv. Warte auf geeignete sonnige Messdaten.": "Initial profile active. Waiting for measurements from sunny periods.",
  "Sonnige Messfenster erkennen": "Finding sunny measurement periods",
  "Schattenprofil aktuell. Keine neuen geeigneten Messfenster.": "Shade profile is up to date. No new qualifying measurements.",
  "Fertiges Schattenprofil speichern": "Saving the completed shade profile",
  "Schattenprofil fertig": "Shade profile ready",
  "PV-Prognose · Tagesertrag": "PV forecast · daily yield",
  "ICON-D2 ohne Livekorrektur": "ICON-D2 without live correction",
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
  "Kombinierte Prognose": "Combined forecast",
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
  latitude: ["Breitengrad der Anlage in Dezimalgrad. Bestimmt Sonnenstand und Einstrahlung am Dach.", "System latitude in decimal degrees. Sets the sun position and irradiance at the roof."],
  longitude: ["Längengrad der Anlage in Dezimalgrad. Bestimmt die lokale Sonnenzeit.", "System longitude in decimal degrees. Sets local solar time."],
  elevation_m: ["Höhe der Anlage über dem Meeresspiegel. Geht in die Einstrahlungsberechnung ein.", "System elevation above sea level. Used to calculate irradiance."],
  timezone: ["IANA-Zeitzone, zum Beispiel Europe/Berlin. Sie bestimmt Tagesgrenzen und die Uhrzeit deiner Korrekturpunkte.", "IANA time zone, for example Europe/Berlin. Sets day boundaries and the clock times of your corrections."],
  weather_latitude: ["Breitengrad eines anderen Wetterpunkts in Dezimalgrad. Leer übernimmt den Anlagenstandort.", "Latitude of a different weather grid point, in decimal degrees. Leave blank to use the system location."],
  weather_longitude: ["Längengrad des Wetterpunkts in Dezimalgrad. Leer übernimmt den Anlagenstandort.", "Longitude of the weather grid point in decimal degrees. Leave blank to use the system location."],
  weather_elevation: ["Höhenlage des Wetterpunkts in Metern über dem Meeresspiegel. Wirkt auf den Wetterabruf.", "Elevation of the weather grid point in metres above sea level. Used when requesting the weather forecast."],
  version: ["Wähle die Version des InfluxDB-Servers. Bei 1.x gelten Benutzer und Kennwort, bei 2.x Organisation und API-Token.", "Select the InfluxDB version. Version 1.x uses a username and password. Version 2.x uses an organisation and API token."],
  url: ["Basisadresse des InfluxDB-Servers mit http:// oder https://. Eine Messquelle ist bei vollständigen Moduldaten optional.", "Base URL of the InfluxDB server, starting with http:// or https://. A measurement source is optional when all module data is set."],
  destination_url: ["Basisadresse dieses InfluxDB-Ziels mit http:// oder https://. Die Datenbank legst du im Feld darunter fest.", "Base URL of this InfluxDB destination, starting with http:// or https://. Choose the database in the field below."],
  user: ["InfluxDB-1.x-Benutzer dieser Verbindung. Die Rechte müssen zum Lesen oder Schreiben am jeweiligen Ziel passen.", "InfluxDB 1.x username for this connection. The account needs read or write permissions for the respective database."],
  password: ["Kennwort des InfluxDB-1.x-Benutzers. Ein leeres Feld behält das gespeicherte Kennwort bei unveränderter Verbindung.", "Password for this InfluxDB 1.x user. Leaving it blank keeps the saved password if the connection is unchanged."],
  org: ["Name oder ID der InfluxDB-2.x-Organisation, der die verwendeten Buckets gehören.", "Name or ID of the InfluxDB 2.x organisation that owns the buckets."],
  token: ["API-Token mit den benötigten Lese- oder Schreibrechten für diese InfluxDB-2.x-Verbindung.", "API token with the required read or write permissions for this InfluxDB 2.x connection."],
  train_from: ["Frühestes Datum für die historischen Leistungsmesswerte. Ein späteres Datum schließt ältere Daten vom Training aus.", "Earliest date for historical power readings. A later date excludes older data from training."],
  clear_days: ["Anzahl zusätzlicher Kalendertage für das Schönwetterprofil. Heute ist immer enthalten. Bis zu 365 Tage sind möglich.", "Additional calendar days for the clear-sky forecast. Today is included. Up to 365 days are supported."],
  clear_step: ["Abstand der gespeicherten Leistungspunkte für das Schönwetterprofil. Ein kleineres Raster schreibt mehr Punkte.", "Time between stored clear-sky power points. A shorter interval writes more data points."],
  weather_days: ["Anzahl zusätzlicher Tage für die Wetterprognose. Heute ist enthalten. Die Kurve endet mit den verfügbaren Modelldaten.", "Additional days for the weather forecast. Today is included. The curve ends when model data runs out."],
  weather_model: () => weatherModelHelp(),
  band_percentile: ["Legt die Wetterspanne um die kombinierte Prognose fest. Bei 10 % liegen die Grenzen bei P10 und P90. Kleinere Werte ergeben eine breitere Spanne. C-LAEF stellt P10 und P90 bereit. Bei anderen Werten kann ein Ensemble weiter unten in der Modellfolge die Grenzen liefern.", "Sets the weather band around the combined forecast. At 10%, the limits are P10 and P90. Smaller values make the band wider. C-LAEF provides P10 and P90. For other values, a later ensemble in the model chain can provide the bounds."],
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
  shade_watts: ["Erwartete PV-Leistung in Watt zu dieser Uhrzeit. Der Punkt überschreibt an dieser Stelle das Schönwetterprofil.", "Expected PV power in watts at this time. The point overrides the clear-sky profile at that time."],
  period_date: ["Kalendertag am Anfang oder Ende des wiederkehrenden Schattenzeitraums. Das Jahr dient der Auswahl und Vorschau.", "Date at the start or end of the recurring shade period. The year is used for picking and previewing the date."],
  period_time: ["Uhrzeit dieses Schattenpunkts am gewählten Randtag. Die Uhrzeit wird zwischen den beiden Tagen interpoliert.", "Time of this shade point on the selected boundary date. The time is interpolated between the two dates."],
  period_watts: ["Erwartete Leistung in Watt am Randtag und zur angegebenen Uhrzeit. Zwischen beiden Randtagen wird sie täglich interpoliert.", "Expected power in watts at this time on the boundary date. The value is interpolated for each day between the two dates."],
};

const localePicker = document.querySelector("#setup-language");
const tooltip = document.querySelector("#setting-tooltip");
const originals = new WeakMap();
const attributeSources = new WeakMap();
const renderers = new WeakMap();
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
  const unit = text.match(/^Minutenmessungen auswerten · Monat (\d+) von (\d+)$/);
  if (unit) return "Analysing minute readings · month " + unit[1] + " of " + unit[2];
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
  const left = Math.min(Math.max(rect.left, gap), innerWidth - tooltip.offsetWidth - gap);
  const top = rect.bottom + gap + tooltip.offsetHeight <= innerHeight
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
  positionHelp();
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
    const button = document.createElement("button");
    button.type = "button";
    button.className = "setting-help-button";
    button.textContent = "?";
    button.setAttribute("aria-expanded", "false");
    button.dataset.helpCaption = captionText;
    wrap.append(label, button);
    control.dataset.helpReady = key;
    const help = {text: fieldHelp[key], field};
    button.addEventListener("pointerenter", event => {
      if (event.pointerType === "mouse" && !activeHelp?.pinned) showHelp(button, help);
    });
    button.addEventListener("pointerleave", () => {
      if (activeHelp?.button === button && !activeHelp.pinned) closeHelp();
    });
    button.addEventListener("blur", () => {
      if (activeHelp?.button === button && !activeHelp.pinned) closeHelp();
    });
    button.addEventListener("click", () => {
      if (activeHelp?.button === button && activeHelp.pinned) closeHelp();
      else showHelp(button, help, true);
    });
  }
  updateHelpLabels(root);
}

function updateHelpLabels(root) {
  for (const button of root.querySelectorAll(".setting-help-button")) {
    button.setAttribute("aria-label", (setupLanguage === "de" ? "Hilfe für " : "Help for ") + uiText(button.dataset.helpCaption));
  }
}

function applyLanguage() {
  document.documentElement.lang = setupLanguage;
  localePicker.value = setupLanguage;
  localePicker.setAttribute("aria-label", setupLanguage === "de" ? "Sprache" : "Language");
  translateUI(document);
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
