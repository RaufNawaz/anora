"""Two-stage least squares with one endogenous regressor, as Stata's ivregress 2sls ..., small and R's fixest::feols
(y ~ w | x ~ z) fit it: b = (X'Pz X)^-1 X'Pz y with Z the exogenous columns and the excluded instruments, the
residuals y - X b. Standard errors as an OLS test's (anora.stats.models.fit_ols): classical s2 (X'Pz X)^-1, robust
with n / (n - k), or clustered with G / (G - 1) (n - 1) / (n - k), p from t with n - k or G - 1 degrees of freedom.
With them: the first stage's test that the excluded instruments are all 0 (an F, Wald under the same kind of
covariance: estat firststage, fixest's ivwald), the endogeneity test by control function (the first-stage residual
added to the OLS fit, its t squared: estat endogenous, fixest's ivwh when classical), and Sargan's test of the
overidentifying restrictions (n R² of the residuals on Z; homoskedastic errors) when there is more than one
instrument. And the Anderson-Rubin test of b = 0 (the reduced form: y on Z, the instruments' Wald test), which
holds however weak the instruments are; with one instrument its 95% set for b, the b0 where the test of y - b0 x
on Z does not reject, a quadratic in b0 under any of the covariances: an interval, the line outside two values
(the first stage not significant at 5%) or every value (as Stata's weakiv and ivreg2's AR).
"""
from __future__ import annotations

import numpy as np
from scipy.stats import chi2
from scipy.stats import f as fdist
from scipy.stats import t as tdist

from anora.stats.mle import full_rank


def _vcov(A, Xh, u, n, k, cl, se):
    """The covariance of a linear estimator with bread A = (Xh'Xh)^-1 and scores Xh_i u_i, as fit_ols's."""
    if cl is not None:
        _, gi = np.unique(np.asarray(cl), return_inverse=True)
        G = int(gi.max()) + 1
        if G < 2:
            raise ValueError("one cluster: clustered standard errors need at least two")
        Sg = np.zeros((G, Xh.shape[1]))
        np.add.at(Sg, gi, Xh * u[:, None])
        return A @ (Sg.T @ Sg) @ A * G / (G - 1) * (n - 1) / (n - k), G - 1
    if se == "classical":
        return A * float(u @ u) / (n - k), n - k
    return A @ ((Xh * (u * u)[:, None]).T @ Xh) @ A * n / (n - k), n - k


def _ols(y, X, cl, se):
    """OLS of y on X: the coefficients, their covariance (the kind se and cl ask for), residuals and df."""
    A = np.linalg.inv(X.T @ X)
    b = A @ X.T @ y
    u = y - X @ b
    V, df = _vcov(A, X, u, len(y), X.shape[1], cl, se)
    return b, V, u, df


def _ar(y, xe, Z, m, cl, se):
    """The Anderson-Rubin test of b = 0 and, with one instrument (the last column of Z), its 95% set; F with the
    reduced form's degrees of freedom (n - columns of Z, or G - 1)."""
    _, Vr, _, df = _ols(y, Z, cl, se)
    pr = np.linalg.lstsq(Z, y, rcond=None)[0][-m:]
    try:
        stat = float(pr @ np.linalg.solve(Vr[-m:, -m:], pr)) / m
    except np.linalg.LinAlgError:
        return None
    out = {"F": stat, "df1": m, "df2": int(df), "p": float(fdist.sf(stat, m, df)), "kind": None, "lo": None, "hi": None}
    if m > 1:
        return out
    n, kz = Z.shape
    A = np.linalg.inv(Z.T @ Z)
    a = Z @ A[:, -1]                                   # the last coefficient is a . y
    ey, ex = y - Z @ (A @ (Z.T @ y)), xe - Z @ (A @ (Z.T @ xe))
    py, px = float(a @ y), float(a @ xe)
    if cl is not None:
        _, gi = np.unique(np.asarray(cl), return_inverse=True)
        G = int(gi.max()) + 1

        def cov(p, q):
            """Clustered covariance of the last coefficient's estimates from residuals p and q."""
            return float(np.bincount(gi, a * p, G) @ np.bincount(gi, a * q, G)) * G / (G - 1) * (n - 1) / (n - kz)
    elif se == "classical":
        def cov(p, q):
            """Classical covariance of the last coefficient's estimates from residuals p and q."""
            return float(p @ q) / (n - kz) * float(A[-1, -1])
    else:
        def cov(p, q):
            """Robust covariance of the last coefficient's estimates from residuals p and q."""
            return float(np.sum(a * a * p * q)) * n / (n - kz)
    q = float(fdist.isf(0.05, 1, df))
    # (py - b0 px)^2 <= q Var(py - b0 px): a2 b0^2 + b1 b0 + c0 <= 0
    a2, b1, c0 = px * px - q * cov(ex, ex), -2 * (py * px - q * cov(ey, ex)), py * py - q * cov(ey, ey)
    disc = b1 * b1 - 4 * a2 * c0
    if a2 > 0 and disc >= 0:
        r = np.sqrt(disc)
        out.update(kind="interval", lo=float((-b1 - r) / (2 * a2)), hi=float((-b1 + r) / (2 * a2)))
    elif a2 < 0 and disc > 0:
        r = np.sqrt(disc)
        out.update(kind="outside", lo=float((-b1 + r) / (2 * a2)), hi=float((-b1 - r) / (2 * a2)))
    else:
        out["kind"] = "all" if a2 <= 0 else "empty"
    return out


def fit_2sls(y, X, endo: int, Zx, cl=None, se: str = "robust") -> dict:
    """y: n; X: n x k, the constant first, column endo endogenous; Zx: n x m excluded instruments (m >= 1); cl:
    cluster labels or None; se: "classical" or else robust (ignored when clustered). Returns {b, V, p, df, first:
    {F, df1, df2, p, b, se (each instrument's first-stage coefficient)}, endog: {F, p}, sargan: {stat, df, p} or None,
    ar: {F, df1, df2, p, kind ("interval", "outside", "all", "empty"; None with several instruments), lo, hi}}.
    ValueError for collinear columns, one cluster, or instruments that do not move the endogenous column."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    Zx = np.asarray(Zx, dtype=np.float64).reshape(len(y), -1)
    n, k = X.shape
    m = Zx.shape[1]
    W = np.delete(X, endo, axis=1)
    Z = np.column_stack([W, Zx])
    if not full_rank(Z):   # judged on unit-length columns, as OLS's
        raise ValueError("the instruments are collinear with the test's other variables (or each other)")
    if not full_rank(X):
        raise ValueError("the test's columns are collinear")
    # first stage: the endogenous column on Z, the excluded instruments' joint Wald test under the same covariance
    g, Vg, v, df1 = _ols(X[:, endo], Z, cl, se)
    gz, Vz = g[-m:], Vg[-m:, -m:]
    xc = X[:, endo] - X[:, endo].mean()
    if float(v @ v) <= 1e-10 * float(xc @ xc):
        raise ValueError("the instruments predict the instrumented variable exactly (one may be the same variable)")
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
            "endog": {"F": He, "p": float(fdist.sf(He, 1, dfc))}, "sargan": sargan,
            "ar": _ar(y, X[:, endo], Z, m, cl, se)}
