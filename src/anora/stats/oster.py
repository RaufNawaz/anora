"""Oster's (2019) coefficient stability, as Stata's psacalc and R's robomit (o_delta, o_beta) compute it: from the
regression of y on x alone (the short one) and with the controls (the long one), delta, how strongly the
unobserved variables would have to be related to x, relative to the observed controls, for x's coefficient to be
0; and beta*, the coefficient when they are as strongly related (delta = 1). Both need R_max, the R² a regression
with every unobserved variable would reach; Oster suggests 1.3 times the long R² (at most 1).

Columns that are in both regressions (fixed effects, as psacalc's mcontrol()) are partialled out of y, x and the
controls first (Frisch-Waugh), so the R² are the within R² and the variances those of the partialled variables.
"""
from __future__ import annotations

import math

import numpy as np

RMAX_FACTOR = 1.3


def _r2(y, X):
    """The R² of y regressed on X, and the residuals."""
    r = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
    return 1 - float(r @ r) / float(((y - y.mean()) ** 2).sum()), r


def oster(y, x, W, M=None, rmax: float | None = None) -> dict:
    """y, x: n; W: n x m, the observed controls (other variables of the long regression); M: n x p, columns in
    both regressions besides the intercept (fixed-effect dummies) or None. rmax: R_max, default
    min(1.3 R²_long, 1). Returns {b_short, b_long, r2_short, r2_long, rmax, delta, beta_star}; delta or beta_star
    is None where the formula divides by 0, and with the controls leaving the coefficient where it was (b_short =
    b_long to rounding) delta is None and beta_star b_long. ValueError with no controls that vary once M is taken
    out, or y or x constant after M."""
    y = np.asarray(y, dtype=np.float64)
    x = np.asarray(x, dtype=np.float64)
    W = np.asarray(W, dtype=np.float64).reshape(len(y), -1)
    n = len(y)
    if W.shape[1] == 0:
        raise ValueError("no controls: coefficient stability compares the coefficient with and without them")
    base = np.ones((n, 1)) if M is None or np.size(M) == 0 else np.column_stack([np.ones(n), M])
    Z = np.column_stack([y, x, W])
    before = ((Z - Z.mean(axis=0)) ** 2).sum(axis=0)
    Z = Z - base @ np.linalg.lstsq(base, Z, rcond=None)[0]
    left = (Z ** 2).sum(axis=0) > 1e-12 * np.maximum(before, 1e-300)   # relative: any scale of units
    if not (left[0] and left[1]):
        raise ValueError("the outcome or the variable does not vary once the fixed effects are taken out")
    if not left[2:].any():
        raise ValueError("no control varies once the fixed effects are taken out")
    y, x, W = Z[:, 0], Z[:, 1], Z[:, 2:][:, left[2:]]
    one = np.ones((n, 1))
    S = np.column_stack([one, x])
    L = np.column_stack([one, x, W])
    b0 = float(np.linalg.lstsq(S, y, rcond=None)[0][1])
    b1 = float(np.linalg.lstsq(L, y, rcond=None)[0][1])
    r0, _ = _r2(y, S)
    r1, _ = _r2(y, L)
    _, ex = _r2(x, np.column_stack([one, W]))
    rm = min(RMAX_FACTOR * r1, 1.0) if rmax is None else float(rmax)
    syy = float(np.var(y, ddof=1))
    sxx = float(np.var(x, ddof=1))
    tx = float(np.var(ex, ddof=1))
    d01 = b0 - b1
    rt = (r1 - r0) * syy
    rm_t = (rm - r1) * syy
    bt = b1                                            # beta = 0
    num = bt * rt * tx + bt * sxx * tx * d01 ** 2 + 2 * bt ** 2 * tx * d01 * sxx + bt ** 3 * (tx * sxx - tx ** 2)
    den = rm_t * d01 * sxx + bt * rm_t * (sxx - tx) + bt ** 2 * tx * d01 * sxx + bt ** 3 * (tx * sxx - tx ** 2)
    if abs(d01) <= 1e-10 * max(abs(b1), abs(b0), 1e-300):
        return {"b_short": b0, "b_long": b1, "r2_short": r0, "r2_long": r1, "rmax": rm, "delta": None, "beta_star": b1}
    delta = num / den if den != 0 else None
    # beta* at delta = 1: the root of a quadratic nearer b1, on the side b1 moved to from b0 (as psacalc and o_beta)
    theta = rm_t * (sxx - tx) - rt * tx - sxx * tx * d01 ** 2
    disc = theta ** 2 + 4 * rm_t * d01 ** 2 * sxx ** 2 * tx
    d1 = -2 * tx * d01 * sxx
    beta = None
    if d1 != 0 and disc >= 0:
        c1, c2 = b1 - (-theta - math.sqrt(disc)) / d1, b1 - (-theta + math.sqrt(disc)) / d1
        best, alt = (c1, c2) if (c1 - b1) ** 2 < (c2 - b1) ** 2 else (c2, c1)
        if np.sign(best - b1) != np.sign(b1 - b0):
            best = alt
        beta = best
    return {"b_short": b0, "b_long": b1, "r2_short": r0, "r2_long": r1, "rmax": rm,
            "delta": delta, "beta_star": beta}
