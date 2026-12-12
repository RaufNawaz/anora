"""Exploration (anora.analysis.explore, GET /api/explore): one variable's summary and histogram, two variables'
pairs and correlations, transforms, unknown names refused, and a planned outcome withheld while blinded."""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make

from anora.analysis import explore as ex
from anora.analysis import prereg as pr
from anora.analysis.context import project_context_for
from anora.server.app import create_app


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("explore"))


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    return r


def test_one_variable(built):
    ctx = project_context_for(built)
    r = ex.explore(ctx, sp.FINE_KEY, "welfare")
    vals = [v for v in ctx.tables[sp.FINE_KEY].columns["welfare"] if v is not None]
    assert r["x"]["n"] == len(vals) and r["x"]["mean"] == pytest.approx(np.mean(vals))
    assert r["x"]["median"] == pytest.approx(np.median(vals)) and sum(b["n"] for b in r["x"]["bins"]) == len(vals)
    assert "pairs" not in r and "no p-value" in r["note"]


@pytest.mark.parametrize("case", ["skewed", "iqr_zero"])
def test_kernel_density_matches_stata(case):
    """Stata 19's kdensity, nograph generate() at its defaults (stata_kdensity.json): the bandwidth, the grid from
    min - h to max + h at min(N, 50) points, and the Epanechnikov density, including the sd fallback for an IQR of 0."""
    ref = json.loads((Path(__file__).parent / "stata_kdensity.json").read_text())[case]
    kd = ex.kdensity(ref["x"] + [None])
    assert kd["h"] == pytest.approx(ref["bwidth"], rel=1e-12)
    np.testing.assert_allclose(kd["at"], ref["at"], rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(kd["density"], ref["density"], rtol=1e-10, atol=1e-15)
    assert ex.kdensity([3.0, 3.0, None]) is None and ex.kdensity([1.0]) is None


def test_density_drawn_only_where_it_reads():
    """No curve for 10 or fewer values (a 0/1 variable) or a tail so long that 50 points step over the kernel."""
    r = np.random.default_rng(2)
    assert ex._drawn_density(list(r.normal(size=300))) is not None
    assert ex._drawn_density([0.0, 1.0] * 100) is None
    assert ex._drawn_density(list(r.lognormal(0, 2.5, 3000))) is None


@pytest.mark.parametrize(("case", "col", "bw"), [("wavy", "s8", 0.8), ("wavy", "s3", 0.3), ("seven", "s8", 0.8)])
def test_lowess_matches_stata(case, col, bw):
    """Stata 19's lowess y x, generate() (stata_lowess.json) at every unit (N <= points), in x's order."""
    ref = json.loads((Path(__file__).parent / "stata_lowess.json").read_text())[case]
    got = ex.lowess(ref["x"], ref["y"], bwidth=bw)
    o = np.argsort(ref["x"])
    np.testing.assert_allclose([p["x"] for p in got], np.array(ref["x"])[o], rtol=0, atol=0)
    np.testing.assert_allclose([p["y"] for p in got], np.array(ref[col])[o], rtol=1e-12)
    assert len(ex.lowess(np.arange(500.0), np.arange(500.0) ** 2)) == 100 and ex.lowess([1, 1, 1], [1, 2, 3]) == []
    assert ex.lowess([1.0, 2.0, 3.0], [1.0, 5.0, 2.0]) == []        # N = 3: k = 0, every window one unit wide, Stata's .
    assert [p["x"] for p in ex.lowess([1.0, 1.0, 2.0, 2.0], [1.0, 2.0, 3.0, 4.0])] == [1.0, 2.0]   # 2 of 4 missing


def test_variance_between_groups(built):
    ctx = project_context_for(built)
    r = ex.explore(ctx, sp.FINE_KEY, "welfare")
    b = next(g for g in r["between"] if g["group"] == sp.TOP_KEY)
    vals = np.array(ex.column(ctx, sp.FINE_KEY, "welfare", "none"), dtype=float)
    grp = np.array(ctx.group_of(sp.TOP_KEY, sp.FINE_KEY))
    fit = np.zeros_like(vals)
    for g in set(grp):
        fit[grp == g] = vals[grp == g].mean()
    assert b["G"] == 3 and b["share"] == pytest.approx(((fit - vals.mean()) ** 2).sum() / ((vals - vals.mean()) ** 2).sum())
    assert "between" not in ex.explore(ctx, sp.FINE_KEY, "welfare", "none", "lights")


def test_two_variables_and_transforms(built):
    ctx = project_context_for(built)
    r = ex.explore(ctx, sp.FINE_KEY, "n_shrines", "log1p", "welfare")
    px = np.array([p["x"] for p in r["pairs"]])
    py = np.array([p["y"] for p in r["pairs"]])
    raw = dict(zip(ctx.tables[sp.FINE_KEY].ids, ctx.tables[sp.FINE_KEY].columns["n_shrines"], strict=True))
    assert all(p["x"] == pytest.approx(math.log1p(raw[p["id"]])) for p in r["pairs"])
    assert r["r"] == pytest.approx(np.corrcoef(px, py)[0, 1]) and -1 <= r["rho"] <= 1 and r["n_pairs"] == len(px)
    from anora.spatial.lisa import lee_l
    from anora.spatial.moran import neighbours
    pos = {f: i for i, f in enumerate(ctx.tables[sp.FINE_KEY].ids)}
    both = [pos[p["id"]] for p in r["pairs"]]
    assert r["lee"] == lee_l(px, py, neighbours(ctx, {}, sp.FINE_KEY, both)["nb"]) and r["lee"] is not None
    z = ex.explore(ctx, sp.FINE_KEY, "welfare", "z")["x"]
    assert z["mean"] == pytest.approx(0, abs=1e-12) and z["sd"] == pytest.approx(1)


def test_refusals(built):
    ctx = project_context_for(built)
    for args, msg in (((sp.FINE_KEY, "nope"), "no variable"), (("nowhere", "welfare"), "no unit"),
                      ((sp.FINE_KEY, "welfare", "cube"), "no transform")):
        with pytest.raises(ex.ExploreError, match=msg):
            ex.explore(ctx, *args)


def test_server_and_blinding(root, tmp_path):
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        ok = c.get(f"/api/explore?unit={sp.FINE_KEY}&x=n_shrines&y=welfare")
        assert ok.status_code == 200 and ok.json()["n_pairs"] > 0
        assert c.get(f"/api/explore?unit={sp.FINE_KEY}&x=nope").status_code == 422
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}]}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        assert c.get(f"/api/explore?unit={sp.FINE_KEY}&x=n_shrines&y=welfare").status_code == 403
        assert c.get(f"/api/explore?unit={sp.FINE_KEY}&x=n_shrines").status_code == 200
        assert c.get(f"/api/lisa?unit={sp.FINE_KEY}&x=welfare").status_code == 403
        assert c.get(f"/api/lisa?unit={sp.FINE_KEY}&x=lights&y=welfare").status_code == 403
        assert c.get(f"/api/lisa?unit={sp.FINE_KEY}&x=n_shrines&per=welfare").status_code == 403
        assert c.get(f"/api/explore/correlations?unit={sp.FINE_KEY}&keys=lights,welfare").status_code == 403
        ok = c.get(f"/api/explore/correlations?unit={sp.FINE_KEY}&keys=lights,n_shrines")
        assert ok.status_code == 200 and ok.json()["r"][0][0] == pytest.approx(1.0), ok.text
        assert c.get(f"/api/explore/describe?unit={sp.FINE_KEY}&keys=lights,welfare").status_code == 403
        assert c.get(f"/api/explore/correlogram?unit={sp.FINE_KEY}&x=welfare").status_code == 403
        assert c.get(f"/api/explore/correlogram?unit={sp.FINE_KEY}&x=lights&perms=99").status_code == 200
        assert c.get(f"/api/explore/describe?unit={sp.FINE_KEY}&keys=composite").status_code == 403
        d = c.get(f"/api/explore/describe?unit={sp.FINE_KEY}&keys=lights,n_shrines").json()
        assert [r["key"] for r in d["rows"]] == ["lights", "n_shrines"] and "bins" not in d["rows"][0]
        assert c.get(f"/api/explore?unit={sp.FINE_KEY}&x=n_shrines&y=lights&c=welfare:z").status_code == 403
        r = c.get(f"/api/explore?unit={sp.FINE_KEY}&x=n_shrines&tfx=log1p&y=lights&c=population")
        assert r.status_code == 200 and r.json()["binned_controls"][0]["key"] == "population", r.text
        r = c.get(f"/api/lisa?unit={sp.FINE_KEY}&x=n_shrines&tf=log1p&perms=199")
        assert r.status_code == 200 and sum(r.json()["counts"].values()) == r.json()["n"]
        assert c.get(f"/api/lisa?unit={sp.FINE_KEY}&x=n_shrines&adjust=holm").status_code == 422
        assert pr.state(root)["blinded"] == ["welfare"]


def test_lisa(built):
    ctx = project_context_for(built)
    r = ex.lisa(ctx, sp.FINE_KEY, "welfare", perms=199, seed=3)
    vals = [v for v in ctx.tables[sp.FINE_KEY].columns["welfare"] if v is not None]
    assert r["n"] == len(vals) and len(r["rows"]) == len(vals) and "not why" in r["note"]
    z = np.array(vals) - np.mean(vals)
    row = next(x for x in r["rows"] if x["cluster"] != "isolate")
    zi = row["value"] - np.mean(vals)
    assert row["I"] == pytest.approx(zi * row["lag"] / (z @ z / len(z)), rel=1e-12)
    assert ex.lisa(ctx, sp.FINE_KEY, "welfare", perms=199, seed=3) == r
    zs = np.array([x["value"] for x in r["rows"] if x["lag"] is not None]) - np.mean(vals)
    lags = np.array([x["lag"] for x in r["rows"] if x["lag"] is not None])
    assert r["global_I"] == pytest.approx(len(vals) / len(zs) * (zs @ lags) / (z @ z), rel=1e-12)
    assert ex.lisa(ctx, sp.FINE_KEY, "welfare", weights="knn", k=4, perms=199)["w"] == "4 nearest centroids"
    for kw, msg in (({"adjust": "holm"}, "no adjustment"), ({"weights": "queen"}, "no weights"),
                    ({"perms": 5}, "perms"), ({"alpha": 2.0}, "alpha")):
        with pytest.raises(ex.ExploreError, match=msg):
            ex.lisa(ctx, sp.FINE_KEY, "welfare", **kw)



def test_lisa_refuses_a_run_of_minutes(built, monkeypatch):
    monkeypatch.setattr(ex, "MAX_DRAWS", 36 * 500)
    with pytest.raises(ex.ExploreError, match="at most 500 permutations"):
        ex.lisa(project_context_for(built), sp.FINE_KEY, "welfare", perms=999)


def test_hot_spots(built):
    ctx = project_context_for(built)
    g = ex.lisa(ctx, sp.FINE_KEY, "welfare", stat="gi")
    assert g["stat"] == "gi" and set(g["counts"]) == {"hot", "cold", "ns", "isolate"} and "perms" not in g
    assert sum(g["counts"].values()) == g["n"] and all("z" in r for r in g["rows"])
    assert g["global_G"]["EG"] > 0 and 0 <= g["global_G"]["p"] <= 1                   # welfare is positive here
    with pytest.raises(ex.ExploreError, match="no statistic"):
        ex.lisa(ctx, sp.FINE_KEY, "welfare", stat="getis")
    gc = ex.lisa(ctx, sp.FINE_KEY, "welfare", stat="geary", perms=199)
    assert set(gc["counts"]) == {"HH", "LL", "OP", "NEG", "ns", "isolate"} and sum(gc["counts"].values()) == gc["n"]
    assert all("c" in r for r in gc["rows"]) and "not why" in gc["note"]


def test_lisa_of_an_eb_rate(built):
    from anora.spatial.lisa import eb_rate
    ctx = project_context_for(built)
    r = ex.lisa(ctx, sp.FINE_KEY, "n_shrines", per="population", perms=199)
    e, b = ex.column(ctx, sp.FINE_KEY, "n_shrines", "none"), ex.column(ctx, sp.FINE_KEY, "population", "none")
    at = [i for i in range(len(e)) if e[i] is not None and b[i] and b[i] > 0]
    assert r["per"] == {"key": "population", "label": "Population"} and r["n"] == len(at)
    assert [x["value"] for x in r["rows"]] == pytest.approx(eb_rate([e[i] for i in at], [b[i] for i in at]).tolist())
    mv = ex.lisa(ctx, sp.FINE_KEY, "welfare", stat="geary", y="lights", perms=99)
    assert mv["y"]["key"] == "lights" and set(mv["counts"]) == {"POS", "NEG", "ns", "isolate"} and mv["rows"][0]["c"] >= 0
    lo = ex.lisa(ctx, sp.FINE_KEY, "welfare", stat="losh")
    assert set(lo["counts"]) == {"volatile", "ns", "isolate"} and np.mean([r["H"] for r in lo["rows"]]) > 0
    nm = ex.lisa(ctx, sp.FINE_KEY, "welfare", stat="match", y="lights", k=4)
    assert nm["k"] == 4 and all(0 <= r["matches"] <= 4 for r in nm["rows"]) and nm["w"].lower().startswith("4")
    with pytest.raises(ex.ExploreError, match="0 or 1"):
        ex.lisa(ctx, sp.FINE_KEY, "welfare", stat="join")
    for kw, msg in (({"x": "welfare"}, "not a count"), ({"per": "lights"}, "not a population"),
                    ({"tf": "log1p"}, "untransformed count"),
                    ({"x": "population"}, "per itself")):
        with pytest.raises(ex.ExploreError, match=msg):
            ex.lisa(ctx, sp.FINE_KEY, kw.get("x", "n_shrines"), kw.get("tf", "none"), per=kw.get("per", "population"))


def test_bivariate_lisa(built):
    from anora.spatial.lisa import local_moran_bv
    ctx = project_context_for(built)
    b = ex.lisa(ctx, sp.FINE_KEY, "lights", y="n_shrines", tf_y="log1p", perms=199)
    assert b["y"] == {"key": "n_shrines", "tf": "log1p", "label": ctx.variables["n_shrines"].label}
    assert sum(b["counts"].values()) == b["n"] and "Bivariate" in b["note"] and all("y" in r for r in b["rows"])
    from anora.spatial.moran import neighbours
    ids = ctx.tables[sp.FINE_KEY].ids
    nb = neighbours(ctx, {"weights": "contig", "k": 6}, sp.FINE_KEY, [ids.index(x["id"]) for x in b["rows"]])["nb"]
    r = local_moran_bv([x["value"] for x in b["rows"]], [x["y"] for x in b["rows"]], nb, 199, 1)
    assert b["global_I"] == pytest.approx(r["global_I"], rel=1e-12)
    with pytest.raises(ex.ExploreError, match="neighbour match only"):
        ex.lisa(ctx, sp.FINE_KEY, "lights", stat="gi", y="welfare")


def test_binned_scatter_and_its_covariate_adjustment():
    rng = np.random.default_rng(0)
    n = 2000
    w = rng.normal(size=n)
    x = w + rng.normal(size=n)
    y = x + 2 * w + rng.normal(size=n)                   # the slope on x, w held fixed, is 1
    raw = ex.binned(x, y)
    assert len(raw) == 20 and sum(b["n"] for b in raw) == n
    first = raw[0]
    inb = (x >= first["lo"]) & (x < first["hi"])
    assert first["y"] == pytest.approx(y[inb].mean()) and first["n"] == inb.sum()
    slope = lambda bins: np.polyfit([b["x"] for b in bins], [b["y"] for b in bins], 1)[0]
    adj = ex.binned(x, y, w[:, None])
    assert slope(raw) == pytest.approx(2.0, abs=0.2) and slope(adj) == pytest.approx(1.0, abs=0.15)
    D = np.array([[(x[i] >= b["lo"]) and (x[i] < b["hi"] or k == len(adj) - 1) for k, b in enumerate(adj)]
                  for i in range(n)], dtype=float)
    coef = np.linalg.lstsq(np.hstack([D, w[:, None]]), y, rcond=None)[0]
    assert [b["y"] for b in adj] == pytest.approx(list(coef[:-1] + w.mean() * coef[-1]))
    assert ex.binned(np.ones(10), np.arange(10.0)) == []


def test_explore_carries_the_binned_scatter(built):
    ctx = project_context_for(built)
    r = ex.explore(ctx, sp.FINE_KEY, "n_shrines", "log1p", "welfare", c=[("lights", "none")])
    assert r["binned"] and r["binned_controls"][0]["key"] == "lights" and r["binned_n"] <= r["n_pairs"]
    assert "binned" not in ex.explore(ctx, sp.FINE_KEY, "welfare")
    import statsmodels.api as sm  # pcorr's identity: partial r = t / sqrt(t² + df)
    p = {q["id"]: q for q in r["pairs"]}
    li = dict(zip(ctx.tables[sp.FINE_KEY].ids, ex.column(ctx, sp.FINE_KEY, "lights", "none"), strict=True))
    ids = [i for i in p if li[i] is not None]
    fit = sm.OLS([p[i]["y"] for i in ids], np.column_stack([np.ones(len(ids)), [p[i]["x"] for i in ids], [li[i] for i in ids]])).fit()
    t = fit.tvalues[1]
    assert r["partial_r"] == pytest.approx(t / np.sqrt(t * t + fit.df_resid), rel=1e-9)
    assert ex.explore(ctx, sp.FINE_KEY, "n_shrines", "log1p", "welfare")["partial_r"] is None
    w = np.arange(20.0) * 1e6                      # x is the control, scaled large: nothing left of it
    assert ex._partial_r(w + 3e6, np.sin(np.arange(20.0)), w) is None
    assert ex._partial_r(np.cos(np.arange(20.0)), np.sin(np.arange(20.0)), w * 1e-9) is not None


def test_correlogram_semivariance(built):
    ctx = project_context_for(built)
    r = ex.correlogram(ctx, sp.FINE_KEY, "lights", perms=99)
    vals = ex.column(ctx, sp.FINE_KEY, "lights", "none")
    idx = [i for i, v in enumerate(vals) if v is not None]
    cen = ctx.geometry[sp.FINE_KEY].centroids
    v = np.array([vals[i] for i in idx])
    lat = np.array([cen[i][1] for i in idx])
    lon = np.array([cen[i][0] for i in idx])
    for row in r["rows"]:
        sq, N = 0.0, 0
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                dy = (lat[a] - lat[b]) * ctx.km
                dx = (lon[a] - lon[b]) * ctx.km * math.cos((lat[a] + lat[b]) * math.pi / 360)
                d = math.hypot(dx, dy)
                if (d >= 0 if row["lo"] == 0 else d > row["lo"]) and d <= row["hi"]:
                    sq, N = sq + (v[a] - v[b]) ** 2, N + 1
        assert row["pairs"] == N
        assert row["gamma"] == (pytest.approx(sq / (2 * N), rel=1e-9) if N else None)
    assert r["variance"] == pytest.approx(float(np.var(v, ddof=1)))


def test_correlogram(built):
    ctx = project_context_for(built)
    r = ex.correlogram(ctx, sp.FINE_KEY, "welfare", perms=199)
    assert [b["hi"] for b in r["rows"]] == ctx.cuts_for(sp.FINE_KEY) and r["rows"][0]["lo"] == 0
    first = next(b for b in r["rows"] if b["I"] is not None)
    vals = np.array(ex.column(ctx, sp.FINE_KEY, "welfare", "none"), dtype=float)
    cen = ctx.geometry[sp.FINE_KEY].centroids
    lon, lat = np.array([c[0] for c in cen]), np.array([c[1] for c in cen])
    n = len(vals)
    D = np.hypot((lon[:, None] - lon[None, :]) * ctx.km * np.cos(np.radians((lat[:, None] + lat[None, :]) / 2)),
                 (lat[:, None] - lat[None, :]) * ctx.km)
    W = ((D > first["lo"]) & (D <= first["hi"])).astype(float)
    np.fill_diagonal(W, 0)
    z = vals - vals.mean()
    assert first["I"] == pytest.approx(n / W.sum() * (z @ W @ z) / (z @ z), rel=1e-10)
    assert first["pairs"] == W.sum() // 2 and 0 < first["p"] <= 1 and ex.correlogram(ctx, sp.FINE_KEY, "welfare", perms=199) == r


def test_correlogram_refuses_a_run_of_minutes(built, monkeypatch):
    monkeypatch.setattr(ex, "MAX_CG_WORK", 1000)
    with pytest.raises(ex.ExploreError, match="would take minutes"):
        ex.correlogram(project_context_for(built), sp.FINE_KEY, "welfare", perms=999)


def test_describe_missingness_patterns(built, monkeypatch):
    ctx = project_context_for(built)
    keys = [k for k in ctx.variables if sp.FINE_KEY in ctx.variables[k].units][:3]
    gaps = {keys[0]: range(5), keys[1]: range(3, 7)}           # 0-2 the first, 3-4 both, 5-6 the second
    real = ex.column
    monkeypatch.setattr(ex, "column", lambda c, u, k, tf: [None if i in gaps.get(k, ()) else v
                                                           for i, v in enumerate(real(c, u, k, tf))])
    d = ex.describe(ctx, sp.FINE_KEY, keys)
    n = len(ctx.tables[sp.FINE_KEY])
    assert d["complete"] == n - 7 and d["rest"] == 0
    assert d["patterns"] == [{"missing": [keys[0]], "n": 3}, {"missing": [keys[1]], "n": 2},
                             {"missing": [keys[0], keys[1]], "n": 2}]
    assert [r["missing"] for r in d["rows"]] == [5, 4, 0]


def test_describe_matches_one_variable(built):
    ctx = project_context_for(built)
    d = ex.describe(ctx, sp.FINE_KEY, ["welfare", "lights", "welfare"])
    one = ex.explore(ctx, sp.FINE_KEY, "welfare")["x"]
    sk, ku = d["rows"][0].pop("skewness"), d["rows"][0].pop("kurtosis")
    assert len(d["rows"]) == 2 and d["rows"][0] == {"key": "welfare", "label": d["rows"][0]["label"],
                                                    **{k: v for k, v in one.items() if k not in ("bins", "tf", "density")}}
    from scipy.stats import kurtosis, skew  # summarize, detail's: moments about the mean, divided by n
    w = [v for v in ex.column(ctx, sp.FINE_KEY, "welfare", "none") if v is not None]
    assert sk == pytest.approx(skew(w), rel=1e-12) and ku == pytest.approx(kurtosis(w, fisher=False), rel=1e-12)
    with pytest.raises(ex.ExploreError, match="name 1 to"):
        ex.describe(ctx, sp.FINE_KEY, [])


def test_correlation_matrix(built):
    ctx = project_context_for(built)
    m = ex.correlations(ctx, sp.FINE_KEY, ["welfare", "lights", "n_shrines", "lights"])
    assert m["keys"] == ["welfare", "lights", "n_shrines"] and m["r"][0][0] == pytest.approx(1.0)
    pair = ex.explore(ctx, sp.FINE_KEY, "welfare", "none", "lights")
    assert m["r"][0][1] == m["r"][1][0] == pytest.approx(pair["r"]) and m["n"][0][1] == pair["n_pairs"]
    with pytest.raises(ex.ExploreError, match="name 2 to"):
        ex.correlations(ctx, sp.FINE_KEY, ["welfare"])
    from scipy.stats import spearmanr
    s = ex.correlations(ctx, sp.FINE_KEY, ["welfare", "lights"], method="spearman")
    assert s["method"] == "spearman" and s["r"][0][1] == pytest.approx(pair["rho"])
    a, b = (np.array(ex.column(ctx, sp.FINE_KEY, k, "none"), dtype=float) for k in ("welfare", "lights"))
    ok = ~np.isnan(a) & ~np.isnan(b)
    assert s["r"][0][1] == pytest.approx(spearmanr(a[ok], b[ok]).statistic, rel=1e-12)
    with pytest.raises(ex.ExploreError, match="no method"):
        ex.correlations(ctx, sp.FINE_KEY, ["welfare", "lights"], method="kendall")


def test_constant_variable_has_no_correlation(built, monkeypatch):
    """A variable at one value everywhere (100% above the WHO guideline, asinh'd) has a float std of ~1e-15, not 0:
    it has no r or rho, rather than a garbage r and a 500 from rho's division by zero."""
    ctx = project_context_for(built)
    real = ex.column
    def column(ctx, unit, key, tf):
        vals = real(ctx, unit, key, tf)
        return [math.asinh(100) if v is not None else None for v in vals] if key == "welfare" else vals
    monkeypatch.setattr(ex, "column", column)
    assert np.array([v for v in column(ctx, sp.FINE_KEY, "welfare", "none") if v is not None]).std() > 0
    r = ex.explore(ctx, sp.FINE_KEY, "welfare", "none", "lights")
    assert r["r"] is None and r["rho"] is None and r["lee"] is None
    for method in ("pearson", "spearman"):
        m = ex.correlations(ctx, sp.FINE_KEY, ["welfare", "lights"], method=method)
        assert m["r"][0][1] is None and m["r"][0][0] is None


def test_correlation_table():
    """The correlations as a paper table: r below the diagonal, the pair counts above it only when they differ."""
    from anora.paper import corrtable
    d = {"unit": "u", "units": "districts", "method": "pearson", "keys": ["a", "b", "c"], "labels": ["A", "B", "C"],
         "r": [[1.0, -0.5, None], [-0.5, 1.0, 0.25], [None, 0.25, None]], "n": [[9, 9, 4], [9, 9, 8], [4, 8, 8]],
         "note": ex.NOTE}
    t = corrtable.build(d)
    assert t["head"] == ["", "(1)", "(2)", "(3)"]
    assert t["rows"] == [["(1) A", "1", "9", "4"], ["(2) B", "-0.500", "1", "8"], ["(3) C", "—", "0.250", "—"]]
    assert "above the diagonal" in t["notes"][0] and t["notes"][1] == ex.NOTE and t["notes"][2].startswith("—")
    same = corrtable.build({**d, "r": [[1.0, 0.5], [0.5, 1.0]], "n": [[7, 7], [7, 7]], "keys": ["a", "b"],
                            "labels": ["A", "B"], "method": "spearman"})
    assert same["rows"] == [["(1) A", "1", ""], ["(2) B", "0.500", "1"]]
    assert same["notes"][0].startswith("Spearman's rho") and "7 districts for every pair" in same["notes"][0]
    assert len(same["notes"]) == 2
    tex = corrtable.render(d, "tex")
    assert tex.startswith("% Anora correlations from the project's data") and r"\toprule" in tex and "$-0.500$" in tex
    bare = corrtable.render(d, "tex", bare=True)
    assert bare.startswith("% Anora correlations") and r"\begin{table}" not in bare and "% Descriptive only" in bare


def test_correlation_table_served(root, tmp_path):
    from anora.paper import corrtable
    ctx = project_context_for(root)
    q = f"/api/explore/correlations?unit={sp.FINE_KEY}&keys=lights,n_shrines,welfare"
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        d = c.get(q).json()
        assert c.get(q + "&format=md").text == corrtable.render(d, "md")
        j = c.get(q + "&format=json&method=spearman").json()
        assert j["r"] == ex.correlations(ctx, sp.FINE_KEY, ["lights", "n_shrines", "welfare"], "spearman")["r"]
        r = c.get(q + "&format=csv&download=1")
        assert r.headers["content-type"].startswith("text/csv") and "attachment" in r.headers["content-disposition"]
        assert c.get(q + "&format=docx").content[:2] == b"PK"
        assert c.get(q + "&format=pdf").status_code == 422
        assert c.get(f"/api/explore/correlations?unit={sp.FINE_KEY}&keys=lights&format=md").status_code == 422
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}]}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        assert c.get(q + "&format=csv").status_code == 403


def test_minimum_detectable_effect(built, root, tmp_path):
    from scipy.stats import t

    from anora.analysis.power import mde
    ctx = project_context_for(built)
    r = mde(ctx, sp.FINE_KEY, [{"key": "n_shrines", "tf": "log1p"}], [{"key": "lights", "tf": "none"}])
    x = np.log1p(ex.column(ctx, sp.FINE_KEY, "n_shrines", "none"))
    w = np.array(ex.column(ctx, sp.FINE_KEY, "lights", "none"))
    n = len(x)
    r2 = np.corrcoef(x, w)[0, 1] ** 2                                  # one control: R² is the squared correlation
    row = r["rows"][0]
    assert r["n"] == n and r["df"] == n - 3 and row["r2"] == pytest.approx(r2, rel=1e-9)
    want = (t.ppf(0.975, n - 3) + t.ppf(0.8, n - 3)) / np.sqrt((n - 1) * (1 - r2))
    assert row["mde"] == pytest.approx(want, rel=1e-12) and "independent" in r["note"]
    same = mde(ctx, sp.FINE_KEY, [{"key": "lights"}, {"key": "lights", "tf": "z"}], [])
    assert [x["mde"] for x in same["rows"]] == [None, None]           # each a rescaling of the other
    with pytest.raises(ex.ExploreError, match="at least one"):
        mde(ctx, sp.FINE_KEY, [], [])
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        q = f"/api/power?unit={sp.FINE_KEY}&x=n_shrines:log1p&c=lights"
        assert c.get(q).json()["rows"][0]["mde"] == pytest.approx(want, rel=1e-12)
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}]}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        assert c.get(q).status_code == 200                              # the outcome is not read
        assert c.get(f"/api/power?unit={sp.FINE_KEY}&x=lights,welfare").status_code == 403
