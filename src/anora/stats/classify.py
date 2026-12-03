"""How well a 0/1 model's predicted probabilities fit the outcome, as Stata's postestimation after logit, probit and
cloglog: the area under the ROC curve (lroc), the classification table at 0.5 (estat classification) and the
Hosmer-Lemeshow test over groups of the predicted probability (estat gof, group(10)).
"""
from __future__ import annotations

import numpy as np
from scipy.stats import chi2, rankdata


def _pctile(p, q):
    """Stata's _pctile (default definition): with P = n q / 100, x(P) and x(P + 1) averaged where P is whole, else
    x(ceil(P)), on the sorted values."""
    s = np.sort(p)
    P = len(s) * np.asarray(q, dtype=np.float64) / 100
    i = np.floor(P).astype(int)
    whole = np.isclose(P, i)
    return np.where(whole, (s[np.maximum(i - 1, 0)] + s[np.minimum(i, len(s) - 1)]) / 2, s[np.minimum(np.ceil(P).astype(int) - 1, len(s) - 1)])


def fit_stats(p, y, groups: int = 10) -> dict:
    """p: each unit's predicted probability of a 1, y: its 0/1 outcome. Returns {auc, sensitivity, specificity,
    correct (the shares classified right, a 1 predicted where p >= 0.5), hl: {chi2, df, p, groups} or None (under 3
    groups)}. auc: the chance a random 1 has a higher p than a random 0, ties counting half (Mann-Whitney; lroc's
    trapezoids). Hosmer-Lemeshow: units grouped by the deciles of p (xtile, ties kept together, so fewer groups when p
    takes few values), sum over groups of (O - E)^2 / (E (1 - E / n_g)), O the 1s and E the sum of p, on groups - 2
    degrees of freedom."""
    p, y = np.asarray(p, dtype=np.float64), np.asarray(y, dtype=np.float64)
    one = y == 1
    n1, n0 = int(one.sum()), int((~one).sum())
    r = rankdata(p)
    auc = float((r[one].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else None
    hit = p >= 0.5
    cuts = np.unique(_pctile(p, 100 * np.arange(1, groups) / groups))
    g = np.searchsorted(cuts, p, side="left")           # xtile: x <= c1 the first group, c1 < x <= c2 the next ...
    used = np.unique(g)
    O = np.array([y[g == k].sum() for k in used])
    E = np.array([p[g == k].sum() for k in used])
    m = np.array([(g == k).sum() for k in used])
    hl = None
    if len(used) >= 3:
        x2 = float(((O - E) ** 2 / (E * (1 - E / m))).sum())
        hl = {"chi2": x2, "df": len(used) - 2, "p": float(chi2.sf(x2, len(used) - 2)), "groups": len(used)}
    return {"auc": auc, "sensitivity": float(hit[one].mean()) if n1 else None,
            "specificity": float((~hit[~one]).mean()) if n0 else None, "correct": float((hit == one).mean()), "hl": hl}
