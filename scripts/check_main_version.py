#!/usr/bin/env python3
"""Fail when the package version is not a final release (main keeps only finals)."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

FINAL_RE = re.compile(r"^v?\d+(?:\.\d+)*$")


def read_version(path: str = "pyproject.toml") -> str:
    text = Path(path).read_text(encoding="utf-8")
    m = re.search(r"^version\s*=\s*[\"']([^\"']+)[\"']", text, flags=re.MULTILINE)
    if not m:
        raise SystemExit(f"No version found in {path}")
    return m.group(1)


def is_final(version: str) -> bool:
    return bool(FINAL_RE.match(version))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--version", help="override the version read from pyproject.toml")
    a = ap.parse_args()
    version = a.version or read_version()
    if not is_final(version):
        print(f"version {version} is not a final release: main keeps only final releases "
              "(prereleases live on release/X.Y.Z)", file=sys.stderr)
        return 1
    print(f"version {version} is final")
    return 0


if __name__ == "__main__":
    sys.exit(main())
