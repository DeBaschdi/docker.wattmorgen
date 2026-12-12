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

FROM python:3.12.16-slim-bookworm
WORKDIR /app
COPY app/requirements.lock /app/requirements.lock
RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir --requirement /app/requirements.lock
COPY app/ /app/
COPY docs/assets/ /docs/assets/
COPY ADMIN.md ADMIN_de.md /docs/
COPY --chmod=755 root/usr/local/bin/pv-prognose-entrypoint /usr/local/bin/pv-prognose-entrypoint
COPY LICENSE /usr/share/doc/pv-prognose/LICENSE
COPY LICENSES/PDDL-1.0.txt /usr/share/doc/pv-prognose/LICENSES/PDDL-1.0.txt
LABEL org.opencontainers.image.title="Wattmorgen" \
      org.opencontainers.image.source="https://github.com/DeBaschdi/docker.wattmorgen" \
      org.opencontainers.image.description="PV generation forecasts for each solar string, with self-learning shade profiles, weather data, and live adjustments." \
      org.opencontainers.image.authors="Bastian Kleinschmidt" \
      org.opencontainers.image.licenses="AGPL-3.0-only"
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    USER_ID=10001 GROUP_ID=10001 TIMEZONE=Europe/Berlin
VOLUME ["/state"]
EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=5s --start-period=2m CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PV_SETUP_PORT', '8090') + '/healthz', timeout=3).close()"]
ENTRYPOINT ["pv-prognose-entrypoint"]
CMD ["python","-m","setup_server"]
