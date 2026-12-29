"""The plate's Next checks (PLAN_1_0 0.3; decision 3, Rauf, 26 December 2026) and its receipt's place in the log
(anora.analysis.nextchecks, served at GET /api/analyses/{id}/plate): each rule of the fixed table fires when its
condition holds on the logged test and not when it does not, the first three that fire in table order, and nothing is
logged by asking."""
from __future__ import annotations

import copy
import json
import shutil

import numpy as np
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_conjecture_wording import _hits
from test_server_analysis import BASE, W, make, run, wait

from anora.analysis import nextchecks as nc
from anora.analysis.log import LOG, append_event, units_path
from anora.server.app import create_app


def entry(**kw) -> dict:
    """A logged OLS test of y on one explanatory variable (b 0.5), robust, no warning of its own."""
    e = {"id": "t-1", "unit": "district", "n": 40, "k": 2, "G": None, "few": False, "model": "ols",
         "spec": {"model": "ols", "se": "hc1", "y": {"key": "y", "tf": "none"}, "x": [{"key": "x", "tf": "none", "sign": "+"}]},
         "terms": [{"role": "const", "key": None, "b": 1.0}, {"role": "x", "key": "x", "b": 0.5}],
         "moran": {"I": 0.01, "EI": -0.02, "p": 0.6}, "frag": {"top": {"name": "Corvan", "fit": {"b": [1.0, 0.4], "p": [None, 0.1]}},
                                                             "lopo": []},
         "distinct": {"x": {"k": 30, "m": 39, "whole": False}, "y": {"k": 30, "m": 39, "whole": False}}}
    for k, v in kw.items():
        if k in ("se", "model_spec", "y"):
            continue
        e[k] = v
    if "se" in kw:
        e["spec"]["se"] = kw["se"]
    if "model" in kw:
        e["spec"]["model"] = kw["model"]
    if "y" in kw:
        e["spec"]["y"] = kw["y"]
    return e


OUT = {"n": 40, "mean": 2.0, "var": 1.0, "binary": False, "count": False}
R = [{"lang": "r", "version": "4.5.1", "ok": True, "line": 7}]


def fired(e, outcome=OUT, reruns=R, **kw):
    return [r["rule"] for r in nc.evaluate(e, outcome, reruns, **kw) if r["fired"]]


def test_the_table_is_fixed_and_in_order():
    assert [r[0] for r in nc.RULES] == ["one_unit", "few_clusters", "moran", "binary", "counts", "rerun"]
    assert nc.CLUSTERS == 30 and nc.DISPERSION == 2 and nc.MORAN_P == 0.05
    rows = nc.evaluate(entry(), OUT, R)
    assert [r["rule"] for r in rows] == [r[0] for r in nc.RULES] and not any(r["fired"] for r in rows)
    assert all(r["when"] and r["label"] and r["check"] for r in rows)


@pytest.mark.parametrize("G, want", [(3, "3 clusters: p in steps of 0.25"), (4, "4 clusters: p in steps of 0.125"),
                                     (6, "6 clusters: p in steps of 0.031"), (13, "13 clusters: p in steps of 0.00024"),
                                     (14, "14 clusters: 9,999 random sign patterns"),
                                     (29, "29 clusters: 9,999 random sign patterns")])
def test_few_clusters_fires_below_30_with_its_resolution(G, want):
    rows = nc.evaluate(entry(se="cl_province", G=G), OUT, R)
    r = next(r for r in rows if r["rule"] == "few_clusters")
    assert r["fired"] and r["check"] == "wildboot" and r["why"] == want


def test_few_clusters_does_not_fire_at_30_robust_or_poisson():
    assert "few_clusters" not in fired(entry(se="cl_province", G=30))
    assert "few_clusters" not in fired(entry(se="hc1", G=None))
    assert "few_clusters" not in fired(entry(se="cl_province", G=4, model="poisson"))   # the bootstrap is OLS only


def test_moran_fires_below_005():
    assert "moran" in fired(entry(moran={"I": 0.2, "EI": -0.03, "p": 0.03}))
    r = next(r for r in nc.evaluate(entry(moran={"I": 0.2, "EI": -0.03, "p": 0.03}), OUT, R) if r["rule"] == "moran")
    assert r["check"] == "lm" and r["why"] == "Moran's I 0.20, p = 0.0300"
    assert "moran" not in fired(entry(moran={"I": 0.2, "EI": -0.03, "p": 0.05}))
    assert "moran" not in fired(entry(moran={"I": 0.2, "EI": -0.03, "p": None}))
    assert "moran" not in fired(entry(moran=None))
    assert "moran" not in fired(entry(moran={"I": 0.2, "EI": -0.03, "p": 0.01}, model="poisson"))   # LM tests: OLS only


def test_one_unit_fires_when_leaving_it_out_changes_the_sign():
    flip = {"top": {"name": "Corvan", "fit": {"b": [1.0, -0.1], "p": [None, 0.5]}}, "lopo": []}
    rows = nc.evaluate(entry(frag=flip), OUT, R)
    r = next(r for r in rows if r["rule"] == "one_unit")
    assert r["fired"] and r["check"] == "dfbeta" and r["why"] == "without Corvan the estimate changes sign"
    assert "one_unit" not in fired(entry())
    assert "one_unit" not in fired(entry(frag=None))
    assert "one_unit" not in fired(entry(frag={"top": {"name": "Corvan", "fit": None}, "lopo": []}))


def test_binary_fires_on_a_0_or_1_outcome():
    b = {**OUT, "binary": True}
    assert "binary" in fired(entry(), b)
    r = next(r for r in nc.evaluate(entry(), b, R, unit_plural="districts") if r["rule"] == "binary")
    assert r["check"] == "logit" and r["why"] == "y is 0 or 1 in every one of the 40 districts"
    assert "binary" not in fired(entry())
    assert "binary" not in fired(entry(model="poisson"), b)
    assert "binary" not in fired(entry(), None)


def test_counts_fire_when_the_variance_is_above_twice_the_mean():
    c = {"n": 40, "mean": 4.0, "var": 8.5, "binary": False, "count": True}
    rows = nc.evaluate(entry(), c, R)
    r = next(r for r in rows if r["rule"] == "counts")
    # the table's check, dispersion then negative binomial; on OLS the plate says they need a Poisson test
    assert r["fired"] and r["check"] == "dispersion" and r["label"] == "Dispersion test, then negative binomial"
    assert r["why"] == "variance 8.50, 2.1 times the mean 4.00; the dispersion test and negative binomial need a Poisson test"
    p = next(r for r in nc.evaluate(entry(model="poisson"), c, R) if r["rule"] == "counts")
    assert p["fired"] and p["check"] == "dispersion" and p["why"] == "variance 8.50, 2.1 times the mean 4.00"
    assert "counts" not in fired(entry(), {**c, "var": 8.0})            # exactly twice: not above
    assert "counts" not in fired(entry(), {**c, "count": False})        # not a count
    assert "counts" not in fired(entry(), None)


def test_rerun_fires_without_a_logged_stata_or_r_rerun():
    assert "rerun" in fired(entry(), OUT, [])
    assert "rerun" in fired(entry(), OUT, [{"lang": "python", "version": "3.12", "ok": True, "line": 5}])
    # compared and differed: a rerun that finished
    assert "rerun" not in fired(entry(), OUT, [{"lang": "stata", "version": "19", "ok": False, "worst": 0.2, "line": 5}])
    r = next(r for r in nc.evaluate(entry(), OUT, []) if r["rule"] == "rerun")
    assert r["check"] == "rerun" and r["why"] == "no rerun in Stata or R in the log"


def test_a_rerun_that_did_not_finish_leaves_the_rule():
    """Run for Stata without Stata logs a rerun event (ok false, no version, nothing compared): no rerun happened."""
    missing = [{"lang": "stata", "version": None, "ok": False, "worst": None, "line": 4}]
    stopped = [{"lang": "r", "version": "4.5.1", "ok": False, "worst": None, "line": 6}]
    for reruns in (missing, stopped, missing + stopped):
        r = next(r for r in nc.evaluate(entry(), OUT, reruns) if r["rule"] == "rerun")
        assert r["fired"] and r["why"] == "no rerun in Stata or R in the log finished"
    assert "rerun" not in fired(entry(), OUT, missing + R)


def test_next_is_the_first_three_that_fire_in_table_order():
    e = entry(se="cl_province", G=4, moran={"I": 0.3, "EI": -0.03, "p": 0.01},
              frag={"top": {"name": "Corvan", "fit": {"b": [1.0, -0.1], "p": [None, 0.5]}}, "lopo": []})
    rows = nc.evaluate(e, {**OUT, "binary": True}, [])
    assert [r["rule"] for r in rows if r["fired"]] == ["one_unit", "few_clusters", "moran", "binary", "rerun"]
    assert [r["rule"] for r in nc.first(rows)] == ["one_unit", "few_clusters", "moran"]


def test_a_test_that_did_not_run_or_whose_data_changed_has_no_next_check():
    assert not fired({**entry(se="cl_province", G=4), "error": "singular"}, OUT, [])
    assert not fired(entry(se="cl_province", G=4), OUT, [], stale=True)


def test_outcome_summary():
    assert nc.outcome_summary([0, 1, 1, 0], True) == {"n": 4, "mean": 0.5, "var": pytest.approx(1 / 3), "binary": True,
                                                      "count": True}
    s = nc.outcome_summary([0, 3, 9, 1], True)
    assert s["count"] and not s["binary"] and s["var"] == pytest.approx(np.var([0, 3, 9, 1], ddof=1))
    assert not nc.outcome_summary([0.5, 3, 9], True)["count"]         # a count is whole
    assert not nc.outcome_summary([-1, 3, 9], True)["count"]          # a count is not below 0
    assert nc.outcome_summary([], False) is None


def test_whole_numbers_the_codebook_does_not_call_a_count_are_not_one():
    """An income, a population or one marked count = false: whole and none below 0, yet no count, so no Poisson."""
    s = nc.outcome_summary([1200, 30000, 5400, 800, 15000], False)
    assert not s["count"]
    assert "counts" not in fired(entry(), s, [])


def test_no_causal_word():
    import inspect
    assert not _hits(inspect.getsource(nc))


# ---- served --------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("plate"))


@pytest.fixture
def client(built, tmp_path):
    root = tmp_path / "p"
    shutil.copytree(built, root)
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        yield root, c


def posted(c, spec) -> str:
    """Log spec (run() names its client c, as the spec names its controls)."""
    r = c.post("/api/conjectures", headers=W, json=spec)
    assert r.status_code == 200, r.text
    j = wait(c, r.json()["job"])
    assert j["state"] == "done", j
    return j["result"]["id"]


def test_the_plate_route(client):
    root, c = client
    i = run(c, se=f"cl_{sp.TOP_KEY}")
    j = posted(c, {**sp.spec(), "y": {"key": "n_shrines", "tf": "none"}, "x": [{"key": "lights", "tf": "none", "sign": "+"}],
                   "c": []})
    before = (root / LOG).read_text(encoding="utf-8")
    lines = before.splitlines()
    p = c.get(f"/api/analyses/{i}/plate").json()
    assert (root / LOG).read_text(encoding="utf-8") == before            # asking logs nothing
    assert p["id"] == i and p["lines"] == len(lines) and json.loads(lines[p["line"] - 1])["id"] == i
    assert p["hash"] == json.loads(lines[p["line"] - 1])["hash"] and p["seal"] is None and p["reruns"] == []
    assert p["last"] == json.loads(lines[-1])["hash"]                   # the hash to anchor
    assert [r["rule"] for r in p["rules"]] == [r[0] for r in nc.RULES]
    rule = {r["rule"]: r for r in p["rules"]}
    assert rule["few_clusters"]["fired"] and rule["few_clusters"]["why"] == "3 clusters: p in steps of 0.25"
    assert rule["rerun"]["fired"] and [r["rule"] for r in p["next"]] == [r["rule"] for r in p["rules"] if r["fired"]][:3]
    # the count outcome: the rule fires exactly when its variance is above twice its mean
    q = c.get(f"/api/analyses/{j}/plate").json()
    y = np.array(json.loads(units_path(root, j).read_text(encoding="utf-8"))["y"], dtype=float)
    assert q["outcome"]["count"] and q["outcome"]["mean"] == pytest.approx(y.mean())
    assert next(r for r in q["rules"] if r["rule"] == "counts")["fired"] == (y.var(ddof=1) > 2 * y.mean())
    assert q["line"] == p["line"] + 1
    # a logged rerun in R: the rule is gone, and the receipt has it with its line
    append_event(root, {"event": "rerun", "of": i, "lang": "r", "version": "4.5.1", "ok": True, "worst": 1e-9})
    p2 = c.get(f"/api/analyses/{i}/plate").json()
    assert p2["reruns"] == [{"lang": "r", "version": "4.5.1", "ok": True, "worst": 1e-9, "line": len(lines) + 1}]
    assert not next(r for r in p2["rules"] if r["rule"] == "rerun")["fired"] and p2["lines"] == len(lines) + 1
    # without its per-unit values the outcome rules cannot be read, and say so
    units_path(root, j).unlink()
    q2 = c.get(f"/api/analyses/{j}/plate").json()
    assert q2["outcome"] is None and "per-unit values" in q2["outcome_why"]
    assert c.get("/api/analyses/nope-9/plate").status_code == 404


def test_the_plate_names_the_seal_in_force(client):
    root, c = client
    c.put("/api/plan", headers=W, json={"title": "t", "authors": "", "known": "", "blind": False,
                                        "tests": [{"statement": "planned", "spec": copy.deepcopy(sp.spec())}], "base_sha256": None})
    seal = c.post("/api/plan/seal", headers=W)
    assert seal.status_code == 200, seal.text
    i = run(c)
    lines = (root / LOG).read_text(encoding="utf-8").splitlines()
    p = c.get(f"/api/analyses/{i}/plate").json()
    s = json.loads(lines[p["seal"]["line"] - 1])
    assert s["event"] == "plan-sealed" and p["seal"]["hash"] == s["hash"] and p["seal"]["line"] < p["line"]


def test_a_blinded_outcome_shows_no_summary(client):
    _, c = client
    i = run(c)                                                         # welfare, logged before any plan
    body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
    assert c.put("/api/plan", headers=W, json=body).status_code == 200    # welfare now blinded until the seal
    p = c.get(f"/api/analyses/{i}/plate")
    assert p.status_code == 200, p.text
    p = p.json()
    assert p["outcome"] is None and p["outcome_why"] == "welfare is blinded until the plan is sealed"
    assert not any(r["fired"] for r in p["rules"] if r["rule"] in ("binary", "counts"))


def test_a_composite_holding_a_blinded_outcome_shows_no_summary(client):
    """The plate reads the per-unit values GET /units serves, so it withholds them as the Blind middleware does:
    for every variable the test reads, a composite's parts among them."""
    root, c = client
    r = root / "recipes" / "welfare.toml"
    r.write_text(r.read_text(encoding="utf-8").replace('label = "Night lights"', 'label = "Night lights"\ndirection = "higher is better"'),
                 encoding="utf-8")
    i = posted(c, {**sp.spec(), "y": {"key": "composite", "tf": "none"}, "composite": ["welfare", "lights"],
                   "x": [{"key": "n_shrines", "tf": "none", "sign": "+"}], "c": []})
    assert c.get(f"/api/analyses/{i}/plate").json()["outcome"] is not None
    body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
    assert c.put("/api/plan", headers=W, json=body).status_code == 200    # welfare now blinded until the seal
    assert c.get(f"/api/analyses/{i}/units").status_code == 403
    p = c.get(f"/api/analyses/{i}/plate")
    assert p.status_code == 200, p.text
    p = p.json()
    assert p["outcome"] is None and p["outcome_why"] == "welfare is blinded until the plan is sealed"
