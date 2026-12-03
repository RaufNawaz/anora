"""The zero-truncated Poisson model, the count part of a hurdle model (R's pscl::hurdle with zero.dist "binomial",
statsmodels' TruncatedLFPoisson): the positive counts, P(y | y > 0) = Poisson(y; mu) / (1 - exp(-mu)), log mu = X b
+ offset. Newton-Raphson with the analytic Hessian (the likelihood is concave in b), from the Poisson fit. The
covariance is the sandwich, robust (times n / (n - 1)) or clustered (times G / (G - 1)), as a Poisson test's.
"""
from __future__ import annotations

import numpy as np
from scipy.special import gammaln

MAX_ITER = 100


def _parts(b, X, y, off):
    """The zero-truncated Poisson log-likelihood, each unit's score and the Hessian at b."""
    mu = np.exp(X @ b + off)
    q = -np.expm1(-mu)                                 # 1 - exp(-mu), accurate for small mu
    h = mu / q                                         # E[y | y > 0]
    ll = float((y * np.log(mu) - mu - np.log(q) - gammaln(y + 1)).sum())
    w = mu * (q - mu * np.exp(-mu)) / (q * q)          # mu dh/dmu
    return ll, X * (y - h)[:, None], -(X * w[:, None]).T @ X


def fit_truncated_poisson(X, y, off=None, cl=None) -> dict:
    """X: n x k, y: positive counts, off: offset or None, cl: cluster labels or None. Returns {b, V, ll}.
    ValueError for a zero count, collinear columns or a fit that does not converge."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    if (y <= 0).any():
        raise ValueError("the truncated part is of the positive counts")
    off = np.zeros(n) if off is None else np.asarray(off, dtype=np.float64)
    if np.linalg.matrix_rank(X) < k:
        raise ValueError("the columns are collinear among the units with a positive count")
    b = np.linalg.lstsq(X, np.log(y) - off, rcond=None)[0]
    for _ in range(MAX_ITER):
        ll, S, H = _parts(b, X, y, off)
        step = np.linalg.solve(-H, S.sum(axis=0))
        lam = 1.0
        while lam > 1e-10 and _parts(b + lam * step, X, y, off)[0] < ll - 1e-12 * abs(ll):
            lam /= 2
        b = b + lam * step
        if np.abs(lam * step).max() < 1e-10 * (1 + np.abs(b).max()):
            break
    else:
        raise ValueError("the truncated Poisson fit did not converge")
    ll, S, H = _parts(b, X, y, off)
    Hi = np.linalg.inv(-H)
    if cl is None:
        meat = S.T @ S * n / (n - 1)
    else:
        _, gi = np.unique(np.asarray(cl), return_inverse=True)
        G = int(gi.max()) + 1
        if G < 2:
            raise ValueError("one cluster among the positive counts: a clustered covariance needs at least two")
        Sg = np.zeros((G, k))
        np.add.at(Sg, gi, S)
        meat = Sg.T @ Sg * G / (G - 1)
    return {"b": b.tolist(), "V": (Hi @ meat @ Hi).tolist(), "ll": ll}
