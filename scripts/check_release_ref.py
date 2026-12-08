#!/usr/bin/env python3
"""Refuse a release tag from the wrong branch (stdlib only).

Rules:
  * a prerelease tag X.Y.Z(a|b|rc)N is accepted only on <prefix>X.Y.Z
    (default origin/release/X.Y.Z); on main it is refused: main keeps only finals;
  * a final tag X.Y.Z is accepted on <prefix>X.Y.Z or on the main ref.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys

FINAL_RE = re.compile(r"^v?(\d+(?:\.\d+)*)$")
PRE_RE = re.compile(r"^v?(\d+(?:\.\d+)*)(?:a|b|rc)\d+$")


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def ref_exists(ref: str) -> bool:
    return git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode == 0


def is_ancestor(rev: str, ref: str) -> bool:
    return git("merge-base", "--is-ancestor", f"{rev}^{{commit}}", ref).returncode == 0


def check(tag: str, main_ref: str = "origin/main", release_ref_prefix: str = "origin/release/") -> str:
    if not ref_exists(tag):
        raise SystemExit(f"tag {tag} not found")
    fm = FINAL_RE.match(tag)
    pm = PRE_RE.match(tag)
    if not (fm or pm):
        raise SystemExit(f"tag {tag} is neither a final X.Y.Z nor a prerelease X.Y.ZaN/bN/rcN")
    base = (fm or pm).group(1)
    rel_ref = f"{release_ref_prefix}{base}"
    if ref_exists(rel_ref) and is_ancestor(tag, rel_ref):
        return f"{tag} accepted on {rel_ref}"
    if fm:
        if ref_exists(main_ref) and is_ancestor(tag, main_ref):
            return f"{tag} accepted on {main_ref}"
        raise SystemExit(f"final {tag} is on neither {rel_ref} nor {main_ref}")
    if ref_exists(main_ref) and is_ancestor(tag, main_ref):
        raise SystemExit(
            f"prerelease {tag} is on {main_ref}: main keeps only final releases; "
            f"a prerelease is tagged on {rel_ref}"
        )
    raise SystemExit(f"prerelease {tag} is not on {rel_ref}; prereleases are tagged on release/X.Y.Z only")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tag", required=True)
    ap.add_argument("--main-ref", default="origin/main")
    ap.add_argument("--release-ref-prefix", default="origin/release/")
    a = ap.parse_args()
    print(check(a.tag, a.main_ref, a.release_ref_prefix))
    return 0


if __name__ == "__main__":
    sys.exit(main())
