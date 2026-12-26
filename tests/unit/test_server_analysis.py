"""The conjecture endpoints (anora.server.app.add_analysis_routes) and `anora run`, on the made-up
project of tests/synthetic_project.py: variables, a refused specification with the viewer's message,
a run that is logged, Benjamini-Hochberg over two runs, a hidden entry still counted, the generated
code, the tools, the write guard, and the generated code run here in Python, Stata and R and compared
with the run to 1e-6 (Stata and R marked and skipped, saying what was missing, without them).
Also the codebook's `rate`: the generic fragility row is skipped, with its reason, for a rate."""
from __future__ import annotations

import json
import time

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient

from anora import cli
from anora import project as proj
from anora.analysis.context import project_context_for
from anora.analysis.log import append, entry_of, read_log
from anora.codegen import runlocal
from anora.external import find_rscript, find_stata, rscript_places, stata_places
from anora.frame.io import read_frame
from anora.ingest.recipe import codebook_entry
from anora.server.app import create_app
from anora.stats.run import TF, bh, hyp_key, run_spec

BASE = "http://127.0.0.1:8750"
W = {"X-Anora": "1"}


def make(root):
    sp.build(root)
    f = read_frame(root / "build" / "frame")
    proj.Project(folder=root, country="XXX", country_name="Testland", provider="local", provider_version="test",
                 licence="none", redistributable=True, crs=f.crs, h3_res=f.h3_res, h3_parent_res=f.h3_parent_res,
                 cell_cap=60_000, level_names=f.level_names, level_names_plural=f.level_names_plural).save()
    return root


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("cj"))


@pytest.fixture
def client(built, tmp_path):
    import shutil
    root = tmp_path / "p"
    shutil.copytree(built, root)
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        yield root, c


def wait(c, job_id, limit=600):
    t0 = time.time()
    while time.time() - t0 < limit:
        j = c.get(f"/api/jobs/{job_id}").json()
        if j["state"] in ("done", "failed"):
            return j
        time.sleep(0.2)
    raise AssertionError(f"job {job_id} not finished in {limit} s")


def run(c, **kw):
    r = c.post("/api/conjectures", headers=W, json=sp.spec(**kw))
    assert r.status_code == 200, r.text
    j = wait(c, r.json()["job"])
    assert j["state"] == "done", j
    return j["result"]["id"]


def test_variables(client):
    _, c = client
    v = c.get("/api/variables").json()
    assert [u["key"] for u in v["units"]] == ["hex", sp.FINE_KEY, sp.TOP_KEY]
    assert [u["level"] for u in v["units"]] == [None, 2, 1] and v["units"][1]["name"] == sp.FINE
    assert v["units"][1]["n"] == 36 and v["units"][1]["cuts"] == [50, 100, 200, 500]
    by = {x["key"]: x for x in v["variables"]}
    assert by["n_shrines"]["count"] is True and by["n_shrines"]["label"] == "Shrines (count)"
    assert by["welfare"]["good"] is True and by["welfare"]["rate"] is False and by["welfare"]["layer"] == "welfare"
    assert by["cases"]["caveat"] == "made up" and by["population"]["units"] == [sp.FINE_KEY, sp.TOP_KEY]
    assert v["transforms"] == list(TF) and v["expo"] == ["population"]
    assert v["groups"] == {sp.TOP_KEY: ["hex", sp.FINE_KEY], sp.FINE_KEY: ["hex"]}


def test_a_refused_spec_gives_the_viewers_message(client):
    _, c = client
    cases = [
        (sp.spec(x=[]), "no explanatory variable"),
        (sp.spec(x=[{"key": "n_shrines", "tf": "log1p"}]), "an expected sign is missing"),
        (sp.spec(model="poisson", se="robust"), "Poisson needs an untransformed count outcome"),
        (sp.spec(y={"key": "nothing", "tf": "none"}), "unknown variable nothing"),
        (sp.spec(fe=sp.FINE_KEY), "fixed effects or clusters at a level the unit is not below"),
        ([1, 2], "not a conjecture spec"),
    ]
    for spec, msg in cases:
        r = c.post("/api/conjectures", headers=W, json=spec)
        assert r.status_code == 422 and r.json() == {"detail": msg}, (msg, r.text)
        assert c.post("/api/conjectures/check", headers=W, json=spec).json() == {"refused": msg}
    assert c.post("/api/conjectures/check", headers=W, json=sp.spec()).json() == {"refused": None}
    r = c.post("/api/conjectures", headers=W, json=sp.spec(statement="  "))
    assert r.status_code == 422 and r.json()["detail"].startswith("Write the conjecture in words first")


def test_a_run_is_logged_and_bh_counts_two_runs_and_a_hidden_one(client):
    root, c = client
    assert c.get("/api/analyses").json() == {"entries": [], "m": 0, "runs": 0, "hidden": 0, "n": 0, "chain": None}
    i1 = run(c)
    i2 = run(c, se="classical")
    assert (i1, i2) == (sp.tid(root, 1), sp.tid(root, 2))
    log = read_log(root)
    assert [e["id"] for e in log] == [i1, i2] and log[0]["statement"] == "test" and log[0]["n"] == 36
    # The logged result is the engine's own run of the same specification.
    ctx = project_context_for(root)
    want = run_spec(ctx, sp.spec(), sp.FINE_KEY, True)
    assert log[0]["terms"][1]["b"] == pytest.approx(want["terms"][1]["b"], rel=1e-12)
    a = c.get("/api/analyses").json()
    b = bh(log)
    assert a["m"] == 2 and a["runs"] == 2 and a["hidden"] == 0 and a["n"] == 2
    lines = (root / "analyses" / "log.jsonl").read_text(encoding="utf-8").splitlines()
    assert a["chain"]["ok"] and a["chain"]["last"] == lines[-1][-66:-2] and "proves nothing" in a["chain"]["report"][-1]
    e1 = a["entries"][0]
    assert e1["names"] == ["(intercept)", "log(1 + Shrines (count))", "Night lights"]
    assert e1["y_name"] == "Welfare index" and e1["stale"] is False and e1["runs"] == {}
    assert e1["bh"][0] is None and e1["bh"][2] is None
    assert e1["bh"][1] == b["adjusted"][hyp_key(log[0], log[0]["terms"][1])]
    assert a["entries"][1]["bh"][1] == b["adjusted"][hyp_key(log[1], log[1]["terms"][1])]
    # Hidden: still in the family, still counted.
    r = c.post(f"/api/analyses/{i1}/hide", headers=W, json={"hidden": True})
    assert r.json() == {"id": i1, "hidden": True}
    a2 = c.get("/api/analyses").json()
    assert a2["hidden"] == 1 and a2["m"] == 2 and a2["entries"][0]["cleared"] is True
    assert a2["entries"][0]["bh"] == e1["bh"]
    assert c.post(f"/api/analyses/{i1}/hide", headers=W, json={"hidden": False}).json()["hidden"] is False
    assert "cleared" not in read_log(root)[0]
    assert c.post("/api/analyses/99/hide", headers=W, json={}).status_code == 404
    raw = (root / "analyses" / "log.jsonl").read_bytes()
    assert b"\r" not in raw and raw.count(b"\n") == 6          # the v2 header, "opened-by", two tests, two hide events


def test_the_code_endpoints(client):
    root, c = client
    i = run(c, fe=sp.TOP_KEY, se=f"cl_{sp.TOP_KEY}")
    stata = c.get(f"/api/analyses/{i}/code/stata")
    assert stata.status_code == 200 and stata.headers["content-type"].startswith("text/plain")
    assert stata.text.startswith(f"* Test #{i} from Anora") and f"vce(cluster g_{sp.TOP_KEY})" in stata.text
    assert "library(sandwich)" in c.get(f"/api/analyses/{i}/code/r").text
    assert "import statsmodels.api as sm" in c.get(f"/api/analyses/{i}/code/python").text
    d = c.get(f"/api/analyses/{i}/code/python?download=1")
    assert d.headers["content-disposition"] == f'attachment; filename="anora_test_{i}.py"'
    assert c.get(f"/api/analyses/{i}/code/julia").status_code == 404
    assert c.get("/api/analyses/99/code/r").status_code == 404
    # A run that failed has no code.
    append(root, entry_of(sp.spec(), {"unit": sp.FINE_KEY, "error": "a failure for the test"}, 50,
                          "2026-12-01T00:00:00.000Z", "x"))
    r = c.get("/api/analyses/50/code/r")
    assert r.status_code == 409 and "did not run (a failure for the test)" in r.json()["detail"]
    assert c.get("/api/analyses").json()["entries"][-1]["error"] == "a failure for the test"
    # The data changed since the run: the code would carry other data than its estimates.
    rec = root / "recipes" / "welfare.toml"
    rec.write_text(rec.read_text(encoding="utf-8") + "# edited\n", encoding="utf-8", newline="\n")
    r = c.get(f"/api/analyses/{i}/code/stata")
    assert r.status_code == 409 and "data changed" in r.json()["detail"]
    assert c.get("/api/analyses").json()["entries"][0]["stale"] is True
    assert c.post(f"/api/analyses/{i}/run/python", headers=W).status_code == 409


def test_tools(client):
    _, c = client
    t = c.get("/api/tools").json()
    assert t["timeout"] == 300 and t["python"]["found"] is True and t["python"]["missing"] == []
    assert t["stata"]["looked"] == stata_places() and t["r"]["looked"] == rscript_places()
    assert t["stata"]["found"] == (find_stata() is not None) and t["r"]["found"] == (find_rscript() is not None)
    assert t["r"]["packages"] == ["sandwich", "lmtest"]


def test_the_write_guard_on_the_new_posts(client):
    _, c = client
    run(c)
    posts = ["/api/conjectures", "/api/conjectures/check", "/api/analyses/1/hide", "/api/analyses/1/run/python"]
    for path in posts:
        body = sp.spec() if "conjectures" in path else {}
        r = c.post(path, json=body)
        assert r.status_code == 403 and "X-Anora" in r.json()["detail"], path
        r = c.post(path, json=body, headers={**W, "Origin": "http://evil.example"})
        assert r.status_code == 403 and "Origin" in r.json()["detail"], path
    assert len(read_log(client[0])) == 1


def _run_here(c, root, lang):
    i = run(c, fe=sp.TOP_KEY, se=f"cl_{sp.TOP_KEY}")
    r = c.post(f"/api/analyses/{i}/run/{lang}", headers=W)
    assert r.status_code == 200, r.text
    j = wait(c, r.json()["job"])
    assert j["state"] == "done", j
    res = j["result"]
    assert res["ok"] is True and not res.get("error"), res
    assert res["worst"] <= runlocal.REL and [t["name"] for t in res["terms"]] == ["constant", "x1", "c1"]
    assert res["terms"][1]["label"] == "log(1 + Shrines (count))"
    saved = json.loads((root / "analyses" / "runs" / f"{i}_{lang}.json").read_text(encoding="utf-8"))
    assert saved["ok"] is True and saved["lang"] == lang
    assert c.get("/api/analyses").json()["entries"][-1]["runs"][lang]["ok"] is True


def test_run_in_python(client):
    _run_here(client[1], client[0], "python")


@pytest.mark.stata
def test_run_in_stata(client):
    if find_stata() is None:
        pytest.skip("Stata not found: looked for " + ", ".join(stata_places()))
    _run_here(client[1], client[0], "stata")


@pytest.mark.rlang
def test_run_in_r(client):
    rscript = find_rscript()
    if rscript is None:
        pytest.skip("Rscript not found: looked for " + ", ".join(rscript_places()))
    missing = runlocal.r_missing(str(rscript), ("sandwich", "lmtest"))
    if missing:
        pytest.skip(f"R package(s) missing: {', '.join(missing)} (not installed for {rscript})")
    _run_here(client[1], client[0], "r")


def test_a_missing_program_says_where_anora_looked(client, monkeypatch, tmp_path):
    _, c = client
    i = run(c)
    monkeypatch.setenv("ANORA_STATA", str(tmp_path / "no-stata.exe"))
    j = wait(c, c.post(f"/api/analyses/{i}/run/stata", headers=W).json()["job"])
    res = j["result"]
    assert res["ok"] is False and res["error"].startswith("Stata not found: looked for $ANORA_STATA")


def test_anora_run_on_the_cli(client, capsys):
    root, c = client
    i = run(c)
    assert cli.main(["run", str(i), "--lang", "python", "--project", str(root)]) == 0
    out = capsys.readouterr().out
    assert "agrees to 1e-06" in out and "log(1 + Shrines (count))" in out
    assert (root / "analyses" / "runs" / f"{i}_python.json").is_file()
    assert cli.main(["run", "99", "--lang", "r", "--project", str(root)]) == 2


def test_a_rate_skips_the_generic_fragility_row(built, tmp_path):
    import shutil
    root = tmp_path / "p"
    shutil.copytree(built, root)
    rec = root / "recipes" / "shrines.toml"
    rec.write_text(rec.read_text(encoding="utf-8").replace("count = true", "count = true\nrate = true"),
                   encoding="utf-8", newline="\n")
    ctx = project_context_for(root)
    assert ctx.variables["n_shrines"].rate is True and ctx.variables["welfare"].rate is False
    f = run_spec(ctx, sp.spec(), sp.FINE_KEY, True)["frag"]
    assert f["drop"] == {"skipped": "Shrines (count) is a rate or share (the codebook says so), so a share of its "
                                    "total has no meaning"}
    # Not a rate: the row drops the unit holding the largest share.
    f = run_spec(project_context_for(built), sp.spec(), sp.FINE_KEY, True)["frag"]
    assert f["drop"]["id"] == "P2" and f["drop"]["fit"] is not None


def test_the_codebook_states_rate_only_when_given():
    assert "rate" not in codebook_entry("x")
    assert codebook_entry("x", {"rate": True})["rate"] is True
    with pytest.raises(Exception, match="rate must be true or false"):
        codebook_entry("x", {"rate": "yes"})


def test_chain_state_reports_an_edited_line(client, tmp_path):
    from anora.server.app import chain_state
    root, c = client
    run(c)
    f = tmp_path / "log.jsonl"
    f.write_text((root / "analyses" / "log.jsonl").read_text(encoding="utf-8").replace('"n":36', '"n":37', 1),
                 encoding="utf-8")
    st = chain_state(f)
    assert st["ok"] is False and st["last"] is None and st["report"][0].startswith("broken at line 3")  # after "opened-by"
    assert chain_state(tmp_path / "none.jsonl") is None


def test_chain_state_of_a_v1_and_an_empty_log(tmp_path):
    from anora.server.app import chain_state
    v1 = tmp_path / "v1.jsonl"
    v1.write_text('{"id": 1, "ts": "2026-11-30T00:00:00Z"}\n', encoding="utf-8")
    assert chain_state(v1)["ok"] is None
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    assert chain_state(empty) is None
