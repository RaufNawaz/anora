"""The test's terms changed or tested together: instrumental variables, weights, an interaction, a spline,
joint and linear-combination Wald tests, equivalence (TOST), and two tests' coefficients compared.
"""
from __future__ import annotations

import math

import numpy as np

from anora.analysis.more.common import _beside, _cj, _design, _plus, _refit, _terms
from anora.stats.context import Context
from anora.stats.design import cluster_of
from anora.stats.iv import fit_2sls
from anora.stats.mle import cluster_meat
from anora.stats.spline import knots_for, rcs_terms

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
    d = _cj(ctx, s2)
    n = d["n"]
    terms = _terms(s)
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
    terms = _terms(s)
    if by in {t["key"] for t in terms} | {s["y"]["key"]}:
        raise ValueError("the weight: a variable not in the test")
    s2 = _plus(ctx, s, [by], "the weight")
    d0, _, _, b, V = _refit(ctx, s)
    raw = ctx.tables[s["unit"]].columns.get(by)
    seen = {float(raw[i]) for i in d0["idx"] if raw is not None and raw[i] is not None and math.isfinite(float(raw[i]))}
    if len(seen) == 1:
        raise ValueError("the weight is the same at every unit in the test, so the weighted fit is the test itself")
    d = _cj(ctx, s2)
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
    terms = _terms(s)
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
    terms = _terms(s)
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
    terms = _terms(s)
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
    X = _design(d, n=n)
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
        labels = [str(of[u]) for u in units]
    else:
        labels = np.arange(len(units))
    M, G = cluster_meat(S, labels)
    Binv = np.zeros((ka + kb, ka + kb))
    Binv[:ka, :ka], Binv[ka:, ka:] = np.linalg.inv(Ba), np.linalg.inv(Bb)
    V = Binv @ M @ Binv * G / (G - 1)                  # suest's sandwich with the G / (G - 1) small-sample factor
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
