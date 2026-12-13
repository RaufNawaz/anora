"""CR2 cluster-robust covariance with Bell and McCaffrey (2002) degrees of freedom, as R's clubSandwich
(vcovCR type "CR2", coef_test "Satterthwaite") for an OLS fit with a working covariance of I.

Why: with few clusters the usual CR1 (Stata's) understates the variance and the normal or t(G - 1) reference
over-rejects; CR2 scales each cluster's residuals by (I - H_gg)^-1/2 and the Satterthwaite degrees of freedom
(often far below G - 1) set the t reference (Imbens and Kolesar 2016; Pustejovsky and Tipton 2018).

Nothing n x n is formed. H_gg = X_g M X_g' (M = (X'X)^-1) has rank at most k, so (I - H_gg)^-1/2 is I plus a
rank-k correction from the eigen decomposition of a k x k matrix. An eigenvalue of H_gg at 1 (a fixed effect
inside the cluster) gets 0, clubSandwich's pseudo-inverse."""

from __future__ import annotations

import numpy as np

TOL = 1e-12                                            # clubSandwich's Sym_power: 1 - lambda below this counts as 0


def cr2(X, y, cl, cols=None) -> dict:
    """X: n x k (full column rank), y: n, cl: each unit's cluster label, cols: the columns whose degrees of freedom
    are wanted (all by default; each costs G k^2, so a caller with fixed-effect dummies names its terms). Returns
    {V (k x k), df (k; None outside cols), G}: the CR2 covariance and each coefficient's Satterthwaite degrees of
    freedom. ValueError with fewer than 2 clusters."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    _, g = np.unique(np.asarray(cl), return_inverse=True)
    G = int(g.max()) + 1
    if G < 2:
        raise ValueError("CR2 needs at least 2 clusters")
    k = X.shape[1]
    M = np.linalg.inv(X.T @ X)
    e = y - X @ (M @ (X.T @ y))
    rows = [np.flatnonzero(g == c) for c in range(G)]
    meat = np.zeros((k, k))
    AX = []                                            # A_g X_g per cluster: both the meat and the df need it
    for r in rows:
        Xg = X[r]
        Q, R = np.linalg.qr(Xg)                        # H_gg = Q (R M R') Q'
        lam, U = np.linalg.eigh(R @ M @ R.T)
        U = Q @ U
        f = np.where(1 - lam > TOL, 1 / np.sqrt(np.clip(1 - lam, TOL, None)), 0.0) - 1   # (1 - lam)^-1/2 - 1
        AX.append(Xg + U @ (f[:, None] * (U.T @ Xg)))
        s = Xg.T @ (e[r] + U @ (f * (U.T @ e[r])))     # X_g' A_g e_g (A_g is symmetric)
        meat += np.outer(s, s)
    V = M @ meat @ M
    # Bell-McCaffrey: V_jj is sum_g (p_g' e)^2, e = (I - H) eps, p_g = embed(a_g), a_g = A_g X_g M c_j. Under eps ~ N(0, I)
    # its mean is sum_g ||G_g||^2 and its variance 2 sum_gh (G_g' G_h)^2, G_g = (I - H) p_g; df = 2 mean^2 / variance.
    # (I - H) is idempotent, so G_g' G_h = a_g'a_g [g = h] - B_g' M B_h, B_g = X_g' a_g.
    df = [None] * k
    for j in range(k) if cols is None else cols:
        c = M[:, j]
        a = [ax @ c for ax in AX]
        B = np.column_stack([X[r].T @ ag for r, ag in zip(rows, a, strict=True)])   # k x G
        P = -(B.T @ M @ B)
        P[np.diag_indices(G)] += [float(ag @ ag) for ag in a]
        df[j] = float(np.trace(P) ** 2 / np.sum(P * P))
    return {"V": V, "df": df, "G": G}
