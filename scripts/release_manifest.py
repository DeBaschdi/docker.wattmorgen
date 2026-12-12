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

"""Generate and validate the registry manifest for the current Wattmorgen version."""
import argparse
from pathlib import Path
import re
from runpy import run_path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "debaschdi/wattmorgen"
PLATFORMS = (("amd64","amd64",None), ("arm32v7","arm","v7"), ("arm64v8","arm64","v8"))
PATH = ROOT / "multi-arch-manifest.yaml"


def digest(reference):
    result = subprocess.run(["docker","buildx","imagetools","inspect",reference], check=True,
                            capture_output=True, text=True)
    match = re.search(r"^Digest:\s+(sha256:[0-9a-f]{64})\s*$", result.stdout, re.M)
    if not match:
        raise ValueError(f"{reference}: digest missing")
    return match[1]


def manifest(version, *, verify_registry=False):
    lines = [f"image: {IMAGE}:latest", "manifests:"]
    for tag, arch, variant in PLATFORMS:
        reference = f"{IMAGE}:{tag}-{version}"
        if verify_registry:
            pinned = digest(reference)
            if pinned != digest(f"{IMAGE}:{tag}"):
                raise ValueError(f"{IMAGE}:{tag} does not match {reference}")
            reference = f"{IMAGE}@{pinned}"
        lines.extend((f"  - image: {reference}", "    platform:", f"      architecture: {arch}", "      os: linux"))
        if variant:
            lines.append(f"      variant: {variant}")
    return "\n".join(lines)+"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check the repository manifest against app/version.py")
    mode.add_argument("--write", action="store_true", help="Update the repository manifest")
    mode.add_argument("--verify-registry", action="store_true", help="Compare tagged digests and print a digest-pinned manifest")
    options = parser.parse_args()
    version = run_path(str(ROOT / "app" / "version.py"))["VERSION"]
    current = PATH.read_text(encoding="utf-8")
    index = current.index("image: ")
    expected = manifest(version, verify_registry=options.verify_registry)
    if options.check:
        if current[index:] != expected:
            sys.exit("Manifest is out of sync. Run scripts/release_manifest.py --write.")
    elif options.write:
        PATH.write_text(current[:index] + expected, encoding="utf-8")
    else:
        sys.stdout.write(expected)


if __name__ == "__main__":
    main()

