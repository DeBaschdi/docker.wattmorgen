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

"""Calendar corrections stored alongside the plant configuration."""
from datetime import date
import hashlib
import json
import re

from settings import ROOT, numeric

PROFILE_VERSION = 12
# A development build already used version 12. Require this revision for trained state.
PROFILE_VERSION_FIELDS = {"profile_version": PROFILE_VERSION, "profile_revision": 1}


def manual_shade_signature(config):
    corrections = [config.get(key, {}) for key in ("shade_overrides", "shade_periods")]
    if not any(corrections):
        return None
    payload = json.dumps(corrections, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def training_signature(config):
    signature = {"station":config.get("training_station"),
                 "geometry":{row["id"]:row["geometry"] for row in config["strings"] if "db" in row}}
    if not config.get("use_training_weather", True):
        signature["use_training_weather"] = False
    if config.get("terrain_horizon"):
        signature["terrain_horizon"] = config["terrain_horizon"]["points"]
    return signature


def training_source_signatures(config):
    """Match learned watts to the site, string geometry and measurements used to fit them."""
    site = {name: config.get(name) for name in
            ("latitude", "longitude", "elevation_m", "timezone", "train_from", "training_station")}
    site["use_training_weather"] = config.get("use_training_weather", True)
    if config.get("terrain_horizon"):
        site["terrain_horizon"] = config["terrain_horizon"]["points"]
    return {
        source["id"]: hashlib.sha256(json.dumps(
            [site, {key: value for key, value in source.items() if key != "name"}],
            sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        for source in config["strings"] if "db" in source
    }


def compatible_training_entries(profile, config):
    learned = profile.get("strings", {})
    if not learned:
        return {}
    if "training_sources" in profile:
        previous_sources = profile["training_sources"]
        if not isinstance(previous_sources, dict):
            return {}
        signatures = training_source_signatures(config)
        return {scope: entry for scope, entry in learned.items()
                if scope in signatures and previous_sources.get(scope) == signatures[scope]}
    # Older profiles use a geometry signature and the site directory identifies
    # their source and location. The setup service copies only matching sources.
    previous = profile.get("training_signature")
    if not isinstance(previous, dict):
        return learned if "profile_version" not in profile else {}
    current = training_signature(config)
    geometry = previous.get("geometry")
    if (not isinstance(geometry, dict) or previous.get("station") != current["station"]
            or previous.get("use_training_weather", True) != current.get("use_training_weather", True)
            or previous.get("terrain_horizon") != current.get("terrain_horizon")):
        return {}
    return {scope: entry for scope, entry in learned.items()
            if scope in current["geometry"] and geometry.get(scope) == current["geometry"][scope]}


def read_profile(path):
    try:
        profile = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return profile if (isinstance(profile, dict) and isinstance(profile.get("strings"), dict)
                       and isinstance(profile.get("published"), str)) else {}


def profile_version_matches(profile):
    return all(profile.get(key) == value for key, value in PROFILE_VERSION_FIELDS.items())


def profile_needs_training(profile, config):
    if not any("db" in row for row in config["strings"]):
        return False
    if (not profile.get("strings") or profile.get("retrain_after_change")
            or not profile_version_matches(profile)
            or profile.get("training_signature") != training_signature(config)
            or profile.get("manual_shade_signature") != manual_shade_signature(config)):
        return True
    return "training_sources" in profile and bool(profile["strings"].keys() - compatible_training_entries(profile, config))


def site_directory(config, *, include_geometry=False):
    fingerprint = {key: value for key, value in config.items()
                   if key not in ("forecast", "export", "mqtt", "shade_overrides", "shade_periods", "output_influx",
                                  "training_station", "use_training_weather", "kachelmann_key", "terrain_horizon")}
    if not include_geometry:
        fingerprint["strings"] = [{key: value for key, value in source.items() if key != "geometry"}
                                  for source in config["strings"]]
    link = config["influx"]
    fingerprint["influx"] = {"url": link["url"]} if link else None
    if link and link.get("version") == "2":
        fingerprint["influx"].update(version="2", org=link["org"])
    digest = hashlib.sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()[:20]
    return ROOT / "sites" / digest

def clear_report_directory(config):
    location = [config.get(key) for key in ("latitude", "longitude", "timezone")]
    digest = hashlib.sha256(json.dumps(location, separators=(",", ":")).encode()).hexdigest()[:20]
    return ROOT / "clear-reports" / digest

def shade_profile_path(directory, config):
    station = config.get("training_station") or {}
    if station.get("provider") == "satellite":
        suffix = "satellit-era5" if config.get("use_training_weather", True) else "satellit"
        if station.get("sources"):
            source_id = hashlib.sha256(json.dumps(station["sources"]).encode()).hexdigest()[:10]
            suffix += f"-{source_id}"
    elif config.get("use_training_weather", True):
        suffix = ""
    else:
        suffix = "station" if station else "pv"
    if config.get("terrain_horizon"):
        points = config["terrain_horizon"]["points"]
        terrain = hashlib.sha256(json.dumps(points, separators=(",",":")).encode()).hexdigest()[:10]
        suffix = "-".join(part for part in (suffix, f"terrain-{terrain}") if part)
    return directory / (f"schattenprofil-{suffix}.json" if suffix else "schattenprofil.json")

def pending_training(directory):
    request = directory / "training-request.json"
    result = directory / "training-result.json"

    def identifier(path):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        key = value.get("id") if isinstance(value, dict) else None
        return key if isinstance(key, str) and key else None

    pending = identifier(request)
    return pending if pending != identifier(result) else None


def correction_points(points):
    if not isinstance(points, list):
        raise ValueError("Eine Liste mit Messpunkten ist erforderlich.")
    checked = {}
    for point in points:
        if not isinstance(point, dict) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", str(point.get("time", ""))):
            raise ValueError("Jeder Messpunkt braucht eine Uhrzeit im Format HH:MM.")
        when = point["time"]
        if when in checked:
            raise ValueError(f"Uhrzeit {when} ist doppelt eingetragen.")
        validated = {"time": when, "w": numeric(point.get("w"), "Leistung in Watt", 0, 1_000_000)}
        if point.get("date") is not None:
            recorded = date.fromisoformat(point["date"])
            validated["date"] = recorded.isoformat()
        checked[when] = validated
    return [point for _, point in sorted(checked.items())]


def normalize_overrides(raw, string_ids):
    if not isinstance(raw, dict):
        raise ValueError("Ungültige Schattenkorrekturen.")
    result = {}
    for scope, days in raw.items():
        if scope not in string_ids:
            continue
        if not isinstance(days, dict):
            raise ValueError("Ungültige Schattenkorrekturen für den String.")
        for day, points in days.items():
            parsed = date.fromisoformat("2000-" + day)
            if day != parsed.strftime("%m-%d"):
                raise ValueError("Kalendertag im Format MM-TT erwartet.")
            validated = correction_points(points)
            if validated:
                result.setdefault(scope, {})[day] = validated
    return result


def annual_day(value):
    parsed = date.fromisoformat("2000-" + value)
    if value != parsed.strftime("%m-%d"):
        raise ValueError("Zeitraum im Format MM-TT angeben")
    return (parsed - date(2000, 1, 1)).days


def correction_periods(periods):
    if not isinstance(periods, list) or len(periods) > 24:
        raise ValueError("Bis zu 24 Schattenzeiträume je String angeben")
    checked, used = [], set()
    for period in periods:
        if not isinstance(period, dict):
            raise ValueError("Ungültiger Schattenzeitraum")
        first, last = period.get("first", ""), period.get("last", "")
        start, stop = annual_day(first), annual_day(last)
        span = (stop - start) % 366
        if not span:
            raise ValueError("Für einen einzelnen Kalendertag die Korrekturpunkte verwenden")
        anchors = []
        for field in ("at_start", "at_end"):
            raw = period.get(field)
            valid = correction_points(raw)
            if not 2 <= len(valid) <= 24:
                raise ValueError("Zwischen zwei und 24 Messpunkte je Randtag angeben")
            if [point["time"] for point in raw] != [point["time"] for point in valid]:
                raise ValueError("Messpunkte an beiden Tagen nach Uhrzeit eintragen")
            anchors.append(valid)
        at_start, at_end = anchors
        if len(at_start) != len(at_end):
            raise ValueError("Beide Randtage brauchen gleich viele Messpunkte")
        days = {(start + step) % 366 for step in range(span + 1)}
        if days & used:
            raise ValueError("Schattenzeiträume desselben Strings dürfen sich nicht überschneiden")
        used.update(days)
        checked.append(dict(first=first, last=last, at_start=at_start, at_end=at_end))
    return sorted(checked, key=lambda row: row["first"])


def normalize_periods(raw, string_ids):
    if not isinstance(raw, dict):
        raise ValueError("Ungültige Schattenzeiträume")
    return {scope: correction_periods(periods) for scope, periods in raw.items()
            if scope in string_ids and periods}
