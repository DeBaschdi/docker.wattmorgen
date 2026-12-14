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


"""Validation and naming for configurable InfluxDB output."""
import re

from settings import connection, numeric, same_influx, text
from weather_models import WEATHER_MODES, normalize_chain

WEATHER = "weather"
WEATHER_LIVE = "weather_live"
FORECAST_POWER = "weather_forecast"
FORECAST_LIVE = "weather_forecast_live"
FORECAST_BOUNDS = "weather_forecast_bounds"
FORECAST_DAILY = "weather_forecast_daily"
FORECAST_DAILY_CURVES = "forecast_daily_by_curve"
FORECAST_LIVE_RUNS = "weather_forecast_live_runs"
FORECAST_DAY_AHEAD = "weather_forecast_day_ahead"
FORECAST_OVERVIEW = "forecast_overview"
ENSEMBLE_MEAN_LIVE = "ensemble_mean_live"
SHORT_LEADS = (5, 10, 15, 30)
EXTENDED_LEADS = (60, 180, 360, 720, 1440, 2880, 5760, 8640)
WEATHER_LABEL = "Wetterprognose ohne Livekorrektur"
LIVE_LABEL = "Wetterprognose mit Livekorrektur"

# Field order is also the display order in the WebUI and Grafana.
OVERVIEW_FIELDS = {
    "today_kwh": ("Ertrag heute", "Yield today", "kWh"),
    "remaining_today_kwh": ("Rest heute", "Remaining today", "kWh"),
    "tomorrow_kwh": ("Ertrag morgen", "Yield tomorrow", "kWh"),
    "current_hour_kwh": ("Aktuelle Stunde", "Current hour", "kWh"),
    "next_hour_kwh": ("Nächste Stunde", "Next hour", "kWh"),
    "power_now_w": ("Leistung jetzt", "Power now", "W"),
    "power_1h_w": ("Leistung in 1 h", "Power in 1 h", "W"),
    "power_12h_w": ("Leistung in 12 h", "Power in 12 h", "W"),
    "power_24h_w": ("Leistung in 24 h", "Power in 24 h", "W"),
    "peak_today_ms": ("Spitzenzeit heute", "Peak time today", "timestamp"),
    "peak_tomorrow_ms": ("Spitzenzeit morgen", "Peak time tomorrow", "timestamp"),
}

WEATHER_BENCHMARK = "weather_benchmark"
WEATHER_BENCHMARK_OVERVIEW = "weather_benchmark_overview"
WEATHER_BENCHMARK_RANKING = "weather_benchmark_ranking"
DEFAULT_BENCHMARK_YIELD_WEIGHT = 60
DEFAULT_BENCHMARK_EVENT_TOLERANCE = 60
BENCHMARK_RANK_FIELDS = {"overall": "rank_overall", "yield": "rank_yield", "events": "rank_events"}
BENCHMARK_RANKING_TIME = "2100-01-01T00:00:00Z"

LEGACY_FORECAST_SERIES = {
    "forecast": FORECAST_LIVE, "weather_power": FORECAST_POWER, "forecast_band": FORECAST_BOUNDS,
    "daily_forecast": FORECAST_DAILY, "daily_curve": FORECAST_DAILY_CURVES,
    "forecast_runs": FORECAST_LIVE_RUNS, "day_ahead": FORECAST_DAY_AHEAD,
}

# Names under which the service stores data for its own evaluation.
SERIES = {
    WEATHER_BENCHMARK_RANKING: ("Wettermodellvergleich · Rangliste", None, "rank", "forecast_kwh",
                                "measured_kwh", "error_pct", "rank_error_pct", "forecast_coverage_pct",
                                "days_comparable", "days_completed", "paired_intervals",
                                "window_start_s", "window_end_s", "window_open", "models_ranked", "model_available",
                                "ranking_anchor", "yield_accuracy_pct", "event_accuracy_pct", "overall_accuracy_pct",
                                "rank_yield", "rank_events", "rank_overall", "event_days_comparable",
                                "event_hits", "event_misses", "event_false_alarms"),
    WEATHER_BENCHMARK_OVERVIEW: ("Wettermodellvergleich · Übersicht", None, "rank", "forecast_kwh",
                                 "measured_kwh", "error_pct", "forecast_coverage_pct", "paired_intervals"),
    WEATHER_BENCHMARK: ("Wettermodellvergleich", None, "rank", "paired_intervals", "model_intervals",
                        "measured_intervals", "mae_w", "forecast_kwh", "measured_kwh", "error_kwh", "updated_s"),
    FORECAST_LIVE: (LIVE_LABEL, "laufzeit", "w", "issued_s", "weather_model", "weather_interval_min", "calculated_pct", "learned_pct", "manual_pct"),
    FORECAST_POWER: (WEATHER_LABEL, "laufzeit", "w", "issued_s", "weather_model", "weather_interval_min", "calculated_pct", "learned_pct", "manual_pct"),
    "ensemble_mean": ("Ensemble-Mittel ohne Livekorrektur", "laufzeit", "w", "issued_s", "weather_model", "weather_interval_min", "ensemble_members", "ensemble_issued_s", "ensemble_run_s"),
    ENSEMBLE_MEAN_LIVE: ("Ensemble-Mittel mit Livekorrektur", "laufzeit", "w", "issued_s", "weather_model", "weather_interval_min", "ensemble_members", "ensemble_issued_s", "ensemble_run_s"),
    FORECAST_BOUNDS: ("Prognoseintervalle · mit und ohne Livekorrektur", "laufzeit", "lower_w", "upper_w", "percentile", "issued_s", "weather_model", "weather_interval_min", "ensemble_members", "ensemble_issued_s"),
    "actual": ("Gemessene PV-Leistung", "laufzeit", "w"),
    "clear_power": ("Schönwetterpotenzial · Leistung", "laufzeit", "w", "issued_s", "calculated_pct", "learned_pct", "manual_pct"),
    FORECAST_DAILY: (WEATHER_LABEL + " · Tagesertrag aus dem Wetterlauf", "laufzeit", "kwh", "issued_s", "weather_model", "weather_interval_min"),
    FORECAST_DAILY_CURVES: ("Tagesertrag je Prognosekurve", "laufzeit", "kwh", "issued_s", "complete"),
    FORECAST_OVERVIEW: ("Kennzahlen je Prognosekurve", "laufzeit", "issued_s", *OVERVIEW_FIELDS),
    "clear_daily": ("Schönwetterpotenzial · Tagesertrag", "laufzeit", "kwh", "issued_s"),
    FORECAST_LIVE_RUNS: (LIVE_LABEL + " · Frühere Läufe", "laufzeit", "w", "issued_s", "source_issued_s", "weather_model", "weather_interval_min"),
    FORECAST_DAY_AHEAD: (WEATHER_LABEL + " · Frühere Tagesprognosen", "laufzeit", "kwh", "issued_s", "weather_model", "weather_interval_min"),
    "daily": ("Gemessener Tagesertrag und Referenzprognose", None, "kwh", "issued_s"),
    "scores": ("Abweichung der Kurzfristprognose", "laufzeit", "abs_error_w", "sq_error_w", "predicted_w", "actual_w"),
    "daily_scores": ("Abweichung beim Tagesertrag", None, "error_kwh", "abs_error_kwh"),
    "training": ("Trainingsstatistik", None, "training_periods", "training_minutes", "training_days",
                 "measured_calendar_days", "first_training_day", "last_training_day"),
}
TAGS = ("scope", "model", "lead")
EXTRA_TAGS = {
    WEATHER_BENCHMARK: {"period"}, WEATHER_BENCHMARK_OVERVIEW: {"period"},
    WEATHER_BENCHMARK_RANKING: {"period", "ranking_window"},
}
DAILY_CURVES = {
    WEATHER_LIVE: (FORECAST_LIVE, WEATHER_LIVE, "w", LIVE_LABEL),
    WEATHER: (FORECAST_POWER, WEATHER, "w", WEATHER_LABEL),
    "ens_mean": ("ensemble_mean", "ens_mean", "w", "Ensemble-Mittel ohne Livekorrektur"),
    "ens_mean_live": (ENSEMBLE_MEAN_LIVE, "ens_mean_live", "w", "Ensemble-Mittel mit Livekorrektur"),
    "weather_live_lower": (FORECAST_BOUNDS, WEATHER_LIVE, "lower_w", LIVE_LABEL + " · Untere Grenze"),
    "weather_live_upper": (FORECAST_BOUNDS, WEATHER_LIVE, "upper_w", LIVE_LABEL + " · Obere Grenze"),
    "weather_lower": (FORECAST_BOUNDS, WEATHER, "lower_w", WEATHER_LABEL + " · Untere Grenze"),
    "weather_upper": (FORECAST_BOUNDS, WEATHER, "upper_w", WEATHER_LABEL + " · Obere Grenze"),
}
OVERVIEW_CURVES = {**DAILY_CURVES, "klar": ("clear_power", "klar", "w", "Schönwetterprofil")}
CURVE_LABELS = {
    WEATHER_LIVE: ("Wetter · mit Live", "Weather · live"),
    WEATHER: ("Wetter · ohne Live", "Weather · raw"),
    "ens_mean": ("Ensemble · ohne Live", "Ensemble · raw"),
    "ens_mean_live": ("Ensemble · mit Live", "Ensemble · live"),
    "weather_live_lower": ("Untergrenze · mit Live", "Lower bound · live"),
    "weather_live_upper": ("Obergrenze · mit Live", "Upper bound · live"),
    "weather_lower": ("Untergrenze · ohne Live", "Lower bound · raw"),
    "weather_upper": ("Obergrenze · ohne Live", "Upper bound · raw"),
    "klar": ("Schönwetterprofil", "Clear-sky profile"),
}
STRING_FIELDS = {"weather_model", "first_training_day", "last_training_day", "ranking_anchor"}
INTEGER_FIELDS = {
    "rank", "paired_intervals", "model_intervals", "measured_intervals", "updated_s", "complete", "percentile", "ensemble_members", "ensemble_issued_s", "ensemble_run_s", "issued_s", "source_issued_s", "weather_interval_min", "training_periods",
                  "training_minutes", "training_days", "measured_calendar_days",
                  "peak_today_ms", "peak_tomorrow_ms", "days_comparable", "days_completed",
                  "window_start_s", "window_end_s", "window_open", "models_ranked", "model_available",
                  *BENCHMARK_RANK_FIELDS.values(), "event_days_comparable", "event_hits", "event_misses",
                  "event_false_alarms"}


def integer(value, label, low, high):
    converted = numeric(value,label,low,high)
    if not converted.is_integer():
        raise ValueError(f"{label}: ganze Zahl erwartet")
    return int(converted)


def forecast_options(value):
    if not isinstance(value, dict):
        raise ValueError("Ungültige Prognose-Einstellungen")
    weather_model = value.get("weather_model","auto")
    if weather_model not in WEATHER_MODES:
        raise ValueError("Unbekanntes Wettermodell")
    benchmark = value.get("weather_benchmark", False)
    if not isinstance(benchmark, bool):
        raise ValueError("Der Wettermodellvergleich muss ein- oder ausgeschaltet sein.")
    weather_step = integer(value.get("weather_step",5),"Prognoseauflösung",5,60)
    clear_step = integer(value.get("clear_step",60),"Schönwetterauflösung",15,60)
    if weather_step not in (5,15,30,60) or clear_step not in (15,30,60):
        raise ValueError("Unzulässige Zeitauflösung")
    return {
        "clear_days":integer(value.get("clear_days",365),"Tage für Schönwetter",0,365),
        "weather_days":integer(value.get("weather_days",1),"Tage für Wetterprognose",0,6),
        "weather_model":weather_model,
        "weather_chain":normalize_chain(value.get("weather_chain", {})),
        "weather_benchmark":benchmark,
        "benchmark_yield_weight":integer(value.get("benchmark_yield_weight", DEFAULT_BENCHMARK_YIELD_WEIGHT),
                                          "Gewichtung der Ertragsgenauigkeit", 0, 100),
        "benchmark_event_tolerance_minutes":integer(
            value.get("benchmark_event_tolerance_minutes", DEFAULT_BENCHMARK_EVENT_TOLERANCE),
            "Zeitfenster für Spitzen und Einbrüche", 15, 180),
        "weather_step":weather_step,
        "clear_step":clear_step,
        "band_percentile":integer(value.get("band_percentile",10),"Unteres Perzentil",1,49),
    }


def name(value, label):
    value=text(value,label,limit=120).strip()
    if not value or value.lower() in {"time", "_field", "_measurement"}:
        raise ValueError(f"{label}: Reservierter oder leerer InfluxDB-Name")
    return value


def normalized_export(value, source, sources, canonical_db, *, target=None):
    if not isinstance(value,dict):
        raise ValueError("Ungültige Ausgabe-Einstellungen")
    custom = value.get("mode","standard")
    if custom not in ("standard","custom"):
        raise ValueError("Unbekanntes Ausgabeformat")
    if custom == "standard":
        return {"mode":"standard"}
    separate = value.get("separate") is True
    canonical = target or source
    destination = connection(value.get("influx") or {},use_env=False) if separate else canonical
    database = name(value.get("database",canonical_db),"Export-Datenbank")
    # Explicitly qualify the retention policy to keep custom writes separate
    # from internal data even when both use the same InfluxDB.
    retention = name(value.get("retention","pv_export"),"Aufbewahrungsregel")
    retention_days = integer(value.get("retention_days",365),"Aufbewahrung in Tagen",1,3650)
    scope = value.get("scope","all")
    watt, energy = value.get("power_unit","W"),value.get("energy_unit","kWh")
    if scope not in ("all","total","strings") or watt not in ("W","kW") or energy not in ("Wh","kWh"):
        raise ValueError("Ungültige Auswahl für Strings oder Einheiten")
    aliases = {key:name(value.get("tags",{}).get(key,key),"Tag "+key) for key in TAGS}
    if len(set(aliases.values())) != len(aliases) or set(aliases.values()) & {"time", "_field", "_measurement"}:
        raise ValueError("Tag-Namen der Ausgabe müssen eindeutig sein")
    selected = value.get("series",{})
    if not isinstance(selected,dict) or set(selected) - SERIES.keys() - LEGACY_FORECAST_SERIES.keys():
        raise ValueError("Unbekannte Messreihe in der Ausgabe")
    selected = {LEGACY_FORECAST_SERIES[key]:{"measurement":key, **entry} if isinstance(entry,dict) else entry
                for key, entry in selected.items() if key in LEGACY_FORECAST_SERIES} | {
                    key:entry for key, entry in selected.items() if key in SERIES}
    plans={}
    used={}
    for key, entry in selected.items():
        if not isinstance(entry,dict):
            raise ValueError("Ungültige Feldzuordnung")
        if entry.get("enabled") is False:
            continue
        _,_,*fields=SERIES[key]
        measurement=name(entry.get("measurement",key),"Messreihe")
        if measurement.startswith("#") or measurement == "pv_output_test":
            raise ValueError(f"{measurement}: reservierter Messreihenname")
        aliases_fields={field:name(entry.get("fields",{}).get(field,field),"Feld "+field) for field in fields}
        current=list(aliases_fields.values())
        extra_tags = EXTRA_TAGS.get(key, set())
        conflicting = extra_tags & set(aliases.values())
        if conflicting:
            raise ValueError(f"{measurement}: Tag-Alias kollidiert mit {', '.join(sorted(conflicting))}")
        if len(set(current)) != len(current) or set(current) & (set(aliases.values()) | extra_tags):
            raise ValueError(f"Felder und Tags in {measurement} müssen eindeutig heißen")
        seen=used.setdefault(measurement,set())
        if set(current)&seen:
            raise ValueError(f"Zwei Ausgaben würden dasselbe Feld in {measurement} beschreiben")
        seen.update(current)
        plans[key]={"enabled":True,"measurement":measurement,"fields":aliases_fields}
    if not plans:
        raise ValueError("Mindestens eine Datenreihe für die benutzerdefinierte Ausgabe auswählen")
    if same_influx(destination, canonical) and database == canonical_db and retention in ("laufzeit","autogen"):
        raise ValueError("Für die Ausgabe in derselben Datenbank eine eigene Aufbewahrungsregel wählen")
    if same_influx(destination, source) and database in {item.get("db") for item in sources}:
        raise ValueError("Für den Export eine andere Datenbank als die Messquelle wählen")
    return {"mode":custom,"separate":separate,"influx":destination,"database":database,"retention":retention,
            "retention_days":retention_days,"scope":scope,"power_unit":watt,"energy_unit":energy,
            "tags":aliases,"series":plans}


def metadata():
    return {key:{"label":info[0],"fields":info[2:]} for key,info in SERIES.items()}
