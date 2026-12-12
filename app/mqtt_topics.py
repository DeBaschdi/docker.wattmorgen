# Copyright (C) 2026 Bastian Kleinschmidt
# SPDX-License-Identifier: AGPL-3.0-only
#
# This file is part of Wattmorgen.
#
# Wattmorgen is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, version 3 of the License.
#
# Wattmorgen is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Wattmorgen. If not, see <https://www.gnu.org/licenses/>.

"""Bilingual descriptions and defaults for the MQTT topic catalog."""

from output_config import (DAILY_CURVES, ENSEMBLE_MEAN_LIVE, EXTENDED_LEADS, FORECAST_BOUNDS, FORECAST_DAILY,
                           FORECAST_DAILY_CURVES, FORECAST_DAY_AHEAD, FORECAST_LIVE, FORECAST_LIVE_RUNS,
                           FORECAST_POWER, OVERVIEW_FIELDS, SHORT_LEADS, WEATHER, WEATHER_LIVE)

MODELS = {
    FORECAST_POWER: (WEATHER,), FORECAST_LIVE: (WEATHER_LIVE,), FORECAST_BOUNDS: (WEATHER, WEATHER_LIVE),
    "ensemble_mean": ("ens_mean",), ENSEMBLE_MEAN_LIVE: ("ens_mean_live",), "clear_power": ("klar",),
    "clear_daily": ("klar",), FORECAST_DAILY: (WEATHER,), FORECAST_DAILY_CURVES: tuple(DAILY_CURVES),
    FORECAST_LIVE_RUNS: (WEATHER_LIVE,), FORECAST_DAY_AHEAD: (WEATHER,), "actual": ("ist",),
    "daily": ("ist", "prognose"), "daily_scores": ("prognose",), "scores": ("prognose",),
    "training": ("default",), "source_status": ("eumetsat_rss",),
}
LEADS = {
    FORECAST_LIVE_RUNS: tuple(f"{lead}m" for lead in (*SHORT_LEADS, *EXTENDED_LEADS)),
    "scores": tuple(f"{lead}m" for lead in (*SHORT_LEADS, *EXTENDED_LEADS)),
    FORECAST_DAY_AHEAD: tuple(f"{days}d" for days in range(1, 7)),
}
TIMELINES = set(MODELS) - {"source_status"}
LIVE_CURVES = {WEATHER_LIVE, "ens_mean_live", "weather_live_lower", "weather_live_upper"}

CURVES = {
    WEATHER: ("Wetterprognose", "Weather forecast",
              "Erwartete PV-Leistung aus dem Wettermodell, der Anlage und ihrem Schattenprofil. "
              "Die Kurve eignet sich für den späteren Vergleich mit den Istwerten.",
              "Expected PV power from the weather model, the PV system and its shade profile. "
              "Use this curve to compare the forecast with actual readings later."),
    WEATHER_LIVE: ("Wetterprognose mit WR-Livekorrektur", "Weather forecast with inverter correction",
                   "Aktuelle Wechselrichtermesswerte korrigieren die Wetterprognose. Der Einfluss nimmt nach 15 Minuten ab "
                   "und endet nach 60 Minuten. Nahe Werte enthalten bereits Ist-Daten.",
                   "Recent inverter readings adjust the weather forecast. The adjustment fades after 15 minutes "
                   "and ends after 60 minutes. Near-term values already incorporate actual readings."),
    "ens_mean": ("Ensemble-Mittel", "Ensemble mean",
                 "Mittelwert der PV-Prognosen aus den verfügbaren Wettervarianten. Fehlt das Ensemble, nutzt Wattmorgen den Hauptlauf.",
                 "Average PV forecast across the available weather variants. Wattmorgen uses the main model run when the ensemble is missing."),
    "ens_mean_live": ("Ensemble-Mittel mit WR-Livekorrektur", "Ensemble mean with inverter correction",
                      "Die Wechselrichterkorrektur verschiebt das Ensemble-Mittel in der ersten Stunde.",
                      "The inverter adjustment shifts the ensemble mean within the first hour."),
    "weather_lower": ("Untere Prognosegrenze", "Lower forecast bound",
                      "Unteres Perzentil der PV-Leistung aus den Wettervarianten, zum Beispiel P10 bei 10 Prozent.",
                      "Lower power percentile across the weather variants, for example P10 when set to 10 percent."),
    "weather_upper": ("Obere Prognosegrenze", "Upper forecast bound",
                      "Oberes Perzentil der PV-Leistung aus den Wettervarianten, zum Beispiel P90 bei 10 Prozent.",
                      "Upper power percentile across the weather variants, for example P90 when set to 10 percent."),
    "weather_live_lower": ("Untere Grenze mit WR-Livekorrektur", "Lower bound with inverter correction",
                           "Die Wechselrichterkorrektur verschiebt die untere Ensemblegrenze in der ersten Stunde.",
                           "The inverter adjustment shifts the lower ensemble bound within the first hour."),
    "weather_live_upper": ("Obere Grenze mit WR-Livekorrektur", "Upper bound with inverter correction",
                           "Die Wechselrichterkorrektur verschiebt die obere Ensemblegrenze in der ersten Stunde.",
                           "The inverter adjustment shifts the upper ensemble bound within the first hour."),
    "klar": ("Schönwetterprofil", "Clear-sky profile",
             "Erwartete Leistung bei klarem Himmel mit den Schatten der Anlage.",
             "Expected power under a clear sky, including shade at the site."),
}

METRIC_HELP = {
    "today_kwh": ("Erwarteter Ertrag in kWh für den gesamten heutigen Kalendertag der Anlage. Für vergangene Intervalle gilt die jeweils gespeicherte Prognose.",
                  "Expected yield in kWh for the full local day, using the saved forecasts for elapsed intervals."),
    "remaining_today_kwh": ("Erwarteter Ertrag in kWh ab jetzt bis Mitternacht. Das laufende Intervall zählt anteilig.",
                            "Expected yield in kWh from now to local midnight. The current interval is prorated."),
    "tomorrow_kwh": ("Erwarteter Ertrag in kWh für den vollständigen morgigen Kalendertag der Anlage.",
                     "Expected yield in kWh for the full next calendar day at the site."),
    "current_hour_kwh": ("Erwarteter Ertrag in kWh für die ganze aktuelle Uhrstunde der Anlage.",
                         "Expected yield in kWh for the entire current clock hour at the site."),
    "next_hour_kwh": ("Erwarteter Ertrag in kWh für die nächste volle Uhrstunde der Anlage.",
                      "Expected yield in kWh for the next full clock hour at the site."),
    "power_now_w": ("Erwartete Leistung in Watt für das laufende Prognoseintervall.",
                    "Expected power in watts for the current forecast interval."),
    "power_1h_w": ("Erwartete Leistung in Watt eine Stunde ab jetzt.",
                   "Expected power in watts one hour from now."),
    "power_12h_w": ("Erwartete Leistung in Watt zwölf Stunden ab jetzt.",
                    "Expected power in watts twelve hours from now."),
    "power_24h_w": ("Erwartete Leistung in Watt 24 Stunden ab jetzt.",
                    "Expected power in watts 24 hours from now."),
    "peak_today_ms": ("Beginn des frühesten Intervalls mit der höchsten Leistung heute, als ISO-Zeitstempel in UTC.",
                      "Start of the earliest interval with today's highest power, as an ISO timestamp in UTC."),
    "peak_tomorrow_ms": ("Beginn des frühesten Intervalls mit der höchsten Leistung morgen, als ISO-Zeitstempel in UTC.",
                         "Start of the earliest interval with tomorrow's highest power, as an ISO timestamp in UTC."),
}

MEASUREMENTS = {
    FORECAST_POWER: ("Wetterkurve", "Weather power curve", *CURVES[WEATHER][2:]),
    FORECAST_LIVE: ("Wetterkurve mit WR-Livekorrektur", "Weather power with inverter correction", *CURVES[WEATHER_LIVE][2:]),
    "ensemble_mean": ("Ensemble-Leistungskurve", "Ensemble power curve", *CURVES["ens_mean"][2:]),
    ENSEMBLE_MEAN_LIVE: ("Ensemble-Leistungskurve mit WR-Livekorrektur", "Ensemble power with inverter correction",
                        *CURVES["ens_mean_live"][2:]),
    FORECAST_BOUNDS: ("Prognosegrenzen der Leistung", "Power forecast bounds",
                      "Untere und obere Leistungsschätzung aus dem Ensemble in Watt. Die Perzentile geben die Wetterunsicherheit an.",
                      "Lower and upper ensemble power estimates in watts. The percentiles indicate weather uncertainty."),
    "clear_power": ("Schönwetter-Leistungskurve", "Clear-sky power curve", *CURVES["klar"][2:]),
    "clear_daily": ("Schönwetter-Tagesertrag", "Clear-sky daily yield",
                    "Die Energie in kWh, die das Schönwetterprofil für den gesamten Kalendertag ergibt.",
                    "Energy in kWh from the clear-sky profile over a full calendar day."),
    FORECAST_DAILY: ("Tagesertrag aus dem Wetterlauf", "Daily yield from the weather run",
                     "Der erwartete Tagesertrag in kWh, berechnet aus dem jeweiligen Wetterlauf.",
                     "Expected daily energy in kWh from the applicable weather run."),
    FORECAST_DAILY_CURVES: ("Tagesertrag je Kurve", "Daily yield per curve",
                            "Tagesertrag in kWh aus den veröffentlichten Leistungspunkten der gewählten Kurve. "
                            "Für heute zählen auch früher gespeicherte Prognosepunkte.",
                            "Daily energy in kWh from the selected published power curve, including saved forecasts for elapsed intervals."),
    FORECAST_LIVE_RUNS: ("Archiv der WR-Liveprognosen", "Inverter-adjusted forecast archive",
                         "Gespeicherte Schätzung in Watt für einen festen Vorlauf ab dem Zeitpunkt der Vorhersage.",
                         "Saved power estimate in watts with a fixed lead time from when the forecast was issued."),
    FORECAST_DAY_AHEAD: ("Archiv früherer Tagesprognosen", "Earlier daily forecast archive",
                         "Erste vollständige Tagesprognose in kWh ab 06:00 Uhr je Vorlauf in Tagen.",
                         "First complete daily forecast in kWh from 06:00 local time for each lead time in days."),
    "actual": ("Gemessene PV-Leistung", "Measured PV power",
               "Tatsächlich vom Wechselrichter oder der Messquelle gemeldete Leistung in Watt für den Vergleich mit der Prognose.",
               "Actual power in watts reported by the inverter or measurement source, for comparison with the forecast."),
    "daily": ("Gemessener Tagesertrag und Referenz", "Measured daily yield and reference",
              "Gemessener Tagesertrag und die separat archivierte Wetterprognose zum Vergleich in kWh.",
              "Measured daily yield and the separately archived weather forecast for comparison in kWh."),
    "scores": ("Fehler der WR-Liveprognose", "Inverter-adjusted forecast error",
               "Vergleicht eine archivierte Prognose mit WR-Livekorrektur mit dem gemessenen Leistungswert zum Zielzeitpunkt.",
               "Compares an archived inverter-adjusted forecast with the measured power at the target time."),
    "daily_scores": ("Fehler des Tagesertrags", "Daily yield error",
                     "Vorzeichenbehaftete und absolute Abweichung der Wetter-Tagesprognose vom gemessenen Tagesertrag in kWh.",
                     "Signed and absolute errors between the weather forecast's daily yield and measured yield in kWh."),
    "training": ("Trainingsstatistik", "Training statistics",
                 "Zeigt die für das Schattenprofil verwendeten Trainingstage, Zeitfenster und Minuten je String.",
                 "Shows the training days, intervals and minutes used for each string's shade profile."),
    "source_status": ("Satellitenstatus", "Satellite status",
                      "Zeitpunkt und Alter des zuletzt verfügbaren EUMETSAT-Satellitenbilds.",
                      "Timestamp and age of the latest available EUMETSAT satellite image."),
}
CHANNELS = {
    "state": (("Einzelwert", "State"), ("Enthält einen Wert für den nächsten Prognosepunkt, den heutigen Tag "
                                       "oder den jüngsten gespeicherten Zeitpunkt dieser Reihe.",
                                       "Contains the next forecast point, today's yield or the latest saved value for this series.")),
    "series": (("Tagesreihe", "Daily series"), ("Enthält die Zeitpunkte und Werte eines Kalendertags der Anlage als JSON-Dokument.",
                                               "Contains timestamps and values for one local calendar day in a JSON document.")),
}


def describe(topic_id, label, help_text):
    return {"id": topic_id, "label": label, "help": help_text}


def mqtt_topics():
    groups = [{
        "label": ("Dienststatus", "Service status"), "live": False,
        "help": ("Allgemeine Meldungen für diese Wattmorgen-Instanz.", "General messages for this Wattmorgen instance."),
        "topics": [
            describe("availability", ("Verfügbarkeit", "Availability"),
                     ("Meldet online oder offline, auch bei einer unterbrochenen MQTT-Verbindung.",
                      "Reports online or offline, including an unexpected MQTT disconnect.")),
            describe("metadata", ("Metadaten", "Metadata"),
                     ("Enthält die Topic-Struktur, Dachflächen, Anlagenzeitzone, Einheiten und das Aktualisierungsintervall.",
                      "Contains topic paths, arrays, site time zone, units and the refresh interval.")),
            describe("status", ("Wattmorgen-Status", "Wattmorgen status"),
                     ("Meldet Dienstzustand, Version, Prognosestand und Fortschritt des Schattentrainings.",
                      "Reports service state, version, forecast state and shade training progress.")),
        ],
    }]
    for curve, (*label, de_help, en_help) in CURVES.items():
        groups.append({
            "label": (f"{label[0]} · Kennzahlen", f"{label[1]} · Metrics"), "live": curve in LIVE_CURVES,
            "help": (de_help, en_help),
            "topics": [describe(f"forecast/{curve}/{field}", (de, en),
                                (f"{METRIC_HELP[field][0]} {de_help}", f"{METRIC_HELP[field][1]} {en_help}"))
                       for field, (de, en, _) in OVERVIEW_FIELDS.items()],
        })
    for measurement, models in MODELS.items():
        de, en, de_help, en_help = MEASUREMENTS[measurement]
        columns = CHANNELS if measurement in TIMELINES else ("state",)
        for live in (False, True):
            matching = [model for model in models if (model in LIVE_CURVES or measurement == "scores") == live]
            if not matching:
                continue
            group_label = (de, en)
            group_help = (de_help, en_help)
            if live and len(matching) < len(models):
                group_label = (de + " mit WR-Livekorrektur", en + " with inverter correction")
                group_help = (de_help + " Die Werte enthalten die Wechselrichterkorrektur.",
                              en_help + " These values incorporate the inverter adjustment.")
            entries = []
            for model in matching:
                variant = CURVES[model][:2] if measurement == FORECAST_DAILY_CURVES else ("", "")
                if measurement == "daily":
                    variant = ("Gemessen", "Measured") if model == "ist" else ("Wetterreferenz", "Weather reference")
                for lead in LEADS.get(measurement, ("default",)):
                    for channel in columns:
                        label, help_text = CHANNELS[channel]
                        suffix = "" if lead == "default" else f" · {lead[:-1]} {'min' if lead.endswith('m') else 'd'}"
                        entries.append(describe(f"{channel}/{measurement}/{model}/{lead}",
                            tuple(" · ".join(filter(None, (item, kind))) + suffix for item, kind in zip(label, variant)),
                            tuple(" ".join(filter(None, (body, detail, name + suffix if suffix or name else "")))
                                  for body, detail, name in zip(group_help, help_text, variant))))
            groups.append({"label": group_label, "live": live, "help": group_help, "topics": entries})
    return groups


TOPIC_KEYS = {entry["id"] for group in mqtt_topics() for entry in group["topics"]}
LIVE_TOPIC_KEYS = {entry["id"] for group in mqtt_topics() if group["live"] for entry in group["topics"]}

