# Wattmorgen administrieren

[English](ADMIN.md)

[Einrichtung](#einrichten) · [Wiederherstellung](#das-zustandsvolume-wiederherstellen) · [Training](#wie-das-erste-schönwetterprofil-entsteht) · [Prognosen](#zwei-horizonte) · [InfluxDB](#influxdb-ausgabe) · [Hausautomation](#hausautomation) · [Grafana](#grafana-und-prognosekontrolle) · [Fehlersuche](#fehlersuche)

## Container betreiben

Sichere vor einem Image-Update das gesamte Volume oder den Hostordner, der als `/state` eingebunden ist. Darin liegen die Anlagenkonfiguration mit InfluxDB-Zugängen, alle trainierten Profile, manuelle Schattenpunkte und das Prüfarchiv. Verwende für die Sicherung einen Speicherort mit eingeschränkten Zugriffsrechten. Für eine konsistente Kopie kannst du den Dienst kurz stoppen. Die Messdaten liegen separat in InfluxDB.

Für ein Update mit einem fortlaufenden Tag starte `docker compose pull` und anschließend `docker compose up -d`. Bei einem festen Versions-Tag wählst du zuerst den neuen Tag in `PV_IMAGE`. Behalte den Compose-Projektnamen oder den eingebundenen Appdata-Pfad bei, damit Wattmorgen seine bisherigen Daten weiterverwendet. Der [Entwicklungsleitfaden](DEVELOPMENT_de.md) erklärt den lokalen Build.

Der Startprozess setzt den Besitzer des Zustandsverzeichnisses auf `USER_ID:GROUP_ID` und wechselt für den Python-Dienst zu diesen IDs. Bei einem Wechsel auf andere IDs stelle vor dem Start sicher, dass auch vorhandene Dateien und Unterordner für den neuen Benutzer zugänglich sind. Wenn du bereits mit `--user` startest, muss das Volume für diese IDs vorbereitet sein. Beim Wechsel von einer vorhandenen Standardinstallation kannst du die bisherigen IDs `10001:10001` beibehalten.

Beim Start stehen die Wattmorgen-Version und der Spendenlink im Docker-Protokoll.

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
| Neue Anlage ohne aufgezeichnete PV-Leistung | Lass die **PV-Messwerte lesen (optional)** leer und trage die Moduldaten jedes Strings ein. Trage unter **InfluxDB → Prognosen speichern** ein beschreibbares Ziel ein. Die erste Prognose verwendet das berechnete Profil. |
| Vorhandene PV-Messungen in InfluxDB 1.x, Prognosen in 2.x | Wähle unter **PV-Messwerte lesen (optional)** Version 1.x und ordne die Leistungsfelder in W oder kW zu. Setze **PV-Messdaten verwenden ab** auf den gewünschten Trainingsbeginn. Aktiviere die **Eigene Verbindung für die Prognosedaten**, wähle 2.x und gib Organisation, Token und DBRP-Namen des Ziels an. Führe vor dem Speichern den **Schreibtest** aus. |

### Anmeldung und Einbettung

Standardmäßig fragt der Browser Benutzername und Passwort ab. Die Oberfläche startet auf Englisch. Über die Sprachauswahl oben rechts lässt sie sich sofort auf Deutsch umstellen. Die Sprache bleibt in diesem Browser gespeichert. Das Fragezeichen an jedem Einstellfeld erklärt den Wert und seine Wirkung. Auf Touchscreens lässt sich die Hilfe antippen. Beim Sprachwechsel bleiben laufende Eingaben erhalten. `PV_SETUP_USERNAME` steht auf `admin`. Das Passwort kommt aus `PV_SETUP_PASSWORD` oder der Datei in `PV_SETUP_PASSWORD_FILE`. Mit `PV_SETUP_AUTH=false` schaltest du diese Browserabfrage aus. `PV_SETUP_FRAME_ORIGINS` gibt die erlaubten Elternseiten als durch Leerzeichen getrennte Origins an, etwa `https://openhab.example.net`. Ohne Eintrag blockiert der Browser die Einbettung. Beschränke eine Oberfläche ohne Anmeldung am Proxy oder im Netz auf den vorgesehenen Zugriff.

### Ohne Messhistorie starten und die Anlage erweitern

Das Startprofil berechnet für jede Minute die Einstrahlung auf der Modulfläche und daraus die Leistung. Die Wetterprognose berechnet direkte, diffuse und reflektierte Strahlung auf derselben Fläche und berücksichtigt Temperatur und Wind. Das gilt auch bei vollständig gelerntem Schattenprofil. Wo die Messungen weniger Leistung zeigen als die unverschattete Dachfläche erwarten lässt, reduziert das Modell zuerst den Beitrag der direkten Sonne. So kann an bewölkten Tagen auch eine Fläche im Gebäudeschatten noch Leistung liefern. Wenn mehrere Strings denselben Wechselrichter nutzen, kannst du bei ihnen denselben Wechselrichternamen und dieselbe AC-Leistungsgrenze angeben. Die Strings teilen sich diese Grenze proportional. Sie gilt auch nach manuellen Korrekturen und nach der Wechselrichter-Livekorrektur. [pvlib zur Einstrahlung auf geneigten Flächen](https://pvlib-python.readthedocs.io/en/stable/reference/generated/pvlib.irradiance.get_total_irradiance.html)

Ein neuer String beginnt mit seinem Startprofil. Sobald sein Training genügend sonnige Messwerte für einen Abschnitt findet, blendet es dort zum gemessenen Verlauf über. Bei einer Erweiterung übernimmt der Container die Profile der bisherigen Strings mit unveränderter Messzuordnung. Eine komplett fehlende Messquelle kannst du später anschließen.

Für die Schönwetterkurve berechnet Wattmorgen aus den NASA-POWER-Monatsmitteln am Anlagenstandort typische Tageswerte für Lufttemperatur und Wind. Die Wetterprognose für den PV-Ertrag verwendet Temperatur und Wind des gewählten Wettermodells. Fehlt dessen Temperatur für ein Intervall, greift der typische Tageswert am Standort. [NASA POWER Klimamittel](https://power.larc.nasa.gov/docs/services/api/temporal/climatology/)

### InfluxDB-Versionen kombinieren

Für Messwerte wählst du die Version im Abschnitt **PV-Messwerte lesen (optional)**. Wenn die Prognosen auf einen anderen Server oder in eine andere InfluxDB-Version sollen, aktiviere unter **InfluxDB → Prognosen speichern** die **Eigene Verbindung für die Prognosedaten**. Die Messquelle kann zum Beispiel InfluxDB 1.x bleiben, während der Container die Prognosen nach InfluxDB 2.x schreibt. Auch die umgekehrte Kombination ist möglich. Der benutzerdefinierte Export kann zusätzlich eine dritte Verbindung verwenden.

- **InfluxDB 1.x** verwendet Benutzer und Kennwort, falls der Server eine Anmeldung verlangt.
- **InfluxDB 2.x** verwendet Organisation und API-Token. Die Messquelle wählt den Namen einer InfluxQL-Datenbank. Bei InfluxDB 2.x verweist dieser Name über eine DBRP-Zuordnung auf den Standard-Bucket. Falls der Bucket in der Auswahlliste fehlt, prüfe die Zuordnung und die Leserechte des Tokens. [InfluxDB DBRP-Zuordnungen](https://docs.influxdata.com/influxdb/v2/query-data/influxql/dbrp/)
- Für die Ausgabe unter InfluxDB 2.x verwendet der Container vorhandene Zuordnungen oder erstellt die benötigten Buckets und Zuordnungen. Standardmäßig sind das `pv_prognose` für Tagesreferenzen und `pv_prognose/laufzeit` für Zeitreihen. Der Token braucht dazu die passenden Rechte für Organisation, Buckets und DBRP. Mit vorab eingerichteten Buckets und passenden Zuordnungen bleibt deren Aufbewahrung erhalten.

#### Geländehorizont

Klicke im Reiter **Standort** auf **Horizont von PVGIS abrufen** und prüfe die Höhenwinkel in der Vorschau. **Speichern und starten** übernimmt den Horizont. Wattmorgen sendet für diesen Abruf den eingetragenen Breiten- und Längengrad an PVGIS. Die geladene Horizontlinie bleibt lokal gespeichert und funktioniert auch offline. Bei einem anderen Standort rufst du sie neu ab. Zum Abschalten klicke **Horizont entfernen** und speichere. [PVGIS-Geländehorizont](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/using-pvgis-5/pvgis-5-tools/horizon-profile_en)

Der Horizont beschreibt Hügel und Berge. Steht die Sonne dahinter, entfällt das Direktlicht. Diffuses und reflektiertes Licht bleiben in der Berechnung. Schatten durch Bäume und Gebäude erfasst Wattmorgen weiterhin aus den PV-Messungen und über manuelle Korrekturen. Manuelle Wattwerte haben Vorrang. Beim Aktivieren oder Ersetzen trainiert Wattmorgen erneut, wenn PV-Messreihen zugeordnet sind. Beim Abschalten kann es ein passendes früheres Profil für diese Einstellung weiterverwenden.

Überquert die Sonne den Geländehorizont innerhalb einer Viertelstunde, mittelt Wattmorgen für das veröffentlichte Schönwetterprofil die berechneten Minutenwerte. So fließen die Minuten mit direkter Sonne in die angezeigte Leistung und den Tagesertrag ein.

## Welche Daten braucht das Training?

- Momentane elektrische PV-Leistung pro String als Zahl. Verwende ein historisches Leistungsfeld. Ein fortlaufender Energiezähler in Wh oder kWh muss vorher in Leistung umgerechnet werden.
- Möglichst minütliche Abtastung. Das Training verlangt pro Viertelstunde mindestens sechs Messungen und insgesamt ausreichend sonnige Messfenster. Eine Historie über mehrere Jahreszeiten verbessert die Abdeckung.
- Leserechte auf den Quelldatenbanken und Schreibrechte in einer separaten Prognose-Datenbank. Falls der Zugang keine Datenbanken oder Aufbewahrungsregeln anlegen darf, richte diese vorher in InfluxDB ein.

### Wetterdaten fürs Schattentraining

Unter **Training → Datengrundlage fürs Schattentraining** kannst du ERA5 und die Wetterstation unabhängig wählen. Sind beide ausgeschaltet, lernt Wattmorgen aus PV-Leistung und Sonnenstand. ERA5 ergänzt historische Wetterdaten für den Anlagenstandort. Du kannst eine Station von DWD, GeoSphere Austria oder MeteoSchweiz oder eine CSV-Datei mit oder ohne ERA5 verwenden. Bei beiden aktiven Quellen ergänzen Stationsmessungen ERA5. Mit Station allein verwendet Wattmorgen die Einstrahlung zur Auswahl von Trainingsfenstern. Wo geeignete Strahlungs-, Temperatur- und Windwerte zusammen vorliegen, lernt es auch die Abschattung des direkten Sonnenlichts. In Stationslücken nutzt es PV-Leistung und Sonnenstand.

Bei einer neuen Einrichtung mit PV-Historie sind **Satellitenstrahlung am Anlagenstandort** und ERA5 vorausgewählt. Die Auswahl findest du unter **Wetterquellen fürs Training einstellen → Zusätzliche Wetterdaten**. Sie hilft besonders bei einem String und bei mehreren ähnlich ausgerichteten Strings. Auch an einem wechselhaften Tag kann ein stabil sonniger Vor- oder Nachmittag brauchbar sein. Wattmorgen prüft die direkte Einstrahlung je Dachfläche. Wattmorgen verwendet je nach Zeitraum und Abdeckung DWD Meteosat (10 Minuten), EUMETSAT LSA SAF (15 Minuten) oder SARAH‑3 (30 Minuten). Wo Satellitenwerte vorliegen, haben sie bei Global- und Diffusstrahlung Vorrang. ERA5 ergänzt Lufttemperatur, Wind und Schnee und überbrückt Lücken in der Strahlungsreihe. Mit ausgeschaltetem ERA5 helfen Satellitenwerte bei der Auswahl sonniger Trainingsfenster. Für das Direktlichtprofil braucht es zusätzlich geeignete Temperatur- und Windwerte. Der Abgleich zeigt Tage mit passenden Satelliten- und PV-Werten. Die künftige Wetterprognose stellst du separat im Reiter **Prognose-Einstellungen** ein. [Satellitenarchiv und Datenanbieter](https://open-meteo.com/en/docs/satellite-radiation-api)

Kleine Wolken unterhalb der Satellitenauflösung, Schnee, ungemessene Abregelung und gemeinsame Verschattung können ähnliche PV-Verläufe erzeugen. Das Training zieht unabhängige Strahlungsdaten, wiederkehrende Messungen bei ähnlichem Sonnenstand und hinterlegte Wechselrichtermesswerte heran. Bei wenig Messgrundlage erhält das berechnete Profil mehr Gewicht. Prüfe wiederkehrende Schattenkanten mit Messungen an klaren Tagen oder hinterlege bei Bedarf eine manuelle Korrektur.

Feine Strahlungswerte helfen, wiederkehrende Schatten und zu hohe oder zu niedrige Abschnitte im Schönwetterprofil zu erkennen. Halbstündliche Werte können zusammen mit feineren Messungen länger anhaltende Abweichungen belegen. Für eine Anhebung müssen zusätzliche Tage übereinstimmen und genügend Licht auf die Dachfläche fallen.

Ändert sich die Verschattung, etwa nach einem Baumschnitt, kann Wattmorgen jüngere Messungen bevorzugen. Dafür braucht es mindestens vier unabhängig belegte Sonnentage aus der jüngsten Saison, verteilt auf beide Seiten des betreffenden Kalendertags. Der neue Verlauf muss sich mindestens 20 Minuten am Stück von früheren sonnigen Messungen unterscheiden. Die Strahlungsdaten müssen die Änderung stützen.

Nach diesen Anpassungen prüft Wattmorgen die verbliebenen kurzen Richtungswechsel anhand lückenloser sonniger Messfenster an verschiedenen Tagen. Stützen die Fenster den Richtungswechsel nicht, verbindet Wattmorgen die angrenzenden Kurvenabschnitte. Für die Anpassung des Diffusanteils braucht es mehrere Tage mit stabiler Strahlung und wenig direktem Licht auf der Dachfläche.

Eine einzelne Stelle im gelernten Profil für direktes Sonnenlicht kann einen kurzen Einbruch in der Prognose verursachen. Wattmorgen verringert ihren Einfluss, wenn die benachbarten Sonnenstände und das aus PV-Leistungsmessungen gelernte Profil für einen gleichmäßigeren Verlauf sprechen. Ein passender Einbruch im PV-Profil oder eine nahe Geländekante erhält die Verschattung.

Eine bestehende Anlage mit anderer Trainingsgrundlage erhält einmalig einen Hinweis. **Übernehmen und neu trainieren** stellt die Wetterquellen fürs Training um und baut das Schattenprofil neu auf. **Hinweis ausblenden** lässt die Einstellungen bestehen. Ändert sich bei einem Image-Update die Profilversion, trainiert Wattmorgen die gespeicherten PV-Messquellen im Hintergrund neu. Beim üblichen Neustart verwendet es das aktuelle Profil weiter. Sind Satellitenwerte vorübergehend unerreichbar, verwendet Wattmorgen ein passendes vorhandenes Satellitenprofil weiter. Beim ersten Training nutzt es in diesem Fall die übrigen verfügbaren Wetter- und PV-Daten.

Unter **Satellitenauswahl** kannst du die Automatik, eine Einzelquelle oder eine eigene Reihenfolge wählen. Die Automatik verwendet pro Stunde die Quelle mit den meisten gültigen Minuten. Bei Gleichstand gewinnt die feinere Auflösung. Mit eigener Reihenfolge entscheidet deine Priorität bei gleicher Abdeckung. Eine Ersatzquelle kann unvollständige Stunden ergänzen. Für eine Einzelquelle lässt du beide Ersatzfelder leer.

**Passende Wetterdaten finden** prüft die gewählte PV-Historie, die Satellitenarchive und die zehn nächsten Stationskandidaten. Ein Tag zählt, wenn PV-Messungen und mindestens 60 Minuten mit Global- und Diffusstrahlung vorliegen und die Globalstrahlung dabei mindestens 80 W/m² beträgt. Wattmorgen bevorzugt die nächste geeignete Station bis 10 km und 120 m Höhenunterschied. Sie muss mindestens 60 % der PV-Tage und 80 % der von der automatischen Satellitenkette abgedeckten Tage erreichen. Andernfalls empfiehlt Wattmorgen bei ausreichender Satellitenabdeckung die feinste Einzelquelle, die jeweils mindestens 95 % der Tage, der gültigen Minuten und der Minuten mit 10- oder 15-Minuten-Daten der Kette erreicht. Andernfalls empfiehlt es die Kette. Der Bericht zeigt je Quelle die zeitliche Überschneidung sowie Entfernung und Höhe der Station oder die Satellitenauflösung. Fehlgeschlagene Archivprüfungen sind separat markiert. **Empfehlung übernehmen** füllt die Felder. **Speichern und starten** aktiviert die Auswahl.

**Stationen in der Nähe suchen** vergleicht Entfernung, Höhenlage und verfügbare Strahlungswerte im Trainingszeitraum. Für eine Empfehlung braucht eine Station mindestens 90 Tage mit Global- und Diffusstrahlung in allen vier Jahreszeiten. Sie darf höchstens 35 km entfernt und 150 m höher oder tiefer als der Standort liegen. **Stationsdaten mit PV-Historie abgleichen** zeigt den tatsächlichen Überlappungszeitraum je Messgröße. CSV-Dateien lassen sich in `/state/weather-stations/stations.json` registrieren. Die Wetterprognose hat eine eigene Einstellung. Stationsquellen sind [DWD Open Data](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/), [GeoSphere Austria, CC BY 4.0](https://data.hub.geosphere.at/de/dataset/klima-v2-10min) und [MeteoSchweiz Open Data](https://opendatadocs.meteoswiss.ch/de/a-data-groundbased/a1-automatic-weather-stations).

Eine eigene Station lässt sich als UTF-8-CSV mit Komma als Trennzeichen in `/state/weather-stations/` ablegen. Gib den Dateinamen ein. Die Spalte `time` braucht ISO 8601 mit Zeitversatz, etwa `2025-05-11T09:05:00Z`. Ergänze mindestens eine der Spalten `ghi_w_m2`, `dhi_w_m2`, `temp_c` und `wind_m_s`. Bei Mittelwerten ist die Intervallmitte der Zeitstempel. Wattmorgen ordnet Messwerte mit höchstens fünf Minuten Abstand zu. Temperatur und Wind können das Archiv einzeln ergänzen. Gemeinsam vorliegende Global- und Diffusstrahlung können sonnige Fenster bestätigen. Aufeinanderfolgende Messmittel von 1 bis 15 Minuten können zusätzlich das Profil für direktes Sonnenlicht stützen. Wattmorgen ordnet die PV-Leistung denselben Messintervallen zu und bestätigt jeden Sonnenstand an mindestens drei unabhängigen Tagen. Auch gleichmäßig sonnige Stunden aus dem Wetterarchiv am Anlagenstandort stützen das Direktlichtprofil, wenn die PV-Minutenwerte an mindestens fünf unabhängigen Tagen übereinstimmen. Bei gleicher Sonnenposition haben bestätigte kurze Stationsintervalle Vorrang. Stundenwerte einer Wetterstation und reine Globalstrahlung helfen bei der Einordnung des Wetters.

Mit ERA5 schätzt das Training die historische Modultemperatur aus Einstrahlung, Lufttemperatur und Wind und rechnet die PV-Messwerte auf 25 °C um. Im Modus mit Station allein fließen geeignete Temperatur- und Windmessungen in die Berechnung der Direktlichtabschattung ein. Pro String kannst du den Leistungskoeffizienten in %/°C aus dem Datenblatt angeben. Ohne Angabe verwendet Wattmorgen −0,4. Für die Vorhersage gelten weiterhin die prognostizierte Temperatur und der Wind.

## Speichern und Trainingsdauer

Während des Trainings stehen der laufende Schritt und der Gesamtfortschritt oben in der WebUI. Im Reiter **Schattentraining** siehst du zusätzlich die verwendeten Daten und den Fortschritt im aktuellen Schritt. Wattmorgen zeigt nur die Schritte für deine Einstellungen, etwa ERA5, Satelliten- oder Stationsdaten und den gespeicherten PVGIS-Horizont.

**Speichern und starten** meldet, ob die Einstellungen unverändert sind, Wattmorgen ein vorhandenes Profil verwenden kann oder das Schattentraining startet. Änderungen am Standort, an der zugeordneten PV-Historie, an den Moduldaten gemessener Strings oder an den historischen Wetterquellen lösen ein Training aus, wenn kein passendes Profil vorliegt. Prognosehorizont, Export und manuelle Schattenpunkte verwenden das gelernte Profil weiter. Eine Anlage ohne zugeordnete Messwerte verwendet ihr berechnetes Profil. Der Trainingsstatus zeigt, ob der Lauf eingeplant ist, welche Phase läuft und wie viel Prozent abgeschlossen sind. Am Ende steht die Laufzeit oder die Fehlerursache.

Ein manuelles Neutraining fragt auch die zwischengespeicherten PV-Messungen abgeschlossener Monate erneut ab. Ändert sich die Geometrie, Messzuordnung oder Trainingsquelle, verwenden die betroffenen Strings zunächst ihr berechnetes Profil, bis verwertbare Messungen für ein neues Lernprofil vorliegen.

Öffne **Schattentraining** und klicke **Schattenprofil neu trainieren**. Dafür muss mindestens ein PV-String mit einer Messreihe gespeichert sein. Das Training verwendet die gespeicherten Einstellungen. Neben dem Button siehst du, ob das Training eingeplant ist, wie weit es ist und ob es erfolgreich war. Bis zum Abschluss verwendet die Prognose das bisherige Profil. Gespeicherte manuelle Korrekturen haben auch im neuen Profil Vorrang.

## Wie das erste Schönwetterprofil entsteht

1. Der Container liest die Historie ab dem gewählten Datum. Für die Qualitätsprüfung fasst er sie in 15-Minuten-Fenstern zusammen. Für das Profil lädt er die einzelnen Leistungsmessungen im Minutenraster.
2. Je String vergleicht er jedes Fenster mit hohen tatsächlichen Leistungen bei ähnlicher Jahres- und Sonnenzeit. Historische Wetterwerte liefern zusätzliche Hinweise auf Einstrahlung, Bewölkung und Schnee. Bei tief stehender Sonne können fein aufgelöste Strahlungsdaten einen sonnigen Abschnitt durch anhaltende direkte Einstrahlung und einen niedrigen Diffusanteil bestätigen. Sonnige Vormittage und Nachmittage können für sich zum Profil beitragen. Bei optional konfigurierter AC-Grenze werden auch Zeiten mit abgeregeltem Wechselrichter ausgesondert.
3. Gleichzeitige Einbrüche auf mehreren ausreichend besonnten Strings werden als gemeinsame Störung der Einstrahlung verworfen. Der Filter vergleicht kurze Einbrüche mit den Minuten davor und danach und prüft längere Übergänge auch gegen den helleren Abschnitt auf einer Seite. Ein Einbruch auf einer einzelnen Dachfläche zählt weiter als möglicher lokaler Schatten.
4. Für jeden String entsteht ein Raster mit 366 Kalendertagen und 1.440 Positionen nach Sonnenzeit. Aus mehreren bestätigten Messungen für denselben Punkt übernimmt das Modell den Median. Fehlende Kalendertage werden zwischen den nächstliegenden sonnigen Messfenstern davor und danach interpoliert, auch über den Jahreswechsel.
5. Anschließend sucht der Container den höchsten plausiblen historischen Wert pro String, Kalendertag und Sonnenminute. Liegt er über dem bisherigen Profil, kann er den interpolierten Wert oder einen niedrigeren Median aus bestätigten Messungen ersetzen. Benachbarte Messungen und der Verlauf im fertigen Profil helfen, isolierte Spitzen zurückzuweisen. Gibt es für eine Sonnenminute praktisch keine brauchbare historische Grundlage, kann sie im Profil bei 0 W bleiben.
6. Für kurze Täler prüft der Dienst hellere Messwerte vor und nach dem Kalendertag. Mehrere Messungen müssen die höhere Leistung über den gesamten Abschnitt stützen. Bei Hochpunkten prüft er zusätzlich, ob Höhe und Form an vergleichbaren Tagen wiederkehren. Zeigen genügend Messungen auf beiden Seiten des Datums, dass die Beule untypisch ist, verbindet er die umliegenden Stützpunkte zu einer glatten Kurve. Wiederkehrende Schattenkanten und Einbrüche behalten ihre Minutenauflösung. An einer bestätigten fallenden Kante gleicht der Dienst kurze Gegenbewegungen aus.

Die Dämmerung lernt das Modell aus historischen Leistungswerten bei niedrigem Sonnenstand. Dafür vergleicht es Messungen in derselben Jahreszeit und wertet Morgen und Abend getrennt aus. Die Kurve geht bei steigender Sonne schrittweise ins normale Schattenprofil über. Stabiles gemessenes Direktlicht kann diesen Übergang beim Training stützen. Gut belegte Beobachtungstage zählen über mehrere Jahre einzeln. Wenn die Leistung bei nachgewiesenem Sonnenschein an mehreren vergleichbaren Tagen niedrig bleibt, begrenzen diese Messwerte die Kurve im Schattenabschnitt. Bei reinen PV-Messwerten trägt die berechnete Kurve weiter bei, wenn sich der damalige Sonnenschein nicht bestätigen lässt. Nutze bei einem String oder mehreren gleich ausgerichteten Strings passende Satelliten- oder Stationsdaten, wenn sie verfügbar sind.

Wattmorgen schließt Messwerte vom Training aus, wenn die Leistung über längere Zeit weit über der bei diesem Sonnenstand möglichen Leistung der Modulfläche liegt. So kann auch bei einem einzelnen String auffallen, dass alte Messwerte zu einer anderen Dachfläche gehören. Zeigen mehrere sonnige Messfenster vor und nach einem Kalendertag höhere Leistung, kann Wattmorgen einen auffälligen Einbruch an diesem Tag bis zur belegten Leistung anheben. Zwei unabhängige niedrige Messungen am selben Kalendertag können den Einbruch bestätigen.

## Schattenprofil und Live-Korrektur

- **Schattenprofil.** Wattmorgen prüft den Tag eine Stunde nach Sonnenuntergang am Standort. Mit fein aufgelöster Satelliten- oder Stationsstrahlung kann es frische PV-Messungen nutzen, bevor ERA5 vorliegt. Bei aktivem ERA5 ergänzen aktuelle Angaben zu Temperatur, Wind und Schneehöhe von Open-Meteo das Archiv. Sonnige Abschnitte bestätigt die gemessene Strahlung. Mit ERA5 als einziger Wetterquelle kommen etwa sechs Tage Archivverzögerung hinzu. Offene Prüfungen bleiben über Neustarts in der Warteschlange und werden nach einer Stunde wiederholt. Sobald ein Tag abgearbeitet ist, verschwindet er aus der Liste. Das gilt auch für bewölkte Tage mit vollständigen Messwerten. Ein weiterhin unvollständiger Tag wird protokolliert und aus der Liste entfernt, sobald er mehr als acht Tage hinter dem zuletzt abgeschlossenen Tag liegt. Später eintreffende Daten kann das normale historische Training weiterhin aufnehmen. Nach erfolgreichem Training verwendet die nächste Prognose das neue Profil.
- **Arbeitsspeicher beim Training.** Wattmorgen lagert Zwischenergebnisse in einer temporären Datei im Datenverzeichnis aus. Auf dem `/state`-Volume braucht es freien Platz für die Trainingsdaten und diese Datei. Die Monats- und Stringstatistik verwendet dieselben Berechnungen. Während des Trainings bleibt das bisherige passende Profil für die Prognose in Gebrauch.
- **Live-Korrektur.** Die jüngsten vollständigen Wechselrichtermessungen zeigen, wie viel Leistung die Dachflächen gerade liefern. In der kombinierten Kurve hat dieses Signal bis Minute 15 Vorrang. Danach geht die Kurve bis Minute 60 schrittweise auf die wetterbasierte PV-Leistung über. Wettervergleiche und Prognosefehler dienen der Auswertung. Die PV-Prognose für spätere Zeitpunkte entsteht aus den Wetterdaten und dem Schattenprofil.

Die Wetterdaten gehen so ein, wie die Modelle sie veröffentlichen. Prognosen, Messwerte und verfügbare Satelliten- und Stationsbeobachtungen werden für die Auswertung archiviert.

## Schattenprofil von Hand korrigieren

Öffne **Schattenkorrektur** in der WebUI. Wähle einen gespeicherten String und einen Kalendertag. Füge so viele Messpunkte wie nötig hinzu. Bei jeder Uhrzeit zeigt das Formular den gelernten Wert. Trage unter **Neu (W)** die gewünschte Leistung ein. Die Vorschau zeigt beide Kurven. Fahre mit der Maus über das Diagramm, um Uhrzeit und beide Leistungen zu lesen. Mit den Pfeiltasten gehst du im fokussierten Diagramm minutengenau vor und zurück. Mit **×** entfernst du einzelne Punkte. **Korrekturen speichern** übernimmt die Änderung. Entfernst du alle Punkte und speicherst, gilt wieder das gelernte Profil für diesen Tag.

Die Korrekturen wiederholen sich jährlich am selben Kalendertag und zur lokalen Uhrzeit der Anlage. Zwischen Punkten mit höchstens einer Stunde Abstand verläuft die Abweichung zur gelernten Kurve linear. Einzelne Punkte laufen innerhalb von 30 Minuten zu beiden Seiten in die gelernte Kurve zurück. Eine Korrektur am 29. Februar gilt in Schaltjahren.

Manuelle Beobachtungen und bestätigte Schönwettermessungen zählen zur selben Sonnenminute bis zu dreifach gegenüber regulären Messwerten. Wattmorgen sucht für das Beobachtungsdatum nach Temperatur und Wind in historischen Mess- oder Archivdaten, dann in einem zuvor gespeicherten Wetterlauf und schließlich im Klimamittel des Standorts. Unsichere Temperatur- und Windwerte verringern den Einfluss. Für ältere Punkte ohne Beobachtungsjahr gilt das Klimamittel. Die Korrektur läuft zur nächsten unabhängigen Messung aus, spätestens nach sieben Kalendertagen in jede Richtung. Wattmorgen behält die ursprünglichen Korrekturen und wendet die aktuelle Berechnung nach dem Update automatisch darauf an.

Das Speichern oder Entfernen einer Korrektur plant für Anlagen mit PV-Historie ein Training ein. Die nächste Prognose berücksichtigt die Änderung schon während des Trainings. Bei einer Anlage mit reinen Moduldaten wirkt sie auf die berechnete Kurve. Die WebUI zeigt die Minute, InfluxDB das eingestellte Ausgaberaster.

#### Upgrade von 1.1.0 auf 1.2.0

Wenn du historische PV-Messwerte verwendest, lernt Wattmorgen nach dem Image-Upgrade das bisherige Profil V11 als V12 neu. Deine Einstellungen, Korrekturpunkte und Schönwettermeldungen bleiben erhalten. Sobald das Training fertig ist, verwendet Wattmorgen das neue Profil. Den Fortschritt siehst du unter **Schattentraining**. Bei einem späteren Container-Neustart lädt Wattmorgen das gespeicherte Profil V12 wieder.

## Einen Schönwettertag melden

Öffne **Schattenkorrektur → Schönwettertag melden** und wähle heute oder gestern. Die Vorschau zeigt das bisherige Schönwetterprofil, die gemessene Leistung und die geschätzte Kurve mit stärkerer Gewichtung. Gespeicherte Watt-Korrekturen wirken weiterhin auf die erzeugte Prognose. Dafür liest Wattmorgen die Messwerte des gewählten Tages. Prüfe die Kurven und bestätige, dass es im Zeitraum keine nennenswerte Bewölkung, keinen Schnee auf den Modulen und keine sonstige Störung gab. **Heute prüfen** erfasst den Tag bis zur letzten vollständigen Viertelstunde. Du kannst die Meldung später verlängern. **Gestern prüfen** erfasst den gesamten Tag in der Anlagenzeitzone.

Erst nach der Bestätigung plant Wattmorgen das Training ein und gewichtet die geeigneten PV-Messwerte stärker. In das Jahresprofil fließt auch die übrige PV-Historie ein. Die fertig trainierte Kurve kann deshalb von der Vorschau abweichen. Treffen Meldungen mehrerer Jahre am selben Kalendertag und zur selben Sonnenminute zusammen, gilt der jüngste geeignete Meldewert. Ältere Meldungen liefern weiterhin die Minuten, die eine neuere Meldung offenlässt. Ein gemeldeter Wert zählt dreifach gegenüber dem Median der übrigen geeigneten Messwerte. Sind beide Werte vorhanden, beträgt sein Anteil bis zu 75 %. Der Einfluss nimmt bis zur nächsten unabhängigen Messung ab und endet spätestens sieben Kalendertage vor oder nach der Meldung. Die Messwertprüfung greift weiterhin. In der Liste siehst du, wie viele Viertelstunden für das Profil geeignet waren. **Kurve ansehen** wählt das Datum in der oberen Grafik der Schattenkorrektur aus und blendet die gemessene Leistung des Strings bis zum bestätigten Zeitpunkt ein. Fehlende Messwerte bleiben als Lücken sichtbar. **Meldung zurücknehmen** plant ein Training ohne die zusätzliche Gewichtung ein. Solange eine zurückgenommene Meldung noch im aktiven Profil wirkt, bleibt der Auftrag auch nach einem Neustart offen. Eine neue Meldung mit fehlenden Messwerten kann nach neun Tagen auf die reguläre Historienprüfung warten. Manuelle Watt-Korrekturen wirken beim Speichern oder Entfernen direkt auf die Prognose.

### Einen Schatten über mehrere Tage eintragen

Öffne **Schattenprofil korrigieren → Mehrere Tage korrigieren** und wähle den String. Trage am ersten und letzten Tag jeweils Beginn und Ende des Schattens mit der erwarteten Leistung in Watt ein. Für jeden Tag dazwischen interpoliert der Container beide Uhrzeiten und beide Leistungen. Mit **Messpunkt hinzufügen** kannst du an beiden Randtagen weitere passende Stützpunkte ergänzen. Die Leistungskorrektur verläuft glatt durch die Punkte des jeweiligen Tages. Korrekturpunkte für einen einzelnen Kalendertag haben Vorrang. Der Zeitraum wiederholt sich jedes Jahr und kann über den Jahreswechsel reichen.

## PV-Prognose in der WebUI

Öffne **PV-Prognose** und wähle **Heute**, **Morgen** oder **Übermorgen**. Du kannst die Gesamtanlage oder eine einzelne Dachfläche ansehen. Das Diagramm bietet Schönwetterprofil, Wetterprognose ohne Livekorrektur sowie die obere und die untere Ensemblegrenze ohne Livekorrektur. Jede Linie lässt sich einzeln einblenden. Per Maus, Touch oder Pfeiltasten liest du die Leistung und die Uhrzeit am Anlagenstandort ab.

Die WebUI liest aus der Standardausgabe der eingerichteten InfluxDB. Ein benutzerdefinierter Export schreibt zusätzliche Reihen. Fehlende Messpunkte und Zeiträume ohne Ensemble erscheinen als Lücken. Liegt der Tag außerhalb des gespeicherten Prognosezeitraums, kannst du diesen unter **Prognose-Einstellungen** erweitern. Bei einem Verbindungsfehler prüfst du das Ausgabeziel im Reiter **InfluxDB**.

## Zwei Horizonte

| Reihe | Horizont | Ausgaberaster |
| --- | --- | --- |
| Schönwetterpotenzial | Heute plus 0–365 Tage. Standard 365. | 15, 30 oder 60 Minuten. Standard 60 Minuten. |
| Wetterprognose | Heute plus 0–6 Tage. Standard 1 Tag. | 5, 15, 30 oder 60 Minuten. Standard 5 Minuten. |

Die Schönwetterkurve verwendet die berechneten, gelernten und manuell korrigierten Teile des Anlagenprofils. Wattmorgen berechnet auch die Schönwetterkurve und das Tagespotenzial von gestern neu. So basiert der Vergleich über Mitternacht hinweg auf dem aktuellen Profil. Die Wetterprognose rechnet direkte, diffuse und reflektierte Strahlung unter Berücksichtigung der Verschattung in Leistung je Modulfläche um. Sie reicht so weit, wie Wetterdaten vorliegen. Ein feineres Ausgaberaster liefert mehr Diagrammpunkte bei gleicher Auflösung des Wettermodells.

Unter **Wettermodell** gibt es drei Länderprofile. Für jeden Zeitpunkt kommt das erste Modell der gewählten Reihenfolge zum Einsatz, das vollständige Wetterdaten liefert.

| Profil | Reihenfolge |
| --- | --- |
| DE · Deutschland | ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |
| AT · Österreich | C-LAEF AlpeAdria → ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |
| CH · Schweiz | ICON-CH1 → ICON-CH2 → ICON-D2-RUC → ICON-D2 → ICON-EU → ICON Global |

Die WebUI markiert das Profil für die Anlagenkoordinaten als **★ Empfohlen**. Bei einer neuen Einrichtung ist es vorausgewählt. Bestehende Anlagen behalten ihr gespeichertes Modell, bis du ein anderes auswählst und speicherst. Die Erkennung verwendet lokale Ländergrenzen. Ein abweichender Wetterpunkt wirkt sich auf den Datenabruf aus. In derselben Liste stehen Einzelmodelle und die bisherige Kombination ICON-D2 → ICON-EU zur Wahl. Der Tooltip am Feld **Wettermodell** zeigt für alle verfügbaren Modelle Laufintervalle, Raster, Reichweite und Ensembledaten, soweit hinterlegt. In der eigenen Kette erklärt jedes der drei Felder zusätzlich das gewählte Modell. [Natural Earth](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-admin-0-countries/)

C-LAEF liefert Stundenwerte auf 1 km bis 60 Stunden, CH1 auf 1 km bis 33 Stunden und CH2 auf 2,1 km bis 120 Stunden. Die Prognosepunkte enthalten das tatsächlich verwendete Modell und seine Zeitauflösung. [GeoSphere Austria](https://data.hub.geosphere.at/dataset/nwp-v2-1h-1km) · [MeteoSchweiz](https://opendatadocs.meteoswiss.ch/de/e-forecast-data/e2-e3-numerical-weather-forecasting-model) · [DWD-Modelle bei Open-Meteo](https://open-meteo.com/en/docs/dwd-api)

**Wetterdaten prüfen** zeigt am Anlagenstandort oder am abweichenden Wetterpunkt, welche der gewählten Modelle vollständige Einstrahlungs- und Wetterwerte liefern. Die WebUI prüft auch vor dem Speichern. Fehlen dem bevorzugten Modell Daten am Wetterpunkt, prüft sie Standorte in 8 und 24 km Entfernung. **Wetterpunkt übernehmen** trägt einen gefundenen Vorschlag in die Wetterfelder ein. Der Anlagenstandort für Sonnenstand und Verschattung bleibt erhalten. Die Wetterquelle erhält die jeweils abgefragten Koordinaten. Die Leistungsmessungen bleiben in deiner Installation. Eine vorübergehende Störung des Wetterdiensts erscheint als eigener Status.

### Eigene Wetterkette

Wähle unter **Prognose → Wettermodell** die **Eigene Wetterkette** und je ein Modell für kurz, mittel und lang. Für jeden Zielzeitpunkt gilt das erste Modell mit vollständigen Wetterdaten. Die Reichweite der verfügbaren Läufe bestimmt den Übergang. Dasselbe Modell ist in allen drei Feldern zulässig. Wattmorgen ruft es pro Aktualisierung einmal ab.

Kommt um 11:00 Uhr ein Lauf mit Daten ab 12:00 Uhr an, übernimmt er ab 12:00 Uhr. Vergangene Zeitpunkte behalten die gespeicherte Vorhersage. Die Prognosegrenzen verwenden das Ensemble des aktiven Modells, soweit es den Zeitpunkt abdeckt. Fehlt für dieses Modell und Intervall ein Ensemble-Mittel, liefert der Hauptlauf den Wert.

Neben den Modellen der Länderprofile bietet die Auswahl AROME France, ARPEGE Europe, DMI und KNMI HARMONIE-AROME, CHMI ALADIN/ALARO, ECMWF IFS HRES, ECMWF AIFS Single, Met Office Global sowie iLMeteo WRF, IRIE und IRIE-AIFS. Wattmorgen lädt die iLMeteo-GRIB-Dateien im Hintergrund. Für AICON fehlt ein verwendbares Strahlungsfeld. [Open-Meteo](https://open-meteo.com/en/docs) · [iLMeteo](https://meteo3-aws.ilmeteo.it/IRIE/) · [DWD AICON-Felder](https://opendata.dwd.de/weather/nwp/v1/m/aicon/p/)

Open-Meteo Best Match wählt die Wettermodelle am Wetterpunkt automatisch. NOAA GFS Global, Canada GEM Global, CMA GFS GRAPES, ECMWF IFS 0.25° und ARPEGE World sind separat auswählbar. DWD MOSMIX-L verwendet die nächstgelegene verfügbare Vorhersagestation mit Globalstrahlung im Umkreis von 75 km. Wattmorgen leitet direkte und diffuse Strahlung aus den MOSMIX-Stundenwerten ab. Die Prüfung zeigt Station und Entfernung. [Open-Meteo-Modellkatalog](https://open-meteo.com/en/docs) · [DWD MOSMIX-L](https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX_L/single_stations/)

### Modellläufe und Ensembles

Wattmorgen prüft Hauptläufe und Ensembles in ihren jeweiligen Veröffentlichungsfenstern. Wo verfügbar, nutzt es die Laufmetadaten des Anbieters. Bei einem verspäteten Lauf bleiben zuletzt brauchbare Daten im Einsatz. Nach wiederholten Fehlern wächst die Wartezeit. Prognose und Standortvergleich teilen Abrufe am selben Wetterpunkt. [Modellverfügbarkeit](https://open-meteo.com/en/docs/model-updates)

Wattmorgen nutzt geeignete Strahlungsensembles von ICON, IFS, AIFS, GFS, GEM und Met Office. Für IFS HRES ergänzt das globale IFS-Ensemble Lücken in der europäischen Abdeckung. Pro Intervall müssen mindestens 80 % der erwarteten Mitglieder vollständig sein. C-LAEF liefert feste Perzentile. Fehlen Ensemblewerte für Modell, Standort oder Zeitpunkt, verwendet das Ensemble-Mittel dort den Hauptlauf. Die Prognosegrenzen bleiben an dieser Stelle offen. [Ensemble-API](https://open-meteo.com/en/docs/ensemble-api)

### Kachelmannwetter Premium

Wähle **Kachelmannwetter Premium · Kostenpflichtig** als Einzelmodell oder in einer Kette. Registriere deinen Wetterpunkt im Aboportal, erzeuge einen API-Schlüssel und trage ihn im Reiter **Prognose-Einstellungen** ein. Prüfe Standort und Schlüssel mit **Wetterdaten prüfen** und speichere. Das private Plus-Abo ist für nichtgewerbliche Nutzung vorgesehen. Für gewerbliche Anlagen brauchst du ein passendes Business-Abo. Der Schlüssel bleibt in der dauerhaften Konfiguration. Die Konfigurationsantwort der WebUI, das Prognosearchiv und die Exporte enthalten den Schlüssel nicht.

Die offizielle Advanced Forecast API liefert Globalstrahlung. Der Anbieter wählt Modell und Raster am registrierten Wetterpunkt. Die API stellt Stundenwerte bis zu 24 Stunden, Dreistundensummen bis zu 120 Stunden und Sechsstundensummen bis zu 240 Stunden bereit. Wattmorgen verwendet bei Überschneidungen das feinere Raster und verteilt die gröberen Strahlungssummen nach Sonnenstand. [Kachelmannwetter-API](https://api.kachelmannwetter.com/v02/_doc.html) · [Meteologix-Kundenportal](https://accounts.meteologix.com/subscriptions)

Wattmorgen prüft das Stunden- und das Dreistundenraster jede Stunde. Wenn der Prognosezeitraum auch das Sechsstundenraster benötigt, prüft Wattmorgen dieses einmal täglich. Beim vollen Prognosezeitraum sind damit 49 Anfragen in 24 Stunden vorgesehen. Standortprüfung und Prognosedienst teilen ein Limit von 50 Anfragen pro API-Schlüssel in einem gleitenden 24-Stunden-Fenster. Wattmorgen reserviert Platz für das Stundenraster, verschiebt bei Bedarf die gröberen Abrufe und behält die letzten brauchbaren Antworten je Raster über Neustarts hinweg. Meldet der Anbieter eine Wartezeit, berücksichtigt Wattmorgen diese. [Kachelmannwetter-API](https://api.kachelmannwetter.com/v02/)

### Standortvergleich

**Tipp.** Mit dem Wettermodellvergleich findest du heraus, welches Modell die PV-Erzeugung an deinem eingestellten Wetterstandort besser vorhersagt. Warte vor einem Modellwechsel mehrere vergleichbare Tage ab. Bei deaktiviertem Vergleich erscheint der Tipp einmal pro Installation beim Öffnen der **Prognose-Einstellungen**.

Aktiviere im Reiter **Prognose-Einstellungen** den **Wettermodellvergleich**, sobald jedem PV-String eine Messreihe zugeordnet ist. Wattmorgen sammelt ab dann die Vorhersagen aller am Wetterpunkt verfügbaren Modelle. Der Vergleich der frei verfügbaren Modelle läuft ohne Zugangsdaten. Klappe **Kachelmannwetter Premium · Kostenpflichtig** auf und speichere einen API-Schlüssel, wenn der Anbieter teilnehmen soll. Für alle Modelle gelten dasselbe Schattenprofil und dieselbe Anlagenkonfiguration. Der Vergleich verwendet die Hauptläufe ohne Wechselrichterkorrektur. Neue Läufe lösen die alten für künftige Zeitpunkte wie bei der normalen Prognose ab.

Mit **Speichern und starten** beginnt die Aufzeichnung. Bei aktivem Vergleich führt **Rangliste ansehen** in den **Prognose-Einstellungen** zum Wettermodellvergleich unter dem Diagramm im Reiter **PV-Prognose**. Die Top 5 gelten für die Gesamtanlage und den gesamten aufgezeichneten Zeitraum, unabhängig von Tag und Dachfläche im Diagramm. Solange kein Tag gewertet werden kann, zeigt Wattmorgen den frühestmöglichen Termin in der Anlagenzeitzone an. Fehlen dann weiterhin Prognosen oder Messwerte, verschiebt sich der Termin. Für einzelne Tage oder längere Kalenderzeiträume öffnest du den Wettermodellvergleich in Grafana.

Exportiere und importiere das Grafana-Dashboard nach der Aktivierung erneut. Unter **Vergleichszeitraum** wählst du Tag, Woche, Monat, Jahr oder den gesamten aufgezeichneten Zeitraum. Der **Stichtag** steht anfangs auf **Gestern**. Wählst du ein Datum, erscheint der passende Tag, die Woche von Montag bis Sonntag, der Monat oder das Jahr in der Anlagenzeitzone. Beim Wechsel der Zeitraumart bleibt das Datum ausgewählt. Die Übersicht zeigt das genaue Datum von und bis sowie die Zahl der vergleichbaren und bereits abgeschlossenen Tage. Unter **Rangliste** schaltest du zwischen den ersten fünf Zeilen und allen Modellen um.

Ein abgeschlossener Tag zählt, wenn sich mindestens zwei Modelle anhand derselben Tageslichtintervalle vergleichen lassen. Dafür müssen mindestens vier Viertelstunden und 90 % der erwarteten Tageslichtintervalle abgedeckt sein. Bei längeren Zeiträumen zählen die gemeinsamen vergleichbaren Tage. **Prognose** und **Istwert** summieren für bewertete Modelle dieselben Intervalle. Eine positive **Abweichung** bedeutet, dass das Modell zu viel Energie vorhergesagt hat.

Unter **Rangliste sortieren nach** wählst du in Wattmorgen und Grafana die **Gesamtwertung**, die **Ertragsgenauigkeit** oder die **Spitzen- und Einbruchserkennung**. Je höher der Prozentwert, desto besser.

- **Ertragsgenauigkeit.** Wattmorgen summiert die absoluten Tagesfehler, teilt sie durch den gesamten gemessenen Ertrag und zieht diesen Prozentwert von 100 % ab. Die Untergrenze beträgt 0 %. Zwei Prognosen mit 8 und 12 kWh bei jeweils 10 kWh Ist-Ertrag ergeben 80 % Genauigkeit und 0 % vorzeichenbehaftete Abweichung.
- **Spitzen- und Einbruchserkennung.** Wattmorgen sucht in Viertelstundenwerten nach Änderungen ab 20 % des Schönwetterpotenzials, die mindestens 30 Minuten anhalten. Schwaches Licht und Messlücken unterbrechen die Auswertung. Ein vorhergesagtes Ereignis kann einem gemessenen Ereignis derselben Art innerhalb der eingestellten Zeittoleranz zugeordnet werden. Voreingestellt sind 60 Minuten. Zeitpunkt, Dauer und Stärke beeinflussen den Prozentwert. Verpasste Ereignisse und Fehlalarme senken ihn.
- **Gesamtwertung.** Standardmäßig zählen 60 % Ertragsgenauigkeit und 40 % Ereigniserkennung. In den **erweiterten Prognose-Einstellungen** kannst du die Ertragsgewichtung und die Zeittoleranz ändern. Wenn im gemeinsamen Vergleich keine Ereignisse vorliegen, entspricht die Gesamtwertung der Ertragsgenauigkeit. Gespeicherte Ereignisse lassen sich bei einer anderen Zeittoleranz neu bewerten.

Für heute kann Grafana Zwischenwerte und die Prognoseabdeckung anzeigen. Der Rang folgt nach Tagesende, sofern genügend Daten vorliegen. Ein Strich kennzeichnet fehlende Werte.

Wähle bei benutzerdefinierter Ausgabe `weather_benchmark_ranking`. Die Datumsgrenzen und die Rangliste für den gesamten Zeitraum beruhen auf dem Tagesarchiv auf dem Wattmorgen-Datenvolume. Dort bleiben ältere Auswertungen auch nach Ablauf der einzelnen Viertelstundenwerte erhalten.

## InfluxDB-Ausgabe

Die bisherigen Messreihennamen und ihre Nachfolger stehen im [Änderungsprotokoll](CHANGELOG_de.md).

Im Standardformat schreibt der Dienst in die gewählte Prognose-Datenbank. Zeitreihen liegen in `laufzeit` mit 90 Tagen Aufbewahrung. Archivierte Tagesergebnisse und Trainingsstatistiken verwenden die Standard-Aufbewahrungsregel der Datenbank.

| Messreihe | Wichtige Felder | Inhalt |
| --- | --- | --- |
| `laufzeit.weather_forecast_live` | `w`, `issued_s`, `weather_model`, `weather_interval_min` | Wetterprognose mit Wechselrichterkorrektur für die erste Stunde bei verfügbaren Messwerten. `model=weather_live` |
| `laufzeit.weather_forecast` | `w`, `issued_s`, `weather_model` | Leistungsprognose aus der eingestellten Modellfolge vor der Livekorrektur. Verwendet `model=weather`. |
| `laufzeit.ensemble_mean_live` | `w`, `issued_s`, `weather_model`, `ensemble_members` | Ensemble-Mittel mit derselben Wechselrichterkorrektur wie die Wetterprognose. `model=ens_mean_live` |
| `laufzeit.ensemble_mean` | `w`, `issued_s`, `weather_model`, `weather_interval_min`, `ensemble_members`, `ensemble_issued_s`, `ensemble_run_s` | Mittelwert der berechneten PV-Leistungen aller Ensemblemitglieder. Verwendet `model=ens_mean`. |
| `laufzeit.weather_forecast_bounds` | `lower_w`, `upper_w`, `percentile`, `weather_model`, `weather_interval_min`, `ensemble_members`, `ensemble_issued_s`, `issued_s` | Grenzen der Wetterprognose mit Livekorrektur bei `model=weather_live` und direkte Ensembleperzentile des gewählten Modells bei `model=weather` |
| `weather_benchmark_ranking` | `rank`, `rank_overall`, `rank_yield`, `rank_events`, `overall_accuracy_pct`, `yield_accuracy_pct`, `event_accuracy_pct`, `event_days_comparable`, `event_hits`, `event_misses`, `event_false_alarms`, `forecast_kwh`, `measured_kwh`, `error_pct`, `rank_error_pct`, `days_comparable`, `days_completed`, `paired_intervals`, `window_start_s`, `window_end_s`, `window_open`, `models_ranked`, `model_available`, `forecast_coverage_pct`, `ranking_anchor` | Grafana-Rangliste mit `model`, `period` (`day`, `week`, `month`, `year`, `all`) und `ranking_window`. Tageszeilen tragen `ranking_anchor` für die Datumsauswahl. `window_start_s` und `window_end_s` geben die lokalen Datumsgrenzen in Unix-Sekunden an. Fehlende Ränge verwenden `2147483647`, fehlende Erträge oder Abdeckung `-1` und fehlende Fehlerwerte `-1e25`. |
| `weather_benchmark_overview` | `rank`, `forecast_kwh`, `measured_kwh`, `error_pct`, `forecast_coverage_pct`, `paired_intervals` | Aktuelle Prognose und Prozentvergleich nach `model` und `period` (`day`, `week`, `month`, `year`). Der Zeitstempel ist der Beginn des Zeitraums. Für fehlende Werte stehen `2147483647` beim Rang, `-1` beim Istwert und `-1e25` bei der prozentualen Abweichung. |
| `weather_benchmark` | `rank`, `mae_w`, `forecast_kwh`, `measured_kwh`, `error_kwh`, `paired_intervals`, `model_intervals`, `measured_intervals`, `updated_s` | Standortvergleich mit den Tags `model` und `period`. Zulässige Zeiträume sind `day`, `week`, `month` und `year`. Der Zeitstempel bezeichnet den Beginn des Zeitraums. Verwendet die Standard-Aufbewahrungsregel. |
| `laufzeit.actual` | `w` | Gemessene PV-Leistung |
| `laufzeit.clear_power` | `w`, `issued_s` | Schönwetterpotenzial als Leistung |
| `laufzeit.weather_forecast_daily` | `kwh`, `issued_s`, `weather_model` | Wetterbasierter Tagesertrag bei vollständiger Wetterabdeckung |
| `laufzeit.forecast_daily_by_curve` | `kwh`, `issued_s`, `complete` | Tagesertrag für `weather_live`, `weather`, `ens_mean`, `ens_mean_live`, `weather_live_lower`, `weather_live_upper`, `weather_lower`, `weather_upper`. Filtere mit `complete > 0`. |
| `laufzeit.forecast_overview` | `issued_s` und die unten aufgeführten Kennzahlenfelder | Aktuelle Prognosekennzahlen je `scope` und `model`. Spitzenzeiten sind Unixmillisekunden. |
| `laufzeit.clear_daily` | `kwh`, `issued_s` | Schönwetterpotenzial als Tagesertrag |
| `laufzeit.weather_forecast_live_runs` | `w`, `issued_s`, `source_issued_s` | Gespeicherte Kurzfristprognosen und stündliche Stichproben mit bis zu sechs Tagen Vorlauf |
| `laufzeit.weather_forecast_day_ahead` | `kwh`, `issued_s`, `weather_model` | Erste vollständige Tagesprognose ab 06:00 Uhr je Vorlauf in Tagen |
| `laufzeit.scores` | `abs_error_w`, `predicted_w`, `actual_w` | Leistungsfehler der Kontrollprognosen |
| `daily` | `kwh` | Gemessener Tagesertrag und Referenzprognose vom Vortag |
| `daily_scores` / `training` | `error_kwh` / Trainingsstatistiken | Tagesfehler sowie Umfang und Zeitraum des Profiltrainings |

Der Zeitstempel bezeichnet die Zielzeit des Werts. `issued_s` enthält die Ausgabezeit in Unixsekunden. `scope` ist die String-ID oder `gesamt`. Der Tag `model` wählt die Prognosevariante aus. Archivierte Prognosestichproben enthalten beispielsweise `lead=15m` oder `lead=1d`.

In `weather_forecast_bounds` stehen `lower_w` und `upper_w` in Watt. Bei `percentile=10` entsprechen sie der unteren Grenze P10 und der oberen Grenze P90. `model=weather` liefert die direkten Ensemblegrenzen des aktiven Modells. Verwende `ensemble_members > 0`, um Punkte ohne passendes Ensemble auszublenden. Bei `model=weather_live` verschiebt die Wechselrichterkorrektur dieselben Grenzen in der ersten Stunde. `ensemble_issued_s` speichert die Startzeit des Ensemblelaufs in Unixsekunden oder die Abrufzeit, wenn die Quelle keine Startzeit liefert.

Das Ensemble-Mittel folgt je Zeitpunkt der eingestellten Modellfolge. Wattmorgen berechnet die PV-Leistung je Ensemblemitglied und mittelt anschließend die Leistungen. Fehlen für ein Modell die Einzelmitglieder, tritt dessen Hauptlauf an ihre Stelle und `ensemble_members` steht auf null. `ensemble_run_s` gibt den Modellstart in Unixsekunden an und ist null, falls die Quelle keinen Modellstart liefert. Ein neuer Lauf aktualisiert die künftigen Zeitpunkte, die er abdeckt. Vergangene Punkte behalten den veröffentlichten Stand.

### Benutzerdefinierte Ausgabe

Aktiviere **Benutzerdefiniert**, um zusätzlich gewählte Reihen in ein eigenes Schema zu schreiben. Der Export kann einen eigenen Server und Zugang, eine andere Datenbank und eine eigene Aufbewahrungsregel verwenden. Namen der Messreihen, Felder und Tags sind frei zuordenbar. Vorhandene Namen werden als Vorschläge geladen. Leistung lässt sich in W oder kW, Energie in kWh oder Wh ausgeben. Wähle einzelne Strings, die Gesamtanlage oder beides.

Beispiel für einen bestehenden Grafana-Aufbau. Wähle für **PV-Prognose** und **Gemessene PV-Leistung** dieselbe Messreihe `solar` und ordne das Feld `w` den Namen `prognose_w` und `ist_w` zu. Die Datenart bleibt zusätzlich über den Modell-Tag erkennbar. **Daten und Abfragen ansehen** zeigt Beispielzeilen im InfluxDB-Line-Protocol und passende InfluxQL-Abfragen.

Der Schreibtest schreibt einen Prüfpunkt in `pv_output_test`. Neue Aufbewahrungsregeln erhalten die eingestellte Laufzeit. Vorhandene Regeln werden übernommen. Bei Konflikten mit bestehenden Feldtypen meldet die Einrichtung den betroffenen Feldnamen.

Der **Schreibtest** meldet das Standardziel und einen konfigurierten Zusatzexport getrennt. Bei einem vorübergehenden Ausfall des Zusatzziels bleiben die Messpunkte auf dem Datenvolume für einen erneuten Schreibversuch erhalten. Bei Benchmark-Reihen bleibt der Tag `period` für den Zeitabschnitt reserviert.

## MQTT-Ausgabe

Aktiviere im Reiter **MQTT** die Ausgabe und trage die Broker-Adresse ein, etwa `mqtt://broker:1883` oder `mqtts://broker:8883` mit einem vertrauenswürdigen Serverzertifikat. Gib bei Bedarf die Zugangsdaten ein. Klicke **MQTT-Verbindung testen** und anschließend **Speichern und starten**. Der Test prüft Erreichbarkeit und Anmeldung. Der Broker-Benutzer braucht Schreibrechte für die gewählten Topics. Verwende je Anlage ein eigenes Präfix.

Wähle das **MQTT-Aktualisierungsintervall** mit 1, 5, 15, 30 oder 60 Minuten. Voreingestellt sind 5 Minuten. Wattmorgen sendet in jedem Intervall alle ausgewählten und verfügbaren Topics erneut, auch wenn ihre Werte gleich bleiben. Unter **MQTT-Topics** kannst du Dachflächen, Einzelwerte, Tagesreihen und Kennzahlen auswählen. Für eine Kachel wie den morgigen Ertrag wähle die passende Kennzahl. Für ein Diagramm mit der erwarteten Leistung wähle unter **Normale Prognose → Wetterkurve** die **Tagesreihe** und lade anschließend die Vorlage für Home Assistant oder openHAB herunter. Die Reihe enthält heute und alle verfügbaren Folgetage in Watt und verwendet die Wetterprognose ohne WR-Livekorrektur.

Die Vorauswahl verwendet die Wetterprognose ohne WR-Livekorrektur. Sie umfasst den erwarteten Ertrag heute, für den Rest des Tages, morgen, für die aktuelle und die nächste Stunde, die aktuelle Leistung, die Spitzenzeiten heute und morgen sowie die vollständige Leistungsreihe für alle verfügbaren Prognosetage. **Standardwerte** stellt diese Auswahl in beiden Topic-Reitern her. Mit **Speichern und starten** übernimmst du sie. Bereits gespeicherte Auswahlen bleiben bei einem Update erhalten.

- **Normale Prognose (empfohlen)** berechnet die Prognose aus Wetterdaten und dem Anlagenmodell. Die zusätzlich verfügbaren PV-Istwerte eignen sich für den nachträglichen Vergleich. Die Leistungsprognosen in 1, 12 und 24 Stunden kannst du einzeln dazuwählen.
- **Prognose mit WR-Livekorrektur** umfasst die vom Wechselrichter beeinflussten Prognosen und Kennzahlen sowie ihre archivierten Läufe und Prognosefehler. Nahe Werte enthalten bereits Ist-Daten. Für eine unabhängige Prüfung der Prognosegüte verwende die normale Prognose. Die Live-Topics sind standardmäßig abgewählt, auch wenn du eine ältere Einrichtung ohne diese Auswahl übernimmst.

**Alle im Reiter auswählen** und **Alle im Reiter abwählen** gelten für den aktiven Reiter. Beim Speichern wird die Auswahl beider Reiter übernommen. Zum Löschen zuvor gespeicherter Nachrichten beim Abwählen braucht der Broker-Benutzer auch Leserechte für die betroffenen Topics.

### Topics und JSON-Format

Wattmorgen sendet mit QoS 1. Der Broker behält die letzte Nachricht pro Topic. Ersetze `wattmorgen` durch dein eingestelltes Präfix. `<scope>` ist `gesamt` für die Anlage oder die ID des PV-Strings. `<measurement>` und `<model>` verwenden die Standardnamen aus der InfluxDB-Tabelle. Fehlt ein Modell oder Vorlauf, steht dort `default`. Archivierte Prognosen können einen Vorlauf wie `15m` oder `1d` haben.

| Topic | Inhalt |
| --- | --- |
| `wattmorgen/availability` | Klartext `online` oder `offline` |
| `wattmorgen/status` | Dienst- und Prognosezustand, Version, Trainingsfortschritt und Zeitpunkt der letzten Aktualisierung |
| `wattmorgen/metadata` | Schemaversion, Anlagenzeitzone, String-IDs, Namen und Einheiten |
| `wattmorgen/<scope>/state/<measurement>/<model>/<lead>` | Ein JSON-Objekt mit der nächsten prognostizierten Leistung, dem heutigen prognostizierten Tagesertrag oder dem letzten Messwert zum jeweiligen Topic |
| `wattmorgen/<scope>/series/<measurement>/<model>/<lead>/<date>` | JSON-Dokument mit sortierten Punkten für einen Kalendertag in der Anlagenzeitzone |

`time` ist ein Zeitstempel im Format ISO 8601 in UTC. `issued_s` ist die Ausgabezeit in Unixsekunden. Feldnamen und Einheiten entsprechen der Standardausgabe in InfluxDB. Bei den Ensemble-Mitteln kennzeichnet `ensemble_members: 0` den Ersatz durch den Hauptlauf. Bei Prognosegrenzen steht der Wert null für fehlende Ensembleabdeckung. Ältere Werte kannst du über InfluxDB abfragen.

Die Statusnachricht enthält `time`, `service` (running oder stopped), `version`, `forecast_status` (waiting, ready, stale oder error), `forecast_published_at`, `weather_received_at`, `training_status`, `training_percent` und `live_measurement`. Einen unerwarteten Verbindungsabbruch meldet das eigene Topic `availability`.

Beispiel für einen Zustandswert `{"time":"2026-12-12T08:00:00Z","w":3850.0,"ensemble_members":20}`. Für den morgigen Tagesertrag liest du das Feld `kwh` des ersten Punkts aus dem morgigen Dokument zu `forecast_daily_by_curve`.

Die Kennzahlen-Topics folgen dem Muster `wattmorgen/<scope>/forecast/<curve>/<metric>`. Als `curve` stehen die acht Modelle von `forecast_daily_by_curve` und `klar` für das Schönwetterprofil zur Wahl. Beispiel für `wattmorgen/gesamt/forecast/weather/tomorrow_kwh` ist `{"time":"2026-12-12T08:00:00Z","value":12.3,"unit":"kWh"}`. `time` ist der Berechnungszeitpunkt. Für openHAB kannst du `JSONPATH($.value)` nutzen. Home Assistant legt bei aktivierter Discovery Zahlen- und Zeitstempelsensoren an. Fehlt ein Wert, enthält die Nachricht `value: null`.

| Kennzahl | Bedeutung |
| --- | --- |
| `today_kwh`, `tomorrow_kwh` | Erwartete Energie für den ganzen örtlichen Kalendertag |
| `remaining_today_kwh` | Erwartete Energie ab Berechnung bis Mitternacht. Angefangene Intervalle gehen anteilig ein. |
| `current_hour_kwh`, `next_hour_kwh` | Erwartete Energie für die aktuelle und die nächste volle Uhrstunde der Anlage |
| `power_now_w`, `power_1h_w`, `power_12h_w`, `power_24h_w` | Leistung aus dem Prognoseraster, in das der aktuelle Zeitpunkt oder der Zeitpunkt 1, 12 oder 24 Stunden später fällt |
| `peak_today_ms`, `peak_tomorrow_ms` | Frühestes Intervall mit der höchsten Leistung des örtlichen Kalendertags. MQTT sendet in `value` einen ISO-8601-Zeitstempel in UTC. |

Die Kennzahlen für den ganzen heutigen Tag verwenden für vergangene Intervalle die bereits gespeicherten Prognosepunkte. Lücken bei Tageslicht lassen die betreffende Energiesumme oder Spitzenzeit offen. Eine Kurve ohne positive Leistung hat keine Spitzenzeit.

Beispiel für `wattmorgen/gesamt/series/ensemble_mean_live/ens_mean_live/default/2026-12-12`.

```json
{
  "schema": 1,
  "date": "2026-12-12",
  "points": [
    {"time": "2026-12-12T08:00:00Z", "w": 3850.0, "ensemble_members": 20},
    {"time": "2026-12-12T08:05:00Z", "w": 3920.0, "ensemble_members": 20}
  ]
}
```

Für eigene Diagramme verwende `time` auf der x-Achse und lies `w`, `lower_w`, `upper_w` oder `kwh` aus den einzelnen Punkten.

Beim Abschalten der MQTT-Ausgabe oder beim Wechsel von Broker oder Präfix entfernt Wattmorgen die entsprechenden gespeicherten Einträge der alten Verbindung. War der bisherige Broker unerreichbar, versucht Wattmorgen es erneut. Der bisherige Broker-Benutzer braucht dafür Lese- und Schreibrechte für die betroffenen Topics.

## Hausautomation

Lade unter **MQTT → Vorlagen für die Hausautomation** die ZIP für dein System herunter. Sie enthält alle ausgewählten Topics für jede angehakte Dachfläche sowie für die Gesamtanlage, wenn diese ausgewählt ist. Globale Topics wie die Verfügbarkeit sind einmal enthalten. Der Export übernimmt den aktuellen Formularstand. Stimmen Broker und Benutzer mit den gespeicherten Werten überein, trägt Wattmorgen das gespeicherte Kennwort ein. Die heruntergeladene Broker-Datei kann das Kennwort im Klartext enthalten. Speichere in Wattmorgen, damit der Dienst die gewählten Topics sendet. Wenn sich Topics oder Dachflächen ändern, exportiere erneut und ersetze die alten Konfigurationsdateien. In `topics.txt` stehen die Abonnements.

Verbinde Wattmorgen und deine Hausautomation mit demselben MQTT-Broker. Aktiviere in Wattmorgen unter **MQTT → Normale Prognose (empfohlen)** die Kennzahl **Ertrag morgen** in **Wetterprognose · Kennzahlen** und **Tagesreihe** in **Wetterkurve**. Die Beispiele verwenden das Präfix `wattmorgen` und die Gesamtanlage (`gesamt`). Für eine einzelne Dachfläche ersetzt du `gesamt` durch ihre String-ID.

Der Einzelwert steht auf `wattmorgen/gesamt/forecast/weather/tomorrow_kwh`. Die Leistungspunkte kommen über `wattmorgen/gesamt/series/weather_forecast/weather/default/+`. Der MQTT-Platzhalter `+` erfasst alle Datumssuffixe. Jede Nachricht enthält einen Tag. `points[].time` ist der Zielzeitpunkt und `points[].w` die prognostizierte Leistung in Watt. Mit **Wetter · weitere Tage = 6** bekommst du heute und bis zu sechs weitere Tage, je nach Abdeckung des Wettermodells. Die Diagramme verwenden die Zielzeitpunkte aus diesen Nachrichten.

### openHAB

#### ZIP importieren

1. Entpacke die ZIP-Datei und installiere MQTT Binding und JSONPath Transformation. Verwende ein vorhandenes MQTT-Broker-Thing. Brauchst du ein neues, kopiere `broker.things` nach `$OPENHAB_CONF/things/`, falls enthalten. Die Datei enthält Broker-Adresse, Port, TLS-Einstellung und die gegebenenfalls in Wattmorgen hinterlegten Zugangsdaten. Hat das Broker-Thing eine andere UID als `mqtt:broker:mosquitto`, passe die Bridge-Referenz in `things/wattmorgen.things` an. Änderst du auch die UID des Generic Things, korrigiere die Kanalverknüpfungen in `items/wattmorgen.items`.
2. Kopiere `things/wattmorgen.things` und `items/wattmorgen.items` in die gleichnamigen Ordner unter `$OPENHAB_CONF`, sofern die Dateien vorhanden sind. openHAB lädt sie automatisch. Unter **Einstellungen → Items** findest du die Wattmorgen-Items anhand ihrer Anzeigenamen.
3. Enthält die ZIP Tagesreihen, installiere JavaScript Scripting und richte InfluxDB Persistence ein. Ändere bei InfluxDB 1.x in `automation/js/wattmorgen-weather.js` den Modus `REPLACE` zu `ADD` und kopiere die Regel in den gleichnamigen Ordner der openHAB-Konfiguration. Lege in MainUI eine Diagrammseite an und füge im Reiter **Code** die passende YAML-Datei aus `charts/` ein.

Installiere das **MQTT Binding** und die **JSONPath-Transformation**. Lege unter **Einstellungen → Things → Thing hinzufügen** ein **MQTT Broker**-Thing für denselben Broker wie in Wattmorgen an. Trage Host, Port und Zugangsdaten ein. Verwende bei einem vorhandenen Broker-Thing dessen UID. Das Beispiel nimmt `mqtt:broker:mosquitto`. Lege auf dieser Bridge ein **Generic MQTT Thing** mit den beiden folgenden Lesekanälen an. Für die Einrichtung per Datei speicherst du dieselbe Konfiguration unter `$OPENHAB_CONF/things/wattmorgen.things`. Verwende in den Item-Verknüpfungen die tatsächliche Thing-UID. [MQTT-Things und Kanäle](https://www.openhab.org/addons/bindings/mqtt/) · [JSONPath-Transformation](https://www.openhab.org/addons/transformations/jsonpath/)

<!-- mqtt-example: things -->

```java
Thing mqtt:topic:mosquitto:wattmorgen "Wattmorgen" (mqtt:broker:mosquitto) {
    Channels:
        Type number : tomorrow "PV yield tomorrow" [
            stateTopic="wattmorgen/gesamt/forecast/weather/tomorrow_kwh",
            transformationPattern="JSONPATH($.value)", unit="kWh"
        ]
        Type string : weatherDays "PV forecast day JSON" [
            stateTopic="wattmorgen/gesamt/series/weather_forecast/weather/default/+", qos=1
        ]
}
```

Lege die Items unter `$OPENHAB_CONF/items/wattmorgen.items` an. Wenn du das Thing in MainUI einrichtest, verknüpfe die Items dort mit den jeweiligen Kanälen. Das Leistungs-Item wird im Diagrammbeispiel über die Persistenz befüllt.

<!-- mqtt-example: items -->

```java
Number:Energy WattmorgenTomorrow "PV yield tomorrow [%.2f kWh]" { channel="mqtt:topic:mosquitto:wattmorgen:tomorrow", unit="kWh" }
String WattmorgenWeatherDay { channel="mqtt:topic:mosquitto:wattmorgen:weatherDays" }
Number WattmorgenWeatherPower "PV power forecast [%.0f W]"
```

#### Beispiel 1 · Einzelwert aus `forecast/weather`

Füge auf einer MainUI-Seite eine **Label Card** hinzu und wähle `WattmorgenTomorrow` als Item. Der Zahlenkanal liest `$.value` aus der MQTT-Nachricht und zeigt den erwarteten Ertrag des gesamten morgigen Tags in kWh. [MainUI Label Card](https://www.openhab.org/docs/ui/components/oh-label-card)

<!-- mqtt-example: label -->

```yaml
component: oh-label-card
config:
  title: PV yield tomorrow
  item: WattmorgenTomorrow
```

#### Beispiel 2 · Alle verfügbaren Tage aus der Wetter-Zeitreihe

Installiere **JavaScript Scripting** und **InfluxDB Persistence**. Wähle unter **Einstellungen → Andere Dienste → InfluxDB Persistence Service** eine beschreibbare openHAB-Datenbank oder einen Bucket. Dafür kannst du denselben InfluxDB-Server wie für Wattmorgen verwenden. Speichere die Regel unter `$OPENHAB_CONF/automation/js/wattmorgen-weather.js`. Sie schreibt die empfangenen Leistungspunkte eines Tages gesammelt mit ihrem jeweiligen Zielzeitpunkt. Mit InfluxDB 2.x ersetzt ein neues Tagespaket die Punkte im gelieferten Zeitbereich. Verwende bei InfluxDB 1.x im Skript `ADD` statt `REPLACE` . Werte mit gleichem Zeitstempel werden überschrieben. Zeitpunkte, die im neuen Paket fehlen, bleiben gespeichert. Ein festes Ausgaberaster hält die Zeitstempel deckungsgleich. [JavaScript Scripting und Zeitreihen](https://www.openhab.org/addons/automation/jsscripting/) · [InfluxDB-Persistenz einrichten](https://www.openhab.org/addons/persistence/influxdb/)

<!-- mqtt-example: rule -->

```javascript
const { items, rules, time, triggers } = require('openhab');

rules.JSRule({
  name: 'Wattmorgen weather forecast',
  triggers: [triggers.ItemStateUpdateTrigger('WattmorgenWeatherDay')],
  execute: event => {
    let day;
    try {
      day = JSON.parse(String(event.receivedState));
    } catch {
      return;
    }
    if (!Array.isArray(day?.points)) return;
    const points = day.points.filter(point =>
      typeof point?.time === 'string' &&
      Number.isFinite(Date.parse(point.time)) &&
      Number.isFinite(point.w)
    );
    if (!points.length) return;

    const series = new items.TimeSeries('REPLACE');
    for (const point of points) {
      series.add(time.toZDT(point.time), String(point.w));
    }
    items.getItem('WattmorgenWeatherPower').persistence.persist(series, 'influxdb');
  }
});
```

Erstelle unter **Einstellungen → Seiten** eine **Diagrammseite** und füge diese Konfiguration im Reiter **Code** ein. Das Diagramm liest das Prognose-Item aus InfluxDB. Sein Zweiwochenfenster deckt den gesamten heutigen Tag sowie die nächsten sechs Tage unabhängig von der Uhrzeit ab. Nach dem Anlegen der Regel füllt es sich beim nächsten MQTT-Versand von Wattmorgen. [openHAB-Diagrammseiten](https://www.openhab.org/docs/ui/chart-pages.html) · [Diagrammzeitraum](https://www.openhab.org/docs/ui/components/oh-chart-page.html) · [Zeitreihenoptionen](https://www.openhab.org/docs/ui/components/oh-time-series)

<!-- mqtt-example: chart -->

```yaml
component: oh-chart-page
config:
  label: Wattmorgen PV forecast
  period: 2W
  future: 0.75
slots:
  grid:
    - component: oh-chart-grid
      config:
        containLabel: true
  xAxis:
    - component: oh-time-axis
  yAxis:
    - component: oh-value-axis
      config:
        name: W
  series:
    - component: oh-time-series
      config:
        name: PV weather forecast
        item: WattmorgenWeatherPower
        service: influxdb
        type: line
        noBoundary: true
        noItemState: true
  tooltip:
    - component: oh-chart-tooltip
      config:
        show: true
```

### Home Assistant

#### ZIP importieren

1. Entpacke die ZIP-Datei und übernimm unter **Einstellungen → Geräte & Dienste → MQTT** die Werte aus `broker-settings.json`, einschließlich Benutzername und Kennwort, falls vorhanden. Wähle bei einem vertrauenswürdigen TLS-Zertifikat **Auto** für die Zertifikatsprüfung in den weiteren Einstellungen. Eine vorhandene Verbindung zum selben Broker kannst du weiterverwenden. Bei aktivem Wattmorgen Discovery verwende dasselbe Discovery-Präfix und ergänze die zusätzlichen Sensoren aus `mqtt-sensors-discovery.yaml`, falls vorhanden. Für die manuelle Einrichtung verwende `mqtt-sensors.yaml`. Füge die `mqtt:`-Liste aus einer dieser Dateien in die `configuration.yaml` ein. [MQTT-Integration in Home Assistant](https://www.home-assistant.io/integrations/mqtt/#broker-configuration)
2. Übernimm, falls vorhanden, die `template:`-Liste aus `forecast-series.yaml` in die `configuration.yaml`. Sie sammelt je gewählter Zeitreihe die Tagespakete nach Datum. Stelle in Home Assistant dieselbe Zeitzone wie für die Anlage ein. Mit dem optionalen Filter aus `recorder-exclude.yaml` kannst du diese häufig aktualisierten Reihen aus dem Recorder heraushalten.
3. Prüfe die Konfiguration und starte Home Assistant neu. Für Einzelwerte kannst du eine Entitätskarte verwenden. Für Diagramme installiere die ApexCharts Card und füge unter **Karte hinzufügen → Manuell** die passende YAML-Datei aus `charts/` ein. Hat Home Assistant eine andere Entitäts-ID vergeben, passe sie in der Karte an.

Füge unter **Einstellungen → Geräte & Dienste** die **MQTT-Integration** hinzu und verbinde sie mit demselben Broker. Aktiviere im MQTT-Reiter von Wattmorgen **Home Assistant Discovery**, verwende dasselbe Discovery-Präfix wie in Home Assistant (standardmäßig `homeassistant`) und speichere. Home Assistant legt für die ausgewählten Einzelwerte und Kennzahlen MQTT-Sensoren an. Tagesreihen sind für Diagramme über die Vorlagen verfügbar. Wenn du einen Wert abwählst, entfernt Wattmorgen beim Wiederverbinden seine gespeicherte Discovery-Nachricht. Dafür braucht der MQTT-Benutzer Lese- und Schreibrechte im eingestellten Discovery-Präfix. Die tatsächliche Entitäts-ID findest du unter **Einstellungen → Geräte & Dienste → MQTT**. [Home Assistant MQTT Discovery](https://www.home-assistant.io/integrations/mqtt/#mqtt-discovery)

#### Beispiel 1 · Einzelwert aus `forecast/weather`

Wähle bei aktiver Discovery den Sensor **Ertrag morgen** der normalen Wetterprognose und füge ihn einer **Entität-Karte** hinzu. Für die manuelle Einrichtung desselben Sensors ergänze den folgenden Eintrag in der `configuration.yaml` unter einem vorhandenen `mqtt:`-Schlüssel. Verwende in der Karte den automatisch erkannten oder den manuell angelegten Sensor. [MQTT-Sensor](https://www.home-assistant.io/integrations/sensor.mqtt/)

<!-- mqtt-example: sensor -->

```yaml
mqtt:
  - sensor:
      name: PV yield tomorrow
      unique_id: wattmorgen_manual_weather_tomorrow
      default_entity_id: sensor.wattmorgen_pv_yield_tomorrow
      state_topic: "wattmorgen/gesamt/forecast/weather/tomorrow_kwh"
      value_template: "{{ value_json.value }}"
      device_class: energy
      unit_of_measurement: kWh
```

Prüfe nach der manuellen Einrichtung die Konfiguration und starte Home Assistant neu. Verwende in der Karte die tatsächliche Entitäts-ID, falls Home Assistant eine andere vergeben hat.

<!-- mqtt-example: entity -->

```yaml
type: entity
entity: sensor.wattmorgen_pv_yield_tomorrow
name: PV yield tomorrow
```

#### Beispiel 2 · Alle verfügbaren Tage aus der Wetter-Zeitreihe

Installiere die [ApexCharts Card](https://github.com/RomRider/apexcharts-card#installation). Ergänze in der `configuration.yaml` den folgenden Trigger-Sensor unter `template:`. Wenn der Schlüssel bereits existiert, füge ihn zur vorhandenen Liste hinzu. Der Sensor speichert die Punkte je Datum und ersetzt den Tag bei der nächsten MQTT-Nachricht. Um Mitternacht entfernt er vergangene Tage. Stelle in Home Assistant dieselbe Zeitzone wie für die PV-Anlage ein. [Template-Integration](https://www.home-assistant.io/integrations/template/#trigger-based-template-entities) · [Felder des MQTT-Triggers](https://www.home-assistant.io/docs/automation/trigger-data/#mqtt-triggers)

<!-- mqtt-example: series -->

```yaml
template:
  - triggers:
      - trigger: mqtt
        topic: "wattmorgen/gesamt/series/weather_forecast/weather/default/+"
        qos: 1
      - trigger: time
        at: "00:00:00"
    sensor:
      - name: Wattmorgen weather chart
        unique_id: wattmorgen_weather_chart
        default_entity_id: sensor.wattmorgen_weather_chart
        state: "{{ now().isoformat() }}"
        attributes:
          days: >-
            {% set first = now().date() | string %}
            {% set last = (now().date() + timedelta(days=6)) | string %}
            {% set date_key = trigger.topic.split('/')[-1] if trigger.platform == 'mqtt' else '' %}
            {% set document = trigger.payload_json | default({}) %}
            {% set valid = document is mapping and document.get('date') == date_key
              and document.get('points') is sequence and document.get('points') is not string %}
            {% set replace = valid or (trigger.platform == 'mqtt' and trigger.payload == '') %}
            {% set previous = this.attributes.get('days', {}) if this is defined and this is not none else {} %}
            {% set ns = namespace(days=[]) %}
            {% for day, points in previous.items() %}
              {% if first <= day <= last and (not replace or day != date_key) %}
                {% set ns.days = ns.days + [(day, points)] %}
              {% endif %}
            {% endfor %}
            {% if valid and first <= date_key <= last %}
              {% set ns.days = ns.days + [(date_key, document.points)] %}
            {% endif %}
            {{ dict(ns.days) }}
```

Prüfe die Konfiguration und starte Home Assistant neu. Wähle beim Bearbeiten des Dashboards **Karte hinzufügen → Manuell** und füge das folgende YAML ein. Passe die Entitäts-ID an, falls Home Assistant eine andere vergeben hat. Das Diagramm beginnt um Mitternacht und zeigt die tatsächlich empfangenen Punkte im Sieben-Tage-Fenster. Optional kannst du `sensor.wattmorgen_weather_chart` im [Recorder ausschließen](https://www.home-assistant.io/integrations/recorder/#configure-filter), damit die wiederholten Prognosestände die Verlaufsdatenbank nicht füllen. [ApexCharts Card data generator](https://github.com/RomRider/apexcharts-card#data_generator)

<!-- mqtt-example: apex -->

```yaml
type: custom:apexcharts-card
header:
  show: true
  title: Wattmorgen PV forecast
graph_span: 7d
span:
  start: day
series:
  - entity: sensor.wattmorgen_weather_chart
    name: PV weather forecast
    unit: W
    type: line
    extend_to: false
    data_generator: |
      return Object.values(entity.attributes.days ?? {}).flat()
        .filter(point => Number.isFinite(point?.w))
        .map(point => [Date.parse(point.time), point.w])
        .filter(([timestamp]) => Number.isFinite(timestamp))
        .sort(([a], [b]) => a - b);
```

## Grafana und Prognosekontrolle

Unter **InfluxDB → Prognosen speichern → Grafana-Paket mit Datenquelle herunterladen** erhältst du die gespeicherte InfluxDB-Verbindung und das zugehörige Dashboard. Kopiere die YAML-Datei nach `datasources/wattmorgen.yaml` innerhalb des konfigurierten Provisioning-Ordners von Grafana. Starte Grafana neu und importiere die mitgelieferte Dashboard-JSON. Die Datenquelle verwendet das gespeicherte Standard- oder benutzerdefinierte Ausgabeziel samt InfluxDB-1.x-Anmeldung oder InfluxDB-2.x-Token. Die YAML-Datei kann Zugangsdaten im Klartext enthalten. [Grafana-Provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/#data-sources)

Im Bereich **InfluxDB → Prognosen speichern** kannst du das Grafana-Dashboard als JSON herunterladen. Importiere es in Grafana und wähle eine InfluxQL-Datenquelle für die Standarddatenbank oder dein konfiguriertes Exportziel. Für InfluxDB 2.x verwendet Grafana den DBRP-Datenbanknamen und den Token am InfluxQL-Endpunkt. Bei benutzerdefinierter Ausgabe aktiviere die gewünschten Messreihen vor dem Download.

Über **Dachfläche** wechselst du zwischen Gesamtanlage und Strings. Die Zeitauswahl gilt für die Diagramme und die Ertragstabelle. **Heute**, **Morgen** und **Übermorgen** zeigen jeweils den vollständigen Kalendertag in der Dashboard-Zeitzone. **1 Tag** zeigt die letzten 24 Stunden. **3 Tage** ist der Standard und zeigt gestern bis morgen. **7 Tage** zeigt die beiden vergangenen Tage, heute und vier weitere Tage. **1 Monat** zeigt ab heute ungefähr einen Monat. Über das Ende des Wettermodells hinaus ist das Schönwetterprofil verfügbar.

- **PV-Leistung** zeigt die Wetterprognose mit Livekorrektur, das Schönwetterprofil, die deterministische Wetterprognose, das Ensemble-Mittel, die beobachtete Leistung und die Prognosegrenzen. Deterministische Wetterprognose und Ensemble-Mittel verwenden Wetterdaten ohne Livekorrektur.
- **Kennzahlen & Ertrag** wählt die Kurve für die aktuellen Kennzahlen und die Ertragstabelle. Voreingestellt ist **Wetter · ohne Live**. Die Kennzahlen zeigen die jüngste Berechnung unabhängig vom gewählten Zeitraum.
- **Tagesertrag** zeigt die gewählte Prognose, das Schönwetterpotenzial und den gemessenen Ertrag. Die heutige Summe verbindet gespeicherte Leistungspunkte mit den aktuellen Vorhersagen für den Rest des Tages. Fehlende Abschnitte bei Tageslicht lassen die Summe offen. Dunkle Abschnitte können mit null eingehen. Bei Prognosegrenzen addiert die Tabelle die Leistungsperzentile der einzelnen Intervalle.
- **Grundlage des Schönwetterprofils** zeigt die berechneten, gelernten und manuell korrigierten Anteile. Bei der Gesamtanlage zeigt Grafana den Mittelwert über die Strings.

Das Ersttraining liest die historische PV-Leistung für das Schönwetterprofil. Die Auswertung wächst mit den Prognosen und Messwerten, die Wattmorgen seit der Einrichtung speichert.

### Prognosegrenzen

- **Wetterprognose · Untere oder obere Prognosegrenze.** Wattmorgen verwendet je Zeitpunkt das Ensemble des Modells, das die Wetterprognose liefert. Es berechnet die PV-Leistung für jedes Mitglied mit demselben Anlagen- und Schattenprofil und bildet daraus die Perzentile. Wechselrichter-Livewerte fließen hier nicht ein.
- **Wetterprognose mit Livekorrektur · Untere oder obere Prognosegrenze.** Wattmorgen addiert die Wechselrichterkorrektur zu den direkten Ensemblegrenzen und begrenzt beide Werte auf mindestens null. Ab Minute 60 sind die Grenzpaare identisch.

InfluxDB speichert beide Leistungsprognosen und beide Prognosebänder je String und für `scope=gesamt`. Wetterlinie und Grenzen nutzen je Punkt dasselbe Modell und Ausgaberaster. Der Einzelwert kann außerhalb des Bands liegen. Wattmorgen nimmt je Zeitpunkt das erste Modell mit verfügbaren Daten in der eingestellten Reihenfolge. Trifft um 11 Uhr ein Lauf mit Vorhersagen ab 12 Uhr ein, aktualisiert er die abgedeckten Punkte ab 12 Uhr. Vergangene und nicht abgedeckte Punkte behalten ihre gespeicherte Prognose.

Mit **Unteres Perzentil (%)** stellst du beide Grenzen ein. Der Standardwert 10 ergibt P10 und P90. Der Dienst berechnet je Ensemblemitglied einen PV-Verlauf mit derselben Verschattung. Im RUC-Abschnitt stammt die direkte und diffuse Strahlung aus den 20 Originalmitgliedern des DWD, im Stundenraster. Temperatur und Wind stammen aus der deterministischen RUC-Prognose. Hauptläufe und Ensembles folgen ihren eigenen Veröffentlichungsfenstern. Wattmorgen verwendet bereits verarbeitete GRIB-Werte desselben Laufs erneut. Die Grenzen erscheinen, wenn das Ensemble desselben Wettermodells das Intervall abdeckt. [DWD RUC-EPS](https://opendata.dwd.de/weather/nwp/v1/m/icon-d2-ruc-eps/) · [Open-Meteo Ensemble API](https://open-meteo.com/en/docs/ensemble-api)

CH1 und CH2 liefern 11 beziehungsweise 21 Mitglieder zur Berechnung jedes wählbaren Perzentils. C-LAEF liefert über die GeoSphere-Punkt-API drei feste Perzentile der Globalstrahlung. Der Dienst rechnet sie bei Einstellung 10 in PV-Leistung um. Diese Spanne ist eine Näherung aus drei Strahlungsszenarien. Für C-LAEF-Abschnitte stehen Grenzen bei der Perzentileinstellung 10 zur Verfügung. [GeoSphere Austria](https://data.hub.geosphere.at/de/dataset/ensemble-v2-1h-1km)

Für die Prognosekontrolle vergleiche `laufzeit.weather_forecast_live_runs` oder `laufzeit.weather_forecast_day_ahead` mit den Istwerten zur selben Zielzeit. Neue Wetterläufe aktualisieren die künftigen Punkte in `laufzeit.weather_forecast` und `laufzeit.weather_forecast_live`, für die sie Daten liefern. Das lokale SQLite-Archiv speichert Eingaben, Ausgabestände und Modellversionen für eine spätere Auswertung.

## Debug-Protokoll

Unter **Debug** findest du Vorgänge zu Wetterabrufen, Prognosen, Training, InfluxDB und MQTT. Über **Protokoll filtern** wählst du **Alles**, **Info**, **Warnung** oder **Fehler**. Der Filter gilt auch für ältere Seiten. Beide Downloads enthalten alle gespeicherten Einträge. Das Protokoll ist standardmäßig aktiv und bewahrt Einträge sieben Tage auf. Über **Protokollierung aktivieren**, **Aufbewahrung (Tage)** und **Protokolleinstellungen speichern** änderst du beides. Beim Ausschalten kommen keine Einträge hinzu. Vorhandene Einträge bleiben bis zum Ende ihrer Aufbewahrung verfügbar.

**Original herunterladen** exportiert je Eintrag eine JSON-Zeile. **Anonymisiert herunterladen** maskiert zusätzlich URLs, Netzwerkadressen und Kennungen der aktuellen Anlagenkonfiguration wie Stringnamen, Koordinaten und InfluxDB-Namen. Bekannte Zugangsdaten maskiert Wattmorgen bereits vor dem Speichern. Prüfe eine anonymisierte Datei vor dem Teilen, wenn Fehlermeldungen eines Anbieters weitere persönliche Angaben enthalten können.

## Fehlersuche

| Symptom | Erste Prüfung |
| --- | --- |
| Die InfluxDB-Auswahllisten sind leer | Prüfe, ob der Container die Serveradresse erreicht, und lade die Liste neu. Bei 2.x prüfe die Standard-DBRP-Zuordnung für den Quell-Bucket und die Rechte des Tokens. |
| Das Training findet wenige brauchbare Zeitfenster | Öffne **Training → Verfügbare PV-Messungen prüfen**. Prüfe Startdatum, Feld, Einheit und Messintervall je String. Profilvorschau und Trainingsstatus zeigen das Ergebnis. |
| Das importierte Dashboard zeigt keine Prognose | Starte den **Schreibtest** und prüfe das Containerprotokoll. Wähle in Grafana eine InfluxQL-Datenquelle für die Datenbank, die die Prognose empfängt. |
| Die Prognosegrenzen fehlen für einige Tage | Prüfe die Ensembleabdeckung für Wettermodell und Zeitpunkt. Die Prognosekurve kann über das Ende der Ensembledaten hinausreichen. |

## Automatisierte Einrichtung

`config.example.json` zeigt den Aufbau einer Konfigurationsdatei unter `/state/config.json`. Ohne Datei kannst du die Basiswerte auch über `PV_LATITUDE`, `PV_LONGITUDE`, `PV_ELEVATION`, `PV_TIMEZONE`, `PV_TRAIN_FROM`, `PV_STRINGS_JSON`, `PV_OUTPUT_DB`, `INFLUX_URL`, `INFLUX_USER` und `INFLUX_PASSWORD` setzen. Für die InfluxDB-2.x-Messquelle kannst du `INFLUX_VERSION=2`, `INFLUX_ORG` und `INFLUX_TOKEN` verwenden. Eine getrennte Prognoseverbindung steht als `output_influx` in der Konfigurationsdatei. Dieses Objekt verwendet dieselben Felder wie `influx`. Für InfluxDB 2.x sind das `version`, `url`, `org` und `token`. Die optional getrennte Exportverbindung steht in `export.influx`.

`PV_SETUP_PASSWORD` schützt den Zugang. Alternativ kann `PV_SETUP_PASSWORD_FILE` auf eine im Container lesbare Kennwortdatei zeigen. `PV_SETUP_BIND` und `PV_SETUP_PORT` legen die Compose-Portfreigabe fest. Im Datenvolume liegen Konfiguration, Trainingsdaten und Prüfarchiv. Sichere dieses Volume, wenn du den Container umziehst.

## Entwicklung

Modulübersicht, Schnittstellen und Prüfschritte für Beiträge stehen im [Entwicklungsleitfaden](DEVELOPMENT_de.md).
