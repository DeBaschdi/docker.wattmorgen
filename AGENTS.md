<!--
Copyright (C) 2026 Bastian Kleinschmidt
SPDX-License-Identifier: AGPL-3.0-only

This file is part of Wattmorgen.

Wattmorgen is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as published by
the Free Software Foundation, version 3 of the License.

Wattmorgen is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with Wattmorgen. If not, see <https://www.gnu.org/licenses/>.
-->

# Wattmorgen

[Deutsch](AGENTS_de.md)

Read [DEVELOPMENT.md](DEVELOPMENT.md) before making changes. It maps the modules and covers tests, data flows and persistence. [README.md](README.md) covers installation and initial setup. [ADMIN.md](ADMIN.md) describes operation, configuration and forecasting behaviour.

Update the affected documentation in English and German in the same change. Put operating instructions, configuration, output and forecast behaviour in the admin guide. Put the module map, interfaces, data formats and test procedures in the development guide. Update the example configuration when its fields or values change.

The weather-only and combined curves must use the exact model chain selected in Wattmorgen for every target timestamp. Their ensemble bounds use the same model as the power forecast at that point. Keep regression tests for model priority, partial updates to future timestamps and the Grafana queries that display the line and bounds.

Keep the local repository as the source for deployed builds. Check the deployed code against the local tree after an Unraid rollout. Update the example configuration, documentation and any affected Web UI screenshots together.

Add the project's AGPL notice at the top of new project files. Record licences for third-party data separately.
