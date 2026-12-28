"""The checks and logged estimators that were proved only against the Shrines viewer's JavaScript goldens, or by no
outside implementation at all, compared with an independent one on simulated data (PLAN_1_0 P5, the methods
reference): the added-variable plot and the logged joint Wald test, Benjamini-Hochberg, the rank correlations and
fragility against statsmodels and scipy on the made-up project of tests/synthetic_project.py (fixed seeds); the
residual correlogram's band Moran's I against PySAL esda's Moran, and Moran's I of the residuals against spreg's
Moran test of OLS residuals (the same test as R spdep's lm.morantest), on simulated points in esda_moran_resid.json.

esda_moran_resid.json was made once, outside this project's environment (esda is not a dependency), by

    uv venv -p 3.12 esda-venv && VIRTUAL_ENV=esda-venv uv pip install esda libpysal spreg
    esda-venv/bin/python -I -W ignore make_esda_moran.py esda_moran_resid.json

with esda 2.10.0, libpysal 4.15.1, spreg 1.9.2, numpy 2.6.0, scipy 1.18.1, Python 3.12.3 (its made_by), where
make_esda_moran.py is:

    import json, math, sys
    import numpy as np, esda, libpysal, spreg, scipy
    from libpysal.weights import KNN, W
    from spreg.diagnostics_sp import MoranRes
    rng = np.random.default_rng(20261228)
    n, KM, CUTS = 150, 6371.0088 * math.pi / 180, [50.0, 100.0, 200.0, 400.0]
    lon, lat = rng.uniform(66, 72, n), rng.uniform(28, 34, n)
    x1, x2 = rng.normal(size=n), rng.normal(size=n)
    cl = math.cos(math.radians(lat.mean()))
    knn = KNN(np.column_stack([lon * cl, lat]), k=6)       # Anora's k nearest, longitude scaled by cos(mean latitude)
    nb = [sorted(int(j) for j in knn.neighbors[i]) for i in range(n)]
    e0 = rng.normal(size=n)
    y = 1 + 0.5 * x1 - 0.3 * x2 + e0 + 0.8 * np.array([e0[a].mean() for a in nb])
    knn.transform = "r"
    ols = spreg.OLS(y[:, None], np.column_stack([x1, x2]))
    u = ols.u.ravel()
    mr = MoranRes(ols, knn, z=True)                         # spreg's Moran test of OLS residuals (lm.morantest)
    mi = esda.Moran(u, knn, permutations=0)
    DY = (lat[:, None] - lat[None, :]) * KM                 # Anora's band distances: equirectangular km, longitude
    DX = (lon[:, None] - lon[None, :]) * KM * np.cos((lat[:, None] + lat[None, :]) * (math.pi / 360))
    D = np.sqrt(DX * DX + DY * DY)                          # scaled by the cosine of each pair's mean latitude
    np.fill_diagonal(D, np.inf)
    bands, lo = [], 0.0
    for hi in CUTS:
        B = (D > lo) & (D <= hi)
        wb = W({i: np.flatnonzero(B[i]).tolist() for i in range(n)}, silence_warnings=True)
        m = esda.Moran(u, wb, transformation="B", permutations=0)
        bands.append({"lo": lo, "hi": hi, "pairs": int(wb.s0 // 2), "I": float(m.I), "EI": float(m.EI)})
        lo = hi
    json.dump({"made_by": f"esda {esda.__version__}, libpysal {libpysal.__version__}, spreg {spreg.__version__}, "
               f"numpy {np.__version__}, scipy {scipy.__version__}, Python {sys.version.split()[0]}",
               "km": KM, "cuts": CUTS, "lon": lon.tolist(), "lat": lat.tolist(), "x1": x1.tolist(), "x2": x2.tolist(),
               "y": y.tolist(), "nb": nb, "resid": u.tolist(), "beta": ols.betas.ravel().tolist(),
               "moran_res": {"I": float(mr.I), "EI": float(mr.eI), "VI": float(mr.vI), "z": float(mr.zI),
                             "p": float(mr.p_norm)},
               "moran": {"I": float(mi.I), "EI": float(mi.EI)}, "bands": bands},
              open(sys.argv[1], "w"))

The band weights are binary and built from Anora's own distance (the equirectangular km band_moran uses), since
libpysal has no such metric: what is compared is the Moran's I esda computes on those weights. The k-nearest
neighbours are libpysal's own, and the test also holds Anora's neighbour lists to them.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import synthetic_project as sp
from test_server_analysis import make

from anora.analysis import explore, more
from anora.analysis.context import project_context_for
from anora.spatial import moran as moran_mod
from anora.stats.corr import corr_perm, spearman
from anora.stats.design import cj_data
from anora.stats.run import bh, hyp_key, run_spec

REF = json.loads((Path(__file__).parent / "esda_moran_resid.json").read_text(encoding="utf-8"))
REL = 1e-9          # far inside `anora run`'s 1e-6: the two sides are the same formula in other code; abs=0
                    # throughout, since pytest.approx's default 1e-12 would pass any p-value below it

X2 = [{"key": "n_shrines", "tf": "log1p", "sign": "+"}, {"key": "lights", "tf": "none", "sign": "+"}]
POP = [{"key": "population", "tf": "none"}]


def _pois(se: str, exposure=None) -> dict:
    return sp.spec(model="poisson", se=se, exposure=exposure, y={"key": "cases", "tf": "none"},
                   x=[{"key": "n_shrines", "tf": "log1p", "sign": "+"}], c=[{"key": "lights", "tf": "none"}])


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    return project_context_for(make(tmp_path_factory.mktemp("ref")))


def _design(ctx, s):
    cj = cj_data(ctx, s, s["unit"])
    return cj, np.column_stack(cj["X"]), np.asarray(cj["y"], dtype=np.float64)


# ---- (a) the added-variable plot: statsmodels' Frisch-Waugh-Lovell residuals and the full fit's coefficient ------

@pytest.mark.parametrize("fe", [None, sp.TOP_KEY])
@pytest.mark.parametrize("x", [0, 1])
def test_avplot_matches_statsmodels(ctx, fe, x):
    import statsmodels.api as sm
    s = sp.spec(x=X2, c=POP, fe=fe)
    r = more.avplot_of(ctx, {"id": "a", "spec": s}, x)
    cj, X, y = _design(ctx, s)
    others = np.delete(X, 1 + x, axis=1)                 # the other x, the control, the intercept, the fixed effects
    yr = sm.OLS(y, others).fit().resid
    xr = sm.OLS(X[:, 1 + x], others).fit().resid
    assert np.allclose([p["x"] for p in r["points"]], xr, rtol=REL, atol=1e-12)
    assert np.allclose([p["y"] for p in r["points"]], yr, rtol=REL, atol=1e-12)
    assert r["b"] == pytest.approx(float(sm.OLS(y, X).fit().params[1 + x]), rel=REL, abs=0)
    assert r["b"] == pytest.approx(float(sm.OLS(yr, xr).fit().params[0]), rel=REL, abs=0)
    t = ctx.tables[s["unit"]]
    assert [p["id"] for p in r["points"]] == [t.ids[int(i)] for i in cj["idx"]] and r["n"] == len(y)


# ---- (b) the residual correlogram: statsmodels' residuals in, esda's Moran's I by band out -------------------------

@pytest.mark.parametrize("pois", [False, True])
def test_correlogram_reads_statsmodels_residuals(ctx, monkeypatch, pois):
    """correlogram_of hands band_moran the OLS residuals (Poisson: the Pearson residuals) statsmodels gives, at the
    test's units and cutoffs."""
    import statsmodels.api as sm
    s = _pois("robust", "population") if pois else sp.spec(fe=sp.TOP_KEY)
    seen = {}

    def spy(ctx_, unit, idx, values, cuts, perms, seed):
        seen.update(unit=unit, idx=idx, values=values, cuts=cuts)
        return []
    monkeypatch.setattr(explore, "band_moran", spy)
    more.correlogram_of(ctx, {"id": "c", "spec": s, "cuts": [100, 300]}, perms=99)
    cj, X, y = _design(ctx, s)
    if pois:
        want = sm.GLM(y, X, family=sm.families.Poisson(), offset=np.asarray(cj["off"])).fit().resid_pearson
    else:
        want = sm.OLS(y, X).fit().resid
    assert np.allclose(seen["values"], want, rtol=1e-8, atol=1e-10)
    assert seen["idx"] == [int(i) for i in cj["idx"]] and seen["cuts"] == [100, 300] and seen["unit"] == s["unit"]


def _points():
    """A context with only what band_moran and neighbours read: the fixture's centroids at unit "u"."""
    return SimpleNamespace(geometry={"u": SimpleNamespace(centroids=list(zip(REF["lon"], REF["lat"], strict=True)))},
                           km=REF["km"], knn_mean_lat=True, cuts_for=lambda u: REF["cuts"])


def test_correlogram_matches_esda(monkeypatch):
    """Each band's Moran's I and its expectation are esda's Moran on the band's binary weights (esda_moran_resid.json),
    and each band holds the pairs esda's weights hold."""
    n = len(REF["resid"])
    monkeypatch.setattr(more, "_residuals", lambda ctx_, s: ({"idx": list(range(n)), "n": n}, np.array(REF["resid"])))
    r = more.correlogram_of(_points(), {"id": "c", "spec": {"unit": "u", "model": "ols"}}, perms=99)
    assert len(r["rows"]) == len(REF["bands"]) == 4
    for got, want in zip(r["rows"], REF["bands"], strict=True):
        assert (got["lo"], got["hi"], got["pairs"]) == (want["lo"], want["hi"], want["pairs"])
        assert got["I"] == pytest.approx(want["I"], rel=REL, abs=0)
        assert got["expected"] == pytest.approx(want["EI"], rel=1e-12, abs=0)


# ---- (f) Moran's I of the residuals: spreg's test of OLS residuals and esda's Moran -------------------------------

def test_residual_moran_matches_spreg():
    """Anora's k nearest centroids are libpysal's KNN; on them, the logged Moran's I of OLS residuals (analytic, from
    the design) has spreg's I, expectation, variance, z and p, and the permutation form's I is esda's."""
    n = len(REF["y"])
    ctx = _points()
    spec = {"weights": "knn", "k": 6, "mperms": 99, "seed": 7}
    assert moran_mod.neighbours(ctx, spec, "u", list(range(n)))["nb"] == REF["nb"]
    X = np.column_stack([np.ones(n), REF["x1"], REF["x2"]])
    y = np.asarray(REF["y"])
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ b
    assert np.allclose(b, REF["beta"], rtol=1e-10) and np.allclose(e, REF["resid"], rtol=1e-8, atol=1e-12)
    design = {"cols": [X[:, j] for j in range(3)], "XtXi": np.linalg.inv(X.T @ X).tolist()}
    m = moran_mod.moran_of(ctx, spec, "u", list(range(n)), e, design)
    ref = REF["moran_res"]
    assert m["method"] == "analytic" and m["iso"] == 0
    for k in ("I", "EI", "VI", "z", "p"):
        assert m[k] == pytest.approx(ref[k], rel=REL, abs=0), k
    assert m["I"] == pytest.approx(REF["moran"]["I"], rel=REL, abs=0)
    perm = moran_mod.moran_of(ctx, spec, "u", list(range(n)), e, None)
    assert perm["method"] == "permutation" and perm["I"] == pytest.approx(REF["moran"]["I"], rel=REL, abs=0)


# ---- (c) the logged joint Wald test: statsmodels' f_test (OLS) and wald_test (Poisson) ----------------------------

def _R(kq: int, k: int) -> np.ndarray:
    R = np.zeros((kq, k))
    R[np.arange(kq), 1 + np.arange(kq)] = 1      # every named x and control, not the intercept or fixed effects
    return R


@pytest.mark.parametrize(("se", "fe"), [("classical", None), ("classical", sp.TOP_KEY), ("hc1", None),
                                        ("hc1", sp.TOP_KEY), ("cl_" + sp.TOP_KEY, None)])
def test_wald_ols_matches_statsmodels_f_test(ctx, se, fe):
    """OLS: Anora reports F = W / q on (q, n - k) df, or (q, G - 1) clustered, with W the Wald chi-square under the
    test's own covariance (classical; HC1; CR1, G/(G-1)(n-1)/(n-k)); statsmodels' f_test after fit(use_t=True) with
    that covariance is the same F on the same df. Clustered here there are 3 provinces, so G - 1 = 2 = q."""
    import statsmodels.api as sm
    s = sp.spec(se=se, fe=fe)
    w = run_spec(ctx, s, s["unit"], False)["wald"]
    cj, X, y = _design(ctx, s)
    kw = ({"cov_type": "HC1"} if se == "hc1" else
          {"cov_type": "cluster", "cov_kwds": {"groups": np.asarray(cj["cl"])}} if se.startswith("cl_") else {})
    kq = len(s["x"]) + len(s["c"])
    ft = sm.OLS(y, X).fit(use_t=True, **kw).f_test(_R(kq, X.shape[1]))
    assert w["kind"] == "F" and (w["df1"], w["df2"]) == (kq, int(ft.df_denom)) == (ft.df_num, ft.df_denom)
    assert w["stat"] == pytest.approx(float(ft.fvalue), rel=REL, abs=0)
    assert w["p"] == pytest.approx(float(ft.pvalue), rel=REL, abs=0)


@pytest.mark.parametrize("exposure", [None, "population"])
@pytest.mark.parametrize("se", ["robust", "cl_" + sp.TOP_KEY])
def test_wald_poisson_matches_statsmodels_wald_test(ctx, se, exposure):
    """Poisson: Anora reports W itself on chi-square(q), under HC0 * n/(n-1) (Stata's vce(robust)) or the cluster
    sandwich * G/(G-1) (Stata's vce(cluster)); statsmodels' GLM HC0, or its cluster covariance without its own
    correction, scaled by those factors, through wald_test(use_f=False) gives the same."""
    import statsmodels.api as sm
    s = _pois(se, exposure)
    w = run_spec(ctx, s, s["unit"], False)["wald"]
    cj, X, y = _design(ctx, s)
    n, off = len(y), None if cj["off"] is None else np.asarray(cj["off"])
    m = sm.GLM(y, X, family=sm.families.Poisson(), offset=off)
    if se == "robust":
        f = m.fit(cov_type="HC0")
        V = f.cov_params() * n / (n - 1)
    else:
        g = np.asarray(cj["cl"])
        f = m.fit(cov_type="cluster", cov_kwds={"groups": g, "use_correction": False})
        G = len(set(g.tolist()))
        V = f.cov_params() * G / (G - 1)
    kq = len(s["x"]) + len(s["c"])
    wt = f.wald_test(_R(kq, X.shape[1]), cov_p=V, use_f=False, scalar=True)
    assert w["kind"] == "chi2" and w["df1"] == kq == int(wt.df_denom)
    assert w["stat"] == pytest.approx(float(wt.statistic), rel=REL, abs=0)
    assert w["p"] == pytest.approx(float(wt.pvalue), rel=REL, abs=0)


# ---- (d) Benjamini-Hochberg: statsmodels' multipletests(method="fdr_bh") ------------------------------------------

def test_bh_matches_statsmodels():
    """Across the distinct hypotheses at their first run's headline p (ties among them, a repeat counted once, an
    error and a control left out), each adjusted p is statsmodels' fdr_bh."""
    from statsmodels.stats.multitest import multipletests
    rng = np.random.default_rng(11)
    ps = np.r_[rng.uniform(0, 0.08, 14), rng.uniform(0, 1, 10), [0.01, 0.01, 0.2]]
    log = []
    for j, p in enumerate(ps):
        s = sp.spec(x=[{"key": f"v{j}", "tf": "none", "sign": "+"}])
        log.append({"unit": s["unit"], "spec": s, "terms": [
            {"key": None, "role": "const", "pH": 0.5}, {"key": f"v{j}", "tf": "none", "role": "x", "pH": float(p)},
            {"key": "lights", "tf": "none", "role": "c", "pH": 0.001}]})
    log.append({**log[3], "terms": [{**t, "pH": 0.9} for t in log[3]["terms"]]})     # a repeat: its first p counts
    log.append({**log[4], "error": "collinear"})
    got = bh(log)
    want = multipletests(ps, method="fdr_bh")[1]
    assert got["m"] == len(ps)
    keys = [hyp_key(e, e["terms"][1]) for e in log[:len(ps)]]
    assert [got["adjusted"][k] for k in keys] == pytest.approx(want.tolist(), rel=1e-12, abs=0)


# ---- (e) the rank correlations: scipy's spearmanr and pearsonr -----------------------------------------------------

def test_spearman_matches_scipy():
    """spearman() and the logged corr's rho and r, ties included, are scipy's spearmanr and pearsonr."""
    from scipy.stats import pearsonr, spearmanr
    rng = np.random.default_rng(5)
    y = rng.normal(size=80)
    xs = [y + rng.normal(size=80), np.round(rng.normal(size=80) - y, 0), rng.integers(0, 4, 80).astype(float)]
    yt = np.round(y, 1)                                  # ties in the outcome too
    for yy in (y, yt):
        out = corr_perm(yy.tolist(), [x.tolist() for x in xs], 99, 3)
        for x, o in zip(xs, out, strict=True):
            rho = float(spearmanr(x, yy).statistic)
            assert spearman(x.tolist(), yy.tolist()) == pytest.approx(rho, rel=1e-12, abs=1e-15)
            assert o["rho"] == pytest.approx(rho, rel=1e-12, abs=1e-15)
            assert o["r"] == pytest.approx(float(pearsonr(x, yy).statistic), rel=1e-12, abs=1e-15)


# ---- fragility: statsmodels' leverage, Cook's distance and refits -------------------------------------------------

@pytest.mark.parametrize("se", ["classical", "hc1", "robust"])
def test_fragility_matches_statsmodels(ctx, se):
    """The largest leverage and Cook's distance are statsmodels' OLSInfluence's (Poisson, "robust" here: GLM's
    influence, the weighted hat matrix and the one-step Cook's distance on Pearson residuals); the refits without the
    most influential unit, without each province and without the province with the largest share are statsmodels'
    OLS (Poisson GLM, offset kept) on those rows, with the test's standard errors (classical, HC1; Poisson HC0 *
    n/(n-1)) and their df (n - k; Poisson the normal)."""
    import statsmodels.api as sm
    from scipy.stats import norm
    pois = se == "robust"
    s = _pois(se, "population") if pois else sp.spec(se=se)
    fr = run_spec(ctx, s, s["unit"], True)["frag"]
    cj, X, y = _design(ctx, s)
    off = np.asarray(cj["off"]) if pois else None
    fit = (lambda keep, **kw: sm.GLM(y[keep], X[keep], family=sm.families.Poisson(), offset=off[keep]).fit(**kw)
           if pois else sm.OLS(y[keep], X[keep]).fit(use_t=True, **kw))
    every = np.ones(len(y), dtype=bool)
    inf = fit(every).get_influence()
    h, D = inf.hat_matrix_diag, inf.cooks_distance[0]
    t = ctx.tables[s["unit"]]
    names = [t.names[int(i)] for i in cj["idx"]]
    assert fr["lev"]["h"] == pytest.approx(float(h.max()), rel=REL, abs=0)
    assert fr["top"]["D"] == pytest.approx(float(D.max()), rel=REL, abs=0)
    assert (fr["lev"]["name"], fr["top"]["name"]) == (names[int(h.argmax())], names[int(D.argmax())])

    def same(got, keep):
        n = int(keep.sum())
        if pois:
            r = fit(keep, cov_type="HC0")
            p = 2 * norm.sf(np.abs(r.params / np.sqrt(np.diag(r.cov_params()) * n / (n - 1))))
        else:
            r = fit(keep, **({"cov_type": "HC1"} if se == "hc1" else {}))
            p = r.pvalues
        assert got["n"] == n
        assert got["b"] == pytest.approx(r.params.tolist(), rel=1e-8, abs=0)
        assert got["p"] == pytest.approx(list(p), rel=1e-7, abs=0)
    same(fr["top"]["fit"], np.arange(len(y)) != int(D.argmax()))
    prov = np.asarray(ctx.group_of(sp.TOP_KEY, s["unit"]), dtype=object)[np.asarray(cj["idx"], dtype=int)]
    assert [row["id"] for row in fr["lopo"]] == sorted(set(prov.tolist()))
    for row in fr["lopo"]:
        same(row["fit"], prov != row["id"])
    same(fr["drop"]["fit"], prov != fr["drop"]["id"])
