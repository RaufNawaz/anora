"""Huber's M-estimator of a linear regression by iteratively reweighted least squares, as statsmodels' RLM fits it
with its defaults (HuberT, t = 1.345; the scale the MAD of the residuals about 0, updated each step; Huber's H1
covariance), iterated to the fixed point. Units with large residuals get weights under 1, so a few unusual units
move the coefficients less than in OLS. The H1 covariance assumes independent errors.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import norm

TUNE = 1.345
MAX_ITER = 1000
_MAD = float(norm.ppf(0.75))


def fit_huber(X, y, t: float = TUNE) -> dict:
    """X: n x k (the intercept included), y: n. Returns {b, V (k x k, H1), scale, weights (n), iter}.
    ValueError for collinear columns, a perfect fit, or no convergence."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    if np.linalg.matrix_rank(X) < k:
        raise ValueError("the columns are collinear")
    if n <= k:
        raise ValueError("no residual degrees of freedom")
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    r = y - X @ b
    s = float(np.median(np.abs(r))) / _MAD
    for it in range(1, MAX_ITER + 1):
        if s <= 0:
            raise ValueError("over half the units are fitted exactly, so the scale is 0")
        u = np.abs(r / s)
        w = np.where(u <= t, 1.0, t / np.maximum(u, t))
        sw = np.sqrt(w)
        bn = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)[0]
        r = y - X @ bn
        sn = float(np.median(np.abs(r))) / _MAD
        done = np.abs(bn - b).max() <= 1e-12 * (1 + np.abs(bn).max()) and abs(sn - s) <= 1e-12 * max(s, 1e-300)
        b, s = bn, sn
        if done:
            break
    else:
        raise ValueError("the robust fit did not converge")
    z = r / s
    psi = np.clip(z, -t, t)
    dpsi = (np.abs(z) <= t).astype(np.float64)
    m = float(dpsi.mean())
    if m == 0:
        raise ValueError("every unit is downweighted, so the H1 covariance is undefined")
    K = 1 + k / n * float(dpsi.var()) / m ** 2
    V = K ** 2 * (float((psi ** 2).sum()) / (n - k) * s ** 2) / m ** 2 * np.linalg.inv(X.T @ X)
    w = np.where(np.abs(z) <= t, 1.0, t / np.maximum(np.abs(z), t))
    return {"b": b.tolist(), "V": V.tolist(), "scale": s, "weights": w.tolist(), "iter": it}
