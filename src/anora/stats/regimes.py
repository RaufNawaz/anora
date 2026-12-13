"""Spatial regimes: an OLS fit with every coefficient, the intercept included, free to differ across regimes (a
province or district), and Chow's Wald tests that they do not, as spreg's OLS_Regimes reports them
(constant_regi="many", cols2regi="all", one error variance): for each column, chi2(R - 1) on its R - 1
differences from the first regime; jointly, chi2((R - 1) k). Covariance classical (s² = RSS / (n - R k)) or White's
with spreg's n / (n - R k) scaling (robust="white", which is HC1). A small p says the fit differs between regimes, not why.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import chi2

from anora.stats.mle import full_rank, lstsq


def chow(y, X, regimes, vc: str = "classical") -> dict:
    """y: n; X: n x k (the intercept first); regimes: n labels. Returns {labels, n_by, b: R x k, joint: {stat, df, p},
    cols: [{stat, df, p}] per column}. ValueError for fewer than 2 regimes, a regime with no more units than k, or a
    regime where X is rank-deficient."""
    if vc not in ("classical", "white"):
        raise ValueError(f"no covariance {vc!r}; the covariances are classical and white")
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n, k = X.shape
    labels, g = np.unique(np.asarray(regimes), return_inverse=True)
    R = len(labels)
    if R < 2:
        raise ValueError("one regime: there is nothing to compare")
    n_by = np.bincount(g, minlength=R)
    for r in range(R):
        if n_by[r] <= k:
            raise ValueError(f"regime {labels[r]} has {n_by[r]} units: too few to fit its own {k} coefficients")
        if not full_rank(X[g == r]):
            raise ValueError(f"in regime {labels[r]} a variable does not vary, or is a combination of the others, so "
                             "its own coefficients cannot all be fitted")
    Z = np.zeros((n, R * k))
    for r in range(R):
        Z[g == r, r * k:(r + 1) * k] = X[g == r]
    ZtZi = np.linalg.inv(Z.T @ Z)
    b = ZtZi @ (Z.T @ y)
    e = y - Z @ b
    for r in range(R):
        # uncentred y'y (rounding scales with the mean, as spatial _check_fit), and lstsq residuals: inv(Z'Z)'s
        # leave ~1e-22 of y'y on an exact fit with a mildly ill-conditioned X (y = 0.5 year - 1000)
        yr, Xr = y[g == r], X[g == r]
        er = yr - Xr @ lstsq(Xr, yr)
        if float(er @ er) <= 1e-26 * float(yr @ yr):
            raise ValueError(f"the fit in regime {labels[r]} is exact, so the tests are undefined")
    if vc == "classical":
        V = ZtZi * float(e @ e) / (n - R * k)
    else:
        S = Z * e[:, None]
        V = ZtZi @ (S.T @ S) @ ZtZi * n / (n - R * k)

    joint, cols = chow_wald(b, V, R, k)
    return {"labels": labels.tolist(), "n_by": n_by.tolist(), "b": b.reshape(R, k).tolist(), "joint": joint, "cols": cols}


def chow_wald(b, V, R: int, k: int) -> tuple[dict, list[dict]]:
    """Chow's Wald tests on b (regime by regime, k coefficients each, any further entries such as rho last) with
    covariance V: each column's R - 1 differences from the first regime, chi2(R - 1), and all of them,
    chi2((R - 1) k). Returns (joint, cols), each {stat, df, p}."""
    b, V = np.asarray(b, dtype=np.float64), np.asarray(V, dtype=np.float64)

    def wald(rows):
        """The Wald test that every contrast in rows is 0: {stat, df, p}."""
        C = np.array(rows)
        d = C @ b
        stat = float(d @ np.linalg.solve(C @ V @ C.T, d))
        return {"stat": stat, "df": len(rows), "p": float(chi2.sf(stat, len(rows)))}

    def contrasts(j):
        """One row per later regime: its coefficient of column j minus the first regime's."""
        out = []
        for r in range(1, R):
            c = np.zeros(len(b))
            c[j], c[r * k + j] = -1.0, 1.0
            out.append(c)
        return out

    return wald([c for j in range(k) for c in contrasts(j)]), [wald(contrasts(j)) for j in range(k)]
