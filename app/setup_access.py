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

"""Access to the setup page and its JSON API."""
import base64
import hmac
import os
from pathlib import Path
import re
from urllib.parse import urlsplit


def secret(name):
    value, path = os.getenv(name), os.getenv(name + "_FILE")
    return value or (Path(path).read_text(encoding="utf-8").strip() if path else "")


class SetupAccess:
    def __init__(self):
        mode = os.getenv("PV_SETUP_AUTH", "true").lower()
        if mode not in ("true", "false"):
            raise ValueError("PV_SETUP_AUTH muss true oder false sein")
        username = os.getenv("PV_SETUP_USERNAME", "admin")
        self.basic = None
        if mode == "true":
            password = secret("PV_SETUP_PASSWORD")
            if not password or not username or ":" in username:
                raise ValueError("PV_SETUP_USERNAME und PV_SETUP_PASSWORD für die Anmeldung setzen")
            self.basic = "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()
        origins = os.getenv("PV_SETUP_FRAME_ORIGINS", "").split()
        for value in origins:
            url = urlsplit(value)
            if (not re.fullmatch(r"https?://(?:[a-zA-Z0-9.-]+|\[[0-9a-fA-F:]+\])(?::[0-9]{1,5})?", value)
                    or not url.hostname):
                raise ValueError("PV_SETUP_FRAME_ORIGINS erwartet HTTP(S)-Origins ohne Pfad")
        self.frame_ancestors = " ".join(origins) or "'none'"

    def basic_allowed(self, header):
        return self.basic is None or hmac.compare_digest(self.basic.encode(), header.encode())
