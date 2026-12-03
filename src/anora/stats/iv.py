"""Two-stage least squares with one endogenous regressor, as Stata's ivregress 2sls ..., small and R's fixest::feols
(y ~ w | x ~ z) fit it: b = (X'Pz X)^-1 X'Pz y with Z the exogenous columns and the excluded instruments, the
residuals y - X b. Standard errors as an OLS test's (anora.stats.models.fit_ols): classical s2 (X'Pz X)^-1, robust
with n / (n - k), or clustered with G / (G - 1) (n - 1) / (n - k), p from t with n - k or G - 1 degrees of freedom.
With them: the first stage's test that the excluded instruments are all 0 (an F, Wald under the same kind of
covariance: estat firststage, fixest's ivwald), the endogeneity test by control function (the first-stage residual
added to the OLS fit, its t squared: estat endogenous, fixest's ivwh when classical), and Sargan's test of the
overidentifying restrictions (n R² of the residuals on Z; homoskedastic errors) when there is more than one
instrument.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import chi2
from scipy.stats import f as fdist
from scipy.stats import t as tdist


def _vcov(A, Xh, u, n, k, cl, se):
    """The covariance of a linear estimator with bread A = (Xh'Xh)^-1 and scores Xh_i u_i, as fit_ols's."""
    if cl is not None:
        _, gi = np.unique(np.asarray(cl), return_inverse=True)
        G = int(gi.max()) + 1
        Sg = np.zeros((G, Xh.shape[1]))
        np.add.at(Sg, gi, Xh * u[:, None])
        return A @ (Sg.T @ Sg) @ A * G / (G - 1) * (n - 1) / (n - k), G - 1
    if se == "classical":
        return A * float(u @ u) / (n - k), n - k
    return A @ ((Xh * (u * u)[:, None]).T @ Xh) @ A * n / (n - k), n - k


def _ols(y, X, cl, se):
    A = np.linalg.inv(X.T @ X)
    b = A @ X.T @ y
    u = y - X @ b
    V, df = _vcov(A, X, u, len(y), X.shape[1], cl, se)
    return b, V, u, df


def fit_2sls(y, X, endo: int, Zx, cl=None, se: str = "robust") -> dict:
    """y: n; X: n x k, the constant first, column endo endogenous; Zx: n x m excluded instruments (m >= 1); cl:
    cluster labels or None; se: "classical" or else robust (ignored when clustered). Returns {b, V, p, df, first:
    {F, df1, df2, p, b, se (each instrument's first-stage coefficient)}, endog: {F, p}, sargan: {stat, df, p} or None}.
    ValueError for collinear columns or instruments that do not move the endogenous column."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    Zx = np.asarray(Zx, dtype=np.float64).reshape(len(y), -1)
    n, k = X.shape
    m = Zx.shape[1]
    W = np.delete(X, endo, axis=1)
    Z = np.column_stack([W, Zx])
    if np.linalg.matrix_rank(Z) < Z.shape[1]:
        raise ValueError("the instruments are collinear with the test's other variables (or each other)")
    if np.linalg.matrix_rank(X) < k:
        raise ValueError("the test's columns are collinear")
    # first stage: the endogenous column on Z, the excluded instruments' joint Wald test under the same covariance
    g, Vg, v, df1 = _ols(X[:, endo], Z, cl, se)
    gz, Vz = g[-m:], Vg[-m:, -m:]
    try:
        Ff = float(gz @ np.linalg.solve(Vz, gz)) / m
    except np.linalg.LinAlgError:
        raise ValueError("the instruments' first-stage covariance is singular") from None
    Xh = X.copy()
    Xh[:, endo] = X[:, endo] - v                       # the fitted values: Pz X (the exogenous columns are in Z)
    A = np.linalg.inv(Xh.T @ Xh)
    b = A @ Xh.T @ y
    u = y - X @ b
    V, df = _vcov(A, Xh, u, n, k, cl, se)
    sd = np.sqrt(np.maximum(np.diag(V), 0.0))
    p = [float(2 * tdist.sf(abs(bj / s), df)) if s > 0 else None for bj, s in zip(b, sd, strict=True)]
    # endogeneity: the first-stage residual in the OLS fit (the control function), its Wald test
    bc, Vc, _, dfc = _ols(y, np.column_stack([X, v]), cl, se)
    He = float(bc[-1] ** 2 / Vc[-1, -1])
    sargan = None
    if m > 1:
        e = u - Z @ np.linalg.lstsq(Z, u, rcond=None)[0]
        r2 = 1 - float(e @ e) / float((u - u.mean()) @ (u - u.mean()))
        stat = n * r2
        sargan = {"stat": stat, "df": m - 1, "p": float(chi2.sf(stat, m - 1))}
    return {"b": b.tolist(), "V": V.tolist(), "p": p, "df": int(df),
            "first": {"F": Ff, "df1": m, "df2": int(df1), "p": float(fdist.sf(Ff, m, df1)),
                      "b": gz.tolist(), "se": np.sqrt(np.maximum(np.diag(Vz), 0.0)).tolist()},
            "endog": {"F": He, "p": float(fdist.sf(He, 1, dfc))}, "sargan": sargan}
