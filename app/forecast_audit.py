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

"""Immutable input and output snapshots for verifying the PV forecast."""
from contextlib import contextmanager
import gzip
import hashlib
import json
import sqlite3

import pandas as pd

from audit_privacy import ARCHIVE_NAME, checkpoint_plant, encoded, migrate_checkpoints
from climate_reference import monthly_reference
from data_sources import APP, CFG, STATE, STRINGS, TZ, actual, frame, get_json, time_filter

ARCHIVE = STATE / ARCHIVE_NAME
RETENTION_DAYS = 90
SATELLITE_RADIATION_API = "https://satellite-api.open-meteo.com/v1/archive"
SATELLITE_RADIATION_MODEL = "dwd_sis_europe_africa_v4"
STATION_API = "https://api.brightsky.dev/current_weather"


def seconds(stamp):
    return int(stamp.timestamp())


def now_utc():
    return pd.Timestamp.now(tz="UTC")


@contextmanager
def connection():
    conn = sqlite3.connect(ARCHIVE, timeout=15)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def initialize():
    with connection() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS snapshots (
                kind TEXT NOT NULL,
                key TEXT NOT NULL,
                recorded_at INTEGER NOT NULL,
                valid_from INTEGER,
                valid_to INTEGER,
                status TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                payload BLOB NOT NULL,
                PRIMARY KEY (kind, key)
            );
            CREATE INDEX IF NOT EXISTS snapshots_time ON snapshots(kind, recorded_at);
            CREATE INDEX IF NOT EXISTS snapshots_valid ON snapshots(kind, valid_to);
            CREATE TABLE IF NOT EXISTS audit_status (
                source TEXT PRIMARY KEY,
                last_attempt INTEGER NOT NULL,
                last_success INTEGER,
                status TEXT NOT NULL,
                detail TEXT
            );
        """)
    migrate_checkpoints(ARCHIVE)


def archive(kind, key, stamp, document, start=None, end=None, status="ok"):
    raw = encoded(document)
    digest = hashlib.sha256(raw).hexdigest()
    recorded = seconds(stamp)
    with connection() as conn:
        conn.execute("""
            INSERT OR IGNORE INTO snapshots
                (kind,key,recorded_at,valid_from,valid_to,status,sha256,payload)
            VALUES (?,?,?,?,?,?,?,?)
        """, (kind, key, recorded, seconds(start) if start is not None else None,
              seconds(end) if end is not None else None, status, digest,
              gzip.compress(raw, compresslevel=3, mtime=0)))
        conn.execute("""
            INSERT INTO audit_status (source,last_attempt,last_success,status,detail)
            VALUES (?,?,?,?,NULL)
            ON CONFLICT(source) DO UPDATE SET last_attempt=excluded.last_attempt,
                last_success=COALESCE(excluded.last_success,audit_status.last_success),
                status=excluded.status,detail=NULL
        """, (kind, recorded, recorded if status == "ok" else None, status))
    return key


def problem(source, error, stamp=None):
    with connection() as conn:
        conn.execute("""
            INSERT INTO audit_status (source,last_attempt,last_success,status,detail)
            VALUES (?,?,NULL,'error',?)
            ON CONFLICT(source) DO UPDATE SET last_attempt=excluded.last_attempt,
                status=excluded.status,detail=excluded.detail
        """, (source, seconds(stamp if stamp is not None else now_utc()),
              f"{type(error).__name__}: {error}"[:350]))


def data_table(data):
    return json.loads(data.to_json(orient="split", date_format="iso", date_unit="ms", double_precision=10))


def model_checkpoint(shade, stamp):
    files = ("settings.py", "data_sources.py", "pv_model.py",
             "service.py", "forecast_band.py", "outputs.py", "output_config.py", "shade_profile.py", "start_profile.py", "shade_settings.py", "station_weather.py", "satellite_weather.py", "beam_shade.py", "solar_training_windows.py", "training_quality.py", "terrain_horizon.py", "forecast_audit.py", "requirements.lock")
    files += ("ruc_ensemble.py", "weather_schedule.py", "audit_privacy.py", "climate_reference.py",
              "clear_reports.py", "clear_report_projection.py", "manual_shade.py", *(path.relative_to(APP).as_posix()
               for path in sorted((APP / "weather_models").glob("*.py"))))
    document = {"plant": checkpoint_plant(CFG), "shadow_profile": shade,
                "climate_reference": monthly_reference(CFG),
                "implementation": {file: (APP / file).read_text(encoding="utf-8") for file in files}}
    key = hashlib.sha256(encoded(document)).hexdigest()
    with connection() as conn:
        if conn.execute("SELECT 1 FROM snapshots WHERE kind='model' AND key=?", (key,)).fetchone():
            return key
    return archive("model", key, stamp, document)


def archive_weather(raw, baseline, profile_id, issued, *, kind="dwd"):
    payload = {"model_checkpoint": profile_id, "input": raw, "weather_pv_w": data_table(baseline)}
    return archive(kind, issued.isoformat(), issued, payload, baseline.index.min(), baseline.index.max())


def archive_forecast(now, weather_id, profile_id, predicted, plot_times, lead_times, observed, full):
    payload = {"issued_at": now.isoformat(), "weather_run": weather_id, "model_checkpoint": profile_id,
               "kind": "full" if full else "live_update",
               "plotted_power_w": data_table(predicted.reindex(plot_times)),
               "lead_forecasts_w": data_table(predicted.reindex(lead_times)),
               "sma_inputs_w": data_table(observed)}
    return archive("forecast", now.isoformat(), now, payload, min(predicted.index), max(predicted.index))


def previous_end(kind):
    with connection() as conn:
        value = conn.execute("SELECT MAX(valid_to) FROM snapshots WHERE kind=? AND status='ok'", (kind,)).fetchone()[0]
    return pd.Timestamp(value, unit="s", tz="UTC") if value is not None else None


def audit_sma(now):
    end = now.floor("min") - pd.Timedelta(minutes=2)
    last = previous_end("sma")
    if last is not None and end <= last:
        return
    today = now.tz_convert(TZ).normalize().tz_convert("UTC")
    start = today if last is None else last - pd.Timedelta(minutes=10)
    if start >= end:
        return
    end = min(end, start + pd.Timedelta(hours=24))
    capture_sma("sma", f"{start.isoformat()}/{end.isoformat()}", now, start, end)


def capture_sma(kind, key, now, start, end):
    measured = actual(start,end,"1m")
    archive(kind, key, now, {"from_inclusive":start.isoformat(),"to_exclusive":end.isoformat(),
                            "minutes_with_data":measured.count().to_dict(),"power_w":data_table(measured)}, start, end)


def reconcile_sma(now):
    today = now.tz_convert(TZ).normalize()
    if now.tz_convert(TZ).hour < 6:
        return
    prior = today - pd.DateOffset(days=1)
    key = prior.date().isoformat()
    with connection() as conn:
        if conn.execute("SELECT 1 FROM snapshots WHERE kind='sma_complete_day' AND key=?", (key,)).fetchone():
            return
    capture_sma("sma_complete_day", key, now, prior.tz_convert("UTC"), today.tz_convert("UTC"))


def audit_satellite_radiation(now):
    params = {"latitude": CFG["latitude"], "longitude": CFG["longitude"],
              "models": SATELLITE_RADIATION_MODEL, "cell_selection": "nearest",
              "timezone": "UTC", "timeformat": "unixtime", "temporal_resolution": "native",
              "start_date": (now - pd.Timedelta(hours=3)).date().isoformat(),
              "end_date": now.date().isoformat(),
              "hourly": ("shortwave_radiation,diffuse_radiation,direct_normal_irradiance,"
                         "shortwave_radiation_clear_sky")}
    response = get_json(SATELLITE_RADIATION_API, params, timeout=18)
    received = now_utc()
    hourly = response["hourly"]
    stamps = [pd.Timestamp(stamp, unit="s", tz="UTC")
              for stamp, value in zip(hourly["time"], hourly["shortwave_radiation"], strict=True)
              if value is not None and stamp <= seconds(received)]
    first, latest = (min(stamps), max(stamps)) if stamps else (None, None)
    age = (received - latest).total_seconds() / 60 if latest is not None else None
    status = "missing" if age is None else "stale" if age > 45 else "ok"
    document = {"source": "DWD/EUMETSAT MTG via Open-Meteo",
                "requested_at": now.isoformat(), "received_at": received.isoformat(),
                "latest_valid_at": latest.isoformat() if latest is not None else None,
                "age_minutes": age, "parameters": params, "response": response}
    archive("satellite_radiation", received.isoformat(), received, document, first, latest, status)


def audit_station(now):
    params = {"lat": CFG["latitude"], "lon": CFG["longitude"], "max_dist": 50000, "tz": "UTC", "units": "dwd"}
    payload = get_json(STATION_API, params, timeout=18)
    stamp = pd.Timestamp(payload["weather"]["timestamp"]).tz_convert("UTC")
    status = "stale" if now - stamp > pd.Timedelta(minutes=100) else "ok"
    archive("station_weather", now.isoformat(), now, {"source": "DWD SYNOP via Bright Sky",
            "scope": "regional", "request": params, "data": payload}, stamp, stamp, status)


def prune(now):
    cutoff = seconds(now - pd.Timedelta(days=RETENTION_DAYS))
    with connection() as conn:
        conn.execute("DELETE FROM snapshots WHERE recorded_at < ? AND kind NOT IN ('model','dwd')", (cutoff,))
        # A published forecast can refer to an earlier DWD fetch.
        conn.execute("DELETE FROM snapshots WHERE recorded_at < ? AND kind='dwd'", (cutoff-86400,))


def verify_archive(start, end):
    checked = {}
    with connection() as conn:
        check, = conn.execute("PRAGMA quick_check").fetchone()
        if check != "ok":
            raise ValueError(f"Archivdatenbank: {check}")
        rows = conn.execute("SELECT kind,key,payload,sha256 FROM snapshots WHERE recorded_at >= ? AND recorded_at < ?",
                            (seconds(start),seconds(end)))
        for kind, key, payload, expected in rows:
            raw = gzip.decompress(payload)
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError(f"Prüfsumme stimmt nicht: {kind}/{key}")
            references = []
            if kind == "forecast":
                data = json.loads(raw)
                references = [("dwd", data["weather_run"]), ("model", data["model_checkpoint"])]
            elif kind in ("dwd", "dwd_comparison"):
                references = [("model", json.loads(raw)["model_checkpoint"])]
            for stream, ref in references:
                if not conn.execute("SELECT 1 FROM snapshots WHERE kind=? AND key=?", (stream, ref)).fetchone():
                    raise ValueError(f"Verweis fehlt: {stream}/{ref}")
            checked[kind] = checked.get(kind,0)+1
    return checked


def status_report():
    with connection() as conn:
        cursors = [dict(zip(("source","last_attempt","last_success","status","detail"),row))
                   for row in conn.execute("SELECT * FROM audit_status ORDER BY source")]
        runs = [dict(zip(("source","records","first_record","latest_record","payload_bytes"),row))
                for row in conn.execute("SELECT kind, COUNT(*), MIN(recorded_at), MAX(recorded_at), SUM(length(payload)) FROM snapshots GROUP BY kind ORDER BY kind")]
    return {"archive":str(ARCHIVE),"sources":cursors,"record_counts":runs}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Wetter- und Prognosearchiv prüfen oder als JSON-Zeilen lesen.")
    parser.add_argument("--source",help="Datensätze dieser Quelle ausgeben")
    parser.add_argument("--date",help="Lokales Abrufdatum im Format JJJJ-MM-TT")
    parser.add_argument("--verify",action="store_true",help="Prüfsummen und Prognoseverweise für den Tag prüfen")
    args = parser.parse_args()
    migrate_checkpoints(ARCHIVE)
    if args.verify:
        day = pd.Timestamp(args.date,tz=TZ) if args.date else now_utc().tz_convert(TZ).normalize()
        print(json.dumps(verify_archive(day,day+pd.DateOffset(days=1)),ensure_ascii=False,indent=2))
    elif args.source and args.date:
        day = pd.Timestamp(args.date,tz=TZ)
        end = day + pd.DateOffset(days=1)
        with connection() as conn:
            rows = conn.execute("SELECT key,payload,sha256,status FROM snapshots WHERE kind=? AND recorded_at>=? AND recorded_at<? ORDER BY recorded_at,key",
                                (args.source,seconds(day),seconds(end)))
            for key, payload, digest, status in rows:
                raw = gzip.decompress(payload)
                if hashlib.sha256(raw).hexdigest() != digest:
                    raise ValueError(f"Prüfsumme stimmt nicht: {key}")
                print(json.dumps({"key":key,"status":status,"record":json.loads(raw)},ensure_ascii=False))
    elif args.source or args.date:
        parser.error("--source und --date gemeinsam verwenden")
    else:
        print(json.dumps(status_report(),ensure_ascii=False,indent=2))
