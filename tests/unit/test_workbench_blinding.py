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


def test_a_conjecture_file_with_its_data_inline_is_not_read_while_blinded(analysed, tmp_path):
    # Written before the plan, with welfare's values inline (a composite); the plan then blinds welfare.
    from anora.workbench import Blinded, conjecture, files, set_language
    b = tmp_path / "p"
    shutil.copytree(analysed, b)
    rec = b / "recipes" / "shrines.toml"             # a composite takes indicators with a direction
    rec.write_text(rec.read_text(encoding="utf-8").replace('direction = ""', 'direction = "higher is better"'),
                   encoding="utf-8", newline="\n")
    set_language(b, "python")
    e = anora.open(b).test(sp.spec(y={"key": "lights", "tf": "none"}, c=[{"key": "composite", "tf": "none"}],
                                   composite=["welfare", "n_shrines"]))
    rel = conjecture.path_of(e["id"], "python")
    assert "anora: table" not in files.read(b, rel)["text"]
    pr.draft(b, title="T", blind=True)
    pr.add_test(b, project_context_for(b), sp.spec())
    with pytest.raises(Blinded, match="welfare"):
        files.read(b, rel)


def test_the_apps_generated_code_is_refused_for_a_blinded_test(blinded, tmp_path):
    from fastapi.testclient import TestClient
    from test_server_analysis import BASE

    from anora.server.app import create_app
    b, _, e = blinded
    with TestClient(create_app(b, web_dist=tmp_path), base_url=BASE) as c:
        r = c.get(f"/api/analyses/{e['id']}/code/python")
        assert r.status_code == 403 and "welfare" in r.json()["detail"], r.text


def test_an_exposure_is_a_variable_of_the_test_for_its_conjecture_file(blinded, monkeypatch):
    from anora.workbench import conjecture, set_language
    b, _, _ = blinded
    set_language(b, "python")
    monkeypatch.setattr(conjecture, "text", lambda *a: "ROWS = []  # the data inline\n")
    spec = sp.spec(y={"key": "n_shrines", "tf": "none"}, x=[{"key": "lights", "tf": "none", "sign": "+"}], c=[],
                   model="poisson", exposure="welfare")
    assert conjecture.write_for(b, None, {"id": "zz-9", "spec": spec}) is None
    assert conjecture.write_for(b, None, {"id": "zz-9", "spec": {**spec, "exposure": None}}) is not None


def test_a_composite_of_open_parts_stays_open_while_another_outcome_is_blinded(analysed, tmp_path):
    from fastapi.testclient import TestClient
    from test_server_analysis import BASE

    from anora.server.app import create_app
    b = tmp_path / "p"
    shutil.copytree(analysed, b)
    for name, old, new in (("shrines", 'direction = ""', 'direction = "higher is better"'),
                           ("welfare", 'label = "Night lights"', 'label = "Night lights"\ndirection = "higher is better"')):
        rec = b / "recipes" / f"{name}.toml"            # a composite takes indicators with a direction
        rec.write_text(rec.read_text(encoding="utf-8").replace(old, new), encoding="utf-8", newline="\n")
    p = anora.open(b)
    e = p.test(sp.spec(y={"key": "composite", "tf": "none"}, composite=["lights", "n_shrines"],
                       x=[{"key": "population", "tf": "log1p", "sign": "+"}], c=[]))
    assert "error" not in e, e
    assert pr.spec_keys(e["spec"]) == {"lights", "n_shrines", "population"}    # not the word "composite" itself
    pr.draft(b, title="T", blind=True)
    pr.add_test(b, project_context_for(b), sp.spec())       # welfare is blinded; the composite's parts are not
    assert p.lm(e["id"])["tests"] and p.code(e["id"], "python")
    with TestClient(create_app(b, web_dist=tmp_path), base_url=BASE) as c:
        for view in ("lm", "code/python"):
            r = c.get(f"/api/analyses/{e['id']}/{view}")
            assert r.status_code == 200, r.text
