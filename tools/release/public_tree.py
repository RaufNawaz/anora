#!/usr/bin/env python3
"""A clean copy of the tree for a future public repository (PLAN_1_0 decision 9, LICPREP; docs/findings/licences.md).

Decision 9 (Rauf, 27 December 2026): private now, open source on GitHub later. The vision's Call is a new public
repository made from a clean tree, never this one's history (`git filter-repo` is rejected: it changes every hash), since
the Pakistan fixtures are in the history. This builds that tree and checks it; it never creates a repository, never
runs `git init` and never pushes:

  build OUT [--rev HEAD]   the files of one commit (`git archive`), no history, with every restricted file left out,
                           written into OUT (a new or empty folder), with a PUBLIC_TREE file at its top that marks
                           it as one; then `check` on the result, red on any finding
  check DIR [--rev HEAD]   scan a folder for restricted files: by path, by content markers, and by the SHA-256 of every
                           restricted file at that commit (a copy under another name is still caught)

Restricted (left out), each from what the repository itself says:
  tests/parity/pakistan/     the Shrines viewer and its embedded data (338 indicators, 21 of them non-commercial and
                             most of the rest with no open licence stated) and the goldens recorded from it:
                             tests/parity/pakistan/README.md, "this folder must not be made public as it is";
                             docs/SPEC_PHASE_0_1.md section 8; docs/VISION_1_0.md
  boundary and project data  GADM's geometry may not be redistributed (docs/SETUP.md, PLAN.md decision 8): no
                             downloaded boundary file or built project store is tracked today; any that appears
                             (*.gpkg, *.shp and its sidecar files, *.duckdb, *.parquet; sources/, projects/ and
                             build/ at the top, a project's build/sources/ anywhere) is left out and named

Content markers, which a tree must not hold: the viewer's embedded data (a long base64 gzip run), GADM's file names
(gadm36_/gadm41_<ISO>) or its column headers (GID_0 with NAME_0 or GID_1) in a data file, and 25 or more distinct
GADM-shaped ids (PAK.3_1) or Pakistan p-codes (PK40101) in one file. A golden rewritten in another form would pass
the markers; the path and hash rules catch the files themselves. Read and kept, below those markers: a dozen GADM ids
quoted in docs/findings/india_frame.md and boundary_sources.md and src/anora/frame/checks.py; GADM's column names in
the provider (src/anora/frame/providers/gadm.py) and its tests; OCHA district names with made-up values in
web/scripts/fixtures/; PARITY.md's record of the one golden change (unit names, five p-codes and figures).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import re
import subprocess
import sys
import tarfile
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parents[2]
RESTRICTED_DIRS = {"tests/parity/pakistan/": "the Pakistan fixtures and goldens (tests/parity/pakistan/README.md)"}
DATA_DIRS = ("sources/", "projects/", "build/")       # at the top: downloads and project stores (.gitignore)
DATA_SUFFIXES = {".gpkg", ".shp", ".shx", ".dbf", ".prj", ".cpg", ".qix", ".duckdb", ".parquet"}
DATA_FILES = {".csv", ".tsv", ".json", ".geojson", ".topojson", ".txt", ".xml", ".kml"}
GID = re.compile(rb"\b[A-Z][A-Z0-9]{2}(?:\.\d+)+_\d\b")
PCODE = re.compile(rb"\bPK\d{2,8}\b")                  # OCHA's Pakistan p-codes, as the viewer's units carry them
GZIP_B64 = re.compile(rb"H4sI[A-Za-z0-9+/]{4000,}")      # gzip's magic in base64, then a long run: embedded data
GADM_FILE = re.compile(rb"gadm(?:36|41)_[A-Z]{3}", re.IGNORECASE)
GADM_HEADER = re.compile(rb"\bGID_0\b")
GADM_HEADER_TOO = re.compile(rb"\b(?:NAME_0|GID_1)\b")
MANY_IDS = 25
MARKER = "PUBLIC_TREE"     # written at the top of every tree build makes; the suite leaves out the Pakistan goldens by it


def restricted(path: str) -> str | None:
    """Why a path is left out of the public tree, or None."""
    for d, why in RESTRICTED_DIRS.items():
        if path.startswith(d):
            return why
    parts = PurePosixPath(path).parts
    if (len(parts) > 1 and f"{parts[0]}/" in DATA_DIRS) or "/build/sources/" in f"/{path}":
        return "a project's downloads or built store"
    if PurePosixPath(path).suffix.lower() in DATA_SUFFIXES:
        return "a boundary or data file format GADM's geometry would travel in"
    return None


def markers(path: str, data: bytes) -> list[str]:
    """The content markers a file holds."""
    found = []
    if GZIP_B64.search(data):
        found.append("a long base64 gzip run (data embedded as the Shrines viewer embeds it)")
    if PurePosixPath(path).suffix.lower() in DATA_FILES:
        if GADM_FILE.search(data):
            found.append("a GADM file name")
        if GADM_HEADER.search(data) and GADM_HEADER_TOO.search(data):
            found.append("GADM's column headers")
    ids = set(GID.findall(data))
    if len(ids) >= MANY_IDS:
        found.append(f"{len(ids)} distinct GADM-shaped ids")
    codes = set(PCODE.findall(data))
    if len(codes) >= MANY_IDS:
        found.append(f"{len(codes)} distinct Pakistan p-codes (the viewer's units)")
    return found


def archive(root: Path, rev: str) -> tarfile.TarFile:
    """The files of one commit, as `git archive` gives them (no history, no .git)."""
    r = subprocess.run(["git", "-C", str(root), "-c", "core.fsmonitor=false", "archive", "--format=tar", rev],
                       capture_output=True, check=True)
    return tarfile.open(fileobj=io.BytesIO(r.stdout), mode="r:")


def restricted_hashes(root: Path, rev: str) -> dict[str, str]:
    """SHA-256 -> path of every restricted file at `rev`, so a copy under another name is caught."""
    out = {}
    with archive(root, rev) as tar:
        for m in tar.getmembers():
            if m.isfile() and restricted(m.name) and m.size > 0:
                out[hashlib.sha256(tar.extractfile(m).read()).hexdigest()] = m.name
    return out


def check(folder: Path, hashes: dict[str, str]) -> list[str]:
    """Every restricted file in a folder, by path, content marker or the hash of a restricted file."""
    findings = []
    for p in sorted(folder.rglob("*")):
        rel = p.relative_to(folder).as_posix()
        if p.is_dir():
            if p.name == ".git":
                findings.append(f"{rel}: a git folder (the public tree carries no history)")
            continue
        if why := restricted(rel):
            findings.append(f"{rel}: {why}")
            continue
        data = p.read_bytes()
        if data and (src := hashes.get(hashlib.sha256(data).hexdigest())):
            findings.append(f"{rel}: the same bytes as {src}")
        findings += [f"{rel}: {m}" for m in markers(rel, data)]
    return findings


def build(root: Path, rev: str, out: Path) -> tuple[int, list[str], list[str]]:
    """Write the public tree into `out`; (files written, the files left out with why, the check's findings)."""
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty; the public tree is written into a new or empty folder")
    out.mkdir(parents=True, exist_ok=True)
    left, n, hashes = [], 0, {}
    with archive(root, rev) as tar:
        for m in tar.getmembers():
            why = restricted(m.name)
            if why:
                if m.isfile():
                    left.append(f"{m.name}: {why}")
                    if m.size:
                        hashes[hashlib.sha256(tar.extractfile(m).read()).hexdigest()] = m.name
                continue
            tar.extract(m, out, filter="data")
            n += m.isfile()
    for d in sorted(out.rglob("*"), reverse=True):      # folders emptied by what was left out
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    (out / MARKER).write_text(f"A public tree of {rev}, written by tools/release/public_tree.py build: no "
                              "tests/parity/pakistan/ (tests/conftest.py reads this file; without it a missing folder "
                              "is an error).\n", encoding="utf-8")
    return n, left, check(out, hashes)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write the public tree of one commit into a new or empty folder")
    b.add_argument("out", type=Path)
    b.add_argument("--rev", default="HEAD")
    c = sub.add_parser("check", help="scan a folder for restricted files")
    c.add_argument("folder", type=Path)
    c.add_argument("--rev", default="HEAD", help="the commit whose restricted files' hashes are looked for")
    args = ap.parse_args(argv)
    if args.cmd == "build":
        rev = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--verify", f"{args.rev}^{{commit}}"],
                             capture_output=True, text=True, check=True).stdout.strip()
        n, left, findings = build(REPO, rev, args.out)
        print(f"public tree of {rev} in {args.out}: {n} files; {len(left)} left out")
        for x in left:
            print(f"  left out: {x}")
    else:
        findings = check(args.folder, restricted_hashes(REPO, args.rev))
    for x in findings:
        print(f"RESTRICTED: {x}", file=sys.stderr)
    print(f"public tree check: {len(findings)} restricted files")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
