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
NEXT_VALUE = {FORECAST_POWER, FORECAST_LIVE, FORECAST_BOUNDS, "ensemble_mean", ENSEMBLE_MEAN_LIVE, "clear_power"}
TODAY_VALUE = {FORECAST_DAILY, FORECAST_DAILY_CURVES, "clear_daily"}

CURVES = {
    WEATHER: ("Wetterprognose", "Weather forecast",
              "Für jeden Zielzeitpunkt liefert das erste verfügbare Modell der eingestellten Kette den Hauptlauf.",
              "At each target time, the first available model in the configured chain supplies its main run."),
    WEATHER_LIVE: ("Wetterprognose mit WR-Livekorrektur", "Weather forecast with inverter correction",
                   "Die kurzfristige Anpassung setzt frische PV-Messwerte und genügend Tageslicht voraus.",
                   "The near-term adjustment needs fresh PV readings and enough daylight."),
    "ens_mean": ("Ensemble-Mittel", "Ensemble mean",
                 "Mittelwert der PV-Prognosen aus den verfügbaren Wettervarianten. Fehlt das Ensemble, nutzt Wattmorgen den Hauptlauf.",
                 "Average PV forecast across the available weather variants. Wattmorgen uses the main model run when the ensemble is missing."),
    "ens_mean_live": ("Ensemble-Mittel mit WR-Livekorrektur", "Ensemble mean with inverter correction",
                      "Fehlt das Ensemble, bildet der Hauptlauf desselben Modells die Grundlage.",
                      "When the ensemble is missing, the starting point is the same model's main run."),
    "weather_lower": ("Untere Prognosegrenze", "Lower forecast bound",
                      "Unteres Perzentil der PV-Leistung aus den Wettervarianten, zum Beispiel P10 bei 10 Prozent.",
                      "Lower power percentile across the weather variants, for example P10 when set to 10 percent."),
    "weather_upper": ("Obere Prognosegrenze", "Upper forecast bound",
                      "Oberes Perzentil der PV-Leistung aus den Wettervarianten, zum Beispiel P90 bei 10 Prozent.",
                      "Upper power percentile across the weather variants, for example P90 when set to 10 percent."),
    "weather_live_lower": ("Untere Grenze mit WR-Livekorrektur", "Lower bound with inverter correction",
                           "Bei 10 % ist dies P10 nach der Anpassung. Der Wert setzt ein verfügbares Ensemble voraus.",
                           "At 10%, this is the adjusted P10. It needs ensemble data."),
    "weather_live_upper": ("Obere Grenze mit WR-Livekorrektur", "Upper bound with inverter correction",
                           "Bei 10 % ist dies P90 nach der Anpassung. Der Wert setzt ein verfügbares Ensemble voraus.",
                           "At 10%, this is the adjusted P90. It needs ensemble data."),
    "klar": ("Schönwetterprofil", "Clear-sky profile",
             "Erwartete Leistung bei klarem Himmel mit den Schatten der Anlage.",
             "Expected power under a clear sky, including shade at the site."),
}

METRIC_HELP = {
    "today_kwh": ("Der Wert in kWh zählt auch abgelaufene Intervalle mit ihrer damals gespeicherten Prognose.",
                  "The kWh total includes elapsed intervals using their saved forecasts."),
    "remaining_today_kwh": ("Für die verbleibenden kWh bis Mitternacht zählt das laufende Intervall nur anteilig.",
                            "The kWh remaining before local midnight include only the unelapsed part of the current interval."),
    "tomorrow_kwh": ("Der Wert in kWh umfasst Mitternacht bis Mitternacht in der Anlagenzeitzone. Bei Lücken ist value null.",
                     "The kWh total runs from midnight to midnight in the site time zone. If coverage is incomplete, value is null."),
    "current_hour_kwh": ("Um 14:40 gilt der kWh-Wert für 14:00 bis 15:00 Uhr.",
                         "At 14:40, the kWh value covers 14:00 to 15:00."),
    "next_hour_kwh": ("Um 14:40 gilt der kWh-Wert für 15:00 bis 16:00 Uhr.",
                      "At 14:40, the kWh value covers 15:00 to 16:00."),
    "power_now_w": ("Um 14:07 gilt im 15-Minuten-Raster der Wattwert aus dem Prognosepunkt von 14:00 Uhr.",
                    "At 14:07 on a 15-minute grid, this uses the watt value from the 14:00 point."),
    "power_1h_w": ("Um 14:07 gilt der Wattwert aus dem Prognoseintervall, das 15:07 Uhr enthält.",
                   "At 14:07, this takes the value in watts from the forecast slot covering 15:07."),
    "power_12h_w": ("Der Zielzeitpunkt kann am nächsten Tag liegen. Um 20:00 Uhr enthält das Topic beispielsweise die Leistung für 08:00 Uhr.",
                    "The target may fall on the next day. At 20:00, for example, the topic gives the power at 08:00."),
    "power_24h_w": ("Der Zielzeitpunkt liegt exakt 24 Stunden später. Bei einer Zeitumstellung kann die örtliche Uhrzeit abweichen.",
                    "The target is exactly 24 hours later. The local clock time can differ across a daylight-saving change."),
    "peak_today_ms": ("Bei mehreren gleich hohen Spitzen gilt die erste. value enthält einen UTC-Zeitstempel und kann auch in der Vergangenheit liegen.",
                      "Ties use the first peak. The UTC timestamp in value can be in the past."),
    "peak_tomorrow_ms": ("value enthält den Beginn des Spitzenintervalls als UTC-Zeitstempel. Bei fehlenden Prognosewerten oder ohne Erzeugung ist value null.",
                         "value is the start of the peak interval in UTC. If forecast points are missing or no generation is expected, value is null."),
}

MEASUREMENTS = {
    FORECAST_POWER: ("Wetterkurve", "Weather power curve",
                     "Zeigt die erwartete PV-Leistung im Tagesverlauf. Sie beruht auf der Wettervorhersage und dem Schattenprofil.",
                     "Shows expected PV power throughout the day, using the weather forecast and the shade profile."),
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
CHANNELS = {"state": ("Einzelwert", "State"), "series": ("Tagesreihe", "Daily series")}
FIELDS = {
    FORECAST_BOUNDS: "lower_w, upper_w, percentile",
    FORECAST_DAILY_CURVES: "kwh, complete",
    "scores": "predicted_w, actual_w, abs_error_w, sq_error_w",
    "daily_scores": "error_kwh, abs_error_kwh",
    "training": "training_days, training_periods, training_minutes",
    "source_status": "image_time_s, age_min",
}


def measurement_help(measurement, channel):
    fields = FIELDS.get(measurement, "w" if measurement in NEXT_VALUE | {"actual", FORECAST_LIVE_RUNS} else "kwh")
    if channel == "series" and measurement == FORECAST_POWER:
        return (
            "Aktiviere die Tagesreihe, wenn du in Home Assistant oder openHAB die vorhergesagte Leistung als Kurve sehen willst. "
            "Wattmorgen sendet für heute und jeden verfügbaren Folgetag die Leistungspunkte in Watt, zum Beispiel 2.300 W um 13:15 Uhr. "
            "Die Werte beschreiben die Wetterprognose ohne Anpassung an aktuelle Wechselrichtermesswerte. "
            "\n\nFür eigene Diagramme enthält points je Punkt die Uhrzeit (time) und die Leistung (w).",
            "Enable the daily series to chart forecast PV power in Home Assistant or openHAB. Wattmorgen sends the points in watts "
            "for today and each available forecast day, for example 2,300 W at 13:15. The series uses the weather forecast without "
            "live inverter adjustment.\n\nFor custom charts, each item in points has a time and a power value w.",
        )
    if channel == "series":
        return (f"Für ein Diagramm mit mehreren Zeitpunkten. Je verfügbarem Kalendertag sendet Wattmorgen eine Liste "
                f"mit Werten und ihren Uhrzeiten. Im JSON stehen Uhrzeit und Werte unter points (time und {fields}).",
                f"Use this for a chart with multiple points. Wattmorgen sends one list of timestamped values per available day. "
                f"Each item in points includes time and {fields}.")
    if measurement in NEXT_VALUE:
        return (f"Für eine Kachel mit dem nächsten Prognosewert. Bei 15 Minuten Abstand ist das um 14:07 Uhr der Punkt "
                f"um 14:15 Uhr. Für 14:07 Uhr selbst nutze die Kennzahl Leistung jetzt. Das JSON enthält time und {fields}.",
                f"Use this for a tile with the next forecast value. On a 15-minute grid, at 14:07 it gives the 14:15 point. "
                f"For 14:07 itself use the Power now metric. The message includes time and {fields}.")
    if measurement in TODAY_VALUE:
        return (f"Für eine Kachel mit dem Ertrag des gesamten heutigen Kalendertags. Die Nachricht enthält den Tagesbeginn "
                f"in time und die Werte in {fields}.",
                f"Use this for a tile showing the yield for all of today in the site time zone. The message contains the day start "
                f"in time and the values in {fields}.")
    return (f"Für eine Kachel mit dem zuletzt gespeicherten Wert. Die Nachricht enthält seine Uhrzeit in time "
            f"und die Werte in {fields}.", f"Use this for a tile showing the last saved value. The message contains its timestamp "
            f"in time and the values in {fields}.")


DEFAULT_TOPIC_KEYS = frozenset({
    *(f"forecast/{WEATHER}/{field}" for field in (
        "today_kwh", "remaining_today_kwh", "tomorrow_kwh", "current_hour_kwh", "next_hour_kwh",
        "power_now_w", "peak_today_ms", "peak_tomorrow_ms",
    )),
    f"series/{FORECAST_POWER}/{WEATHER}/default",
})


def describe(topic_id, label, help_text):
    return {"id": topic_id, "label": label, "help": help_text, "default": topic_id in DEFAULT_TOPIC_KEYS}


def mqtt_topics():
    groups = [{
        "label": ("Dienststatus", "Service status"), "live": False,
        "help": ("Diese Topics stehen direkt unter dem MQTT-Präfix. Die Auswahl der Dachflächen beeinflusst sie nicht.",
                 "These topics sit directly under the MQTT prefix and apply to the entire instance."),
        "topics": [
            describe("availability", ("Verfügbarkeit", "Availability"),
                     ("Der Broker sendet offline auch bei unerwartetem Verbindungsabbruch. Nutze das Topic als Verfügbarkeitssignal für Sensoren.",
                      "The broker sends offline after an unexpected disconnect. Use this topic to set sensor availability.")),
            describe("metadata", ("Metadaten", "Metadata"),
                     ("scopes ordnet die Dachflächen-IDs ihren Anzeigenamen zu. Die Nachricht enthält auch die Topic-Muster und die Anlagenzeitzone.",
                      "scopes maps array IDs to display names. The message also contains topic patterns and the site time zone.")),
            describe("status", ("Wattmorgen-Status", "Wattmorgen status"),
                     ("forecast_status und training_status zeigen, ob Prognose und Training laufen oder auf Daten warten. time gibt den Versandzeitpunkt an.",
                      "Check forecast_status and training_status for forecast and training activity. time records when the message was sent.")),
        ],
    }]
    for curve, (*label, de_help, en_help) in CURVES.items():
        groups.append({
            "label": (f"{label[0]} · Kennzahlen", f"{label[1]} · Metrics"), "live": curve in LIVE_CURVES,
            "help": (de_help, en_help),
            "topics": [describe(f"forecast/{curve}/{field}", (de, en), METRIC_HELP[field])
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
            entries = []
            for model in matching:
                variant = CURVES[model][:2] if measurement == FORECAST_DAILY_CURVES else ("", "")
                if measurement == "daily":
                    variant = ("Gemessen", "Measured") if model == "ist" else ("Wetterreferenz", "Weather reference")
                for lead in LEADS.get(measurement, ("default",)):
                    for channel in columns:
                        label = CHANNELS[channel]
                        suffix = "" if lead == "default" else f" · {lead[:-1]} {'min' if lead.endswith('m') else 'd'}"
                        entries.append(describe(f"{channel}/{measurement}/{model}/{lead}",
                            tuple(" · ".join(filter(None, (item, kind))) + suffix for item, kind in zip(label, variant)),
                            measurement_help(measurement, channel)))
            groups.append({"label": group_label, "live": live, "help": group_help, "topics": entries})
    return groups


TOPIC_KEYS = {entry["id"] for group in mqtt_topics() for entry in group["topics"]}
LIVE_TOPIC_KEYS = {entry["id"] for group in mqtt_topics() if group["live"] for entry in group["topics"]}
DEFAULT_DISABLED_TOPICS = sorted(TOPIC_KEYS - LIVE_TOPIC_KEYS - DEFAULT_TOPIC_KEYS)

