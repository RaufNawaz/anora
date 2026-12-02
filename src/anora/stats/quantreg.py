"""Quantile regression (Koenker and Bassett 1978; Stata's qreg, R's quantreg::rq): the coefficients that minimise
the sum of q |e| over positive residuals and (1 - q) |e| over negative ones, as a linear programme (HiGHS, interior point with crossover), so at
q = 0.5 the median of the outcome given the regressors. Standard errors as R's summary.rq(se = "ker"): Powell's
sandwich with a Gaussian kernel and the Hall-Sheather bandwidth, robust to heteroskedasticity, not to clustering;
t on n - k df. A coefficient describes how that quantile of the outcome moves with the variable in this sample.
"""
from __future__ import annotations

import numpy as np
from scipy import sparse
from scipy.optimize import linprog
from scipy.stats import norm, t

MAX_WORK = 1_000_000              # n x k: about 10 s at the limit


def bandwidth(q: float, n: int, alpha: float = 0.05) -> float:
    """quantreg's bandwidth.rq(hs = TRUE): Hall and Sheather (1988), on the probability scale."""
    z = norm.ppf(q)
    return n ** (-1 / 3) * norm.ppf(1 - alpha / 2) ** (2 / 3) * (1.5 * norm.pdf(z) ** 2 / (2 * z * z + 1)) ** (1 / 3)


def rq(y, X, q: float = 0.5) -> dict:
    """y: n; X: n x k (full column rank). Returns {b, se, t, p, df}. ValueError for q outside (0, 1), too few units,
    or a programme that does not solve."""
    if not 0 < q < 1:
        raise ValueError("the quantile must be between 0 and 1")
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n, k = X.shape
    if n <= k:
        raise ValueError(f"{n} units for {k} coefficients")
    if n * k > MAX_WORK:
        raise ValueError(f"{n:,} units and {k} coefficients (fixed effects included): a quantile regression here is "
                         f"limited to {MAX_WORK:,} units times coefficients")
    c = np.concatenate([np.zeros(k), np.full(n, q), np.full(n, 1 - q)])
    eye = sparse.identity(n, format="csc")
    A = sparse.hstack([sparse.csc_matrix(X), eye, -eye], format="csc")
    res = linprog(c, A_eq=A, b_eq=y, bounds=[(None, None)] * k + [(0, None)] * (2 * n), method="highs-ipm")
    if res.status != 0:
        raise ValueError(f"the quantile regression did not solve ({res.message})")
    b = res.x[:k]
    e = y - X @ b
    h = bandwidth(q, n)
    while q - h < 0 or q + h > 1:
        h /= 2
    iqr = float(np.quantile(e, 0.75) - np.quantile(e, 0.25))
    h = (norm.ppf(q + h) - norm.ppf(q - h)) * min(float(e.std(ddof=1)), iqr / 1.34)
    if not h > 0:                     # half the residuals or more tied at 0 (a zero-heavy or 0/1 outcome)
        raise ValueError("most residuals are tied at zero, so the kernel standard errors are undefined")
    f = norm.pdf(e / h) / h
    Hi = np.linalg.inv((X * f[:, None]).T @ X)
    V = q * (1 - q) * Hi @ (X.T @ X) @ Hi
    se = np.sqrt(np.diag(V))
    df = n - k
    tt = b / se
    return {"b": b.tolist(), "se": se.tolist(), "t": tt.tolist(), "p": (2 * t.sf(np.abs(tt), df)).tolist(), "df": df}
