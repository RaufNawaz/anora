"""General dominance (Shapley) shares of an OLS fit's R², as R's relaimpo (type "lmg", Lindeman, Merenda and Gold
1980) and Stata's domin report them: each named column's increase in R² when it joins a set of the others,
averaged over every order in which the columns could enter, so the shares add up to the R² the named columns
add to the base (the intercept and any fixed effects, always in). How much of the fit each column accounts for
in this sample; it says nothing about why.
"""
from __future__ import annotations

import itertools
import math

import numpy as np

from anora.stats.mle import lstsq

MAX_NAMED = 12                   # 2^12 = 4,096 least-squares fits


def _r2(y, M) -> float:
    """The R² of y regressed on M."""
    e = y - M @ lstsq(M, y)
    yc = y - y.mean()
    return 1.0 - float(e @ e) / float(yc @ yc)


def lmg(y, named, base) -> dict:
    """y: n values; named: n x p columns to share R² among; base: n x b columns always in (the intercept first).
    Returns {r2_base, r2_full, shares: [p], standardized: [p] (each share over their sum)}. ValueError for more
    than MAX_NAMED columns or an outcome with no variation."""
    y = np.asarray(y, dtype=np.float64)
    N = np.asarray(named, dtype=np.float64).reshape(len(y), -1)
    B = np.asarray(base, dtype=np.float64).reshape(len(y), -1)
    p = N.shape[1]
    if p > MAX_NAMED:
        raise ValueError(f"{p} variables: the shares need every subset of them, so at most {MAX_NAMED}")
    if float(((y - y.mean()) ** 2).sum()) == 0:
        raise ValueError("the outcome does not vary, so there is no R² to share")
    r2 = {}
    for size in range(p + 1):
        for S in itertools.combinations(range(p), size):
            r2[S] = _r2(y, np.column_stack([B, N[:, list(S)]]) if S else B)
    w = [math.factorial(s) * math.factorial(p - s - 1) / math.factorial(p) for s in range(p)]
    shares = []
    for j in range(p):
        others = [i for i in range(p) if i != j]
        shares.append(sum(w[len(S)] * (r2[tuple(sorted((*S, j)))] - r2[S])
                          for size in range(p) for S in itertools.combinations(others, size)))
    total = sum(shares)
    return {"r2_base": r2[()], "r2_full": r2[tuple(range(p))], "shares": shares,
            "standardized": [s / total if total > 0 else None for s in shares]}
