"""The version (PLAN_1_0 A2): one string, `__version__` in src/anora/__init__.py, which the wheel takes
(pyproject's dynamic version), web/package.json repeats and CHANGELOG.md heads; `anora --version` prints
it with the commit and the first 12 hex of uv.lock's SHA-256 from the release job's anora/_build.py,
or "from a checkout" without one."""
from __future__ import annotations

import json
import re
import sys
import tomllib
import types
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
