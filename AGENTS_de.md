# Wattmorgen

[English](AGENTS.md)

Lies vor Änderungen die [DEVELOPMENT.md](DEVELOPMENT_de.md). Sie ordnet die Module zu und beschreibt Tests, Datenflüsse und Persistenz. Die [README.md](README_de.md) erklärt Installation und Ersteinrichtung. [ADMIN.md](ADMIN_de.md) beschreibt Betrieb, Konfiguration und Prognoseverhalten.

Halte die englischen und deutschen Fassungen der betroffenen Dokumente im selben Änderungssatz aktuell. Bedienung, Konfiguration, Ausgaben und Prognoseverhalten gehören in die ADMIN.md. Modulübersicht, Schnittstellen, Datenformate und Prüfschritte gehören in die DEVELOPMENT.md. Passe die Beispielkonfiguration an, wenn sich ihre Werte oder Felder ändern.

Wetterlinie und kombinierte Prognose verwenden je Zielzeitpunkt die in Wattmorgen eingestellte Modellfolge. Die Ensemblegrenzen kommen vom selben Modell wie die Leistung am jeweiligen Punkt. Pflege Regressionstests für die Modellfolge, räumlich und zeitlich begrenzte Aktualisierungen sowie die Grafana-Abfragen für Wetterlinie und Grenzen.

Baue Unraid-Images aus dem lokalen Repository und gleiche den laufenden Code nach der Bereitstellung damit ab. Aktualisiere Beispielkonfiguration, Dokumentation und betroffene WebUI-Screenshots gemeinsam.

Übernimm für neue Quelldateien den AGPL-Lizenzhinweis am Dateianfang. Markdown-Dokumentation braucht diesen Vorspann nicht. Halte die Lizenzangaben für übernommene Daten getrennt fest.
