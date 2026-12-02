"""Spatial regression models fitted by GMM, as PySAL spreg fits them.

The spatial lag model y = rho W y + X b + e by spatial two-stage least squares (Kelejian and Prucha 1998), as
PySAL spreg's GM_Lag fits it with its defaults: W row-standardised (an isolate keeps a zero row), W y instrumented
by W X (the regressors' lags, the constant left out), the standard errors homoskedastic (sigma² = e'e / n) or
White's (HC0, spreg's robust="white"), z-tests. With |rho| < 1, b / (1 - rho) is the average change in y per unit
of x once the feedback through neighbours is counted (spreg's "simple" total, LeSage and Pace 2009). The Spatial
Durbin model is this on [X, W x]: spreg's slx_lags=1 gives the same fit (its instruments W² x span the same space).

The spatial error model y = X b + u, u = lambda W u + e, as spreg's GM_Error: lambda from Kelejian and Prucha's
(1999) three moments of the OLS residuals (minimised here to the end, spreg stops its L-BFGS-B earlier, so they
agree to about 1e-6 where spreg's search reaches the minimum; in small samples it can stop short, often at
±0.99, and anora's lambda has the lower objective), then OLS on the filtered y - lambda W y and X - lambda W X, sigma² = e'e / n. lambda gets
no standard error (spreg reports none either).
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize_scalar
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


LAMBDA_BOUND = 0.99                                    # spreg's bounds on lambda


def gm_error(y, X, nb: list[list[int]]) -> dict:
    """y: n; X: n x k (the constant first); nb[i]: positions of unit i's neighbours. Returns {b (k), lam, V (k x k),
    z, p, sig2, at_bound}. ValueError when no unit has a neighbour or the filtered regressors are collinear."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n, k = X.shape
    if not any(nb):
        raise ValueError("no unit in the sample has a neighbour, so there is no spatial error process")
    W = _row_std(nb, n)
    u = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
    wu = _lag(W, u)
    wwu = _lag(W, wu)
    w = W[2]                                           # tr(W'W): the sum of squared weights
    trWtW = float(w @ w)
    G = np.array([[2 * u @ wu, -wu @ wu, n], [2 * wu @ wwu, -wwu @ wwu, trWtW],
                  [u @ wwu + wu @ wu, -wu @ wwu, 0.0]]) / n
    g = np.array([u @ u, wu @ wu, u @ wu]) / n

    def ssr(lam):                                      # sigma² enters linearly: its best value, kept at 0 or more
        a = g - G[:, 0] * lam - G[:, 1] * lam * lam
        s2 = max(float(G[:, 2] @ a) / float(G[:, 2] @ G[:, 2]), 0.0)
        res = a - G[:, 2] * s2
        return float(res @ res)

    grid = np.linspace(-LAMBDA_BOUND, LAMBDA_BOUND, 199)   # quartic in lambda: start from the best grid point
    i = int(np.argmin([ssr(v) for v in grid]))
    lo, hi = grid[max(i - 1, 0)], grid[min(i + 1, len(grid) - 1)]
    lam = float(minimize_scalar(ssr, bounds=(lo, hi), method="bounded", options={"xatol": 1e-13}).x)
    xs = X - lam * np.column_stack([_lag(W, X[:, j]) for j in range(k)])
    ys = y - lam * _lag(W, y)
    if np.linalg.matrix_rank(xs) < k:
        raise ValueError("the filtered regressors are collinear")
    xtxi = np.linalg.inv(xs.T @ xs)
    b = xtxi @ xs.T @ ys
    es = ys - xs @ b
    sig2 = float(es @ es) / n
    V = sig2 * xtxi
    se = np.sqrt(np.maximum(np.diag(V), 0))
    z = b / se
    return {"b": b.tolist(), "lam": lam, "V": V.tolist(), "z": z.tolist(),
            "p": [float(2 * norm.sf(abs(v))) for v in z], "sig2": sig2,
            "at_bound": abs(lam) >= LAMBDA_BOUND - 1e-6}


MORAN_PERMS = 999
MORAN_MAX_WORK = 50_000_000                            # n * permutations: past this, I without a p


def resid_moran(e, nb: list[list[int]], perms: int = MORAN_PERMS, seed: int = 1) -> dict:
    """Moran's I of a model's residuals e under row-standardised W (isolates contribute nothing), with a
    permutation pseudo p, (1 + #{I* >= I}) / (perms + 1), one-sided for positive dependence as GeoDa's; p is None
    when n times perms passes MORAN_MAX_WORK. The analytic moments for OLS residuals do not hold for these."""
    e = np.asarray(e, dtype=np.float64)
    n = len(e)
    W = _row_std(nb, n)
    s0 = sum(1 for a in nb if a)
    z = e - e.mean()
    zz = float(z @ z)
    if s0 == 0 or zz == 0:
        return {"I": None, "p": None, "perms": 0}
    i0 = n / s0 * float(z @ _lag(W, z)) / zz
    if n * perms > MORAN_MAX_WORK:
        return {"I": i0, "p": None, "perms": 0}
    r, c, w = W
    rng = np.random.default_rng(seed)
    hits = 0
    for start in range(0, perms, 100):
        m = min(100, perms - start)
        Z = z[np.argsort(rng.random((m, n)), axis=1)]
        L = np.zeros((m, n))
        np.add.at(L.T, r, (w * Z[:, c]).T)
        hits += int((n / s0 * (Z * L).sum(axis=1) / zz >= i0 - 1e-12 * abs(i0)).sum())
    return {"I": i0, "p": (1 + hits) / (perms + 1), "perms": perms}


def mean_direct(nb: list[list[int]], rho: float) -> float | None:
    """tr((I - rho W)^-1) / n, the average own-unit multiplier of a lag model (LeSage and Pace 2009; spreg's "full"
    spat_impacts), with W row-standardised. A unit's own y moves by it per unit of its own x b; the rest of
    1 / (1 - rho) is through its neighbours. None when |rho| >= 1 or there are more than ML_MAX units (a dense
    n x n solve). For the Spatial Durbin model, tr((I - rho W)^-1 W) / n = (mean_direct - 1) / rho."""
    from anora.spatial.ml import ML_MAX, _dense
    n = len(nb)
    if abs(rho) >= 1 or n > ML_MAX:
        return None
    return float(np.trace(np.linalg.inv(np.eye(n) - rho * _dense(nb, n)))) / n
