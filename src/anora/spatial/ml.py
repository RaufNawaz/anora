"""The spatial lag and spatial error models by maximum likelihood, as PySAL spreg's ML_Lag and ML_Error (method
"full", GeoDa's defaults) fit them: W row-standardised (an isolate keeps a zero row), the parameter found on (-1, 1)
by maximising the concentrated log likelihood, log|I - rho W| from W's eigenvalues, and the standard errors from
the information matrix (spreg's; homoskedastic). Dense n x n algebra, so at most ML_MAX units.

Where spreg stops its search at xatol 1e-7 and approximates (I - rho W)^-1 X b by a power series, this searches
to the end and solves exactly, so the two agree to about 1e-6.
"""
from __future__ import annotations

import functools

import numpy as np
import scipy.sparse as sp
from scipy.optimize import minimize_scalar
from scipy.stats import norm

from anora.spatial.lmtests import _check_fit, _lag, _row_std

ML_MAX = 3000


def _dense(nb, n):
    """The row-standardised weights as a dense n x n matrix."""
    r, c, w = _row_std(nb, n)
    W = np.zeros((n, n))
    W[r, c] = w
    return W


def _sparse(nb, n):
    """Row-standardised W as a sparse matrix: W @ dense is O(links x n), not O(n³)."""
    r, c, w = _row_std(nb, n)
    return sp.csr_matrix((w, (r, c)), shape=(n, n))


def _setup(y, X, nb):
    """The checked inputs (y, X, n, dense W, W's eigenvalues) shared by every ML fit; ValueError over ML_MAX units,
    with no neighbours, collinear columns, a constant outcome, or an exact fit (zero residuals leave the likelihood unbounded)."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n = len(y)
    if n > ML_MAX:
        raise ValueError(f"{n:,} units: maximum likelihood here is for at most {ML_MAX:,} (it inverts an n x n matrix)")
    if not any(nb):
        raise ValueError("no unit in the sample has a neighbour, so there is no spatial process")
    if np.linalg.matrix_rank(X) < X.shape[1]:
        raise ValueError("the columns are collinear")
    _check_fit(y, X)
    W = _dense(nb, n)
    return y, X, n, W, _eigvals(tuple(tuple(int(j) for j in a) for a in nb))


@functools.lru_cache(maxsize=2)
def _eigvals(nb: tuple) -> np.ndarray:
    """W's eigenvalues, once per neighbour list: the lag, error and Durbin fits of one refit share them (O(n³)).
    Symmetric when every link goes both ways, then from D^-1/2 A D^-1/2, which has the same eigenvalues."""
    n = len(nb)
    A = np.zeros((n, n))
    for i, a in enumerate(nb):
        A[i, list(a)] = 1.0
    if np.array_equal(A, A.T):
        d = A.sum(axis=1)
        s = np.where(d > 0, 1 / np.sqrt(np.where(d > 0, d, 1)), 0.0)
        return np.linalg.eigvalsh(A * s[:, None] * s[None, :]).astype(complex)
    return np.linalg.eigvals(_dense(list(nb), n))


def _logdet(rho, ev) -> float:
    """log det(I - rho W) from W's eigenvalues ev."""
    return float(np.sum(np.log(1 - rho * ev)).real)


def _search(f):
    """The minimiser of f on (-1, 1): the lowest point of a grid, refined by a bounded search between its
    neighbours."""
    grid = np.linspace(-0.99, 0.99, 199)              # the concentrated likelihood can have more than one peak
    i = int(np.argmin([f(v) for v in grid]))
    lo, hi = (-1 + 1e-9 if i == 0 else grid[i - 1]), (1 - 1e-9 if i == len(grid) - 1 else grid[i + 1])
    return float(minimize_scalar(f, bounds=(lo, hi), method="bounded", options={"xatol": 1e-12}).x)


def _traces(rho, W):
    """tr(W A), tr((W A)(W A)'), tr((W A)²) and W A, A = (I - rho W)^-1: the information matrix's traces."""
    n = len(W)
    WAi = sp.csr_matrix(W) @ np.linalg.inv(np.eye(n) - rho * W)               # sparse W: one n³ step, not two
    return float(np.trace(WAi)), float(np.sum(WAi * WAi.T)), float(np.sum(WAi * WAi)), WAi


def ml_lag(y, X, nb) -> dict:
    """y: n; X: n x k (the constant first); nb[i]: positions of unit i's neighbours. Returns {b (k), rho, V ((k + 1)
    x (k + 1), b then rho), z, p, sig2, ll}. ValueError over ML_MAX units, with no neighbours, or collinear X."""
    y, X, n, W, ev = _setup(y, X, nb)
    k = X.shape[1]
    Wy = _lag(_row_std(nb, n), y)
    b0 = np.linalg.lstsq(X, y, rcond=None)[0]
    b1 = np.linalg.lstsq(X, Wy, rcond=None)[0]
    e0, e1 = y - X @ b0, Wy - X @ b1

    def nll(rho):
        """The concentrated negative log-likelihood at rho."""
        er = e0 - rho * e1
        return n / 2 * np.log(float(er @ er) / n) - _logdet(rho, ev)

    rho = _search(nll)
    b = b0 - rho * b1
    u = e0 - rho * e1
    sig2 = float(u @ u) / n
    tr1, tr2, tr3, WAi = _traces(rho, W)
    wpy = WAi @ (X @ b)                                # W (I - rho W)^-1 X b
    info = np.zeros((k + 2, k + 2))
    info[:k, :k] = X.T @ X / sig2
    info[:k, k] = info[k, :k] = X.T @ wpy / sig2
    info[k, k] = tr2 + tr3 + float(wpy @ wpy) / sig2
    info[k, k + 1] = info[k + 1, k] = tr1 / sig2
    info[k + 1, k + 1] = n / (2 * sig2 ** 2)
    V = np.linalg.inv(info)[:k + 1, :k + 1]
    d = np.r_[b, rho]
    z = d / np.sqrt(np.diag(V))
    ll = -nll(rho) - n / 2 * np.log(2 * np.pi) - n / 2
    return {"b": b.tolist(), "rho": rho, "V": V.tolist(), "z": z.tolist(), "p": [float(2 * norm.sf(abs(v))) for v in z],
            "sig2": sig2, "ll": float(ll)}


def ml_error(y, X, nb) -> dict:
    """As ml_lag for y = X b + u, u = lambda W u + e. Returns {b (k), lam, V ((k + 1) x (k + 1), b then lambda; the
    two blocks independent, as spreg's), z, p, sig2, ll}."""
    y, X, n, W, ev = _setup(y, X, nb)
    k = X.shape[1]
    Wr = _row_std(nb, n)
    Wy = _lag(Wr, y)
    WX = np.column_stack([_lag(Wr, X[:, j]) for j in range(k)])

    def filtered(lam):
        """The coefficients, residuals and filtered X of the regression filtered by (I - lam W)."""
        ys, xs = y - lam * Wy, X - lam * WX
        b = np.linalg.lstsq(xs, ys, rcond=None)[0]
        e = ys - xs @ b
        return b, e, xs

    def nll(lam):
        """The concentrated negative log-likelihood at lam."""
        _, e, _ = filtered(lam)
        return n / 2 * np.log(float(e @ e) / n) - _logdet(lam, ev)

    lam = _search(nll)
    b, e, xs = filtered(lam)
    sig2 = float(e @ e) / n
    tr1, tr2, tr3, _ = _traces(lam, W)
    vl = np.linalg.inv(np.array([[tr2 + tr3, tr1 / sig2], [tr1 / sig2, n / (2 * sig2 ** 2)]]))
    V = np.zeros((k + 1, k + 1))
    V[:k, :k] = sig2 * np.linalg.inv(xs.T @ xs)
    V[k, k] = vl[0, 0]
    d = np.r_[b, lam]
    z = d / np.sqrt(np.diag(V))
    ll = -nll(lam) - n / 2 * np.log(2 * np.pi) - n / 2
    return {"b": b.tolist(), "lam": lam, "V": V.tolist(), "z": z.tolist(), "p": [float(2 * norm.sf(abs(v))) for v in z],
            "sig2": sig2, "ll": float(ll)}


def ml_sac(y, X, nb) -> dict:
    """The SAC (SARAR) model, y = rho W y + X b + u, u = lambda W u + e, one W for both, by maximum likelihood as R
    spatialreg's sacsarlm (method "eigen"): the log likelihood concentrated on (rho, lambda), maximised over (-1, 1)²
    from the best point of a grid, and the asymptotic covariance from sacsarlm's information matrix. Returns {b (k),
    rho, lam, V ((k + 2) x (k + 2), b then rho then lambda), z, p, sig2, ll}. ValueError as ml_lag."""
    from scipy.optimize import minimize
    y, X, n, W, ev = _setup(y, X, nb)
    k = X.shape[1]
    Wr = _row_std(nb, n)
    Wy = _lag(Wr, y)
    WWy = _lag(Wr, Wy)
    WX = np.column_stack([_lag(Wr, X[:, j]) for j in range(k)])

    def filtered(rho, lam):                            # (I - lam W)(I - rho W) y on (I - lam W) X
        """The coefficients, residuals and filtered X at (rho, lam)."""
        ys = y - (rho + lam) * Wy + rho * lam * WWy
        xs = X - lam * WX
        b = np.linalg.lstsq(xs, ys, rcond=None)[0]
        return b, ys - xs @ b, xs

    def nll(pr):
        """The concentrated negative log-likelihood at (rho, lam); infinite outside (-1, 1)."""
        rho, lam = pr
        if max(abs(rho), abs(lam)) >= 1:
            return np.inf
        e = filtered(rho, lam)[1]
        return n / 2 * np.log(float(e @ e) / n) - _logdet(rho, ev) - _logdet(lam, ev)

    grid = np.linspace(-0.95, 0.95, 39)                # the surface can have more than one peak
    start = min(((r, m) for r in grid for m in grid), key=nll)
    res = minimize(nll, start, method="Nelder-Mead", options={"xatol": 1e-12, "fatol": 1e-14, "maxiter": 20000})
    rho, lam = (float(v) for v in res.x)
    b, e, _ = filtered(rho, lam)
    s2 = float(e @ e) / n
    eye = np.eye(n)
    Ws = sp.csr_matrix(W)                              # products with W are sparse; three dense n³ steps remain
    AI, BI = np.linalg.inv(eye - rho * W), np.linalg.inv(eye - lam * W)
    WA, WB = Ws @ AI, Ws @ BI
    T = WA @ BI                                        # W A B^-1
    WT = Ws @ T
    BWABI = T - lam * WT                               # B W A B^-1, B = I - lam W
    Bx = X - lam * (Ws @ X)
    v = WA @ (X @ b)
    BWAxb = v - lam * (Ws @ v)
    info = np.zeros((k + 3, k + 3))                    # sigma², rho, lambda, b: sacsarlm's asyvar
    info[3:, 3:] = Bx.T @ Bx / s2
    info[0, 0] = n / (2 * s2 * s2)
    info[1, 1] = float(np.sum(WA * WA.T)) + float(np.sum(BWABI * BWABI)) + float(BWAxb @ BWAxb) / s2
    info[2, 2] = float(np.sum(WB * WB.T)) + float(np.sum(WB * WB))
    info[1, 3:] = info[3:, 1] = Bx.T @ BWAxb / s2
    info[1, 0] = info[0, 1] = float(np.trace(WA)) / s2
    info[2, 0] = info[0, 2] = float(np.trace(WB)) / s2
    info[2, 1] = info[1, 2] = float(np.sum(WB * BWABI)) + float(np.trace(WT))
    Vall = np.linalg.inv(info)
    order = [*range(3, k + 3), 1, 2]
    V = Vall[np.ix_(order, order)]
    d = np.r_[b, rho, lam]
    z = d / np.sqrt(np.diag(V))
    ll = -nll((rho, lam)) - n / 2 * np.log(2 * np.pi) - n / 2
    return {"b": b.tolist(), "rho": rho, "lam": lam, "V": V.tolist(), "z": z.tolist(),
            "p": [float(2 * norm.sf(abs(v))) for v in z], "sig2": s2, "ll": float(ll)}


def hausman(y, X, nb, er: dict) -> dict:
    """Pace and LeSage's (2008) spatial Hausman test of an ML error fit er (ml_error's): if the error model is right, OLS
    and it estimate the same b, and OLS's variance under that model is sig2 (X'X)^-1 X' A A' X (X'X)^-1 with A =
    (I - lambda W)^-1. H = d' (V_ols - V_sem)^-1 d over every coefficient, d = b_ols - b_sem, chi2(k) on |H|, as R
    spatialreg's Hausman.test. That uses A A in place of A A', so the two agree when W is symmetric (every unit with
    the same number of neighbours) and differ a little otherwise. Returns {stat, df, p}, or {error} when V_ols - V_sem
    cannot be inverted."""
    from scipy.stats import chi2
    y, X = np.asarray(y, dtype=np.float64), np.asarray(X, dtype=np.float64)
    n, k = X.shape
    R = np.linalg.inv(X.T @ X)
    from scipy.sparse.linalg import splu
    M = splu((sp.identity(n, format="csr") - er["lam"] * _sparse(nb, n)).T.tocsc()).solve(X)   # A' X, sparse LU
    Vo = er["sig2"] * R @ (M.T @ M) @ R
    d = R @ X.T @ y - np.asarray(er["b"])
    try:
        H = float(d @ np.linalg.solve(Vo - np.asarray(er["V"])[:k, :k], d))
    except np.linalg.LinAlgError:
        return {"error": "the difference of the two variances cannot be inverted"}
    return {"stat": H, "df": k, "p": float(chi2.sf(abs(H), k))}
