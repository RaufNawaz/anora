"""The residuals and space: the per-unit residuals, the LM tests and spatial lag/error/SAC/Durbin refits, the
correlogram, the residuals' local Moran (LISA) and geographically weighted regression.
"""
from __future__ import annotations

import json
import math

import numpy as np

from anora.analysis.log import _decode, units_path, write_units
from anora.analysis.more.common import _data, _design, _refit, _terms
from anora.spatial.lag import (
    common_factor,
    gm_error,
    gm_error_het,
    gm_lag,
    gm_sac,
    resid_moran,
    total_split,
)
from anora.spatial.lmtests import _lag, _row_std, lm_durbin, lm_tests
from anora.spatial.ml import ML_MAX, hausman, ml_error, ml_lag, ml_sac
from anora.spatial.moran import neighbours
from anora.spatial.moran_exact import moran_exact
from anora.stats.context import Context
from anora.stats.gwr import gwr
from anora.stats.mle import resid


def units_of(project_dir, ctx: Context, e: dict) -> dict:
    """A test's per-unit values {id, unit, ids, y, fitted, resid} from analyses/units/<id>.json, or
    refitted and saved when the test was logged before that file existed (the caller has checked
    that the data did not change since)."""
    p = units_path(project_dir, e["id"])
    if p.is_file():
        return _decode(json.loads(p.read_text(encoding="utf-8")))
    s = e["spec"]
    d, _, F, _, _ = _refit(ctx, s)
    return write_units(project_dir, e["id"], ctx, s["unit"],
                       {"idx": d["idx"], "y": d["y"], "fitted": F["fitted"], "resid": F["resid"]})


ALT_WEIGHTS = ({"weights": "contig"}, {"weights": "knn", "k": 4}, {"weights": "knn", "k": 6}, {"weights": "knn", "k": 8})


def lm_of(ctx: Context, e: dict) -> dict:
    """The Lagrange multiplier tests for a spatial lag or error process (anora.spatial.lmtests) of an OLS test,
    refitted on its own units and weights; at a polygon level also under each of ALT_WEIGHTS ("others"), since
    which process the tests favour can move with the neighbours chosen. Also Moran's I of the residuals with its
    exact p (anora.spatial.moran_exact; spdep's lm.morantest.exact) up to ML_MAX units, else None, or {error}; and
    "durbin", Koley and Bera's tests for the neighbours' averages of the test's variables (lm_durbin; the columns
    SLX and the Spatial Durbin model lag, never the fixed-effect dummies), or {error}.
    ValueError for a Poisson test or one that cannot be refitted."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the LM tests for spatial dependence are for OLS; this test is Poisson")
    d = _data(ctx, s)
    nbw = neighbours(ctx, s, s["unit"], d["idx"])
    X = _design(d)
    others = []
    if s["unit"] != "hex":                  # H3 cells only take ring-1 neighbours, so there is nothing to vary
        for alt in ALT_WEIGHTS:
            o = neighbours(ctx, {**s, **alt}, s["unit"], d["idx"])
            if o["w"] != nbw["w"] and all(x["w"] != o["w"] for x in others):     # knn k clipped to n - 1 repeats
                try:
                    others.append({"w": o["w"], "isolates": sum(1 for a in o["nb"] if not a),
                                   "tests": lm_tests(d["y"], X, o["nb"])})
                except ValueError:
                    pass                    # undefined under those neighbours: left out
    y = np.asarray(d["y"], dtype=np.float64)
    tests = lm_tests(y, X, nbw["nb"])
    nt = len(s["x"]) + len(s["c"])
    try:
        durbin = lm_durbin(y, X, X[:, 1:1 + nt], nbw["nb"], tests)
    except ValueError as err:
        durbin = {"error": str(err)}
    exact = None
    if d["n"] <= ML_MAX:
        try:
            exact = moran_exact(resid(X, y), X, nbw["nb"])
        except ValueError as err:
            exact = {"error": str(err)}
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "k": d["k"], "w": nbw["w"],
            "isolates": sum(1 for a in nbw["nb"] if not a), "tests": tests, "others": others,
            "moran_exact": exact, "durbin": durbin}


SPLIT_KEYS = ("total", "se_total", "direct", "se_direct", "indirect", "se_indirect")   # anora.spatial.lag.total_split


def lag_of(ctx: Context, e: dict, method: str = "gm") -> dict:
    """An OLS test refitted as a spatial lag model, y = rho W y + X b + e, by S2SLS (anora.spatial.lag; spreg's
    GM_Lag) on its own units, neighbours, variables and fixed effects: each term's OLS coefficient (the test's own
    standard error) beside the lag model's, and b / (1 - rho), the change with neighbours' feedback counted; and
    the spatial error model (spreg's GM_Error: lambda, b with homoskedastic standard errors), or why it failed; and
    SLX, the test with its variables' neighbour averages W X added (OLS, the test's own standard errors).
    Classical tests get homoskedastic lag standard errors, the rest White's (HC0; clustering is not carried over),
    and the error model as spreg's GM_Error_Het (heteroskedasticity-robust, with a standard error for lambda).
    method "ml" fits the lag and error models by maximum likelihood instead (anora.spatial.ml; spreg's ML_Lag and
    ML_Error, GeoDa's), homoskedastic, with each model's log likelihood and AIC beside OLS's. moran: Moran's I of
    each model's residuals (the error model's after filtering by lambda) with a permutation p (anora.spatial.lag),
    whether the spatial dependence is left in them; for GM, ak and p_ak: Anselin and Kelejian's test of the lag
    model's residuals (spreg's ak_test), which allows for Wy being instrumented, and hac: the lag model's
    Kelejian-Prucha HAC standard errors at each of the test's Conley cutoffs (spreg's robust="hac", Bartlett). sdm: the Spatial Durbin model, the
    lag model with the test's variables' W x added (spreg's GM_Lag or ML_Lag with slx_lags=1 when there are no
    fixed effects; with them its instruments include the dummies' lags, which spreg's slx_vars leaves out): rho,
    each term's b and theta, and its total, or why it failed, with the common factor test that theta = -rho b
    (spreg's cfh_test; None with fixed effects, where the error model would also need the dummies' lags). total:
    the average of (I - rho W)^-1 (b 1 + theta W 1) (anora.spatial.lag.total_split), b / (1 - rho) without
    isolates. direct and indirect: the total split into the unit's own and through its neighbours (LeSage and
    Pace 2009, from tr((I - rho W)^-1); spreg's "full"; None over ML_MAX units), the Durbin's with theta's share; each with a delta-method standard error in
    se_total, se_direct, se_indirect (anora.spatial.lag.total_split; Stata's formula after spregress,
    on these fits' estimates: with an isolate Stata's GS2SLS also instruments with W 1, spreg's and these do not).
    sdem: the Spatial Durbin error model, the error model with the same W x added (spatialreg's errorsarlm with
    Durbin = TRUE, spreg's GM_Error or ML_Error with slx_lags=1): lambda, b and theta, no feedback, so b is the own
    unit's association and theta the neighbours'.
    sac: the SAC model, lag and error together, as spatialreg's sacsarlm by ML, or spreg's GM_Combo by GMM (lambda
    then without a standard error, and no log likelihood; GM_Combo_Het for a robust test, lambda with one): rho, lambda, b with the lag model's total, direct and
    indirect. spatial_error.hausman (ML only): Pace and LeSage's spatial Hausman test that OLS and the error model estimate the
    same b, as spatialreg's Hausman.test. lag_error: why the lag model could not be fitted, its fields then None, the other models fitted all the same.
    Not logged. ValueError for a Poisson test, no unit with a neighbour, a bad method, or ML over ML_MAX units."""
    s = e["spec"]
    if method not in ("gm", "ml"):
        raise ValueError("method: gm or ml")
    if s["model"] != "ols":
        raise ValueError("the spatial lag model is a refit of an OLS test; this test is Poisson")
    d, _, _, b, V = _refit(ctx, s)
    nbw = neighbours(ctx, s, s["unit"], d["idx"])
    X = _design(d)
    ml = method == "ml"
    robust = s.get("se") != "classical" and not ml     # the ML fits here are homoskedastic only
    cuts = ctx.cuts_for(s["unit"])
    cent = ctx.geometry[s["unit"]].centroids
    if not any(nbw["nb"]):
        raise ValueError("no unit in the sample has a neighbour, so there is no spatial process")
    if ml and d["n"] > ML_MAX:
        raise ValueError(f"{d['n']:,} units: maximum likelihood here is for at most {ML_MAX:,}")
    lag_error = None
    try:                                               # the lag model can fail (W y not identified) while the rest fit
        r = ml_lag(d["y"], X, nbw["nb"]) if ml else gm_lag(d["y"], X, nbw["nb"], robust=robust,
                                                           coords=[cent[int(f)] for f in d["idx"]], cuts=cuts)
    except ValueError as x:
        r, lag_error = None, str(x)
    k = X.shape[1]
    rho = None if r is None else r["rho"]
    Wr = _row_std(nbw["nb"], d["n"])
    yv = np.asarray(d["y"], dtype=np.float64)[:d["n"]]
    moran = {"ols": resid_moran(yv - X @ np.asarray(b, dtype=np.float64)[:k], nbw["nb"])}
    terms = _terms(s)
    rows = [{**t, "b_ols": float(b[j]), "se_ols": float(np.sqrt(max(V[j, j], 0.0))), "b": None, "se": None, "p": None,
             **dict.fromkeys(SPLIT_KEYS)} for j, t in enumerate(terms, start=1)]
    nt = len(terms)
    if r is not None:
        Vl = np.asarray(r["V"])
        moran["lag"] = resid_moran(yv - rho * _lag(Wr, yv) - X @ np.asarray(r["b"]), nbw["nb"])
        ix = [*range(1, nt + 1), k]                     # the terms' b, then rho
        imp = total_split(nbw["nb"], rho, r["b"][1:nt + 1], Vl[np.ix_(ix, ix)]) or [dict.fromkeys(SPLIT_KEYS)] * nt
        for j, row in enumerate(rows, start=1):
            row.update(b=r["b"][j], se=float(np.sqrt(max(Vl[j, j], 0.0))), p=r["p"][j], **imp[j - 1])
    try:
        er = (ml_error(d["y"], X, nbw["nb"]) if ml else gm_error_het(d["y"], X, nbw["nb"]) if robust
              else gm_error(d["y"], X, nbw["nb"]))
        Ve = np.asarray(er["V"])
        for j, row in enumerate(rows, start=1):
            row.update(b_err=er["b"][j], se_err=float(np.sqrt(max(Ve[j, j], 0.0))), p_err=er["p"][j])
        # |lambda| >= 0.99: at the edge of the stationary range, so the fit is flagged
        err = {"lam": er["lam"], "at_bound": er.get("at_bound", abs(er["lam"]) >= 0.99)}
        u = yv - X @ np.asarray(er["b"])
        moran["error"] = resid_moran(u - er["lam"] * _lag(Wr, u), nbw["nb"])
        if ml or robust:
            err.update(se_lam=float(np.sqrt(max(Ve[k, k], 0.0))), p_lam=er["p"][k])
        if ml:
            err.update(ll=er["ll"], aic=-2 * er["ll"] + 2 * (k + 1), hausman=hausman(yv, X, nbw["nb"], er))
    except ValueError as x:
        err = {"error": str(x)}
    from scipy.stats import t as t_dist

    def wx(dd):                                        # the neighbours' averages of the test's variables
        Wr = _row_std(nbw["nb"], dd["n"])
        return [_lag(Wr, np.asarray(dd["X"][j], dtype=np.float64)[:dd["n"]]) for j in range(1, 1 + len(terms))]
    try:
        ds, _, Fs, bs, Vs = _refit(ctx, s, wx)
        Xs = np.column_stack([np.asarray(c, dtype=np.float64)[:ds["n"]] for c in [*ds["X"], *wx(ds)]])
        moran["slx"] = resid_moran(yv - Xs @ np.asarray(bs, dtype=np.float64), nbw["nb"])
        nt, ks = len(terms), len(bs)
        for j, row in enumerate(rows, start=1):
            jw = ks - nt + j - 1                       # W x_j's column: after the fixed effects
            sw = float(np.sqrt(max(Vs[jw, jw], 0.0)))
            row.update(b_slx=float(bs[j]), se_slx=float(np.sqrt(max(Vs[j, j], 0.0))), theta=float(bs[jw]), se_theta=sw,
                       p_theta=float(2 * t_dist.sf(abs(bs[jw] / sw), Fs["dfP"])) if sw > 0 else None)
        slx = {"df": Fs["dfP"]}
    except ValueError as x:
        slx = {"error": str(x)}
    try:                                               # Spatial Durbin: the lag model on [X, W x]
        Xd = np.column_stack([X, *wx(d)])
        rd = ml_lag(yv, Xd, nbw["nb"]) if ml else gm_lag(yv, Xd, nbw["nb"], robust=robust)
        Vd, kd = np.asarray(rd["V"]), Xd.shape[1]
        # Xd = [X (k columns), W x_1..W x_nt]: theta_j is column k + j - 1, and rho follows at kd
        sdm = {"rho": rd["rho"], "se_rho": float(np.sqrt(max(Vd[kd, kd], 0.0))), "p_rho": rd["p"][kd], "terms": [
            {"b": rd["b"][j], "se": float(np.sqrt(max(Vd[j, j], 0.0))), "p": rd["p"][j],
             "theta": rd["b"][k + j - 1], "se_theta": float(np.sqrt(max(Vd[k + j - 1, k + j - 1], 0.0))),
             "p_theta": rd["p"][k + j - 1], **dict.fromkeys(SPLIT_KEYS)}
            for j in range(1, nt + 1)]}
        ix = [*range(1, nt + 1), *range(k, k + nt), kd]   # b, theta, rho (also the common factor test's)
        for t, m in zip(sdm["terms"], total_split(nbw["nb"], rd["rho"], rd["b"][1:nt + 1], Vd[np.ix_(ix, ix)],
                                              theta=rd["b"][k:k + nt]) or [dict.fromkeys(SPLIT_KEYS)] * nt, strict=True):
            t.update(m)
        if k == 1 + nt:                                # no fixed effects: the common factor test is the error model's
            cf, p_cf = common_factor(rd["b"][1:nt + 1], rd["b"][k:k + nt], rd["rho"], Vd[np.ix_(ix, ix)])
            sdm.update(comfac=cf, p_comfac=p_cf)
        else:
            sdm.update(comfac=None, p_comfac=None)
        if ml:
            sdm.update(ll=rd["ll"], aic=-2 * rd["ll"] + 2 * (kd + 1))
        moran["sdm"] = resid_moran(yv - rd["rho"] * _lag(Wr, yv) - Xd @ np.asarray(rd["b"]), nbw["nb"])
    except ValueError as x:
        sdm = {"error": str(x)}
    try:                                               # Spatial Durbin error: the error model on [X, W x]
        Xd = np.column_stack([X, *wx(d)])
        ed = (ml_error(yv, Xd, nbw["nb"]) if ml else gm_error_het(yv, Xd, nbw["nb"]) if robust
              else gm_error(yv, Xd, nbw["nb"]))
        Vd, kd = np.asarray(ed["V"]), Xd.shape[1]
        se = lambda j: float(np.sqrt(max(Vd[j, j], 0.0)))
        sdem = {"lam": ed["lam"], "at_bound": ed.get("at_bound", abs(ed["lam"]) >= 0.99),
                "se_lam": se(kd) if ml or robust else None, "p_lam": ed["p"][kd] if ml or robust else None,
                "terms": [{"b": ed["b"][j], "se": se(j), "p": ed["p"][j], "theta": ed["b"][k + j - 1],
                           "se_theta": se(k + j - 1), "p_theta": ed["p"][k + j - 1]} for j in range(1, nt + 1)]}
        if ml:
            sdem.update(ll=ed["ll"], aic=-2 * ed["ll"] + 2 * (kd + 1))
        u = yv - Xd @ np.asarray(ed["b"])
        moran["sdem"] = resid_moran(u - ed["lam"] * _lag(Wr, u), nbw["nb"])
    except ValueError as x:
        sdem = {"error": str(x)}
    try:                                               # SAC: lag and error together (sacsarlm by ML, GM_Combo by GMM)
        rs = ml_sac(yv, X, nbw["nb"]) if ml else gm_sac(yv, X, nbw["nb"], robust=robust)
        Vs_ = np.asarray(rs["V"])
        sac = {"method": method, "rho": rs["rho"], "se_rho": float(np.sqrt(max(Vs_[k, k], 0.0))), "p_rho": rs["p"][k],
               "lam": rs["lam"], "se_lam": None, "p_lam": None, "ll": None, "aic": None, "terms": [],
               "at_bound": rs.get("at_bound", max(abs(rs["rho"]), abs(rs["lam"])) >= 0.99)}
        if ml or robust:                               # ML's information matrix and GM_Combo_Het's covariance cover lambda
            sac.update(se_lam=float(np.sqrt(max(Vs_[k + 1, k + 1], 0.0))), p_lam=rs["p"][k + 1])
        if ml:
            sac.update(ll=rs["ll"], aic=-2 * rs["ll"] + 2 * (k + 2))
        ix = [*range(1, nt + 1), k]                     # the terms' b, then rho
        imp = total_split(nbw["nb"], rs["rho"], rs["b"][1:nt + 1], Vs_[np.ix_(ix, ix)]) or [dict.fromkeys(SPLIT_KEYS)] * nt
        for j in range(1, nt + 1):
            sac["terms"].append({"b": rs["b"][j], "se": float(np.sqrt(max(Vs_[j, j], 0.0))), "p": rs["p"][j], **imp[j - 1]})
        u = yv - rs["rho"] * _lag(Wr, yv) - X @ np.asarray(rs["b"])
        moran["sac"] = resid_moran(u - rs["lam"] * _lag(Wr, u), nbw["nb"])
    except ValueError as x:
        sac = {"error": str(x)}
    fit = {}
    if ml:                                             # log likelihoods and AIC counting rho or lambda (spreg's ML_Error leaves lambda out)
        eo = resid(X, yv)
        n = d["n"]
        # OLS's Gaussian log likelihood at the ML variance e'e / n, so it compares with the ML fits'
        ll_ols = float(-n / 2 * (np.log(2 * np.pi) + np.log(float(eo @ eo) / n) + 1))
        fit = {"ll_ols": ll_ols, "aic_ols": -2 * ll_ols + 2 * k, "ll": None if r is None else r["ll"],
               "aic": None if r is None else -2 * r["ll"] + 2 * (k + 1)}
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "fe": bool(d.get("nFe")), "w": nbw["w"], "method": method,
            "isolates": sum(1 for a in nbw["nb"] if not a), "robust": robust, "clustered": d["cl"] is not None,
            "rho": rho, "se_rho": None if r is None else float(np.sqrt(max(Vl[k, k], 0.0))),
            "p_rho": None if r is None else r["p"][k], "lag_error": lag_error, "terms": rows,
            "spatial_error": err, "slx": slx, "sdm": sdm, "sdem": sdem, "sac": sac, "moran": moran, **fit,
            # the AK test and the HAC errors exist only for the GM lag fit
            **({} if ml or r is None else {"ak": r["ak"], "p_ak": r["p_ak"], "hac": [
                {"cut": c, "se": None if V is None else [float(np.sqrt(V[j][j])) for j in range(1, len(terms) + 1)],
                 "se_rho": None if V is None else float(np.sqrt(V[k][k]))} for c, V in zip(cuts, r["V_hac"], strict=True)]})}


def correlogram_of(ctx: Context, e: dict, perms: int = 999, seed: int = 1) -> dict:
    """Moran's I of a test's residuals (OLS; Pearson residuals for Poisson) in each distance band up to each of its
    own Conley cutoffs (anora.analysis.explore.band_moran), refitted on its own units: how far the dependence the
    Conley standard errors allow for reaches. ValueError when it cannot be refitted or would take minutes."""
    from anora.analysis.explore import ExploreError, band_moran
    s = e["spec"]
    if not isinstance(perms, int) or not 99 <= perms <= 9999:
        raise ValueError("perms: a whole number from 99 to 9999")
    d, resid = _residuals(ctx, s)
    cuts = list(e.get("cuts") or ctx.cuts_for(s["unit"]))
    try:
        rows = band_moran(ctx, s["unit"], [int(i) for i in d["idx"]], resid.tolist(), cuts, perms, seed)
    except ExploreError as err:
        raise ValueError(str(err)) from None
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "model": s["model"], "perms": perms, "seed": seed,
            "rows": rows}


def _residuals(ctx: Context, s: dict):
    """(cj_data, residuals) of a test refitted on its own units: OLS's, or Poisson's Pearson residuals."""
    d, pois, F, _, _ = _refit(ctx, s)
    X = _design(d)
    y = np.asarray(d["y"], dtype=np.float64)
    off = np.asarray(d["off"], dtype=np.float64) if pois and d["off"] is not None else 0.0
    fit = X @ np.asarray(F["beta"], dtype=np.float64) + off
    return d, (y - np.exp(fit)) / np.sqrt(np.exp(fit)) if pois else y - fit


def residual_lisa_of(ctx: Context, e: dict, perms: int = 999, seed: int = 1) -> dict:
    """Local Moran's I of a test's residuals (OLS; Pearson residuals for Poisson) under its own neighbours: where
    the fit runs high or low in clusters (anora.spatial.lisa.local_moran, BH-adjusted pseudo p <= 0.05). The
    permutations treat the residuals as data, ignoring that they come from a fit. ValueError when it cannot be
    refitted or would take minutes."""
    from anora.analysis.explore import LISA_NOTE, MAX_DRAWS
    from anora.spatial.lisa import local_moran
    s = e["spec"]
    if not isinstance(perms, int) or not 99 <= perms <= 9999:
        raise ValueError("perms: a whole number from 99 to 9999")
    d, resid = _residuals(ctx, s)
    if perms * d["n"] > MAX_DRAWS:
        raise ValueError(f"{perms:,} permutations of {d['n']:,} units would take minutes")
    nbw = neighbours(ctx, s, s["unit"], d["idx"])
    r = local_moran(resid.tolist(), nbw["nb"], perms, seed, 0.05, "fdr")
    t = ctx.tables[s["unit"]]
    num = (lambda v: float(v) if math.isfinite(v) else None)
    rows = [{"id": t.ids[int(f)], "name": t.names[int(f)], "value": float(resid[j]), "lag": num(r["lag"][j]),
             "I": num(r["I"][j]), "p": num(r["p"][j]), "p_adj": num(r["p_adj"][j]), "quadrant": r["quadrant"][j],
             "cluster": r["cluster"][j]} for j, f in enumerate(d["idx"])]
    counts = {c: sum(1 for x in rows if x["cluster"] == c) for c in ("HH", "LL", "HL", "LH", "ns", "isolate")}
    s0 = sum(1 for x in rows if x["I"] is not None)    # global I as the mean of the defined local I's (row-standardised W)
    return {"id": e["id"], "unit": s["unit"], "units": ctx.unitn.get(s["unit"], s["unit"]), "key": "residual",
            "tf": "none", "label": "Residual", "stat": "moran", "n": d["n"], "missing": 0, "w": nbw["w"],
            "alpha": 0.05, "adjust": "fdr", "perms": perms, "seed": seed, "model": s["model"],
            "global_I": float(np.nansum(r["I"])) / s0 if s0 else None, "counts": counts, "rows": rows,
            "note": LISA_NOTE}


def gwr_of(ctx: Context, e: dict) -> dict:
    """An OLS test refitted as a geographically weighted regression (anora.stats.gwr; PySAL's mgwr, adaptive bisquare,
    bandwidth by AICc) on its own units, the intercept, explanatory variables and controls local, its fixed effects
    left out: how each coefficient varies over the map, beside the global OLS fit's AICc. ValueError for a Poisson
    test, too few or too many units, or one that cannot be refitted."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("geographically weighted regression is of an OLS test; this test is Poisson")
    d = _data(ctx, s)
    terms = [{"key": "_cons", "tf": "none", "role": "const"}] + [
        {"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    # the constant and terms only: the local intercepts stand in for the FE dummies
    X = _design(d, len(terms))
    y = np.asarray(d["y"], dtype=np.float64)
    cen = ctx.geometry[s["unit"]].centroids
    idx = [int(i) for i in d["idx"]]
    r = gwr(y, X, [cen[i][0] for i in idx], [cen[i][1] for i in idx])
    n, k = X.shape
    e_ols = resid(X, y)
    llf = -n / 2 * (1 + math.log(2 * math.pi) + math.log(float(e_ols @ e_ols) / n))   # for the OLS AICc, mgwr's form
    B = np.asarray(r["beta"])
    t = ctx.tables[s["unit"]]
    return {"id": e["id"], "unit": s["unit"], "n": n, "fe": bool(d.get("nFe")), "bw": r["bw"], "aicc": r["aicc"],
            "aicc_ols": -2 * llf + 2 * n * (k + 1) / (n - k - 2), "tr_s": r["tr_s"], "r2": r["r2"],
            "terms": [{**tm, "q": np.quantile(B[:, j], [0, 0.25, 0.5, 0.75, 1]).tolist()} for j, tm in enumerate(terms)],
            "rows": [{"id": t.ids[i], "name": t.names[i], "b": r["beta"][j], "se": r["se"][j]} for j, i in enumerate(idx)]}


def std_resid(resid: list) -> list:
    """Each residual over their standard deviation, as the viewer's residual map colours them."""
    n = len(resid)
    m = sum(resid) / n if n else 0.0
    s = math.sqrt(sum((r - m) ** 2 for r in resid) / (n - 1)) if n > 1 else 0.0
    s = s or 1.0
    return [r / s for r in resid]
