"""Lagrange multiplier tests for spatial dependence after OLS (Anselin 1988; Anselin, Bera, Florax and Yoon 1996),
as GeoDa, PySAL spreg and spdep::lm.LMtests report them.

With e the OLS residuals, s2 = e'e / n, W row-standardised (an isolate keeps a zero row), M = I - X(X'X)^-1 X',
T = tr(W'W + WW) and D = (W X b)' M (W X b) / s2 + T:
    LM error         (e'We / s2)^2 / T                                         chi2(1)
    LM lag           (e'Wy / s2)^2 / D                                         chi2(1)
    robust LM error  (e'We / s2 - T/D e'Wy / s2)^2 / (T - T^2 / D)              chi2(1)
    robust LM lag    (e'Wy / s2 - e'We / s2)^2 / (D - T)                       chi2(1)
    SARMA            robust LM lag + LM error                                  chi2(2)
The robust forms hold under local misspecification of the other process. They point to a model to try,
they do not estimate one; and like every test here they are associations among areal units.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp
from scipy.stats import chi2

from anora.stats.mle import lstsq, rank


def _row_std(nb: list[list[int]], n: int):
    """W as (rows, cols, weights) for the sparse products, row-standardised; a link listed twice counts once."""
    nb = [list(dict.fromkeys(a)) for a in nb]
    r = np.array([i for i, a in enumerate(nb) for _ in a], dtype=np.intp)
    c = np.array([j for a in nb for j in a], dtype=np.intp)
    w = np.array([1.0 / len(a) for a in nb for _ in a])
    return r, c, w


def _csr(W, n):
    """W given as (rows, columns, weights) as an n x n scipy CSR matrix, for products with many columns."""
    r, c, w = W
    return sp.csr_matrix((w, (r, c)), shape=(n, n))


def _lag(W, v):
    """W v, for weights given as (rows, columns, weights)."""
    r, c, w = W
    out = np.zeros(len(v))
    np.add.at(out, r, w * v[c])
    return out


def _check_fit(y, X) -> None:
    """ValueError when y is constant or X fits it exactly: every spatial model is then undefined (the ML likelihood
    is unbounded, the GM moments divide by a zero variance). Both are measured against the uncentred y'y: rounding
    leaves about 1e-31 of it at any mean (centring or fitting y = 1e8 + x leaves ~1e-8 per unit), while real
    variation, even 1e8 + N(0, 1e-3), is 1e-22 of it or more."""
    yc = y - y.mean()
    yy = float(y @ y)
    if float(yc @ yc) <= 1e-26 * yy:
        raise ValueError("the outcome does not vary, so the spatial models are undefined")
    e = y - X @ lstsq(X, y)
    if float(e @ e) <= 1e-26 * yy:
        raise ValueError("the fit is exact (every residual is zero), so the spatial models are undefined")


def _T(W) -> float:
    """tr(W'W + WW) of a row-standardised W (rows, cols, weights): the sum of squared weights plus, over each link
    i -> j, w_ij w_ji."""
    r, c, w = W
    back = dict(zip(zip(r.tolist(), c.tolist()), w.tolist(), strict=True))
    return float((w * w).sum()) + sum(wij * back.get((j, i), 0.0) for i, j, wij in zip(r.tolist(), c.tolist(), w.tolist()))


def lm_tests(y, X, nb: list[list[int]]) -> dict:
    """y: n values; X: n x k regressors (the constant included); nb[i]: positions of unit i's neighbours.
    Returns {name: {"stat", "df", "p"}} for lm_error, lm_lag, rlm_error, rlm_lag and sarma. ValueError when no
    unit has a neighbour or the fit is exact (the tests are then undefined)."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n = len(y)
    W = _row_std(nb, n)
    b = lstsq(X, y)
    e = y - X @ b
    s2 = float(e @ e) / n
    if not any(nb):
        raise ValueError("no unit in the sample has a neighbour, so there is no spatial process to test")
    if s2 * n <= 1e-26 * float(y @ y):                      # R² = 1 to rounding, against y'y as _check_fit
        raise ValueError("the fit is exact (every residual is zero), so the LM tests are undefined")
    T = _T(W)
    WXb = _lag(W, X @ b)
    MWXb = WXb - X @ lstsq(X, WXb)
    D = float(WXb @ MWXb) / s2 + T
    if D - T <= 1e-12 * D:
        raise ValueError("the spatial lag of the fitted values lies in the regressors' span, so the lag tests are undefined")
    le = float(e @ _lag(W, e)) / s2
    ll = float(e @ _lag(W, y)) / s2
    stats = {
        "lm_error": (le * le / T, 1),
        "lm_lag": (ll * ll / D, 1),
        "rlm_error": ((le - T / D * ll) ** 2 / (T - T * T / D), 1),
        "rlm_lag": ((ll - le) ** 2 / (D - T), 1),
    }
    stats["sarma"] = (stats["rlm_lag"][0] + stats["lm_error"][0], 2)
    return {k: {"stat": s, "df": df, "p": float(chi2.sf(s, df))} for k, (s, df) in stats.items()}


def lm_durbin(y, X, Z, nb: list[list[int]], lm: dict) -> dict:
    """Koley and Bera's (2024) LM tests for the neighbours' averages W Z of the test's variables Z (n x q; the
    columns SLX and the Spatial Durbin model lag), as spreg's LMtests (lm_wx, lm_spdurbin, rlm_wx, rlm_durlag,
    lm_slxerr) when Z is every non-constant column of X: lm_wx that W Z adds nothing (q df); lm_sdm, rho and those
    coefficients jointly (q + 1); rlm_wx and rlm_lag_sdm, each robust to the other (lm_sdm less lm_lag, and less
    lm_wx); lm_slx_error, an error process and W Z jointly (lm_error plus lm_wx). lm: lm_tests(y, X, nb), whose
    checks (neighbours, an exact fit) these share. ValueError when W Z lies in X's span."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n = len(y)
    W = _row_std(nb, n)
    b = lstsq(X, y)
    e = y - X @ b
    s2 = float(e @ e) / n
    WZ = np.column_stack([_lag(W, z) for z in np.asarray(Z, dtype=np.float64).T])
    B = np.column_stack([_lag(W, X @ b), WZ])          # the score directions: rho (via W X b), then W Z
    MB = B - X @ lstsq(X, B)
    S = B.T @ MB                                       # B' M B: J22 less J21 J11^-1 J12 (spreg's), sigma's row zero
    if rank(S[1:, 1:]) < WZ.shape[1]:
        raise ValueError("the neighbours' averages of the variables lie in the regressors' span, so the WX tests are "
                         "undefined")
    g = WZ.T @ e
    wx = float(g @ np.linalg.solve(S[1:, 1:], g)) / s2
    S[0, 0] += _T(W) * s2                              # rho's information adds tr(W'W + WW) sigma^2
    d = np.r_[float(_lag(W, y) @ e), g] / s2
    sdm = float(d @ np.linalg.solve(S, d)) * s2
    q = WZ.shape[1]
    stats = {"lm_wx": (wx, q), "lm_sdm": (sdm, q + 1), "rlm_wx": (sdm - lm["lm_lag"]["stat"], q),
             "rlm_lag_sdm": (sdm - wx, 1), "lm_slx_error": (lm["lm_error"]["stat"] + wx, q + 1)}
    return {k: {"stat": s, "df": df, "p": float(chi2.sf(s, df))} for k, (s, df) in stats.items()}
