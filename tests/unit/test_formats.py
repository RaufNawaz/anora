"""Every saved project format keeps opening (PLAN_1_0 P5; docs/VISION_1_0.md: "Every 1.x opens every earlier 1.x
project, tested on fixture projects saved by each release").

tests/formats/<version>/ holds the projects `tools/release/save_format_fixture.py <version>` saved with that release,
and fixtures.json naming each one's format, the test to rerun and its size. On a temporary copy of each, this build
opens it writable with the format it was saved in, reads the log, verifies the chain as `anora log verify` does,
rebuilds build/ and reruns one logged test in Python, which must agree with the logged result as `anora run` judges
it (runlocal.compare: relative 1e-6). A copy whose anora.toml says a format above this build's opens read-only
(PLAN_1_0 A15): read, not refused, and not rewritten."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from anora import __version__, cli
from anora import project as proj
from anora.analysis import log as lg
from anora.analysis.verify_log import verify

FORMATS = Path(__file__).resolve().parents[1] / "formats"
VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-[0-9A-Za-z.]+)?$")


def releases() -> list[Path]:
    """Every tests/formats/<version>/ folder."""
    return sorted(p for p in FORMATS.iterdir() if p.is_dir()) if FORMATS.is_dir() else []


def cases() -> list[tuple[Path, dict]]:
    """(project folder, its entry in fixtures.json) for every fixture of every release."""
    out = []
    for rel in releases():
        meta = json.loads((rel / "fixtures.json").read_text(encoding="utf-8"))
        out += [(rel / name, m) for name, m in sorted(meta["projects"].items())]
    return out


CASES = cases()


def restore_sources(root: Path) -> None:
    """Put back each file sources.tsv records that the fixture does not hold where it records it (the downloads in
    build/sources/ are never saved), from a file in the project with the SHA-256 it records."""
    by_hash: dict[str, Path] = {}
    for f in sorted(root.rglob("*")):
        if f.is_file() and "build" not in f.relative_to(root).parts:
            by_hash.setdefault(hashlib.sha256(f.read_bytes()).hexdigest(), f)
    for row in proj.read_sources(proj.load(root)):
        dest = row.path
        if not dest.is_file():
            assert row.sha256 in by_hash, f"{row.path}: no file in the fixture has SHA-256 {row.sha256}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(by_hash[row.sha256], dest)


def files(root: Path) -> dict[str, bytes]:
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in sorted(root.rglob("*")) if f.is_file()}


def test_there_are_fixtures_of_both_formats_this_build_writes():
    assert CASES, "no fixture under tests/formats/ (tools/release/save_format_fixture.py writes them)"
    assert {m["format_version"] for _, m in CASES} >= {proj.NEW_FORMAT, proj.FORMAT_VERSION}


def test_every_release_folder_is_a_version_no_newer_than_this_build():
    """A release saves its fixture before its tag (the release job checks), so the newest folder is this version or
    one before it, never one from the future."""
    def key(v: str) -> tuple:
        m = VERSION.match(v)
        assert m, f"tests/formats/{v}: not a version"
        return tuple(int(x) for x in m.groups())
    assert all(key(rel.name) <= key(__version__) for rel in releases())


@pytest.mark.parametrize(("folder", "meta"), CASES, ids=[f"{f.parent.name}/{f.name}" for f, _ in CASES])
def test_each_saved_project_opens_verifies_and_reruns_with_this_build(folder, meta, tmp_path, capsys):
    root = tmp_path / folder.name
    shutil.copytree(folder, root)
    p = proj.load(root)
    assert p.format_version == meta["format_version"]
    assert p.read_only is None
    log = lg.read_log(root)
    assert meta["rerun"] in [e["id"] for e in log]
    ok, out = verify(root / lg.LOG)
    assert ok, out
    assert cli.main(["log", "verify", "--project", str(root)]) == cli.EXIT_OK
    restore_sources(root)
    cli.main(["rebuild", "--project", str(root)])       # the sample's survey waits on a person's match, so it fails
    capsys.readouterr()
    assert cli.main(["run", meta["rerun"], "--lang", "python", "--project", str(root)]) == cli.EXIT_OK, \
        capsys.readouterr().out
    rerun = lg.events(root, "rerun")[-1]
    assert rerun["of"] == meta["rerun"] and rerun["ok"] is True
    assert verify(root / lg.LOG)[0]                     # the rerun's event chains on as any line does


NEWEST = sorted(CASES, key=lambda c: (c[1]["format_version"], c[0].parent.name))[-1:]   # the newest format saved


@pytest.mark.parametrize(("folder", "meta"), NEWEST, ids=[f"{f.parent.name}/{f.name}" for f, _ in NEWEST])
def test_a_format_above_this_builds_opens_read_only_and_nothing_is_rewritten(folder, meta, tmp_path, capsys):
    root = tmp_path / folder.name
    shutil.copytree(folder, root)
    toml = root / proj.TOML_NAME
    newer = proj.FORMAT_VERSION + 1
    text, n = re.subn(r"(?m)^format_version = \d+$", f"format_version = {newer}", toml.read_text(encoding="utf-8"))
    assert n == 1
    toml.write_text(text, encoding="utf-8", newline="\n")
    before = files(root)
    p = proj.load(root)
    assert p.format_version == newer and f"format {newer}" in p.read_only
    assert lg.read_log(root)
    assert cli.main(["status", "--project", str(root)]) == cli.EXIT_OK
    assert cli.main(["log", "verify", "--project", str(root)]) == cli.EXIT_OK
    capsys.readouterr()
    assert cli.main(["run", meta["rerun"], "--lang", "python", "--project", str(root)]) != cli.EXIT_OK
    assert "opens the project read-only" in capsys.readouterr().err
    with pytest.raises(proj.ProjectError, match="read-only"):
        p.save()
    assert files(root) == before


def test_the_release_job_asks_for_committed_fixtures_only_on_a_tag():
    """A run of release.yml by hand on main, whose version has no fixtures yet, builds without failing; a tag fails
    without them, and the fixtures are tested on every run."""
    text = (FORMATS.parents[1] / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    steps = re.split(r"\n      - ", text)
    check = [s for s in steps if "save_format_fixture.py" in s and "--check" in s]
    test = [s for s in steps if "tests/unit/test_formats.py" in s]
    assert len(check) == 1 and "if: github.ref_type == 'tag'" in check[0]
    assert len(test) == 1 and "if:" not in test[0]
