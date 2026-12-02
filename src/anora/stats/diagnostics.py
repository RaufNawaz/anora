"""Specification checks of an OLS fit, as Stata's estat vif, hettest and ovtest and R's car/lmtest report them.

With X the design (the intercept first), e the OLS residuals and n the units:
    VIF          1 / (1 - R²_j), R²_j from x_j on every other column of X           one per named column
    Breusch-Pagan (Koenker's studentised form) n R² of e² on the named columns     chi2(number named)
    Jarque-Bera  n/6 (S² + (K - 3)² / 4), S and K the residuals' skewness, kurtosis chi2(2)
    RESET        F for adding ŷ², ŷ³, ŷ⁴ to X (Ramsey 1969, as Stata's ovtest)  F(3, n - rank - 3)
The checks describe the fit; a small p says the model's assumptions look strained here, not what to change.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import chi2, f


def _resid(X, v):
    return v - X @ np.linalg.lstsq(X, v, rcond=None)[0]


def _r2(X, v) -> float:
    vc = v - v.mean()
    tss = float(vc @ vc)
    if tss == 0.0:
        return 0.0
    r = _resid(X, v)
    return 1.0 - float(r @ r) / tss


def diagnostics(y, X, named: int) -> dict:
    """y: n values; X: n x k, column 0 the intercept, columns 1..named the variables to report (the rest, such as
    fixed-effect dummies, only conditioned on). Returns {vif: [float | None], bp, jb, reset: {stat, df, p}};
    a VIF is None when its column is an exact combination of the others. ValueError for an exact fit."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n = len(y)
    e = _resid(X, y)
    rss = float(e @ e)
    yc = y - y.mean()
    if rss <= 1e-20 * float(yc @ yc):
        raise ValueError("the fit is exact (every residual is zero), so the checks are undefined")
    vif = []
    for j in range(1, named + 1):
        r2 = _r2(np.delete(X, j, axis=1), X[:, j])
        vif.append(None if r2 >= 1 - 1e-12 else 1.0 / (1.0 - r2))
    bp = n * _r2(X[:, : named + 1], e * e)
    m = e - e.mean()
    s2 = float(m @ m) / n
    skew = float((m**3).mean()) / s2**1.5
    kurt = float((m**4).mean()) / s2**2
    jb = n / 6.0 * (skew**2 + (kurt - 3.0) ** 2 / 4.0)
    fit = y - e
    sd = fit.std()
    out = {"vif": vif, "bp": {"stat": bp, "df": named, "p": float(chi2.sf(bp, named))},
           "jb": {"stat": jb, "df": 2, "p": float(chi2.sf(jb, 2))}, "reset": None}
    if sd > 0:
        z = (fit - fit.mean()) / sd                     # same span as ŷ powers with the intercept; better scaled
        Xu = np.column_stack([X, z**2, z**3, z**4])
        rank = int(np.linalg.matrix_rank(Xu))
        q = rank - int(np.linalg.matrix_rank(X))
        eu = _resid(Xu, y)
        rss_u = float(eu @ eu)
        if q > 0 and n > rank and rss_u > 0:
            F = (rss - rss_u) / q / (rss_u / (n - rank))
            out["reset"] = {"stat": F, "df": [q, n - rank], "p": float(f.sf(F, q, n - rank))}
    return out
