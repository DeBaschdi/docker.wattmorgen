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

"""Provision InfluxDB 2.x buckets for the existing InfluxQL contract."""
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def api(link, endpoint, params=None, body=None):
    url = link["url"] + "/api/v2/" + endpoint
    if params:
        url += "?" + urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    request = Request(url, data=data, headers={
        "Authorization": "Token " + link["token"], "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=15) as response:
            return json.load(response)
    except HTTPError as error:
        if endpoint=="buckets" and params and "name" in params and error.code==404:
            return {"buckets": []}
        raise ValueError(f"InfluxDB 2 · {endpoint}: HTTP {error.code}. Organisation, Token und Berechtigungen prüfen.") from None


def organization_id(link):
    org = link["org"]
    if re.fullmatch(r"[a-fA-F0-9]{16}", org):
        return org
    matches = api(link, "orgs", {"org":org}).get("orgs", [])
    match = next((item["id"] for item in matches if item["name"]==org), None)
    if match is None:
        raise ValueError("InfluxDB 2: Organisation nicht gefunden.")
    return match


def mappings(link, database, org_id=None):
    org_id = org_id or organization_id(link)
    rows = api(link, "dbrps", {"orgID":org_id, "db":database}).get("content", [])
    return [row for row in rows if row["database"]==database]


def ensure_mapping(link, org_id, known, database, retention, days, default=False):
    mapped = next((row for row in known if (row["default"] if default else row["retention_policy"]==retention)), None)
    if mapped:
        bucket = api(link, "buckets/"+mapped["bucketID"])
        return {"duration":duration(bucket)}
    name = database if default else f"{database}/{retention}"
    buckets = api(link, "buckets", {"orgID":org_id,"name":name}).get("buckets", [])
    bucket = next((item for item in buckets if item["name"]==name), None)
    if not bucket:
        body = {"orgID":org_id,"name":name,
                "retentionRules":[{"type":"expire","everySeconds":days*86400}] if days else []}
        bucket = api(link, "buckets", body=body)
    # The server may have created a virtual mapping for the new bucket.
    updated = mappings(link,database,org_id)
    if not any(row["retention_policy"]==retention and row["bucketID"]==bucket["id"]
               and (not default or row["default"]) for row in updated):
        if any(row["retention_policy"]==retention and row["bucketID"]!=bucket["id"] for row in updated):
            raise ValueError(f"InfluxDB 2: {database}/{retention} verweist bereits auf einen anderen Bucket.")
        api(link,"dbrps",body={"orgID":org_id,"database":database,"retention_policy":retention,
                              "bucketID":bucket["id"],"default":default})
    return None


def duration(bucket):
    seconds = next((rule["everySeconds"] for rule in bucket.get("retentionRules", [])
                    if rule.get("type")=="expire"),0)
    return f"{seconds//3600}h" if seconds else "unbegrenzt"


def provision(link, database, retention, days, *, canonical=False):
    org_id = organization_id(link)
    if canonical:
        ensure_mapping(link,org_id,mappings(link,database,org_id),database,"autogen",0,default=True)
    return ensure_mapping(link,org_id,mappings(link,database,org_id),database,retention,days)
