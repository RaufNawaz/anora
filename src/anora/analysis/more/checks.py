"""Checks of an OLS (or Poisson) test as it stands: diagnostics, dispersion, dominance, quantiles, regimes, the
random intercept, prediction out of sample, Box-Cox, sensitivity, the added-variable plot, DFBETAs, the
wild cluster bootstrap, the permutation test and predictions.
"""
from __future__ import annotations

import math

import numpy as np

from anora.analysis.more.common import _data, _design, _refit, _terms
from anora.spatial.lag import (
    gm_error_regimes,
    gm_lag_regimes,
)
from anora.spatial.moran import neighbours
from anora.stats.context import Context
from anora.stats.diagnostics import diagnostics, dispersion
from anora.stats.dominance import lmg
from anora.stats.mle import full_rank, lstsq, resid, xtx_pinv
from anora.stats.oster import oster
from anora.stats.permtest import PERM_B, freedman_lane
from anora.stats.quantreg import rq
from anora.stats.regimes import chow
from anora.stats.sensitivity import bound, robustness
from anora.stats.wildboot import wild_cluster_ci


def dominance_of(ctx: Context, e: dict) -> dict:
    """Each explanatory variable's and control's Shapley share of an OLS test's R² (anora.stats.dominance; relaimpo's
    lmg), refitted on its own units, the intercept and any fixed effects always in. ValueError for a Poisson test,
    more than MAX_NAMED variables, or one that cannot be refitted."""
    s = e["spec"]
    if s["model"] != "ols":
        raise ValueError("the R² shares are for OLS; this test is Poisson")
    d = _data(ctx, s)
    X = _design(d)
    terms = _terms(s)
    p = len(terms)
    # the terms (columns 1..p) share R²; the constant and FE dummies are the base every subset keeps
    r = lmg(d["y"], X[:, 1:p + 1], np.delete(X, np.s_[1:p + 1], axis=1))
    y = np.asarray(d["y"], dtype=np.float64)
    b = lstsq(X, y)
    sy = float(y.std(ddof=1))
    beta = [float(b[j] * X[:, j].std(ddof=1) / sy) if sy > 0 else None for j in range(1, p + 1)]   # regress, beta
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "fe": bool(d.get("nFe")), "r2_base": r["r2_base"],
            "r2_full": r["r2_full"],
            "terms": [{**t, "share": a, "standardized": s_, "beta": bt}
                      for t, a, s_, bt in zip(terms, r["shares"], r["standardized"], beta, strict=True)]}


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
    X = _design(d)
    y = np.asarray(d["y"], dtype=np.float64)
    r = rq(y, X, q)
    ols = lstsq(X, y)
    c = float(t_dist.ppf(0.975, r["df"]))
    terms = _terms(s)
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
    terms = _terms(s)
    X = _design(d, 1 + len(terms))   # FE dummies cut off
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
    terms = _terms(s)
    X = _design(d, 1 + len(terms))   # FE dummies cut off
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
        b0 = lstsq(Xk, yk).tolist()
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
        if not full_rank(X[tr]):
            raise ValueError("without one of the groups the test's columns are collinear")
        pred[test] = X[test] @ lstsq(X[tr], y[tr])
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
    X = _design(d, n=n)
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
    X = _design(d)
    terms = _terms(s)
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
    X = _design(d)
    off = np.asarray(d["off"], dtype=np.float64) if d["off"] is not None else 0.0
    mu = np.exp(X @ np.asarray(F["beta"], dtype=np.float64) + off)
    return {"id": e["id"], "unit": s["unit"], "k": d["k"], "fe": bool(d.get("nFe")), "se": s["se"],
            **dispersion(np.asarray(d["y"], dtype=np.float64), mu, d["k"])}


def _classical(X, y):
    """OLS coefficients, classical standard errors and residual df."""
    n, k = X.shape
    b = lstsq(X, y)
    e = y - X @ b
    XtXi = xtx_pinv(X)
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
    X = _design(d)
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
    X = _design(d)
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
    X = _design(d)
    y = np.asarray(d["y"], dtype=np.float64)
    others = np.delete(X, 1 + x, axis=1)
    part = lambda v: resid(others, v)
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
    X = _design(d, n=n)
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
    X = _design(d)
    ci = wild_cluster_ci(X, d["y"], d["cl"], 1 + x, B, seed)   # its t and p are wild_cluster_p's, from one pass
    v = s["x"][x]
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "key": v["key"], "tf": v["tf"], "seed": seed,
            **{k: ci[k] for k in ("t", "p", "B", "G", "enumerated", "lo", "hi")}}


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
    X = _design(d)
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
    X = _design(d)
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
