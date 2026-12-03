"""How well a 0/1 model's predicted probabilities fit the outcome, as Stata's postestimation after logit and probit:
the area under the ROC curve (lroc), the classification table at 0.5 (estat classification) and the Hosmer-Lemeshow
test over groups of the predicted probability (estat gof, group(10), which is lfit's). Stata offers none of these
after cloglog; there they are computed the same way.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import chi2, rankdata


def fit_stats(p, y, groups: int = 10) -> dict:
    """p: each unit's predicted probability of a 1, y: its 0/1 outcome. Returns {auc, sensitivity, specificity,
    correct (the shares classified right, a 1 predicted where p >= 0.5), hl: {chi2, df, p, groups} or None (under 3
    groups, or fewer units than groups, where lfit refuses)}. auc: the chance a random 1 has a higher p than a random
    0, ties counting half (Mann-Whitney; lroc's trapezoids). Hosmer-Lemeshow: lfit's grouping, in integers: the units
    at each distinct p go to group floor(groups x (the units below that p) / n), so ties stay together and p taking few
    values gives fewer groups; the sum over groups of (O - E)^2 / (E (1 - E / n_g)), O the 1s and E the sum of p, a
    group with E 0 or E n_g adding 0 but still counted, on groups - 2 degrees of freedom."""
    p, y = np.asarray(p, dtype=np.float64), np.asarray(y, dtype=np.float64)
    one = y == 1
    n1, n0 = int(one.sum()), int((~one).sum())
    r = rankdata(p)
    auc = float((r[one].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else None
    hit = p >= 0.5
    hl = None
    if len(p) >= groups:
        _, inv, cnt = np.unique(p, return_inverse=True, return_counts=True)
        g = (groups * (np.cumsum(cnt) - cnt) // len(p))[inv]   # integers: no cut moved by rounding at large n
        used = np.unique(g)
        O, E, m = np.bincount(g, y)[used], np.bincount(g, p)[used], np.bincount(g)[used]
        ok = (E > 0) & (E < m)                          # p all 0 or all 1 in a group: lfit adds 0, not 0 / 0
        if len(used) >= 3:
            x2 = float(((O - E)[ok] ** 2 / (E[ok] * (1 - E[ok] / m[ok]))).sum())
            hl = {"chi2": x2, "df": len(used) - 2, "p": float(chi2.sf(x2, len(used) - 2)), "groups": len(used)}
    return {"auc": auc, "sensitivity": float(hit[one].mean()) if n1 else None,
            "specificity": float((~hit[~one]).mean()) if n0 else None, "correct": float((hit == one).mean()), "hl": hl}
