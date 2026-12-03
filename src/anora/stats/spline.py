"""Restricted (natural) cubic splines, Harrell's parameterisation (Hmisc's rcspline.eval with norm = 2, rms's
rcs; Stata's mkspline, cubic): with knots t_1 < ... < t_k the variable itself and k - 2 terms

    ((v - t_j)+^3 - (v - t_{k-1})+^3 (t_k - t_j) / (t_k - t_{k-1}) + (v - t_k)+^3 (t_{k-1} - t_j) / (t_k - t_{k-1}))
        / (t_k - t_1)^2,   j = 1 .. k - 2,

cubic between the knots and linear beyond the outer two, so the fit is linear in v exactly when the k - 2
terms' coefficients are all 0. The same space as R's splines::ns(v, knots = t_2..t_{k-1}, Boundary.knots =
c(t_1, t_k)) with v. Knots placed as rms's rcs places them by default (Hmisc's rcspline.eval, checked against Hmisc
5.3.1): at Harrell's recommended quantiles (Regression Modeling Strategies, table 2.3; R's type 7), the outer two
moved to the 5th smallest and 5th largest values in samples under 100, and a heavily tied end (5% or more of the
units, when no interior value is) given its own knot at the next value in. Where Hmisc would fall back to fewer
knots (too few distinct values), this refuses instead, so k knots always mean k - 2 nonlinear terms.
"""
from __future__ import annotations

import numpy as np

OUTER = {3: 0.10, 4: 0.05, 5: 0.05}                    # Hmisc: k quantiles evenly from OUTER to 1 - OUTER
TIED = 0.05                                            # Hmisc's fractied: an end this frequent gets its own knot


def knots_for(v, k: int) -> list[float]:
    """k knots where Hmisc's rcspline.eval(v, nk = k) puts them (the module docstring). ValueError for k not 3 to 5
    or when they would not be k different values."""
    if k not in OUTER:
        raise ValueError("knots: 3, 4 or 5")
    xx = np.sort(np.asarray(v, dtype=np.float64))
    few = ValueError(f"the variable takes too few distinct values for {k} knots at its quantiles")
    xu, cnt = np.unique(xx, return_counts=True)
    if len(xu) - 2 <= k:                               # Hmisc: the interior distinct values as the knots
        if len(xu) - 2 < k:
            raise few
        return xu[1:-1].tolist()
    first, last, m = [], [], k
    f = cnt / len(xx)
    if f[1:-1].max() < TIED:                           # a tied end gets the next value in as its own knot
        if f[0] >= TIED:
            first = [float(xu[1])]
            xx, m = xx[xx > xu[1]], m - 1
        if f[-1] >= TIED:
            last = [float(xx[xx < xx[-1]].max())]
            xx, m = xx[xx < last[0]], m - 1
    if len(xx) < 5:
        raise few
    lo = 0.5 if m == 2 else OUTER[k]                  # Hmisc: two knots left (both ends tied) start at the median
    t = [float(np.median(xx))] if m == 1 else np.quantile(xx, np.linspace(lo, 1 - OUTER[k], m)).tolist()
    if len(set(t)) < min(m, 3):                        # Hmisc switches to other knots here, before moving any
        raise few
    if m > 1 and len(xx) < 100:                        # small samples: the outer knots 5 values in from each end
        if not first:
            t[0] = float(xx[4])
        if not last:
            t[-1] = float(xx[-5])
    t = sorted(set(first + t + last))                  # Hmisc sorts and drops repeats (a moved outer knot can pass one)
    if len(t) != k:
        raise few
    return t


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
