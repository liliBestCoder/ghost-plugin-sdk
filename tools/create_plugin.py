#!/usr/bin/env python3
"""Create a plugin from the SDK's bundled template without overwriting files."""

import argparse
import json
from pathlib import Path
import shutil
import sys

SDK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SDK_ROOT / "tools" / "plugin"))
import gpkg


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--id", required=True, help="Lowercase reverse-domain ID, at least three segments")
    parser.add_argument("--name", default="My plugin")
    parser.add_argument("--author", default="Your name")
    args = parser.parse_args()
    destination = args.directory.resolve()
    template = SDK_ROOT / "examples" / "plugin-template"
    if destination.exists():
        parser.error("destination already exists; choose a new directory")
    if destination.is_relative_to(template):
        parser.error("destination must be outside the template directory")
    manifest = json.loads((template / "manifest.json").read_text(encoding="utf-8"))
    manifest["id"] = args.id
    manifest["name"] = {"zh": args.name, "en": args.name}
    manifest["author"] = {"name": args.author}
    try:
        gpkg.validate_manifest(json.dumps(manifest).encode("utf-8"))
    except gpkg.GpkgError as error:
        parser.error(str(error))
    shutil.copytree(template, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (destination / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print("Created plugin at %s" % destination)
    print("Pack it with tools/plugin/gpkg.py; see docs/plugin-sdk/publish-walkthrough.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
