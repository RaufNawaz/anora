"""Pre-registration (anora.analysis.prereg, anora.paper.prereg_report, anora.server.plan_routes, `anora plan`):
draft, seal into the hash chain, run, label planned / deviation / exploratory / pre-seal, amend, detect a hand
edit, report, export, and outcome blinding."""
from __future__ import annotations

import json
import shutil

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make, wait

from anora import cli
from anora.analysis import log as lg
from anora.analysis import prereg as pr
from anora.analysis.context import project_context_for
from anora.analysis.verify_log import verify
from anora.paper import prereg_report
from anora.server.app import create_app


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("prereg"))


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    return r


def planned(root, ctx):
    pr.draft(root, title="Shrines and welfare", authors="A. B.", known="We have not looked at welfare.")
    return pr.add_test(root, ctx, sp.spec(statement="More shrines, higher welfare."))


def test_draft_seal_run_and_labels(root):
    ctx = project_context_for(root)
    pre = lg.run_and_log(root, ctx, sp.spec(se="classical"))           # before the seal
    t = planned(root, ctx)
    assert t["id"] == "p1" and t["cuts"] == ctx.cuts_for(sp.FINE_KEY)
    with pytest.raises(pr.PlanError, match="same specification"):
        pr.add_test(root, ctx, sp.spec(statement="again"))
    with pytest.raises(pr.PlanState):
        pr.pending(root)                                                  # nothing is planned before the seal

    ev = pr.seal(root, ctx)
    assert ev["event"] == "plan-sealed" and ev["n_planned"] == 1
    assert ev["tests_before_seal"] | {"ids": None} == {"count": 1, "ids": None, "with_planned_outcome": 1, "identical_to_planned": 0}
    assert {d["key"] for d in ev["datasets_loaded"]} >= {"welfare"}
    st = pr.state(root)
    assert st["sealed"] and not st["modified"] and st["seal_hash"] == ev["hash"]
    with pytest.raises(pr.PlanState):
        pr.add_test(root, ctx, sp.spec(se="classical", statement="late"))
    assert verify(root / lg.LOG)[0]                                           # the event line keeps the chain intact

    todo, done = pr.pending(root)
    assert [x["id"] for x in todo] == ["p1"] and done == []
    e_plan = pr.run_one(root, ctx, todo[0])
    e_dev = lg.run_and_log(root, ctx, sp.spec(se="classical"))
    e_exp = lg.run_and_log(root, ctx, sp.spec(x=[{"key": "lights", "tf": "none", "sign": "+"}], c=[]))
    assert pr.pending(root) == ([], ["p1"])

    labs = pr.labels(root)
    status = {e["id"]: pr.label_of(labs, e)["status"] for e in lg.read_log(root)}
    assert status[pre["id"]] == "pre-seal" and status[e_plan["id"]] == "planned"
    assert status[e_dev["id"]] == "deviation" and status[e_exp["id"]] == "exploratory"
    assert pr.label_of(labs, e_dev)["differs"] == [{"field": "se", "planned": "hc1", "run": "classical"}]
    fam = pr.families(root)
    assert fam["planned"]["m"] == 1 and fam["all"]["m"] == 3        # the pre-seal run and the deviation: one hypothesis

    md = prereg_report.render(root, "md")
    assert "p1" in md and "deviation" in md.lower() and pr.CANNOT in md
    assert "\\begin" in prereg_report.render(root, "tex")


def test_hand_edit_and_amend(root):
    ctx = project_context_for(root)
    planned(root, ctx)
    first = pr.seal(root, ctx)
    path = root / pr.PLAN
    path.write_text(path.read_text(encoding="utf-8").replace('se = "hc1"', 'se = "classical"'), encoding="utf-8")
    assert pr.state(root)["modified"]
    with pytest.raises(pr.PlanState, match="no longer matches"):
        pr.pending(root)
    with pytest.raises(pr.PlanError, match="say why"):
        pr.amend(root, " ", ctx)
    ev = pr.amend(root, "HC1 is not defined with these fixed effects", ctx)
    assert ev["previous_sha256"] == first["plan_sha256"]
    assert ev["changes"]["changed"] == [{"id": "p1", "fields": [{"field": "se", "was": "hc1", "now": "classical"}]}]
    st = pr.state(root)
    assert not st["modified"] and st["amendments"] == 1 and st["seal_hash"] == first["hash"]
    with pytest.raises(pr.PlanState, match="nothing to amend"):
        pr.amend(root, "again", ctx)
    assert verify(root / lg.LOG)[0]


def test_plan_toml_round_trips_and_hash_ignores_format(root):
    ctx = project_context_for(root)
    planned(root, ctx)
    plan = pr.read_plan(root)
    assert pr.read_plan(root) == pr._normal(__import__("tomllib").loads(pr.to_toml(plan)))
    h = pr.plan_sha256(plan)
    (root / pr.PLAN).write_text("# a comment\n" + (root / pr.PLAN).read_text(encoding="utf-8"), encoding="utf-8")
    assert pr.plan_sha256(pr.read_plan(root)) == h
    with pytest.raises(pr.PlanError, match="bh_families"):
        pr._normal({"bh_families": ["planned"]})


def test_exports(root):
    with pytest.raises(pr.NoPlan):
        pr.export_osf(root)
    ctx = project_context_for(root)
    planned(root, ctx)
    assert "Not sealed yet" in pr.export_osf(root)
    pr.seal(root, ctx)
    osf = pr.export_osf(root)
    assert "## Knowledge of data" in osf and "We have not looked at welfare." in osf and "none is stated as causal" in osf
    j = json.loads(pr.export_json(root))
    assert j["plan_sha256"] == pr.state(root)["sealed_sha256"] and j["events"][0]["event"] == "plan-sealed"
    assert "plan" not in j["events"][0]


def test_server_blinding_and_plan_routes(root, tmp_path):
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/plan").json()["plan"] is None
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}]}
        r = c.put("/api/plan", headers=W, json=body)
        assert r.status_code == 200, r.text
        assert r.json()["state"]["blinded"] == ["welfare"]
        r = c.post("/api/conjectures", headers=W, json=sp.spec(se="classical"))
        assert r.status_code == 403 and "blinding" in r.json()["detail"]
        big = {"specs": [sp.spec(se="classical")], "pad": "x" * 1_100_000}        # too large to read: refused
        r = c.post("/api/analyses/rerun", headers=W, json=big)
        assert r.status_code == 403 and "cannot be checked" in r.json()["detail"]
        assert c.post("/api/plan/run", headers=W).status_code == 409             # not sealed
        bad = {**body, "tests": [{"statement": "s", "spec": sp.spec(unit="nowhere")}]}
        assert c.put("/api/plan", headers=W, json=bad).status_code == 422

        assert c.post("/api/plan/seal", headers=W).status_code == 200
        assert c.get("/api/plan").json()["state"]["blinded"] == []
        assert c.put("/api/plan", headers=W, json=body).status_code == 409
        jobs = c.post("/api/plan/run", headers=W).json()["jobs"]
        assert [j["plan_id"] for j in jobs] == ["p1"]
        assert wait(c, jobs[0]["job"])["state"] == "done"
        entries = c.get("/api/analyses").json()["entries"]
        assert [e["plan_status"] for e in entries] == ["planned"]
        assert c.get("/api/plan/report?format=md").status_code == 200
        r = c.get("/api/plan/export?format=osf")
        assert r.status_code == 200 and "preregistration_osf.md" in r.headers["content-disposition"]
        assert c.get("/api/plan/export?format=pdf").status_code == 422
        assert c.post("/api/analyses/rerun", headers=W, json=big).status_code != 403   # sealed: read as usual


def test_an_exposure_is_blinded_by_the_server_and_the_python_api(root, tmp_path):
    """A planned outcome used as another test's exposure is withheld on every path (prereg.spec_keys)."""
    import anora
    from anora.api import Refused
    ctx = project_context_for(root)
    pois = sp.spec(model="poisson", se="robust", y={"key": "n_shrines", "tf": "none"}, c=[], exposure="population",
                   x=[{"key": "lights", "tf": "none", "sign": "+"}])
    e = lg.run_and_log(root, ctx, pois)
    pr.draft(root, title="T", blind=True)
    pr.add_test(root, ctx, sp.spec(y={"key": "population", "tf": "none"}))
    assert pr.state(root)["blinded"] == ["population"]
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        r = c.get(f"/api/analyses/{e['id']}/units")
        assert r.status_code == 403 and "population" in r.json()["detail"]
        r = c.post("/api/conjectures", headers=W, json={**pois, "se": "classical"})
        assert r.status_code == 403 and "population" in r.json()["detail"]
    with pytest.raises(Refused, match="population"):
        anora.open(root).lm(e["id"])


def test_cli(root, tmp_path, capsys):
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(sp.spec(statement="More shrines, higher welfare.")), encoding="utf-8")
    run = lambda *a: cli.main(["plan", *a, "--project", str(root)])
    assert run("new", "--title", "T") == 0
    assert run("add", str(spec)) == 0
    assert run("seal") == 0
    assert run("run") == 0
    assert run("run") == 0 and "Every planned test has run" in capsys.readouterr().out
    out = tmp_path / "osf.md"
    assert run("export", "--format", "osf", "--out", str(out)) == 0 and out.is_file()
    (root / pr.PLAN).write_text((root / pr.PLAN).read_text(encoding="utf-8").replace('"T"', '"U"'), encoding="utf-8")
    assert run("show") == 1
    assert run("amend", "--reason", "retitled") == 0 and run("show") == 0


def test_package_and_appendix_carry_the_plan(root, tmp_path):
    from anora import paper
    from anora.export import build_package
    ctx = project_context_for(root)
    t = planned(root, ctx)
    pr.seal(root, ctx)
    pr.run_one(root, ctx, t)
    out = build_package(root, tmp_path / "pkg")
    assert (out / "results" / "plan.toml").read_bytes() == (root / pr.PLAN).read_bytes()
    assert "p1" in (out / "results" / "plan_report.md").read_text(encoding="utf-8")
    app = (out / "paper" / "appendix.md").read_text(encoding="utf-8")
    assert "planned (p1)" in app and "A plan of 1 test was sealed" in app
    assert set(paper.PLAN_FILES) <= {f.name for f in (out / "paper").iterdir()}


def test_a_planned_run_that_failed_is_still_pending(root, monkeypatch):
    ctx = project_context_for(root)
    planned(root, ctx)
    pr.seal(root, ctx)
    (t,), _ = pr.pending(root)
    monkeypatch.setattr(lg, "run_spec", lambda ctx, spec, u, full: {"unit": u, "error": "singular"})
    assert pr.run_one(root, ctx, t)["error"] == "singular"
    assert pr.pending(root) == ([t], [])                 # failed: not done, run it again
    monkeypatch.undo()
    pr.run_one(root, ctx, t)
    assert pr.pending(root) == ([], ["p1"])


def test_a_test_without_an_id_does_not_break_the_state(root):
    ctx = project_context_for(root)
    planned(root, ctx)
    path = root / pr.PLAN
    path.write_text(path.read_text(encoding="utf-8").replace('id = "p1"\n', ""), encoding="utf-8")
    pr.state(root)                                      # was a TypeError, so every /api request a 500


def test_an_amendment_never_reissues_a_removed_id(root):
    ctx = project_context_for(root)
    planned(root, ctx)
    pr.add_test(root, ctx, sp.spec(se="classical"), statement="The same, classical errors.")
    pr.seal(root, ctx)
    p1, p2 = sorted(pr.read_plan(root)["tests"], key=pr._order)
    pr.amend(root, "p2 dropped", ctx, {**pr.read_plan(root), "tests": [p1]})
    pr.amend(root, "back again", ctx, {**pr.read_plan(root), "tests": [p1, {**p2, "id": None}]})
    assert sorted(t["id"] for t in pr.read_plan(root)["tests"]) == ["p1", "p3"]     # p2 meant the dropped test


def test_osf_export_says_a_zero_sign_is_no_prediction(root):
    ctx = project_context_for(root)
    pr.draft(root, title="t")
    pr.add_test(root, ctx, sp.spec(x=[{"key": "lights", "tf": "none", "sign": "0"}], c=[], statement="Explore."))
    osf = pr.export_osf(root)
    assert "is not predicted (exploratory)" in osf and "is zero" not in osf


def test_appending_after_a_last_line_without_newline(root):
    ctx = project_context_for(root)
    lg.run_and_log(root, ctx, sp.spec(se="classical"))
    path = root / lg.LOG
    path.write_bytes(path.read_bytes().rstrip(b"\n"))
    lg.run_and_log(root, ctx, sp.spec())
    assert len(lg.read_log(root)) == 2 and verify(path)[0]
