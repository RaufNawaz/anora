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
from scipy.stats import chi2


def _row_std(nb: list[list[int]], n: int):
    """W as (rows, cols, weights) for the sparse products, row-standardised; a link listed twice counts once."""
    nb = [list(dict.fromkeys(a)) for a in nb]
    r = np.array([i for i, a in enumerate(nb) for _ in a], dtype=np.intp)
    c = np.array([j for a in nb for j in a], dtype=np.intp)
    w = np.array([1.0 / len(a) for a in nb for _ in a])
    return r, c, w


def _lag(W, v):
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
    e = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
    if float(e @ e) <= 1e-26 * yy:
        raise ValueError("the fit is exact (every residual is zero), so the spatial models are undefined")


def lm_tests(y, X, nb: list[list[int]]) -> dict:
    """y: n values; X: n x k regressors (the constant included); nb[i]: positions of unit i's neighbours.
    Returns {name: {"stat", "df", "p"}} for lm_error, lm_lag, rlm_error, rlm_lag and sarma. ValueError when no
    unit has a neighbour or the fit is exact (the tests are then undefined)."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n = len(y)
    W = _row_std(nb, n)
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ b
    s2 = float(e @ e) / n
    if not any(nb):
        raise ValueError("no unit in the sample has a neighbour, so there is no spatial process to test")
    if s2 * n <= 1e-26 * float(y @ y):                      # R² = 1 to rounding, against y'y as _check_fit
        raise ValueError("the fit is exact (every residual is zero), so the LM tests are undefined")
    r, c, w = W
    # tr(W'W) = sum of squared weights; tr(WW) = sum over i -> j of w_ij w_ji
    back = dict(zip(zip(r.tolist(), c.tolist()), w.tolist(), strict=True))
    T = float((w * w).sum()) + sum(wij * back.get((j, i), 0.0) for i, j, wij in zip(r.tolist(), c.tolist(), w.tolist()))
    WXb = _lag(W, X @ b)
    MWXb = WXb - X @ np.linalg.lstsq(X, WXb, rcond=None)[0]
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
