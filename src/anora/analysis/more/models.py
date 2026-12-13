"""The test refitted by another model of the same outcome: hurdle, logit/probit/cloglog/ordered/beta/conditional/
multinomial, tobit, the jackknife, Huber, gamma, PPML, zero-inflated and negative binomial.
"""
from __future__ import annotations

import numpy as np

from anora.analysis.more.common import (
    _beside,
    _data,
    _design,
    _fe_group,
    _flat_groups_out,
    _live_fe,
    _refit,
    _terms,
    _whole_groups,
)
from anora.stats.classify import fit_stats
from anora.stats.context import Context
from anora.stats.cr2 import cr2
from anora.stats.design import term_name
from anora.stats.gamma import fit_gamma
from anora.stats.huber import fit_huber
from anora.stats.hurdle import fit_truncated_poisson
from anora.stats.jackknife import jackknife, jackknife_poisson
from anora.stats.logit import fit_cloglog, fit_logit, fit_probit
from anora.stats.negbin import fit_nb2
from anora.stats.ordered import brant, fit_ordered
from anora.stats.tobit import fit_tobit
from anora.stats.zeroinfl import fit_zip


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
    X = _design(d, n=n)
    y = np.asarray(d["y"], dtype=np.float64)[:n]
    off = None if d["off"] is None else np.asarray(d["off"], dtype=np.float64)[:n]
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    zeros = int((y == 0).sum())
    if zeros == 0:
        raise ValueError("no unit has a count of 0, so there is no hurdle to cross")
    terms = _terms(s)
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
    X = _design(d, n=n)
    yv = np.asarray(d["y"], dtype=np.float64)[:n]
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    if link not in ("logit", "probit", "ologit", "oprobit", "firth", "mlogit", "clogit", "beta", "cloglog"):
        raise ValueError("link: logit, probit, ologit, oprobit, firth, mlogit, clogit, beta or cloglog")
    terms = _terms(s)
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
    X = _design(d, n=n)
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
    terms = _terms(s)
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
    X = _design(d, n=n)
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    yv = np.asarray(d["y"], dtype=np.float64)[:n]
    if pois:
        r = jackknife_poisson(X, yv, None if d["off"] is None else np.asarray(d["off"], dtype=np.float64)[:n], cl, b)
    else:
        r = jackknife(X, yv, cl)
    Vj, df = r["V"], r["df"]
    terms = _terms(s)
    c2 = cr2(X, yv, cl, cols=range(1, len(terms) + 1)) if cl is not None and not pois else None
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
    terms = _terms(s)
    nt, n = len(terms), d["n"]
    X = _design(d, 1 + nt, n)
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
    X = _design(d, n=n)
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    terms = _terms(s)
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
    X = _design(d, n=n)
    y = np.asarray(d["y"], dtype=np.float64)[:n]
    cl = None if d["cl"] is None else np.asarray(d["cl"])[:n]
    if (y < 0).any():
        raise ValueError("PPML is of an outcome 0 or above; this one has negative values")
    terms = _terms(s)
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
    X = _design(d)
    off = None if d["off"] is None else np.asarray(d["off"], dtype=np.float64)
    terms = _terms(s)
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
    X = _design(d)
    off = None if d["off"] is None else np.asarray(d["off"], dtype=np.float64)
    r = fit_nb2(X, d["y"], b, off, d["cl"])
    bn, Vn = np.asarray(r["b"]), np.asarray(r["V"])
    terms = _terms(s)
    rows = _beside(terms, b, V, bn, Vn, "poisson")
    k = X.shape[1]
    return {"id": e["id"], "unit": s["unit"], "n": d["n"], "fe": bool(d.get("nFe")), "clustered": d["cl"] is not None,
            "terms": rows, "alpha": r["alpha"], "se_alpha": r["se_alpha"], "lr": r["lr"],
            "aic_poisson": -2 * r["ll_poisson"] + 2 * k, "aic": -2 * r["ll"] + 2 * (k + 1)}
