"""Blinding in one place (docs/SPEC_WORKBENCH.md, section 7 B): Project.layer, Project.test, Project.code and
Project.run_local refuse a variable the plan blinds, so the scripting API and the command line are refused by the
same code as the app (before, only the server's Blind middleware refused them)."""
from __future__ import annotations

import shutil

import pytest
import synthetic_project as sp
from test_server_analysis import make

import anora
from anora import cli
from anora.analysis import prereg as pr
from anora.analysis.context import project_context_for
from anora.api import Refused


@pytest.fixture(scope="module")
def analysed(tmp_path_factory):
    return make(tmp_path_factory.mktemp("wb") / "p")


@pytest.fixture
def blinded(analysed, tmp_path):
    """A copy with one test logged, then a plan with blind = true whose outcome is welfare."""
    b = tmp_path / "p"
    shutil.copytree(analysed, b)
    p = anora.open(b)
    e = p.test(sp.spec())
    pr.draft(b, title="T", blind=True)
    pr.add_test(b, project_context_for(b), sp.spec())
    return b, p, e


def test_the_api_refuses_a_blinded_variable(blinded):
    _, p, e = blinded
    with pytest.raises(Refused, match="welfare is blinded"):
        p.layer("welfare", "welfare", 2)
    assert p.layer("welfare", "lights", 2).notna().sum() == 36          # the dataset's other column stays open
    with pytest.raises(Refused, match="welfare is blinded"):
        p.test(sp.spec())
    with pytest.raises(Refused, match="welfare is blinded"):      # a composite holding it
        p.test(sp.spec(y={"key": "composite", "tf": "none"}, composite=["welfare", "lights"], c=[]))
    for call in (lambda: p.code(e["id"], "python"), lambda: p.run_local(e["id"], "python")):
        with pytest.raises(Refused, match="welfare is blinded"):
            call()
    n = len(p.log())
    ok = p.test(sp.spec(y={"key": "lights", "tf": "none"}, c=[]))          # nothing blinded in it
    assert "error" not in ok and len(p.log()) == n + 1
    assert "lights" in p.code(ok["id"], "python")


def test_the_command_line_refuses_it_too(blinded, capsys):
    b, _, e = blinded
    assert cli.main(["run", str(e["id"]), "--lang", "python", "--project", str(b)]) == cli.EXIT_ERROR
    assert "welfare is blinded" in capsys.readouterr().err
    assert not (b / "analyses" / "runs" / f"{e['id']}_python.json").exists()
