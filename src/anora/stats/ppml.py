"""Poisson pseudo-maximum likelihood for an outcome 0 or above that need not be a count (Santos Silva and Tenreyro
2006; Stata's poisson, vce(robust) and ppmlhdfe, R's fixest::fepois): E[y | x] = exp(X b), fitted by the Poisson
score equations X'(y - mu) = 0, which hold whatever y's distribution, so the covariance is always the sandwich
(robust or clustered). Unlike OLS of log(y) it keeps the 0s and is consistent when the spread varies with x.

Units whose 0 a combination of the variables predicts exactly (separation, Santos Silva and Tenreyro 2010: X_i d < 0
at some 0s, X_i d = 0 at every positive y, so b runs along d and those units' mu to 0) have no finite fit and are
left out first, as ppmlhdfe does (Correia, Guimaraes and Zylkin 2019); a fixed-effect group whose outcome is 0
throughout is the common case.
"""
from __future__ import annotations

import numpy as np
from scipy.special import gammaln

from anora.stats.mle import full_rank, score_sandwich

MAX_ITER = 100


def separated_rows(X, y) -> np.ndarray:
    """A mask of the units to leave out: those whose 0 is predicted exactly. d lies in the null space of the rows with
    y > 0 (an orthonormal basis N from their SVD), X_0 N u <= 0 at the 0s, and a linear programme maximises
    -sum X_0 N u with u in [-1, 1]; the units with X_i N u < 0 are separated. Repeated until none is (the LP's optimum
    can leave a separable unit at exactly 0; the next pass catches it). Only 0s leave, so N is found once."""
    from scipy.optimize import linprog

    from anora.stats.logit import LP_SECONDS
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    pos = y > 0
    # Unit-free, scaled on the positive rows (the tolerances below are absolute): a 0 far out (x at 1e11 beside 1s)
    # must not shrink x among the positives under the rank cut and make its direction look null.
    m = np.abs(X[pos]).max(axis=0, initial=0.0)
    X = X / np.where(m > 0, m, np.where((a := np.abs(X).max(axis=0)) > 0, a, 1.0))
    if pos.any():
        # V' in full only when there are fewer rows than columns: else the k x k V' holds the null space, and the
        # n x n U of a full SVD would need gigabytes at 50,000 units
        _, sv, vt = np.linalg.svd(X[pos], full_matrices=int(pos.sum()) < X.shape[1])
        N = vt[int((sv > 1e-10 * sv[0]).sum()):].T
    else:
        N = np.eye(X.shape[1])
    out = np.zeros(len(y), dtype=bool)
    while True:
        zero = (y == 0) & ~out
        if not zero.any() or N.shape[1] == 0:
            return out
        A = X[zero] @ N
        A[np.abs(A).max(axis=1) <= 1e-9 * np.abs(X[zero]).max(axis=1)] = 0   # in the positives' span, to rounding
        r = linprog(A.sum(axis=0), A_ub=A, b_ub=np.zeros(len(A)), bounds=[(-1, 1)] * N.shape[1], method="highs",
                    options={"time_limit": LP_SECONDS})
        hit = np.zeros(len(y), dtype=bool)
        if r.status == 0:
            hit[np.flatnonzero(zero)] = A @ r.x < -1e-9
        if not hit.any():
            return out
        out |= hit


def fit_ppml(X, y, cl=None, ame_cols=()) -> dict:
    """X: n x k with the constant first, y: 0 or above (separated units already left out: separated_rows), cl:
    clusters or None. Returns {b, V (robust, n / (n - 1), or clustered, G / (G - 1), as Stata's poisson), ll (the
    Poisson quasi-log likelihood, with log Gamma(y + 1) for y!, as Stata's poisson reports it), mean_mu, ame, ame_se, iter}.
    ame_cols: the columns whose average slope of the expected outcome, mean(mu) b_c (margins, dydx), is wanted with
    its delta-method SE. ValueError for a negative outcome, all 0, collinear columns, or no convergence."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    k = X.shape[1]
    if (y < 0).any():
        raise ValueError("Poisson pseudo-likelihood is of an outcome 0 or above; this one has negative values")
    if y.max() == 0:
        raise ValueError("the outcome is 0 in every unit")
    if not full_rank(X):
        raise ValueError("the variables are collinear")
    b = np.zeros(k)
    b[0] = np.log(y.mean())                            # start: the constant at the mean (column 0 is the constant)

    def ll_of(b):
        eta = X @ b
        return float(y @ eta - np.exp(eta).sum())

    ll = ll_of(b)
    for it in range(1, MAX_ITER + 1):
        mu = np.exp(X @ b)
        step = np.linalg.solve((X * mu[:, None]).T @ X, X.T @ (y - mu))   # Newton on a concave log L
        t = 1.0
        while (new := ll_of(b + t * step)) < ll and t > 1e-10:
            t /= 2
        b, old, ll = b + t * step, ll, new
        if abs(ll - old) <= 1e-14 * (abs(ll) + 1) and np.abs(t * step).max() < 1e-10 * (1 + np.abs(b).max()):
            break
    else:
        raise ValueError("the Poisson pseudo-likelihood fit did not converge")
    ll -= float(gammaln(y + 1).sum())
    mu = np.exp(X @ b)
    V = score_sandwich(-(X * mu[:, None]).T @ X, X * (y - mu)[:, None], cl, robust=True)
    cols = list(ame_cols)
    m = float(mu.mean())
    # d ame_c / d b = mean(mu x) b_c + [c] mean(mu)
    G = np.outer(b[cols], (X * mu[:, None]).mean(axis=0)) + m * np.eye(k)[cols]
    return {"b": b.tolist(), "V": V.tolist(), "ll": ll, "mean_mu": m, "ame": (m * b[cols]).tolist(),
            "ame_se": np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", G, V, G), 0.0)).tolist(), "iter": it}
