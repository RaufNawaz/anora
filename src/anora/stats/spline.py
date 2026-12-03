"""Restricted (natural) cubic splines, Harrell's parameterisation (Hmisc's rcspline.eval with norm = 2, rms's
rcs; Stata's mkspline, cubic): with knots t_1 < ... < t_k the variable itself and k - 2 terms

    ((v - t_j)+^3 - (v - t_{k-1})+^3 (t_k - t_j) / (t_k - t_{k-1}) + (v - t_k)+^3 (t_{k-1} - t_j) / (t_k - t_{k-1}))
        / (t_k - t_1)^2,   j = 1 .. k - 2,

cubic between the knots and linear beyond the outer two, so the fit is linear in v exactly when the k - 2
terms' coefficients are all 0. The same space as R's splines::ns(v, knots = t_2..t_{k-1}, Boundary.knots =
c(t_1, t_k)) with v. Knots at Harrell's recommended quantiles (Regression Modeling Strategies, table 2.3), type 7; rms's rcs places
them so too except in samples under 100 or with heavily tied ends (Hmisc's rcspline.eval moves the outer knots),
so its knots, and with them the curve, can differ there.
"""
from __future__ import annotations

import numpy as np

QUANTILES = {3: (0.10, 0.50, 0.90), 4: (0.05, 0.35, 0.65, 0.95), 5: (0.05, 0.275, 0.50, 0.725, 0.95)}


def knots_for(v, k: int) -> list[float]:
    """k knots at Harrell's quantiles of v. ValueError for k not 3 to 5 or knots that are not all different."""
    if k not in QUANTILES:
        raise ValueError("knots: 3, 4 or 5")
    t = np.quantile(np.asarray(v, dtype=np.float64), QUANTILES[k])
    if np.any(np.diff(t) <= 0):
        raise ValueError(f"the variable takes too few distinct values for {k} knots at its quantiles")
    return t.tolist()


def rcs_terms(v, t) -> np.ndarray:
    """The k - 2 nonlinear terms at v (n x (k - 2)) for knots t."""
    v = np.asarray(v, dtype=np.float64)
    t = np.asarray(t, dtype=np.float64)
    k = len(t)
    p3 = lambda a: np.maximum(a, 0.0) ** 3
    a, z = t[k - 2], t[k - 1]
    cols = [(p3(v - t[j]) - p3(v - a) * (z - t[j]) / (z - a) + p3(v - z) * (a - t[j]) / (z - a)) / (z - t[0]) ** 2
            for j in range(k - 2)]
    return np.column_stack(cols) if cols else np.empty((len(v), 0))
