#!/usr/bin/env python3
"""A release's format fixtures (docs/PLAN_1_0.md P5; docs/SPEC_PHASE_0_1.md section 3, "Format fixtures").

Writes tests/formats/<version>/, which tests/unit/test_formats.py opens with every later build:

  sample/        the sample `anora demo` writes (format 1: a made-up country, CC0 1.0, no network)
  merged/        the sample after two git branches each logged a test and git merged them through Anora's log
                 merge driver, then `anora log merge-driver --install` raised the project to format 2, as a person
                 does after a merge (tests/unit/test_log_merge.py's 0.4 gate, the same steps)
  fixtures.json  each project's format, the test test_formats.py reruns, and its files and bytes

Only what a project tracks is kept: build/ (downloads and everything rebuilt from them), package/ (the replication
package, rebuilt by `anora export`) and .git/ are left out, so each fixture is a few hundred KB. Nothing in it comes
from Pakistan, GADM or any real place: the sample's country and data are made up. A fixture once committed is kept
for every 1.x and never saved again: this refuses a folder that exists.

Usage, from the repository root:
    python tools/release/save_format_fixture.py 0.1.0-dev            # write tests/formats/0.1.0-dev/
    python tools/release/save_format_fixture.py 0.1.0 --check        # the release job, on a tag: 0 when it is there; else
                                                                     # write it, say to commit it, and exit 1
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

LEFT_OUT = ("build", "package", ".git")          # top-level folders a fixture never holds
SAMPLE_RERUN = "sample-1"
# One test on each branch, by two made-up co-authors; associations only, as every logged statement.
BRANCHES = (("ana", "Districts with more clinics per 10,000 people have higher welfare, classical SE.",
             "welfare", "clinics_per_10k", "+", {"se": "classical"}),
            ("ben", "Districts with more people have more clinics per 10,000 people.",
             "clinics_per_10k", "population", "+", {}))
MERGED_RERUN = "ben-1"                           # the test that came in through the merge
PROJECTS = (("sample", SAMPLE_RERUN, "the sample `anora demo` writes"),
            ("merged", MERGED_RERUN,
             "the sample after two git branches each logged a test and were merged through the log's merge driver"))


def git(root: Path, *args: str) -> str:
    """git in root with a fixed identity and no signing; the output, or CalledProcessError."""
    return subprocess.run(["git", "-c", "user.name=format fixture", "-c", "user.email=fixture@example.org",
                           "-c", "commit.gpgsign=false", *args], cwd=root, check=True, capture_output=True,
                          encoding="utf-8").stdout


def log_test(root: Path, who: str, statement: str, y: str, x: str, sign: str, kw: dict) -> str:
    """Log one test as who and commit it; its id."""
    from anora.api import Project
    from anora.author import fixed
    with fixed(who):
        e = Project(root).test(statement, y, x, sign, **kw)
    if e.get("error"):
        raise SystemExit(f"{who}'s test did not run: {e['error']}")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", f"{who}'s test")
    return e["id"]


def merged(sample: Path, root: Path) -> None:
    """The sample copied to root, two branches each logging a test, merged by git through the driver, format 2."""
    from anora import project as proj
    from anora.analysis import merge
    shutil.copytree(sample, root)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "format fixture")     # the merge line's `by`, as the driver reads it from git
    merge.install(root)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "the sample")
    git(root, "checkout", "-q", "-b", BRANCHES[1][0])
    log_test(root, *BRANCHES[1])
    git(root, "checkout", "-q", "main")
    log_test(root, *BRANCHES[0])
    out = git(root, "merge", "--no-edit", BRANCHES[1][0])
    merge.install(root)                                  # what the driver says to run once git is done
    git(root, "commit", "-q", "-am", "format 2")
    p = proj.load(root)
    if p.format_version != 2 or proj.TOML_NAME not in git(root, "show", "--name-only", "HEAD"):
        raise SystemExit(f"the merge did not make a format 2 project:\n{out}")


def copy_tracked(src: Path, dest: Path) -> dict:
    """src without LEFT_OUT, written to dest; its file count and bytes."""
    shutil.copytree(src, dest, ignore=lambda d, names: [n for n in names if Path(d) == src and n in LEFT_OUT])
    sizes = [f.stat().st_size for f in dest.rglob("*") if f.is_file()]
    return {"files": len(sizes), "bytes": sum(sizes)}


def save(version: str, out: Path) -> dict:
    """Write out/<version>/ (sample, merged, fixtures.json); fixtures.json's content."""
    from anora import __version__, sample
    from anora import project as proj
    dest = out / version
    with tempfile.TemporaryDirectory(prefix="anora-formats-") as tmp:
        t = Path(tmp)
        os.environ["ANORA_SETTINGS_DIR"] = str(t / "settings")   # no initials or settings of the person running it
        # git runs the merge driver as `python -m anora.cli`: the same Anora as this, from this tree
        os.environ["PYTHONPATH"] = os.pathsep.join(x for x in (str(ROOT / "src"), os.environ.get("PYTHONPATH")) if x)
        print(f"Writing the sample (anora demo) with Anora {__version__} ...", flush=True)
        with contextlib.redirect_stdout(io.StringIO()):         # the frame's and the package's own reports
            sample.build(t / "sample", say=lambda m: None)
        print("Two branches, each logging a test, merged by git through the log's merge driver ...", flush=True)
        merged(t / "sample", t / "merged")
        dest.mkdir(parents=True)
        projects = {}
        for name, rerun, what in PROJECTS:
            size = copy_tracked(t / name, dest / name)
            projects[name] = {"format_version": proj.load(dest / name).format_version, "rerun": rerun,
                              "what": what, **size}
    meta = {"anora": __version__, "saved_by": "tools/release/save_format_fixture.py", "projects": projects,
            "bytes": sum(p["bytes"] for p in projects.values())}
    (dest / "fixtures.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8", newline="\n")
    return meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("version", help="the release's version, as src/anora/__init__.py says it (e.g. 0.1.0-dev)")
    ap.add_argument("--out", type=Path, default=ROOT / "tests" / "formats", help="default: tests/formats")
    ap.add_argument("--check", action="store_true",
                    help="exit 0 when <out>/<version>/ is there; else write it and exit 1 (commit it, then tag again)")
    a = ap.parse_args(argv)
    dest = a.out / a.version
    if (dest / "fixtures.json").is_file():
        if a.check:
            print(f"{dest} is there (format fixtures of {a.version}).")
            return 0
        raise SystemExit(f"{dest} exists; a release's fixtures are saved once and kept for every 1.x")
    if dest.exists():
        raise SystemExit(f"{dest} exists without fixtures.json; remove it to save the fixtures again")
    meta = save(a.version, a.out)
    for name, p in meta["projects"].items():
        print(f"  {dest / name}: format {p['format_version']}, {p['files']} files, {p['bytes']:,} bytes")
    print(f"  {meta['bytes']:,} bytes in all")
    if a.check:
        print(f"::error::the format fixtures of {a.version} were not committed: run "
              f"`python tools/release/save_format_fixture.py {a.version}`, commit tests/formats/{a.version}/ and "
              "tag again (PLAN_1_0 P5)")
        return 1
    print(f"Commit tests/formats/{a.version}/; tests/unit/test_formats.py opens it with every later build.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
