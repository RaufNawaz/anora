"""The spatial lag model y = rho W y + X b + e by spatial two-stage least squares (Kelejian and Prucha 1998), as
PySAL spreg's GM_Lag fits it with its defaults: W row-standardised (an isolate keeps a zero row), W y instrumented
by W X (the regressors' lags, the constant left out), the standard errors homoskedastic (sigma² = e'e / n) or
White's (HC0, spreg's robust="white"), z-tests. With |rho| < 1, b / (1 - rho) is the average change in y per unit
of x once the feedback through neighbours is counted (spreg's "simple" total, LeSage and Pace 2009).
"""
from __future__ import annotations

import numpy as np
from scipy.stats import norm

from anora.spatial.lmtests import _lag, _row_std


def gm_lag(y, X, nb: list[list[int]], robust: bool = False) -> dict:
    """y: n; X: n x k (the constant first); nb[i]: positions of unit i's neighbours. Returns {b (k), rho, V
    ((k + 1) x (k + 1), b then rho), z, p, sig2}. ValueError when no unit has a neighbour or W y is not identified
    (its instruments add nothing to X)."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n, k = X.shape
    if not any(nb):
        raise ValueError("no unit in the sample has a neighbour, so there is no spatial lag")
    W = _row_std(nb, n)
    Wy = _lag(W, y)
    WX = np.column_stack([_lag(W, X[:, j]) for j in range(1, k)]) if k > 1 else np.empty((n, 0))
    H = np.column_stack([X, WX])
    Z = np.column_stack([X, Wy])
    if np.linalg.matrix_rank(H) <= np.linalg.matrix_rank(X):
        raise ValueError("the neighbours' averages of the regressors add nothing to them, so W y is not identified")
    Zh = H @ np.linalg.lstsq(H, Z, rcond=None)[0]           # Z projected on the instruments
    A = Zh.T @ Zh
    if np.linalg.matrix_rank(A) < k + 1:
        raise ValueError("the instrumented regressors are collinear")
    Ai = np.linalg.inv(A)
    d = Ai @ Zh.T @ y
    e = y - Z @ d
    sig2 = float(e @ e) / n
    V = Ai @ ((Zh * (e * e)[:, None]).T @ Zh) @ Ai if robust else sig2 * Ai
    se = np.sqrt(np.maximum(np.diag(V), 0))
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.where(se > 0, d / se, np.nan)
    return {"b": d[:k].tolist(), "rho": float(d[k]), "V": V.tolist(), "z": z.tolist(),
            "p": [float(2 * norm.sf(abs(v))) if np.isfinite(v) else None for v in z], "sig2": sig2}
