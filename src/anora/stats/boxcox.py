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


def _transform(y, lam: float):
    """y(l): expm1 and log keep it accurate near l = 0."""
    ly = np.log(y)
    return ly if lam == 0 else np.expm1(lam * ly) / lam


def fit_boxcox(y, X) -> dict:
    """y: n positive values; X: n x p (the constant first). Returns {theta, se, lo, hi (its 95% interval), ll, b, sigma
    (OLS on y(theta), sigma the ML s), tests: [{theta, ll, chi2, p}] for -1, 0 and 1, at_bound}. at_bound: theta at the
    search's edge, -6 or 6, where the likelihood may still rise. ValueError for a y not all positive or constant, or
    a rank-deficient X."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n, p = X.shape
    if not (y > 0).all():
        raise ValueError("Box-Cox needs an outcome above 0 everywhere")
    if np.ptp(y) == 0:
        raise ValueError("the outcome is constant")
    Q, R = np.linalg.qr(X)
    if np.linalg.matrix_rank(R) < p:
        raise ValueError("the variables are collinear")
    slog = float(np.log(y).sum())

    def ll(lam: float) -> float:
        w = _transform(y, lam)
        e = w - Q @ (Q.T @ w)
        return -n / 2 * (np.log(2 * np.pi * float(e @ e) / n) + 1) + (lam - 1) * slog

    grid = np.linspace(-6, 6, 121)                     # the profile can have more than one bump: a grid first
    i = int(np.argmax([ll(v) for v in grid]))
    lam = float(minimize_scalar(lambda v: -ll(v), bounds=(grid[max(i - 1, 0)], grid[min(i + 1, len(grid) - 1)]),
                                method="bounded", options={"xatol": 1e-12}).x)
    h = 1e-4
    d2 = (ll(lam + h) - 2 * ll(lam) + ll(lam - h)) / h ** 2
    se = float(1 / np.sqrt(-d2)) if d2 < 0 else None
    w = _transform(y, lam)
    b = np.linalg.lstsq(X, w, rcond=None)[0]
    e = w - X @ b
    top = ll(lam)
    z = float(norm.ppf(0.975))
    return {"theta": lam, "se": se, "lo": None if se is None else lam - z * se, "hi": None if se is None else lam + z * se,
            "ll": top, "b": b.tolist(), "sigma": float(np.sqrt(e @ e / n)), "at_bound": abs(lam) >= 6 - 1e-6,
            "tests": [{"theta": t, "ll": ll(t), "chi2": max(2 * (top - ll(t)), 0.0),
                       "p": float(chi2.sf(max(2 * (top - ll(t)), 0.0), 1))} for t in (-1.0, 0.0, 1.0)]}
