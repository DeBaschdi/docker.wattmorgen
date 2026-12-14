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

[English](AGENTS.md)

Lies vor Änderungen die [DEVELOPMENT.md](DEVELOPMENT_de.md). Sie ordnet die Module zu und beschreibt Tests, Datenflüsse und Persistenz. Die [README.md](README_de.md) erklärt Installation und Ersteinrichtung. [ADMIN.md](ADMIN_de.md) beschreibt Betrieb, Konfiguration und Prognoseverhalten.

Halte die englischen und deutschen Fassungen der betroffenen Dokumente im selben Änderungssatz aktuell. Bedienung, Konfiguration, Ausgaben und Prognoseverhalten gehören in die ADMIN.md. Modulübersicht, Schnittstellen, Datenformate und Prüfschritte gehören in die DEVELOPMENT.md. Passe die Beispielkonfiguration an, wenn sich ihre Werte oder Felder ändern.

Wetterlinie und kombinierte Prognose verwenden je Zielzeitpunkt die in Wattmorgen eingestellte Modellfolge. Die Ensemblegrenzen kommen vom selben Modell wie die Leistung am jeweiligen Punkt. Pflege Regressionstests für die Modellfolge, räumlich und zeitlich begrenzte Aktualisierungen sowie die Grafana-Abfragen für Wetterlinie und Grenzen.

Baue Unraid-Images aus dem lokalen Repository und gleiche den laufenden Code nach der Bereitstellung damit ab. Aktualisiere Beispielkonfiguration, Dokumentation und betroffene WebUI-Screenshots gemeinsam.

Übernimm für neue Projektdateien den AGPL-Lizenzhinweis am Dateianfang. Halte die Lizenzangaben für übernommene Daten getrennt fest.
