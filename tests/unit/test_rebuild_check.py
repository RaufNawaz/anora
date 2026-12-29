"""tools/release/rebuild_check.py (PLAN_1_0 P6, the 1.0 gate's "every artefact ... rebuilt from its tag"): two wheels
built from one commit must be the same bytes, and when they are not, the check names what differs between the two
zips, member by member: its bytes, its zip metadata (date_time, external_attr, compress_type) or the members' order.
These tests build the zips by hand; the check itself (two worktrees, the release's build steps) is run by release.yml."""
from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import tomllib
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def _tool():
    spec = importlib.util.spec_from_file_location("rebuild_check", REPO / "tools" / "release" / "rebuild_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = _tool()
WHEN = (2026, 12, 29, 10, 0, 0)


def _zip(path: Path, members: list[tuple]) -> Path:
    """members: (name, data) or (name, data, {"date_time":..., "mode":..., "compress_type":...})."""
    with zipfile.ZipFile(path, "w") as z:
        for m in members:
            name, data, opts = (*m, {}) if len(m) == 2 else m
            info = zipfile.ZipInfo(name, date_time=opts.get("date_time", WHEN))
            info.external_attr = opts.get("mode", 0o644) << 16
            info.compress_type = opts.get("compress_type", zipfile.ZIP_DEFLATED)
            z.writestr(info, data)
    return path


BASE = [("anora/__init__.py", b"x = 1\n"), ("anora/web/index.html", b"<html></html>\n"), ("anora/run.sh", b"#!\n")]


def test_the_same_zip_twice_has_no_difference(tmp_path):
    a = _zip(tmp_path / "a.whl", BASE)
    b = _zip(tmp_path / "b.whl", BASE)
    assert a.read_bytes() == b.read_bytes()
    assert R.zip_differences(a, b) == []


def test_one_members_bytes_changed_names_that_member_only(tmp_path):
    a = _zip(tmp_path / "a.whl", BASE)
    b = _zip(tmp_path / "b.whl", [BASE[0], ("anora/web/index.html", b"<html> </html>\n"), BASE[2]])
    assert R.zip_differences(a, b) == ["anora/web/index.html: bytes differ"]


def test_only_an_mtime_changed_names_the_date_time(tmp_path):
    a = _zip(tmp_path / "a.whl", BASE)
    b = _zip(tmp_path / "b.whl", [BASE[0], (*BASE[1], {"date_time": (2026, 12, 29, 10, 0, 2)}), BASE[2]])
    assert R.zip_differences(a, b) == [
        "anora/web/index.html: date_time (2026, 12, 29, 10, 0, 0) vs (2026, 12, 29, 10, 0, 2)"]


def test_a_members_mode_changed_names_the_external_attr(tmp_path):
    a = _zip(tmp_path / "a.whl", BASE)
    b = _zip(tmp_path / "b.whl", [*BASE[:2], (*BASE[2], {"mode": 0o755})])
    assert R.zip_differences(a, b) == ["anora/run.sh: external_attr 0o644 vs 0o755"]


def test_a_members_compression_changed_names_the_compress_type(tmp_path):
    a = _zip(tmp_path / "a.whl", BASE)
    b = _zip(tmp_path / "b.whl", [(*BASE[0], {"compress_type": zipfile.ZIP_STORED}), *BASE[1:]])
    assert R.zip_differences(a, b) == ["anora/__init__.py: compress_type 8 vs 0"]


def test_members_in_a_different_order_say_so_and_nothing_else(tmp_path):
    a = _zip(tmp_path / "a.whl", BASE)
    b = _zip(tmp_path / "b.whl", [BASE[1], BASE[0], BASE[2]])
    assert R.zip_differences(a, b) == [
        "order: the members come in a different order (first at position 0: anora/__init__.py vs anora/web/index.html)"]


def test_a_member_in_one_zip_only_is_named(tmp_path):
    a = _zip(tmp_path / "a.whl", BASE)
    b = _zip(tmp_path / "b.whl", [*BASE, ("anora/extra.txt", b"")])
    assert R.zip_differences(a, b) == ["anora/extra.txt: only in the second"]


def test_equal_members_in_unequal_files_still_report_something(tmp_path):
    """Same names, bytes and metadata, but the files differ (here a zip comment): never an empty list for a mismatch."""
    a = _zip(tmp_path / "a.whl", BASE)
    b = _zip(tmp_path / "b.whl", BASE)
    with zipfile.ZipFile(b, "a") as z:
        z.comment = b"built on a Tuesday"
    assert a.read_bytes() != b.read_bytes()
    out = R.zip_differences(a, b)
    assert len(out) == 1 and out[0].startswith("the zip files differ outside their members")


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_a_member_twice_in_one_zip_is_named_with_its_count(tmp_path):
    """A build hook that adds a path twice: the two zips hold the same names, one of them repeated, so the order check
    (zip() stops at the shorter list) found no differing position and raised StopIteration instead of listing it."""
    a = _zip(tmp_path / "a.whl", BASE)
    b = _zip(tmp_path / "b.whl", [*BASE, BASE[2]])
    assert R.zip_differences(a, b) == ["anora/run.sh: appears 2 times in the second"]
    assert R.zip_differences(b, a) == ["anora/run.sh: appears 2 times in the first"]


def test_npm_is_needed_on_path_also_with_node_modules(monkeypatch):
    """--node-modules replaces npm ci only; npm run build still runs, so a missing npm stops the check before any
    worktree is made, with its own message rather than a FileNotFoundError from the first build step."""
    monkeypatch.setattr(R.shutil, "which", lambda name: None if name == "npm" else f"/bin/{name}")
    monkeypatch.setattr(R, "git", lambda *a, **k: pytest.fail("git ran before the PATH check"))
    with pytest.raises(SystemExit, match="npm is not on PATH"):
        R.main(["--node-modules", "web/node_modules"])


def test_each_step_runs_the_program_found_on_path(monkeypatch, tmp_path):
    """On Windows npm is npm.cmd, which subprocess.run without a shell does not find (CreateProcess adds .exe only),
    while shutil.which does (PATHEXT): build() runs what shutil.which found, so the pre-check and the steps agree."""
    found = {"npm": "C:/node/npm.CMD", "uv": "C:/uv/uv.EXE"}
    monkeypatch.setattr(R.shutil, "which", found.get)
    ran = []

    def run(cmd, **kw):
        ran.append(cmd)
        if "-o" in cmd:
            out = Path(cmd[cmd.index("-o") + 1])
            out.mkdir(parents=True)
            (out / "anora-1.0-py3-none-any.whl").write_bytes(b"")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(R.subprocess, "run", run)
    (tmp_path / "tree" / "web").mkdir(parents=True)
    R.build(tmp_path / "tree", tmp_path / "dist", "1700000000", None, tmp_path / "a.log")
    assert [c[0] for c in ran] == [found["npm"], found["npm"], found["uv"], R.sys.executable, found["uv"], found["uv"]]


def _pyproject() -> dict:
    return tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not on PATH")
def test_the_manual_built_twice_with_the_checks_environment_is_the_same_bytes(tmp_path):
    """MkDocs writes the build's time into the home page ("Build Date UTC", to the microsecond: the difference the
    first run of the check found) and the build's day into sitemap.xml.gz's gzip header, unless SOURCE_DATE_EPOCH is
    set; the check (and release.yml) set it to the commit's time for every step, so two builds of the manual, seconds
    or months apart, are the same bytes."""
    env = R.environment("1700000000")                          # 2023-11-14 22:13:20 UTC, not today
    sites = []
    for name in ("one", "two"):
        site = tmp_path / name
        r = subprocess.run(["uv", "run", "--isolated", "--no-project", "--with", _pyproject()["dependency-groups"]["docs"][0], "mkdocs", "build",
                            "--strict", "-q", "-f", "manual/mkdocs.yml", "-d", str(site)],
                           cwd=REPO, env=env, capture_output=True, text=True, check=False)
        assert r.returncode == 0, r.stderr
        sites.append(_tree(site))
    assert "index.html" in sites[0] and "sitemap.xml.gz" in sites[0]
    assert [k for k in sites[0] if sites[0][k] != sites[1].get(k)] == []
    assert int.from_bytes(sites[0]["sitemap.xml.gz"][4:8], "little") == 1699920000   # 2023-11-14 00:00 UTC
    assert b"Build Date UTC : 2023-11-14 22:13:20+00:00" in sites[0]["index.html"]


def test_the_release_job_dates_its_build_by_the_commit_and_rebuilds_the_wheel_it_publishes():
    """release.yml sets SOURCE_DATE_EPOCH to the commit's time before anything is built (the check builds with the same
    value, so the zip entries' dates and the manual's agree), and after building the wheel it runs the check on the
    commit against that wheel, on every run, tag or not."""
    text = (REPO / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    steps = re.split(r"\n      - ", text.split("\n    steps:\n", 1)[1])
    at = {k: next(i for i, s in enumerate(steps) if k in s)
          for k in ("actions/checkout", "SOURCE_DATE_EPOCH", "npm ci", "mkdocs build", "uv build --wheel",
                    "--against")}
    assert at["actions/checkout"] < at["SOURCE_DATE_EPOCH"] < at["npm ci"] < at["mkdocs build"] < at["uv build --wheel"]
    assert 'echo "SOURCE_DATE_EPOCH=$(git log -1 --format=%ct)" >> "$GITHUB_ENV"' in steps[at["SOURCE_DATE_EPOCH"]]
    check = steps[at["--against"]]
    assert at["--against"] == at["uv build --wheel"] + 1 and "if:" not in check
    assert 'python3 tools/release/rebuild_check.py "$GITHUB_SHA" --against "release/anora-$VERSION-py3-none-any.whl"' \
        in check
    names = [s.split("name: ", 1)[1].splitlines()[0] for s in steps if s.startswith("name: ")]
    assert names and not [n for n in names if ": " in n]               # an unquoted ': ' is not a plain YAML scalar


def test_the_wheels_build_backend_is_pinned_to_one_version():
    """hatchling writes its own version into the wheel (WHEEL's "Generator: hatchling 1.33.0"; 1.27.0 also wrote
    METADATA's Metadata-Version and Version differently), and `uv build` fetches the newest one that [build-system]
    allows, so a rebuild from a tag months later is the same bytes only with the version pinned there."""
    requires = _pyproject()["build-system"]["requires"]
    assert len(requires) == 1 and re.fullmatch(r"hatchling==\d+\.\d+\.\d+", requires[0]), requires
