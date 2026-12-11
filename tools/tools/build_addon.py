#!/usr/bin/env python3
# -*- coding: UTF-8 -*-
# SPDX-FileCopyrightText: 2026 Ahmed Sami
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the Mahdar NVDA add-on package.

The package is written to ``dist/mahdar-<version>.nvda-addon`` with a matching
``.sha256`` file. ``--check`` builds into a temporary folder and only verifies
the result, which is what CI runs.

Usage::

    python tools/build_addon.py
    python tools/build_addon.py --check
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addon"
DIST = ROOT / "dist"

REQUIRED = (
	"manifest.ini",
	"globalPlugins/mahdar.py",
	"globalPlugins/mahdarEngine.py",
	"doc/ar/readme.html",
	"doc/en/readme.html",
)

FORBIDDEN_SUFFIXES = {".pyc", ".pyo", ".png", ".jpg", ".jpeg", ".mp3", ".ogg", ".mp4", ".exe", ".dll"}
FORBIDDEN_PARTS = {"__pycache__", ".git", ".github", "dist", "tools"}
MAX_PACKAGE_BYTES = 1024 * 1024


def read_manifest(path: Path) -> dict:
	"""Read manifest.ini the way NVDA's ConfigObj parser does."""
	values: dict[str, str] = {}
	for raw_line in path.read_text(encoding="utf-8").splitlines():
		line = raw_line.strip()
		if not line or line.startswith(("#", ";")):
			continue
		if "=" not in line:
			continue
		key, value = line.split("=", 1)
		value = value.strip()
		if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
			value = value[1:-1]
		values[key.strip()] = value
	return values


def check_source() -> dict:
	for relative in REQUIRED:
		path = ADDON / relative
		if not path.is_file():
			raise SystemExit(f"missing required file: addon/{relative}")
		if path.stat().st_size == 0:
			raise SystemExit(f"empty file: addon/{relative}")
	manifest = read_manifest(ADDON / "manifest.ini")
	for key in ("name", "summary", "version", "minimumNVDAVersion"):
		if not manifest.get(key):
			raise SystemExit(f"manifest.ini has no {key}")
	version = manifest["version"]
	if not all(part.isdigit() for part in version.split(".")):
		raise SystemExit(f"manifest version {version!r} is not numeric")
	return manifest


def collect_files() -> list[Path]:
	files = []
	for path in sorted(ADDON.rglob("*")):
		if not path.is_file():
			continue
		relative = path.relative_to(ADDON)
		if any(part in FORBIDDEN_PARTS for part in relative.parts):
			continue
		if path.suffix.lower() in FORBIDDEN_SUFFIXES:
			continue
		files.append(path)
	return files


def build(target: Path, manifest: dict) -> Path:
	target.parent.mkdir(parents=True, exist_ok=True)
	with ZipFile(target, "w", ZIP_DEFLATED) as archive:
		for path in collect_files():
			archive.write(path, path.relative_to(ADDON).as_posix())
	size = target.stat().st_size
	if size > MAX_PACKAGE_BYTES:
		raise SystemExit(f"package is {size} bytes, over the {MAX_PACKAGE_BYTES} byte budget")
	digest = hashlib.sha256(target.read_bytes()).hexdigest()
	target.with_name(target.name + ".sha256").write_text(
		f"{digest}  {target.name}\n", encoding="utf-8",
	)
	with ZipFile(target) as archive:
		names = set(archive.namelist())
	for relative in REQUIRED:
		if relative not in names:
			raise SystemExit(f"the package is missing {relative}")
	return target


def main() -> int:
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--check", action="store_true", help="build into a temporary folder and discard the result")
	arguments = parser.parse_args()
	manifest = check_source()
	name = f"{manifest['name']}-{manifest['version']}.nvda-addon"
	if arguments.check:
		with tempfile.TemporaryDirectory() as folder:
			target = build(Path(folder) / name, manifest)
			print(f"ok: {target.name} ({target.stat().st_size} bytes)")
		return 0
	target = build(DIST / name, manifest)
	print(f"built: {target.relative_to(ROOT)} ({target.stat().st_size} bytes)")
	print(f"sha256: {target.with_name(target.name + '.sha256').read_text(encoding='utf-8').split()[0]}")
	return 0


if __name__ == "__main__":
	sys.exit(main())
