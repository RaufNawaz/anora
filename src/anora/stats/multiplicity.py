"""Multiple-testing adjustments beside the log's Benjamini-Hochberg (anora.stats.run.bh), over the same family:
Holm (1979) and Bonferroni, which bound the chance of any false rejection, and Benjamini-Yekutieli (2001), the
false discovery rate under any dependence between the tests (BH's holds for positive dependence only; tests on
the same units can be dependent either way). As R's p.adjust and statsmodels' multipletests ("holm",
"bonferroni", "fdr_by").
"""
from __future__ import annotations

import numpy as np

METHODS = {"holm": "Holm", "bonferroni": "Bonferroni", "by": "Benjamini–Yekutieli"}


def adjust(p, method: str) -> list[float]:
    """The adjusted p of each p (in the order given), each at most 1. ValueError for an unknown method."""
    if method not in METHODS:
        raise ValueError(f"method: one of {', '.join(METHODS)}")
    p = np.asarray(p, dtype=np.float64)
    m = len(p)
    if m == 0:
        return []
    if method == "bonferroni":
        return np.minimum(p * m, 1.0).tolist()
    o = np.argsort(p, kind="stable")
    r = np.arange(1, m + 1)
    if method == "holm":                               # step down: max over i <= r of (m - i + 1) p_(i)
        a = np.maximum.accumulate((m - r + 1) * p[o])
    else:                                              # BY: step up, BH times sum 1/i
        a = np.minimum.accumulate((p[o] * m * np.sum(1.0 / r) / r)[::-1])[::-1]
    out = np.empty(m)
    out[o] = np.minimum(a, 1.0)
    return out.tolist()
