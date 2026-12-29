"""The rest of the viewer's conjecture tools (anora.analysis.more, anora.analysis.flags, served by
anora.server.analysis_more) on the made-up project of tests/synthetic_project.py: the per-unit
residuals, the verdict's flags on crafted entries, the correlations, the same test at every unit
(logged, counted in Benjamini-Hochberg), the specification curve (not logged, not counted), the log
exported as CSV, Markdown and JSON, a JSON file re-run, and a test's unit data."""
from __future__ import annotations

import copy
import csv
import inspect
import io
import json
import shutil

import numpy as np
import pandas as pd
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_conjecture_wording import _hits
from test_server_analysis import BASE, W, make, run, wait

from anora.analysis import flags as fl
from anora.analysis import more
from anora.analysis.context import project_context_for
from anora.analysis.log import entry_of, read_log
from anora.server import analysis_more
from anora.server.app import create_app
from anora.stats.curve import curve_specs
from anora.stats.design import cj_data
from anora.stats.run import bh, hyp_key, run_spec


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = make(tmp_path_factory.mktemp("more"))
    # Two variables at every level and on the grid (no recipe level: joined wherever their ids are), so
    # the same test can run at more than one unit.
    rng = np.random.default_rng(3)
    cells = pd.read_parquet(root / "build" / "frame" / "crosswalk.parquet")["h3_id"].astype(str).tolist()
    ids = [f"D{c}{r}" for c in range(6) for r in range(6)] + ["P0", "P1", "P2"] + cells
    b = rng.normal(size=len(ids))
    a = 1 + 2 * b + rng.normal(size=len(ids))
    pd.DataFrame({"unit_id": ids, "a": a, "b": b,
                  "d": (b + rng.normal(size=len(ids)) > 0).astype(float),
                  "f": 1 / (1 + np.exp(-(b + rng.normal(size=len(ids))))),
                  "o": np.digitize(a, [-1, 1, 3]) * 1.0}).to_parquet(      # 4 ordered values, no new draws
        root / "build" / "layers" / "both.parquet", index=False)
    return root


@pytest.fixture
def client(built, tmp_path):
    root = tmp_path / "p"
    shutil.copytree(built, root)
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        yield root, c


def done(c, r):
    assert r.status_code == 200, r.text
    j = wait(c, r.json()["job"])
    assert j["state"] == "done", j
    return j["result"]


# ---- the residuals --------------------------------------------------------------------------------

def test_units_are_kept_and_served(client):
    root, c = client
    i = run(c)
    u = c.get(f"/api/analyses/{i}/units").json()
    assert u["unit"] == sp.FINE_KEY and u["level"] == 2 and u["n"] == 36 == len(u["ids"])
    want = run_spec(project_context_for(root), sp.spec(), sp.FINE_KEY, True)["_"]
    ctx = project_context_for(root)
    assert u["ids"] == [ctx.tables[sp.FINE_KEY].ids[int(f)] for f in want["idx"]]
    assert u["resid"] == pytest.approx(list(want["resid"]), rel=1e-12)
    assert u["fitted"] == pytest.approx(list(want["fitted"]), rel=1e-12)
    assert np.allclose(np.array(u["y"]) - u["fitted"], u["resid"])
    assert np.std(u["std"], ddof=1) == pytest.approx(1.0)
    f = root / "analyses" / "units" / f"{i}.json"
    assert f.is_file() and b"\r" not in f.read_bytes()
    # A test logged before the file existed is refitted, the same.
    f.unlink()
    again = c.get(f"/api/analyses/{i}/units").json()
    assert again["resid"] == pytest.approx(u["resid"], rel=1e-12) and f.is_file()
    assert c.get("/api/analyses/99/units").status_code == 404
    rec = root / "recipes" / "welfare.toml"
    rec.write_text(rec.read_text(encoding="utf-8") + "# edited\n", encoding="utf-8", newline="\n")
    r = c.get(f"/api/analyses/{i}/units")
    assert r.status_code == 409 and "data changed" in r.json()["detail"]


def test_units_refitted_on_demand_leave_the_log_alone(client):
    """The map's residuals toggle (PLAN_1_0 0.2) reads GET /units: from analyses/units/<id>.json, else refitted from the
    logged spec, and never by changing the log."""
    root, c = client
    i = run(c)
    log = root / "analyses" / "log.jsonl"
    before = log.read_bytes()
    (root / "analyses" / "units" / f"{i}.json").unlink()
    u = c.get(f"/api/analyses/{i}/units").json()
    assert u["n"] == len(u["std"]) == 36 and log.read_bytes() == before
    assert c.get(f"/api/analyses/{i}/units").json()["std"] == u["std"] and log.read_bytes() == before


def test_units_say_what_their_residual_is(client):
    """The residual map's legend reads `what` from GET /units: observed minus fitted for OLS; for Poisson, the Pearson
    residual the route serves, (observed - fitted) / sqrt(fitted) (the audit's finding: it said observed minus fitted
    for every model)."""
    _, c = client
    u = c.get(f"/api/analyses/{run(c)}/units").json()
    assert u["what"] == "observed minus fitted" and np.allclose(np.array(u["y"]) - u["fitted"], u["resid"])
    pois = sp.spec(model="poisson", se="robust", y={"key": "n_shrines", "tf": "none"},
                   x=[{"key": "lights", "tf": "none", "sign": "+"}], c=[])
    i = done(c, c.post("/api/conjectures", headers=W, json=pois))["id"]
    u = c.get(f"/api/analyses/{i}/units").json()
    y, f = np.array(u["y"]), np.array(u["fitted"])
    assert np.allclose((y - f) / np.sqrt(f), u["resid"]) and not np.allclose(y - f, u["resid"])
    assert u["what"] == "Pearson residuals, (observed − fitted) / √fitted"


def test_log_adjust_over_the_bh_family(client):
    from statsmodels.stats.multitest import multipletests
    root, c = client
    ids = [run(c), run(c, se="classical"), run(c)]                    # the third repeats the first hypothesis
    log = read_log(root)
    first: dict = {}
    for e in log:
        for t in e["terms"]:
            if t["role"] == "x":
                first.setdefault(hyp_key(e, t), t["pH"])
    assert len(first) == bh(log)["m"]
    for method, ref in (("holm", "holm"), ("by", "fdr_by"), ("bonferroni", "bonferroni")):
        r = c.get(f"/api/analyses/adjust?method={method}")
        assert r.status_code == 200, r.text
        d = r.json()
        want = dict(zip(first, multipletests(list(first.values()), method=ref)[1], strict=True))
        assert d["m"] == len(first) and set(d["adjusted"]) == {str(i) for i in ids}
        for e in log:
            got = d["adjusted"][str(e["id"])]
            assert got == pytest.approx([want[hyp_key(e, t)] if t["role"] == "x" else None for t in e["terms"]])
    assert c.get("/api/analyses/adjust?method=hochberg").status_code == 422


def test_lm_tests_for_spatial_dependence(client):
    root, c = client
    i = run(c)
    r = c.get(f"/api/analyses/{i}/lm")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["n"] == 36 and set(d["tests"]) == {"lm_error", "lm_lag", "rlm_error", "rlm_lag", "sarma"}
    assert [o["w"] for o in d["others"]] == [f"{k} nearest centroids" for k in (4, 6, 8)]    # the test's own: contiguity
    # LM error is (S0 I)^2 / T with the logged Moran's I of the residuals (row-standardised, S0 = n - isolates)
    e = next(x for x in read_log(root) if x["id"] == i)
    nb = c.get(f"/api/analyses/{i}/units").json()                     # same units, in fit order
    assert len(nb["ids"]) == d["n"]
    ctx = project_context_for(root)
    from anora.spatial.moran import neighbours
    idx = run_spec(ctx, sp.spec(), sp.FINE_KEY, False)["_"]["idx"]
    lists = neighbours(ctx, sp.spec(), sp.FINE_KEY, idx)["nb"]
    back = {(a, b) for a, bs in enumerate(lists) for b in bs}
    T = sum(1 / len(bs) ** 2 for bs in lists for _ in bs) + sum(
        1 / len(bs) / len(lists[b]) for a, bs in enumerate(lists) for b in bs if (b, a) in back)
    S0 = d["n"] - d["isolates"]
    assert d["tests"]["lm_error"]["stat"] == pytest.approx((S0 * e["moran"]["I"]) ** 2 / T, rel=1e-9)
    ex = d["moran_exact"]                                              # the exact test's I is not scaled by n / S0
    assert ex["I"] == pytest.approx(e["moran"]["I"] * S0 / d["n"], rel=1e-9) and 0 < ex["p"] <= 1
    nt = len(sp.spec()["x"]) + len(sp.spec()["c"])                   # WX: the test's variables, not FE dummies
    assert d["durbin"]["lm_wx"]["df"] == nt and d["durbin"]["lm_sdm"]["df"] == nt + 1
    assert d["durbin"]["rlm_lag_sdm"]["stat"] == pytest.approx(d["durbin"]["lm_sdm"]["stat"] - d["durbin"]["lm_wx"]["stat"])
    assert c.get("/api/analyses/99/lm").status_code == 404
    dg = c.get(f"/api/analyses/{i}/diagnostics").json()
    assert dg["n"] == 36 and [t["role"] for t in dg["terms"]] == ["x"] * len(sp.spec()["x"]) + ["c"] * len(sp.spec()["c"])
    assert 0 <= dg["bp"]["p"] <= 1 and dg["reset"]["df"][0] == 3
    assert c.get(f"/api/analyses/{i}/dispersion").status_code == 409                # OLS
    ro = c.get(f"/api/analyses/{i}/logit?link=ologit")                              # a continuous outcome
    assert ro.status_code == 409 and "3 to 10" in ro.json()["detail"]
    assert c.get(f"/api/analyses/{i}/logit?link=loglog").status_code == 422
    rml = c.get(f"/api/analyses/{i}/logit?link=mlogit")                             # the same continuous outcome
    assert rml.status_code == 409 and "3 to 10" in rml.json()["detail"]
    assert c.get(f"/api/analyses/{i}/mixed?group={sp.TOP_KEY}&vc=cluster").status_code == 422
    rm = c.get(f"/api/analyses/{i}/mixed?group={sp.TOP_KEY}&method=reml&vc=robust")      # robust needs ML, as Stata
    assert rm.status_code == 409 and "maximum likelihood" in rm.json()["detail"]
    assert c.get(f"/api/analyses/{i}/mixed?group={sp.TOP_KEY}&method=ml&vc=robust").json()["vc"] == "robust"
    cg = c.get(f"/api/analyses/{i}/correlogram?perms=99").json()
    ex_ = next(x for x in read_log(root) if x["id"] == i)
    assert [b["hi"] for b in cg["rows"]] == ex_["cuts"] and cg["n"] == 36
    assert c.get(f"/api/analyses/{i}/correlogram?perms=5").status_code == 422
    assert c.get(f"/api/analyses/{i}/lincom?w=1").status_code == 422
    assert c.get(f"/api/analyses/{i}/lincom?w=0,0").status_code == 422
    assert c.get(f"/api/analyses/{i}/lincom?w=1,-1").status_code == 200
    assert c.get(f"/api/analyses/{i}/joint?pick=0").status_code == 422
    assert c.get(f"/api/analyses/{i}/joint?pick=0,x").status_code == 422
    assert c.get(f"/api/analyses/{i}/joint?pick=0,1").status_code == 200
    assert c.get(f"/api/analyses/{i}/interaction?x=0&m=0").status_code == 422
    assert c.get(f"/api/analyses/{i}/interaction?x=0&m=1").status_code == 200
    pm = c.get(f"/api/analyses/{i}/permutation?B=199").json()
    assert pm["B"] == 199 and 0 < pm["p"] <= 1 and pm["vc"] in ("classical", "hc1", "cluster")
    assert c.get(f"/api/analyses/{i}/permutation?B=5").status_code == 422
    pw = c.get(f"/api/analyses/{i}/permutation?B=199&within={sp.TOP_KEY}").json()
    assert pw["within"] == sp.TOP_KEY and pw["t"] == pm["t"] and 0 < pw["p"] <= 1
    assert c.get(f"/api/analyses/{i}/permutation?B=199&within=nowhere").status_code == 409
    lg = c.get(f"/api/analyses/{i}/lag")
    assert lg.status_code == 200 and len(lg.json()["terms"]) == 2, lg.text
    assert c.get(f"/api/analyses/{i}/lag?method=ml").json()["method"] == "ml"
    assert c.get(f"/api/analyses/{i}/lag?method=x").status_code == 422
    code = c.get(f"/api/analyses/{i}/lag-code?download=1")
    assert code.status_code == 200 and "attachment" in code.headers["content-disposition"]
    compile(code.text, "spreg.py", "exec")
    assert "GM_Lag(" in code.text and "TSLS(" in code.text and f"rho {lg.json()['rho']!r}" in code.text
    assert "sdem = GM_Error" in code.text and f"lambda {lg.json()['sdem']['lam']!r}" in code.text
    assert "ML_Lag(" in c.get(f"/api/analyses/{i}/lag-code?method=ml").text
    assert "sdem = ML_Error(y, Xd" in c.get(f"/api/analyses/{i}/lag-code?method=ml").text
    assert c.get(f"/api/analyses/{i}/lag-code?method=x").status_code == 422
    hu = c.get(f"/api/analyses/{i}/huber").json()
    assert len(hu["terms"]) == 2 and 0 <= hu["down"] <= hu["n"] and len(hu["low"]) <= 5
    assert all(a["w"] <= b["w"] < 1 for a, b in zip(hu["low"], hu["low"][1:], strict=False))
    r = c.post("/api/conjectures", headers=W, json=sp.spec(y={"key": "a", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[]))
    j = wait(c, r.json()["job"])["result"]["id"]
    body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
    assert c.put("/api/plan", headers=W, json=body).status_code == 200
    # an instrument is named by the query, not the test: a blinded outcome cannot come in that way
    assert c.get(f"/api/analyses/{j}/iv?x=0&z=lights").status_code == 200
    assert c.get(f"/api/analyses/{j}/iv?x=0&z=lights,welfare").status_code == 403
    assert c.get(f"/api/analyses/{j}/iv?x=0&z=composite").status_code == 403
    assert c.get(f"/api/analyses/{j}/weighted?by=welfare").status_code == 403
    assert c.get(f"/api/analyses/{j}/weighted?by=composite").status_code == 403
    from anora.api import Refused, open_project
    with pytest.raises(Refused, match="welfare is blinded"):
        open_project(root).weighted(j, "welfare")
    with pytest.raises(Refused, match="blinded"):                # blinding is checked before a bad number
        open_project(root).dfbeta(i, "abc")
    for call in (lambda p: p.dfbeta(j, "abc"), lambda p: p.spline(j, knots="four"), lambda p: p.equivalence(j, std="wide")):
        with pytest.raises(Refused):
            call(open_project(root))
    with pytest.raises(Refused, match="welfare is blinded"):
        open_project(root).iv(j, 0, "welfare")
    # nor through the other test of a comparison
    assert c.get(f"/api/analyses/{j}/compare?with={i}").status_code == 403
    with pytest.raises(Refused, match="blinded"):
        open_project(root).compare(j, i)
    for part in ("lm", "units", "diagnostics", "predictions", "sensitivity", "boxcox", "wildboot", "avplot", "dfbeta", "predictive", "dispersion",
                 "correlogram", "dominance", "regimes", "mixed", "lincom", "equivalence", "compare", "spline", "quantile", "residual-lisa", "gwr", "joint",
                 "interaction", "iv", "weighted", "permutation", "negbin", "zip", "hurdle", "logit", "huber", "gamma", "ppml", "jackknife", "tobit", "lag",
                 "lag-code"):
        assert c.get(f"/api/analyses/{i}/{part}").status_code == 403, part


def test_predictions_match_statsmodels(client):
    import statsmodels.api as sm
    from scipy.stats import norm, t

    root, c = client
    i = run(c)
    r = c.get(f"/api/analyses/{i}/predictions?points=4")
    assert r.status_code == 200, r.text
    d = r.json()
    ctx = project_context_for(root)
    cj = cj_data(ctx, sp.spec(), sp.FINE_KEY)
    X = np.column_stack(cj["X"])[: cj["n"]]
    fit = sm.OLS(np.asarray(cj["y"][: cj["n"]]), X).fit(cov_type="HC1")
    grid = np.linspace(X[:, 1].min(), X[:, 1].max(), 4)
    at = np.tile(X.mean(axis=0), (4, 1))
    at[:, 1] = grid                                          # linear: the average prediction is the one at the means
    ref = fit.get_prediction(at).summary_frame(alpha=0.05)
    tq = t.ppf(0.975, cj["n"] - X.shape[1]) / norm.ppf(0.975)             # statsmodels' band is normal
    assert [row["x"] for row in d["rows"]] == pytest.approx(list(grid))
    assert [row["y"] for row in d["rows"]] == pytest.approx(list(ref["mean"]), rel=1e-9)
    half = np.array([row["hi"] - row["y"] for row in d["rows"]])
    assert half == pytest.approx(list((ref["mean_ci_upper"] - ref["mean"]) * tq), rel=1e-6)
    assert c.get(f"/api/analyses/{i}/predictions?x=3").status_code == 422
    assert c.get(f"/api/analyses/{i}/predictions?points=1").status_code == 422


def test_sensitivity_from_the_refit(client):
    from anora.stats.sensitivity import bound
    root, c = client
    i = run(c)
    r = c.get(f"/api/analyses/{i}/sensitivity")
    assert r.status_code == 200, r.text
    d = r.json()
    e = next(x for x in read_log(root) if x["id"] == i)
    row, logged = d["rows"][0], next(t for t in e["terms"] if t["role"] == "x")
    assert row["b"] == pytest.approx(logged["b"], rel=1e-9) and row["se"] == pytest.approx(logged["seC"], rel=1e-9)
    assert d["df"] == e["n"] - e["k"] and row["r2yd_x"] == pytest.approx(row["t"] ** 2 / (row["t"] ** 2 + d["df"]))
    bm = row["benchmarks"][0]
    assert bm["key"] == "lights" and [x["k"] for x in bm["bounds"]] == [1, 2, 3]
    assert bm["bounds"][0]["b"] == pytest.approx(bound(row["b"], row["se"], d["df"], bm["r2dxj_x"], bm["r2yxj_dx"])["b"])
    o = row["oster"]                                   # the long regression is the test itself
    assert o["b_long"] == pytest.approx(row["b"], rel=1e-9) and o["rmax"] == pytest.approx(min(1.3 * o["r2_long"], 1))
    assert o["delta"] is not None and o["r2_short"] <= o["r2_long"]


def test_added_variable_plot_has_the_coefficient_as_its_slope(client):
    root, c = client
    i = run(c)
    d = c.get(f"/api/analyses/{i}/avplot").json()
    e = next(x for x in read_log(root) if x["id"] == i)
    b = next(t for t in e["terms"] if t["role"] == "x")["b"]
    xs, ys = np.array([p["x"] for p in d["points"]]), np.array([p["y"] for p in d["points"]])
    assert len(xs) == e["n"] == d["n"] and abs(xs.mean()) < 1e-9                      # partialled on the intercept
    assert d["b"] == pytest.approx(b, rel=1e-9) and np.polyfit(xs, ys, 1)[0] == pytest.approx(b, rel=1e-9)
    assert c.get(f"/api/analyses/{i}/avplot?x=1").status_code == 422


def test_wild_cluster_bootstrap_of_a_clustered_test(client):
    root, c = client
    plain = run(c)
    assert c.get(f"/api/analyses/{plain}/wildboot").status_code == 409             # not clustered
    i = run(c, se=f"cl_{sp.TOP_KEY}")
    r = c.get(f"/api/analyses/{i}/wildboot")
    assert r.status_code == 200, r.text
    d = r.json()
    e = next(x for x in read_log(root) if x["id"] == i)
    xt = next(t for t in e["terms"] if t["role"] == "x")
    assert d["G"] == 3 and d["enumerated"] and d["B"] == 8 and d["t"] == pytest.approx(xt["b"] / xt["seR"], rel=1e-9)
    assert d["p"] in [k / 8 for k in range(1, 9)]
    assert c.get(f"/api/analyses/{i}/wildboot?x=2").status_code == 422


def test_poisson_predictions_by_the_delta_method(built):
    import statsmodels.api as sm

    ctx = project_context_for(built)
    s = sp.spec(model="poisson", se="robust", y={"key": "n_shrines", "tf": "none"}, x=[{"key": "lights", "tf": "none", "sign": "+"}],
                c=[])
    d = more.predictions_of(ctx, {"id": "p", "spec": s}, points=3)
    cj = cj_data(ctx, s, sp.FINE_KEY)
    n = cj["n"]
    X = np.column_stack(cj["X"])[:n]
    fit = sm.GLM(np.asarray(cj["y"][:n]), X, family=sm.families.Poisson()).fit(cov_type="HC0")
    V = fit.cov_params() * n / (n - 1)                               # Stata's poisson, vce(robust)
    for row in d["rows"]:
        avg = lambda b, g=row["x"]: np.exp(np.column_stack([X[:, 0], np.full(n, g)]) @ b).mean()
        grad = np.array([(avg(fit.params + h) - avg(fit.params - h)) / 2e-6 for h in np.eye(2) * 1e-6])
        assert row["y"] == pytest.approx(avg(fit.params), rel=1e-7)
        assert row["hi"] - row["y"] == pytest.approx(1.959963984540054 * np.sqrt(grad @ V @ grad), rel=1e-5)
    m = sm.Poisson(np.asarray(cj["y"][:n]), X).fit(disp=0, cov_type="HC0")
    me = m.get_margeff(at="overall", method="dydx")
    assert d["slope"]["b"] == pytest.approx(me.margeff[0], rel=1e-6)
    assert d["slope"]["se"] == pytest.approx(me.margeff_se[0] * np.sqrt(n / (n - 1)), rel=1e-4)


def test_residual_correlogram_is_moran_of_the_residuals(built):
    from anora.analysis.explore import band_moran
    ctx = project_context_for(built)
    s = sp.spec()
    d = more.correlogram_of(ctx, {"id": "r", "spec": s}, perms=99)
    cj = cj_data(ctx, s, sp.FINE_KEY)
    X = np.column_stack(cj["X"])
    resid = np.asarray(cj["y"]) - X @ np.linalg.lstsq(X, np.asarray(cj["y"]), rcond=None)[0]
    want = band_moran(ctx, sp.FINE_KEY, [int(i) for i in cj["idx"]], resid.tolist(), ctx.cuts_for(sp.FINE_KEY), 99, 1)
    nanify = (lambda rows: [float("nan") if b["I"] is None else b["I"] for b in rows])
    assert nanify(d["rows"]) == pytest.approx(nanify(want), rel=1e-9, nan_ok=True)
    pois = sp.spec(model="poisson", se="robust", y={"key": "n_shrines", "tf": "none"}, x=[{"key": "lights", "tf": "none", "sign": "+"}], c=[])
    assert more.correlogram_of(ctx, {"id": "p", "spec": pois}, perms=99)["model"] == "poisson"


def test_dominance_of_a_test(built):
    ctx = project_context_for(built)
    s = sp.spec()
    d = more.dominance_of(ctx, {"id": "d", "spec": s})
    assert [t["role"] for t in d["terms"]] == ["x"] * len(s["x"]) + ["c"] * len(s["c"])
    assert sum(t["share"] for t in d["terms"]) == pytest.approx(d["r2_full"] - d["r2_base"])
    cj = cj_data(ctx, s, s["unit"])                  # no fixed effects: beta is the slope on z-scores
    Z = np.column_stack([np.ones(cj["n"])] + [(np.asarray(c) - np.mean(c)) / np.std(c, ddof=1) for c in cj["X"][1:]])
    yz = (np.asarray(cj["y"]) - np.mean(cj["y"])) / np.std(cj["y"], ddof=1)
    assert [t["beta"] for t in d["terms"]] == pytest.approx(np.linalg.lstsq(Z, yz, rcond=None)[0][1:].tolist())
    with pytest.raises(ValueError, match="for OLS"):
        more.dominance_of(ctx, {"id": "p", "spec": {**s, "model": "poisson", "y": {"key": "n_shrines", "tf": "none"},
                                                     "x": [{"key": "lights", "tf": "none", "sign": "+"}], "c": []}})


def test_regimes_of_a_test(built):
    ctx = project_context_for(built)
    s = sp.spec(c=[])
    d = more.regimes_of(ctx, {"id": "g", "spec": s}, sp.TOP_KEY)
    cj = cj_data(ctx, s, s["unit"])
    X = np.column_stack(cj["X"][:1 + len(s["x"])])
    g = ctx.group_of(sp.TOP_KEY, s["unit"])
    for r in d["regimes"]:
        m = np.array([g[int(i)] == r["id"] for i in cj["idx"]])
        assert r["b"] == pytest.approx(np.linalg.lstsq(X[m], np.asarray(cj["y"])[m], rcond=None)[0].tolist())
    k = len(d["terms"])
    assert d["joint"]["df"] == (len(d["regimes"]) - 1) * k and len(d["cols"]) == k and d["terms"][0]["role"] == "const"
    # the lag model by regime (checked against spreg in test_spatial_lag)
    from anora.spatial.lag import gm_error_regimes, gm_lag_regimes
    from anora.spatial.moran import neighbours
    keep = [bool(g[int(i)]) for i in cj["idx"]]
    nb = neighbours(ctx, s, s["unit"], [i for i, k_ in zip(cj["idx"], keep, strict=True) if k_])["nb"]
    yk, gk = np.asarray(cj["y"])[keep], [g[int(i)] for i in cj["idx"] if g[int(i)]]
    lr = gm_lag_regimes(yk, X[keep], nb, gk)
    for m in ("lag", "error"):
        if "error" in d[m]:
            pytest.fail(d[m]["error"])
    assert d["lag"]["rho"] == lr["rho"] and d["lag"]["joint"] == lr["joint"] and d["lag"]["b"] == lr["b"]
    er = gm_error_regimes(yk, X[keep], nb, gk)
    assert d["error"]["lam"] == er["lam"] and d["error"]["b"] == er["b"] and "se_lam" not in d["error"]
    assert "se_lam" in more.regimes_of(ctx, {"id": "g", "spec": s}, sp.TOP_KEY, "white")["error"]
    with pytest.raises(ValueError, match="no hex groups"):
        more.regimes_of(ctx, {"id": "g", "spec": s}, "hex")



def test_boxcox_of_a_test(built):
    """fit_boxcox (checked against Stata in test_boxcox) on the test's outcome as recorded, its own transformation
    undone, with its variables and fixed effects; refusals."""
    from anora.stats.boxcox import fit_boxcox
    ctx = project_context_for(built)
    s = sp.spec(fe=sp.TOP_KEY)
    cj = cj_data(ctx, s, s["unit"])
    y0 = np.asarray(cj["y"])
    y = y0 - y0.min() + 1                               # an outcome above 0: the same column, shifted
    orig = more._data

    def shifted(c, spec):                               # the outcome as recorded, shifted above 0
        assert spec["y"]["tf"] == "none", "the test's transformation not undone"
        return {**orig(c, spec), "y": y.tolist()}
    r = fit_boxcox(y, np.column_stack(cj["X"]))
    for tf in ("none", "log1p", "z", "asinh"):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(more, "_data", shifted)
            d = more.boxcox_of(ctx, {"id": "b", "spec": {**s, "y": {**s["y"], "tf": tf}}})
        assert d["theta"] == r["theta"] and d["tests"] == r["tests"] and d["tf"] == tf and d["fe"]
        assert [t["b"] for t in d["terms"]] == r["b"][:len(d["terms"])] and d["terms"][0]["role"] == "const"
    if (y0 <= 0).any():
        with pytest.raises(ValueError, match="above 0"):
            more.boxcox_of(ctx, {"id": "b", "spec": s})
    with pytest.raises(ValueError, match="Poisson"):
        more.boxcox_of(ctx, {"id": "b", "spec": {**s, "model": "poisson"}})


def test_mixed_of_a_test(built):
    """The random intercept by the top grouping: fit_mixed (checked against Stata in test_mixed) on the test's units
    in a group, without its fixed effects; OLS beside it on the same units; refusals."""
    from anora.stats.mixed import fit_mixed
    ctx = project_context_for(built)
    s = sp.spec(c=[])
    cj = cj_data(ctx, s, s["unit"])
    X = np.column_stack(cj["X"][:1 + len(s["x"])])
    g = ctx.group_of(sp.TOP_KEY, s["unit"])
    keep = [bool(g[int(i)]) for i in cj["idx"]]
    yk, gk = np.asarray(cj["y"])[keep], [g[int(i)] for i in cj["idx"] if g[int(i)]]
    for m in ("reml", "ml"):
        d = more.mixed_of(ctx, {"id": "m", "spec": s}, sp.TOP_KEY, m)
        r = fit_mixed(yk, X[keep], gk, reml=m == "reml")
        assert [t["b"] for t in d["terms"]] == r["b"] and d["icc"] == r["icc"] and d["p_lr"] == r["p_lr"]
        assert [t["b_ols"] for t in d["terms"]] == pytest.approx(np.linalg.lstsq(X[keep], yk, rcond=None)[0].tolist())
        assert d["terms"][0]["role"] == "const" and d["n"] == sum(keep) and d["method"] == m
    d = more.mixed_of(ctx, {"id": "m", "spec": s}, sp.TOP_KEY, "ml", "robust")
    assert [t["se"] for t in d["terms"]] == fit_mixed(yk, X[keep], gk, reml=False, robust=True)["se"] and d["vc"] == "robust"
    with pytest.raises(ValueError, match="maximum likelihood"):
        more.mixed_of(ctx, {"id": "m", "spec": s}, sp.TOP_KEY, "reml", "robust")
    # a random slope on the first explanatory variable: fit_mixed_slope's (checked against Stata in test_mixed)
    from anora.stats.mixed import fit_mixed_slope
    d = more.mixed_of(ctx, {"id": "m", "spec": s}, sp.TOP_KEY, "reml", "model", 0)
    rs = fit_mixed_slope(yk, X[keep], 1, gk)
    sl = d["slope"]
    assert [z["slope"] for z in sl["groups"]] == rs["slopes"] and sl["lr"] == rs["lr"] and len(sl["groups"]) == 3
    d = more.mixed_of(ctx, {"id": "m", "spec": s}, sp.TOP_KEY)
    assert d["slope"] is None
    # fe_re_tests (checked against Stata in test_mixed), its numbers carried through
    from anora.stats.mixed import fe_re_tests
    fr = fe_re_tests(yk, X[keep], gk)
    assert d["tests"] == {k_: fr[k_] for k_ in ("h", "h_df", "h_p", "mundlak", "mundlak_df", "mundlak_p", "sd_u", "sd_e")}
    assert [t["b_fe"] for t in d["terms"]] == fr["b_fe"] and d["terms"][0]["b_fe"] is None
    # and where they cannot run, the reason, and no within-group b
    import anora.stats.mixed as mx

    def refuse(*a):
        raise ValueError("no variable varies within the groups")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(mx, "fe_re_tests", refuse)
        d = more.mixed_of(ctx, {"id": "m", "spec": s}, sp.TOP_KEY)
    assert d["tests"] == {"error": "no variable varies within the groups"} and all(t["b_fe"] is None for t in d["terms"])
    with pytest.raises(ValueError, match="model-based only"):
        more.mixed_of(ctx, {"id": "m", "spec": s}, sp.TOP_KEY, "ml", "robust", 0)
    with pytest.raises(ValueError, match="numbered 0 to"):
        more.mixed_of(ctx, {"id": "m", "spec": s}, sp.TOP_KEY, x=9)
    with pytest.raises(ValueError, match="no hex groups"):
        more.mixed_of(ctx, {"id": "m", "spec": s}, "hex")
    with pytest.raises(ValueError, match="reml or ml"):
        more.mixed_of(ctx, {"id": "m", "spec": s}, sp.TOP_KEY, "gee")
    # a Poisson test: fit_mepoisson (checked against Stata in test_mixed), with the test's exposure if any
    from anora.stats.mixed import fit_mepoisson
    pois = sp.spec(model="poisson", se="robust", y={"key": "n_shrines", "tf": "none"}, x=[{"key": "lights", "tf": "none", "sign": "+"}], c=[])
    cp = cj_data(ctx, pois, pois["unit"])
    kp = [bool(g[int(i)]) for i in cp["idx"]]
    Xp = np.column_stack(cp["X"][:2])[kp]
    off = None if cp.get("off") is None else np.asarray(cp["off"])[kp]
    for m, nq in (("aghq", 30), ("laplace", 1)):
        d = more.mixed_of(ctx, {"id": "p", "spec": pois}, sp.TOP_KEY, m)
        r = fit_mepoisson(np.asarray(cp["y"])[kp], Xp, [g[int(i)] for i in cp["idx"] if g[int(i)]], off, nq)
        assert [t["b"] for t in d["terms"]] == r["b"] and [t["b_ols"] for t in d["terms"]] == r["b_pois"]
        assert d["model"] == "poisson" and d["method"] == m and d["ll_ols"] == r["ll_pois"] and d["icc"] is None and d["tests"] is None
    assert more.mixed_of(ctx, {"id": "p", "spec": pois}, sp.TOP_KEY)["method"] == "aghq"
    # negative binomial counts: fit_menbreg (checked against Stata in test_mixed)
    from anora.stats.mixed import fit_menbreg
    r = fit_menbreg(np.asarray(cp["y"])[kp], Xp, [g[int(i)] for i in cp["idx"] if g[int(i)]], off)
    d = more.mixed_of(ctx, {"id": "p", "spec": pois}, sp.TOP_KEY, "nb")
    assert [t["b"] for t in d["terms"]] == r["b"] and [t["b_ols"] for t in d["terms"]] == r["b_nb"]
    assert d["alpha"] == r["alpha"] > 0 and d["sd_u"] > 0 and d["ll_ols"] == r["ll_nb"] and d["method"] == "nb"
    with pytest.raises(ValueError, match="aghq or laplace"):
        more.mixed_of(ctx, {"id": "p", "spec": pois}, sp.TOP_KEY, "reml")
    with pytest.raises(ValueError, match="no random slope"):
        more.mixed_of(ctx, {"id": "p", "spec": pois}, sp.TOP_KEY, x=0)
    # a 0/1 outcome by melogit (checked against Stata in test_mixed)
    from anora.stats.mixed import fit_melogit
    sb = sp.spec(y={"key": "d", "tf": "none"}, c=[])
    cb = cj_data(ctx, sb, sb["unit"])
    kb = [bool(g[int(i)]) for i in cb["idx"]]
    r = fit_melogit(np.asarray(cb["y"])[kb], np.column_stack(cb["X"][:1 + len(sb["x"])])[kb], [g[int(i)] for i in cb["idx"] if g[int(i)]])
    d = more.mixed_of(ctx, {"id": "b", "spec": sb}, sp.TOP_KEY, "logit")
    assert [t["b"] for t in d["terms"]] == r["b"] and [t["b_ols"] for t in d["terms"]] == r["b_logit"]
    assert d["icc"] == r["icc"] and d["ll_ols"] == r["ll_logit"] and d["sd_e"] is None and d["tests"] is None and d["slope"] is None
    with pytest.raises(ValueError, match="logit random intercept"):
        more.mixed_of(ctx, {"id": "b", "spec": sb}, sp.TOP_KEY, "logit", x=0)
    with pytest.raises(ValueError, match="0 or 1"):
        more.mixed_of(ctx, {"id": "m", "spec": s}, sp.TOP_KEY, "logit")

@pytest.mark.parametrize("se", ["classical", "hc1", "cl_" + sp.TOP_KEY])
def test_lincom_matches_statsmodels(built, se):
    import statsmodels.api as sm
    ctx = project_context_for(built)
    s = sp.spec(se=se)
    k = len(s["x"]) + len(s["c"])
    w = [1.0, -1.0] + [0.0] * (k - 2) if k > 1 else [2.0]
    r = more.lincom_of(ctx, {"id": "l", "spec": s}, w)
    cj = cj_data(ctx, s, s["unit"])
    X = np.column_stack(cj["X"])
    kw = ({"cov_type": "HC1"} if se == "hc1" else
          {"cov_type": "cluster", "cov_kwds": {"groups": cj["cl"]}} if se.startswith("cl_") else {})
    fit = sm.OLS(np.asarray(cj["y"]), X).fit(use_t=True, **kw)        # t, as Stata after robust OLS
    tt = fit.t_test(np.r_[0.0, w, np.zeros(X.shape[1] - 1 - k)])
    assert r["est"] == pytest.approx(float(tt.effect[0]), rel=1e-9)
    assert r["se"] == pytest.approx(float(tt.sd[0, 0]), rel=1e-6)
    if not se.startswith("cl_"):              # clustered: Stata's G - 1 df, statsmodels' n - k
        assert r["p"] == pytest.approx(float(tt.pvalue), rel=1e-6)
    with pytest.raises(ValueError, match="weights"):
        more.lincom_of(ctx, {"id": "l", "spec": s}, [1.0])
    with pytest.raises(ValueError, match="every weight"):
        more.lincom_of(ctx, {"id": "l", "spec": s}, [0.0] * k)


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_spline_matches_statsmodels(built, se):
    import statsmodels.api as sm

    from anora.stats.spline import knots_for, rcs_terms
    ctx = project_context_for(built)
    s = sp.spec(se=se)
    r = more.spline_of(ctx, {"id": "s", "spec": s}, 0, 3)
    cj = cj_data(ctx, s, s["unit"])
    X0 = np.column_stack(cj["X"])
    y = np.asarray(cj["y"])
    t = knots_for(X0[:, 1], 3)
    assert r["knots"] == pytest.approx(t)
    X = np.column_stack([X0, rcs_terms(X0[:, 1], t)])
    fit = sm.OLS(y, X).fit(use_t=True, **({"cov_type": "HC1"} if se == "hc1" else {}))
    k = X.shape[1]
    R = np.zeros((1, k))
    R[0, -1] = 1
    wt = fit.wald_test(R, scalar=True)
    assert r["nonlinear"]["stat"] == pytest.approx(float(wt.statistic), rel=1e-6)
    assert r["nonlinear"]["p"] == pytest.approx(float(wt.pvalue), rel=1e-6) and r["nonlinear"]["df"] == [1, int(fit.df_resid)]
    R2 = np.zeros((2, k))
    R2[0, 1] = R2[1, -1] = 1
    assert r["overall"]["stat"] == pytest.approx(float(fit.wald_test(R2, scalar=True).statistic), rel=1e-6)
    if se == "classical":                                         # nested models: the same F as anova's
        sse0 = float(sm.OLS(y, X0).fit().ssr)
        assert r["nonlinear"]["stat"] == pytest.approx((sse0 - fit.ssr) / (fit.ssr / fit.df_resid), rel=1e-9)
    med = float(np.median(X0[:, 1]))
    row = r["rows"][-1]
    c = np.zeros(k)
    c[1], c[-1] = row["x"] - med, (rcs_terms([row["x"]], t) - rcs_terms([med], t))[0, 0]
    assert row["y"] == pytest.approx(float(c @ fit.params), rel=1e-9)
    assert len(r["rows"]) == more.SPLINE_POINTS and r["rows"][0]["x"] == pytest.approx(X0[:, 1].min())
    with pytest.raises(ValueError):
        more.spline_of(ctx, {"id": "s", "spec": s}, 0, 6)


def test_predictive_press_and_block_cv(built):
    import statsmodels.api as sm
    from statsmodels.stats.outliers_influence import OLSInfluence
    ctx = project_context_for(built)
    s = sp.spec()
    group = sp.TOP_KEY
    r = more.predictive_of(ctx, {"id": "o", "spec": s}, group)
    cj = cj_data(ctx, s, s["unit"])
    X = np.column_stack(cj["X"])
    y = np.asarray(cj["y"])
    sst = float(np.sum((y - y.mean()) ** 2))
    fit = sm.OLS(y, X).fit()
    assert r["full"]["r2"] == pytest.approx(fit.rsquared, rel=1e-9)
    assert r["full"]["r2_loo"] == pytest.approx(1 - OLSInfluence(fit).ess_press / sst, rel=1e-9)
    Xr = np.delete(X, range(1, 1 + len(s["x"])), axis=1)
    assert r["without"]["r2_loo"] == pytest.approx(1 - OLSInfluence(sm.OLS(y, Xr).fit()).ess_press / sst, rel=1e-9)
    of = ctx.group_of(group, s["unit"])
    g = np.array([of[int(i)] or "" for i in cj["idx"]])
    pred = np.empty(len(y))
    for lab in set(g) - {""}:
        held = g == lab
        pred[held] = X[held] @ sm.OLS(y[~held], X[~held]).fit().params
    m = g != ""
    assert r["block"]["G"] == len(set(g) - {""}) and r["block"]["held"] == int(m.sum())
    assert r["block"]["r2"] == pytest.approx(1 - np.sum((y[m] - pred[m]) ** 2) / np.sum((y[m] - y[m].mean()) ** 2), rel=1e-9)
    assert more.predictive_of(ctx, {"id": "o", "spec": s})["block"] is None
    with pytest.raises(ValueError):
        more.predictive_of(ctx, {"id": "o", "spec": s}, "nowhere")


@pytest.mark.parametrize("model", ["ols", "poisson"])
def test_compare_matches_a_stacked_fit(built, model):
    """suest's covariance of two fits is the clustered (by unit) covariance of the two stacked as one fit."""
    import statsmodels.api as sm
    from scipy.linalg import block_diag
    ctx = project_context_for(built)
    if model == "ols":
        a = sp.spec()
        o = sp.spec(c=[], se="classical")
    else:
        kw = {"model": "poisson", "se": "robust", "y": {"key": "n_shrines", "tf": "none"}, "x": [{"key": "lights", "tf": "none", "sign": "+"}]}
        a = sp.spec(**kw, c=[])
        o = sp.spec(**kw, c=[{"key": "welfare", "tf": "none"}])
    r = more.compare_of(ctx, {"id": "a", "spec": a}, {"id": "b", "spec": o}, 0, 0.1)
    ca, cb = cj_data(ctx, a, a["unit"]), cj_data(ctx, o, o["unit"])
    Xa, Xb = np.column_stack(ca["X"]), np.column_stack(cb["X"])
    y = np.r_[np.asarray(ca["y"]), np.asarray(cb["y"])]
    X = block_diag(Xa, Xb)
    groups = np.r_[[int(i) for i in ca["idx"]], [int(i) for i in cb["idx"]]]
    kw = {"cov_type": "cluster", "cov_kwds": {"groups": groups, "use_correction": False}}
    fit = (sm.OLS(y, X).fit(**kw) if model == "ols" else sm.GLM(y, X, family=sm.families.Poisson()).fit(**kw))
    G = len(set(groups))
    c = np.zeros(X.shape[1])
    c[1], c[Xa.shape[1] + 1] = 1, -1
    assert r["diff"] == pytest.approx(float(c @ fit.params), rel=1e-6)
    assert r["se"] == pytest.approx(float(np.sqrt(c @ fit.cov_params() @ c * G / (G - 1))), rel=1e-5)
    assert r["G"] == G and r["cluster"] is None and r["n_both"] == len(set(ca["idx"]) & set(cb["idx"]))
    assert r["p_tost"] is None or 0 <= r["p_tost"] <= 1
    if model == "ols":                                         # both clustered alike: summed over their clusters
        cl = f"cl_{sp.TOP_KEY}"
        rc = more.compare_of(ctx, {"id": "a", "spec": sp.spec(se=cl)}, {"id": "b", "spec": sp.spec(c=[], se=cl)}, 0, 0.1)
        lab = np.r_[list(ca["cl"] if ca["cl"] is not None else cj_data(ctx, sp.spec(se=cl), a["unit"])["cl"]),
                    list(cj_data(ctx, sp.spec(c=[], se=cl), a["unit"])["cl"])]
        fc = sm.OLS(y, X).fit(cov_type="cluster", cov_kwds={"groups": np.unique(lab.astype(str), return_inverse=True)[1],
                                                           "use_correction": False})
        Gc = len(set(lab.astype(str)))
        assert rc["cluster"] == cl and rc["G"] == Gc
        assert rc["se"] == pytest.approx(float(np.sqrt(c @ fc.cov_params() @ c * Gc / (Gc - 1))), rel=1e-5)
        # samples that differ by a whole cluster: clustered by the groups' own ids, not each sample's codes
        cx = copy.deepcopy(ctx)
        u = a["unit"]
        gid = cx.group_of(sp.TOP_KEY, u)
        first = min(g for g in gid if g)
        t = cx.tables[u]
        t.columns["lights2"] = [None if gid[i] == first else v for i, v in enumerate(t.columns["lights"])]
        cx.variables["lights2"] = copy.copy(cx.variables["lights"])
        cx.variables["lights2"].key = "lights2"
        sa, sb = sp.spec(se=cl, c=[]), sp.spec(se=cl, c=[{"key": "lights2", "tf": "none"}])
        rm = more.compare_of(cx, {"id": "a", "spec": sa}, {"id": "b", "spec": sb}, 0, 0.1)
        da, db = cj_data(cx, sa, u), cj_data(cx, sb, u)
        Xs = block_diag(np.column_stack(da["X"]), np.column_stack(db["X"]))
        gs = np.unique(np.r_[[gid[int(i)] for i in da["idx"]], [gid[int(i)] for i in db["idx"]]], return_inverse=True)[1]
        fm = sm.OLS(np.r_[da["y"], db["y"]], Xs).fit(cov_type="cluster", cov_kwds={"groups": gs, "use_correction": False})
        cm = np.zeros(Xs.shape[1])
        cm[1], cm[len(da["X"]) + 1] = 1, -1
        Gm = len(set(gs))
        assert rm["G"] == Gm == len({g for g in gid if g}) and rm["n_both"] < rm["n_a"]
        assert rm["se"] == pytest.approx(float(np.sqrt(cm @ fm.cov_params() @ cm * Gm / (Gm - 1))), rel=1e-5)
        zs = [sp.spec(x=[{"key": "n_shrines", "tf": "z", "sign": "+"}], c=c_) for c_ in ([], [{"key": "lights2", "tf": "none"}])]
        with pytest.raises(ValueError, match="standardised"):
            more.compare_of(cx, {"id": "a", "spec": zs[0]}, {"id": "b", "spec": zs[1]}, 0, 0.1)
        ya = sp.spec(y={"key": "composite", "tf": "none"}, c=[], composite=["welfare", "n_shrines"])
        with pytest.raises(ValueError, match="composite"):                 # checked before anything is fitted
            more.compare_of(ctx, {"id": "a", "spec": ya}, {"id": "b", "spec": {**ya, "composite": ["welfare"]}}, 0, 0.1)
    for bad in ({"id": "a", "spec": a}, {"id": "c", "spec": sp.spec(model="poisson" if model == "ols" else "ols")}):
        with pytest.raises(ValueError):
            more.compare_of(ctx, {"id": "a", "spec": a}, bad, 0, 0.1)


def test_dfbeta_matches_statsmodels(built):
    import statsmodels.api as sm
    from statsmodels.stats.outliers_influence import OLSInfluence
    ctx = project_context_for(built)
    s = sp.spec()
    cj = cj_data(ctx, s, s["unit"])
    X = np.column_stack(cj["X"])
    y = np.asarray(cj["y"])
    ref = OLSInfluence(sm.OLS(y, X).fit()).dfbetas[:, 1]
    r = more.dfbeta_of(ctx, {"id": "f", "spec": s}, 0)
    assert r["n"] == len(y) and r["cut"] == pytest.approx(2 / np.sqrt(len(y)))
    assert r["over"] == int(np.sum(np.abs(ref) > r["cut"])) and r["none"] == 0
    top = np.argsort(-np.abs(ref), kind="stable")[:more.DFBETA_TOP]
    assert [x["dfbeta"] for x in r["rows"]] == pytest.approx(ref[top].tolist(), rel=1e-8)
    assert [x["dfbeta"] for x in r["all"]] == pytest.approx(ref.tolist(), rel=1e-8)
    i = int(top[0])                                             # the refit without the first unit listed
    keep = np.arange(len(y)) != i
    assert r["rows"][0]["b_without"] == pytest.approx(float(np.linalg.lstsq(X[keep], y[keep], rcond=None)[0][1]), rel=1e-9)
    with pytest.raises(ValueError):
        more.dfbeta_of(ctx, {"id": "f", "spec": s}, len(s["x"]))


def test_a_check_refuses_a_spec_that_no_longer_validates(built):
    """A logged test whose variable was removed since is refused by name, not a KeyError deep in the refit."""
    s = {**sp.spec(), "x": [{"key": "gone", "tf": "none", "sign": "+"}]}
    with pytest.raises(ValueError, match="unknown variable gone"):
        more.diagnostics_of(project_context_for(built), {"id": "z", "spec": s})


def test_a_check_takes_an_old_entry_without_weights(built):
    """The viewer validated logged (v1) entries leniently: no neighbour weights is not a reason to refuse a check."""
    s = {**sp.spec(), "weights": None}
    assert more.diagnostics_of(project_context_for(built), {"id": "w", "spec": s})["n"] > 0


def test_added_controls_are_validated_alone(built):
    """IV's instruments and the WLS weight join as controls; the cap of 20 is the logged test's, so a test with 20
    controls can still take one more, while a repeat or unknown variable is refused."""
    ctx = project_context_for(built)
    s = sp.spec()
    many = {**s, "c": [{"key": f"k{i}", "tf": "none"} for i in range(20)]}     # its own controls are not rechecked
    assert len(more._plus(ctx, many, ["f"], "the weight")["c"]) == 21
    with pytest.raises(ValueError, match="the weight: a variable appears twice"):
        more._plus(ctx, s, ["lights"], "the weight")
    with pytest.raises(ValueError, match="the instruments: unknown variable"):
        more._plus(ctx, s, ["nowhere"], "the instruments")


def test_a_leverage_one_unit_is_left_out(built):
    """A unit alone in its fixed-effect group has leverage 1: no DFBETAS and no leave-one-out prediction. Every
    other unit's still matches statsmodels (DFBETAS) and a brute-force refit without it (PRESS)."""
    import statsmodels.api as sm
    from statsmodels.stats.outliers_influence import OLSInfluence
    ctx = copy.deepcopy(project_context_for(built))
    s = sp.spec(fe=sp.TOP_KEY)
    i0 = int(cj_data(ctx, s, s["unit"])["idx"][0])
    ctx.group_ids[s["unit"]][sp.TOP_KEY] = [*ctx.group_ids[s["unit"]][sp.TOP_KEY]]   # a copy, then its own group
    ctx.group_ids[s["unit"]][sp.TOP_KEY][i0] = "alone"
    cj = cj_data(ctx, s, s["unit"])
    X = np.column_stack(cj["X"])
    y = np.asarray(cj["y"])
    lone = [int(i) for i in cj["idx"]].index(i0)
    assert X.shape[1] > 1 + len(s["x"]) + len(s["c"])                              # the fixed effects are columns
    r = more.dfbeta_of(ctx, {"id": "f", "spec": s}, 0)
    t = ctx.tables[s["unit"]]
    assert r["none"] == 1 and t.ids[i0] not in {u["id"] for u in r["all"]}
    with np.errstate(divide="ignore", invalid="ignore"):
        ref = np.delete(OLSInfluence(sm.OLS(y, X).fit()).dfbetas[:, 1], lone)
    assert [u["dfbeta"] for u in r["all"]] == pytest.approx(ref.tolist(), rel=1e-8)
    ok = np.arange(len(y)) != lone
    pred = np.array([X[i] @ np.linalg.lstsq(X[np.arange(len(y)) != i], y[np.arange(len(y)) != i], rcond=None)[0]
                     for i in np.flatnonzero(ok)])
    yo = y[ok]
    f = more.predictive_of(ctx, {"id": "o", "spec": s})["full"]
    assert f["n_loo"] == len(y) - 1
    assert f["r2_loo"] == pytest.approx(1 - np.sum((yo - pred) ** 2) / np.sum((yo - yo.mean()) ** 2), rel=1e-9)


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_equivalence_matches_statsmodels(built, se):
    import statsmodels.api as sm
    from scipy.stats import t as t_dist
    ctx = project_context_for(built)
    s = sp.spec(se=se)
    cj = cj_data(ctx, s, s["unit"])
    X = np.column_stack(cj["X"])
    y = np.asarray(cj["y"])
    fit = sm.OLS(y, X).fit(use_t=True, **({"cov_type": "HC1"} if se == "hc1" else {}))
    r = more.equivalence_of(ctx, {"id": "q", "spec": s}, 0, 0.1)
    bound = 0.1 * np.std(y, ddof=1) / np.std(X[:, 1], ddof=1)
    assert r["bound"] == pytest.approx(bound, rel=1e-12) and r["std"] == 0.1
    df = fit.df_resid
    lo = fit.t_test((np.eye(X.shape[1])[1:2], [-bound]))       # H0: b <= -bound, rejected for large t
    hi = fit.t_test((np.eye(X.shape[1])[1:2], [bound]))       # H0: b >= bound, rejected for small t
    assert r["p_lower"] == pytest.approx(float(t_dist.sf(float(np.ravel(lo.tvalue)[0]), df)), rel=1e-6)
    assert r["p_upper"] == pytest.approx(float(t_dist.cdf(float(np.ravel(hi.tvalue)[0]), df)), rel=1e-6)
    assert r["p"] == max(r["p_lower"], r["p_upper"])
    ci = fit.conf_int(alpha=0.1)[1]
    assert (r["lo"], r["hi"]) == (pytest.approx(ci[0], rel=1e-6), pytest.approx(ci[1], rel=1e-6))
    assert (r["p"] < 0.05) == (-bound < r["lo"] and r["hi"] < bound)
    g = more.equivalence_of(ctx, {"id": "q", "spec": s}, 0, bound=1e9)    # a huge bound: equivalent
    assert g["std"] is None and g["p"] < 1e-6
    for bad in ({"x": len(s["x"])}, {"std": 0.0}, {"bound": -1.0}, {"std": float("nan")}):
        with pytest.raises(ValueError):
            more.equivalence_of(ctx, {"id": "q", "spec": s}, **bad)


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_joint_wald_matches_statsmodels(built, se):
    import statsmodels.api as sm
    ctx = project_context_for(built)
    s = sp.spec(se=se)
    k = len(s["x"]) + len(s["c"])
    if k < 2:
        pytest.skip("one term")
    r = more.joint_of(ctx, {"id": "j", "spec": s}, [0, 1])
    cj = cj_data(ctx, s, s["unit"])
    X = np.column_stack(cj["X"])
    fit = sm.OLS(np.asarray(cj["y"]), X).fit(use_t=True, **({"cov_type": "HC1"} if se == "hc1" else {}))
    R = np.zeros((2, X.shape[1]))
    R[0, 1] = R[1, 2] = 1
    ft = fit.f_test(R)
    assert r["stat"] == pytest.approx(float(ft.fvalue), rel=1e-6) and r["df"] == [2, int(ft.df_denom)]
    assert r["p"] == pytest.approx(float(ft.pvalue), rel=1e-6)
    for bad in ([0], [0, 0], [0, k], 0, [0.5, 1]):
        with pytest.raises(ValueError, match="two or more"):
            more.joint_of(ctx, {"id": "j", "spec": s}, bad)


def test_residual_lisa_of_a_test(built):
    from anora.spatial.lisa import local_moran
    from anora.spatial.moran import neighbours
    ctx = project_context_for(built)
    s = sp.spec()
    d = more.residual_lisa_of(ctx, {"id": "r", "spec": s}, perms=99)
    cj = cj_data(ctx, s, s["unit"])
    X = np.column_stack(cj["X"])
    resid = np.asarray(cj["y"]) - X @ np.linalg.lstsq(X, np.asarray(cj["y"]), rcond=None)[0]
    want = local_moran(resid.tolist(), neighbours(ctx, s, s["unit"], cj["idx"])["nb"], 99, 1, 0.05, "fdr")
    assert [r["value"] for r in d["rows"]] == pytest.approx(resid.tolist(), abs=1e-9)
    assert [r["cluster"] for r in d["rows"]] == list(want["cluster"]) and sum(d["counts"].values()) == d["n"]


def test_gwr_of_a_test_passes_its_units(built, monkeypatch):
    ctx = project_context_for(built)
    s = sp.spec(fe=sp.TOP_KEY)
    seen = {}

    def fake(y, X, lon, lat):
        seen.update(y=y, X=X, lon=lon, lat=lat)
        n, k = X.shape
        return {"bw": 9, "aicc": 1.0, "tr_s": 2.0, "r2": 0.5, "beta": [[0.0] * k] * n, "se": [[1.0] * k] * n}
    monkeypatch.setattr(more, "gwr", fake)
    d = more.gwr_of(ctx, {"id": "g", "spec": s})
    cj = cj_data(ctx, s, s["unit"])
    cen = ctx.geometry[s["unit"]].centroids
    assert seen["X"].shape[1] == 1 + len(s["x"]) + len(s["c"])          # the fixed effects left out
    assert seen["lon"] == [cen[int(i)][0] for i in cj["idx"]] and d["fe"] and len(d["rows"]) == cj["n"]
    assert [t["role"] for t in d["terms"]] == ["const", "x", "c"]


def test_gwr_of_a_test_refuses_few_units(built):
    ctx = project_context_for(built)                 # the made-up project has 36 units: too few for GWR
    with pytest.raises(ValueError, match="at least"):
        more.gwr_of(ctx, {"id": "g", "spec": sp.spec()})
    with pytest.raises(ValueError, match="Poisson"):
        more.gwr_of(ctx, {"id": "g", "spec": {**sp.spec(), "model": "poisson"}})


def test_quantile_of_a_test(built):
    from anora.stats.quantreg import rq
    ctx = project_context_for(built)
    s = sp.spec(fe=sp.TOP_KEY)
    d = more.quantile_of(ctx, {"id": "q", "spec": s}, 0.5)
    cj = cj_data(ctx, s, s["unit"])
    X = np.column_stack(cj["X"])
    want = rq(cj["y"], X, 0.5)
    assert [t["b"] for t in d["terms"]] == pytest.approx(want["b"][1:1 + len(d["terms"])])
    assert d["fe"] and d["terms"][0]["lo"] < d["terms"][0]["b"] < d["terms"][0]["hi"]
    with pytest.raises(ValueError, match="Poisson"):
        more.quantile_of(ctx, {"id": "p", "spec": {**s, "model": "poisson", "fe": None}})


def test_poisson_dispersion(built):
    ctx = project_context_for(built)
    s = sp.spec(model="poisson", se="robust", y={"key": "n_shrines", "tf": "none"}, x=[{"key": "lights", "tf": "none", "sign": "+"}],
                c=[])
    d = more.dispersion_of(ctx, {"id": "p", "spec": s})
    assert d["k"] == 2 and d["df"] == d["n"] - 2 and d["pearson"]["ratio"] == pytest.approx(d["pearson"]["stat"] / d["df"])
    assert 0 <= d["nb2"]["p"] <= 1 and d["nb1"]["dispersion"] > 0
    nb = more.negbin_of(ctx, {"id": "p", "spec": s})
    pf = more._refit(ctx, s)
    assert nb["terms"][0]["b_poisson"] == pytest.approx(float(pf[3][1]), rel=1e-12) and nb["alpha"] > 0
    assert nb["aic_poisson"] == pytest.approx(d["ic"]["aic"], rel=1e-9) and 0 <= nb["lr"]["p"] <= 0.5
    with pytest.raises(ValueError, match="OLS"):
        more.negbin_of(ctx, {"id": "o", "spec": sp.spec()})
    real = more.cj_data                                # a quarter of the counts set to 0: excess zeros to fit
    def inflated(*a, **k):
        d = real(*a, **k)
        y = np.asarray(d["y"], dtype=np.float64).copy()
        y[::4] = 0.0
        return {**d, "y": y}
    more.cj_data = inflated
    try:
        zp = more.zip_of(ctx, {"id": "p", "spec": s})
        zv = more.zip_of(ctx, {"id": "p", "spec": s}, inflate="vars")
        hu = more.hurdle_of(ctx, {"id": "p", "spec": s})
        cj = inflated(ctx, s, s["unit"])
    finally:
        more.cj_data = real
    assert 0.05 < zp["pi"] < 0.6 and zp["pi_lo"] < zp["pi"] < zp["pi_hi"] and zp["aic"] < zp["aic_poisson"]
    assert zp["zeros"]["predicted_poisson"] < zp["zeros"]["predicted"] <= zp["zeros"]["observed"] + 1
    with pytest.raises(ValueError, match="OLS"):
        more.zip_of(ctx, {"id": "o", "spec": sp.spec()})
    assert zv["inflate"] == "vars" and zv["pi_lo"] is None and all("g" in t and t["se_g"] > 0 for t in zv["terms"])
    assert zv["aic"] - zp["aic"] <= 2 * len(zv["terms"]) + 1e-6   # the larger inflation fits at least as well
    assert zv["terms"][0]["b"] != zp["terms"][0]["b"] and "g" not in zp["terms"][0]
    import statsmodels.api as sm

    from anora.stats.hurdle import fit_truncated_poisson
    Xh, yh = np.column_stack(cj["X"]), np.asarray(cj["y"], dtype=np.float64)
    oh = np.zeros(len(yh)) if cj["off"] is None else np.asarray(cj["off"], dtype=np.float64)
    pos = yh > 0
    lg = sm.Logit(pos.astype(float), Xh).fit(disp=0)
    tp = fit_truncated_poisson(Xh[pos], yh[pos], oh[pos], None if cj["cl"] is None else np.asarray(cj["cl"])[pos])
    h0 = hu["terms"][0]
    assert h0["g"] == pytest.approx(lg.params[1], rel=1e-7) and h0["b"] == pytest.approx(tp["b"][1], rel=1e-10)
    assert hu["zeros"] == int((~pos).sum()) and hu["dropped"] == 0
    assert hu["aic"] == pytest.approx(-2 * (lg.llf + tp["ll"]) + 2 * 2 * Xh.shape[1], rel=1e-8)
    with pytest.raises(ValueError, match="OLS"):
        more.hurdle_of(ctx, {"id": "o", "spec": sp.spec()})
    more.cj_data = lambda *a, **k: {**real(*a, **k), "y": np.minimum(yh, 1.0)}
    try:
        with pytest.raises(ValueError, match="every positive count is 1"):
            more.hurdle_of(ctx, {"id": "p", "spec": s})
    finally:
        more.cj_data = real
    with pytest.raises(ValueError, match="inflate"):
        more.zip_of(ctx, {"id": "p", "spec": s}, inflate="x")
    with pytest.raises(ValueError, match="dist"):
        more.zip_of(ctx, {"id": "p", "spec": s}, dist="zigp")
    with pytest.raises(ValueError, match="dist"):
        more.hurdle_of(ctx, {"id": "p", "spec": s}, dist="zigp")
    # the hurdle's count part negative binomial: fit_truncated_nb (checked against Stata in test_hurdle), or its refusal
    from anora.stats.hurdle import fit_truncated_nb
    more.cj_data = inflated
    try:
        try:
            tn = fit_truncated_nb(Xh[pos], yh[pos], oh[pos], None if cj["cl"] is None else np.asarray(cj["cl"])[pos])
        except ValueError as err:
            with pytest.raises(ValueError, match=str(err)[:15]):
                more.hurdle_of(ctx, {"id": "p", "spec": s}, dist="negbin")
        else:
            hn = more.hurdle_of(ctx, {"id": "p", "spec": s}, dist="negbin")
            assert hn["dist"] == "negbin" and hn["terms"][0]["b"] == pytest.approx(tn["b"][1], rel=1e-8)
            assert hn["alpha"] == pytest.approx(tn["alpha"], rel=1e-7)
            assert hn["terms"][0]["g"] == hu["terms"][0]["g"]              # the any-count logit is the same
    finally:
        more.cj_data = real
    assert hu["dist"] == "poisson" and hu["alpha"] is None
    # dist negbin: fit_zinb (checked against Stata in test_zeroinfl) on the same refit, or its refusal carried through
    from anora.stats.zeroinfl import fit_zinb
    more.cj_data = inflated
    try:
        Xz = np.column_stack(cj["X"])
        try:
            fz = fit_zinb(Xz, cj["y"], zp_b := more._refit(ctx, s)[3], cj["off"], cj["cl"])
        except ValueError as err:
            with pytest.raises(ValueError, match=str(err)[:15]):
                more.zip_of(ctx, {"id": "p", "spec": s}, dist="negbin")
        else:
            zn = more.zip_of(ctx, {"id": "p", "spec": s}, dist="negbin")
            assert zn["dist"] == "negbin" and zn["terms"][0]["b"] == fz["b"][1] and zn["alpha"] == fz["alpha"] > 0
            assert zn["aic"] == -2 * fz["ll"] + 2 * (Xz.shape[1] + 2) and zn["aic_nb"] == -2 * fz["ll_nb"] + 2 * (Xz.shape[1] + 1)
            assert len(zp_b) == Xz.shape[1]
    finally:
        more.cj_data = real
    assert zp["dist"] == "poisson" and zp["alpha"] is None and zp["aic_nb"] is None


# ---- the flags ------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def base(built):
    ctx = project_context_for(built)
    s = sp.spec()
    return ctx, entry_of(s, run_spec(ctx, s, sp.FINE_KEY, True), 1, "2026-12-01T00:00:00.000Z", "x")


def keys(e, ctx=None, codebook=None):
    return [f["key"] for f in fl.flags(e, ctx, codebook)]


def test_flags_on_crafted_entries(base):
    ctx, e0 = base
    e = copy.deepcopy(e0)
    x = e["terms"][1]
    # A calm entry: nothing raised.
    x.update(pR=0.01, pH=0.01, pK=[0.01] * 4, placebo={"p": 0.01, "capped": False})
    e.update(moran={"I": 0.01, "EI": -0.03, "p": 0.6, "w": "contiguity"}, G=None, few=False,
             distinct={"n_shrines": {"k": 30, "m": 36, "whole": True}})
    e["frag"] = {"lev": {"h": 0.1, "mean": 0.08, "name": "District 00"},
                 "top": {"name": "District 01", "D": 0.2,
                         "fit": {"n": 35, "b": [t["b"] for t in e["terms"]], "p": [0.01] * 3}},
                 "drop": {"skipped": "why"}, "lopo": []}
    assert fl.flags(e, ctx) == []

    def with_(**kw):
        x2 = copy.deepcopy(e)
        for k, v in kw.items():
            x2[k] = v
        return x2

    cl = with_(spec={**e["spec"], "se": f"cl_{sp.TOP_KEY}"}, G=3)
    got = fl.flags(cl, ctx)
    assert got[0] == {"key": "few_clusters", "severity": "warning", "term": "n_shrines", "text":
                      "Only 3 clusters: clustered SEs with fewer than about 30 clusters are unreliable and usually too "
                      "small (Cameron, Gelbach and Miller 2008). Do not rest a conclusion on this p; a wild cluster "
                      "bootstrap (Stata's boottest) is the standard remedy."}
    few = fl.flags(with_(few=True, n=12, k=3), ctx)
    assert few[0]["text"] == ("No p-value: 12 first-level administrative subdivisions of the country leave 9 residual "
                              "degrees of freedom, fewer than 10.")
    t = copy.deepcopy(e)
    t["terms"][1].update(pH=0.2, pK=[0.01, None, 0.2, 0.3], placebo={"p": 0.2, "capped": True})
    t["moran"] = {"I": 0.4, "EI": -0.03, "p": 0.001, "w": "contiguity"}
    got = {f["key"]: f["text"] for f in fl.flags(t, ctx)}
    assert list(got) == ["independent_only", "moran", "placebo_capped", "conley_not_pd"]
    assert got["moran"] == ("The residuals are spatially clustered (Moran's I 0.40, p = 0.0010): the robust (HC1) p "
                            "understates the uncertainty; read the Conley ones.")
    # Native support coarser than the unit, a modelled estimate, few distinct values.
    cb = {"n_shrines": {"native_level": 1, "modelled": True}}
    got = {f["key"]: f["text"] for f in fl.flags(e, ctx, cb)}
    assert got["coarse_support"].startswith("Shrines (count) is measured per province or territory, so the 36 ")
    assert "modelled" in got
    d = with_(distinct={"n_shrines": {"k": 3, "m": 36, "whole": False}})
    assert keys(d, ctx) == []                                   # a count takes few values by nature
    d["terms"][1]["key"] = "lights"
    d["distinct"] = {"lights": d["distinct"]["n_shrines"]}
    assert keys(d, ctx) == ["few_values"]
    # Fragility: a flip without the dropped unit, a province that flips it, the most influential unit
    # deciding it, a move of more than half, high leverage.
    f = copy.deepcopy(e)
    b = [t["b"] for t in f["terms"]]
    flip = {"n": 30, "b": [b[0], -b[1], b[2]], "p": [0.01] * 3}
    half = {"n": 30, "b": [b[0], 3 * b[1], b[2]], "p": [0.01] * 3}
    lost = {"n": 30, "b": b, "p": [0.01, 0.4, 0.01]}
    f["frag"] = {"lev": {"h": 0.6, "mean": 0.08, "name": "District 00"},
                 "top": {"name": "District 01", "D": 0.9, "fit": lost},
                 "drop": {"id": "P2", "name": "Province 2", "level": sp.TOP_KEY, "nDrop": 12, "fit": flip},
                 "lopo": [{"id": "P0", "name": "Province 0", "nDrop": 12, "fit": flip},
                          {"id": "P1", "name": "Province 1", "nDrop": 12, "fit": half}]}
    got = {g["key"]: g["text"] for g in fl.flags(f, ctx)}
    plural = "first-level administrative subdivisions of the country"
    assert got["drop"] == f"Without Province 2 (12 {plural}), the estimate changes sign."
    assert got["lopo_sign"] == "Dropping Province 0 changes the sign."
    assert got["one_unit"].endswith(", District 01, decides it: without it the estimate is no longer "
                                    "distinguishable from zero.")
    assert got["big_move"] == (f"Without Province 1 the estimate moves from {fl.fn(b[1])} to {fl.fn(3 * b[1])} (+200%).")
    # One other check moves it too ("1 other check moves it", the audit's "1 other check move it"); two, "move".
    for n, verb in ((1, "1 other check moves it"), (2, "2 other checks move it")):
        g = copy.deepcopy(f)
        g["frag"]["lopo"] += [{"id": f"Q{i}", "name": f"Q{i}", "nDrop": 12, "fit": {**half, "b": [b[0], 2 * b[1], b[2]]}}
                              for i in range(n)]
        text = {x["key"]: x["text"] for x in fl.flags(g, ctx)}["big_move"]
        assert text.endswith(f"(+200%); {verb} by more than half as well."), text
    assert got["leverage"] == "District 00 has leverage 0.60, against an average of 0.080: the fit leans on it."
    assert fl.flags({**e, "error": "failed"}) == []
    # An entry the viewer logged: its Lahore row.
    v = copy.deepcopy(f)
    v["frag"].pop("drop")
    v["frag"]["lahore"] = {"nDrop": 9, "fit": flip}
    assert {g["key"]: g["text"] for g in fl.flags(v)}["drop"] == ("Without Lahore district (9 first_level_administrative"
                                                                   "_sub), the estimate changes sign.")
    for g in fl.flags(f, ctx, cb) + fl.flags(t, ctx) + fl.flags(cl, ctx):
        assert g["severity"] in ("warning", "note") and not _hits(g["text"]), g


def test_flags_and_named_correlations_in_the_log(client):
    _, c = client
    run(c)
    e = c.get("/api/analyses").json()["entries"][0]
    assert isinstance(e["flags"], list) and all(set(f) == {"key", "severity", "term", "text"} for f in e["flags"])
    assert [x["name"] for x in e["corr"]] == ["log(1 + Shrines (count))", "Night lights"]
    assert set(e["corr"][0]) >= {"key", "tf", "r", "pr", "rho", "ps"}
    assert e["corr_note"].startswith("p-values from 199 permutations of the outcome (seed 7), two-sided, on the same 36 ")


# ---- every unit, the curve, Benjamini-Hochberg ----------------------------------------------------

def ab(**kw):
    return sp.spec(y={"key": "a", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], **kw)


def test_every_unit_is_logged_and_counted(client):
    root, c = client
    i = done(c, c.post("/api/conjectures", headers=W, json=ab()))["id"]
    assert c.get("/api/analyses").json()["m"] == 1
    res = done(c, c.post(f"/api/analyses/{i}/every-unit", headers=W))
    by = {r["unit"]: r for r in res["rows"]}
    assert [r["unit"] for r in res["rows"]] == ["hex", sp.FINE_KEY, sp.TOP_KEY]
    assert by[sp.FINE_KEY]["as_tested"] and by[sp.FINE_KEY]["id"] == i and by[sp.FINE_KEY]["n"] == 36
    # Three units cannot carry two coefficients: skipped, as the viewer skips them, and not logged.
    assert by[sp.TOP_KEY]["skipped"].startswith("Too few") and by[sp.TOP_KEY]["id"] is None
    hx = by["hex"]
    assert res["ids"] == [hx["id"]] == [sp.after(i)] and hx["n"] > 12 and hx["level"] is None and hx["name"] == "hexagon"
    assert hx["terms"][0]["key"] == "b" and hx["terms"][0]["p"] is not None
    assert res["note"].startswith("Coefficient with its headline p")
    log = read_log(root)
    # A re-run: no correlations or fragility refits, as the viewer's; the weights become the grid's.
    assert len(log) == 2 and log[-1]["maupOf"] == i and log[-1]["unit"] == "hex" and "frag" not in log[-1]
    assert log[-1]["spec"]["weights"] == "h3" and log[-1]["statement"] == log[0]["statement"]
    assert (root / "analyses" / "units" / f"{sp.after(i)}.json").is_file()
    # The re-run is a further test: Benjamini-Hochberg counts it.
    assert c.get("/api/analyses").json()["m"] == bh(log)["m"] == 2
    assert c.post("/api/analyses/99/every-unit", headers=W).status_code == 404


def test_the_curve_is_not_logged_and_not_counted(client, monkeypatch):
    root, c = client
    i = run(c)
    before = (root / "analyses" / "log.jsonl").read_bytes()
    m = c.get("/api/analyses").json()["m"]
    assert c.get(f"/api/analyses/{i}/curve.csv").status_code == 404
    r = c.post(f"/api/analyses/{i}/curve", headers=W, json={"fe": True})
    ctx = project_context_for(root)
    e = read_log(root)[0]
    specs = curve_specs(ctx, e, {"c": True, "u": True, "tf": True, "fe": True})
    assert r.json()["n_specs"] == len(specs) == 2 * 3 * 2       # controls, transforms, province FE (one unit)
    cv = done(c, r)
    assert cv["exploratory"] is True and cv["logged"] is False and cv["note"].startswith("Re-estimates this test")
    assert "It is not logged and adds no hypothesis to the multiple-testing count" in cv["note"]
    std = [x["std"] for x in cv["items"]]
    assert std == sorted(std) and len(cv["items"]) + len(cv["failed"]) == len(specs)
    for x in cv["items"]:
        want = more.quick_fit(ctx, specs[x["i"]], 1)
        assert x["spec"] == specs[x["i"]] and x["b"] == pytest.approx(want["b"], rel=1e-12) and x["n"] == want["n"]
    assert sum(x["as_tested"] for x in cv["items"]) == 1
    assert cv["summary"]["text"].startswith(f"{len(cv['items'])} specifications estimated")
    assert (root / "analyses" / "log.jsonl").read_bytes() == before and c.get("/api/analyses").json()["m"] == m
    csv = c.get(f"/api/analyses/{i}/curve.csv")
    assert csv.headers["content-disposition"] == f'attachment; filename="specification_curve_test_{i}.csv"'
    lines = csv.content.decode("utf-8").split("\r\n")
    assert lines[0] == "﻿rank,unit,outcome_transform,fixed_effects,se,controls,n,b,se_b,p,std_coef,std_lo95," \
                       "std_hi95,as_tested"
    assert len(lines) == 1 + len(cv["items"]) and lines[1].startswith('"1","')
    # The second explanatory variable, a bad index, too many specifications.
    assert c.post(f"/api/analyses/{i}/curve", headers=W, json={"x": 1}).status_code == 422
    monkeypatch.setattr(more, "SC_MAX", 3)
    r = c.post(f"/api/analyses/{i}/curve", headers=W, json={})
    assert r.status_code == 422 and r.json()["detail"] == "6 specifications: more than 3, untick a choice"


# ---- the log exported, re-run, a unit's data -------------------------------------------------------

def test_export_rerun_and_data(client):
    root, c = client
    i = run(c)
    done(c, c.post("/api/conjectures", headers=W, json=ab()))
    done(c, c.post(f"/api/analyses/{sp.after(i)}/every-unit", headers=W))
    log = read_log(root)
    adj = bh(log)["adjusted"]
    r = c.get("/api/analyses/export.csv")
    assert r.headers["content-disposition"] == 'attachment; filename="conjectures.csv"'
    assert r.text.endswith("\r\n") and r.text.count("\r\n") == 1 + 3
    head, *rows = list(csv.reader(io.StringIO(r.text, newline="")))
    assert head[19:23] == ["p_conley_50km", "p_conley_100km", "p_conley_200km", "p_conley_500km"]
    row = dict(zip(head, rows[0]))
    assert float(row["p_bh"]) == pytest.approx(adj[hyp_key(log[0], log[0]["terms"][1])], rel=1e-12)
    assert row["variable"] == "n_shrines" and row["sign_matches"] in ("yes", "no")
    assert dict(zip(head, rows[2]))["maup_of"] == sp.after(i)
    md = c.get("/api/analyses/export.md").text
    assert md.startswith("# Conjectures tested in Anora\n") and f"| {sp.after(i, 2)} (re-run of #{sp.after(i)}) |" in md
    assert not _hits(md)
    j = c.get("/api/analyses/export.json").json()
    assert j["format"] == "anora-conjectures" and j["v"] == 2 and len(j["log"]) == 3 and len(j["specs"]) == 2
    assert j["log"][0]["p_bh"][1] == adj[hyp_key(log[0], log[0]["terms"][1])] and j["bh"]["m"] == bh(log)["m"]
    assert c.get("/api/analyses/export.xlsx").status_code == 404
    # Re-run the export: its two first-hand specs are run and logged again, marked reimported.
    body = c.get("/api/analyses/export.json").content
    res = done(c, c.post("/api/analyses/rerun", headers=W, content=body))
    assert res["ran"] == 2 and res["ids"] == [sp.after(i, 3), sp.after(i, 4)] and res["message"] == "2 specs re-run."
    assert read_log(root)[-1]["ctx"] == {"reimported": True}
    res = done(c, c.post("/api/analyses/rerun", headers=W, content=json.dumps([sp.spec(), sp.spec(x=[])])))
    assert res["ran"] == 1 and res["refused"] == ["no explanatory variable"]
    assert res["message"] == "1 spec re-run; 1 refused (no explanatory variable)."
    assert c.post("/api/analyses/rerun", headers=W, content=b"{not json").status_code == 422
    # The test's unit data.
    d = c.get(f"/api/analyses/{i}/data.csv")
    assert d.headers["content-disposition"] == f'attachment; filename="anora_test_{i}_{sp.FINE_KEY}.csv"'
    assert d.text.count("\r\n") == 37
    h, *rows = list(csv.reader(io.StringIO(d.text, newline="")))
    assert h[:6] == ["id", "name", f"{sp.TOP_KEY}_id", sp.TOP_KEY, "cent_lat", "cent_lon"]
    assert {"n_shrines", "welfare", "lights", "population", "cases", "a", "b"} <= set(h) and len(rows) == 36
    first = dict(zip(h, rows[0]))
    assert first["id"] == "D00" and first[f"{sp.TOP_KEY}_id"] == "P0" and first[sp.TOP_KEY] == "Province 0"
    assert float(first["cent_lat"]) == pytest.approx(40.5, abs=1e-4)


def test_the_write_guard_on_the_new_posts(client):
    root, c = client
    i = run(c)
    for path in (f"/api/analyses/{i}/every-unit", f"/api/analyses/{i}/curve", "/api/analyses/rerun"):
        r = c.post(path, json={})
        assert r.status_code == 403 and "X-Anora" in r.json()["detail"], path
    assert len(read_log(root)) == 1


def test_no_causal_words_in_the_new_files():
    texts = {m.__name__: inspect.getsource(m) for m in (fl, more, analysis_more)}
    found = {k: h for k, t in texts.items() if (h := _hits(t))}
    assert not found, found


def test_csv_cell_defuses_formulas():
    assert more.csv_cell("=SUM(A1)") == "'=SUM(A1)" and more.csv_cell("-3") == "-3"
    assert more.csv_cell('a,"b"') == '"a,""b"""' and more.csv_cell(None) == "" and more.csv_cell(0.1) == "0.1"


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_interaction_matches_statsmodels(built, se):
    import statsmodels.api as sm
    ctx = project_context_for(built)
    s = sp.spec(se=se)
    k = len(s["x"]) + len(s["c"])
    if k < 2:
        pytest.skip("one term")
    r = more.interaction_of(ctx, {"id": "i", "spec": s}, 0, 1)
    cj = cj_data(ctx, s, s["unit"])
    X = np.column_stack(cj["X"])
    Xi = np.column_stack([X, X[:, 1] * X[:, 2]])
    fit = sm.OLS(np.asarray(cj["y"]), Xi).fit(use_t=True, **({"cov_type": "HC1"} if se == "hc1" else {}))
    assert r["product"]["est"] == pytest.approx(fit.params[-1], rel=1e-8)
    assert r["product"]["p"] == pytest.approx(fit.pvalues[-1], rel=1e-6)
    a = r["at"][2]
    assert a["m"] == pytest.approx(np.quantile(X[:, 2], 0.5))
    c = np.zeros(Xi.shape[1])
    c[1], c[-1] = 1.0, a["m"]
    tt = fit.t_test(c)
    assert a["est"] == pytest.approx(float(tt.effect[0]), rel=1e-8) and a["se"] == pytest.approx(float(tt.sd[0, 0]), rel=1e-6)
    with pytest.raises(ValueError, match="two different"):
        more.interaction_of(ctx, {"id": "i", "spec": s}, 0, 0)


def test_the_cli_prints_a_check_as_json(client, capsys):
    import json

    from anora import cli
    root, c = client
    i = run(c)
    assert cli.main(["check", str(i), "joint", "pick=0,1", "--compact", "--project", str(root)]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got == c.get(f"/api/analyses/{i}/joint?pick=0,1").json()
    assert cli.main(["check", str(i), "lincom", "w=1", "--project", str(root)]) == 2     # one weight for two terms
    assert "give 2 weights" in capsys.readouterr().err
    assert cli.main(["check", str(i), "interaction", "x=0", "--project", str(root)]) == 2
    assert "missing" in capsys.readouterr().err
    assert cli.main(["check", str(i), "joint", "pick", "--project", str(root)]) == 2
    assert cli.main(["check", str(i), "joint", "pick=0", "--project", str(root)]) == 2
    assert "two or more" in capsys.readouterr().err


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_spatial_lag_refit(built, se):
    from anora.spatial.lag import gm_error, gm_lag
    from anora.spatial.moran import neighbours
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "a", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se=se)
    r = more.lag_of(ctx, {"id": "l", "spec": s})
    cj = cj_data(ctx, s, s["unit"])
    ref = gm_lag(cj["y"], np.column_stack(cj["X"]), neighbours(ctx, s, s["unit"], cj["idx"])["nb"], robust=se != "classical")
    t = r["terms"][0]
    assert t["b"] == ref["b"][1] and r["rho"] == ref["rho"] and r["robust"] == (se != "classical")
    assert r["ak"] == ref["ak"] and r["p_ak"] == ref["p_ak"]
    assert [h["cut"] for h in r["hac"]] == ctx.cuts_for(s["unit"]) and all(h["se"] is None or h["se"][0] > 0 for h in r["hac"])
    assert t["total"] == pytest.approx(t["b"] / (1 - r["rho"])) and r["w"]
    from anora.spatial.lag import gm_error_het
    er = (gm_error_het if se != "classical" else gm_error)(cj["y"], np.column_stack(cj["X"]), neighbours(ctx, s, s["unit"], cj["idx"])["nb"])
    assert ("se_lam" in r["spatial_error"]) == (se != "classical")
    assert r["spatial_error"]["lam"] == er["lam"] and t["b_err"] == er["b"][1]
    # SLX: OLS with W x added, the test's own standard errors
    import statsmodels.api as sm

    from anora.spatial.lmtests import _lag, _row_std
    Xs = np.column_stack([*cj["X"], _lag(_row_std(neighbours(ctx, s, s["unit"], cj["idx"])["nb"], cj["n"]), np.asarray(cj["X"][1]))])
    m = sm.OLS(np.asarray(cj["y"]), Xs).fit(**({"cov_type": "HC1"} if se == "hc1" else {}), use_t=True)
    assert t["theta"] == pytest.approx(m.params[-1], rel=1e-9) and t["se_theta"] == pytest.approx(m.bse[-1], rel=1e-8)
    assert t["b_slx"] == pytest.approx(m.params[1], rel=1e-9) and t["p_theta"] == pytest.approx(m.pvalues[-1], rel=1e-6)
    # Moran's I of each model's residuals: OLS's as the plain Moran's I, the lag model's from y - rho W y - X b
    from anora.spatial.lag import resid_moran
    from anora.spatial.ml import _dense
    W1 = _row_std(neighbours(ctx, s, s["unit"], cj["idx"])["nb"], cj["n"])
    nb1 = neighbours(ctx, s, s["unit"], cj["idx"])["nb"]
    y1, X1 = np.asarray(cj["y"]), np.column_stack(cj["X"])
    eo = sm.OLS(y1, X1).fit().resid
    z = eo - eo.mean()
    s0 = sum(1 for a in nb1 if a)
    assert r["moran"]["ols"]["I"] == pytest.approx(len(z) / s0 * (z @ _lag(W1, z)) / (z @ z), rel=1e-9)
    assert r["moran"]["lag"] == resid_moran(y1 - ref["rho"] * _lag(W1, y1) - X1 @ np.asarray(ref["b"]), nb1)
    assert r["moran"]["slx"]["I"] == pytest.approx(resid_moran(m.resid, nb1)["I"], rel=1e-9)
    assert 0 < r["moran"]["error"]["p"] <= 1 and r["moran"]["ols"]["perms"] == 999
    # Spatial Durbin: the lag model on [X, W x] (spreg's slx_lags=1; tests/unit/test_spatial_lag.py checks that)
    rd = gm_lag(y1, Xs, nb1, robust=se != "classical")
    sd = r["sdm"]
    assert sd["rho"] == rd["rho"] and sd["terms"][0]["b"] == rd["b"][1] and sd["terms"][0]["theta"] == rd["b"][2]
    assert sd["terms"][0]["total"] == (None if abs(rd["rho"]) >= 1 else pytest.approx((rd["b"][1] + rd["b"][2]) / (1 - rd["rho"])))
    assert "I" in r["moran"]["sdm"]
    # Spatial Durbin error: the error model on [X, W x] (errorsarlm Durbin = TRUE; test_spatial_lag.py checks that)
    from anora.spatial.lag import gm_error, gm_error_het
    ed = (gm_error_het if se != "classical" else gm_error)(y1, Xs, nb1)
    se_ = r["sdem"]
    assert se_["lam"] == ed["lam"] and se_["terms"][0]["b"] == ed["b"][1] and se_["terms"][0]["theta"] == ed["b"][2]
    assert (se_["se_lam"] is None) == (se == "classical") and "I" in r["moran"]["sdem"]
    from anora.spatial.lag import common_factor
    Vr = np.asarray(rd["V"])[np.ix_([1, 2, 3], [1, 2, 3])]
    assert [sd["comfac"], sd["p_comfac"]] == list(common_factor(rd["b"][1:2], rd["b"][2:3], rd["rho"], Vr))
    # direct and indirect: the total split by tr((I - rho W)^-1) / n, checked against a dense inverse
    Sinv = np.linalg.inv(np.eye(cj["n"]) - r["rho"] * np.asarray(_dense(nb1, cj["n"])))
    assert t["direct"] == pytest.approx(np.trace(Sinv) / cj["n"] * t["b"], rel=1e-9)
    assert t["direct"] + t["indirect"] == pytest.approx(t["total"], rel=1e-12)
    if sd["terms"][0]["direct"] is not None:
        Sd = np.linalg.inv(np.eye(cj["n"]) - sd["rho"] * np.asarray(_dense(nb1, cj["n"])))
        M = Sd @ (np.eye(cj["n"]) * sd["terms"][0]["b"] + _dense(nb1, cj["n"]) * sd["terms"][0]["theta"])
        assert sd["terms"][0]["direct"] == pytest.approx(np.trace(M) / cj["n"], rel=1e-9)
    with pytest.raises(ValueError, match="Poisson"):
        more.lag_of(ctx, {"id": "p", "spec": {**s, "model": "poisson"}})
    from anora.spatial.ml import ml_lag
    rm = more.lag_of(ctx, {"id": "l", "spec": s}, "ml")
    nb = neighbours(ctx, s, s["unit"], cj["idx"])["nb"]
    assert rm["rho"] == ml_lag(cj["y"], np.column_stack(cj["X"]), nb)["rho"] and not rm["robust"]
    assert "ak" not in rm
    assert rm["aic"] == pytest.approx(-2 * rm["ll"] + 2 * (len(cj["X"]) + 1)) and "se_lam" in rm["spatial_error"]
    assert rm["sdem"]["aic"] == pytest.approx(-2 * rm["sdem"]["ll"] + 2 * (len(cj["X"]) + 2))
    from anora.spatial.ml import hausman, ml_error
    X1 = np.column_stack(cj["X"])
    assert rm["spatial_error"]["hausman"] == hausman(cj["y"], X1, nb, ml_error(cj["y"], X1, nb))
    from anora.spatial.ml import ml_sac
    rs = ml_sac(cj["y"], X1, nb)
    assert rm["sac"]["rho"] == rs["rho"] and rm["sac"]["terms"][0]["b"] == rs["b"][1] and "I" in rm["moran"]["sac"]
    assert rm["sac"]["aic"] == pytest.approx(-2 * rs["ll"] + 2 * (X1.shape[1] + 2)) and rm["sac"]["method"] == "ml"
    from anora.spatial.lag import gm_sac  # by GMM: GM_Combo, lambda without an SE
    gs = gm_sac(cj["y"], X1, nb, robust=se != "classical")   # robust: GM_Combo_Het, lambda with an SE
    assert r["sac"]["method"] == "gm" and r["sac"]["rho"] == gs["rho"] and r["sac"]["lam"] == gs["lam"]
    assert r["sac"]["ll"] is None and "I" in r["moran"]["sac"]
    assert r["sac"]["se_lam"] == (None if se == "classical" else pytest.approx(np.sqrt(gs["V"][-1][-1])))
    assert "hausman" not in r["spatial_error"]
    with pytest.raises(ValueError, match="method"):
        more.lag_of(ctx, {"id": "l", "spec": s}, "ols")


def test_spatial_refit_survives_a_failed_lag_model(built, monkeypatch):
    """When the lag model cannot be fitted, the error model and SLX still come back, with why (review #8)."""
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "a", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se="hc1")

    def fails(*a, **k):
        raise ValueError("W y is not identified")
    monkeypatch.setattr(more, "gm_lag", fails)
    r = more.lag_of(ctx, {"id": "l", "spec": s})
    assert r["lag_error"] == "W y is not identified" and r["rho"] is None and r["terms"][0]["b"] is None
    assert "lam" in r["spatial_error"] and "df" in r["slx"] and "error" in r["sdm"] and "ak" not in r
    assert "lag" not in r["moran"] and "error" in r["moran"]


def test_gm_sac_lambda_at_its_bound_is_flagged(built, monkeypatch):
    """The GM search stops at |lambda| = 0.98999998: gm_sac's own at_bound flags it, not a >= 0.99 test (review)."""
    from anora.spatial.lag import gm_sac
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "a", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se="hc1")
    monkeypatch.setattr(more, "gm_sac", lambda *a, **k: {**gm_sac(*a, **k), "rho": 0.1, "lam": 0.98999998, "at_bound": True})
    assert more.lag_of(ctx, {"id": "l", "spec": s})["sac"]["at_bound"] is True


@pytest.mark.parametrize("fe", [None, sp.TOP_KEY])
def test_weighted_refit_matches_statsmodels(built, fe):
    """WLS as statsmodels' WLS: HC1, classical and clustered (Stata's regress [aw=], robust or vce(cluster))."""
    import statsmodels.api as sm
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "a", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se="hc1", fe=fe)
    data = cj_data(ctx, {**s, "c": [{"key": "f", "tf": "none"}]}, s["unit"])
    n = data["n"]
    cols = [np.asarray(v, dtype=np.float64)[:n] for v in data["X"]]
    w = cols[2]
    X = np.column_stack(cols[:2] + cols[3:])
    y = np.asarray(data["y"], dtype=np.float64)[:n]
    for se, kw in (("hc1", {"cov_type": "HC1"}), ("classical", {})):
        r = more.weighted_of(ctx, {"id": "w", "spec": {**s, "se": se}}, "f")
        m = sm.WLS(y, X, weights=w).fit(**kw)
        t = r["terms"][0]
        assert t["b"] == pytest.approx(m.params[1], rel=1e-9) and t["se"] == pytest.approx(m.bse[1], rel=1e-8)
        assert t["p"] == pytest.approx(m.pvalues[1], rel=1e-6) and r["df"] == n - X.shape[1]
        assert t["b_ols"] == pytest.approx(sm.OLS(y, X).fit().params[1], rel=1e-9)
    assert r["n_eff"] == pytest.approx(w.sum() ** 2 / (w @ w)) and r["by"] == "f"
    cl = np.asarray(cj_data(ctx, {**s, "se": f"cl_{sp.TOP_KEY}"}, s["unit"])["cl"])[:n]
    r = more.weighted_of(ctx, {"id": "w", "spec": {**s, "se": f"cl_{sp.TOP_KEY}"}}, "f")
    m = sm.WLS(y, X, weights=w).fit(cov_type="cluster", cov_kwds={"groups": cl}, use_t=True)
    assert r["terms"][0]["se"] == pytest.approx(m.bse[1], rel=1e-8) and r["clustered"]
    with pytest.raises(ValueError, match="positive"):
        more.weighted_of(ctx, {"id": "w", "spec": s}, "d")
    with pytest.raises(ValueError, match="not in the test"):
        more.weighted_of(ctx, {"id": "w", "spec": s}, "b")
    with pytest.raises(ValueError, match="Poisson"):
        more.weighted_of(ctx, {"id": "w", "spec": {**s, "model": "poisson"}}, "f")
    with pytest.raises(ValueError, match="the weight"):
        more.weighted_of(ctx, {"id": "w", "spec": s}, "nothing")
    flat = copy.deepcopy(ctx)
    col = flat.tables[s["unit"]].columns["f"]
    flat.tables[s["unit"]].columns["f"] = type(col)([2.0] * len(col)) if not isinstance(col, list) else [2.0] * len(col)
    with pytest.raises(ValueError, match="the test itself"):
        more.weighted_of(flat, {"id": "w", "spec": s}, "f")


@pytest.mark.parametrize("fe", [None, sp.TOP_KEY])
@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_ppml_refit(built, fe, se):
    """ppml_of: anora.stats.ppml (checked against Stata in test_ppml) on the test's design with the outcome
    untransformed; b as statsmodels' Poisson GLM; ratio exp(b); a Poisson test or a negative outcome refused."""
    import statsmodels.api as sm
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "f", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], fe=fe, se=se)
    r = more.ppml_of(ctx, {"id": "g", "spec": s})
    cj = cj_data(ctx, s, s["unit"])
    X, y = np.column_stack(cj["X"]), np.asarray(cj["y"])
    m = sm.GLM(y, X, family=sm.families.Poisson()).fit(tol=1e-14)
    t = r["terms"][0]
    assert t["b"] == pytest.approx(m.params[1], rel=1e-8) and t["ratio"] == pytest.approx(np.exp(t["b"]))
    hc0 = sm.GLM(y, X, family=sm.families.Poisson()).fit(tol=1e-14, cov_type="HC0").bse[1]
    assert t["se"] == pytest.approx(hc0 * np.sqrt(len(y) / (len(y) - 1)), rel=1e-6)   # Stata's robust: n / (n - 1)
    assert r["dropped"] == 0 and r["n"] == len(y) and r["fe"] == bool(fe)
    with pytest.raises(ValueError, match="already Poisson"):
        more.ppml_of(ctx, {"id": "p", "spec": {**s, "model": "poisson"}})


@pytest.mark.parametrize("fe", [None, sp.TOP_KEY])
@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_gamma_refit(built, fe, se):
    """gamma_of: anora.stats.gamma (checked against Stata in test_gamma) on the test's own design; b as statsmodels'
    GLM(Gamma(log)); ratio exp(b); a Poisson test or an outcome not above 0 refused."""
    import statsmodels.api as sm

    from anora.stats.gamma import fit_gamma
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "f", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], fe=fe, se=se)
    r = more.gamma_of(ctx, {"id": "g", "spec": s})
    cj = cj_data(ctx, s, s["unit"])
    X, y = np.column_stack(cj["X"]), np.asarray(cj["y"])
    f = fit_gamma(X, y, robust=se != "classical", ame_cols=[1])
    t = r["terms"][0]
    m = sm.GLM(y, X, family=sm.families.Gamma(sm.families.links.Log())).fit(tol=1e-14)
    assert t["b"] == pytest.approx(m.params[1], rel=1e-8) and t["se"] == pytest.approx(np.sqrt(f["V"][1][1]))
    assert t["ratio"] == pytest.approx(np.exp(t["b"])) and (t["ame"], t["ame_se"]) == (f["ame"][0], f["ame_se"][0])
    assert t["b_ols"] == pytest.approx(sm.OLS(y, X).fit().params[1], rel=1e-9) and r["phi"] == f["phi"] and r["fe"] == bool(fe)
    with pytest.raises(ValueError, match="Poisson"):
        more.gamma_of(ctx, {"id": "p", "spec": {**s, "model": "poisson"}})
    with pytest.raises(ValueError, match="above 0"):
        more.gamma_of(ctx, {"id": "a", "spec": {**s, "y": {"key": "a", "tf": "none"}}})


@pytest.mark.parametrize("fe", [None, sp.TOP_KEY])
def test_huber_refit_matches_statsmodels(built, fe):
    import statsmodels.api as sm
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "a", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], fe=fe)
    r = more.huber_of(ctx, {"id": "h", "spec": s})
    cj = cj_data(ctx, s, s["unit"])
    X, y = np.column_stack(cj["X"]), np.asarray(cj["y"])
    m = sm.RLM(y, X, M=sm.robust.norms.HuberT()).fit(tol=1e-15, maxiter=2000, conv="coefs")
    t = r["terms"][0]
    assert t["b"] == pytest.approx(m.params[1], rel=1e-8) and t["se"] == pytest.approx(m.bse[1], rel=1e-7)
    assert t["b_ols"] == pytest.approx(sm.OLS(y, X).fit().params[1], rel=1e-9)
    assert r["down"] == int((m.weights < 1).sum())
    with pytest.raises(ValueError, match="Poisson"):
        more.huber_of(ctx, {"id": "p", "spec": {**s, "model": "poisson"}})


@pytest.mark.parametrize("se", ["hc1", "cl_" + sp.TOP_KEY])
def test_jackknife_of_a_test(built, se):
    from anora.stats.jackknife import jackknife
    ctx = project_context_for(built)
    s = sp.spec(se=se, fe=sp.TOP_KEY if se == "hc1" else None)
    r = more.jackknife_of(ctx, {"id": "j", "spec": s})
    cj = cj_data(ctx, s, s["unit"])
    f = jackknife(np.column_stack(cj["X"]), np.asarray(cj["y"]), None if cj["cl"] is None else np.asarray(cj["cl"]))
    t = r["terms"][0]
    assert t["se"] == pytest.approx(np.sqrt(f["V"][1, 1]), rel=1e-12) and r["df"] == f["df"]
    assert t["b"] == pytest.approx(float(more._refit(ctx, s)[3][1]), rel=1e-12)
    if se == "hc1":
        assert r["kind"] == "HC3" and r["G"] is None and "lo_g" not in t and "se_cr2" not in t
    else:
        assert r["kind"] == "CV3" and r["G"] == 3 and t["lo_g"] <= t["b"] <= t["hi_g"]
        from anora.stats.cr2 import cr2
        c2 = cr2(np.column_stack(cj["X"]), np.asarray(cj["y"]), np.asarray(cj["cl"]))
        assert t["se_cr2"] == pytest.approx(np.sqrt(c2["V"][1, 1]), rel=1e-12) and t["df_cr2"] == c2["df"][1]
    sp_ = sp.spec(model="poisson", se="robust", y={"key": "n_shrines", "tf": "none"},
                  x=[{"key": "lights", "tf": "none", "sign": "+"}], c=[])
    with pytest.raises(ValueError, match="not clustered"):
        more.jackknife_of(ctx, {"id": "p", "spec": sp_})
    sc = {**sp_, "se": "cl_" + sp.TOP_KEY}
    rp = more.jackknife_of(ctx, {"id": "p", "spec": sc})
    from anora.stats.jackknife import jackknife_poisson
    cp = cj_data(ctx, sc, sc["unit"])
    fp_ = jackknife_poisson(np.column_stack(cp["X"]), np.asarray(cp["y"], dtype=float), None, np.asarray(cp["cl"]))
    assert rp["model"] == "poisson" and rp["kind"] == "CV3" and rp["df"] == 2 and "se_cr2" not in rp["terms"][0]
    assert rp["terms"][0]["se"] == pytest.approx(np.sqrt(fp_["V"][1, 1]), rel=1e-8)


@pytest.mark.parametrize("se", ["classical", "hc1", "cl_" + sp.TOP_KEY])
def test_iv_refit_puts_the_instruments_in_the_first_stage(built, se):
    from anora.stats.iv import fit_2sls
    ctx = project_context_for(built)
    s = sp.spec(se=se)
    r = more.iv_of(ctx, {"id": "i", "spec": s}, 0, ["population", "b"])
    s2 = {**s, "c": s["c"] + [{"key": "population", "tf": "none"}, {"key": "b", "tf": "none"}]}
    cj = cj_data(ctx, s2, s2["unit"])
    X = np.column_stack(cj["X"])
    f = fit_2sls(np.asarray(cj["y"]), X[:, :3], 1, X[:, 3:], None if cj["cl"] is None else np.asarray(cj["cl"]), se)
    assert [t["b"] for t in r["terms"]] == pytest.approx(f["b"][1:], rel=1e-12)
    assert r["terms"][0]["endogenous"] and not r["terms"][1]["endogenous"] and r["sargan"]["df"] == 1
    assert r["first"]["F"] == pytest.approx(f["first"]["F"]) and [z["key"] for z in r["first"]["z"]] == ["population", "b"]
    assert r["terms"][0]["b_ols"] == pytest.approx(float(more._refit(ctx, s)[3][1]), rel=1e-12) and r["n"] == r["n_test"]
    real = more.cj_data

    def short(ctx_, spec, u):                          # an instrument missing at the first unit
        d = real(ctx_, spec, u)
        if len(spec["c"]) == len(s["c"]):
            return d
        cut = (lambda a: None if a is None else np.asarray(a)[1:])
        return {**d, "n": d["n"] - 1, "X": [np.asarray(c)[1:d["n"]] for c in d["X"]], "y": cut(d["y"]), "cl": cut(d["cl"]),
                "idx": cut(d["idx"])}
    more.cj_data = short
    try:
        rs = more.iv_of(ctx, {"id": "i", "spec": s}, 0, ["population", "b"])
    finally:
        more.cj_data = real
    import statsmodels.api as sm
    o = sm.OLS(np.asarray(cj["y"])[1:], X[1:, :3]).fit()
    assert rs["n"] == r["n"] - 1 and rs["n_test"] == r["n"]
    assert rs["terms"][0]["b_ols"] == pytest.approx(o.params[1], rel=1e-10) != r["terms"][0]["b_ols"]
    for x, z, why in ((1, ["b"], "x:"), (0, [], "z:"), (0, ["lights"], "twice"), (0, ["nope"], "unknown variable")):
        with pytest.raises(ValueError, match=why):
            more.iv_of(ctx, {"id": "i", "spec": s}, x, z)
    with pytest.raises(ValueError, match="Poisson"):
        more.iv_of(ctx, {"id": "i", "spec": {**s, "model": "poisson", "se": "robust", "y": {"key": "value", "tf": "none"}}}, 0, ["b"])


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_tobit_refit_of_a_piled_outcome(built, se, monkeypatch):
    from anora.stats.tobit import fit_tobit
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "a", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se=se)
    with pytest.raises(ValueError, match="one unit has the lowest"):
        more.tobit_of(ctx, {"id": "t", "spec": s})        # a continuous outcome: nothing piles up
    real = more.cj_data
    cj = real(ctx, s, s["unit"])
    y = np.asarray(cj["y"], dtype=np.float64)
    y = np.maximum(y, np.quantile(y, 0.3))                # a third of the units at the lowest value
    monkeypatch.setattr(more, "cj_data", lambda *a, **k: {**real(*a, **k), "y": y})
    r = more.tobit_of(ctx, {"id": "t", "spec": s})
    X = np.column_stack(cj["X"])
    f = fit_tobit(X, y, float(y.min()), None, robust=se != "classical")
    t = r["terms"][0]
    assert t["b"] == pytest.approx(f["b"][1], rel=1e-12) and t["ame"] == pytest.approx(f["ame"][1], rel=1e-12)
    assert t["se"] == pytest.approx(np.sqrt(f["V"][1][1]), rel=1e-12) and r["upper"] is None
    assert r["n_lower"] == int((y == y.min()).sum()) and abs(t["ame"]) < abs(t["b"])
    with pytest.raises(ValueError, match="limits"):
        more.tobit_of(ctx, {"id": "t", "spec": s}, "middle")
    sf = {**s, "fe": sp.TOP_KEY}                         # one province wholly at the lower limit: left out
    cf = real(ctx, sf, sf["unit"])
    Xf = np.column_stack(cf["X"])
    whole = Xf[:, 3] == 1                              # P2: columns constant, b, then the dummies of P1 and P2
    yf = y.copy()
    yf[whole] = y.min()
    monkeypatch.setattr(more, "cj_data", lambda *a, **k: {**real(*a, **k), "y": yf})
    rf = more.tobit_of(ctx, {"id": "t", "spec": sf})
    ff = fit_tobit(np.delete(Xf[~whole], 3, axis=1), yf[~whole], float(y.min()), None, robust=se != "classical")
    assert rf["dropped"] == int(whole.sum()) and rf["n"] == int((~whole).sum())
    assert rf["terms"][0]["b"] == pytest.approx(ff["b"][1], rel=1e-10) and rf["df"] == rf["n"] - 3   # constant, b, P1
    with pytest.raises(ValueError, match="Poisson"):
        more.tobit_of(ctx, {"id": "p", "spec": {**s, "model": "poisson"}})


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_logit_refit_of_a_binary_outcome(built, se):
    import statsmodels.api as sm
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "d", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se=se)
    r = more.logit_of(ctx, {"id": "g", "spec": s})
    cj = cj_data(ctx, s, s["unit"])
    X, y = np.column_stack(cj["X"]), np.asarray(cj["y"])
    m = sm.Logit(y, X).fit(disp=0, **({"cov_type": "HC0"} if se == "hc1" else {}))
    t = r["terms"][0]
    assert t["b"] == pytest.approx(m.params[1], rel=1e-8) and t["odds"] == pytest.approx(np.exp(m.params[1]), rel=1e-8)
    assert t["b_lpm"] == pytest.approx(sm.OLS(y, X).fit().params[1], rel=1e-9)
    assert t["ame"] == pytest.approx(m.get_margeff().margeff[0], rel=1e-8)
    assert r["pseudo_r2"] == pytest.approx(m.prsquared, rel=1e-9) and 0 < r["share"] < 1
    assert r["frac"] is False
    with pytest.raises(ValueError, match="0 or 1"):
        more.logit_of(ctx, {"id": "o", "spec": sp.spec()})
    sf = sp.spec(y={"key": "f", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se=se)
    rf = more.logit_of(ctx, {"id": "f", "spec": sf})           # a share: Papke-Wooldridge, always the sandwich
    cf = cj_data(ctx, sf, sf["unit"])
    mf = sm.GLM(np.asarray(cf["y"]), np.column_stack(cf["X"]), family=sm.families.Binomial()).fit(cov_type="HC0")
    nf = cf["n"]
    assert rf["frac"] and rf["pseudo_r2"] is None and rf["terms"][0]["b"] == pytest.approx(mf.params[1], rel=1e-8)
    assert rf["terms"][0]["se"] == pytest.approx(mf.bse[1] * np.sqrt(nf / (nf - 1)), rel=1e-7)
    rp = more.logit_of(ctx, {"id": "g", "spec": s}, "probit")
    mp = sm.Probit(y, X).fit(disp=0, tol=1e-12, **({"cov_type": "HC0"} if se == "hc1" else {}))
    tp = rp["terms"][0]
    assert rp["link"] == "probit" and tp["odds"] is None and tp["b"] == pytest.approx(mp.params[1], rel=1e-8)
    assert tp["se"] == pytest.approx(mp.bse[1] * (np.sqrt(cj["n"] / (cj["n"] - 1)) if se == "hc1" else 1), rel=1e-7)
    assert tp["ame"] == pytest.approx(mp.get_margeff().margeff[0], rel=1e-8) and rp["pseudo_r2"] == pytest.approx(mp.prsquared, rel=1e-8)
    with pytest.raises(ValueError, match="fractional logit"):
        more.logit_of(ctx, {"id": "f", "spec": sf}, "probit")
    with pytest.raises(ValueError, match="link"):
        more.logit_of(ctx, {"id": "g", "spec": s}, "loglog")
    with pytest.raises(ValueError, match="a probit is of"):
        more.logit_of(ctx, {"id": "o", "spec": sp.spec()}, "probit")


def test_firth_refit(built, monkeypatch):
    """link firth: fit_firth (checked against logistf in test_firth) on the test's design, every unit kept, whatever
    the test's errors; with the outcome made 1 wherever b is above its median, a plain logit refuses (separation) and
    Firth's fits, flagged separated."""
    from anora.stats.logit import fit_firth
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "d", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se="hc1")
    cj = cj_data(ctx, s, s["unit"])
    X, y = np.column_stack(cj["X"]), np.asarray(cj["y"], dtype=float)
    real = more.cj_data
    for yy, sep in ((y, False), (np.where(X[:, 1] > np.median(X[:, 1]), 1.0, 0.0), True)):
        monkeypatch.setattr(more, "cj_data", lambda *a, yy=yy, **k: {**real(*a, **k), "y": yy.tolist()})
        r = more.logit_of(ctx, {"id": "g", "spec": s}, "firth")
        f = fit_firth(X, yy, [1])
        t = r["terms"][0]
        assert t["b"] == f["b"][1] and t["se"] == np.sqrt(f["V"][1][1]) and t["p"] == f["tests"][0]["p"]
        assert (t["lo"], t["hi"]) == (f["tests"][0]["lo"], f["tests"][0]["hi"]) and t["ame"] is None
        assert r["link"] == "firth" and r["separated"] is sep and r["n"] == len(yy) and r["dropped"] == 0
        if sep:
            with pytest.raises(ValueError, match="separation"):
                more.logit_of(ctx, {"id": "g", "spec": s})
        monkeypatch.undo()
    with pytest.raises(ValueError, match="0 or 1"):
        more.logit_of(ctx, {"id": "f", "spec": {**s, "y": {"key": "f", "tf": "none"}}}, "firth")


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_ordered_logit_and_probit_refits(built, se):
    """link ologit / oprobit: anora.stats.ordered (checked against R in test_ordered) on the test's own design
    without its constant; b_lpm the OLS coefficient, odds for the logit only, no AME; refusals name why."""
    from anora.stats.ordered import brant, fit_ordered
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "o", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se=se)
    cj = cj_data(ctx, s, s["unit"])
    X, y = np.column_stack(cj["X"]), np.asarray(cj["y"])
    for link in ("ologit", "oprobit"):
        r = more.logit_of(ctx, {"id": "o", "spec": s}, link)
        f = fit_ordered(X[:, 1:], y, robust=se != "classical", link=link[1:])
        t = r["terms"][0]
        assert t["b"] == f["b"][0] and t["se"] == pytest.approx(np.sqrt(f["V"][0][0])) and t["ame"] is None
        assert [a["ame"] for a in t["ame_by"]] == f["ame"][0] and [a["se"] for a in t["ame_by"]] == f["ame_se"][0]
        assert t["odds"] == (pytest.approx(np.exp(f["b"][0])) if link == "ologit" else None)
        assert [c["cut"] for c in r["cuts"]] == f["cuts"] and r["levels"] == [0.0, 1.0, 2.0, 3.0] and r["link"] == link
        assert r["cuts"][0]["below"] == 0.0 and r["cuts"][0]["above"] == 1.0 and r["pseudo_r2"] == 1 - f["ll"] / f["ll0"]
        if link == "ologit":                           # Brant's parallel-lines test (checked against R in test_ordered)
            bt = brant(X[:, 1:], y)
            assert r["brant"] == {"joint": bt["joint"], "fe": False} and t["brant"] == bt["cols"][0]
        else:
            assert r["brant"] is None and "brant" not in t
    sf = sp.spec(y={"key": "o", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], fe=sp.TOP_KEY, se=se)
    cf = cj_data(ctx, sf, sf["unit"])
    Xf, yf = np.column_stack(cf["X"]), np.asarray(cf["y"])
    yf[Xf[:, 2] == 1] = 3.0                            # one group all at the top value: its dummy would run off
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(more, "cj_data", lambda *a, real=more.cj_data, **k: {**real(*a, **k), "y": yf})
        rf = more.logit_of(ctx, {"id": "o", "spec": sf}, "ologit")
    keep = Xf[:, 2] == 0
    ff = fit_ordered(np.delete(Xf[keep], [0, 2], axis=1), yf[keep], robust=se != "classical")
    assert rf["dropped"] == int((~keep).sum()) and rf["n"] == int(keep.sum()) and rf["terms"][0]["b"] == ff["b"][0]
    yg = np.where(Xf[:, 2] == 1, 0.0, np.where(Xf[:, 3] == 1, 1.0, np.clip(yf, 1, 3)))
    # group 2 holds every 0, group 3 is all 1: once group 2 goes, 1 is the lowest value, so group 3 goes too
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(more, "cj_data", lambda *a, real=more.cj_data, **k: {**real(*a, **k), "y": yg})
        rg = more.logit_of(ctx, {"id": "o", "spec": sf}, "ologit")
    assert rg["dropped"] == int(((Xf[:, 2] == 1) | (Xf[:, 3] == 1)).sum()) and rg["levels"][0] == 1.0
    with pytest.raises(ValueError, match="refit it as a logit"):
        more.logit_of(ctx, {"id": "d", "spec": {**s, "y": {"key": "d", "tf": "none"}}}, "ologit")
    with pytest.raises(ValueError, match="3 to 10"):
        more.logit_of(ctx, {"id": "a", "spec": {**s, "y": {"key": "a", "tf": "none"}}}, "oprobit")


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_multinomial_logit_refit(built, se):
    """link mlogit: anora.stats.mlogit (checked against Stata in test_mlogit) on the test's own design; per value but
    the base its coefficient, SE, p and exp(b); the joint Wald test over the equations; the AMEs per value; with fixed
    effects refused where a group lacks a value."""
    from scipy.stats import chi2

    from anora.stats.mlogit import fit_mlogit
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "o", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se=se)
    cj = cj_data(ctx, s, s["unit"])
    X, y = np.column_stack(cj["X"]), np.asarray(cj["y"])
    r = more.logit_of(ctx, {"id": "o", "spec": s}, "mlogit")
    f = fit_mlogit(X, y, robust=se != "classical", ame_cols=[1])
    t = r["terms"][0]
    rest = [j for j in range(4) if j != f["base"]]
    k = X.shape[1]
    assert r["base"] == f["levels"][f["base"]] and [v["value"] for v in t["by"]] == [f["levels"][j] for j in rest]
    assert [v["b"] for v in t["by"]] == [f["B"][j][1] for j in rest] and t["b"] is None and t["odds"] is None
    assert [v["se"] for v in t["by"]] == pytest.approx([np.sqrt(f["V"][a * k + 1][a * k + 1]) for a in range(3)])
    assert all(v["rrr"] == pytest.approx(np.exp(v["b"])) for v in t["by"])
    idx = [a * k + 1 for a in range(3)]
    bc = np.array([v["b"] for v in t["by"]])
    stat = bc @ np.linalg.solve(np.asarray(f["V"])[np.ix_(idx, idx)], bc)
    assert t["joint"]["stat"] == pytest.approx(stat) and t["joint"]["p"] == pytest.approx(chi2.sf(stat, 3))
    assert [a["ame"] for a in t["ame_by"]] == [row[0] for row in f["ame"]] and r["link"] == "mlogit"
    assert r["pseudo_r2"] == pytest.approx(1 - f["ll"] / f["ll0"]) and r["counts"] == f["counts"]
    sf = sp.spec(y={"key": "o", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], fe=sp.TOP_KEY, se=se)
    cf = cj_data(ctx, sf, sf["unit"])
    Xf, yf = np.column_stack(cf["X"]), np.asarray(cf["y"])
    yf[Xf[:, 2] == 1] = 3.0                            # one group all at one value: it lacks the others
    with pytest.MonkeyPatch.context() as mp, pytest.raises(ValueError, match="every value in every group"):
        mp.setattr(more, "cj_data", lambda *a, real=more.cj_data, **k: {**real(*a, **k), "y": yf})
        more.logit_of(ctx, {"id": "o", "spec": sf}, "mlogit")
    with pytest.raises(ValueError, match="refit it as a logit"):
        more.logit_of(ctx, {"id": "d", "spec": {**s, "y": {"key": "d", "tf": "none"}}}, "mlogit")
    rc = more.logit_of(ctx, {"id": "o", "spec": {**s, "se": f"cl_{sp.TOP_KEY}"}}, "mlogit")   # 3 clusters, 4 values
    assert rc["clustered"] and rc["terms"][0]["joint"] is None and all(v["p"] is not None for v in rc["terms"][0]["by"])


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_cloglog_refit(built, se):
    """link cloglog: anora.stats.logit.fit_cloglog (checked against Stata in test_cloglog) on the test's own design;
    the probit's path: odds None, the average slope; a share refused."""
    from anora.stats.logit import fit_cloglog
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "d", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se=se)
    r = more.logit_of(ctx, {"id": "d", "spec": s}, "cloglog")
    cj = cj_data(ctx, s, s["unit"])
    f = fit_cloglog(np.column_stack(cj["X"]), np.asarray(cj["y"]), robust=se != "classical")
    t = r["terms"][0]
    assert t["b"] == f["b"][1] and t["se"] == pytest.approx(np.sqrt(f["V"][1][1])) and t["odds"] is None
    assert (t["ame"], t["ame_se"]) == (f["ame"][1], f["ame_se"][1]) and r["link"] == "cloglog"
    from anora.stats.classify import fit_stats  # its fit: the cloglog's own predicted probabilities
    X = np.column_stack(cj["X"])
    assert r["fit"] == fit_stats(-np.expm1(-np.exp(X @ np.asarray(f["b"]))), np.asarray(cj["y"]))
    with pytest.raises(ValueError, match="cloglog is of an outcome that is 0 or 1"):
        more.logit_of(ctx, {"id": "f", "spec": {**s, "y": {"key": "f", "tf": "none"}}}, "cloglog")


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_beta_regression_refit(built, se):
    """link beta: anora.stats.betareg (checked against Stata in test_betareg) on the test's own design; odds exp(b), the
    average slope and phi; a 0/1 outcome refused."""
    from anora.stats.betareg import fit_beta
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "f", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], se=se)
    r = more.logit_of(ctx, {"id": "f", "spec": s}, "beta")
    cj = cj_data(ctx, s, s["unit"])
    X, y = np.column_stack(cj["X"]), np.asarray(cj["y"])
    f = fit_beta(X, y, robust=se != "classical", ame_cols=[1])
    t = r["terms"][0]
    assert t["b"] == f["b"][1] and t["se"] == pytest.approx(np.sqrt(f["V"][1][1])) and t["odds"] == pytest.approx(np.exp(f["b"][1]))
    assert (t["ame"], t["ame_se"]) == (f["ame"][0], f["ame_se"][0]) and r["phi"] == f["phi"] and r["link"] == "beta"
    with pytest.raises(ValueError, match="strictly between 0 and 1"):
        more.logit_of(ctx, {"id": "d", "spec": {**s, "y": {"key": "d", "tf": "none"}}}, "beta")


@pytest.mark.parametrize("se", ["classical", "hc1"])
def test_conditional_logit_refit(built, se):
    """link clogit: anora.stats.clogit (checked against Stata in test_clogit) on the test's terms and its fixed-effect
    groups; odds exp(b), no AME; a test without fixed effects or with a 0-to-1 share refused."""
    from anora.stats.clogit import fit_clogit
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "d", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], fe=sp.TOP_KEY, se=se)
    r = more.logit_of(ctx, {"id": "c", "spec": s}, "clogit")
    cj = cj_data(ctx, s, s["unit"])
    X, y = np.column_stack(cj["X"]), np.asarray(cj["y"])
    g = X[:, 2:] @ np.arange(1, X.shape[1] - 1)         # the group: its dummy's position, 0 for the base group
    f = fit_clogit(X[:, 1:2], y, g, robust=se != "classical")
    t = r["terms"][0]
    assert t["b"] == f["b"][0] and t["se"] == pytest.approx(np.sqrt(f["V"][0][0])) and t["odds"] == pytest.approx(np.exp(f["b"][0]))
    assert t["ame"] is None and r["link"] == "clogit" and r["groups"] == f["groups"] and r["n"] + r["dropped"] == len(y)
    with pytest.raises(ValueError, match="fixed effects"):
        more.logit_of(ctx, {"id": "c", "spec": {**s, "fe": None}}, "clogit")
    with pytest.raises(ValueError, match="0 or 1"):
        more.logit_of(ctx, {"id": "f", "spec": {**s, "y": {"key": "f", "tf": "none"}}}, "clogit")


def test_logit_leaves_out_groups_whose_outcome_never_varies(built):
    import statsmodels.api as sm
    ctx = project_context_for(built)
    s = sp.spec(y={"key": "d", "tf": "none"}, x=[{"key": "b", "tf": "none", "sign": "+"}], c=[], fe=sp.TOP_KEY)
    cj = cj_data(ctx, s, s["unit"])
    X, y = np.column_stack(cj["X"]), np.asarray(cj["y"])
    y[X[:, 2] == 1] = 1.0                              # one group all 1: Stata drops it
    real = more.cj_data
    more.cj_data = lambda *a, **k: {**real(*a, **k), "y": y}
    try:
        r = more.logit_of(ctx, {"id": "g", "spec": s})
    finally:
        more.cj_data = real
    keep = X[:, 2] == 0
    Xk = np.delete(X[keep], 2, axis=1)
    m = sm.Logit(y[keep], Xk).fit(disp=0, cov_type="HC0")
    assert r["dropped"] == int((~keep).sum()) and r["n"] == int(keep.sum())
    assert r["terms"][0]["b"] == pytest.approx(m.params[1], rel=1e-7)


# ---- the p rule for on-demand checks (decision 2) ----------------------------------------------------

def _ps(v, inside=False):
    """Every value under a p key of a check's answer, in order."""
    if isinstance(v, dict):
        return [x for k, y in v.items() if k != "p_rule" for x in _ps(y, inside or more.is_p_key(k))]
    if isinstance(v, list):
        return [x for y in v for x in _ps(y, inside)]
    return [v] if inside and (v is None or isinstance(v, (int, float))) else []


def test_the_p_rule_rests_on_the_fit_not_on_the_checks_own_df():
    ctx = type("C", (), {"min_df": 10})()
    out = {"id": 1, "n": 36, "bp": {"stat": 2.0, "df": 1, "p": 0.157}, "jb": {"stat": 1.0, "df": 2, "p": 0.6},
           "terms": [{"b": 1.0, "p": 0.02, "p_lr": 0.3, "pK": [0.1, None]}], "p_note": "text", "pseudo_r2": 0.2}
    plain = {"n": 36, "k": 2, "G": None}
    assert more.withhold_p(ctx, out, "diagnostics_of", plain) is out       # 34 residual df: a χ²(1) keeps its p
    few = more.withhold_p(ctx, out, "diagnostics_of", {"n": 36, "k": 2, "G": 3})
    assert _ps(few) == [None] * 6 and few["pseudo_r2"] == 0.2 and few["p_note"] == "text" and few["bp"]["stat"] == 2.0
    r = few["p_rule"]
    assert (r["df"], r["min_df"], r["withheld"]) == (2, 10, True) and "3 clusters" in r["text"]
    assert out["bp"]["p"] == 0.157                                       # the check's own answer is not changed
    assert r["values"] == [[["bp", "p"], 0.157], [["jb", "p"], 0.6], [["terms", 0, "p"], 0.02],
                           [["terms", 0, "p_lr"], 0.3], [["terms", 0, "pK", 0], 0.1]]
    assert more.withhold_p(ctx, out, "diagnostics_of", {"n": 8, "k": 2, "G": None})["p_rule"]["df"] == 6
    # The note says what the headline does: it withholds its own p on n - k only; G - 1 short, it shows it, flagged.
    assert "shown, flagged as resting on few clusters" in r["text"] and "withheld below" not in r["text"]
    nk = more.withhold_p(ctx, out, "diagnostics_of", {"n": 8, "k": 2, "G": None})["p_rule"]["text"]
    assert "as the test's own p is withheld below 10" in nk and "few clusters" not in nk
    # Clustered with enough clusters but few n - k: the headline withholds, so the check does too.
    both = more.withhold_p(ctx, out, "diagnostics_of", {"n": 12, "k": 5, "G": 12})["p_rule"]
    assert (both["df"], both["withheld"]) == (7, True) and "12 units less 5" in both["text"]
    assert "withheld below 10" in both["text"]
    # Two fits (compare): the fewer df decide.
    assert more.withhold_p(ctx, out, "compare_of", plain, {"n": 9, "k": 2, "G": None})["p_rule"]["df"] == 7
    # A p that is a rank among permutations or sign patterns has no t, F or χ² reference: shown, with why.
    wb = more.withhold_p(ctx, {"p": 0.25, "G": 3}, "wildboot_of", {"n": 36, "k": 2, "G": 3})
    assert wb["p"] == 0.25 and wb["p_rule"]["withheld"] is False and "rank" in wb["p_rule"]["text"]
    assert more.withhold_p(ctx, {"p": None}, "diagnostics_of", {"n": 5, "k": 2, "G": None}) == {"p": None}


def test_checks_withhold_p_below_10_residual_df_of_the_fit_and_log_nothing(client):
    root, c = client
    plain = run(c)
    d = c.get(f"/api/analyses/{plain}/diagnostics").json()
    assert "p_rule" not in d and d["bp"]["p"] is not None                 # 34 residual df
    i = run(c, se=f"cl_{sp.TOP_KEY}")                                     # 3 provinces: G - 1 = 2
    lines = len(read_log(root))
    d = c.get(f"/api/analyses/{i}/diagnostics").json()
    assert d["p_rule"]["withheld"] and d["p_rule"]["df"] == 2 and d["bp"]["p"] is None and d["jb"]["p"] is None
    e = next(x for x in read_log(root) if x["id"] == i)
    assert e["n"] - e["k"] >= 10 and not e["few"]                         # the headline shows its own p
    assert "withheld below" not in d["p_rule"]["text"] and "shown, flagged" in d["p_rule"]["text"]
    assert all(p is None for p in _ps(d))
    assert {tuple(p): v for p, v in d["p_rule"]["values"]}[("bp", "p")] == pytest.approx(
        c.get(f"/api/analyses/{plain}/diagnostics").json()["bp"]["p"])   # the same units and fit: shown anyway, the same p
    assert d["bp"]["stat"] is not None and d["terms"][0]["vif"] is not None    # only p is withheld
    wb = c.get(f"/api/analyses/{i}/wildboot").json()
    assert wb["p"] is not None and wb["p_rule"]["withheld"] is False
    assert len(read_log(root)) == lines                                   # nothing logged
