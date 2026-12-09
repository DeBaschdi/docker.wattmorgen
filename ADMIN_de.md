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

# Wattmorgen administrieren

[English](ADMIN.md)

[Einrichtung](#einrichten) · [Wiederherstellung](#das-zustandsvolume-wiederherstellen) · [Training](#wie-das-erste-schönwetterprofil-entsteht) · [Prognosen](#zwei-horizonte) · [InfluxDB](#influxdb-ausgabe) · [Grafana](#grafana-und-prognosekontrolle) · [Fehlersuche](#fehlersuche)

## Container betreiben

Sichere vor einem Image-Update das gesamte Volume oder den Hostordner, der als `/state` eingebunden ist. Darin liegen die Anlagenkonfiguration mit InfluxDB-Zugängen, alle trainierten Profile, manuelle Schattenpunkte und das Prüfarchiv. Verwende für die Sicherung einen Speicherort mit eingeschränkten Zugriffsrechten. Für eine konsistente Kopie kannst du den Dienst kurz stoppen. Die Messdaten liegen separat in InfluxDB.

Für ein Update mit einem fortlaufenden Tag starte `docker compose pull` und anschließend `docker compose up -d`. Bei einem festen Versions-Tag wählst du zuerst den neuen Tag in `PV_IMAGE`. Behalte den Compose-Projektnamen oder den eingebundenen Appdata-Pfad bei, damit Wattmorgen seine bisherigen Daten weiterverwendet. Der [Entwicklungsleitfaden](DEVELOPMENT_de.md) erklärt den lokalen Build.

Der Startprozess setzt den Besitzer des Zustandsverzeichnisses auf `USER_ID:GROUP_ID` und wechselt für den Python-Dienst zu diesen IDs. Bei einem Wechsel auf andere IDs stelle vor dem Start sicher, dass auch vorhandene Dateien und Unterordner für den neuen Benutzer zugänglich sind. Wenn du bereits mit `--user` startest, muss das Volume für diese IDs vorbereitet sein. Beim Wechsel von einer vorhandenen Standardinstallation kannst du die bisherigen IDs `10001:10001` beibehalten.

`TIMEZONE` bestimmt die Zeitzone des Containerprozesses. In der WebUI ist sie die Vorgabe für neue Anlagen. Gespeicherte Anlagen verwenden ihre eigene Zeitzone für Kalendertage und Schattenkorrekturen. Wenn dein bisheriger Startbefehl `PV_TIMEZONE` setzt, hat dieser Wert als Anlagenvorgabe Vorrang.

### Das Zustandsvolume wiederherstellen

1. Stoppe Wattmorgen. Halte das bisherige Volume oder den bisherigen Ordner für eine Rückkehr bereit. Verwende die Sicherung von `/state` sowie die gesicherten Docker-Einstellungen mit Image-Tag, Benutzer- und Gruppen-ID und gegebenenfalls separater Kennwortdatei.
2. Spiele die Sicherung in ein leeres Volume oder einen leeren Hostordner ein. `config.json` und bei einer bereits trainierten Anlage der Ordner `sites/` müssen direkt darin liegen. Binde genau diesen Ordner als `/state` ein. Ändere in Unraid unter **Bearbeiten** den Hostpfad für `/state`. Bei Compose verweist `forecast-data` auf das wiederhergestellte Volume. Falls auch InfluxDB verloren ging, stelle zuerst deren Sicherung wieder her.
3. Gib dem konfigurierten Benutzer und seiner Gruppe Lese- und Schreibzugriff auf die Daten. Das gilt auch beim Start mit `--user`. Starte mit der Wattmorgen-Version aus der Sicherung. Bei Compose verwendest du `docker compose up -d` mit dem wiederhergestellten Volume.
4. Öffne die WebUI und prüfe die Strings, eine gespeicherte Schattenkorrektur und den Trainingsstatus. Vergewissere dich in Grafana, dass eine neu ausgegebene Prognose für die wiederhergestellte Anlage erscheint. Danach kannst du das Image wie gewohnt aktualisieren.

## Einrichten

Die [Erste Einrichtung](README_de.md#erste-einrichtung) erklärt alle Pflichtangaben. Oben rechts neben der Sprachauswahl steht die laufende Wattmorgen-Version. Ergänze bei einem Update für alle vorhandenen Strings die DC-Nennleistung, Ausrichtung und Neigung, falls sie noch fehlen.

| Deine Anlage | Messquelle und Ziel |
| --- | --- |
| Neue Anlage ohne aufgezeichnete PV-Leistung | Lass die **InfluxDB-Messquelle** leer und trage die Moduldaten jedes Strings ein. Aktiviere unter **InfluxDB-Ausgabe** die **Eigene Verbindung für die Prognosedaten** und gib ein beschreibbares Ziel an. Die erste Prognose verwendet das berechnete Profil. |
| Vorhandene PV-Messungen in InfluxDB 1.x, Prognosen in 2.x | Wähle unter **InfluxDB-Messquelle** Version 1.x und ordne die Leistungsfelder in W oder kW zu. Setze **Messdaten ab** auf den gewünschten Trainingsbeginn. Aktiviere die **Eigene Verbindung für die Prognosedaten**, wähle 2.x und gib Organisation, Token und DBRP-Namen des Ziels an. Führe vor dem Speichern den **Schreibtest** aus. |

### Anmeldung und Einbettung

Standardmäßig fragt der Browser Benutzername und Passwort ab. Die Oberfläche startet auf Englisch. Über die Sprachauswahl oben rechts lässt sie sich sofort auf Deutsch umstellen. Die Sprache bleibt in diesem Browser gespeichert. Das Fragezeichen an jedem Einstellfeld erklärt den Wert und seine Wirkung. Auf Touchscreens lässt sich die Hilfe antippen. Beim Sprachwechsel bleiben laufende Eingaben erhalten. `PV_SETUP_USERNAME` steht auf `admin`. Das Passwort kommt aus `PV_SETUP_PASSWORD` oder der Datei in `PV_SETUP_PASSWORD_FILE`. Mit `PV_SETUP_AUTH=false` schaltest du diese Browserabfrage aus. `PV_SETUP_FRAME_ORIGINS` gibt die erlaubten Elternseiten als durch Leerzeichen getrennte Origins an, etwa `https://openhab.example.net`. Ohne Eintrag blockiert der Browser die Einbettung. Beschränke eine Oberfläche ohne Anmeldung am Proxy oder im Netz auf den vorgesehenen Zugriff.

### Ohne Messhistorie starten und die Anlage erweitern

Das Startprofil berechnet für jede Minute die Einstrahlung auf der Modulfläche und daraus die Leistung. Die Wetterprognose berechnet direkte, diffuse und reflektierte Strahlung auf derselben Fläche und berücksichtigt Temperatur und Wind. Das gilt auch bei vollständig gelerntem Schattenprofil. Wo die Messungen weniger Leistung zeigen als die unverschattete Dachfläche erwarten lässt, reduziert das Modell zuerst den Beitrag der direkten Sonne. So kann an bewölkten Tagen auch eine Fläche im Gebäudeschatten noch Leistung liefern. Wenn mehrere Strings denselben Wechselrichter nutzen, kannst du bei ihnen denselben Wechselrichternamen und dieselbe AC-Leistungsgrenze angeben. Die berechneten Leistungen teilen sich diese Grenze proportional. [pvlib zur Einstrahlung auf geneigten Flächen](https://pvlib-python.readthedocs.io/en/stable/reference/generated/pvlib.irradiance.get_total_irradiance.html)

Ein neuer String beginnt mit seinem Startprofil. Sobald sein Training genügend sonnige Messwerte für einen Abschnitt findet, blendet es dort zum gemessenen Verlauf über. Bei einer Erweiterung übernimmt der Container die Profile der bisherigen Strings mit unveränderter Messzuordnung. Eine komplett fehlende Messquelle kannst du später anschließen.

### InfluxDB-Versionen kombinieren

Für Messwerte wählst du die Version im Abschnitt **InfluxDB-Messquelle**. Wenn die Prognosen auf einen anderen Server oder in eine andere InfluxDB-Version sollen, aktiviere unter **InfluxDB-Ausgabe** die **Eigene Verbindung für die Prognosedaten**. Die Messquelle kann zum Beispiel InfluxDB 1.x bleiben, während der Container die Prognosen nach InfluxDB 2.x schreibt. Auch die umgekehrte Kombination ist möglich. Der benutzerdefinierte Export kann zusätzlich eine dritte Verbindung verwenden.

- **InfluxDB 1.x** verwendet Benutzer und Kennwort, falls der Server eine Anmeldung verlangt.
- **InfluxDB 2.x** verwendet Organisation und API-Token. Die Messquelle wählt den Namen einer InfluxQL-Datenbank. Bei InfluxDB 2.x verweist dieser Name über eine DBRP-Zuordnung auf den Standard-Bucket. Falls der Bucket in der Auswahlliste fehlt, prüfe die Zuordnung und die Leserechte des Tokens. [InfluxDB DBRP-Zuordnungen](https://docs.influxdata.com/influxdb/v2/query-data/influxql/dbrp/)
- Für die Ausgabe unter InfluxDB 2.x verwendet der Container vorhandene Zuordnungen oder erstellt die benötigten Buckets und Zuordnungen. Standardmäßig sind das `pv_prognose` für Tagesreferenzen und `pv_prognose/laufzeit` für Zeitreihen. Der Token braucht dazu die passenden Rechte für Organisation, Buckets und DBRP. Mit vorab eingerichteten Buckets und passenden Zuordnungen bleibt deren Aufbewahrung erhalten.

### Welche Daten braucht das Training?

- Momentane elektrische PV-Leistung pro String als Zahl. Verwende ein historisches Leistungsfeld. Ein fortlaufender Energiezähler in Wh oder kWh muss vorher in Leistung umgerechnet werden.
- Möglichst minütliche Abtastung. Das Training verlangt pro Viertelstunde mindestens sechs Messungen und insgesamt ausreichend sonnige Messfenster. Eine Historie über mehrere Jahreszeiten verbessert die Abdeckung.
- Leserechte auf den Quelldatenbanken und Schreibrechte in einer separaten Prognose-Datenbank. Falls der Zugang keine Datenbanken oder Aufbewahrungsregeln anlegen darf, richte diese vorher in InfluxDB ein.

## Speichern und Trainingsdauer

**Speichern und starten** prüft Moduldaten und zugeordnete Messreihen und übernimmt die Einstellungen. Ein unverändert gespeicherter Stand löst kein neues Training aus. Änderungen an Moduldaten, Prognosehorizont, Export oder manuellen Schattenpunkten verwenden das bereits gelernte Profil. Bei einem neuen Profil hängt die Dauer von der Anzahl der Strings, der Historie, InfluxDB und dem Wetterarchiv ab. Der Prozentwert zeigt abgearbeitete Datenblöcke und Strings an. Die tatsächlich benötigte Zeit erscheint nach Abschluss.

Unter **Schattenprofil korrigieren** kannst du mit **Schattenprofil neu trainieren** jederzeit eine Neuberechnung anstoßen, etwa nach einem Update des Containers. Der Status zeigt Warteschlange, Phase und Prozentwert sowie den Abschluss oder einen Fehler. Bis zum Abschluss verwendet die Prognose das bisherige Profil. Deine manuell gespeicherten Korrekturpunkte gelten auch beim neuen Profil und haben Vorrang.

## Wie das erste Schönwetterprofil entsteht

1. Der Container liest die Historie ab dem gewählten Datum. Für die Qualitätsprüfung fasst er sie in 15-Minuten-Fenstern zusammen. Für das Profil lädt er die einzelnen Leistungsmessungen im Minutenraster.
2. Je String vergleicht er jedes Fenster mit hohen tatsächlichen Leistungen bei ähnlicher Jahres- und Sonnenzeit. Historische Wetterwerte liefern zusätzliche Hinweise auf Einstrahlung, Bewölkung und Schnee. Sonnige Vormittage und Nachmittage können für sich zum Profil beitragen. Bei optional konfigurierter AC-Grenze werden auch Zeiten mit abgeregeltem Wechselrichter ausgesondert.
3. Gleichzeitige Einbrüche auf mehreren ausreichend besonnten Strings werden als gemeinsame Störung der Einstrahlung verworfen. Der Filter vergleicht kurze Einbrüche mit den Minuten davor und danach und prüft längere Übergänge auch gegen den helleren Abschnitt auf einer Seite. Ein Einbruch auf einer einzelnen Dachfläche zählt weiter als möglicher lokaler Schatten.
4. Für jeden String entsteht ein Raster mit 366 Kalendertagen und 1.440 Positionen nach Sonnenzeit. Aus mehreren bestätigten Messungen für denselben Punkt übernimmt das Modell den Median. Fehlende Kalendertage werden zwischen den nächstliegenden sonnigen Messfenstern davor und danach interpoliert, auch über den Jahreswechsel.
5. Anschließend sucht der Container den höchsten plausiblen historischen Wert pro String, Kalendertag und Sonnenminute. Liegt er über dem bisherigen Profil, kann er den interpolierten Wert oder einen niedrigeren Median aus bestätigten Messungen ersetzen. Benachbarte Messungen und der Verlauf im fertigen Profil helfen, isolierte Spitzen zurückzuweisen. Gibt es für eine Sonnenminute praktisch keine brauchbare historische Grundlage, kann sie im Profil bei 0 W bleiben.
6. Für kurze Täler prüft der Dienst hellere Messwerte vor und nach dem Kalendertag. Mehrere Messungen müssen die höhere Leistung über den gesamten Abschnitt stützen. Bei Hochpunkten prüft er zusätzlich, ob Höhe und Form an vergleichbaren Tagen wiederkehren. Zeigen genügend Messungen auf beiden Seiten des Datums, dass die Beule untypisch ist, verbindet er die umliegenden Stützpunkte zu einer glatten Kurve. Wiederkehrende Schattenkanten und Einbrüche behalten ihre Minutenauflösung. An einer bestätigten fallenden Kante gleicht der Dienst kurze Gegenbewegungen aus.

Die Dämmerung lernt das Modell aus historischen Leistungswerten bei niedrigem Sonnenstand. Dafür vergleicht es Messungen in derselben Jahreszeit und wertet Morgen und Abend getrennt aus. Die Kurve geht bei steigender Sonne schrittweise ins normale Schattenprofil über.

## Schattenprofil und Live-Korrektur

- **Schattenprofil.** Ab 02:00 Uhr in der Anlagenzeitzone sucht der Dienst täglich nach neuen nutzbaren sonnigen Messfenstern. Erst wenn das historische Wetterarchiv sie enthält und die Messwerte die Prüfung bestehen, berechnet der Dienst das Profil neu. Das Wetterarchiv ist ungefähr sechs Tage verzögert. Nach erfolgreichem Training verwendet die nächste Veröffentlichung das neue Profil.
- **Live-Korrektur.** Die jüngsten vollständigen Wechselrichtermessungen zeigen, wie viel Leistung die Dachflächen gerade liefern. In der kombinierten Kurve hat dieses Signal bis Minute 15 Vorrang. Danach geht die Kurve bis Minute 60 schrittweise auf die wetterbasierte PV-Leistung über. Wettervergleiche und Prognosefehler dienen der Auswertung. Die PV-Prognose für spätere Zeitpunkte entsteht aus den Wetterdaten und dem Schattenprofil.

Die Wetterdaten gehen so ein, wie die Modelle sie veröffentlichen. Prognosen, Messwerte und verfügbare Satelliten- und Stationsbeobachtungen werden für die Auswertung archiviert.

## Schattenprofil von Hand korrigieren

Öffne **Schattenprofil korrigieren** in der WebUI. Wähle einen gespeicherten String und einen Kalendertag. Füge so viele Messpunkte wie nötig hinzu. Bei jeder Uhrzeit zeigt das Formular den gelernten Wert. Trage unter **Neu (W)** die gewünschte Leistung ein. Die Vorschau zeigt beide Kurven. Fahre mit der Maus über das Diagramm, um Uhrzeit und beide Leistungen zu lesen. Mit den Pfeiltasten gehst du im fokussierten Diagramm minutengenau vor und zurück. Mit **×** entfernst du einzelne Punkte. **Korrekturen speichern** übernimmt die Änderung. Entfernst du alle Punkte und speicherst, gilt wieder das gelernte Profil für diesen Tag.

Die Korrekturen wiederholen sich jährlich am selben Kalendertag und zur lokalen Uhrzeit der Anlage. Zwischen Punkten mit höchstens einer Stunde Abstand verläuft die Abweichung zur gelernten Kurve linear. Einzelne Punkte laufen innerhalb von 30 Minuten zu beiden Seiten in die gelernte Kurve zurück. Eine Korrektur am 29. Februar gilt in Schaltjahren.

Die Korrekturen liegen getrennt vom trainierten Profil und wirken nach dessen Interpolation. Sie bleiben nach erneutem Training erhalten. Beide Prognosereihen verwenden sie bei der nächsten Berechnung. Bereits archivierte Prognosen bleiben erhalten. Im Diagramm der WebUI siehst du die Minute genau. In InfluxDB erscheint die Wirkung im eingestellten Ausgaberaster.

### Einen Schatten über mehrere Tage eintragen

Öffne **Schattenprofil korrigieren → Mehrere Tage korrigieren** und wähle den String. Trage am ersten und letzten Tag jeweils Beginn und Ende des Schattens mit der erwarteten Leistung in Watt ein. Für jeden Tag dazwischen interpoliert der Container beide Uhrzeiten und beide Leistungen. Mit **Messpunkt hinzufügen** kannst du an beiden Randtagen weitere passende Stützpunkte ergänzen. Die Leistungskorrektur verläuft glatt durch die Punkte des jeweiligen Tages. Korrekturpunkte für einen einzelnen Kalendertag haben Vorrang. Der Zeitraum wiederholt sich jedes Jahr und kann über den Jahreswechsel reichen.

## Zwei Horizonte

| Reihe | Horizont | Ausgaberaster |
| --- | --- | --- |
| Schönwetterpotenzial | Heute plus 0–365 Tage. Standard 365. | 15, 30 oder 60 Minuten. Standard 60 Minuten. |
| Wetterprognose | Heute plus 0–6 Tage. Standard 1 Tag. | 5, 15, 30 oder 60 Minuten. Standard 5 Minuten. |

Die Schönwetterkurve verwendet die berechneten, gelernten und manuell korrigierten Teile des Anlagenprofils. Die Wetterprognose rechnet direkte, diffuse und reflektierte Strahlung unter Berücksichtigung der Verschattung in Leistung je Modulfläche um. Sie reicht so weit, wie Wetterdaten vorliegen. Ein feineres Ausgaberaster liefert mehr Diagrammpunkte bei gleicher Auflösung des Wettermodells.

Unter **Wettermodell** gibt es drei Länderprofile. Für jeden Zeitpunkt kommt das erste Modell der gewählten Reihenfolge zum Einsatz, das vollständige Wetterdaten liefert.

| Profil | Reihenfolge |
| --- | --- |
| DE · Deutschland | ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |
| AT · Österreich | C-LAEF AlpeAdria → ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |
| CH · Schweiz | ICON-CH1 → ICON-CH2 → ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |

Die WebUI markiert das Profil für die Anlagenkoordinaten als **★ Empfohlen**. Bei einer neuen Einrichtung ist es vorausgewählt. Bestehende Anlagen behalten ihr gespeichertes Modell, bis du ein anderes auswählst und speicherst. Die Erkennung verwendet lokale Ländergrenzen. Ein abweichender Wetterpunkt wirkt sich auf den Datenabruf aus. In derselben Liste stehen Einzelmodelle und die bisherige Kombination ICON-D2 → ICON-EU zur Wahl. Der Tooltip zeigt Modellstarts, Raster, Reichweiten und Ensemblegrößen. [Natural Earth](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-admin-0-countries/)

C-LAEF liefert Stundenwerte auf 1 km bis 60 Stunden, CH1 auf 1 km bis 33 Stunden und CH2 auf 2,1 km bis 120 Stunden. Die Prognosepunkte enthalten das tatsächlich verwendete Modell und seine Zeitauflösung. [GeoSphere Austria](https://data.hub.geosphere.at/dataset/nwp-v2-1h-1km) · [MeteoSchweiz](https://opendatadocs.meteoswiss.ch/de/e-forecast-data/e2-e3-numerical-weather-forecasting-model) · [DWD-Modelle bei Open-Meteo](https://open-meteo.com/en/docs/dwd-api)

**Wetterdaten prüfen** zeigt am Anlagenstandort oder am abweichenden Wetterpunkt, welche der gewählten Modelle vollständige Einstrahlungs- und Wetterwerte liefern. Die WebUI prüft auch vor dem Speichern. Fehlen dem bevorzugten Modell Daten am Wetterpunkt, prüft sie Standorte in 8 und 24 km Entfernung. **Wetterpunkt übernehmen** trägt einen gefundenen Vorschlag in die Wetterfelder ein. Der Anlagenstandort für Sonnenstand und Verschattung bleibt erhalten. Die Wetterquelle erhält die jeweils abgefragten Koordinaten. Die Leistungsmessungen bleiben in deiner Installation. Eine vorübergehende Störung des Wetterdiensts erscheint als eigener Status.

## InfluxDB-Ausgabe

Im Standardformat schreibt der Dienst in die gewählte Prognose-Datenbank. Zeitreihen liegen in `laufzeit` mit 90 Tagen Aufbewahrung. Archivierte Tagesergebnisse und Trainingsstatistiken verwenden die Standard-Aufbewahrungsregel der Datenbank.

| Messreihe | Wichtige Felder | Inhalt |
| --- | --- | --- |
| `laufzeit.forecast` | `w`, `issued_s`, `weather_model`, `weather_interval_min` | Kombinierte Leistungsprognose mit Livekorrektur bei verfügbaren Wechselrichterwerten. `model=prognose` |
| `laufzeit.weather_power` | `w`, `issued_s`, `weather_model` | Deterministische ICON-D2-Leistungsprognose vor der Livekorrektur. `model=d2` |
| `laufzeit.forecast_band` | `lower_w`, `upper_w`, `percentile`, `weather_model`, `weather_interval_min`, `ensemble_members`, `ensemble_issued_s`, `issued_s` | Grenzen der kombinierten Prognose bei `model=prognose` und direkte ICON-D2-Ensembleperzentile bei `model=d2` |
| `laufzeit.actual` | `w` | Gemessene PV-Leistung |
| `laufzeit.clear_power` | `w`, `issued_s` | Schönwetterpotenzial als Leistung |
| `laufzeit.daily_forecast` | `kwh`, `issued_s`, `weather_model` | Wetterbasierter Tagesertrag bei vollständiger Wetterabdeckung |
| `laufzeit.clear_daily` | `kwh`, `issued_s` | Schönwetterpotenzial als Tagesertrag |
| `laufzeit.forecast_runs` | `w`, `issued_s`, `source_issued_s` | Gespeicherte Kurzfristprognosen und stündliche Stichproben mit bis zu sechs Tagen Vorlauf |
| `laufzeit.day_ahead` | `kwh`, `issued_s`, `weather_model` | Erste vollständige Tagesprognose ab 06:00 Uhr je Vorlauf in Tagen |
| `laufzeit.scores` | `abs_error_w`, `predicted_w`, `actual_w` | Leistungsfehler der Kontrollprognosen |
| `daily` | `kwh` | Gemessener Tagesertrag und Referenzprognose vom Vortag |
| `daily_scores` / `training` | `error_kwh` / Trainingsstatistiken | Tagesfehler sowie Umfang und Zeitraum des Profiltrainings |

Der Zeitstempel bezeichnet die Zielzeit des Werts. `issued_s` enthält die Ausgabezeit in Unixsekunden. `scope` ist die String-ID oder `gesamt`. Der Tag `model` wählt die Prognosevariante aus. Archivierte Prognosestichproben enthalten beispielsweise `lead=15m` oder `lead=1d`.

In `forecast_band` stehen `lower_w` und `upper_w` in Watt. Bei `percentile=10` entsprechen sie der unteren Grenze P10 und der oberen Grenze P90. `model=d2` liefert die unveränderten ICON-D2-Ensemblegrenzen. `model=prognose` liefert die Grenzen um die kombinierte Prognose, die bei verfügbaren Wechselrichterwerten die Livekorrektur enthält. `ensemble_issued_s` speichert die Startzeit des Ensemblelaufs in Unixsekunden oder die Abrufzeit, wenn die Quelle keine Startzeit liefert.

### Benutzerdefinierte Ausgabe

Aktiviere **Benutzerdefiniert**, um zusätzlich gewählte Reihen in ein eigenes Schema zu schreiben. Der Export kann einen eigenen Server und Zugang, eine andere Datenbank und eine eigene Aufbewahrungsregel verwenden. Namen der Messreihen, Felder und Tags sind frei zuordenbar. Vorhandene Namen werden als Vorschläge geladen. Leistung lässt sich in W oder kW, Energie in kWh oder Wh ausgeben. Wähle einzelne Strings, die Gesamtanlage oder beides.

Beispiel für einen bestehenden Grafana-Aufbau. Wähle für **PV-Prognose** und **Gemessene PV-Leistung** dieselbe Messreihe `solar` und ordne das Feld `w` den Namen `prognose_w` und `ist_w` zu. Die Datenart bleibt zusätzlich über den Modell-Tag erkennbar. **Daten und Abfragen ansehen** zeigt Beispielzeilen im InfluxDB-Line-Protocol und passende InfluxQL-Abfragen.

Der Schreibtest schreibt einen Prüfpunkt in `pv_output_test`. Neue Aufbewahrungsregeln erhalten die eingestellte Laufzeit. Vorhandene Regeln werden übernommen. Bei Konflikten mit bestehenden Feldtypen meldet die Einrichtung den betroffenen Feldnamen.

## Grafana und Prognosekontrolle

Im Bereich **InfluxDB-Ausgabe** kannst du das Grafana-Dashboard als JSON herunterladen. Importiere es in Grafana und wähle eine InfluxQL-Datenquelle für die Standarddatenbank oder dein konfiguriertes Exportziel. Für InfluxDB 2.x verwendet Grafana den DBRP-Datenbanknamen und den Token am InfluxQL-Endpunkt. Bei benutzerdefinierter Ausgabe aktiviere die gewünschten Messreihen vor dem Download.

Über **Dachfläche** wechselst du zwischen Gesamtanlage und Strings. Die Zeitauswahl gilt für das gesamte Dashboard. **Heute**, **Morgen** und **Übermorgen** zeigen jeweils den vollständigen Kalendertag in der Dashboard-Zeitzone. **1 Tag** zeigt die letzten 24 Stunden. **3 Tage** ist der Standard und zeigt gestern bis morgen. **7 Tage** zeigt die beiden vergangenen Tage, heute und vier weitere Tage. **1 Monat** zeigt ab heute ungefähr einen Monat. Über das Ende des Wettermodells hinaus ist das Schönwetterprofil verfügbar.

- **PV-Leistung** zeigt die kombinierte Prognose, das Schönwetterprofil, ICON-D2 ohne Livekorrektur, die beobachtete Leistung und beide Prognosegrenzen.
- **Tagesertrag** zeigt je Datum die aktuelle Prognose, das Schönwetterpotenzial, den gemessenen Ertrag und die Prognose vom Vortag. Eine Spalte erscheint, wenn es im gewählten Zeitraum Werte dafür gibt. Einzelne fehlende Werte erscheinen als Gedankenstrich. Istwerte stehen für abgeschlossene Tage mit ausreichend Messwerten für die Tagessumme. Fehlende Messwerte bei Dunkelheit können mit null eingehen.
- **Grundlage des Schönwetterprofils** zeigt die berechneten, gelernten und manuell korrigierten Anteile. Bei der Gesamtanlage zeigt Grafana den Mittelwert über die Strings.
- **Fehler der Kurzfristprognose** zeigt die prozentuale Abweichung mit 15 Minuten Vorlauf. Positive Werte bedeuten eine Überschätzung, negative eine Unterschätzung. Die Kurve braucht eine gespeicherte Prognose und einen zugehörigen Messwert. Die Sonne muss über 5° stehen und die gemessene Leistung über null liegen. Fehlt eine dieser Voraussetzungen, bleibt eine Lücke.

Das Ersttraining liest die historische PV-Leistung für das Schönwetterprofil. Die Auswertung wächst mit den Prognosen und Messwerten, die Wattmorgen seit der Einrichtung speichert.

### Prognosegrenzen

InfluxDB speichert beide Leistungsprognosen und beide Prognosebänder je String und für `scope=gesamt`. Die D2-Grenzen nutzen dasselbe Ausgaberaster wie die deterministische D2-Prognose. Der Einzelwert kann außerhalb des Bands liegen. Ein neuer Lauf aktualisiert ab dem nächsten eingestellten Ausgabeintervall die künftigen Zeitpunkte, für die er Daten liefert.

Mit **Unteres Perzentil (%)** stellst du beide Grenzen ein. Der Standardwert 10 ergibt P10 und P90. Der Dienst berechnet je Ensemblemitglied einen PV-Verlauf mit derselben Verschattung. Er überträgt den Abstand der Quantile zum Ensemble-Median auf die kombinierte Prognose. Im RUC-Abschnitt stammt die direkte und diffuse Strahlung aus den 20 Originalmitgliedern des DWD, im Stundenraster. Temperatur und Wind stammen aus der deterministischen RUC-Prognose. Der Dienst prüft alle 15 Minuten auf Daten und lädt bereits verarbeitete GRIB-Werte desselben Laufs aus dem Arbeitsspeicher. Wenn RUC-Mitglieder für ein Intervall fehlen, können D2-, EU- oder Global-Ensembles die Grenzen liefern. Ohne Ensembleabdeckung fehlen die Grenzen. [DWD RUC-EPS](https://opendata.dwd.de/weather/nwp/v1/m/icon-d2-ruc-eps/) · [Open-Meteo Ensemble API](https://open-meteo.com/en/docs/ensemble-api)

CH1 und CH2 liefern 11 beziehungsweise 21 Mitglieder zur Berechnung jedes wählbaren Perzentils. C-LAEF liefert über die GeoSphere-Punkt-API drei feste Perzentile der Globalstrahlung. Der Dienst rechnet sie bei Einstellung 10 in PV-Leistung um. Diese Spanne ist eine Näherung aus drei Strahlungsszenarien. Bei anderen Perzentilen verwendet das österreichische Länderprofil verfügbare Ensembles weiter unten in der Kette. Für das einzeln gewählte C-LAEF-Modell stehen bei anderen Perzentilen keine neuen Grenzen zur Verfügung. [GeoSphere Austria](https://data.hub.geosphere.at/de/dataset/ensemble-v2-1h-1km)

Für die Prognosekontrolle vergleiche `forecast_runs` oder `day_ahead` mit den Istwerten zur selben Zielzeit. Damit prüfst du eine tatsächlich früher veröffentlichte Prognose. Die aktuelle Kurve in `forecast` kann sich bei jedem Wetterlauf ändern. Das lokale SQLite-Archiv speichert Eingaben, Ausgabestände und Modellversionen für eine spätere Auswertung.

## Fehlersuche

| Symptom | Erste Prüfung |
| --- | --- |
| Die InfluxDB-Auswahllisten sind leer | Prüfe, ob der Container die Serveradresse erreicht, und lade die Liste neu. Bei 2.x prüfe die Standard-DBRP-Zuordnung für den Quell-Bucket und die Rechte des Tokens. |
| Das Training findet wenige brauchbare Zeitfenster | Starte **Historie prüfen**. Prüfe Startdatum, Feld, Einheit und Messintervall je String. Profilvorschau und Trainingsstatus zeigen das Ergebnis. |
| Das importierte Dashboard zeigt keine Prognose | Starte den **Schreibtest** und prüfe das Containerprotokoll. Wähle in Grafana eine InfluxQL-Datenquelle für die Datenbank, die die Prognose empfängt. |
| Die Prognosegrenzen fehlen für einige Tage | Prüfe die Ensembleabdeckung für Wettermodell und Zeitpunkt. Die Prognosekurve kann über das Ende der Ensembledaten hinausreichen. |

## Automatisierte Einrichtung

`config.example.json` zeigt den Aufbau einer Konfigurationsdatei unter `/state/config.json`. Ohne Datei kannst du die Basiswerte auch über `PV_LATITUDE`, `PV_LONGITUDE`, `PV_ELEVATION`, `PV_TIMEZONE`, `PV_TRAIN_FROM`, `PV_STRINGS_JSON`, `PV_OUTPUT_DB`, `INFLUX_URL`, `INFLUX_USER` und `INFLUX_PASSWORD` setzen. Für die InfluxDB-2.x-Messquelle kannst du `INFLUX_VERSION=2`, `INFLUX_ORG` und `INFLUX_TOKEN` verwenden. Eine getrennte Prognoseverbindung steht als `output_influx` in der Konfigurationsdatei. Dieses Objekt verwendet dieselben Felder wie `influx`. Für InfluxDB 2.x sind das `version`, `url`, `org` und `token`. Die optional getrennte Exportverbindung steht in `export.influx`.

`PV_SETUP_PASSWORD` schützt den Zugang. Alternativ kann `PV_SETUP_PASSWORD_FILE` auf eine im Container lesbare Kennwortdatei zeigen. `PV_SETUP_BIND` und `PV_SETUP_PORT` legen die Compose-Portfreigabe fest. Im Datenvolume liegen Konfiguration, Trainingsdaten und Prüfarchiv. Sichere dieses Volume, wenn du den Container umziehst.

## Entwicklung

Modulübersicht, Schnittstellen und Prüfschritte für Beiträge stehen im [Entwicklungsleitfaden](DEVELOPMENT_de.md).
