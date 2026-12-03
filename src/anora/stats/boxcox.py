"""Box-Cox transformation of the outcome, as Stata's boxcox y x, model(lhsonly) and MASS::boxcox: y(l) = (y^l - 1) / l
(log y at l = 0) regressed on X with normal errors, l by maximum likelihood. For a given l, b and s² are OLS's on
y(l), so the log likelihood is profiled over l alone: -n/2 (log(2 pi s²(l)) + 1) + (l - 1) sum log y, the last term
the Jacobian that makes likelihoods at different l comparable. l's standard error from the profile's curvature (the
same as the full information's l element at the optimum, as Stata's). LR tests of l = -1 (the reciprocal), 0 (the
log) and 1 (y as it is), each chi2(1), as Stata's.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.stats import chi2, norm

from anora.stats.mle import full_rank


def _transform(y, lam: float):
    """y(l): expm1 and log keep it accurate near l = 0."""
    ly = np.log(y)
    return ly if lam == 0 else np.expm1(lam * ly) / lam


def fit_boxcox(y, X) -> dict:
    """y: n positive values; X: n x p (the constant first). Returns {theta, se, lo, hi (its 95% interval), ll, b, sigma
    (OLS on y(theta), sigma the ML s), tests: [{theta, ll, chi2, p}] for -1, 0 and 1, at_bound}. at_bound: theta at the
    search's edge, -6 or 6, where the likelihood may still rise: se, lo and hi are then None and each chi2 a lower
    bound. Fitted on u = y / gm, gm y's geometric mean: theta is the same and log L only shifts by -n log gm (sum log
    u = 0, so the Jacobian term drops), but on y's own units y^l can fall below rounding beside the 1 in (y^l - 1) / l
    (y near 1e6 at l = -3), which flattened the profile and moved theta and its SE; b and sigma are mapped back
    (y(l) = gm^l u(l) + (gm^l - 1) / l). theta's SE from the profile's second difference with step 1e-3 max(1, |l|)
    (1e-4 left rounding of 1e-5 in it). ValueError for a y not all positive or constant, X's first column not the
    constant, a rank-deficient X, variables that fit y(theta) exactly (the likelihood is unbounded there), or y so
    far from 1 that gm^theta is not a finite number."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n = len(X)
    if not (y > 0).all():
        raise ValueError("Box-Cox needs an outcome above 0 everywhere; this one has zeros or negative values")
    if np.ptp(y) == 0:
        raise ValueError("the outcome is constant")
    if not (X[:, 0] == 1).all():
        raise ValueError("X's first column must be the constant")
    Q, R = np.linalg.qr(X)
    if not full_rank(X):   # judged on unit-length columns: raw ones in far-apart units look collinear
        raise ValueError("the variables are collinear")
    ly = np.log(y)
    lg = float(ly.mean())                              # log of the geometric mean
    u = np.exp(ly - lg)

    def ll(lam: float) -> float:
        w = _transform(u, lam)
        e = w - Q @ (Q.T @ w)
        return -n / 2 * (np.log(2 * np.pi * float(e @ e) / n) + 1) - n * lg

    grid = np.linspace(-6, 6, 121)                     # the profile can have more than one bump: a grid first
    i = int(np.argmax([ll(v) for v in grid]))
    lam = float(minimize_scalar(lambda v: -ll(v), bounds=(grid[max(i - 1, 0)], grid[min(i + 1, len(grid) - 1)]),
                                method="bounded", options={"xatol": 1e-12}).x)
    top, at_bound = ll(lam), abs(lam) >= 6 - 1e-6
    h = 1e-3 * max(1.0, abs(lam))
    d2 = (ll(lam + h) - 2 * top + ll(lam - h)) / h ** 2
    se = float(1 / np.sqrt(-d2)) if d2 < 0 and not at_bound else None
    w = _transform(u, lam)
    with np.errstate(over="ignore"):
        k = np.exp(lam * lg)                           # gm^l (inf refused just below)
    if not np.isfinite(k) or k == 0:
        raise ValueError("the outcome's scale raised to theta is beyond floating point; rescale it")
    b = k * np.linalg.solve(R, Q.T @ w)
    b[0] += lg if lam == 0 else np.expm1(lam * lg) / lam
    e = w - Q @ (Q.T @ w)
    if e @ e <= 1e-12 * float(np.sum((w - w.mean()) ** 2)):   # R² 1 to rounding: every number would be rounding
        raise ValueError("the variables fit the transformed outcome exactly, so its power is not identified")
    z = float(norm.ppf(0.975))
    tests = []
    for t in (-1.0, 0.0, 1.0):
        lt = ll(t)
        c = max(2 * (top - lt), 0.0)
        tests.append({"theta": t, "ll": lt, "chi2": c, "p": float(chi2.sf(c, 1))})
    return {"theta": lam, "se": se, "lo": None if se is None else lam - z * se, "hi": None if se is None else lam + z * se,
            "ll": top, "b": b.tolist(), "sigma": float(k * np.sqrt(e @ e / n)), "at_bound": at_bound, "tests": tests}
