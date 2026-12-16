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


"""Container entrypoint with authenticated InfluxDB setup."""
from datetime import UTC, date, datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from audit_privacy import migrate_site_archives
from clear_reports import (FILENAME as CLEAR_REPORT_FILE, change_reports, locked_report_state, measured_preview,
                           read_report_state, report_projection, report_rows)
from debug_log import LOGGER as EVENTS, configure as configure_debug, credentials, private_identifiers, remember_credentials
from setup_access import SetupAccess, secret
from mqtt_output import check_connection as check_mqtt_connection, mqtt_identity, normalize_mqtt, retire_retained
from mqtt_templates import mqtt_template
from mqtt_topics import mqtt_topics
from settings import CONFIG, ROOT, available, canonical_influx, connection, default_timezone, history, load, normalize, numeric, same_influx
from output_config import forecast_options, metadata
from outputs import Point, export_preview, grafana_dashboard, grafana_package, provision, validate_existing_fields, write_points
from shade_settings import (clear_report_directory, correction_periods, correction_points, pending_training, profile_needs_training,
                            read_profile, shade_profile_path, site_directory, training_source_signatures)
from shade_schedule import read_training_schedule
from setup_weather import check_weather
from version import VERSION
from station_weather import coverage as station_coverage, nearby as nearby_stations
from weather_models import catalog
from settings import weather_api_key
from satellite_weather import catalog as satellite_catalog
from training_recommendation import check as recommend_training

PAGE = Path(__file__).with_name("setup.html")
LOCALE_SCRIPT = PAGE.with_name("setup_locale.js")
BRAND_DIR = PAGE.parent.parent / "docs" / "assets"
BRAND_IMAGES = {f"/assets/{name}": BRAND_DIR / name for name in (
    "wattmorgen-banner.png", "wattmorgen-icon.png",
)}
APP = Path(__file__).parent
ACCESS = None
PORT = int(os.environ.get("PV_SETUP_PORT", "8090"))
SAVE_LOCK = threading.RLock()
STOP = threading.Event()
state = {"message":"Einrichtung offen"}
active_worker = None
pending_save = None
DEBUG = None
clear_report_drafts = {}
CLEAR_PREVIEW_TTL = 30 * 60
CLEAR_PREVIEW_LIMIT = 8
CLEAR_PREVIEW_STALE = "Die Vorschau ist nicht mehr aktuell. Wähle den Tag erneut."


def destination(config, *, custom=True):
    export = config["export"]
    if custom and export["mode"]=="custom":
        return export["influx"],export["database"],export["retention"],export["retention_days"]
    return canonical_influx(config),config["output_db"],"laufzeit",90


def prepare_destination(config, *, custom=False):
    link,db,retention,days = destination(config,custom=custom)
    known = provision(link,db,retention,days,canonical=not custom or config["export"]["mode"]=="standard")
    if custom and config["export"]["mode"]=="custom":
        validate_existing_fields(config["export"])
    return known


def save_config(config, path=CONFIG, *, indent=2):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,encoding="utf-8",delete=False) as f:
        temporary=Path(f.name)
        json.dump(config,f,ensure_ascii=False,indent=indent)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


CONFIG_CORRUPT = "Gespeicherte Konfiguration ist beschädigt. Prüfe die Einstellungen und speichere sie erneut."
CONFIG_UNREADABLE = "Gespeicherte Konfiguration konnte nicht gelesen werden."


def read_configuration():
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except ValueError:
        raise ValueError(CONFIG_CORRUPT) from None
    if not isinstance(data, dict):
        raise ValueError(CONFIG_CORRUPT)
    return data


def configuration_error():
    try:
        read_configuration()
    except ValueError:
        return CONFIG_CORRUPT
    except OSError:
        return CONFIG_UNREADABLE
    return None


def stored():
    try:
        return read_configuration()
    except (OSError, ValueError):
        return {}


def preserve_damaged_configuration():
    backup = CONFIG.with_name(f"{CONFIG.name}.invalid-{uuid4().hex}")
    with tempfile.NamedTemporaryFile(mode="wb", dir=CONFIG.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        temporary.write_bytes(CONFIG.read_bytes())
        temporary.replace(backup)
    finally:
        temporary.unlink(missing_ok=True)
    EVENTS.warning("Beschädigte Konfiguration für die Wiederherstellung gesichert.", extra={"operation":"setup"})


def reusable_profile(config, previous=None):
    """Reuse unchanged learned strings when adding a roof or attaching its source."""
    target = shade_profile_path(site_directory(config), config)
    if target.is_file():
        return read_profile(target), False
    if previous is None:
        return {}, False
    keys = ("latitude", "longitude", "elevation_m", "timezone", "train_from", "use_training_weather",
            "training_station", "terrain_horizon")
    if any(previous.get(key) != config.get(key) for key in keys) or not same_influx(previous["influx"], config["influx"]):
        return {}, False
    registry = read_profile(shade_profile_path(site_directory(previous), previous))
    def measured(value):
        return {source["id"]:{key:field for key,field in source.items() if key != "name"}
                for source in value["strings"] if "db" in source}
    old, new = measured(previous), measured(config)
    if old == new and not profile_needs_training(registry, config):
        return registry, bool(registry)
    models = {scope:model for scope,model in registry.get("strings", {}).items()
              if scope in new and new[scope] == old.get(scope)}
    if not models:
        return {}, False
    return {**registry, "strings": models, "retrain_after_change": True,
            "eligible_end": {}, "candidate_end": {}}, True


def mqtt_retirements_path():
    return CONFIG.with_name(".mqtt-retirements.json")


def mqtt_retirements():
    path = mqtt_retirements_path()
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def queue_mqtt_retirement(previous, updated):
    old = previous["mqtt"] if previous is not None else {}
    if mqtt_identity(old) is None or mqtt_identity(old) == mqtt_identity(updated["mqtt"]):
        return
    jobs = mqtt_retirements()
    jobs = [job for job in jobs if mqtt_identity(job["mqtt"]) != mqtt_identity(old)]
    jobs.append({"mqtt":old,"scopes":["gesamt", *[row["id"] for row in previous["strings"]]]})
    save_config(jobs, mqtt_retirements_path())


def retry_mqtt_retirement():
    # Keep configuration changes and the decision about active topic ownership ordered.
    with SAVE_LOCK:
        jobs = mqtt_retirements()
        if not jobs:
            return
        active = mqtt_identity(load()["mqtt"])
        pending = []
        for job in jobs:
            old = mqtt_identity(job["mqtt"])
            if old == active:
                continue
            try:
                count = retire_retained(job["mqtt"], job["scopes"], values=not active or old[:2] != active[:2])
            except (OSError, ValueError, RuntimeError) as error:
                pending.append(job)
                EVENTS.warning("Alter MQTT-Ausgang bleibt zur Bereinigung vorgemerkt: %s", error,
                               extra={"operation":"mqtt/retire"})
            else:
                EVENTS.info("Alten MQTT-Ausgang bereinigt · %s Nachrichten", count, extra={"operation":"mqtt/retire"})
        if pending:
            save_config(pending, mqtt_retirements_path())
        else:
            mqtt_retirements_path().unlink(missing_ok=True)


def apply_configuration(config, *, retrain=False):
    global pending_save
    with SAVE_LOCK:
        damaged = False
        try:
            old = read_configuration()
        except ValueError:
            old = {}
            damaged = True
        try:
            previous = normalize(old) if CONFIG.is_file() and not damaged else None
        except (ValueError, TypeError, KeyError):
            previous = None
        for key in ("shade_overrides", "shade_periods"):
            config[key] = old.get(key, {})
        config = normalize(config)
        if previous == config:
            return {"changed": False}
        prepare_destination(config)
        if config["export"]["mode"]=="custom":
            prepare_destination(config,custom=True)
        retained, migrate = reusable_profile(config, previous)
        if retrain and retained:
            retained = {**retained, "retrain_after_change":True}
        if migrate or (retrain and retained):
            save_config(retained, shade_profile_path(site_directory(config), config), indent=None)
        needs_training = retrain or profile_needs_training(retained, config)
        if damaged:
            preserve_damaged_configuration()
        queue_mqtt_retirement(previous, config)
        save_config(config, CONFIG)
        if previous is None and any("db" in source for source in config["strings"]):
            remember_training_default()
        pending_save = config if needs_training else None
        return {"changed": True, "training": "queued" if needs_training else
                "reused" if any("db" in row for row in config["strings"]) else "calculated"}


def training_default_path():
    return CONFIG.with_name("training-default-offer-v11.json")


def remember_training_default():
    save_config({"acknowledged":True}, training_default_path())


def training_default_offer(config):
    sources = config.get("strings")
    station = config.get("training_station")
    uses_satellite = isinstance(station, dict) and station.get("provider") == "satellite"
    return (isinstance(sources, list)
            and any("db" in source for source in sources if isinstance(source, dict))
            and (not uses_satellite or config.get("use_training_weather") is False)
            and not training_default_path().is_file())


def resolve_training_default(action):
    if action not in ("apply", "dismiss"):
        raise ValueError("Unbekannte Aktion für die Trainingsempfehlung.")
    with SAVE_LOCK:
        config = load()
        result = {"changed":False}
        if training_default_offer(config):
            if action == "apply":
                station = config.get("training_station") or {}
                config = {**config, "use_training_weather":True,
                          "training_station":station if station.get("provider") == "satellite"
                          else {"provider":"satellite"}}
                result = apply_configuration(config, retrain=True)
            remember_training_default()
        return {**result, "training_default_offer":False,
                "training_station":config.get("training_station"),
                "use_training_weather":config.get("use_training_weather", True)}


def claim_benchmark_tip():
    with SAVE_LOCK:
        marker = CONFIG.with_name("weather-benchmark-tip.json")
        forecast = read_configuration().get("forecast", {})
        if marker.is_file() or forecast_options(forecast)["weather_benchmark"]:
            return {"show": False}
        save_config({"shown": True}, marker)
        return {"show": True}


def public_connection(link):
    return {"version":"1"} | {key:value for key,value in link.items() if key not in ("password","token")} | {
        "password_set":bool(link.get("password")), "token_set":bool(link.get("token"))}


def public_config():
    try:
        data=load()
    except (OSError,ValueError,TypeError):
        data=stored()
    data["training_default_offer"] = training_default_offer(data) if configuration_error() is None else False
    data.pop("shade_overrides",None)
    data.pop("shade_periods",None)
    data["kachelmann_key_set"] = bool(data.pop("kachelmann_key", ""))
    data["timezone"] = data.get("timezone") or default_timezone()
    data.setdefault("output_db",os.environ.get("PV_OUTPUT_DB","pv_prognose"))
    link=data.get("influx", {
        "url":os.getenv("INFLUX_URL",""),"version":os.getenv("INFLUX_VERSION","1"),
        "user":os.getenv("INFLUX_USER",""),"password":os.getenv("INFLUX_PASSWORD",""),
        "org":os.getenv("INFLUX_ORG",""),"token":os.getenv("INFLUX_TOKEN","")})
    data["influx"]=public_connection(link) if link else None
    if data.get("output_influx"):
        data["output_influx"]=public_connection(data["output_influx"])
    mqtt = data.setdefault("mqtt", {"enabled":False})
    mqtt["password_set"] = bool(mqtt.pop("password", ""))
    data["mqtt_topics"] = [
        {"label":group["label"], "live":group["live"],
         "topics":[{"id":topic["id"], "label":topic["label"]} for topic in group["topics"]]}
        for group in mqtt_topics()
    ]
    data["forecast"]=forecast_options(data.get("forecast",{}))
    data["satellite_catalog"] = satellite_catalog()
    export=data.setdefault("export",{"mode":"standard"})
    if "influx" in export:
        export["influx"]=public_connection(export["influx"])
    return data


def connection_data(incoming, previous):
    if not isinstance(incoming,dict):
        raise ValueError("Ungültige InfluxDB-Verbindung")
    values=dict(incoming)
    previous=previous or {}
    version=str(values.get("version","1"))
    if (version==str(previous.get("version","1"))
            and values.get("url","").rstrip("/")==previous.get("url")):
        association="org" if version=="2" else "user"
        credential="token" if version=="2" else "password"
        if values.get(association,"")==previous.get(association,"") and not values.get(credential):
            values[credential]=previous.get(credential,"")
    return values


def mqtt_data(incoming, previous):
    if not isinstance(incoming,dict):
        raise ValueError("Ungültige MQTT-Einstellungen")
    values = dict(incoming)
    for field in ("disabled_topics", "enabled_live_topics", "disabled_scopes"):
        if field in previous:
            values.setdefault(field, previous[field])
    if (str(values.get("url","")).rstrip("/") == previous.get("url")
            and values.get("user","") == previous.get("user","") and not values.get("password")):
        values["password"] = previous.get("password","")
    return values


def training_state():
    if pending_save is not None:
        return {"status":"queued","message":"Schattentraining eingeplant."}
    current = active_worker
    if current is None:
        return None
    directory, pid, started, profile, needs_training = current
    path = directory / "training-progress.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.pop("pid",None)==pid and path.stat().st_mtime >= started:
            return data
    except (OSError, ValueError):
        pass
    if needs_training:
        return {"status":"queued","message":"Schattentraining eingeplant."}
    if profile.is_file():
        return {"status":"ready","message":"Schattenprofil geladen"}
    if state.get("calculated"):
        return {"status":"ready","message":"Berechnetes Startprofil aktiv"}
    return None


def clear_report_context(config=None):
    config = load() if config is None else config
    sources = {spec["id"]:spec for spec in config["strings"] if "db" in spec}
    if not sources:
        raise ValueError("Für das Training zuerst mindestens eine PV-Messreihe zuordnen.")
    directory = clear_report_directory(config)
    previous = read_report_state(directory)
    profile = read_profile(shade_profile_path(site_directory(config), config))
    basis = (directory, previous.get("id"), profile.get("published"), training_source_signatures(config))
    return config, sources, directory, previous, profile, basis


def current_clear_draft(identifier, basis):
    draft = clear_report_drafts.get(identifier) if isinstance(identifier, str) else None
    if draft is None or draft["basis"] != basis or time.monotonic() - draft["created"] >= CLEAR_PREVIEW_TTL:
        raise ValueError(CLEAR_PREVIEW_STALE)
    return draft


def clear_report_preview(body, *, create):
    with SAVE_LOCK:
        if create and "cancel" in body:
            if isinstance(body["cancel"], str):
                clear_report_drafts.pop(body["cancel"], None)
            return {"status":"cancelled"}
        config, sources, _, previous, profile, basis = clear_report_context()
        scope = body.get("scope") or next(iter(sources))
        if scope not in sources:
            raise ValueError("Bitte einen gespeicherten PV-String auswählen.")
        if create:
            revised = change_reports(previous, {"day":body.get("day"), "confirmed":True}, config, datetime.now(UTC))
            day = next((day for day, stop in revised.get("reports", {}).items()
                        if previous.get("reports", {}).get(day) != stop), None)
            if day is None:
                raise ValueError("Diese Meldung ist schon gespeichert.")
            started = time.monotonic()
            for key, entry in tuple(clear_report_drafts.items()):
                if started - entry["created"] >= CLEAR_PREVIEW_TTL:
                    del clear_report_drafts[key]
            if len(clear_report_drafts) >= CLEAR_PREVIEW_LIMIT:
                del clear_report_drafts[next(iter(clear_report_drafts))]
            draft = {"basis":basis, "created":started, "day":day, "id":revised["id"],
                     "through":revised["reports"][day], "revision":revised, "curves":{}}
            clear_report_drafts[draft["id"]] = draft
        else:
            draft = current_clear_draft(body.get("id"), basis)
        projection = draft["curves"].get(scope)
    if projection is None:
        try:
            projection = report_projection(config, sources[scope], profile, date.fromisoformat(draft["day"]),
                                           draft["through"])
        except (OSError, ValueError, TypeError, KeyError) as error:
            logging.warning("PV-Messwerte für Schönwettervorschau nicht verfügbar · %s", error)
            raise ValueError("Die PV-Messwerte für die Vorschau konnten nicht geladen werden.") from None
        with SAVE_LOCK:
            current_clear_draft(draft["id"], basis)["curves"][scope] = projection
    return {"id":draft["id"], "day":draft["day"], "through":draft["through"], "scope":scope, "status":"ready",
            "scopes":[{"id":spec["id"], "name":spec["name"]} for spec in sources.values()],
            "can_confirm":projection["quarters"] > 0, **projection}


def forecast_status():
    current = active_worker
    if current is None:
        return {"ready":False, "last_forecast":None}
    directory, pid, started, _, _ = current
    try:
        heartbeat = json.loads((directory / "forecast-status.json").read_text(encoding="utf-8"))
        fresh = heartbeat.get("pid") == pid and started <= heartbeat["heartbeat"] <= time.time()
        fresh = fresh and time.time() - heartbeat["heartbeat"] <= 300
        published = heartbeat.get("last_forecast") if fresh else None
        weather_through = heartbeat.get("weather_through")
        has_output = published is not None and weather_through is not None and weather_through > time.time()
        return {"ready":bool(fresh and has_output), "last_forecast":published}
    except (OSError, ValueError, TypeError, KeyError):
        return {"ready":False, "last_forecast":None}


def worker():
    global active_worker, pending_save
    previous=None
    process=None
    last_start=0
    last_prune=0
    last_mqtt_retirement=0
    retirement=None
    try:
        while not STOP.wait(1):
            if DEBUG is not None and time.monotonic() - last_prune >= 3600:
                try:
                    DEBUG.prune()
                except (OSError, sqlite3.Error):
                    logging.exception("Debug-Protokoll konnte nicht aufgeräumt werden")
                last_prune = time.monotonic()
            try:
                config=load()
            except (OSError,ValueError,TypeError):
                state["message"]="Einrichtung offen"
                continue
            if process is not None and process.poll() is not None:
                EVENTS.warning("Prognosedienst beendet · Exitcode %s · Neustart folgt", process.returncode,
                               extra={"operation":"service"})
                process = None
                active_worker = None
                state.update(message="Prognosedienst wird neu gestartet", can_train=False)
            if (config == previous and (retirement is None or not retirement.is_alive())
                    and time.monotonic() - last_mqtt_retirement >= 30):
                retirement = threading.Thread(target=retry_mqtt_retirement,daemon=True)
                retirement.start()
                last_mqtt_retirement = time.monotonic()
            if config==previous and process is not None and process.poll() is None:
                continue
            if config==previous and time.monotonic()-last_start<30:
                continue
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            last_start=time.monotonic()
            previous=config
            try:
                data = site_directory(config)
                legacy_directory = site_directory(config, include_geometry=True)
                if not data.exists() and legacy_directory.is_dir():
                    legacy_directory.rename(data)
                data.mkdir(parents=True, exist_ok=True)
                prepare_destination(config)
                profile = shade_profile_path(data, config)
                needs_training = profile_needs_training(read_profile(profile), config)
                started=time.time()
                process=subprocess.Popen([sys.executable,"-u",str(APP/"service.py")],
                    env={**os.environ,"PV_CONFIG":str(CONFIG),"PV_STATE":str(data)})
                active_worker = (data, process.pid, started, profile, needs_training)
                EVENTS.info("Prognosedienst gestartet (PID %s)", process.pid, extra={"operation":"service"})
                with SAVE_LOCK:
                    if pending_save == config:
                        pending_save = None
                state.update(message="Prognosedienst läuft",
                             can_train=any("db" in source for source in config["strings"]),
                             calculated=all("geometry" in source for source in config["strings"]))
            except (OSError,ValueError) as error:
                process=None
                active_worker=None
                state.update(message="Prognosedienst wartet auf InfluxDB: "+str(error), can_train=False)
                EVENTS.warning("%s · erneuter Versuch nach 30 s", state["message"], extra={"operation":"service"})
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


class Setup(BaseHTTPRequestHandler):
    def send(self, code, payload, kind="application/json; charset=utf-8", *, challenge=False, attachment=None):
        route = urlsplit(self.path).path
        if self.command == "POST" or code >= 400:
            detail = payload.get("error", "") if isinstance(payload, dict) else ""
            operation = route if code != 404 and route.startswith("/api/") else "web"
            severity = logging.ERROR if code >= 500 else logging.WARNING if code >= 400 else logging.INFO
            EVENTS.log(severity, "HTTP %s%s", code, f" · {detail}" if detail else "", extra={"operation":operation})
            if code < 400 and isinstance(payload, dict):
                warnings = list(payload.get("warnings", []))
                warnings.extend(f"{row.get('model')}: {row['status']}" for row in payload.get("models", ())
                                if row.get("status") not in (None, "available"))
                warnings.extend(f"{row.get('name')}: {row['error']}" for row in payload.get("sources", ())
                                if isinstance(row, dict) and row.get("error"))
                if isinstance(payload.get("station"), dict) and payload["station"].get("error"):
                    warnings.append(payload["station"]["error"])
                for warning in warnings:
                    EVENTS.warning("%s", warning, extra={"operation":operation})
        if not isinstance(payload,bytes):
            payload=json.dumps(payload,ensure_ascii=False).encode()
        self.send_response(code)
        if challenge:
            self.send_header("WWW-Authenticate",'Basic realm="PV-Prognose", charset="UTF-8"')
        self.send_header("Content-Type",kind)
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.send_header("Content-Length",str(len(payload)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; frame-ancestors "+ACCESS.frame_ancestors+"; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def authorized(self):
        if ACCESS.basic_allowed(self.headers.get("Authorization", "")):
            return True
        self.send(401, {"error": "Bitte anmelden"}, challenge=True)
        return False

    def do_GET(self):
        if self.path == "/healthz" and self.client_address[0] in ("127.0.0.1", "::1"):
            configured = CONFIG.is_file()
            ready = forecast_status()["ready"]
            self.send(200 if not configured or ready else 503, {"ready":ready,"configured":configured})
            return
        if not self.authorized():
            return
        if self.path=="/":
            page = (
                PAGE.read_bytes()
                .replace(b"{{APP_VERSION}}", escape(VERSION).encode("utf-8"))
                .replace(b"/* SETUP_LOCALE_SCRIPT */", LOCALE_SCRIPT.read_bytes())
            )
            self.send(200, page, "text/html; charset=utf-8")
        elif self.path in BRAND_IMAGES:
            self.send(200, BRAND_IMAGES[self.path].read_bytes(), "image/png")
        elif self.path=="/api/config":
            self.send(200,public_config())
        elif urlsplit(self.path).path == "/api/weather-benchmark-ranking":
            self.weather_benchmark_ranking()
        elif urlsplit(self.path).path == "/api/forecast-preview":
            self.forecast_chart()
        elif self.path=="/api/mqtt-topics":
            self.send(200,mqtt_topics())
        elif self.path=="/api/schema":
            self.send(200,metadata())
        elif self.path=="/api/weather-models":
            self.send(200, {**catalog(), "configured": CONFIG.is_file() and configuration_error() is None})
        elif urlsplit(self.path).path in ("/api/debug-log", "/api/debug-log/download"):
            try:
                self.debug_get()
            except (OSError, sqlite3.Error):
                self.send(503, {"error":"Debug-Protokoll nicht verfügbar."})
        elif self.path=="/api/status":
            current = active_worker
            queued = bool(current and pending_training(current[0]))
            schedule = read_training_schedule(current[0] / "training-schedule.json") if current else {}
            try:
                confirmation = read_report_state(clear_report_directory(load())) if current else {}
            except (OSError, ValueError, TypeError, KeyError):
                confirmation = {}
            revision = confirmation.get("id")
            counts = schedule.get("report_counts", {}) if schedule.get("started_report") == revision else {}
            deferred = bool(revision and revision == schedule.get("deferred_report"))
            reports = [{**row, "quarters": counts.get(row["day"]), "deferred": deferred}
                       for row in report_rows(confirmation.get("reports", {}))]
            current_state = dict(state)
            if error := configuration_error():
                current_state.update(message=error, can_train=False)
            self.send(200,{**current_state,"version":VERSION,"training":training_state(),"retraining":queued,
                           "forecast":forecast_status(),"queue":schedule.get("queue", []),
                           "clear_reports":reports,
                           "clear_reports_pending":bool(revision and not deferred and revision != schedule.get("completed_report"))})
        else:
            self.send(404,{"error":"Unbekannte Seite"})

    def weather_benchmark_ranking(self):
        from benchmark_ranking import ARCHIVE, ranking_snapshot
        from output_config import BENCHMARK_RANK_FIELDS

        sort = parse_qs(urlsplit(self.path).query).get("ranking", ["overall"])[0]
        if sort not in BENCHMARK_RANK_FIELDS:
            self.send(400, {"error":"Unbekannte Sortierung der Rangliste."})
            return

        try:
            config = load()
        except (OSError, ValueError, TypeError, KeyError):
            self.send(409, {"code":"setup_invalid", "error":"Prüfe die gespeicherten Einstellungen und speichere sie erneut."})
            return
        try:
            result = ranking_snapshot(site_directory(config) / ARCHIVE, config, sort=sort)
        except (OSError, sqlite3.Error):
            EVENTS.warning("Rangliste konnte nicht gelesen werden.", extra={"operation":"weather_benchmark"})
            self.send(503, {"code":"ranking_unavailable", "error":"Die Rangliste ist vorübergehend nicht verfügbar."})
        else:
            self.send(200, result)

    def forecast_chart(self):
        from forecast_preview import ForecastPreviewUnavailable, forecast_preview
        try:
            config = load()
        except (OSError, ValueError, TypeError, KeyError):
            if CONFIG.is_file():
                self.send(409, {"code":"setup_invalid",
                                "error":"Prüfe die gespeicherten Einstellungen und speichere sie erneut."})
            else:
                self.send(409, {"code":"setup_required",
                                "error":"Speichere zuerst den Standort, mindestens eine Dachfläche und das InfluxDB-Ausgabeziel."})
            return
        parameters = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        scope = parameters.get("scope", ["gesamt"])[0]
        day = parameters.get("day", ["0"])[0]
        try:
            result = forecast_preview(config, scope, day)
        except ForecastPreviewUnavailable:
            self.send(503, {"code":"output_unavailable",
                            "error":"Die Prognosen konnten nicht aus der InfluxDB-Ausgabe gelesen werden. Prüfe die Verbindung unter InfluxDB."})
        except ValueError:
            self.send(400, {"code":"invalid_selection", "error":"Wähle eine gespeicherte Dachfläche und einen verfügbaren Tag."})
        else:
            self.send(200, result)

    def debug_get(self):
        if DEBUG is None:
            self.send(503, {"error":"Debug-Protokoll nicht verfügbar."})
            return
        target = urlsplit(self.path)
        parameters = parse_qs(target.query)
        if target.path == "/api/debug-log":
            before = parameters.get("before", [None])[0]
            if before is not None and (not before.isascii() or not before.isdecimal() or len(before) > 18):
                self.send(400, {"error":"Ungültige Protokollposition."})
                return
            level = parameters.get("level", [None])[0]
            try:
                result = DEBUG.read(int(before) if before else None, level)
            except ValueError as error:
                self.send(400, {"error":str(error)})
            else:
                self.send(200, result)
            return
        anonymous = parameters.get("anonymous") == ["1"]
        identifiers = private_identifiers(stored()) if anonymous else ()
        filename = "wattmorgen-debug-anonymous.jsonl" if anonymous else "wattmorgen-debug.jsonl"
        self.send_response(200)
        self.send_header("Content-Type","application/x-ndjson; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        try:
            for chunk in DEBUG.export(anonymous, identifiers):
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            EVENTS.warning("Download unterbrochen", extra={"operation":"debug"})
        else:
            EVENTS.info("Debug-Protokoll exportiert (%s)", "anonymisiert" if anonymous else "original",
                        extra={"operation":"debug"})

    def shade(self, body, save):
        from manual_shade import keep_observation_dates, keep_period_dates
        from shade_profile import preview
        with SAVE_LOCK:
            config = load()
            scope = body.get("scope")
            source = next((spec for spec in config["strings"] if spec["id"] == scope), None)
            if source is None:
                raise ValueError("Bitte einen gespeicherten PV-String auswählen.")
            day = date.fromisoformat(body.get("date", ""))
            month_day = day.strftime("%m-%d")
            overrides = config["shade_overrides"]
            saved = overrides.get(scope, {}).get(month_day, [])
            points = (keep_observation_dates(correction_points(body["points"]), saved, day)
                      if "points" in body else saved)
            all_periods = config["shade_periods"]
            saved_periods = all_periods.get(scope, [])
            periods = (keep_period_dates(correction_periods(body["periods"]), saved_periods, day.year)
                       if "periods" in body else saved_periods)
            directory = site_directory(config)
            profile_path = shade_profile_path(directory, config)
            profile = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.is_file() else {}
            curve = preview(profile, config, scope, day, points, periods)
            if save and (points != saved or periods != saved_periods):
                if points:
                    overrides.setdefault(scope, {})[month_day] = points
                elif scope in overrides:
                    overrides[scope].pop(month_day, None)
                    if not overrides[scope]:
                        del overrides[scope]
                if periods:
                    all_periods[scope] = periods
                else:
                    all_periods.pop(scope, None)
                save_config(config, CONFIG)
            observed_through = None
            if not save and body.get("observed") is True:
                observed_through = read_report_state(clear_report_directory(config)).get("reports", {}).get(day.isoformat())
        response = {"points": points, "periods": periods, "curve": curve}
        if observed_through:
            try:
                measured = measured_preview(config, source, day, observed_through)
            except (OSError, ValueError, TypeError, KeyError) as error:
                EVENTS.warning("PV-Messwerte zur Schönwettermeldung fehlen · %s", error,
                               extra={"operation":"clear_report_preview"})
                response["measurement_status"] = "unavailable"
            else:
                response.update(measured=measured, observed_through=observed_through,
                                measurement_status="available" if any(value is not None for value in measured) else "missing")
        elif not save and body.get("observed") is True:
            response["measurement_status"] = "missing"
        self.send(200, response)

    def do_POST(self):
        if not self.authorized():
            return
        origin=self.headers.get("Origin")
        if (self.headers.get("Sec-Fetch-Site")=="cross-site" or
                (origin and urlsplit(origin).netloc!=self.headers.get("Host"))):
            self.send(403,{"error":"Anfrage muss von der Einrichtungsseite stammen"})
            return
        try:
            if self.headers.get_content_type()!="application/json":
                raise ValueError("JSON-Anfrage erwartet")
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=65536:
                raise ValueError("Ungültige Anfragegröße")
            body=json.loads(self.rfile.read(length))
            if not isinstance(body,dict):
                raise ValueError("JSON-Objekt erwartet")
            remember_credentials(body)
            if self.path == "/api/debug-log":
                if DEBUG is None:
                    self.send(503, {"error":"Debug-Protokoll nicht verfügbar."})
                else:
                    self.send(200, DEBUG.update(body.get("enabled"),body.get("retention_days")))
                return
            if self.path == "/api/grafana-package":
                language = body.get("language", "en")
                if language not in ("de", "en"):
                    raise ValueError("Unbekannte Sprache")
                config = load()
                link, database, _, _ = destination(config)
                archive = grafana_package(config, link, database, language)
                self.send(200, archive, "application/zip", attachment="wattmorgen-grafana.zip")
                return
            if self.path == "/api/mqtt-template":
                platform = body.get("platform")
                broker = mqtt_data({"url":body.get("broker", ""), "user":body.get("broker_user", ""),
                                    "password":body.get("broker_password", "")}, stored().get("mqtt", {}))
                try:
                    archive = mqtt_template(platform, body.get("language"), body.get("prefix"), body.get("scopes", body.get("scope")),
                                            broker=broker["url"], broker_user=broker["user"], broker_password=broker["password"],
                                            timezone=body.get("timezone", "Europe/Berlin"),
                                            weather_days=body.get("weather_days", 6),
                                            clear_days=body.get("clear_days", 365),
                                            discovery_prefix=body.get("discovery_prefix", ""),
                                            disabled_topics=body.get("disabled_topics"),
                                            enabled_live_topics=body.get("enabled_live_topics", []),
                                            disabled_scopes=body.get("disabled_scopes", []))
                except (OSError, RuntimeError):
                    logging.exception("Could not assemble the Wattmorgen MQTT template")
                    self.send(500, {"error":"Smart-Home-Vorlage gerade nicht verfügbar."})
                    return
                self.send(200, archive, "application/zip", attachment=f"wattmorgen-{platform}.zip")
                return
            if self.path == "/api/weather-check":
                key = weather_api_key(body.get("kachelmann_key", stored().get("kachelmann_key", "")))
                self.send(200, check_weather(body.get("grid"), body.get("model"), suggest=True,
                                             chain=body.get("chain"), api_key=key, include_paid=body.get("benchmark") is True))
                return
            if self.path == "/api/stations":
                latitude = numeric(body.get("latitude"), "Breitengrad", -90, 90)
                longitude = numeric(body.get("longitude"), "Längengrad", -180, 180)
                elevation = numeric(body.get("elevation_m"), "Höhe", -430, 9000)
                self.send(200, {"stations": nearby_stations(latitude, longitude, elevation, body.get("train_from"),
                                                           body.get("timezone") or "UTC")})
                return
            if self.path == "/api/terrain-horizon":
                from terrain_horizon import fetch_horizon
                latitude = numeric(body.get("latitude"), "Breitengrad", -90, 90)
                longitude = numeric(body.get("longitude"), "Längengrad", -180, 180)
                try:
                    horizon = fetch_horizon(latitude, longitude)
                except (OSError, ValueError) as error:
                    EVENTS.warning("PVGIS-Geländehorizont nicht verfügbar · %s", error,
                                   extra={"operation":"terrain"})
                    self.send(503, {"error":"PVGIS-Geländehorizont derzeit nicht verfügbar."})
                    return
                EVENTS.info("PVGIS-Geländehorizont geladen · %s Richtungen", len(horizon["points"]),
                            extra={"operation":"terrain"})
                self.send(200, {"terrain_horizon": horizon})
                return
            if self.path == "/api/weather-benchmark-tip":
                self.send(200, claim_benchmark_tip())
                return
            if self.path == "/api/training-default-recommendation":
                self.send(200, resolve_training_default(body.get("action")))
                return
            if self.path in ("/api/clear-report-preview", "/api/clear-report-curve"):
                self.send(200, clear_report_preview(body, create=self.path == "/api/clear-report-preview"))
                return
            if self.path == "/api/clear-report":
                try:
                    with SAVE_LOCK:
                        config = load()
                        with locked_report_state(clear_report_directory(config)):
                            _, _, directory, previous, _, basis = clear_report_context(config)
                            if "remove" in body:
                                revised = change_reports(previous, body, config, datetime.now(UTC))
                            else:
                                if body.get("confirmed") is not True:
                                    raise ValueError("Bestätige die Wetterbedingungen für den gewählten Tag.")
                                draft = current_clear_draft(body.get("id"), basis)
                                scope = body.get("scope")
                                if not isinstance(scope, str) or not draft["curves"].get(scope, {}).get("quarters"):
                                    raise ValueError("Für die Bestätigung braucht die Vorschau geeignete PV-Messwerte.")
                                revised = {**draft["revision"], "updated":datetime.now(UTC).isoformat()}
                            changed = revised != previous
                            if changed:
                                save_config(revised, directory / CLEAR_REPORT_FILE)
                                if "remove" not in body:
                                    clear_report_drafts.pop(draft["id"], None)
                except OSError:
                    logging.exception("Schönwettermeldung konnte nicht gespeichert werden")
                    self.send(503, {"error":"Schönwettermeldung konnte nicht gespeichert werden."})
                    return
                if changed:
                    EVENTS.info("Schönwettermeldung %s", "zurückgenommen" if "remove" in body else "gespeichert",
                                extra={"operation":"clear_report"})
                self.send(202 if changed else 200, {"status":"queued" if changed else "unchanged",
                                                    "clear_reports":report_rows(revised.get("reports", {}))})
                return
            if self.path=="/api/retrain-shade":
                with SAVE_LOCK:
                    config = load()
                    if not any("db" in source for source in config["strings"]):
                        raise ValueError("Für das Training zuerst mindestens eine PV-Messreihe zuordnen.")
                    directory = site_directory(config)
                    if not pending_training(directory):
                        save_config({"id":uuid4().hex}, directory / "training-request.json")
                self.send(202,{"retraining":True})
                return
            if self.path in ("/api/shade-preview", "/api/shade"):
                self.shade(body, save=self.path=="/api/shade")
                return
            saved=stored()
            if self.path == "/api/mqtt-test":
                configured_mqtt = normalize_mqtt(mqtt_data({**body,"enabled":True}, saved.get("mqtt",{})))
                check_mqtt_connection(configured_mqtt)
                self.send(200, {"connected":True})
                return
            body.setdefault("kachelmann_key", saved.get("kachelmann_key", ""))
            if "mqtt" in body:
                body["mqtt"] = mqtt_data(body["mqtt"], saved.get("mqtt",{}))
            incoming = body.get("influx", {})
            body["influx"] = connection_data(incoming, saved.get("influx")) if incoming is not None else None
            if body.get("output_influx"):
                body["output_influx"]=connection_data(body["output_influx"],saved.get("output_influx"))
            export=body.get("export",{})
            if not isinstance(export,dict):
                raise ValueError("Ungültige Ausgabe-Einstellungen")
            if export.get("separate") is True:
                export["influx"]=connection_data(export.get("influx",{}),saved.get("export",{}).get("influx",{}))
            if self.path=="/api/options":
                choice=body.get("destination")
                if choice is True and export.get("separate") is True:
                    link=connection(export.get("influx",{}),use_env=False)
                elif choice and body.get("output_influx"):
                    link=connection(body["output_influx"],use_env=False)
                else:
                    link=connection(body["influx"] or {})
                choices=available(link,body.get("list"),**body.get("selection",{}))
                self.send(200,{"choices":choices})
                return
            if self.path not in ("/api/check","/api/config","/api/output-test","/api/preview","/api/station-check",
                                 "/api/training-recommendation"):
                self.send(404,{"error":"Unbekannte Aktion"})
                return
            new_setup = self.path == "/api/config" and not CONFIG.is_file()
            if self.path == "/api/config" and "terrain_horizon" not in body and saved.get("terrain_horizon"):
                # Older clients omit the field. Keep a saved horizon only at the same site.
                latitude = numeric(body.get("latitude", saved.get("latitude")), "Breitengrad", -90, 90)
                longitude = numeric(body.get("longitude", saved.get("longitude")), "Längengrad", -180, 180)
                if (latitude, longitude) == (saved.get("latitude"), saved.get("longitude")):
                    body["terrain_horizon"] = saved["terrain_horizon"]
            config = normalize(body, default_training_satellite=new_setup)
            if self.path=="/api/training-recommendation":
                self.send(200,recommend_training(config))
                return
            if self.path=="/api/preview":
                language = body.get("language", "en")
                if language not in ("de", "en"):
                    raise ValueError("Unbekannte Sprache")
                dashboard,queries=grafana_dashboard(config, language=language)
                self.send(200,{"dashboard":dashboard,"queries":queries,"lines":export_preview(config)})
                return
            if self.path=="/api/output-test":
                targets = []
                for custom in ([False, True] if config["export"]["mode"] == "custom" else [False]):
                    link,db,retention,_ = destination(config,custom=custom)
                    result = {"database":db,"retention":retention,"custom":custom}
                    try:
                        known = prepare_destination(config,custom=custom)
                        write_points(link,db,retention,[Point("pv_output_test",{},{"ok":1},int(time.time()))],timeout=8)
                        result["existing_duration"] = known.get("duration") if known else None
                    except (OSError, ValueError, RuntimeError) as error:
                        result["error"] = str(error)
                        EVENTS.warning("Schreibtest %s fehlgeschlagen: %s", "Zusatzexport" if custom else "Standardausgabe",
                                       error, extra={"operation":"/api/output-test"})
                    targets.append(result)
                self.send(200, {**targets[0], "targets":targets})
                return
            grid = config["forecast_weather_grid"]
            forecast = config["forecast"]
            model, chain = forecast["weather_model"], forecast["weather_chain"]
            key = config["kachelmann_key"]
            old = forecast_options(saved.get("forecast", {}))
            if self.path == "/api/config" and (
                    grid != saved.get("forecast_weather_grid") or model != old["weather_model"]
                    or chain != old["weather_chain"] or key != saved.get("kachelmann_key", "")):
                extra = {"include_paid": True} if forecast["weather_benchmark"] and key else {}
                report = check_weather(grid, model, chain=chain, api_key=key, **extra)
                if any(row["model"] == "kachelmann" and row["status"] in ("credentials", "location")
                        for row in report.get("models", ())):
                    raise ValueError("Kachelmannwetter: API-Schlüssel, Standort oder Abonnement prüfen.")
                if not report["primary"] and not report["uncertain"]:
                    raise ValueError("Die gewählten Wettermodelle liefern an diesem Punkt keine vollständigen PV-Wetterdaten.")
            checks = []
            for source in config["strings"]:
                if "db" not in source:
                    checks.append({"name": source["name"], "from": None, "to": None, "mode": "calculated"})
                    continue
                try:
                    found = history(config, source)
                except (OSError, ValueError) as error:
                    found = {"name": source["name"], "from": None, "to": None, "days": 0, "error": str(error)}
                found["mode"] = "learning"
                checks.append(found)
            try:
                station = config.get("training_station") or {}
                check_on_save = (station.get("provider") != "satellite"
                                 and config.get("training_station") != saved.get("training_station"))
                station_report = (station_coverage(config, checks) if self.path != "/api/config"
                                  or check_on_save else None)
            except (OSError, ValueError) as error:
                station_report = {"available": False, "error": str(error), "fields": {}, "days": 0}
            saved_action = apply_configuration(config) if self.path=="/api/config" else {}
            self.send(200,{"sources":checks, "station":station_report, **saved_action})
        except sqlite3.Error:
            logging.exception("Datenbankoperation der WebUI fehlgeschlagen")
            self.send(503, {"error":"Die Einstellungen konnten nicht verarbeitet werden."})
        except (OSError,ValueError,TypeError) as error:
            self.send(400,{"error":str(error)})

if __name__=="__main__":
    try:
        ACCESS = SetupAccess()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
    ROOT.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        current = stored()
        DEBUG = configure_debug(ROOT / "debug-log.sqlite3", [*credentials(current), secret("PV_SETUP_PASSWORD")],
                                identifiers=private_identifiers(current))
    except (OSError, sqlite3.Error):
        logging.exception("Debug-Protokoll konnte nicht geöffnet werden")
    EVENTS.info("Wattmorgen %s gestartet", VERSION, extra={"operation":"setup"})
    print(
        f"\n{'=' * 68}\n"
        f"Wattmorgen {VERSION}\n"
        "Support the project via PayPal\n"
        "https://www.paypal.com/donate/?hosted_button_id=CZLBELZ8NE9L4\n"
        f"{'=' * 68}\n",
        flush=True,
    )
    if error := configuration_error():
        EVENTS.error("%s", error, extra={"operation":"setup"})

    def start_worker():
        migrate_site_archives(ROOT)
        worker()

    backend=threading.Thread(target=start_worker,daemon=True)
    backend.start()
    server=ThreadingHTTPServer(("0.0.0.0",PORT),Setup)
    def shutdown(*_):
        STOP.set()
        threading.Thread(target=server.shutdown,daemon=True).start()
    signal.signal(signal.SIGTERM,shutdown)
    signal.signal(signal.SIGINT,shutdown)
    server.serve_forever()
    backend.join(timeout=27)
