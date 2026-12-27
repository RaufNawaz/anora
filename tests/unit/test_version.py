"""The version (PLAN_1_0 A2): one string, `__version__` in src/anora/__init__.py, which the wheel takes
(pyproject's dynamic version), web/package.json repeats and CHANGELOG.md heads; `anora --version` prints
it with the commit and the first 12 hex of uv.lock's SHA-256 from the release job's anora/_build.py,
or "from a checkout" without one."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tomllib
import types
import zipfile
from pathlib import Path

import pytest
from packaging.version import Version

import anora
from anora import buildinfo, cli

REPO = Path(__file__).resolve().parents[2]


def test_one_version_everywhere():
    v = anora.__version__
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" not in pyproject["project"] and "version" in pyproject["project"]["dynamic"]
    assert pyproject["tool"]["hatch"]["version"]["path"] == "src/anora/__init__.py"
    assert json.loads((REPO / "web" / "package.json").read_text(encoding="utf-8"))["version"] == v
    first = re.search(r"^## (\S+)", (REPO / "CHANGELOG.md").read_text(encoding="utf-8"), re.MULTILINE)
    assert first and first.group(1) == v


def test_the_version_is_semver_and_pep_440():
    v = anora.__version__
    assert re.fullmatch(r"0\.\d+\.\d+(-[0-9A-Za-z.]+)?", v), "SemVer, 0.x while formats may change (npm reads it)"
    assert Version(v).major == 0                     # hatchling and pip read it too (0.1.0-dev is 0.1.0.dev0)


def test_build_file_is_never_committed():
    assert "src/anora/_build.py" in (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()


def test_version_from_a_checkout(capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "anora._build", None)       # as in a checkout: no _build.py
    assert buildinfo.build_info() == {"version": anora.__version__, "commit": None, "lock": None}
    assert cli.main(["--version"]) == 0
    assert capsys.readouterr().out == f"anora {anora.__version__} (from a checkout)\n"


def test_version_from_a_release_build(capsys, monkeypatch):
    built = types.SimpleNamespace(COMMIT="0123456789abcdef0123456789abcdef01234567", LOCK="ab" * 32)
    monkeypatch.setitem(sys.modules, "anora._build", built)
    assert buildinfo.build_info() == {"version": anora.__version__, "commit": built.COMMIT, "lock": built.LOCK}
    assert cli.main(["--version"]) == 0
    assert capsys.readouterr().out == f"anora {anora.__version__} (commit 0123456789ab, lock abababababab)\n"


@pytest.mark.parametrize("argv", [["--version", "open"], ["open", "--help"]])
def test_version_and_help_still_exit_0(argv, capsys):
    assert cli.main(argv) == 0
    capsys.readouterr()


def test_the_release_build_file_goes_into_the_wheel():
    """.gitignore keeps _build.py out of git, and hatchling leaves gitignored files out of a wheel unless
    they are artifacts: without the entry every release would print "from a checkout"."""
    build = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["hatch"]["build"]
    assert "src/anora/_build.py" in build["artifacts"]


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not on PATH")
def test_a_wheel_built_with_build_file_holds_it(tmp_path):
    for name in ("pyproject.toml", ".gitignore", "hatch_build.py"):
        shutil.copy(REPO / name, tmp_path / name)
    (tmp_path / "web" / "dist").mkdir(parents=True)          # the build hook refuses a release wheel with no map
    (tmp_path / "web" / "dist" / "index.html").write_text("<!doctype html>", encoding="utf-8")
    (tmp_path / "manual" / "site").mkdir(parents=True)      # and one with no manual
    (tmp_path / "manual" / "site" / "index.html").write_text("<!doctype html>", encoding="utf-8")
    shutil.copytree(REPO / "src" / "anora", tmp_path / "src" / "anora",
                    ignore=shutil.ignore_patterns("__pycache__", "_build.py"))
    (tmp_path / "src" / "anora" / "_build.py").write_text('COMMIT = "0" * 40\nLOCK = "a" * 64\n', encoding="utf-8")
    notices = tmp_path / "build" / "licences" / "wheel"         # tools/release/licences.py notices wheel
    notices.mkdir(parents=True)
    for name in ("THIRD_PARTY_NOTICES.txt", "sbom.cdx.json"):
        (notices / name).write_text(name, encoding="utf-8")
    r = subprocess.run(["uv", "build", "--wheel", "--out-dir", str(tmp_path / "out"), str(tmp_path)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    (wheel,) = (tmp_path / "out").glob("anora-*.whl")
    names = zipfile.ZipFile(wheel).namelist()
    assert "anora/_build.py" in names
    assert "anora/web/index.html" in names
    assert "anora/manual/index.html" in names
    assert {"anora/THIRD_PARTY_NOTICES.txt", "anora/sbom.cdx.json"} <= set(names)
