# Wie genau ist das Schönwetterprofil?

[English](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ACCURACY.md) · [Zurück zur README](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README_de.md)

## Wattmorgen 1.1.0 (V11) und 1.2.0 (V12)

Beide Versionen haben mit denselben aufgezeichneten PV- und Wetterdaten neu trainiert. Für V11 lief das veröffentlichte Docker-Hub-Image. Für V12 lief der Quellstand von Wattmorgen 1.2.0. Der Rücktest umfasst **1.237 Viertelstunden an 48 Tagen**, jeweils vier Tage je Kalendermonat. Alle Anlagenvarianten wurden zu denselben Zeitpunkten bewertet. Die Varianten mit einem und zwei Strings verwenden einzelne Dachflächen derselben Anlage. [Veröffentlichtes Image 1.1.0](https://hub.docker.com/r/debaschdi/wattmorgen/tags?name=amd64-1.1.0)

Jede Zelle zeigt die Kurvenübereinstimmung für **V11 → V12**.

| Anlage | 6 Monate | 12 Monate | 24 Monate | Volle Historie |
| --- | ---: | ---: | ---: | ---: |
| Gesamtanlage (fünf Strings) | — | 90,62 % → 91,42 % | 90,39 % → 90,22 % | 90,35 % → 89,45 % |
| Scheunenseite | 83,36 % → 86,21 % | 83,51 % → 87,83 % | 83,43 % → 86,59 % | — |
| Garagenseite | 86,87 % → 88,05 % | 87,07 % → 90,22 % | 85,88 % → 89,68 % | — |
| Garagen- und Straßenseite | 88,81 % → 89,90 % | 88,91 % → 90,38 % | 88,59 % → 89,38 % | — |
| Pool- und Terrassenseite | 86,57 % → 88,80 % | 87,47 % → 91,12 % | 86,79 % → 90,22 % | — |
| Straßen- und Terrassenseite | 89,06 % → 89,88 % | 89,59 % → 90,49 % | 89,60 % → 89,77 % | — |

Der Trainingszeitraum endet am 09.12.2026. Die Zeiträume mit 6, 12 und 24 Monaten beginnen am 10.06.2026, 10.12.2025 beziehungsweise 10.12.2024. Die volle Historie beginnt am 01.07.2023. Das Profil aus sechs Monaten wird auch in Monaten außerhalb seines Trainingszeitraums geprüft.

### Einzelne Dachflächen im Training der Gesamtanlage

| Dachfläche | V11 | V12 |
| --- | ---: | ---: |
| Straßenseite | 89,24 % | 87,77 % |
| Terrassenseite | 88,09 % | 90,19 % |
| Poolseite | 87,34 % | 89,25 % |
| Garagenseite | 89,56 % | 88,80 % |
| Scheunenseite | 87,99 % | 87,15 % |

### Gesamtanlage je Monat mit voller Historie

| Monat | Viertelstunden | V11 | V12 |
| --- | ---: | ---: | ---: |
| Januar | 79 | 89,43 % | 85,85 % |
| Februar | 77 | 91,29 % | 86,73 % |
| März | 102 | 85,43 % | 86,06 % |
| April | 138 | 88,68 % | 92,49 % |
| Mai | 155 | 91,11 % | 87,74 % |
| Juni | 139 | 93,15 % | 89,25 % |
| Juli | 143 | 93,48 % | 89,03 % |
| August | 123 | 93,55 % | 89,44 % |
| September | 74 | 88,53 % | 91,23 % |
| Oktober | 78 | 88,74 % | 94,64 % |
| November | 54 | 89,71 % | 96,15 % |
| Dezember | 75 | 83,24 % | 83,57 % |

## Prüfmethode

Beide Versionen trainierten automatisch aus PV-Messungen, ERA5 und Satellitenstrahlung. Die vollständigen Prüftage blieben bei den PV- und Wetterdaten für das Training außen vor. Gewertet wurden Viertelstunden mit vollständigen Wechselrichtermessungen, stabiler Direkteinstrahlung aus Satellitendaten und vernachlässigbarer Schneehöhe in ERA5. Dazu gehören auch Intervalle, in denen einzelne Dächer im Schatten lagen. Gemessen wird die Güte des wiederkehrenden Jahresprofils. Messungen an den übrigen Tagen vor und nach einem Prüftag können ins Training einfließen.

Je Viertelstunde zählt der absolute Unterschied zwischen berechneter Schönwetterleistung und gemessener Leistung. Bei Anlagen mit mehreren Strings addieren wir zuerst deren Leistung zum jeweiligen Zeitpunkt. Die Summe der absoluten Abweichungen teilen wir durch die Summe der gemessenen Leistungen und ziehen diesen Anteil von 100 % ab. Identische Kurven erreichen 100 %. Zeitpunkte mit höherer Leistung haben mehr Einfluss. Die Einzelwerte je Dachfläche zeigen auch Unterschiede, die sich beim Addieren der Dachleistungen ausgleichen.

Jede Version berechnet ihre Schönwetterkurve mit ihrer eigenen Wetterreferenz. Temperatur, Wind und lokale Wolken am Prüftag können davon abweichen. Die Ergebnisse beziehen sich auf die eine Anlage und die gewählten Zeitabschnitte. Das Viertelstundenraster eignet sich zum Vergleich der Kurvenform und der Leistung über den Tag. Der genaue Zeitpunkt eines Schattenwechsels lässt sich anhand von Minutenkurven prüfen.

<details>
<summary>Prüftage</summary>

2025-12-15, 2025-12-16, 2025-12-17, 2025-12-26, 2026-01-15, 2026-01-16, 2026-01-20, 2026-01-24, 2026-02-18, 2026-02-25, 2026-02-26, 2026-02-27, 2026-03-04, 2026-03-10, 2026-03-18, 2026-03-27, 2026-04-02, 2026-04-11, 2026-04-15, 2026-04-26, 2026-05-02, 2026-05-09, 2026-05-22, 2026-05-26, 2026-06-05, 2026-06-13, 2026-06-18, 2026-06-26, 2026-07-04, 2026-07-11, 2026-07-18, 2026-07-25, 2026-08-04, 2026-08-11, 2026-08-16, 2026-08-23, 2026-09-04, 2026-09-11, 2026-09-15, 2026-09-26, 2026-10-05, 2026-10-06, 2026-10-15, 2026-10-27, 2026-11-05, 2026-11-13, 2026-11-21, 2026-11-24

</details>

## Hilf mit einer Schönwettermeldung

Unter **Schattenkorrektur → Schönwettertag melden** kannst du einen Tag mit stabiler Sonne, schneefreien Modulen und regulärem Anlagenbetrieb bestätigen. Wattmorgen gibt geeigneten Werten beim Lernen mehr Gewicht. Decken mehrere Meldungen dieselbe Kalenderminute ab, hat die neuere geeignete Messung Vorrang. [Meldungen und Gewichtung](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN_de.md#einen-schönwettertag-melden)
