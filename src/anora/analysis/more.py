"""The rest of the viewer's "Test a conjecture" (tests/parity/pakistan/source/viewer_index.html), for
any project; anora.server.analysis_more serves it.

    units_of(project_dir, ctx, e)        per-unit y, fitted, residual of a test (residMap 5933, rvf 5895)
    every_unit(project_dir, ctx, e)      the same test at every unit, each logged as a re-run (maup 5967)
    curve(ctx, e, dims, xi)              the specification curve (curveUI 6109, curveShow 6205); not logged
    curve_csv(c)                         its CSV (6299)
    log_csv / log_md / log_json(...)     the log exported (logCSV 6717, logMD 6725, logJSON 6750)
    rerun(project_dir, ctx, obj)         a spec, a list of specs or an export run and logged again (6766)
    unit_csv(ctx, u)                     every value at one unit, with its ids and centroid (unitCSV 6800)
"""
# How one on-demand check (the *_of(ctx, e, ...) functions below, e.g. huber_of) is wired end to end; a new one
# needs every step, or it is missing from a surface or leaks blinded data:
#   1. here: name_of(ctx, e, ...) -> dict, refitting test e from its spec; ValueError for anything it refuses
#   2. server/analysis_more.py: GET /api/analyses/{id}/<name> -> refit(id_, e, ctx, more.name_of, ...) (409 on ValueError;
#      refit applies withhold_p, the p rule for checks; a check whose p is a rank, not read from t, F or chi2, goes in RANK_P)
#   3. server/plan_routes.py: <name> in the per-test route list, so a sealed plan's blinded variables stay unseen
#   4. api.py: Project.<name>(id_) -> self._check(id_, "name_of", ...) (blinding and data checks, Refused on ValueError)
#   5. cli.py: CHECKS["<name>"], the help line `anora check` lists
#   6. web/src/api.ts: api.<name>(id) and its response type
#   7. web/src/ResultExtras.tsx: the Part that fetches and draws it on a result card
#   8. docs/API.md: the `.<name>(id)` row
# The design X from cj_data (via _data / _refit) is a list of columns [const, x terms, c terms, FE dummies], so the
# j-th explanatory variable is column 1 + j, the terms are 1..nt, and columns from extra(d) come after the dummies.
from __future__ import annotations

import json
import math
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from anora import __version__
from anora.analysis.flags import fn
from anora.analysis.log import _decode, _plain, run_and_log, units_path, write_units
from anora.codegen.jsnum import js_str, to_fixed
from anora.spatial.lag import (
    common_factor,
    gm_error,
    gm_error_het,
    gm_error_regimes,
    gm_lag,
    gm_lag_regimes,
    gm_sac,
    resid_moran,
    total_split,
)
from anora.spatial.lmtests import _lag, _row_std, lm_durbin, lm_tests
from anora.spatial.ml import ML_MAX, hausman, ml_error, ml_lag, ml_sac
from anora.spatial.moran import neighbours
from anora.spatial.moran_exact import moran_exact
from anora.stats.classify import fit_stats
from anora.stats.context import Context
from anora.stats.cr2 import cr2
from anora.stats.curve import SC_MAX, curve_specs, quick_fit
from anora.stats.design import cj_data, cluster_of, term_name
from anora.stats.diagnostics import diagnostics, dispersion
from anora.stats.dominance import lmg
from anora.stats.gamma import fit_gamma
from anora.stats.gwr import gwr
from anora.stats.huber import fit_huber
from anora.stats.hurdle import fit_truncated_poisson
from anora.stats.iv import fit_2sls
from anora.stats.jackknife import jackknife, jackknife_poisson
from anora.stats.logit import fit_cloglog, fit_logit, fit_probit
from anora.stats.models import fit_ols, fit_poisson
from anora.stats.negbin import fit_nb2
from anora.stats.ordered import brant, fit_ordered
from anora.stats.oster import oster
from anora.stats.permtest import PERM_B, freedman_lane
from anora.stats.quantreg import rq
from anora.stats.regimes import chow
from anora.stats.run import bh, head_p, hyp_key, valid_spec
from anora.stats.sensitivity import bound, robustness
from anora.stats.spline import knots_for, rcs_terms
from anora.stats.tobit import fit_tobit
from anora.stats.wildboot import wild_cluster_ci, wild_cluster_p
from anora.stats.zeroinfl import fit_zip

CURVES = Path("analyses") / "curves"     # <id>.json: the last curve drawn for a test
SIGNL = {"+": "positive", "-": "negative", "0": "no prediction"}
RERUN_MAX = 200

EVERY_UNIT_NOTE = (
    "Coefficient with its headline p (the largest of the robust, Conley and spatial-noise placebo p-values). Read "
    "this as scale sensitivity, not as a test of the modifiable areal unit problem, which would also need different "
    "zonings at one scale. Each unit has its own sample (the units left out differ, and a variable may reach only "
    "some units), and z-scores use that unit's own spread, so the coefficients estimate different quantities and "
    "need not agree even if nothing about places changed. Each re-run is logged as a further test.")
CURVE_NOTE = (
    "Re-estimates this test under every combination of the choices ticked and shows the coefficient each one "
    "gives, sorted, with the choices beneath it. It is not logged and adds no hypothesis to the multiple-testing "
    "count: it shows how much this result rests on choices, and it shows every one of them, so it cannot be used "
    "to pick the one that works. Coefficients are standardised so that units and transforms compare.")
CURVE_P_NOTE = (
    "p uses the test's own standard errors (robust, classical or clustered) where the unit allows them, otherwise "
    "robust; it does not allow for spatial correlation, so read the recorded test's Conley and placebo p beside it.")


# ---- the p rule for checks (decision 2, Rauf 26 December 2026) ---------------------------------------
# A check withholds its p-values when the fit it rests on, the logged test, has fewer than ctx.min_df residual
# degrees of freedom: n - k, or G - 1 when clustered (the clustered t's df, stats/models.py dfP). The rule is about
# the fit, so a chi-square of 1 df on a fit with 34 keeps its p. The headline's own rule (stats/run.py, n - k) is
# not changed, and nothing is logged: server/analysis_more.py applies withhold_p to every check's answer from refit,
# paper/checks.py to its table, and the page's "Show anyway" puts the values back from p_rule. A p that is a rank
# among permutations or sign patterns has no t, F or chi-square reference: it is shown, and p_rule says why.
# anora.api applies withhold_p to each Project check (`anora check` goes through it), with show_p=True as "Show
# anyway". The specification curve (a queued job, not refit): each specification is its own fit, whose p quick_fit
# withholds on its own n - k as the headline does; curve() withholds a clustered one's p below ctx.min_df on G - 1.
RANK_P = {"wildboot_of": "the bootstrap's sign patterns", "permutation_of": "permutations",
          "correlogram_of": "permutations", "residual_lisa_of": "permutations"}


def is_p_key(key: str) -> bool:
    """A key that holds a p-value in a check's answer: p, p_lr, mundlak_p, pK."""
    return key == "p" or key.startswith("p_") or key.endswith("_p") or re.match(r"p[A-Z]", key) is not None


def fit_df(e: dict) -> tuple[int, str] | None:
    """The residual df of logged test e and how they are counted; None when the entry does not say. Clustered, the
    fewer of G - 1 and n - k, so a check never shows a p the headline withholds on n - k."""
    got = []
    if e.get("n") is not None and e.get("k") is not None:
        got.append((int(e["n"]) - int(e["k"]), f"{int(e['n'])} units less {int(e['k'])} coefficients"))
    if e.get("G") is not None:
        got.append((int(e["G"]) - 1, f"{int(e['G'])} clusters, G \u2212 1"))
    return min(got, key=lambda x: x[0]) if got else None


def withhold_p(ctx: Context, out: dict, check: str, *fits: dict) -> dict:
    """`out`, the answer of check `check` (a *_of name) on the logged fits (one, or two for compare_of), with every
    p-value replaced by None when the fewest residual df among them is below ctx.min_df, and p_rule: {df, min_df,
    why, withheld, text, values: [[path, p], ...]} (the values withheld, for "Show anyway"). `out` itself is not
    changed, and is returned as it is when the fits have enough df or it holds no p."""
    got = [x for x in (fit_df(e) for e in fits) if x is not None]
    if not got or min(got)[0] >= ctx.min_df:
        return out
    df, how = min(got)
    base = f"the fit this check rests on has {df} residual degrees of freedom ({how}), fewer than {ctx.min_df}"
    values: list = []

    def walk(v, path, inside):
        """v with the numbers under a p key set to None, each recorded with its path."""
        if isinstance(v, dict):
            return {k: walk(x, [*path, k], inside or is_p_key(k)) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x, [*path, i], inside) for i, x in enumerate(v)]
        if inside and isinstance(v, (int, float)) and not isinstance(v, bool):
            values.append([path, v])
            return None
        return v

    rule = {"df": df, "min_df": ctx.min_df, "why": base}
    if check in RANK_P:
        return {**out, "p_rule": {**rule, "withheld": False, "values": [], "text": (
            f"Its p is shown although {base}: it is a rank among {RANK_P[check]}, not read from a t, F or "
            "\u03c7\u00b2 distribution.")}}
    new = walk(out, [], False)
    if not values:
        return out
    # The headline withholds its own p on n - k alone (stats/run.py); when only G - 1 is short it shows it, flagged.
    if any(e.get("n") is not None and e.get("k") is not None and int(e["n"]) - int(e["k"]) < ctx.min_df for e in fits):
        head = f", as the test's own p is withheld below {ctx.min_df}"
    else:
        head = ". The test's own p is shown, flagged as resting on few clusters: read it with care"
    return {**new, "p_rule": {**rule, "withheld": True, "values": values,
                              "text": f"p withheld: {base}{head}. The statistics are shown."}}


# ---- the residuals ---------------------------------------------------------------------------------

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
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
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
            exact = moran_exact(y - X @ np.linalg.lstsq(X, y, rcond=None)[0], X, nbw["nb"])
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
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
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
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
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
        eo = yv - X @ np.linalg.lstsq(X, yv, rcond=None)[0]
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
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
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


def dominance_of(ctx: Context, e: dict) -> dict:
    """Each explanatory variable's and control's Shapley share of an OLS test's R² (anora.stats.dominance; relaimpo's
    lmg), refitted on its own units, the intercept and any fixed effects always in. ValueError for a Poisson test,
    more than MAX_NAMED variables, or one that cannot be refitted."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the R² shares are for OLS; this test is Poisson")
    d = _data(ctx, s)
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    p = len(terms)
    # the terms (columns 1..p) share R²; the constant and FE dummies are the base every subset keeps
    r = lmg(d["y"], X[:, 1:p + 1], np.delete(X, np.s_[1:p + 1], axis=1))
    y = np.asarray(d["y"], dtype=np.float64)
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    sy = float(y.std(ddof=1))
    beta = [float(b[j] * X[:, j].std(ddof=1) / sy) if sy > 0 else None for j in range(1, p + 1)]   # regress, beta
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "fe": bool(d.get("nFe")), "r2_base": r["r2_base"],
            "r2_full": r["r2_full"],
            "terms": [{**t, "share": a, "standardized": s_, "beta": bt}
                      for t, a, s_, bt in zip(terms, r["shares"], r["standardized"], beta, strict=True)]}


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
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"][:len(terms)]])
    y = np.asarray(d["y"], dtype=np.float64)
    cen = ctx.geometry[s["unit"]].centroids
    idx = [int(i) for i in d["idx"]]
    r = gwr(y, X, [cen[i][0] for i in idx], [cen[i][1] for i in idx])
    n, k = X.shape
    e_ols = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
    llf = -n / 2 * (1 + math.log(2 * math.pi) + math.log(float(e_ols @ e_ols) / n))   # for the OLS AICc, mgwr's form
    B = np.asarray(r["beta"])
    t = ctx.tables[s["unit"]]
    return {"id": e["id"], "unit": s["unit"], "n": n, "fe": bool(d.get("nFe")), "bw": r["bw"], "aicc": r["aicc"],
            "aicc_ols": -2 * llf + 2 * n * (k + 1) / (n - k - 2), "tr_s": r["tr_s"], "r2": r["r2"],
            "terms": [{**tm, "q": np.quantile(B[:, j], [0, 0.25, 0.5, 0.75, 1]).tolist()} for j, tm in enumerate(terms)],
            "rows": [{"id": t.ids[i], "name": t.names[i], "b": r["beta"][j], "se": r["se"][j]} for j, i in enumerate(idx)]}


def quantile_of(ctx: Context, e: dict, q: float = 0.5) -> dict:
    """An OLS test refitted as a quantile regression at q (anora.stats.quantreg; Stata's qreg, R's rq), the same
    outcome, variables, fixed effects and units, beside its OLS coefficients: how the q-th quantile of the outcome,
    rather than its mean, moves with each variable. Standard errors robust to heteroskedasticity (Powell's kernel
    sandwich), not clustered. ValueError for a Poisson test or one that cannot be refitted."""
    from scipy.stats import t as t_dist
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the quantile regression is of an OLS test; this test is Poisson")
    d = _data(ctx, s)
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    y = np.asarray(d["y"], dtype=np.float64)
    r = rq(y, X, q)
    ols = np.linalg.lstsq(X, y, rcond=None)[0]
    c = float(t_dist.ppf(0.975, r["df"]))
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "q": q, "df": r["df"], "fe": bool(d.get("nFe")),
            "clustered": s["se"].startswith("cl_"),
            "terms": [{**t, "ols": float(ols[j]), "b": r["b"][j], "se": r["se"][j], "p": r["p"][j],
                       "lo": r["b"][j] - c * r["se"][j], "hi": r["b"][j] + c * r["se"][j]}
                      for j, t in enumerate(terms, start=1)]}


def regimes_of(ctx: Context, e: dict, group: str, vc: str = "classical") -> dict:
    """An OLS test refitted with the intercept and every explanatory variable and control free to differ across
    the provinces or districts (spatial regimes; anora.stats.regimes, spreg's OLS_Regimes), and Chow's Wald tests
    that they do not. The test's fixed effects are left out: the regimes' own intercepts take their place, and
    units in no group are dropped. lag: the same regimes in the spatial lag model, one rho (spreg's
    GM_Lag_Regimes; anora.spatial.lag.gm_lag_regimes, White's covariance when vc is "white"): rho, b by regime in
    the regimes' order, and its Chow tests, or {error}. error: the same in the spatial error model, one lambda
    (spreg's GM_Error_Regimes, GM_Error_Het_Regimes when vc is "white"; lambda's standard error only then). ValueError for a Poisson test, a grouping the unit cannot
    take, or a regime with too few units."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the regimes are for OLS; this test is Poisson")
    if group not in ctx.groups or s["unit"] not in ctx.groups[group]:
        raise ValueError(f"no {group} groups at the {ctx.unitn.get(s['unit'], s['unit'])}")
    d = _data(ctx, s)
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"][:1 + len(terms)]])   # FE dummies cut off
    of = ctx.group_of(group, s["unit"])
    g = [of[int(i)] for i in d["idx"]]
    keep = np.array([bool(x) for x in g])               # a unit in no group has no regime to belong to
    yk, gk = np.asarray(d["y"], dtype=np.float64)[keep], [x for x in g if x]
    r = chow(yk, X[keep], gk, vc)
    try:                                               # neighbours among the units kept
        nb = neighbours(ctx, s, s["unit"], [i for i, k_ in zip(d["idx"], keep, strict=True) if k_])["nb"]
    except ValueError as x:
        nb = str(x)

    def spatial(fit, keys):                            # a spatial model by regime, or {error}
        if isinstance(nb, str):
            return {"error": nb}
        try:
            m = fit(yk, X[keep], nb, gk, robust=vc == "white")
        except ValueError as x:
            return {"error": str(x)}
        return {k_: m[k_] for k_ in keys if k_ in m}
    lag = spatial(gm_lag_regimes, ("rho", "se_rho", "p_rho", "joint", "cols", "b"))
    err = spatial(gm_error_regimes, ("lam", "se_lam", "p_lam", "at_bound", "joint", "cols", "b"))
    tab = ctx.tables.get(group)
    names = dict(zip(tab.ids, tab.names, strict=True)) if tab is not None else {}
    return {"id": e["id"], "unit": s["unit"], "n": int(keep.sum()), "no_group": int((~keep).sum()),
            "fe": bool(d.get("nFe")), "group": group, "plural": ctx.group_label(group, True), "vc": vc,
            "terms": [{"key": "_cons", "tf": "none", "role": "const"}, *terms], "joint": r["joint"], "cols": r["cols"],
            "regimes": [{"id": i, "name": names.get(i, i), "n": n, "b": b}
                        for i, n, b in zip(r["labels"], r["n_by"], r["b"], strict=True)], "lag": lag, "error": err}


def mixed_of(ctx: Context, e: dict, group: str, method: str | None = None, vc: str = "model", x: int | None = None) -> dict:
    """A test refitted with a random intercept by province or district (anora.stats.mixed), with b and its
    model-based standard errors beside the test's own model on the same units (b_ols: OLS's or Poisson's), and the
    LR test that no variance lies between the groups (ll_ols: that model's log likelihood). The test's fixed effects
    are left out (the random intercept takes their place) and units in no group dropped, as regimes_of.

    OLS (method reml, the default, or ml): Stata's mixed y x || group:, lme4's (1 | group): how much of what the
    variables leave unexplained lies between the groups (sd_u, sd_e, ICC). vc "robust": b's standard errors clustered
    by group (Stata's vce(robust); ML only). x: the index of an explanatory variable whose slope may differ by group
    too (fit_mixed_slope; Stata's || group: x, cov(unstructured)): slope = {x, terms' b, se and p, sd_u0, sd_u1, corr,
    sd_e, ll, lr and p_lr against the random intercept alone (conservative, as lrtest), groups: [{id, name, slope}]}
    or {error}. Beside it, whether a random intercept is enough (fe_re_tests): each term's b_fe and se_fe within
    groups (fixed effects; None for the constant and what does not vary within groups) and tests = {h, h_df, h_p
    (Hausman, Stata's hausman fe re), mundlak, mundlak_df, mundlak_p (the group means' coefficients all 0, clustered by
    group), sd_u, sd_e (xtreg re's Swamy-Arora)} or {error}.

    Poisson (method aghq, the default, or laplace): Stata's mepoisson y x, exposure() || group: and glmer, by maximum
    likelihood with 30 adapted quadrature points (the integral to rounding) or the Laplace approximation (glmer's
    default); sd_u on the log scale (a group's expected counts are exp(u) times a group's at u = 0, at the same
    values of the variables); sd_e, icc, slope and tests
    None, vc model only. Method nb: negative binomial (NB2) counts instead (Stata's menbreg, 30 points), alpha their
    overdispersion, b_ols and ll_ols nbreg's. Method logit, for an OLS test of a 0/1 outcome: Stata's melogit with 30
    points, sd_u on the log-odds scale, icc on the latent scale (estat icc), b_ols and ll_ols logit's; sd_e, slope and
    tests None, vc model only. quad_gap (nb and logit; else None): how far the log likelihood moves with 60 points.

    ValueError for a grouping the unit cannot take, a method that is not the model's, a bad vc or x, robust with REML,
    with x, with Poisson or with logit, an outcome not 0/1 for logit, or fewer than 2 groups."""
    from anora.stats.mixed import (
        fe_re_tests,
        fit_melogit,
        fit_menbreg,
        fit_mepoisson,
        fit_mixed,
        fit_mixed_slope,
    )
    s = e["spec"]
    pois = s["model"] == "poisson"
    methods = ("aghq", "laplace", "nb") if pois else ("reml", "ml", "logit")
    method = method or methods[0]
    if method not in methods:
        raise ValueError(f"method for a{' Poisson' if pois else 'n OLS'} test: {' or '.join(methods)}")
    if vc not in ("model", "robust"):
        raise ValueError("vc: model or robust")
    if x is not None and not 0 <= x < len(s["x"]):
        raise ValueError(f"x: one of the test's explanatory variables, numbered 0 to {len(s['x']) - 1}")
    if x is not None and vc == "robust":
        raise ValueError("the random slope's standard errors are model-based only; choose vc model")
    if (pois or method == "logit") and (vc == "robust" or x is not None):
        raise ValueError(f"a {'Poisson' if pois else 'logit'} random intercept has model-based standard errors and no random slope")
    if group not in ctx.groups or s["unit"] not in ctx.groups[group]:
        raise ValueError(f"no {group} groups at the {ctx.unitn.get(s['unit'], s['unit'])}")
    d = _data(ctx, s)
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"][:1 + len(terms)]])   # FE dummies cut off
    of = ctx.group_of(group, s["unit"])
    g = [of[int(i)] for i in d["idx"]]
    keep = np.array([bool(v) for v in g])               # a unit in no group has no intercept of its own
    gk = [v for v in g if v]
    yk, Xk = np.asarray(d["y"], dtype=np.float64)[keep], X[keep]
    p = Xk.shape[1]
    slope, tests, fr = None, None, {"b_fe": [None] * p, "se_fe": [None] * p}
    if pois:
        off = None if d.get("off") is None else np.asarray(d["off"], dtype=np.float64)[keep]
        if method == "nb":
            r = fit_menbreg(yk, Xk, gk, off)
            r, b0 = {**r, "ll_ols": r["ll_nb"]}, r["b_nb"]
        else:
            r = fit_mepoisson(yk, Xk, gk, off, nq=30 if method == "aghq" else 1)
            r, b0 = {**r, "ll_ols": r["ll_pois"], "alpha": None}, r["b_pois"]
        r = {**r, "sd_e": None, "icc": None}
    elif method == "logit":
        r = fit_melogit(yk, Xk, gk)
        r, b0 = {**r, "ll_ols": r["ll_logit"], "sd_e": None}, r["b_logit"]
    else:
        r = fit_mixed(yk, Xk, gk, reml=method == "reml", robust=vc == "robust")
        b0 = np.linalg.lstsq(Xk, yk, rcond=None)[0].tolist()
        if x is not None:                              # the slope may fail (fewer than 3 groups) while the intercept fits
            try:
                rs = fit_mixed_slope(yk, Xk, 1 + x, gk, reml=method == "reml")
                tab = ctx.tables.get(group)
                names = dict(zip(tab.ids, tab.names, strict=True)) if tab is not None else {}
                slope = {"x": x, "terms": [{"b": rs["b"][j], "se": rs["se"][j], "p": rs["p"][j]} for j in range(len(rs["b"]))],
                         **{k_: rs[k_] for k_ in ("sd_u0", "sd_u1", "corr", "sd_e", "ll", "lr", "p_lr")},
                         "groups": [{"id": i, "name": names.get(i, i), "slope": v} for i, v in zip(rs["labels"], rs["slopes"], strict=True)]}
            except ValueError as err:
                slope = {"error": str(err)}
        try:                                           # needs a variable that varies within groups, and groups to spare
            fr = fe_re_tests(yk, Xk, gk)
            tests = {k_: fr[k_] for k_ in ("h", "h_df", "h_p", "mundlak", "mundlak_df", "mundlak_p", "sd_u", "sd_e")}
        except ValueError as err:
            tests = {"error": str(err)}
    return {"id": e["id"], "unit": s["unit"], "model": s["model"], "n": int(keep.sum()), "no_group": int((~keep).sum()),
            "slope": slope, "fe": bool(d.get("nFe")), "group": group, "plural": ctx.group_label(group, True),
            "method": method, "vc": vc, "tests": tests, "alpha": r.get("alpha"), "quad_gap": r.get("quad_gap"),
            "terms": [{**t, "b": r["b"][j], "se": r["se"][j], "p": r["p"][j], "b_ols": float(b0[j]),
                       "b_fe": fr["b_fe"][j], "se_fe": fr["se_fe"][j]}
                      for j, t in enumerate([{"key": "_cons", "tf": "none", "role": "const"}, *terms])],
            **{k_: r[k_] for k_ in ("sd_u", "sd_e", "icc", "ll", "ll_ols", "lr", "p_lr", "n_groups", "sizes")}}


def _loo(X, y) -> dict:
    """R² and RMSE in the sample and leaving each unit out (Allen's PRESS from the hat matrix, no refits); a unit
    with leverage 1 has no leave-one-out prediction and is left out of PRESS."""
    Q, _ = np.linalg.qr(X)
    u = y - Q @ (Q.T @ y)
    h = np.einsum("ij,ij->i", Q, Q)                    # leverages, the hat matrix's diagonal
    ok = h < 1 - 1e-10                                 # leverage 1 up to rounding: 1 - h would divide by ~0
    sst = float(np.sum((y - y.mean()) ** 2))
    yo = y[ok]
    press = float(np.sum((u[ok] / (1 - h[ok])) ** 2))
    sso = float(np.sum((yo - yo.mean()) ** 2))
    return {"r2": 1 - float(u @ u) / sst if sst > 0 else None, "rmse": math.sqrt(float(u @ u) / len(y)),
            "r2_loo": 1 - press / sso if sso > 0 else None, "rmse_loo": math.sqrt(press / ok.sum()) if ok.any() else None,
            "n_loo": int(ok.sum())}


def _block(X, y, gi, G) -> tuple[float | None, float, list[float]]:
    """Each group's units predicted from a fit on the others (gi: group number, -1 for none, never held out):
    R² and RMSE over the held-out units, and each group's RMSE. ValueError when a fit without one group is
    collinear."""
    pred = np.full(len(y), np.nan)
    for g in range(G):
        test = gi == g
        tr = ~test
        if np.linalg.matrix_rank(X[tr]) < X.shape[1]:
            raise ValueError("without one of the groups the test's columns are collinear")
        pred[test] = X[test] @ np.linalg.lstsq(X[tr], y[tr], rcond=None)[0]
    m = gi >= 0
    r = y[m] - pred[m]
    sst = float(np.sum((y[m] - y[m].mean()) ** 2))
    each = [math.sqrt(float(np.mean((y[gi == g] - pred[gi == g]) ** 2))) for g in range(G)]
    return (1 - float(r @ r) / sst if sst > 0 else None), math.sqrt(float(r @ r) / m.sum()), each


def predictive_of(ctx: Context, e: dict, group: str | None = None) -> dict:
    """An OLS test's fit out of sample, with and without its explanatory variables (the controls and fixed effects
    kept), so what they add to prediction shows: R² and RMSE in the sample; leaving each unit out (predicted R²,
    1 - PRESS / SST; Allen 1974); and with group, predicting each province or district from a fit on the others
    (spatial block cross-validation; Roberts et al. 2017), which nearby units cannot flatter. Block
    cross-validation is not given for a test with fixed effects (a held-out group's dummies were never fitted);
    units in no group are always in the fit. Not logged. ValueError for a Poisson test, a grouping the unit
    cannot take, fewer than 3 groups, or a fit without one group that is collinear."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the out-of-sample fit here is for OLS; this test is Poisson")
    if group is not None and (group not in ctx.groups or s["unit"] not in ctx.groups[group]):
        raise ValueError(f"no {group} groups at the {ctx.unitn.get(s['unit'], s['unit'])}")
    d, _, _, _, _ = _refit(ctx, s)
    n = d["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in d["X"]])
    y = np.asarray(d["y"], dtype=np.float64)[:n]
    Xr = np.delete(X, range(1, 1 + len(s["x"])), axis=1)      # without the explanatory columns; controls, FE stay
    out = {"id": e["id"], "unit": s["unit"], "n": n, "fe": bool(d.get("nFe")), "full": _loo(X, y),
           "without": _loo(Xr, y), "block": None, "block_reason": None}
    if group is None:
        return out
    if d.get("nFe"):
        out["block_reason"] = "the test has fixed effects, whose dummies a held-out group's units were never fitted with"
        return out
    of = ctx.group_of(group, s["unit"])
    g = [of[int(i)] for i in d["idx"]][:n]
    labels = sorted({x for x in g if x})
    if len(labels) < 3:
        raise ValueError(f"{len(labels)} {ctx.group_label(group, True)} hold the test's units; block cross-validation needs at least 3")
    at = {x: j for j, x in enumerate(labels)}
    gi = np.array([at[x] if x else -1 for x in g])
    r2, rmse, each = _block(X, y, gi, len(labels))
    r2r, rmser, _ = _block(Xr, y, gi, len(labels))
    tab = ctx.tables.get(group)
    names = dict(zip(tab.ids, tab.names, strict=True)) if tab is not None else {}
    w = int(np.argmax(each))
    out["block"] = {"group": group, "plural": ctx.group_label(group, True), "G": len(labels),
                    "held": int((gi >= 0).sum()), "r2": r2, "rmse": rmse, "r2_without": r2r, "rmse_without": rmser,
                    "worst": {"id": labels[w], "name": names.get(labels[w], labels[w]), "n": int((gi == w).sum()),
                              "rmse": each[w]}}
    return out


def diagnostics_of(ctx: Context, e: dict) -> dict:
    """The specification checks of an OLS test (anora.stats.diagnostics), refitted on its own units: a VIF for
    each explanatory variable and control, Breusch-Pagan on them, Jarque-Bera and RESET. ValueError for a
    Poisson test or one that cannot be refitted."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the specification checks are for OLS; this test is Poisson")
    d = _data(ctx, s)
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    r = diagnostics(d["y"], X, len(terms))
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "k": d["k"], "fe": bool(d.get("nFe")),
            "terms": [{**t, "vif": v} for t, v in zip(terms, r.pop("vif"), strict=True)], **r}


def dispersion_of(ctx: Context, e: dict) -> dict:
    """Overdispersion checks of a Poisson test (anora.stats.diagnostics.dispersion), refitted on its own units:
    Pearson and deviance against chi2(n - k), and Cameron and Trivedi's NB1 and NB2 tests. ValueError for an OLS
    test or one that cannot be refitted."""
    s = e["spec"]
    if s["model"] != "poisson":
        raise ValueError("the dispersion checks are for Poisson; this test is OLS")
    d, _, F, _, _ = _refit(ctx, s)
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    off = np.asarray(d["off"], dtype=np.float64) if d["off"] is not None else 0.0
    mu = np.exp(X @ np.asarray(F["beta"], dtype=np.float64) + off)
    return {"id": e["id"], "unit": s["unit"], "k": d["k"], "fe": bool(d.get("nFe")), "se": s["se"],
            **dispersion(np.asarray(d["y"], dtype=np.float64), mu, d["k"])}


def _classical(X, y):
    """OLS coefficients, classical standard errors and residual df."""
    n, k = X.shape
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ b
    XtXi = np.linalg.pinv(X.T @ X)
    return b, np.sqrt(np.diag(XtXi) * float(e @ e) / (n - k)), n - k


BENCH_K = (1, 2, 3)


def boxcox_of(ctx: Context, e: dict) -> dict:
    """Which power of an OLS test's outcome fits best (anora.stats.boxcox, Stata's boxcox y x, model(lhsonly)): the
    outcome as recorded (the test's own transformation undone; theta 0 is log y, not the log(1 + y) of a log1p
    outcome), on the test's variables and fixed effects. At the search's edge (at_bound) se, lo and hi are None. Returns {id, unit, n, tf (the test's transformation of the outcome),
    theta, se, lo, hi, ll, at_bound, sigma, tests: [{theta, ll, chi2, p}] for -1, 0 and 1, terms: [{key, tf, role,
    b}] at theta}. ValueError for a Poisson test, an outcome not above 0 everywhere, or one that cannot be refitted."""
    from anora.stats.boxcox import fit_boxcox
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("Box-Cox is for an OLS test; this test is Poisson")
    raw = {**s, "y": {**s["y"], "tf": "none"}}
    d = _data(ctx, raw)
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    r = fit_boxcox(np.asarray(d["y"], dtype=np.float64), X)
    terms = [{"key": "_cons", "tf": "none", "role": "const"},
             *({"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role])]
    return {"id": e["id"], "unit": s["unit"], "n": len(d["y"]), "tf": s["y"]["tf"], "fe": bool(d.get("nFe")),
            **{k: r[k] for k in ("theta", "se", "lo", "hi", "ll", "at_bound", "sigma", "tests")},
            "terms": [{**t, "b": r["b"][j]} for j, t in enumerate(terms)]}


def sensitivity_of(ctx: Context, e: dict) -> dict:
    """Sensitivity of each explanatory variable's coefficient in an OLS test to an omitted variable (Cinelli and
    Hazlett 2020; anora.stats.sensitivity), from the test refitted with classical standard errors: the partial R²,
    the robustness values, and the bound on an omitted variable 1, 2 and 3 times as strong as each control; and
    Oster's (2019) delta and beta* (anora.stats.oster, psacalc), the regression on the variable alone (with any
    fixed effects) against the test's, the other explanatory variables counted as controls (None with no others).
    ValueError for a Poisson test or one that cannot be refitted."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the omitted-variable sensitivity is for OLS; this test is Poisson")
    d = _data(ctx, s)
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    y = np.asarray(d["y"], dtype=np.float64)
    b, se, df = _classical(X, y)
    if df < 2:
        raise ValueError("too few residual degrees of freedom")
    nx, nc = len(s["x"]), len(s["c"])
    rows = []
    for j, v in enumerate(s["x"]):
        col = 1 + j
        t = float(b[col] / se[col])
        bench = []
        if nc:                                         # x_j on every other regressor: each control's partial R² with x_j
            Xd = np.delete(X, col, axis=1)
            bd, sed, dfd = _classical(Xd, X[:, col])
            for ci, cv in enumerate(s["c"]):
                cy, cd = 1 + nx + ci, nx + ci                      # the control's column with and without x_j
                ty, td = float(b[cy] / se[cy]), float(bd[cd] / sed[cd])
                r2d, r2y = td * td / (td * td + dfd), ty * ty / (ty * ty + df)   # partial R² = t² / (t² + df)
                bench.append({"key": cv["key"], "tf": cv["tf"], "r2dxj_x": r2d, "r2yxj_dx": r2y,
                              "bounds": [{"k": k, **bound(float(b[col]), float(se[col]), df, r2d, r2y, k)} for k in BENCH_K]})
        others = [i for i in range(1, 1 + nx + nc) if i != col]
        try:
            ost = oster(y, X[:, col], X[:, others], X[:, 1 + nx + nc:]) if others else None
        except ValueError:
            ost = None                                 # undefined here: the rest of the sensitivity stands
        rows.append({"key": v["key"], "tf": v["tf"], "b": float(b[col]), "se": float(se[col]), "t": t,
                     **robustness(t, df), "benchmarks": bench, "oster": ost})
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "df": df, "fe": bool(d.get("nFe")), "rows": rows}


def avplot_of(ctx: Context, e: dict, x: int = 0) -> dict:
    """The added-variable plot of an OLS test's x-th explanatory variable (Stata's avplot): the outcome and the
    variable each with every other regressor (the other explanatory variables, controls, fixed effects) partialled
    out, one point per unit; by Frisch-Waugh-Lovell the slope of the cloud is the test's coefficient. ValueError for
    a Poisson test, a bad x, or one that cannot be refitted."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the added-variable plot is for OLS; this test is Poisson")
    if not 0 <= x < len(s["x"]):
        raise ValueError(f"the test has {len(s['x'])} explanatory variable(s); there is no number {x + 1}")
    d = _data(ctx, s)
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    y = np.asarray(d["y"], dtype=np.float64)
    others = np.delete(X, 1 + x, axis=1)
    part = lambda v: v - others @ np.linalg.lstsq(others, v, rcond=None)[0]
    xr, yr = part(X[:, 1 + x]), part(y)
    b = float(xr @ yr / (xr @ xr))
    t = ctx.tables[s["unit"]]
    v = s["x"][x]
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "key": v["key"], "tf": v["tf"], "b": b,
            "points": [{"id": t.ids[i], "name": t.names[i], "x": float(a), "y": float(c)}
                       for i, a, c in zip(d["idx"], xr, yr, strict=True)]}


DFBETA_TOP = 10                                        # the units listed, largest |DFBETAS| first


def dfbeta_of(ctx: Context, e: dict, x: int = 0) -> dict:
    """DFBETAS of an OLS test's x-th explanatory variable (Belsley, Kuh and Welsch 1980; Stata's dfbeta, R's
    dfbetas): for each unit, how far its coefficient moves when that unit is left out, (b - b_(i)) / (s_(i)
    sqrt((X'X)^-1_jj)), by the leave-one-out formulas (no refits), with every regressor and fixed effect of the
    test. The DFBETA_TOP largest in size, with the coefficient each leaves behind, and how many pass the usual 2 /
    sqrt(n), and all: every unit's, for the map. A unit with leverage 1 (alone in its fixed-effect group) moves
    nothing else and has none. Not logged.
    ValueError for a Poisson test, a bad x, or too few units."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("DFBETAS here are for OLS; this test is Poisson")
    if not 0 <= x < len(s["x"]):
        raise ValueError(f"the test has {len(s['x'])} explanatory variable(s); there is no number {x + 1}")
    d, _, _, b, _ = _refit(ctx, s)
    n = d["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in d["X"]])
    y = np.asarray(d["y"], dtype=np.float64)[:n]
    k = X.shape[1]
    if n - k < 2:
        raise ValueError(f"{n} units and {k} columns: too few to leave one out")
    Q, R = np.linalg.qr(X)
    Ri = np.linalg.inv(R)                              # (X'X)^-1 = Ri Ri', (X'X)^-1 X' = Ri Q'
    j = 1 + x
    u = y - Q @ (Q.T @ y)
    h = np.einsum("ij,ij->i", Q, Q)
    ok = h < 1 - 1e-10                                 # leverage 1: leaving the unit out is undefined
    w = np.where(ok, u / np.where(ok, 1 - h, 1.0), 0.0)   # u_i / (1 - h_i); the inner where avoids dividing by 0
    shift = (Ri[j] @ Q.T) * w                          # b_j - b_(i),j
    s2i = (float(u @ u) - u * w) / (n - k - 1)         # s_(i)^2
    ok &= s2i > 0                                      # a perfect fit without the unit has no scale to divide by
    dfb = np.where(ok, shift / np.sqrt(np.where(ok, s2i, 1.0) * float(Ri[j] @ Ri[j])), np.nan)
    cut = 2 / math.sqrt(n)
    t = ctx.tables[s["unit"]]
    idx = [int(i) for i in d["idx"]][:n]
    order = [i for i in np.argsort(-np.abs(np.nan_to_num(dfb, nan=0.0)), kind="stable") if ok[i]][:DFBETA_TOP]
    v = s["x"][x]
    return {"id": e["id"], "unit": s["unit"], "n": n, "key": v["key"], "tf": v["tf"], "b": float(b[j]), "cut": cut,
            "over": int(np.sum(np.abs(dfb[ok]) > cut)), "none": int(n - ok.sum()),
            "rows": [{"id": t.ids[idx[i]], "name": t.names[idx[i]], "dfbeta": float(dfb[i]),
                      "b_without": float(b[j] - shift[i])} for i in order],
            "all": [{"id": t.ids[idx[i]], "dfbeta": float(dfb[i])} for i in range(n) if ok[i]]}


WILD_B = 9999


def wildboot_of(ctx: Context, e: dict, x: int = 0, B: int = WILD_B, seed: int = 1) -> dict:
    """The wild cluster bootstrap p of a clustered OLS test's x-th explanatory variable (anora.stats.wildboot):
    WCR, Rademacher, every sign pattern when 2^G <= B, else B seeded draws; lo and hi the 95% interval by test
    inversion (boottest's; None where it is unbounded). ValueError when the test is Poisson,
    not clustered, or cannot be refitted."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the wild cluster bootstrap here is for OLS; this test is Poisson")
    if not str(s.get("se") or "").startswith("cl_"):
        raise ValueError("the test's standard errors are not clustered, so there are no clusters to resample")
    if not 0 <= x < len(s["x"]):
        raise ValueError(f"the test has {len(s['x'])} explanatory variable(s); there is no number {x + 1}")
    d = _data(ctx, s)
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    r = wild_cluster_p(X, d["y"], d["cl"], 1 + x, B, seed)
    ci = wild_cluster_ci(X, d["y"], d["cl"], 1 + x, B, seed)
    v = s["x"][x]
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "key": v["key"], "tf": v["tf"], "seed": seed, **r,
            "lo": ci["lo"], "hi": ci["hi"]}


def permutation_of(ctx: Context, e: dict, x: int = 0, B: int = PERM_B, seed: int = 1, within: str | None = None) -> dict:
    """Freedman and Lane's permutation p of an OLS test's x-th explanatory variable (anora.stats.permtest; R's
    permuco), its t studentised by the test's own standard errors; within a grouping (province, district), the
    residuals shuffled only inside each group (a unit in no group stays in place). ValueError when the test is
    Poisson, there is no such variable or grouping, or it cannot be refitted."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the permutation test here is for OLS; this test is Poisson")
    if not 0 <= x < len(s["x"]):
        raise ValueError(f"the test has {len(s['x'])} explanatory variable(s); there is no number {x + 1}")
    d = _data(ctx, s)
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    se = str(s.get("se") or "classical")
    vc = "cluster" if se.startswith("cl_") else "hc1" if se == "hc1" else "classical"   # studentise as the test did
    blocks = None
    if within is not None:
        if within not in ctx.groups or s["unit"] not in ctx.groups[within]:
            raise ValueError(f"no {within} groups at the {ctx.unitn.get(s['unit'], s['unit'])}")
        of = ctx.group_of(within, s["unit"])
        blocks = [of[int(i)] or f" no group {j}" for j, i in enumerate(d["idx"])]       # no group: a block of its own
    r = freedman_lane(X, d["y"], 1 + x, B, seed, vc, d["cl"], blocks)
    v = s["x"][x]
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "key": v["key"], "tf": v["tf"], "vc": vc,
            "within": within, "plural": ctx.group_label(within, True) if within else None, **r}


PRED_POINTS = 25


def predictions_of(ctx: Context, e: dict, x: int = 0, points: int = PRED_POINTS) -> dict:
    """The average prediction of test e's outcome as its x-th explanatory variable runs from its least to its
    greatest value in the sample, every other regressor (controls, fixed effects, exposure) as observed: Stata's
    margins, at(x = (...)), with a 95% band from the test's own covariance by the delta method. OLS predicts
    the outcome as fitted (transformed); Poisson the count. ValueError when there is no such variable or the
    test cannot be refitted."""
    from scipy.stats import t as t_dist
    s = e["spec"]
    if not 0 <= x < len(s["x"]):
        raise ValueError(f"the test has {len(s['x'])} explanatory variable(s); there is no number {x + 1}")
    if not 2 <= points <= 200:
        raise ValueError("points must be between 2 and 200")
    d, pois, F, b, V = _refit(ctx, s)
    n = d["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    off = np.asarray(d["off"], dtype=np.float64) if pois and d["off"] is not None else np.zeros(n)
    few = n - d["k"] < ctx.min_df                      # too few residual df: predictions without a band
    q = None if few else float(t_dist.ppf(0.975, F["dfP"])) if not pois else 1.959963984540054   # t for OLS, z for Poisson
    j = 1 + x
    grid = np.linspace(X[:, j].min(), X[:, j].max(), points)
    rows = []
    for g in grid:
        Xg = X.copy()
        Xg[:, j] = g                                   # every unit set to g, the rest as observed, then averaged
        if pois:
            mu = np.exp(Xg @ b + off)
            yhat, grad = float(mu.mean()), (mu[:, None] * Xg).mean(axis=0)
        else:
            grad = Xg.mean(axis=0)
            yhat = float(grad @ b)
        se = float(np.sqrt(max(grad @ V @ grad, 0.0)))
        rows.append({"x": float(g), "y": yhat, "lo": None if q is None else yhat - q * se,
                     "hi": None if q is None else yhat + q * se})
    slope = None
    if pois:                       # the average derivative of the predicted count in x_j (Stata's margins, dydx())
        mu = np.exp(X @ b + off)
        a = float(b[j] * mu.mean())
        grad = b[j] * (mu[:, None] * X).mean(axis=0)
        grad[j] += mu.mean()
        se = float(np.sqrt(max(grad @ V @ grad, 0.0)))
        slope = {"b": a, "se": se, "lo": None if q is None else a - q * se, "hi": None if q is None else a + q * se}
    v = s["x"][x]
    return {"id": e["id"], "unit": s["unit"], "n": n, "model": s["model"], "x": {"key": v["key"], "tf": v["tf"]},
            "y": {"key": s["y"]["key"], "tf": s["y"]["tf"]}, "rows": rows, "few": few, "slope": slope}


def _data(ctx: Context, s: dict) -> dict:
    """Test spec s's data at its unit (cj_data; valid_spec first, which registers a composite's parts), its error a
    ValueError. A logged spec passed valid_spec when logged, but a variable removed since would fail it now. Lenient
    as the viewer is with logged entries: an old (v1) entry may have no neighbour weights."""
    if (why := valid_spec(ctx, s, lenient=True)) is not None:
        raise ValueError(why)
    d = cj_data(ctx, s, s["unit"])
    if "error" in d:
        raise ValueError(d["error"])
    return d


def _plus(ctx: Context, s: dict, keys, what: str) -> dict:
    """Spec s with the variables keys (untransformed) appended as controls, so cj_data builds one sample where all
    are present. Only the new ones are validated: the test's own passed when it was logged, and the cap of 20
    controls is the logged test's, not a refit's. ValueError "<what>: <why>" when one cannot be used."""
    new = [{"key": k, "tf": "none"} for k in keys]
    why = valid_spec(ctx, {**s, "c": new}, lenient=True)
    if why is None and {v["key"] for v in s["c"]} & set(keys):
        why = "a variable appears twice"
    if why:
        raise ValueError(f"{what}: {why}")
    return {**s, "c": [*s["c"], *new]}


def _refit(ctx: Context, s: dict, extra=None):
    """Test spec s refitted: (its data, Poisson or not, the fit, b, V under the test's own standard errors).
    extra(d): columns to append to the design (after any fixed-effect dummies)."""
    d = _data(ctx, s)
    pois = s["model"] == "poisson"
    X = list(d["X"]) + (extra(d) if extra else [])
    F = fit_poisson(X, d["y"], d["off"], d["n"], d["cl"]) if pois else fit_ols(X, d["y"], d["n"], d["cl"])
    if "error" in F:
        raise ValueError(f"the fit failed ({F['error']})")
    b = np.asarray(F["beta"], dtype=np.float64)
    # Vr is the robust or, when the spec clusters, the clustered covariance; Vc only for a classical OLS test
    V = np.asarray(F["Vc"] if not pois and s.get("se") == "classical" else F["Vr"], dtype=np.float64)
    return d, pois, F, b, V


def _beside(terms, b, V, b2, V2, base: str, df=None) -> list[dict]:
    """One row per term: the test's coefficient and SE (b_<base>, se_<base>) beside a refit's (b, se) with its p,
    from t with df degrees of freedom or, when df is None, the normal; p None when the SE is 0."""
    from scipy.stats import norm
    from scipy.stats import t as t_dist
    rows = []
    for j, t in enumerate(terms, start=1):
        se = float(np.sqrt(max(V2[j, j], 0.0)))
        z = abs(float(b2[j]) / se) if se > 0 else None
        rows.append({**t, f"b_{base}": float(b[j]), f"se_{base}": float(np.sqrt(max(V[j, j], 0.0))), "b": float(b2[j]),
                     "se": se, "p": None if z is None else float(2 * (norm.sf(z) if df is None else t_dist.sf(z, df)))})
    return rows


def _live_fe(X, nt):
    """X with only the fixed-effect dummies (after the constant and nt terms) that are 1 somewhere; when the base
    group is gone (the rest sum to 1, as the constant does), another becomes the base."""
    fe = [j for j in range(1 + nt, X.shape[1]) if X[:, j].any()]
    if fe and np.isclose(X[:, fe].sum(axis=1), 1).all():
        fe = fe[1:]
    return X[:, list(range(1 + nt)) + fe]


def _fe_group(X, nt) -> np.ndarray:
    """Each unit's fixed-effect group code: the column of its dummy (the dummies follow the constant and nt terms;
    X has at least one), the last that is 1 should several be, 0 for the base group."""
    D = X[:, :nt:-1] == 1                              # the dummies, last first, so argmax finds the last that is 1
    return np.where(D.any(axis=1), X.shape[1] - 1 - D.argmax(axis=1), 0)


def _whole_groups(X, nt, *masks) -> np.ndarray:
    """With fixed effects (dummies after the constant and nt terms), False for the units of each group whose units
    all satisfy one of the masks (a group all censored at one limit, say: its dummy would run off); else True."""
    keep = np.ones(X.shape[0], dtype=bool)
    if X.shape[1] <= 1 + nt:
        return keep
    g = _fe_group(X, nt)
    for mk in masks:                                   # a group stays if any of its units is outside the mask
        keep &= (np.bincount(g, weights=~mk, minlength=X.shape[1]) > 0)[g]
    return keep


def _flat_groups_out(X, yv, cl, nt):
    """With fixed effects, leave out the units of the groups where a 0-to-1 outcome is all 0 or all 1 (their dummy
    would run off, as Stata's logit drops them). Returns (X, yv, cl, how many units left out)."""
    if X.shape[1] <= 1 + nt:
        return X, yv, cl, 0
    g = _fe_group(X, nt)
    with np.errstate(invalid="ignore"):              # indices no group uses are 0 / 0, never read
        m = np.bincount(g, weights=yv) / np.bincount(g)
    keep = (m[g] > 0) & (m[g] < 1)
    dropped = int((~keep).sum())
    if dropped and keep.any():
        X, yv, cl = _live_fe(X[keep], nt), yv[keep], None if cl is None else cl[keep]
    return X, yv, cl, dropped


def hurdle_of(ctx: Context, e: dict, dist: str = "poisson") -> dict:
    """A Poisson test refitted as a hurdle model (R's pscl::hurdle, zero.dist "binomial"): a logit of whether a unit
    has any count, and a zero-truncated Poisson (anora.stats.hurdle) of the positive counts, both with the test's
    variables, exposure (the count part), fixed effects and kind of standard errors (robust or clustered): each
    term's Poisson coefficient beside its count-part and any-count coefficients. With fixed effects the any-count
    logit leaves out the groups with no zero or no positive count, and the count part the groups with none positive
    or whose positive counts are all 1 (dropped_count). Refused when every positive count is 1.
    The two parts' log likelihoods add up to the hurdle's, so AIC is given beside Poisson's when no unit is left out.
    dist "negbin": the count part a zero-truncated negative binomial (anora.stats.hurdle.fit_truncated_nb, Stata's
    tnbreg, pscl's dist "negbin"), with alpha and its SE. Not logged. ValueError for an OLS test, a bad dist, no zeros,
    or a part that cannot be fitted."""
    from scipy.special import gammaln
    from scipy.stats import norm

    from anora.stats.hurdle import fit_truncated_nb
    s = e["spec"]
    if s["model"] != "poisson":
        raise ValueError("the hurdle refit is of a Poisson test; this test is OLS")
    if dist not in ("poisson", "negbin"):
        raise ValueError("dist: poisson or negbin")
    d, _, _, b, V = _refit(ctx, s)
    n = d["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in d["X"]])
    y = np.asarray(d["y"], dtype=np.float64)[:n]
    off = None if d["off"] is None else np.asarray(d["off"], dtype=np.float64)[:n]
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    zeros = int((y == 0).sum())
    if zeros == 0:
        raise ValueError("no unit has a count of 0, so there is no hurdle to cross")
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    nt = len(terms)
    any_y = (y > 0).astype(np.float64)
    Xz, yz, clz, dropped = _flat_groups_out(X, any_y, cl, nt)
    rz = fit_logit(Xz, yz, clz, robust=True)
    pos = y > 0
    if y[pos].max() == 1:
        raise ValueError("every positive count is 1, so there is no 'how many' to fit; the logit of any count is the model")
    Xp, yp = X[pos], y[pos]
    keep = _whole_groups(Xp, nt, yp == 1)              # a group whose counts are all 1: its dummy runs off
    dropped_count = int((~keep).sum())
    Xp = _live_fe(Xp[keep], nt)
    rc = (fit_truncated_nb if dist == "negbin" else fit_truncated_poisson)(
        Xp, yp[keep], None if off is None else off[pos][keep], None if cl is None else cl[pos][keep])
    gz, Vz, bc, Vc = (np.asarray(r[key]) for r in (rz, rc) for key in ("b", "V"))

    def sp(v, var):
        """(SE, two-sided normal p) of coefficient v with variance var; p None when the SE is 0."""
        se = float(np.sqrt(max(var, 0.0)))
        return se, (float(2 * norm.sf(abs(v / se))) if se > 0 else None)
    rows = []
    for j, t in enumerate(terms, start=1):
        se_c, p_c = sp(bc[j], Vc[j, j])
        se_g, p_g = sp(gz[j], Vz[j, j])
        rows.append({**t, "b_poisson": float(b[j]), "se_poisson": float(np.sqrt(max(V[j, j], 0.0))),
                     "b": float(bc[j]), "se": se_c, "p": p_c, "g": float(gz[j]), "se_g": se_g, "p_g": p_g})
    mu0 = np.exp(X @ b + (0 if off is None else off))
    ll_p = float((y * np.log(mu0) - mu0 - gammaln(y + 1)).sum())
    ll = rz["ll"] + rc["ll"]                           # the hurdle's log likelihood: the two parts add up
    return {"id": e["id"], "unit": s["unit"], "n": n, "fe": bool(d.get("nFe")), "clustered": cl is not None,
            "zeros": zeros, "positive": int(pos.sum()), "dropped": dropped, "dropped_count": dropped_count, "terms": rows,
            "dist": dist, "alpha": rc.get("alpha"), "se_alpha": rc.get("se_alpha"),
            "aic_poisson": -2 * ll_p + 2 * X.shape[1],
            # units left out: the hurdle's sample is not Poisson's, so the AICs would not compare
            "aic": None if dropped or dropped_count else -2 * ll + 2 * (Xz.shape[1] + Xp.shape[1] + (dist == "negbin"))}


ORDERED_MAX = 10                                       # an ordered model's outcome: 3 to this many distinct values


def logit_of(ctx: Context, e: dict, link: str = "logit") -> dict:
    """An OLS test of a 0/1 outcome (a linear probability model) refitted as a logit (anora.stats.logit, Stata's
    logit and margins, dydx(*)) with the same variables, fixed effects and kind of standard errors (classical: the
    inverse information): each term's LPM coefficient beside the logit's coefficient, odds ratio and average
    slope of the probability (AME). An outcome of shares from 0 to 1 (not all 0 or 1) is refitted as a fractional
    logit (Papke and Wooldridge 1996, Stata's fracreg logit; always the sandwich) and has no pseudo R². Units in a
    fixed-effect group whose 0/1 outcome never varies are left out, as Stata's logit drops them (their dummy would
    run off; for a share, the groups where it is 0 throughout or 1 throughout). link "probit" refits a 0/1 outcome
    as a probit instead (anora.stats.logit.fit_probit, Stata's probit), odds None. link "ologit" or "oprobit"
    refits an outcome with 3 to ORDERED_MAX ordered values as an ordered logit or probit (anora.stats.ordered,
    Stata's ologit and oprobit, R's MASS::polr): b_lpm is then the OLS coefficient, ame None and ame_by the average
    slope of the chance of each value with its SE (margins, dydx(*) predict(outcome(#))), and cuts the
    cutpoints between successive values, with the groups whose units are all at the lowest or all at the highest
    value left out (their dummy would run off); for ologit, brant: Brant's parallel-lines test (anora.stats.ordered.brant,
    Stata's brant), joint over every column (fixed-effect dummies too, fe then True) and per term (each row's brant),
    or {error} when a binary split cannot be fitted. Not logged. ValueError for a Poisson test, a bad link, an outcome
    outside 0 to 1 (for probit, not 0/1; ordered: not 3 to ORDERED_MAX values), separation, or one cluster left.
    link "firth": Firth's penalized logit of a 0/1 outcome (anora.stats.logit.fit_firth, R's logistf), finite under
    separation, so no group is left out: b with logistf's model-based SEs whatever the test's, p from penalized
    likelihood-ratio tests, lo and hi the profile 95% interval, odds; ame and pseudo_r2 None; separated: whether a
    plain logit would have no finite fit. link "mlogit": an outcome with 3 to ORDERED_MAX unordered values as a
    multinomial logit (anora.stats.mlogit, Stata's mlogit, its base the most frequent value): see _mlogit. link
    "clogit": a 0/1 outcome of a test with fixed effects as a conditional logit (anora.stats.clogit, Stata's clogit
    and xtlogit, fe): see _clogit. link "beta": shares strictly between 0 and 1 as a beta regression
    (anora.stats.betareg, Stata's betareg): see _beta. link "cloglog": a 0/1 outcome as a complementary log-log
    model (anora.stats.logit.fit_cloglog, Stata's cloglog), the probit's path (odds None, the average slope). For a 0/1
    outcome (logit, probit, cloglog), fit: how well the predicted probabilities fit it (anora.stats.classify: lroc's
    area, estat classification at 0.5, estat gof, group(10)); None for a share."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the logit refit is of an OLS test of a 0/1 outcome; this test is Poisson")
    d, _, _, b, V = _refit(ctx, s)
    n = d["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in d["X"]])
    yv = np.asarray(d["y"], dtype=np.float64)[:n]
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    if link not in ("logit", "probit", "ologit", "oprobit", "firth", "mlogit", "clogit", "beta", "cloglog"):
        raise ValueError("link: logit, probit, ologit, oprobit, firth, mlogit, clogit, beta or cloglog")
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    nt = len(terms)
    if link in ("ologit", "oprobit"):
        return _ordered(e, d, b, V, X, yv, cl, terms, link)
    if link == "mlogit":
        return _mlogit(e, d, b, V, X, yv, cl, terms)
    if link == "clogit":
        return _clogit(e, d, b, V, X, yv, cl, terms)
    if link == "beta":
        return _beta(e, d, b, V, X, yv, cl, terms)
    if not ((yv >= 0) & (yv <= 1)).all():
        raise ValueError(f"a {link} is of an outcome that is 0 or 1 in every unit" if link in ("probit", "cloglog")
                         else "a logit is of an outcome that is 0 or 1, or a share from 0 to 1, in every unit")
    frac = not np.isin(yv, (0.0, 1.0)).all()           # shares strictly between 0 and 1: a fractional logit
    if link == "firth":
        return _firth(e, d, b, V, X, yv, terms)
    if frac and link in ("probit", "cloglog"):
        raise ValueError(f"a {link} is of an outcome that is 0 or 1 in every unit; a share is refitted as a fractional logit")
    X, yv, cl, dropped = _flat_groups_out(X, yv, cl, nt)
    fit = {"probit": fit_probit, "cloglog": fit_cloglog}.get(link)
    r = (fit(X, yv, cl, robust=s.get("se") != "classical") if fit
         else fit_logit(X, yv, cl, robust=s.get("se") != "classical", frac=frac))
    bl, Vl = np.asarray(r["b"]), np.asarray(r["V"])
    rows = _beside(terms, b, V, bl, Vl, "lpm")
    for j, row in enumerate(rows, start=1):
        row.update(odds=None if fit else float(np.exp(bl[j])), ame=r["ame"][j], ame_se=r["ame_se"][j])
    from scipy.special import expit
    from scipy.stats import norm
    eta = X @ bl
    p = {"probit": lambda: norm.cdf(eta), "cloglog": lambda: -np.expm1(-np.exp(eta))}.get(link, lambda: expit(eta))()
    return {"id": e["id"], "unit": s["unit"], "n": len(yv), "dropped": dropped, "fe": bool(d.get("nFe")), "se": s.get("se"),
            "clustered": d["cl"] is not None, "share": float(np.mean(yv)), "terms": rows, "frac": frac, "link": link,
            "pseudo_r2": None if frac else 1 - r["ll"] / r["ll0"], "fit": None if frac else fit_stats(p, yv)}


def _firth(e: dict, d: dict, b, V, X, yv, terms: list[dict]) -> dict:
    """logit_of's Firth branch (link firth), on the test's refitted data: every unit kept (the estimates are finite)."""
    from anora.stats.logit import fit_firth, separated
    s = e["spec"]
    nt = len(terms)
    r = fit_firth(X, yv, range(1, 1 + nt))
    bl = np.asarray(r["b"])
    rows = _beside(terms, b, V, bl, np.asarray(r["V"]), "lpm")
    for j, (row, t) in enumerate(zip(rows, r["tests"], strict=True), start=1):
        row.update(p=t["p"], lo=t["lo"], hi=t["hi"], odds=float(np.exp(bl[j])), ame=None, ame_se=None)
    return {"id": e["id"], "unit": s["unit"], "n": len(yv), "dropped": 0, "fe": bool(d.get("nFe")), "se": s.get("se"),
            "clustered": False, "share": float(np.mean(yv)), "terms": rows, "frac": False, "link": "firth",
            "pseudo_r2": None, "separated": separated(X, yv)}


def _ordered(e: dict, d: dict, b, V, X, yv, cl, terms: list[dict], link: str) -> dict:
    """logit_of's ordered branch (link ologit or oprobit), on the test's refitted data."""
    s = e["spec"]
    m = len(np.unique(yv))
    if not 3 <= m <= ORDERED_MAX:
        raise ValueError(f"an ordered model is of an outcome with 3 to {ORDERED_MAX} ordered values; this one takes {m}"
                         + (": refit it as a logit or probit" if m == 2 else ""))
    nt = len(terms)
    dropped = 0
    while len(yv) and not (keep := _whole_groups(X, nt, yv == yv.min(), yv == yv.max())).all():
        # again until none is left: dropping groups can leave another all at the new lowest or highest value
        dropped += int((~keep).sum())
        X, yv, cl = _live_fe(X[keep], nt), yv[keep], None if cl is None else cl[keep]
    r = fit_ordered(X[:, 1:], yv, cl, robust=s.get("se") != "classical", link=link[1:])
    k = X.shape[1] - 1
    bo, Vo = np.r_[0.0, r["b"]], np.zeros((k + 1, k + 1))
    Vr = np.asarray(r["V"])
    Vo[1:, 1:] = Vr[:k, :k]                            # _beside skips the constant, which the ordered model has not
    rows = _beside(terms, b, V, bo, Vo, "lpm")
    for j, row in enumerate(rows):                     # ame_by: the average slope of each value's chance, per value
        row.update(odds=float(np.exp(row["b"])) if link == "ologit" else None, ame=None, ame_se=None,
                   ame_by=[{"ame": a, "se": e} for a, e in zip(r["ame"][j], r["ame_se"][j], strict=True)])
    bt = None
    if link == "ologit":                               # the parallel-lines test is of the ordered logit
        try:
            bt = brant(X[:, 1:], yv)
        except ValueError as x:
            bt = {"error": str(x)}
        for j, row in enumerate(rows):
            row["brant"] = bt["cols"][j] if "cols" in bt else None
        bt = {"error": bt["error"]} if "error" in bt else {"joint": bt["joint"], "fe": k > nt}
    lv = r["levels"]
    cuts = [{"below": lv[j], "above": lv[j + 1], "cut": c, "se": float(np.sqrt(max(Vr[k + j, k + j], 0.0)))}
            for j, c in enumerate(r["cuts"])]
    return {"id": e["id"], "unit": s["unit"], "n": len(yv), "dropped": dropped, "fe": bool(d.get("nFe")), "se": s.get("se"),
            "clustered": d["cl"] is not None, "share": None, "terms": rows, "frac": False, "link": link,
            "pseudo_r2": 1 - r["ll"] / r["ll0"], "cuts": cuts, "levels": lv, "counts": r["counts"], "brant": bt}

def _beta(e: dict, d: dict, b, V, X, yv, cl, terms: list[dict]) -> dict:
    """logit_of's beta-regression branch (link beta), on the test's refitted data with its fixed effects as dummies:
    the mean share expit(X b) and one precision phi (the share's variance mu (1 - mu) / (1 + phi)). Each term's linear
    coefficient beside the beta's, odds exp(b) (the ratio of the odds of the mean share) and the average slope of the
    mean share (margins, dydx) with its SE; phi and its SE on the log scale. Standard errors as the test's:
    classical the inverse information (Stata's default), else robust or clustered."""
    from anora.stats.betareg import fit_beta
    s = e["spec"]
    nt = len(terms)
    r = fit_beta(X, yv, cl, robust=s.get("se") != "classical", ame_cols=range(1, 1 + nt))
    rows = _beside(terms, b, V, np.asarray(r["b"]), np.asarray(r["V"]), "lpm")
    for j, row in enumerate(rows):
        row.update(odds=float(np.exp(row["b"])), ame=r["ame"][j], ame_se=r["ame_se"][j])
    return {"id": e["id"], "unit": s["unit"], "n": len(yv), "dropped": 0, "fe": bool(d.get("nFe")), "se": s.get("se"),
            "clustered": cl is not None, "share": float(np.mean(yv)), "terms": rows, "frac": True, "link": "beta",
            "pseudo_r2": None, "phi": r["phi"], "se_ln_phi": r["se_ln_phi"]}


def _clogit(e: dict, d: dict, b, V, X, yv, cl, terms: list[dict]) -> dict:
    """logit_of's conditional branch (link clogit), on the test's refitted data: each fixed-effect group's
    likelihood conditioned on its number of 1s, so the groups' intercepts drop out (no incidental-parameter bias
    when groups are small); the groups all 0 or all 1 left out (dropped). Standard errors: classical the inverse
    information; robust the sandwich over groups (Stata's clogit, vce(robust)); clustered over the test's clusters,
    which must nest the groups. odds exp(b); ame and pseudo_r2 None (no intercepts, so no probabilities)."""
    from anora.stats.clogit import fit_clogit
    s = e["spec"]
    nt = len(terms)
    if X.shape[1] <= 1 + nt:
        raise ValueError("a conditional logit is of a test with fixed effects (its groups); this test has none")
    if not np.isin(yv, (0.0, 1.0)).all():
        raise ValueError("a conditional logit is of an outcome that is 0 or 1 in every unit")
    r = fit_clogit(X[:, 1:1 + nt], yv, _fe_group(X, nt), cl, robust=s.get("se") != "classical")
    bc, Vc = np.r_[0.0, r["b"]], np.zeros((nt + 1, nt + 1))
    Vc[1:, 1:] = r["V"]                                # _beside skips the constant, which the conditional logit has not
    rows = _beside(terms, b, V, bc, Vc, "lpm")
    for row in rows:
        row.update(odds=float(np.exp(row["b"])), ame=None, ame_se=None)
    return {"id": e["id"], "unit": s["unit"], "n": r["n"], "dropped": r["dropped"], "fe": True, "se": s.get("se"),
            "clustered": cl is not None, "share": float(np.mean(yv)), "terms": rows, "frac": False, "link": "clogit",
            "pseudo_r2": None, "groups": r["groups"]}


def _mlogit(e: dict, d: dict, b, V, X, yv, cl, terms: list[dict]) -> dict:
    """logit_of's multinomial branch (link mlogit), on the test's refitted data. Each term's row: the OLS coefficient
    (b_lpm, se_lpm); by: per value but the base, b, se, p and the relative-risk ratio exp(b) (Stata's mlogit, rrr);
    joint: the Wald test that the term's coefficients are 0 in every equation (Stata's test x after mlogit), chi2
    with J - 1 df, None where their covariance is singular (clustered, fewer clusters than values); ame_by: per value, the average slope of its chance and its SE (margins, dydx(x)
    predict(outcome(#))). b, se, p, odds and ame None (no one coefficient). With fixed effects every group must have
    units at every value, else that group's intercept for the missing value runs off: ValueError then."""
    from scipy.stats import chi2, norm

    from anora.stats.mlogit import fit_mlogit
    s = e["spec"]
    m = len(np.unique(yv))
    if not 3 <= m <= ORDERED_MAX:
        raise ValueError(f"a multinomial logit is of an outcome with 3 to {ORDERED_MAX} values; this one takes {m}"
                         + (": refit it as a logit or probit" if m == 2 else ""))
    nt = len(terms)
    if X.shape[1] > 1 + nt:                            # with fixed effects: units at every value in every group
        g = _fe_group(X, nt)
        _, vi = np.unique(yv, return_inverse=True)
        seen = np.zeros((X.shape[1], m), dtype=bool)
        seen[g, vi] = True
        short = int((~seen[np.unique(g)]).any(axis=1).sum())
        if short:
            raise ValueError(f"with fixed effects, a multinomial logit needs units at every value in every group; "
                             f"{short} of {len(np.unique(g))} groups lack one (their intercept for it would run off): "
                             "refit the test without fixed effects")
    r = fit_mlogit(X, yv, cl, robust=s.get("se") != "classical", ame_cols=range(1, 1 + nt))
    lv, base = r["levels"], r["base"]
    rest = [j for j in range(m) if j != base]
    B, Vr, k = np.asarray(r["B"]), np.asarray(r["V"]), X.shape[1]
    rows = []
    for c, t in enumerate(terms, start=1):
        idx = [a * k + c for a in range(m - 1)]        # the term's coefficient in each equation (Stata's e(b) order)
        bc, Vc = B[rest, c], Vr[np.ix_(idx, idx)]
        se = np.sqrt(np.maximum(np.diag(Vc), 0.0))
        # with fewer clusters than values the block has rank under J - 1 (V's rank is at most G - 1): no joint test
        full = (se > 0).all() and (ev := np.linalg.eigvalsh(Vc / np.outer(se, se)))[0] > 1e-10 * ev[-1]
        stat = float(bc @ np.linalg.solve(Vc, bc)) if full else None
        rows.append({**t, "b_lpm": float(b[c]), "se_lpm": float(np.sqrt(max(V[c, c], 0.0))), "b": None, "se": None,
                     "p": None, "odds": None, "ame": None, "ame_se": None,
                     "by": [{"value": lv[j], "b": float(bj), "se": float(sj), "rrr": float(np.exp(bj)),
                             "p": float(2 * norm.sf(abs(bj) / sj)) if sj > 0 else None}
                            for j, bj, sj in zip(rest, bc, se, strict=True)],
                     "joint": None if stat is None else {"stat": stat, "df": m - 1, "p": float(chi2.sf(stat, m - 1))},
                     "ame_by": [{"ame": r["ame"][j][c - 1], "se": r["ame_se"][j][c - 1]} for j in range(m)]})
    return {"id": e["id"], "unit": s["unit"], "n": len(yv), "dropped": 0, "fe": bool(d.get("nFe")), "se": s.get("se"),
            "clustered": d["cl"] is not None, "share": None, "terms": rows, "frac": False, "link": "mlogit",
            "pseudo_r2": 1 - r["ll"] / r["ll0"], "levels": lv, "counts": r["counts"], "base": lv[base]}


def tobit_of(ctx: Context, e: dict, limits: str = "lower") -> dict:
    """An OLS test refitted as a Tobit model (anora.stats.tobit; Stata's tobit y x, ll [ul], R's survreg), the
    outcome censored at its lowest value in the sample (limits "lower"), its highest ("upper") or both, with the same
    variables, fixed effects (as dummies) and kind of standard errors: each term's OLS coefficient beside the
    latent one and its average slope of E[y | x] (margins, dydx(*) predict(ystar(L, U))), sigma, and how many units
    sit at each limit; p from t with n - k or G - 1 degrees of freedom, as Stata's tobit. With fixed effects, the
    groups whose units all sit at one limit are left out (dropped says how many units). Not logged. ValueError for
    a Poisson test, bad limits, fewer than two units at a limit, or a fit that fails."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the Tobit refit is of an OLS test; this test is Poisson")
    if limits not in ("lower", "upper", "both"):
        raise ValueError("limits: lower (censored at the lowest value), upper (at the highest) or both")
    d, _, _, b, V = _refit(ctx, s)
    n = d["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in d["X"]])
    yv = np.asarray(d["y"], dtype=np.float64)[:n]
    lower = float(yv.min()) if limits in ("lower", "both") else None
    upper = float(yv.max()) if limits in ("upper", "both") else None
    for side, v in (("lowest", lower), ("highest", upper)):
        if v is not None and int((yv == v).sum()) < 2:
            raise ValueError(f"one unit has the {side} value ({v:g}), so nothing piles up there to be censored")
    nt = len(s["x"]) + len(s["c"])
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    keep = _whole_groups(X, nt, *[yv == v for v in (lower, upper) if v is not None])
    dropped = int((~keep).sum())
    if dropped:                                        # a fixed-effect group all at one limit: its dummy runs off
        if not keep.any():
            raise ValueError("every fixed-effect group lies wholly at a limit")
        X, yv, cl = _live_fe(X[keep], nt), yv[keep], None if cl is None else cl[keep]
    r = fit_tobit(X, yv, lower, upper, cl, robust=s.get("se") != "classical")
    df = (len(np.unique(cl)) - 1) if cl is not None else len(yv) - X.shape[1]   # G - 1 or n - k, as Stata's tobit
    bt, Vt = np.asarray(r["b"]), np.asarray(r["V"])
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    rows = _beside(terms, b, V, bt, Vt, "ols", df)
    for j, row in enumerate(rows, start=1):
        row.update(ame=r["ame"][j], ame_se=r["ame_se"][j])
    return {"id": e["id"], "unit": s["unit"], "n": len(yv), "dropped": dropped, "df": df, "fe": bool(d.get("nFe")),
            "se": s.get("se"),
            "clustered": d["cl"] is not None, "lower": lower, "upper": upper, "n_lower": r["n_lower"],
            "n_upper": r["n_upper"], "sigma": r["sigma"], "se_sigma": r["se_sigma"], "p_between": r["p_between"],
            "terms": rows}


HUBER_LOW = 5                                          # the most downweighted units listed


def jackknife_of(ctx: Context, e: dict) -> dict:
    """An OLS test's jackknife standard errors (anora.stats.jackknife): CV3 over its clusters when clustered
    (MacKinnon, Nielsen and Webb 2023; Stata's summclust), with each coefficient's lowest and highest value when one
    cluster is left out, else HC3 (vce(hc3)); p from t with G - 1 or n - k degrees of freedom. A Poisson test's is
    CV3 over its clusters (sandwich::vcovJK of a glm), p from t with G - 1. A clustered OLS test also gets CR2
    (anora.stats.cr2; clubSandwich's vcovCR "CR2") with each coefficient's Bell-McCaffrey degrees of freedom and p.
    Beside the test's own standard errors. Not logged. ValueError for an unclustered Poisson test or one it cannot refit."""
    from scipy.stats import t as tdist
    s = e["spec"]
    d, pois, _, b, V = _refit(ctx, s)
    n = d["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in d["X"]])
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    yv = np.asarray(d["y"], dtype=np.float64)[:n]
    if pois:
        r = jackknife_poisson(X, yv, None if d["off"] is None else np.asarray(d["off"], dtype=np.float64)[:n], cl, b)
    else:
        r = jackknife(X, yv, cl)
    Vj, df = r["V"], r["df"]
    c2 = cr2(X, yv, cl) if cl is not None and not pois else None
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    rows = []
    for j, t in enumerate(terms, start=1):
        se = float(np.sqrt(max(Vj[j, j], 0.0)))
        row = {**t, "b": float(b[j]), "se_test": float(np.sqrt(max(V[j, j], 0.0))), "se": se,
               "p": float(2 * tdist.sf(abs(b[j] / se), df)) if se > 0 else None}
        if r["b_minus"] is not None:
            row["lo_g"], row["hi_g"] = float(r["b_minus"][:, j].min()), float(r["b_minus"][:, j].max())
        if c2 is not None:
            s2, df2 = float(np.sqrt(max(c2["V"][j, j], 0.0))), c2["df"][j]
            row.update(se_cr2=s2, df_cr2=df2, p_cr2=float(2 * tdist.sf(abs(b[j] / s2), df2)) if s2 > 0 else None)
        rows.append(row)
    return {"id": e["id"], "unit": s["unit"], "n": n, "fe": bool(d.get("nFe")), "se": s.get("se"), "model": s["model"],
            "kind": "CV3" if cl is not None else "HC3", "G": r["G"], "df": int(df), "terms": rows}


def huber_of(ctx: Context, e: dict) -> dict:
    """An OLS test refitted by Huber's M-estimator (anora.stats.huber; statsmodels' RLM, R's MASS::rlm with Huber's
    psi) with its variables and fixed effects: each term's OLS coefficient and the test's own standard error beside
    the robust coefficient with Huber's H1 standard error (independent errors), how many units got a weight under
    1, and the most downweighted; units alone in their fixed-effect group are left out (reghdfe's singletons). Not logged. ValueError for a Poisson test or a fit that fails."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the robust (Huber) refit is of an OLS test; this test is Poisson")
    d, _, _, b, V = _refit(ctx, s)
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    nt, n = len(terms), d["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in d["X"][:1 + nt]])
    groups = None
    if len(d["X"]) > 1 + nt:                           # fixed-effect dummies: swept out by group, the base group 0
        groups = np.zeros(n, dtype=np.int64)
        for j, c in enumerate(d["X"][1 + nt:], start=1):
            groups[np.asarray(c)[:n] == 1] = j
    r = fit_huber(X, np.asarray(d["y"], dtype=np.float64)[:n], groups=groups)
    bh = np.array([np.nan if v is None else v for v in r["b"]])
    Vh = np.array([[np.nan if v is None else v for v in row] for row in r["V"]])
    w = np.asarray(r["weights"])
    rows = _beside(terms, b, V, bh, Vh, "ols")
    tab = ctx.tables[s["unit"]]
    idx = [int(i) for i, k in zip(d["idx"], r["keep"], strict=True) if k]
    low = [{"id": tab.ids[idx[i]], "name": tab.names[idx[i]], "w": float(w[i])}
           for i in np.argsort(w, kind="stable")[:HUBER_LOW] if w[i] < 1]
    return {"id": e["id"], "unit": s["unit"], "n": len(idx), "singletons": n - len(idx), "fe": bool(d.get("nFe")),
            "se": s.get("se"), "terms": rows, "scale": r["scale"], "down": int((w < 1).sum()), "low": low}


def gamma_of(ctx: Context, e: dict) -> dict:
    """An OLS test of an outcome above 0 refitted as a gamma GLM with a log link (anora.stats.gamma; Stata's glm,
    family(gamma) link(log), R's glm(family = Gamma("log"))) with its variables, fixed effects (as dummies) and kind
    of standard errors (classical: Stata's default, the observed information times Pearson's dispersion): each term's
    OLS coefficient beside the gamma's, exp(b) (the ratio of the expected outcome per unit of the variable) and the
    average slope of the expected outcome (margins, dydx(x)) with its delta-method SE, comparable to OLS's; phi,
    Pearson's dispersion (the squared coefficient of variation the model assumes for every unit). Not logged.
    ValueError for a Poisson test, an outcome not above 0, collinear columns or one cluster."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the gamma refit is of an OLS test; this test is Poisson")
    d, _, _, b, V = _refit(ctx, s)
    n = d["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in d["X"]])
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    nt = len(terms)
    r = fit_gamma(X, np.asarray(d["y"], dtype=np.float64)[:n], cl, robust=s.get("se") != "classical",
                  ame_cols=range(1, 1 + nt))
    rows = _beside(terms, b, V, np.asarray(r["b"]), np.asarray(r["V"]), "ols")
    for j, row in enumerate(rows):
        row.update(ratio=float(np.exp(row["b"])), ame=r["ame"][j], ame_se=r["ame_se"][j])
    return {"id": e["id"], "unit": s["unit"], "n": n, "fe": bool(d.get("nFe")), "se": s.get("se"),
            "clustered": cl is not None, "terms": rows, "phi": r["phi"], "mean": r["mean_mu"]}


def ppml_of(ctx: Context, e: dict) -> dict:
    """An OLS test refitted by Poisson pseudo-maximum likelihood (anora.stats.ppml; Santos Silva and Tenreyro 2006,
    Stata's poisson, vce(robust) and ppmlhdfe) on its outcome untransformed: E[y] = exp(X b) with the same variables
    and fixed effects (as dummies), the 0s entering as they are (no 1 added before a log), and b reads as a log outcome's
    coefficient does
    (exp(b) the ratio of the expected outcome per unit of the variable). Always the sandwich, clustered as the test
    is. Units whose 0 the variables predict exactly are left out first, as ppmlhdfe does (a fixed-effect group whose
    outcome is 0 throughout, say), and the dummies left empty with them. Each term's OLS coefficient (on the test's own
    outcome, transformed or not: y_tf) beside the PPML's, exp(b) and the average slope of the expected outcome
    (margins, dydx) with its SE. Not logged. ValueError for a Poisson test, a negative outcome, collinear columns
    (a variable constant once the separated units are out) or one cluster."""
    from anora.stats.ppml import fit_ppml, separated_rows
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the PPML refit is of an OLS test; this test is already Poisson")
    _, _, _, b, V = _refit(ctx, s)                     # the test's own coefficients, shown beside
    d = _data(ctx, {**s, "y": {**s["y"], "tf": "none"}})
    n = d["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in d["X"]])
    y = np.asarray(d["y"], dtype=np.float64)[:n]
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    if (y < 0).any():
        raise ValueError("PPML is of an outcome 0 or above; this one has negative values")
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    nt = len(terms)
    out = separated_rows(X, y)
    X, y, cl = _live_fe(X[~out], nt), y[~out], None if cl is None else cl[~out]
    if gone := [term_name(ctx, t["key"], t["tf"]) for j, t in enumerate(terms, start=1) if np.ptp(X[:, j]) == 0]:
        raise ValueError(f"{', '.join(gone)} takes one value once the {int(out.sum())} units whose 0 the variables "
                         "predict exactly are left out, so PPML cannot estimate it")
    r = fit_ppml(X, y, cl, ame_cols=range(1, 1 + nt))
    rows = _beside(terms, b, V, np.asarray(r["b"]), np.asarray(r["V"]), "ols")
    for j, row in enumerate(rows):
        row.update(ratio=float(np.exp(row["b"])), ame=r["ame"][j], ame_se=r["ame_se"][j])
    return {"id": e["id"], "unit": s["unit"], "n": len(y), "dropped": int(out.sum()), "zeros": int((y == 0).sum()),
            "fe": bool(d.get("nFe")), "clustered": cl is not None, "y_tf": s["y"]["tf"], "terms": rows,
            "mean": r["mean_mu"]}


def zip_of(ctx: Context, e: dict, inflate: str = "cons", dist: str = "poisson") -> dict:
    """A Poisson test refitted as zero-inflated Poisson (anora.stats.zeroinfl) with the same variables, exposure,
    fixed effects and kind of standard errors, the inflation's logit a constant (inflate "cons", Stata's zip ...
    inflate(_cons)) or on the test's variables too ("vars", inflate(varlist); not the fixed effects): each term's
    Poisson and ZIP coefficient, the share of excess zeros pi (the average over units) with its 95% interval when
    constant, each term's inflation coefficient when not, the zeros observed and predicted by each model, and both
    AICs. dist "negbin": the counts negative binomial (NB2) instead (anora.stats.zeroinfl.fit_zinb, Stata's zinb), with
    alpha and its SE, nbreg's AIC (aic_nb) and zeros. Not logged. ValueError for an OLS test, a bad inflate or dist, or
    a fit that fails."""
    from scipy.stats import norm

    from anora.stats.zeroinfl import fit_zinb
    s = e["spec"]
    if s["model"] != "poisson":
        raise ValueError("the zero-inflated refit is of a Poisson test; this test is OLS")
    if inflate not in ("cons", "vars"):
        raise ValueError("inflate: cons (a constant) or vars (the test's variables)")
    if dist not in ("poisson", "negbin"):
        raise ValueError("dist: poisson or negbin")
    d, _, _, b, V = _refit(ctx, s)
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    off = None if d["off"] is None else np.asarray(d["off"], dtype=np.float64)
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    Z = X[:, :len(terms) + 1] if inflate == "vars" else None   # the constant and the terms come first in X
    r = (fit_zinb if dist == "negbin" else fit_zip)(X, d["y"], b, off, d["cl"], Z=Z)
    bz, Vz = np.asarray(r["b"]), np.asarray(r["V"])
    g, Vg = np.atleast_1d(r["g"]), np.asarray(r["Vg"])

    def zp(v, var):
        """(SE, two-sided normal p) of coefficient v with variance var; p None when the SE is 0."""
        se = float(np.sqrt(max(var, 0.0)))
        return se, (float(2 * norm.sf(abs(v / se))) if se > 0 else None)
    rows = []
    for j, t in enumerate(terms, start=1):
        se_z, p_z = zp(bz[j], Vz[j, j])
        rows.append({**t, "b_poisson": float(b[j]), "se_poisson": float(np.sqrt(max(V[j, j], 0.0))),
                     "b": float(bz[j]), "se": se_z, "p": p_z})
        if Z is not None:
            rows[-1]["g"] = float(g[j])
            rows[-1]["se_g"], rows[-1]["p_g"] = zp(g[j], Vg[j, j])
    k, m = X.shape[1], len(g)
    lo = hi = None
    if Z is None:
        sg = r["se_pi"] / (r["pi"] * (1 - r["pi"]))     # the interval on the logit scale, mapped back
        lo, hi = (float(1 / (1 + np.exp(-(g[0] + z * 1.959963984540054 * sg)))) for z in (-1, 1))
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "fe": bool(d.get("nFe")), "clustered": d["cl"] is not None,
            "inflate": inflate, "dist": dist, "terms": rows, "pi": r["pi"], "pi_lo": lo, "pi_hi": hi, "zeros": r["zeros"],
            "aic_poisson": -2 * r["ll_poisson"] + 2 * k, "aic": -2 * r["ll"] + 2 * (k + m + (dist == "negbin")),
            "alpha": r.get("alpha"), "se_alpha": r.get("se_alpha"),
            "aic_nb": None if r.get("ll_nb") is None else -2 * r["ll_nb"] + 2 * (k + 1)}


def negbin_of(ctx: Context, e: dict) -> dict:
    """A Poisson test refitted as negative binomial (NB2; anora.stats.negbin, Stata's nbreg, R's MASS::glm.nb), with
    the same variables, exposure, fixed effects and kind of standard errors (robust or clustered): each term's
    Poisson and NB2 coefficient, alpha, the LR test of alpha = 0, and both AICs. Not logged. ValueError for an OLS
    test or a fit that fails."""
    s = e["spec"]
    if s["model"] != "poisson":
        raise ValueError("the negative binomial refit is of a Poisson test; this test is OLS")
    d, _, _, b, V = _refit(ctx, s)
    X = np.column_stack([np.asarray(c, dtype=np.float64) for c in d["X"]])
    off = None if d["off"] is None else np.asarray(d["off"], dtype=np.float64)
    r = fit_nb2(X, d["y"], b, off, d["cl"])
    bn, Vn = np.asarray(r["b"]), np.asarray(r["V"])
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    rows = _beside(terms, b, V, bn, Vn, "poisson")
    k = X.shape[1]
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "fe": bool(d.get("nFe")), "clustered": d["cl"] is not None,
            "terms": rows, "alpha": r["alpha"], "se_alpha": r["se_alpha"], "lr": r["lr"],
            "aic_poisson": -2 * r["ll_poisson"] + 2 * k, "aic": -2 * r["ll"] + 2 * (k + 1)}


INTERACTION_AT = (0.1, 0.25, 0.5, 0.75, 0.9)


IV_MAX = 5                                             # excluded instruments at most


def iv_of(ctx: Context, e: dict, x: int, z: list[str]) -> dict:
    """An OLS test refitted by two-stage least squares (anora.stats.iv; Stata's ivregress 2sls ..., small, R's
    fixest), its explanatory variable x (an index over them) instrumented by the variables z (keys, untransformed, at
    the test's unit; not in the test), the other terms and fixed effects exogenous, under the test's own kind of
    standard errors: each term's OLS coefficient beside the 2SLS one, the first stage's F of the instruments with
    their coefficients (OLS on the same units: the test's own when no unit is missing an instrument), the
    endogeneity test, Sargan's test when there is more than one instrument, and the
    Anderson-Rubin test of 0 (with one instrument its 95% set, valid however weak the instrument). Units
    missing an instrument are left out (n says how many remain). Not logged. ValueError for a Poisson test, a bad x
    or z, or a fit that fails."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("two-stage least squares is of an OLS test; this test is Poisson")
    if not 0 <= x < len(s["x"]):
        raise ValueError(f"x: one of the test's explanatory variables, numbered 0 to {len(s['x']) - 1}")
    if not 1 <= len(z) <= IV_MAX or len(set(z)) != len(z):
        raise ValueError(f"z: 1 to {IV_MAX} different instruments")
    s2 = _plus(ctx, s, z, "the instruments")
    d0, _, _, b, V = _refit(ctx, s)
    d = cj_data(ctx, s2, s["unit"])
    if "error" in d:
        raise ValueError(d["error"])
    n = d["n"]
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    nt, m = len(terms), len(z)
    cols = [np.asarray(c, dtype=np.float64)[:n] for c in d["X"]]    # [const, terms (nt), z (m), FE dummies]
    Zx = np.column_stack(cols[1 + nt:1 + nt + m])
    X = np.column_stack(cols[:1 + nt] + cols[1 + nt + m:])
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    if n - X.shape[1] < ctx.min_df:
        raise ValueError(f"{n} units leave {n - X.shape[1]} residual degrees of freedom, fewer than {ctx.min_df}")
    yv = np.asarray(d["y"], dtype=np.float64)[:n]
    r = fit_2sls(yv, X, 1 + x, Zx, cl, s.get("se"))
    bi, Vi = np.asarray(r["b"]), np.asarray(r["V"])
    if n != d0["n"]:                                   # OLS on the 2SLS sample (and its z-scores), not the test's
        from anora.stats.iv import _ols
        b, V, _, _ = _ols(yv, X, cl, s.get("se"))
    rows = [{**t, "endogenous": j == x, "b_ols": float(b[j + 1]), "se_ols": float(np.sqrt(max(V[j + 1, j + 1], 0.0))),
             "b": float(bi[j + 1]), "se": float(np.sqrt(max(Vi[j + 1, j + 1], 0.0))), "p": r["p"][j + 1]}
            for j, t in enumerate(terms)]
    first = {**r["first"], "z": [{"key": k, "b": bz, "se": sz} for k, bz, sz in
                                 zip(z, r["first"]["b"], r["first"]["se"], strict=True)]}
    del first["b"], first["se"]
    return {"id": e["id"], "unit": s["unit"], "n": n, "n_test": d0["n"], "fe": bool(d.get("nFe")),
            "se": s.get("se"), "clustered": cl is not None, "x": x, "df": r["df"], "terms": rows, "first": first,
            "endog": r["endog"], "sargan": r["sargan"], "ar": r["ar"]}


def weighted_of(ctx: Context, e: dict, by: str) -> dict:
    """An OLS test refitted by weighted least squares, each unit weighted by the variable by (a key, untransformed, at
    the test's unit, not in the test), as Stata's regress ... [aweight = by] and R's lm(weights = by), under the
    test's own kind of standard errors (Stata's: the scale of the weights does not matter): each term's coefficient
    beside the unweighted one, and Kish's effective number of units (sum w)^2 / sum w^2. Units missing the weight are
    left out (n says how many remain). Not logged. ValueError for a Poisson test, a weight in the test or not
    positive everywhere, or a fit that fails."""

    from anora.stats.iv import _ols
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("weighted least squares is of an OLS test; this test is Poisson")
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    if by in {t["key"] for t in terms} | {s["y"]["key"]}:
        raise ValueError("the weight: a variable not in the test")
    s2 = _plus(ctx, s, [by], "the weight")
    d0, _, _, b, V = _refit(ctx, s)
    raw = ctx.tables[s["unit"]].columns.get(by)
    seen = {float(raw[i]) for i in d0["idx"] if raw is not None and raw[i] is not None and math.isfinite(float(raw[i]))}
    if len(seen) == 1:
        raise ValueError("the weight is the same at every unit in the test, so the weighted fit is the test itself")
    d = cj_data(ctx, s2, s["unit"])
    if "error" in d:
        raise ValueError(d["error"])
    n, nt = d["n"], len(terms)
    cols = [np.asarray(c, dtype=np.float64)[:n] for c in d["X"]]
    w = cols[1 + nt]                                   # [const, terms (nt), weight, FE dummies]
    if (w <= 0).any():
        raise ValueError(f"the weight is zero or negative at {int((w <= 0).sum()):,} units; it must be positive")
    X = np.column_stack(cols[:1 + nt] + cols[2 + nt:])
    if n - X.shape[1] < ctx.min_df:
        raise ValueError(f"{n} units leave {n - X.shape[1]} residual degrees of freedom, fewer than {ctx.min_df}")
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    yv = np.asarray(d["y"], dtype=np.float64)[:n]
    r = np.sqrt(w)                                     # WLS as OLS on rows scaled by sqrt(w)
    try:
        bw, Vw, _, df = _ols(yv * r, X * r[:, None], cl, s.get("se"))
        if n != d0["n"]:                               # OLS on the weighted fit's units, not the test's
            b, V, _, _ = _ols(yv, X, cl, s.get("se"))
    except np.linalg.LinAlgError:
        raise ValueError("the weighted fit is singular") from None
    rows = _beside(terms, b, V, bw, Vw, "ols", df)
    return {"id": e["id"], "unit": s["unit"], "by": by, "n": n, "n_test": d0["n"], "fe": bool(d.get("nFe")),
            "se": s.get("se"), "clustered": cl is not None, "df": int(df), "n_eff": float(w.sum() ** 2 / (w @ w)),
            "w_ratio": float(w.max() / w.min()), "terms": rows}


def interaction_of(ctx: Context, e: dict, x: int, m: int) -> dict:
    """Test e refitted with the product of two of its terms (x and m, indices over its explanatory variables then
    its controls), as Stata's c.x##c.m: the product's coefficient with its test, and x's slope where m is at its
    10th to 90th percentiles in the sample (linear interpolation, R's type 7; margins, dydx(x) at(m = ...) at those
    values), under the test's own standard errors;
    for Poisson the slope is of the log mean. Not logged. ValueError for a bad pair or a fit that fails."""
    from scipy.stats import norm
    from scipy.stats import t as t_dist
    s = e["spec"]
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    if not (0 <= x < len(terms) and 0 <= m < len(terms)) or x == m:
        raise ValueError(f"choose two different terms, numbered 0 to {len(terms) - 1}")

    def product(d):
        """The x * m column, appended by _refit after the FE dummies (so it is b's last)."""
        n = d["n"]
        return [np.asarray(d["X"][1 + x], dtype=np.float64)[:n] * np.asarray(d["X"][1 + m], dtype=np.float64)[:n]]

    d, pois, F, b, V = _refit(ctx, s, product)
    n = d["n"]
    k = len(b)
    few = n - k < ctx.min_df
    df = None if pois else F["dfP"]

    def test(c):
        """The combination c'b with its SE, statistic, p and 95% interval (None when df are too few)."""
        est = float(c @ b)
        se = float(np.sqrt(max(c @ V @ c, 0.0)))
        if few or se == 0:
            return {"est": est, "se": se, "stat": None, "p": None, "lo": None, "hi": None}
        st = est / se
        q = 1.959963984540054 if pois else float(t_dist.ppf(0.975, df))
        p = float(2 * (norm.sf(abs(st)) if pois else t_dist.sf(abs(st), df)))
        return {"est": est, "se": se, "stat": st, "p": p, "lo": est - q * se, "hi": est + q * se}

    last = np.zeros(k)
    last[-1] = 1.0
    mv = np.asarray(d["X"][1 + m], dtype=np.float64)[:n]
    at = []
    for q, v in zip(INTERACTION_AT, np.quantile(mv, INTERACTION_AT), strict=True):
        c = np.zeros(k)
        c[1 + x], c[-1] = 1.0, float(v)                # x's slope at m = v: b_x + b_xm * v
        at.append({"q": q, "m": float(v), **test(c)})
    return {"id": e["id"], "unit": s["unit"], "n": n, "model": s["model"], "df": df, "few": few,
            "x": {**terms[x], "i": x}, "m": {**terms[m], "i": m}, "product": test(last), "at": at}


SPLINE_POINTS = 50


def spline_of(ctx: Context, e: dict, x: int = 0, knots: int = 4) -> dict:
    """Test e refitted with its x-th explanatory variable as a restricted cubic spline (anora.stats.spline, the
    basis of rms's rcs) with knots where rms's rcs puts them in the sample (knots_for), every other term as in the
    test: Wald tests under the test's own covariance that the k - 2 nonlinear terms are all 0 (the relation is
    linear: rms's anova "Nonlinear") and that every spline term is (no association), F after OLS, chi2 after
    Poisson; and the fitted curve relative to the variable's median (for Poisson, the ratio of expected counts)
    with a 95% band (delta method), beside the test's own straight line. Not logged. ValueError for a bad x or
    knots, too few distinct values, or a fit that fails."""
    from scipy.stats import chi2
    from scipy.stats import f as f_dist
    from scipy.stats import t as t_dist
    s = e["spec"]
    if not 0 <= x < len(s["x"]):
        raise ValueError(f"x: one of the test's explanatory variables, numbered 0 to {len(s['x']) - 1}")
    t: list[float] = []

    def terms(d):
        """The k - 2 nonlinear spline columns of x (its own column is the linear term); records the knots in t."""
        v = np.asarray(d["X"][1 + x], dtype=np.float64)[:d["n"]]
        t.extend(knots_for(v, knots))
        return list(rcs_terms(v, t).T)

    d, pois, F, b, V = _refit(ctx, s, terms)
    _, _, _, b0, _ = _refit(ctx, s)                    # the test as fitted, for its straight line
    n, k = d["n"], len(b)
    q = knots - 2
    few = n - k < ctx.min_df
    df = None if pois else F["dfP"]

    def wald(j):
        """Wald test that b[j] are all 0: chi2 after Poisson, F after OLS; None when df are too few or V[j, j] singular."""
        Vs = V[np.ix_(j, j)]
        if few or np.linalg.matrix_rank(Vs) < len(j):
            return {"stat": None, "df": [len(j)] if pois else [len(j), df], "p": None}
        w = float(b[j] @ np.linalg.solve(Vs, b[j]))
        st = w if pois else w / len(j)
        return {"stat": st, "df": [len(j)] if pois else [len(j), df],
                "p": float(chi2.sf(st, len(j)) if pois else f_dist.sf(st, len(j), df))}

    nl = list(range(k - q, k))                         # the nonlinear columns come last (after the FE dummies)
    v = np.asarray(d["X"][1 + x], dtype=np.float64)[:n]
    med = float(np.median(v))
    grid = np.linspace(float(v.min()), float(v.max()), SPLINE_POINTS)
    B, Bm = rcs_terms(grid, t), rcs_terms([med], t)[0]
    z = None if few else 1.959963984540054 if pois else float(t_dist.ppf(0.975, df))
    rows = []
    for g, Bg in zip(grid, B, strict=True):
        c = np.zeros(k)
        c[1 + x], c[nl] = g - med, Bg - Bm
        est, se = float(c @ b), float(np.sqrt(max(c @ V @ c, 0.0)))
        lo, hi = (None, None) if z is None else (est - z * se, est + z * se)
        lin = float(b0[1 + x] * (g - med))
        if pois:
            est, lin = math.exp(est), math.exp(lin)
            lo, hi = (None, None) if lo is None or hi > 700 else (math.exp(lo), math.exp(hi))   # past exp(700): no band
        rows.append({"x": float(g), "y": est, "lo": lo, "hi": hi, "linear": lin})
    w = s["x"][x]
    return {"id": e["id"], "unit": s["unit"], "n": n, "model": s["model"], "key": w["key"], "tf": w["tf"], "x": x,
            "knots": t, "median": med, "few": few, "nonlinear": wald(nl), "overall": wald([1 + x, *nl]),
            "rows": rows}


def joint_of(ctx: Context, e: dict, pick) -> dict:
    """A joint Wald test that test e's coefficients at pick (indices over its explanatory variables then its
    controls) are all 0, under the test's own covariance: Stata's test (F(q, df) after OLS, chi2(q) after Poisson).
    Not logged. ValueError for fewer than two or repeated or unknown indices, or a test that cannot be refitted."""
    from scipy.stats import chi2
    from scipy.stats import f as f_dist
    s = e["spec"]
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    if not isinstance(pick, (list, tuple)) or not all(isinstance(i, (int, np.integer)) for i in pick):
        raise ValueError(f"choose two or more different terms, numbered 0 to {len(terms) - 1}")
    pick = [int(i) for i in pick]
    if len(pick) < 2 or len(set(pick)) != len(pick) or not all(0 <= i < len(terms) for i in pick):
        raise ValueError(f"choose two or more different terms, numbered 0 to {len(terms) - 1}")
    d, pois, F, b, V = _refit(ctx, s)
    j = [1 + i for i in pick]
    q = len(j)
    few = d["n"] - d["k"] < ctx.min_df
    Vs = V[np.ix_(j, j)]
    if few or np.linalg.matrix_rank(Vs) < q:
        stat = p = None
    else:
        w = float(b[j] @ np.linalg.solve(Vs, b[j]))
        stat = w if pois else w / q
        p = float(chi2.sf(stat, q) if pois else f_dist.sf(stat, q, F["dfP"]))
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "model": s["model"], "terms": [terms[i] for i in pick],
            "pick": pick, "stat": stat, "df": [q] if pois else [q, F["dfP"]], "p": p, "few": few}


def lincom_of(ctx: Context, e: dict, w) -> dict:
    """A weighted sum of test e's coefficients, w over its explanatory variables then its controls (1, -1: their
    difference), with its standard error under the test's own covariance and a two-sided test that it is 0:
    Stata's lincom and test, as the test was fitted (t on its df for OLS, normal for Poisson). Not logged.
    ValueError for weights that do not match the terms or are all 0, or a test that cannot be refitted."""
    from scipy.stats import norm
    from scipy.stats import t as t_dist
    s = e["spec"]
    terms = [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]
    w = [float(a) for a in w]
    if len(w) != len(terms) or not all(math.isfinite(a) for a in w):
        raise ValueError(f"give {len(terms)} weights, one per explanatory variable and control")
    if not any(w):
        raise ValueError("every weight is 0: there is nothing to test")
    d, pois, F, b, V = _refit(ctx, s)
    c = np.zeros(len(b))
    c[1:1 + len(w)] = w
    est = float(c @ b)
    se = float(np.sqrt(max(c @ V @ c, 0.0)))
    few = d["n"] - d["k"] < ctx.min_df
    df = None if pois else F["dfP"]
    stat = est / se if se > 0 and not few else None
    p = None if stat is None else float(2 * (norm.sf(abs(stat)) if pois else t_dist.sf(abs(stat), df)))
    q = None if stat is None else 1.959963984540054 if pois else float(t_dist.ppf(0.975, df))
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "model": s["model"], "terms": terms, "w": w,
            "est": est, "se": se, "stat": stat, "df": df, "p": p, "few": few,
            "lo": None if q is None else est - q * se, "hi": None if q is None else est + q * se}


def equivalence_of(ctx: Context, e: dict, x: int = 0, std: float = 0.1, bound: float | None = None) -> dict:
    """Two one-sided tests (TOST; Schuirmann 1987, Lakens 2017) that test e's x-th explanatory variable's
    coefficient lies inside (-bound, bound), under the test's own covariance (t on its df for OLS, normal for
    Poisson): p the larger of the two one-sided p, and the 90% interval, which lies inside the bounds exactly when p
    < 0.05. bound in the coefficient's units, or by default std standard deviations of the outcome per standard
    deviation of x (OLS; for Poisson std on the log mean per standard deviation of x), both in the fitted sample.
    Not logged. ValueError for no such variable, a bound that is not positive, or a test that cannot be refitted."""
    from scipy.stats import norm
    from scipy.stats import t as t_dist
    s = e["spec"]
    if not 0 <= x < len(s["x"]):
        raise ValueError(f"x: one of the test's explanatory variables, numbered 0 to {len(s['x']) - 1}")
    if not (math.isfinite(std) and std > 0) or (bound is not None and not (math.isfinite(bound) and bound > 0)):
        raise ValueError("the bound must be a positive number")
    d, pois, F, b, V = _refit(ctx, s)
    n = d["n"]
    xs = float(np.std(np.asarray(d["X"][1 + x], dtype=np.float64)[:n], ddof=1))
    ys = 1.0 if pois else float(np.std(np.asarray(d["y"], dtype=np.float64)[:n], ddof=1))
    given = bound is not None
    if not given:
        if xs == 0 or ys == 0:
            raise ValueError("the variable or the outcome does not vary, so a bound in standard deviations is undefined")
        bound = std * ys / xs
    est, se = float(b[1 + x]), float(np.sqrt(max(V[1 + x, 1 + x], 0.0)))
    few = n - d["k"] < ctx.min_df
    df = None if pois else F["dfP"]
    p_lo = p_hi = p = lo = hi = None
    if se > 0 and not few:
        sf = (lambda z: float(norm.sf(z))) if pois else (lambda z: float(t_dist.sf(z, df)))
        p_lo, p_hi = sf((est + bound) / se), sf((bound - est) / se)   # H0: b <= -bound; H0: b >= bound
        p = max(p_lo, p_hi)
        q = 1.6448536269514722 if pois else float(t_dist.ppf(0.95, df))
        lo, hi = est - q * se, est + q * se
    v = s["x"][x]
    return {"id": e["id"], "unit": s["unit"], "n": n, "model": s["model"], "key": v["key"], "tf": v["tf"], "x": x,
            "est": est, "se": se, "df": df, "few": few, "bound": float(bound), "std": None if given else std,
            "std_est": None if xs == 0 or ys == 0 else est * xs / ys, "p_lower": p_lo, "p_upper": p_hi, "p": p,
            "lo": lo, "hi": hi}


def _scores(ctx: Context, s: dict):
    """A test refitted: (its data, X, each unit's score residual, the bread X'X or X'WX for Poisson, b)."""
    d, pois, F, b, _ = _refit(ctx, s)
    n = d["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in d["X"]])
    y = np.asarray(d["y"], dtype=np.float64)[:n]
    if pois:
        mu = np.asarray(F["fitted"], dtype=np.float64)[:n]
        return d, X, y - mu, X.T @ (X * mu[:, None]), b
    return d, X, y - X @ b, X.T @ X, b


def compare_of(ctx: Context, e: dict, other: dict, x: int = 0, std: float = 0.1) -> dict:
    """Is test e's x-th explanatory variable's coefficient the same in test other (a robustness specification: other
    controls, fixed effects, sample)? Both fits' covariance together, as Stata's suest: each unit's scores
    stacked (zero where a unit is outside a fit's sample), summed over the clusters both tests share (else each
    unit alone), (B^-1 M B^-1) G / (G - 1), so the two estimates' dependence on the same units is counted. The
    difference with its z test and 95% interval, and two one-sided tests that it lies inside ±bound (std standard
    deviations of e's outcome per standard deviation of x; for Poisson std on the log of the expected count per
    SD), as the formal comparison of specifications recommends instead of judging by eye. Not logged. ValueError
    for tests at different units, of different models or outcomes, a variable the other test lacks, or a fit that
    fails."""
    from scipy.stats import norm
    s, o = e["spec"], other["spec"]
    if not 0 <= x < len(s["x"]):
        raise ValueError(f"x: one of the test's explanatory variables, numbered 0 to {len(s['x']) - 1}")
    if not (math.isfinite(std) and std > 0):
        raise ValueError("std: a positive number")
    if e["id"] == other["id"]:
        raise ValueError("choose a different test to compare with")
    if s["unit"] != o["unit"]:
        raise ValueError(f"test #{other['id']} is at another unit; suest-style comparison needs the same units")
    if s["model"] != o["model"]:
        raise ValueError(f"test #{other['id']} is {o['model']} and this one {s['model']}: their coefficients are on different scales")
    if (s["y"]["key"], s["y"]["tf"]) != (o["y"]["key"], o["y"]["tf"]):
        raise ValueError(f"test #{other['id']} has another outcome; compare tests of the same outcome")
    v = s["x"][x]
    terms_o = [(t["key"], t["tf"]) for role in ("x", "c") for t in o[role]]
    if (v["key"], v["tf"]) not in terms_o:
        raise ValueError(f"test #{other['id']} does not have {v['key']} ({v['tf']}) among its variables")
    if "composite" in (s["y"]["key"], v["key"]) and s.get("composite") != o.get("composite"):
        raise ValueError(f"test #{other['id']}'s composite is built from other parts; compare tests of the same composite")
    ja, jb = 1 + x, 1 + terms_o.index((v["key"], v["tf"]))
    da, Xa, ua, Ba, ba = _scores(ctx, s)
    db, Xb, ub, Bb, bb = _scores(ctx, o)
    ia, ib = [int(i) for i in da["idx"]][:da["n"]], [int(i) for i in db["idx"]][:db["n"]]
    units = sorted(set(ia) | set(ib))
    row = {u: r for r, u in enumerate(units)}
    ka, kb = Xa.shape[1], Xb.shape[1]
    S = np.zeros((len(units), ka + kb))                # one row per unit in either sample, a's scores then b's
    S[[row[u] for u in ia], :ka] = Xa * ua[:, None]
    S[[row[u] for u in ib], ka:] = Xb * ub[:, None]
    if set(ia) != set(ib) and any(t.endswith("z") for t in (s["y"]["tf"], v["tf"])):
        raise ValueError("a standardised (z) term is scaled within each test's own sample, and the samples differ: the "
                         "coefficients are per different standard deviations")
    same = s.get("se") == o.get("se") and cluster_of(s.get("se")) is not None
    if same:                                           # the groups' own ids: cj_data's codes are per sample
        of = ctx.group_of(cluster_of(s["se"]), s["unit"])
        _, gi = np.unique(np.asarray([str(of[u]) for u in units]), return_inverse=True)
    else:
        gi = np.arange(len(units))
    G = int(gi.max()) + 1
    if G < 2:
        raise ValueError("one cluster: the two fits' joint covariance needs at least two")
    Sg = np.zeros((G, ka + kb))
    np.add.at(Sg, gi, S)
    Binv = np.zeros((ka + kb, ka + kb))
    Binv[:ka, :ka], Binv[ka:, ka:] = np.linalg.inv(Ba), np.linalg.inv(Bb)
    V = Binv @ (Sg.T @ Sg) @ Binv * G / (G - 1)        # suest's sandwich with the G / (G - 1) small-sample factor
    c = np.zeros(ka + kb)
    c[ja], c[ka + jb] = 1.0, -1.0
    diff, se = float(ba[ja] - bb[jb]), float(np.sqrt(max(c @ V @ c, 0.0)))
    pois = s["model"] == "poisson"
    xs = float(np.std(Xa[:, ja], ddof=1))
    ys = 1.0 if pois else float(np.std(np.asarray(da["y"], dtype=np.float64)[:da["n"]], ddof=1))
    bound = std * ys / xs if xs > 0 and ys > 0 else None
    z = p = lo = hi = p_tost = lo90 = hi90 = None
    if se > 0:
        z = diff / se
        p = float(2 * norm.sf(abs(z)))
        lo, hi = diff - 1.959963984540054 * se, diff + 1.959963984540054 * se
        lo90, hi90 = diff - 1.6448536269514722 * se, diff + 1.6448536269514722 * se
        if bound is not None:
            p_tost = max(float(norm.sf((diff + bound) / se)), float(norm.sf((bound - diff) / se)))
    return {"id": e["id"], "with": other["id"], "unit": s["unit"], "model": s["model"], "key": v["key"], "tf": v["tf"],
            "x": x, "n_a": da["n"], "n_b": db["n"], "n_both": len(set(ia) & set(ib)), "G": G,
            "cluster": s["se"] if same else None,
            "a": {"b": float(ba[ja]), "se": float(np.sqrt(max(V[ja, ja], 0.0)))},
            "b": {"b": float(bb[jb]), "se": float(np.sqrt(max(V[ka + jb, ka + jb], 0.0)))},
            "diff": diff, "se": se, "z": z, "p": p, "lo": lo, "hi": hi, "std": std, "bound": bound, "p_tost": p_tost,
            "lo90": lo90, "hi90": hi90}


def std_resid(resid: list) -> list:
    """Each residual over their standard deviation, as the viewer's residual map colours them."""
    n = len(resid)
    m = sum(resid) / n if n else 0.0
    s = math.sqrt(sum((r - m) ** 2 for r in resid) / (n - 1)) if n > 1 else 0.0
    s = s or 1.0
    return [r / s for r in resid]


# ---- the same test at every unit -------------------------------------------------------------------

def _row(ctx: Context, e: dict) -> dict:
    """What the viewer's table shows of one run."""
    if e.get("error"):
        return {"error": e["error"]}
    return {"n": e["n"], "dropped": e["nMiss"] + e["nBad"], "few": e["few"],
            "terms": [{"key": t["key"], "tf": t["tf"], "b": t["b"], "p": head_p(t)} for t in e["terms"]
                      if t["role"] == "x"],
            "fit": e.get("pseudo") if e["model"] == "poisson" else e.get("r2"),
            "moran": {"I": e["moran"]["I"], "p": e["moran"]["p"]} if e.get("moran") else None}


def every_unit(project_dir, ctx: Context, e: dict) -> dict:
    """Run test e at every unit where it can run, finest first, each logged as a re-run of e (maupOf),
    so each counts in Benjamini-Hochberg once per new hypothesis. Returns {of, ids, rows, note}."""
    rows, ids = [], []
    w = e["spec"].get("weights")
    for u in ctx.units:
        row = {"unit": u, "name": ctx.unit1.get(u, u), "level": (ctx.level_of or {}).get(u), "id": None,
               "as_tested": u == e["unit"], "skipped": None}
        if u == e["unit"]:
            rows.append({**row, "id": e["id"], **_row(ctx, e)})
            continue
        # H3 cells take only ring-1 weights; a test run on cells falls back to contiguity at polygon units
        spec = {**e["spec"], "unit": u, "weights": "h3" if u == "hex" else "contig" if w == "h3" else w}
        why = valid_spec(ctx, spec)
        d = cj_data(ctx, spec, u) if why is None else {"error": why}
        if "error" in d:
            rows.append({**row, "skipped": d["error"]})
            continue
        r = run_and_log(project_dir, ctx, spec, maup_of=e["id"], info=e.get("ctx"))
        ids.append(r["id"])
        rows.append({**row, "id": r["id"], **_row(ctx, r)})
    return {"of": e["id"], "ids": ids, "rows": rows, "note": EVERY_UNIT_NOTE}


# ---- the specification curve -----------------------------------------------------------------------

def default_dims(e: dict) -> dict:
    """The viewer's boxes as first ticked: controls (when there are any), the unit, the outcome's
    transform (OLS), not the fixed effects."""
    s = e["spec"]
    return {"c": bool(s["c"]), "u": True, "tf": s["model"] == "ols", "fe": False}


def _few_clusters(ctx: Context, specs: list[dict], res: list[dict]) -> dict:
    """{index: (G, p)} of each clustered specification whose fit has a p and fewer than ctx.min_df + 1 clusters, G
    counted on the units it used (cj_data's cluster labels, as fit_ols and fit_poisson count them)."""
    out = {}
    for i, (sp, r) in enumerate(zip(specs, res)):
        if r.get("p") is None or not cluster_of(sp["se"]):
            continue
        cl = cj_data(ctx, sp, sp["unit"]).get("cl")
        if cl is not None and len(set(cl)) - 1 < ctx.min_df:
            out[i] = (len(set(cl)), r["p"])
    return out


def curve(ctx: Context, e: dict, dims: dict, xi: int = 0, show_p: bool = False, save_to=None) -> dict:
    """Every specification of test e's curve fitted for the coefficient of its explanatory variable
    xi, sorted by the standardised coefficient as the viewer sorts them. ValueError for more than
    SC_MAX specifications. The p rule (decision 2): a clustered specification's p is withheld when its own fit has
    fewer than ctx.min_df clusters less one (quick_fit withholds on n - k itself), and p_rule says which, with the
    values for "Show anyway" (withhold_p's form); show_p=True shows them. A withheld p is not counted as p < 0.05 in
    the summary, whose sentence says so. save_to: a project folder, given the withheld curve (save_curve) whatever
    show_p, so the appendix and curve.csv never read a p shown anyway."""
    s = e["spec"]
    valid_spec(ctx, s)                      # registers a composite's parts
    specs = curve_specs(ctx, e, dims)
    if len(specs) > SC_MAX:
        raise ValueError(f"{len(specs):,} specifications: more than {SC_MAX:,}, untick a choice")
    t0 = time.perf_counter()
    res = []
    for sp in specs:
        try:
            r = quick_fit(ctx, sp, 1 + xi)
        except Exception as err:  # noqa: BLE001 - the viewer counts any failure as one not estimated
            r = {"error": str(err) or type(err).__name__}
        res.append(r)
    secs = time.perf_counter() - t0
    few_g = _few_clusters(ctx, specs, res)        # {spec index: (G, its p)}
    c = _curve_of(ctx, e, dims, xi, specs, [{**r, "p": None} if i in few_g else r for i, r in enumerate(res)],
                  secs, few_g)
    if save_to is not None:
        save_curve(save_to, c)
    return _curve_of(ctx, e, dims, xi, specs, res, secs, {}) if show_p and few_g else c


def _curve_of(ctx: Context, e: dict, dims: dict, xi: int, specs: list[dict], res: list[dict], secs: float,
              few_g: dict) -> dict:
    """curve's answer from its fits res (a withheld p already None) and few_g, the specifications withheld."""
    s = e["spec"]
    items = [(i, sp, r) for i, (sp, r) in enumerate(zip(specs, res))
             if "error" not in r and isinstance(r["std"], float) and math.isfinite(r["std"])]
    items.sort(key=lambda x: x[2]["std"])
    v = s["x"][xi]
    want = 1 if v.get("sign") == "+" else -1 if v.get("sign") == "-" else 0
    n = len(items)

    def sig(r):
        return r["p"] is not None and r["p"] < 0.05

    def sgn(x):
        return (x > 0) - (x < 0)

    n_same = sum(1 for *_, r in items if want and sgn(r["std"]) == want)
    n_sig = sum(1 for *_, r in items if sig(r))
    n_sig_same = sum(1 for *_, r in items if sig(r) and want and sgn(r["std"]) == want)
    n_sig_opp = sum(1 for *_, r in items if sig(r) and want and sgn(r["std"]) == -want)
    med = items[n >> 1][2]["std"] if n else None       # the upper middle for an even n, as the viewer takes it
    # the spec matching the test (unit, transform, FE, number of controls); -1 if it failed or was not drawn
    as_tested = next((k for k, (_, sp, _) in enumerate(items)
                      if sp["unit"] == s["unit"] and sp["y"]["tf"] == s["y"]["tf"]
                      and (sp.get("fe") or None) == (s.get("fe") or None) and len(sp["c"]) == len(s["c"])), -1)
    bad = len(res) - n

    def pct(a):
        return f"{math.floor(100 * a / n + 0.5)}%" if n else "—"     # Math.round, not round-half-even

    took = f"{round(secs * 1000)} ms" if secs < 1 else f"{secs:.1f} s"
    signs = (f"{pct(n_same)} have the expected sign ({SIGNL[v['sign']]}); {pct(n_sig_same)} have it with p < 0.05, "
             f"and {pct(n_sig_opp)} have the opposite sign with p < 0.05." if want
             else f"No sign was predicted; {pct(n_sig)} have p < 0.05.")
    text = (f"{n} specifications estimated"
            + (f", {bad} could not be (a variable missing at that unit, a transform undefined, collinear)" if bad else "")
            + f", in {took}. Median standardised coefficient {fn(med, 3)}. {signs}")
    k_few = sum(1 for i, _, _ in items if i in few_g)
    if k_few:
        text += (f" p withheld on {k_few} of them (clustered, G \u2212 1 below {ctx.min_df}); they are not counted "
                 "as p < 0.05 above.")
    rule = {}
    if few_g:
        gs = sorted({g for g, _ in few_g.values()})
        rule = {"p_rule": {"min_df": ctx.min_df, "withheld": True, "clusters": gs,
                           "values": [[["items", k, "p"], few_g[i][1]] for k, (i, _, _) in enumerate(items) if i in few_g],
                           "text": f"p withheld on {len(few_g)} clustered specifications: each rests on "
                                   f"{' or '.join(map(str, gs))} clusters, so G \u2212 1, its residual degrees of freedom, is "
                                   f"below {ctx.min_df}. The coefficients and intervals are shown."}}
    return {
        "id": e["id"], "x": xi, "term": {"key": v["key"], "tf": v["tf"], "sign": v.get("sign")}, "dims": dims,
        "n_specs": len(specs), "exploratory": True, "logged": False, "note": CURVE_NOTE, "p_note": CURVE_P_NOTE, **rule,
        "items": [{"rank": k + 1, "i": i, "as_tested": k == as_tested, "spec": sp, **r}
                  for k, (i, sp, r) in enumerate(items)],
        "failed": [{"i": i, "spec": sp, "error": r["error"]} for i, (sp, r) in enumerate(zip(specs, res)) if "error" in r],
        "summary": {"n": n, "failed": bad, "median": med, "expected": v.get("sign"), "same_sign": n_same, "sig": n_sig,
                    "sig_same": n_sig_same, "sig_opposite": n_sig_opp, "seconds": round(secs, 3), "text": text},
    }


def save_curve(project_dir, c: dict) -> Path:
    """Write curve c to analyses/curves/<id>.json (the last one drawn per test; a NaN raises, as JSON has none)."""
    p = Path(project_dir) / CURVES / f"{c['id']}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(_plain(c), ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n",
                 encoding="utf-8", newline="\n")
    return p


def read_curve(project_dir, id_) -> dict | None:
    """The curve save_curve wrote for test id_, or None when none was drawn."""
    p = Path(project_dir) / CURVES / f"{id_}.json"
    return _decode(json.loads(p.read_text(encoding="utf-8"))) if p.is_file() else None


def _js(v) -> str:
    """String(v), with null and undefined as ''."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    return js_str(v) if isinstance(v, (int, float)) else str(v)


def curve_csv(c: dict) -> str:
    """The viewer's curve CSV: a byte-order mark, every cell quoted, CRLF between lines."""
    head = ["rank", "unit", "outcome_transform", "fixed_effects", "se", "controls", "n", "b", "se_b", "p", "std_coef",
            "std_lo95", "std_hi95", "as_tested"]
    lines = [",".join(head)]
    for x in c["items"]:
        sp = x["spec"]
        row = [x["rank"], sp["unit"], sp["y"]["tf"], sp.get("fe") or "", sp["se"],
               " ".join(f"{w['key']}:{w['tf']}" for w in sp["c"]), x["n"], x["b"], x["se"], x["p"], x["std"], x["lo"],
               x["hi"], "yes" if x["as_tested"] else ""]
        lines.append(",".join('"' + _js(t).replace('"', '""') + '"' for t in row))
    return "\ufeff" + "\r\n".join(lines)


# ---- the log exported ------------------------------------------------------------------------------

def csv_cell(v) -> str:
    """The viewer's csvCell: a formula-like text is defused with a leading apostrophe."""
    s = _js(v)
    if isinstance(v, str) and s[:1] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            numeric = math.isfinite(float(s))
        except ValueError:
            numeric = False
        if not numeric:
            s = "'" + s
    return '"' + s.replace('"', '""') + '"' if any(ch in s for ch in ',"\n\r') else s


def _signof(t: dict) -> dict:
    """{"match": whether term t's coefficient has its predicted sign}, None when no sign was predicted."""
    if not t.get("sign") or t["sign"] == "0":
        return {"match": None}
    return {"match": (t["b"] > 0) - (t["b"] < 0) == (1 if t["sign"] == "+" else -1)}


def log_rows(log: list[dict], cuts: list) -> list[dict]:
    """The viewer's logRows: one row per explanatory variable of each run, one per failed run."""
    adj = bh(log)["adjusted"]
    out = []
    for e in log:
        s, c = e["spec"], e.get("ctx") or {}
        base = {
            "id": e["id"], "timestamp": e["ts"], "statement": e.get("statement") or "", "unit": e["unit"],
            "model": s["model"], "se": s.get("se"), "outcome": s["y"]["key"], "outcome_transform": s["y"]["tf"],
            "controls": "; ".join(v["key"] if v["tf"] == "none" else f"{v['tf']}({v['key']})" for v in s["c"]),
            "exposure": s.get("exposure") or "", "weights": e["moran"]["w"] if e.get("moran") else "",
            "maup_of": "" if e.get("maupOf") is None else e["maupOf"], "hidden": "yes" if e.get("cleared") else "",
            "prefilled_from_map": "yes" if c.get("prefilled") else "",
            "map_views_before": "" if c.get("views") is None else c["views"], "data_id": e.get("dataId") or "",
        }
        if e.get("error"):
            out.append({**base, "error": e["error"]})
            continue
        for t in (t for t in e["terms"] if t["role"] == "x"):
            g = _signof(t)
            ecuts = e.get("cuts") or []
            # one column per project cutoff; '' where this run was not tested at that cutoff
            pk = {f"p_conley_{js_str(cut)}km": (t.get("pK") or [None] * len(ecuts))[ecuts.index(cut)]
                  if cut in ecuts else "" for cut in cuts}
            m = e.get("moran")
            out.append({
                **base, "variable": t["key"], "variable_transform": t["tf"], "expected_sign": SIGNL.get(t.get("sign"), ""),
                "exploratory": "yes" if t.get("sign") == "0" else "", "coef": t["b"], "se_robust": t["seR"],
                "p_robust": t["pR"], "se_classical": t["seC"], "p_classical": t["pC"], **pk,
                "p_placebo": t["placebo"]["p"] if t.get("placebo") else "", "p_headline": head_p(t),
                "p_bh": adj.get(hyp_key(e, t)),
                "sign_matches": "" if g["match"] is None else "yes" if g["match"] else "no",
                "n": e["n"], "dropped": e["nMiss"] + e["nBad"], "r2": "" if e["model"] == "poisson" else e.get("r2"),
                "pseudo_r2": e.get("pseudo") if e["model"] == "poisson" else "",
                "moran_i": m["I"] if m else "", "moran_p": m["p"] if m else "",
                "moran_test": (m.get("method") or "permutation, one-sided (before 30 Oct 2026)") if m else "",
                "error": "",
            })
    return out


def csv_cols(cuts: list) -> list[str]:
    """The log CSV's columns in the viewer's order, a Conley p column per cutoff."""
    return ["id", "timestamp", "statement", "unit", "model", "se", "outcome", "outcome_transform", "variable",
            "variable_transform", "controls", "exposure", "expected_sign", "exploratory", "coef", "se_robust",
            "p_robust", "se_classical", "p_classical", *[f"p_conley_{js_str(c)}km" for c in cuts], "p_placebo",
            "p_headline", "p_bh", "sign_matches", "n", "dropped", "r2", "pseudo_r2", "moran_i", "moran_p",
            "moran_test", "weights", "maup_of", "hidden", "prefilled_from_map", "map_views_before", "data_id", "error"]


def log_csv(log: list[dict], cuts: list) -> str:
    """The viewer's logCSV: log_rows under csv_cols, CRLF line ends."""
    cols = csv_cols(cuts)
    return "\r\n".join([",".join(cols), *(",".join(csv_cell(r.get(k)) for k in cols) for r in log_rows(log, cuts))]) \
        + "\r\n"


def _now() -> str:
    """UTC now as JavaScript's toISOString gives it (milliseconds, Z), as the viewer's exports stamp."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def log_md(log: list[dict], cuts: list, now: str | None = None) -> str:
    """The viewer's logMD, with Anora in place of the viewer and its notes made general."""
    b = bh(log)

    def md(s):
        """s as one Markdown table cell: pipes escaped, line breaks flattened."""
        return re.sub(r"[\r\n  ]+", " ", _js(s).replace("|", "\\|"))

    def fpv(p):
        """A p-value as the viewer prints it (4 decimals, '< 0.0001', '—' for none)."""
        return "—" if p is None or p == "" else "< 0.0001" if p < 0.0001 else to_fixed(p, 4)

    lines = [
        "# Conjectures tested in Anora",
        "",
        (f"Exported {now or _now()} from Anora {__version__}. {len(log)} runs in the log ({b['hidden']} hidden from "
        f"the page's table, all listed here), {b['m']} distinct explanatory-variable hypotheses; the BH column "
        "adjusts the headline p for all of them (Benjamini–Hochberg). The headline p is the largest of the chosen "
        "robust p, the Conley p at every cutoff and the spatial-noise placebo p."),
        "",
        ("| # | Run (UTC) | Conjecture | Specification | Unit | Model | Expected | Coef | Headline p | BH p | Sign | n "
        "| Moran's I (p) |"),
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in log_rows(log, cuts):
        if r.get("error"):
            lines.append(f"| {r['id']} | {r['timestamp'][:19]} | {md(r['statement'])} | | {r['unit']} | {r['model']} "
                         f"| | | | | | | {md(r['error'])} |")
            continue
        y = r["outcome"] if r["outcome_transform"] == "none" else f"{r['outcome_transform']}({r['outcome']})"
        x = r["variable"] if r["variable_transform"] == "none" else f"{r['variable_transform']}({r['variable']})"
        spec = f"{y} ~ {x}" + (f" + {r['controls']}" if r["controls"] else "")
        mor = "—" if r["moran_i"] == "" else f"{fn(r['moran_i'], 3)} ({fpv(r['moran_p'])})"
        of = "" if r["maup_of"] == "" else f" (re-run of #{r['maup_of']})"
        lines.append(
            f"| {r['id']}{of}{' (hidden)' if r['hidden'] else ''} | {r['timestamp'][:19]} | {md(r['statement'])} "
            f"| {md(spec)} "
            f"| {r['unit']} | {r['model']} | {r['expected_sign']}{' (exploratory)' if r['exploratory'] else ''} "
            f"| {fn(r['coef'], 4)} | {fpv(r['p_headline'])} | {fpv(r['p_bh'])} | {r['sign_matches'] or '—'} "
            f"| {r['n']} | {mor} |")
    lines += [
        "",
        ("Read with: these are associations among areal units, not among people (ecological inference), and none of "
        "them says why one thing goes with another. The BH adjustment covers the tests in this log, not the map views "
        "that suggested them. Before citing a result, check its fragility table (the unit one level up that holds "
        "most of the first variable, each top-level unit in turn, the most influential unit)."),
        "",
    ]
    return "\n".join(lines)


def log_json(log: list[dict], now: str | None = None) -> str:
    """The viewer's logJSON (format v2: the specs to re-run, the whole log), each entry with its
    terms' Benjamini-Hochberg-adjusted p (p_bh, null for a term that is not explanatory)."""
    b = bh(log)
    entries = [e if e.get("error") else {**e, "p_bh": [b["adjusted"].get(hyp_key(e, t)) if t["role"] == "x" else None
                                                       for t in e["terms"]]} for e in log]
    return json.dumps(_plain({
        "format": "anora-conjectures", "v": 2, "anora": __version__, "exported": now or _now(),
        "bh": {"m": b["m"], "runs": b["runs"], "hidden": b["hidden"]},
        # re-runs at other units (maupOf) are not specs of their own: specs lists only the tests as first run
        "specs": [e["spec"] for e in log if e.get("maupOf") is None], "log": entries,
    }), ensure_ascii=False, indent=1, allow_nan=False)


def rerun(project_dir, ctx: Context, obj) -> dict:
    """The viewer's rerun: one spec, a list of specs or a whole export ({"specs": [...]}); each of the
    first 200 that valid_spec accepts is run and logged again, marked reimported. Returns {ran, ids,
    refused (each distinct reason), message}."""
    specs = obj if isinstance(obj, list) else obj["specs"] if isinstance(obj, dict) and isinstance(
        obj.get("specs"), list) else [obj]
    ids, bad = [], []
    for s in specs[:RERUN_MAX]:
        why = valid_spec(ctx, s)
        if why:
            bad.append(why)
            continue
        e = run_and_log(project_dir, ctx, s, info={"reimported": True})
        if "refused" in e:
            bad.append(e["refused"])
        else:
            ids.append(e["id"])
    if len(specs) > RERUN_MAX:
        bad.append(f"only the first {RERUN_MAX} specs are run")
    why = list(dict.fromkeys(bad))                     # each reason once, in first-seen order
    ran = len(ids)
    msg = f"{ran} spec{'' if ran == 1 else 's'} re-run" + (f"; {len(bad)} refused ({'; '.join(why)})" if bad else "") + "."
    return {"ran": ran, "ids": ids, "refused": why, "message": msg}


# ---- a unit's data ---------------------------------------------------------------------------------

def unit_csv(ctx: Context, u: str) -> str:
    """The viewer's unitCSV for any project: each unit's id (an H3 cell's with its centre), name, the
    id and name of each unit above it, its centroid, and every value at this unit."""
    t = ctx.tables[u]
    ups = [g for g in ctx.units[ctx.units.index(u) + 1:] if g != "hex"]   # coarser units; H3 cells nest in none
    name_of = {g: dict(zip(ctx.tables[g].ids, ctx.tables[g].names)) for g in ups}
    above = {g: ctx.group_of(g, u) for g in ups}
    keys = [k for k in t.columns if k != "composite"]
    cent = ctx.geometry[u].centroids
    hexes = u == "hex"
    head = (["h3", "lat", "lon"] if hexes else ["id", "name"]) + [x for g in ups for x in (f"{g}_id", g)] + \
        ([] if hexes else ["cent_lat", "cent_lon"])
    lines = [",".join(csv_cell(h) for h in head + keys)]
    for i, id_ in enumerate(t.ids):
        lon, lat = cent[i]
        pre = [id_, to_fixed(lat, 5), to_fixed(lon, 5)] if hexes else [id_, t.names[i]]
        for g in ups:
            gid = above[g][i]
            pre += [gid, name_of[g].get(gid, "") if gid else ""]
        if not hexes:
            pre += [to_fixed(lat, 5), to_fixed(lon, 5)]
        lines.append(",".join(csv_cell(v) for v in pre + [t.columns[k][i] for k in keys]))
    return "\r\n".join(lines) + "\r\n"
