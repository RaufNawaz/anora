"""Anora's own R runs install nothing unasked (PLAN_1_0 A13): with a fake Rscript that says sandwich and lmtest are
missing and records every call, `run_local` and `anora verify` refuse in words that say how to install them, the
generated script is never started, no install.packages call reaches R, and GET /api/tools lists the two as missing.
The generated script keeps its own install.packages line (tests/parity/test_codegen_text.py)."""
from __future__ import annotations

import json
import os
import shutil
import sys

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, make

from anora import cli
from anora.analysis import jobs as jb
from anora.analysis.context import project_context_for
from anora.analysis.log import run_and_log
from anora.codegen import runlocal
from anora.export import build_package
from anora.server.app import create_app

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the fake Rscript is a POSIX script")

WANT = ('R is missing sandwich, lmtest. Anora installs nothing without your yes. To install them yourself, run in R: '
        'install.packages(c("sandwich", "lmtest"))')
FAKE = """#!{python}
import json, sys
with open({calls!r}, "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
args = sys.argv[1:]
if args[:1] == ["--version"]:
    print("Rscript (R) version 4.4.1 (2024-06-14)")
elif args[:1] == ["-e"] and "requireNamespace" in args[1]:
    print("sandwich")
    print("lmtest")
"""


@pytest.fixture
def fake_r(tmp_path, monkeypatch):
    calls = tmp_path / "calls.jsonl"
    exe = tmp_path / "bin" / "Rscript"
    exe.parent.mkdir()
    exe.write_text(FAKE.format(python=sys.executable, calls=str(calls)))
    exe.chmod(0o755)
    monkeypatch.setenv("ANORA_RSCRIPT", str(exe))

    def seen():
        return [json.loads(x) for x in calls.read_text().splitlines()] if calls.is_file() else []
    return exe, seen


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "p"
    shutil.copytree(make(tmp_path / "built"), r)
    run_and_log(r, project_context_for(r), sp.spec())
    return r


def never_ran_or_installed(seen):
    assert seen(), "the fake Rscript was never asked"
    for args in seen():
        assert not any(a.endswith((".R", ".r")) for a in args), args        # the generated script never started
        assert not any("install.packages" in a for a in args), args


def test_run_local_refuses_and_says_how_to_install(root, fake_r):
    _, seen = fake_r
    from anora.analysis.log import read_log
    res = jb.run_local(root, jb.ContextCache(root).get()[0], read_log(root)[0], "r")
    assert res["ok"] is False and res["error"] == WANT
    assert res["program"] == {"name": "R", "version": "4.4.1", "edition": None}
    never_ran_or_installed(seen)
    assert "install.packages" in runlocal.r_code(project_context_for(root), read_log(root)[0])   # the script's own


def test_anora_verify_refuses_too(root, fake_r, capsys):
    _, seen = fake_r
    pkg = build_package(root, root.parent / "pkg", include=("code", "results"))
    assert cli.main(["verify", str(pkg), "--lang", "r"]) == cli.EXIT_FAIL
    out = capsys.readouterr().out
    assert WANT in out
    never_ran_or_installed(seen)


def test_the_tools_route_lists_the_two_as_missing(root, fake_r):
    client = TestClient(create_app(root), base_url=BASE)
    r = client.get("/api/tools").json()["r"]
    assert r["found"] is True and r["packages"] == ["sandwich", "lmtest"] and r["missing"] == ["sandwich", "lmtest"]
    never_ran_or_installed(fake_r[1])


def test_the_refusal_for_one_package():
    assert runlocal.r_refusal(("lmtest",)) == ('R is missing lmtest. Anora installs nothing without your yes. To install it yourself, '
                                               'run in R: install.packages("lmtest")')
    assert os.linesep not in runlocal.r_refusal(("a", "b"))
