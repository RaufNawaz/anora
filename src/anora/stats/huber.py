"""Huber's M-estimator of a linear regression by iteratively reweighted least squares, as statsmodels' RLM fits it
with its defaults (HuberT, t = 1.345; the scale the MAD of the residuals about 0, updated each step; Huber's H1
covariance), iterated to the fixed point. Units with large residuals get weights under 1, so a few unusual units
move the coefficients less than in OLS. The H1 covariance assumes independent errors.

Fixed effects are swept out by weighted within-group demeaning (the same fit as their dummies, without the n x G
matrix), and units alone in their group are dropped first, as reghdfe drops singletons: their residual is 0
whatever the fit, which would pull the MAD toward 0.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import norm

from anora.stats.mle import full_rank

TUNE = 1.345
MAX_ITER = 1000
_MAD = float(norm.ppf(0.75))


def _demean(A, g, G, w):
    """A (n x m) minus its w-weighted mean in each group."""
    sw = np.bincount(g, weights=w, minlength=G)
    m = np.zeros((G, A.shape[1]))
    np.add.at(m, g, A * w[:, None])
    return A - (m / sw[:, None])[g]


def fit_huber(X, y, t: float = TUNE, groups=None) -> dict:
    """X: n x k (the intercept first), y: n, groups: each unit's fixed-effect group or None. Returns {b (k; with
    groups b[0] is None, the intercept absorbed), V (k x k, H1; None in the intercept's row and column with groups),
    scale, weights (n kept), keep (n booleans: False for a dropped singleton), iter}. ValueError for collinear
    columns, a perfect fit, or no convergence."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n0 = X.shape[0]
    keep = np.ones(n0, dtype=bool)
    if groups is not None:
        _, g0 = np.unique(np.asarray(groups), return_inverse=True)
        keep = np.bincount(g0)[g0] > 1
        _, g = np.unique(g0[keep], return_inverse=True)
        G = int(g.max()) + 1 if keep.any() else 0
        X, y = X[keep][:, 1:], y[keep]                 # the intercept is in the group means
    n, kk = X.shape
    kfull = kk + (G if groups is not None else 0)      # parameters of the dummy-variable fit
    if n <= kfull:
        raise ValueError("no residual degrees of freedom")

    def fit(w):
        """The weighted least-squares coefficients and residuals with weights w, within groups when they are
        given."""
        if groups is None:
            sw = np.sqrt(w)
            b = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)[0]
            return b, y - X @ b
        Xd, yd = _demean(X, g, G, w), _demean(y[:, None], g, G, w)[:, 0]
        sw = np.sqrt(w)
        b = np.linalg.lstsq(Xd * sw[:, None], yd * sw, rcond=None)[0]
        return b, yd - Xd @ b                          # the full fit's residuals: the group means fit exactly

    Xc = X if groups is None else _demean(X, g, G, np.ones(n))
    if not full_rank(Xc):
        raise ValueError("the columns are collinear")
    tiny = 1e-12 * max(float(np.std(y)), 1e-300)
    b, r = fit(np.ones(n))
    s = float(np.median(np.abs(r))) / _MAD
    for it in range(1, MAX_ITER + 1):
        if s <= tiny:
            raise ValueError("over half the units are fitted exactly, so the scale is 0")
        u = np.abs(r / s)
        w = np.where(u <= t, 1.0, t / np.maximum(u, t))
        bn, r = fit(w)
        sn = float(np.median(np.abs(r))) / _MAD
        done = np.abs(bn - b).max() <= 1e-12 * (1 + np.abs(bn).max()) and abs(sn - s) <= 1e-12 * max(s, 1e-300)
        b, s = bn, sn
        if done:
            break
    else:
        raise ValueError("the robust fit did not converge")
    if s <= tiny:
        raise ValueError("over half the units are fitted exactly, so the scale is 0")
    z = r / s
    psi = np.clip(z, -t, t)
    dpsi = (np.abs(z) <= t).astype(np.float64)
    m = float(dpsi.mean())
    if m == 0:
        raise ValueError("every unit is downweighted, so the H1 covariance is undefined")
    K = 1 + kfull / n * float(dpsi.var()) / m ** 2
    # (X'X)^-1's block for these columns: by Frisch-Waugh, that of the group-demeaned columns
    V = K ** 2 * (float((psi ** 2).sum()) / (n - kfull) * s ** 2) / m ** 2 * np.linalg.inv(Xc.T @ Xc)
    w = np.where(np.abs(z) <= t, 1.0, t / np.maximum(np.abs(z), t))
    if groups is not None:
        b = np.r_[np.nan, b]
        V = np.pad(V, ((1, 0), (1, 0)), constant_values=np.nan)
    return {"b": [None if np.isnan(v) else float(v) for v in b],
            "V": [[None if np.isnan(v) else float(v) for v in row] for row in V],
            "scale": s, "weights": w.tolist(), "keep": keep.tolist(), "iter": it}
