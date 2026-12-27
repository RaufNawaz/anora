#!/usr/bin/env python3
"""Write src/anora/_build.py, which says which commit and which uv.lock a release wheel was built from (PLAN_1_0 A2).

  COMMIT  the 40 hex of `git rev-parse HEAD`
  LOCK    the SHA-256 of uv.lock, 64 hex

`anora --version` prints the first 12 hex of each (src/anora/buildinfo.py), and the first line a build appends to a
project's log is preceded by an "opened-by" event carrying both (A12). The file is gitignored and listed in
pyproject's [tool.hatch.build] artifacts, so it reaches the wheel; a checkout without it says "from a checkout".
.github/workflows/release.yml and wheel.yml run this before the wheel is built; tools/check_wheel.sh checks what the
installed wheel prints, writing the file for its own build and removing it after. Delete one written by hand after a
local build, or the checkout reports itself as that build.
Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = Path("src/anora/_build.py")


def values(root: Path) -> dict[str, str]:
    """{"COMMIT", "LOCK"} for the checkout at root; SystemExit when uv.lock or the commit cannot be read."""
    lock = root / "uv.lock"
    if not lock.is_file():
        raise SystemExit(f"{lock} is missing: a release names the uv.lock it was built from (PLAN_1_0 F1)")
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root, capture_output=True, text=True, check=False)
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != root.resolve():   # else another repository's HEAD
        raise SystemExit(f"{root} is not the top of a git checkout: its commit cannot be named")
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False)
    commit = r.stdout.strip()
    if r.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise SystemExit(f"no commit at {root}: git rev-parse HEAD said {(r.stderr or commit).strip()!r}")
    return {"COMMIT": commit, "LOCK": hashlib.sha256(lock.read_bytes()).hexdigest()}


def text(v: dict[str, str]) -> str:
    return ('"""Written by tools/release/write_build.py for a release build (PLAN_1_0 A2); never committed."""\n'
            f'COMMIT = "{v["COMMIT"]}"\nLOCK = "{v["LOCK"]}"\n')


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=REPO, help="the checkout (default: this one)")
    ap.add_argument("--out", type=Path, help=f"default: <root>/{OUT}")
    args = ap.parse_args(argv)
    v = values(args.root)
    out = args.out or args.root / OUT
    out.write_text(text(v), encoding="utf-8", newline="\n")
    print(f"{out}: commit {v['COMMIT'][:12]}, lock {v['LOCK'][:12]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
