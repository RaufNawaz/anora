"""Referee rounds (anora.analysis.rounds, anora.paper.rounds_report, /api/rounds, `anora round`): one round open
at a time, requests numbered within it, answers that must name logged tests, tests labelled with the round they
were run in, BH within each round and across all, the response table, and the chain left intact."""
from __future__ import annotations

import json
import shutil

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make, wait

from anora import cli
from anora.analysis import log as lg
from anora.analysis import rounds as rd
from anora.analysis.context import project_context_for
from anora.analysis.verify_log import verify
from anora.paper import rounds_report
from anora.server.app import create_app


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("rounds"))


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    return r


def test_a_round_from_open_to_report(root):
    ctx = project_context_for(root)
    before = lg.run_and_log(root, ctx, sp.spec())
    with pytest.raises(rd.RoundState):
        rd.add_request(root, "anything")
    assert rd.open_round(root, "Referee 2, first round")["round"] == "R1"
    with pytest.raises(rd.RoundState, match="still open"):
        rd.open_round(root, "another")
    assert rd.add_request(root, "Use classical standard errors")["request"] == "R1.1"
    assert rd.add_request(root, "Drop the control")["request"] == "R1.2"
    a = lg.run_and_log(root, ctx, sp.spec(se="classical"))
    b = lg.run_and_log(root, ctx, sp.spec(c=[]))
    with pytest.raises(rd.RoundError, match="not in the analysis log"):
        rd.answer(root, "R1.1", ["nobody-9"])
    with pytest.raises(rd.RoundError, match="at least one test"):
        rd.answer(root, "R1.2", [])
    rd.answer(root, "R1.1", [a["id"]], "Classical errors are smaller; the sign holds.")
    rd.answer(root, "R1.2", [b["id"]])
    rd.close_round(root)
    after = lg.run_and_log(root, ctx, sp.spec(weights="knn"))

    st = rd.state(root)
    assert st["open"] is None and st["rounds"][0]["tests"] == [a["id"], b["id"]]
    labs = rd.labels(root)
    assert json.dumps(before["id"]) not in labs and json.dumps(after["id"]) not in labs
    fam = rd.families(root)
    assert fam["R1"]["m"] == 2 and fam["all"]["m"] >= 2
    md = rounds_report.render(root, "md")
    assert "## R1: Referee 2, first round" in md and "R1.1" in md and "Classical errors are smaller" in md
    assert f"#{a['id']}" in md and "BH p, this round" in md
    assert "\\begin{longtable}" in rounds_report.render(root, "tex")
    assert verify(root / lg.LOG)[0]


def test_server(root, tmp_path):
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/rounds").json() == {"rounds": [], "open": None}
        assert c.post("/api/rounds/close", headers=W).status_code == 409
        assert c.post("/api/rounds", headers=W, json={"title": "R"}).json()["round"] == "R1"
        assert c.post("/api/rounds", headers=W, json={"title": "again"}).status_code == 409
        q = c.post("/api/rounds/requests", headers=W, json={"text": "More controls"}).json()
        assert q["request"] == "R1.1"
        r = c.post("/api/conjectures", headers=W, json=sp.spec())
        tid = wait(c, r.json()["job"])["result"]["id"]
        assert c.post("/api/rounds/requests/R1.1/answer", headers=W, json={"tests": ["x y"]}).status_code == 422
        assert c.post("/api/rounds/requests/R1.1/answer", headers=W, json={"tests": [tid]}).status_code == 200
        assert [e["round"] for e in c.get("/api/analyses").json()["entries"]] == ["R1"]
        rep = c.get("/api/rounds/report?format=md")
        assert rep.status_code == 200 and "More controls" in rep.text


def test_cli(root, capsys):
    run = lambda *a: cli.main(["round", *a, "--project", str(root)])
    assert run("open", "--title", "Editor") == 0
    assert run("request", "Say more about the data") == 0
    assert run("answer", "R1.1", "--note", "Section 2 now describes the sources.") == 0
    assert run("close") == 0
    assert run("show") == 0 and "R1.1: Say more about the data -> answered by a note" in capsys.readouterr().out
    assert run("report") == 0 and "Section 2 now describes the sources." in capsys.readouterr().out
    assert run("close") == 2


def test_the_package_carries_the_response_table(root, tmp_path):
    from anora.export import build_package
    rd.open_round(root, "Referee 1")
    rd.add_request(root, "Classical errors")
    e = lg.run_and_log(root, project_context_for(root), sp.spec(se="classical"))
    rd.answer(root, "R1.1", [e["id"]])
    out = build_package(root, tmp_path / "pkg")
    assert "Classical errors" in (out / "paper" / "rounds_report.md").read_text(encoding="utf-8")
    assert (out / "paper" / "rounds_report.tex").is_file()
