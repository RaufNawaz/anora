#!/usr/bin/env python3
"""Rebuild the wheel twice from one commit and compare the two (PLAN_1_0 P6, the 1.0 gate's "every artefact signed
and rebuilt from its tag": the rebuild half; signing is not ruled yet and this does not touch it).

  python3 tools/release/rebuild_check.py [COMMIT] [--against WHEEL] [--node-modules DIR] [--out DIR]

COMMIT (default HEAD) is checked out twice, as two fresh `git worktree`s in a temporary folder that is removed
afterwards, also on an error. In each, the wheel is built with release.yml's steps, in its order:

  npm ci, npm run build                      in web/ (--node-modules DIR links an existing tree instead of npm ci)
  uv run --locked --only-group docs mkdocs build --strict -f manual/mkdocs.yml
  python3 tools/release/write_build.py
  uv run --locked --extra geo --extra server python tools/release/licences.py notices wheel
  uv build --wheel

every step with SOURCE_DATE_EPOCH set to the commit's time, as release.yml sets it for its whole job. The two wheels'
SHA-256s are printed and compared. --against WHEEL adds a third: the wheel release.yml has just built and will publish,
which must be the same bytes. On any mismatch every difference between the zips is listed (a member's bytes, its
date_time, external_attr or compress_type, a member in one zip only or twice in one, the members' order) and the exit
is 1; 0 when all are equal. The worktrees sit at two different paths, so a path that leaks into the wheel shows as a
difference.

--node-modules is for a quick look only: with web/node_modules a link to a tree outside the worktree, Vite names 19 of
web/dist's chunks with other hashes (their contents, names aside, are the same), so those two wheels agree with each
other but not with release.yml's, which runs npm ci. hatchling's version is pinned in pyproject's [build-system]: it is
written into the wheel's WHEEL file, so a rebuild months later with a newer one would differ.

Not covered: the desktop installers (desktop.yml; about 7 minutes each to build). What differed and what was fixed:
docs/findings/rebuild_2026-12.md. Standard library only; needs git, npm and uv on PATH.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
META = ("date_time", "external_attr", "compress_type")


# ---- comparing two zips --------------------------------------------------------------------------------------------
def _show(field: str, v) -> str:
    if field == "external_attr":
        return oct(v >> 16) if v & 0xFFFF == 0 else hex(v)
    return str(v)


def _raw(z: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    """A member's stored (compressed) bytes, read past its local header."""
    z.fp.seek(info.header_offset)
    head = z.fp.read(30)
    name_len, extra_len = struct.unpack("<HH", head[26:30])
    z.fp.seek(info.header_offset + 30 + name_len + extra_len)
    return z.fp.read(info.compress_size)


def zip_differences(a: Path, b: Path) -> list[str]:
    """Every difference between two zip files, one line each, in the first zip's member order; [] when the files are
    the same bytes. A mismatch always gives at least one line."""
    out: list[str] = []
    with zipfile.ZipFile(a) as za, zipfile.ZipFile(b) as zb:
        ia, ib = za.infolist(), zb.infolist()
        na, nb = [i.filename for i in ia], [i.filename for i in ib]
        by_b = {i.filename: i for i in ib}
        out += [f"{n}: only in the first" for n in na if n not in by_b]
        out += [f"{n}: only in the second" for n in nb if n not in set(na)]
        out += [f"{n}: appears {c} times in the {which}" for which, names in (("first", na), ("second", nb))
                for n, c in Counter(names).items() if c > 1]
        common_a = list(dict.fromkeys(n for n in na if n in by_b))          # once each, so a repeated name is not an
        common_b = list(dict.fromkeys(n for n in nb if n in set(na)))       # order change and the lists are equal sets
        if common_a != common_b:
            k = next(i for i, (x, y) in enumerate(zip(common_a, common_b)) if x != y)
            out.append(f"order: the members come in a different order (first at position {k}: "
                       f"{common_a[k]} vs {common_b[k]})")
        for x in ia:
            y = by_b.get(x.filename)
            if y is None:
                continue
            same_bytes = x.CRC == y.CRC and x.file_size == y.file_size and za.read(x) == zb.read(y)
            if not same_bytes:
                out.append(f"{x.filename}: bytes differ")
            out += [f"{x.filename}: {f} {_show(f, getattr(x, f))} vs {_show(f, getattr(y, f))}"
                    for f in META if getattr(x, f) != getattr(y, f)]
            if same_bytes and x.compress_type == y.compress_type and _raw(za, x) != _raw(zb, y):
                out.append(f"{x.filename}: compressed bytes differ (same content)")
    if not out and Path(a).read_bytes() != Path(b).read_bytes():
        out.append("the zip files differ outside their members (headers, extra fields, central directory or comment)")
    return out


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# ---- building ------------------------------------------------------------------------------------------------------
def git(*args: str, cwd: Path = REPO) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def steps(node_modules: Path | None) -> list[tuple[str, list[str], str]]:
    """(label, command, folder) in release.yml's order; the wheel step's -o is added by build()."""
    npm = [] if node_modules else [("npm ci", ["npm", "ci", "--prefer-offline", "--no-audit", "--no-fund"], "web")]
    return [*npm,
            ("npm run build", ["npm", "run", "build"], "web"),
            ("the manual", ["uv", "run", "--locked", "--only-group", "docs", "mkdocs", "build", "--strict",
                            "-f", "manual/mkdocs.yml"], "."),
            ("write_build.py", [sys.executable, "tools/release/write_build.py"], "."),
            ("notices wheel", ["uv", "run", "--locked", "--extra", "geo", "--extra", "server", "python",
                               "tools/release/licences.py", "notices", "wheel"], "."),
            ("uv build --wheel", ["uv", "build", "--wheel"], ".")]


def environment(epoch: str) -> dict[str, str]:
    """Every step's environment: this one, without an outside virtualenv, and SOURCE_DATE_EPOCH set to the commit's
    time, as release.yml sets it for the whole job (MkDocs otherwise writes the build's date and time into the manual,
    hatchling its own fixed 2020 date into the wheel's zip entries)."""
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}
    return {**env, "SOURCE_DATE_EPOCH": epoch}


def build(tree: Path, out: Path, epoch: str, node_modules: Path | None, log: Path) -> Path:
    """Build the wheel in the worktree `tree` into the empty folder `out`; the steps' output goes to `log`."""
    env = environment(epoch)
    if node_modules:
        (tree / "web" / "node_modules").symlink_to(node_modules.resolve(), target_is_directory=True)
    with log.open("w", encoding="utf-8") as f:
        for label, cmd, where in steps(node_modules):
            if label == "uv build --wheel":
                cmd = [*cmd, "-o", str(out)]
            cmd = [shutil.which(cmd[0]) or cmd[0], *cmd[1:]]       # npm is npm.cmd on Windows: run what which() found
            t = time.monotonic()
            f.write(f"\n$ {' '.join(cmd)}   (in {where})\n")
            f.flush()
            r = subprocess.run(cmd, cwd=tree / where, stdout=f, stderr=subprocess.STDOUT, check=False, env=env)
            print(f"  {label}: {time.monotonic() - t:.0f} s", flush=True)
            if r.returncode != 0:
                f.flush()
                tail = "".join(log.read_text(encoding="utf-8").splitlines(True)[-30:])
                raise SystemExit(f"{label} failed in {tree} (exit {r.returncode}); the end of {log}:\n{tail}")
    wheels = sorted(out.glob("*.whl"))
    if len(wheels) != 1:
        raise SystemExit(f"uv build left {len(wheels)} wheels in {out}")
    return wheels[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("commit", nargs="?", default="HEAD", help="the commit to rebuild (default HEAD)")
    ap.add_argument("--against", type=Path, help="a wheel already built from that commit (release.yml's)")
    ap.add_argument("--node-modules", type=Path,
                    help="link this web/node_modules instead of running npm ci (a quick look: see above)")
    ap.add_argument("--out", type=Path, help="copy the two rebuilt wheels here (as a/ and b/)")
    args = ap.parse_args(argv)
    for tool in ("git", "uv", "npm"):                   # --node-modules replaces npm ci, not npm run build
        if shutil.which(tool) is None:
            raise SystemExit(f"{tool} is not on PATH")
    commit = git("rev-parse", "--verify", f"{args.commit}^{{commit}}")
    epoch = git("show", "-s", "--format=%ct", commit)
    print(f"rebuilding {commit[:12]} twice (SOURCE_DATE_EPOCH={epoch})", flush=True)
    tmp = Path(tempfile.mkdtemp(prefix="anora-rebuild-"))
    trees: list[Path] = []
    wheels: dict[str, Path] = {}
    try:
        for name in ("a", "b"):
            tree = tmp / name / "anora"
            git("worktree", "add", "--detach", str(tree), commit)
            trees.append(tree)
            print(f"build {name}: {tree}", flush=True)
            wheels[name] = build(tree, tmp / f"{name}-dist", epoch, args.node_modules, tmp / f"{name}.log")
        if args.against:
            wheels["release"] = args.against.resolve()
        for name, w in wheels.items():
            print(f"{sha256(w)}  {name}: {w.name}, {w.stat().st_size} bytes")
        if args.out:
            for name in ("a", "b"):
                (args.out / name).mkdir(parents=True, exist_ok=True)
                shutil.copy2(wheels[name], args.out / name / wheels[name].name)
        bad = 0
        for other in [n for n in wheels if n != "a"]:
            if sha256(wheels["a"]) == sha256(wheels[other]):
                continue
            bad += 1
            diffs = zip_differences(wheels["a"], wheels[other])
            print(f"a and {other} differ ({len(diffs)} differences):")
            for d in diffs:
                print(f"  {d}")
        print("the same SHA-256" if not bad else "NOT the same SHA-256")
        return 1 if bad else 0
    finally:
        for tree in trees:
            subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=REPO, capture_output=True,
                           check=False)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
