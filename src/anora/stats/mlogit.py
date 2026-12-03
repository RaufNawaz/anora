"""Multinomial logit for an outcome with a few unordered values, as Stata's mlogit (R's nnet::multinom): P(y = j) =
exp(x'b_j) / sum_l exp(x'b_l), with b = 0 for the base value (Stata's default base: the most frequent value, the
lowest of any tie). Newton-Raphson on the analytic Hessian (log L is concave); the covariance the inverse
information, robust (times n / (n - 1), vce(robust)) or clustered (times G / (G - 1), vce(cluster)), as
anora.stats.mle.score_sandwich gives every other likelihood model here.
"""
from __future__ import annotations

import numpy as np
from scipy.special import log_softmax, softmax

from anora.stats.mle import score_sandwich

MAX_ITER = 200
NOT_FINITE = ("a variable predicts some value perfectly for some units (separation), or is collinear with others, so "
              "the multinomial logit's coefficients are not finite")


def fit_mlogit(X, y, cl=None, robust: bool = True, ame_cols=()) -> dict:
    """X: n x k with the constant, y: the outcome (its distinct values, sorted, are the J levels), cl: cluster labels
    or None, robust: the sandwich (else the inverse information, when cl is None). ame_cols: the columns whose
    average slope of each value's chance is wanted (Stata's margins, dydx(x) predict(outcome(#)), x continuous).
    Returns {levels, counts, base (the base level's index), B (J x k, the base's row 0), V ((J - 1) k square, the
    non-base equations in level order, k coefficients each, as Stata's e(V)), ll, ll0, ame (J x len(ame_cols)),
    ame_se, iter}. ValueError for fewer than 3 levels, one cluster, or no finite maximum (a variable predicts some value
    perfectly, so a coefficient runs off, or the columns are collinear)."""
    X = np.asarray(X, dtype=np.float64)
    levels, yi, counts = np.unique(np.asarray(y, dtype=np.float64), return_inverse=True, return_counts=True)
    n, k = X.shape
    J = len(levels)
    if J < 3:
        raise ValueError("a multinomial logit needs an outcome with at least 3 values; with 2 it is a logit")
    if cl is not None and len(np.unique(np.asarray(cl))) < 2:
        raise ValueError("the units left are all in one cluster, so clustered standard errors are not defined")
    base = int(np.argmax(counts))                      # the first of the most frequent: Stata's tie rule
    rest = [j for j in range(J) if j != base]
    Y = np.zeros((n, J))
    Y[np.arange(n), yi] = 1.0

    def B_of(th):
        """The J x k coefficients, the base's row 0."""
        B = np.zeros((J, k))
        B[rest] = th.reshape(J - 1, k)
        return B

    def ll_of(th):
        """log L at th."""
        return float((Y * log_softmax(X @ B_of(th).T, axis=1)).sum())

    def derivs(th):
        """(scores n x (J - 1) k, Hessian): eq j's score X (Y_j - P_j); block (j, l) -X' diag(P_j (d_jl - P_l)) X."""
        P = softmax(X @ B_of(th).T, axis=1)[:, rest]
        S = ((Y[:, rest] - P)[:, :, None] * X[:, None, :]).reshape(n, -1)
        H = np.empty(((J - 1) * k, (J - 1) * k))
        for a in range(J - 1):
            for c in range(a, J - 1):
                w = P[:, a] * ((a == c) - P[:, c])
                H[a * k:(a + 1) * k, c * k:(c + 1) * k] = blk = -(X * w[:, None]).T @ X
                H[c * k:(c + 1) * k, a * k:(a + 1) * k] = blk.T
        return S, H

    th = np.zeros((J - 1) * k)
    if np.allclose(X[:, 0], 1):                         # start: the constants at the log odds of each value
        th.reshape(J - 1, k)[:, 0] = np.log(counts[rest] / counts[base])
    ll = ll_of(th)
    for it in range(1, MAX_ITER + 1):
        S, H = derivs(th)
        try:
            step = np.linalg.solve(H, -S.sum(axis=0))
        except np.linalg.LinAlgError:
            raise ValueError(NOT_FINITE) from None
        t = 1.0
        while (new := ll_of(th + t * step)) < ll - 1e-12 * abs(ll) and t > 1e-8:
            t /= 2
        th, ll_old, ll = th + t * step, ll, new
        if abs(ll - ll_old) <= 1e-12 * (abs(ll) + 1e-12) and np.abs(t * step).max() < 1e-9 * (1 + np.abs(th).max()):
            break
    else:
        raise ValueError(NOT_FINITE)
    S, H = derivs(th)
    try:                                               # a near-singular H (judged on a unit diagonal) is
        V = score_sandwich(H, S, cl, robust)           # quasi-separation: steps shrink to rounding while b runs off
    except ValueError:                                 # (one cluster is refused above)
        raise ValueError(NOT_FINITE) from None
    B = B_of(th)
    ame, ame_se = _ame(X, B, V, rest, list(ame_cols))
    return {"levels": levels.tolist(), "counts": counts.tolist(), "base": base, "B": B.tolist(), "V": V.tolist(),
            "ll": ll, "ll0": float((counts * np.log(counts / n)).sum()), "ame": ame.tolist(), "ame_se": ame_se.tolist(),
            "iter": it}


def _ame(X, B, V, rest, cols):
    """The average slope of each value's chance in each column c of cols, mean_i p_ij (b_jc - pbar_ic) with pbar_ic =
    sum_l p_il b_lc, and its delta-method SE. The gradient is analytic: d/d b_md of p_ij (b_jc - pbar_ic) is
    x_id p_ij [(d_jm - p_im)(b_jc - pbar_ic) - p_im (b_mc - pbar_ic)] + d_cd p_ij (d_jm - p_im)."""
    n = len(X)
    J = B.shape[0]
    P = softmax(X @ B.T, axis=1)                       # n x J
    if not cols:
        return np.zeros((J, 0)), np.zeros((J, 0))
    Bc = B[:, cols]                                    # J x C
    dev = Bc[None, :, :] - (P @ Bc)[:, None, :]        # n x J x C: b_jc - pbar_ic
    ame = (P[:, :, None] * dev).mean(axis=0)
    C = len(cols)
    m = np.array(rest)
    Pm = P[:, m]                                       # n x M, M = J - 1 free equations
    dl = (np.arange(J)[:, None] == m[None, :]).astype(float)   # J x M: d_jm
    # w[i, j, c, m] = p_ij [(d_jm - p_im) dev_ijc - p_im dev_imc]
    a = dl[None, :, None, :] - Pm[:, None, None, :]    # n x J x 1 x M
    w = P[:, :, None, None] * (a * dev[:, :, :, None] - Pm[:, None, None, :] * dev[:, m, :].transpose(0, 2, 1)[:, None, :, :])
    G = np.einsum("id,ijcm->jcmd", X, w) / n           # J x C x M x k
    G[:, np.arange(C), :, cols] += (P[:, :, None] * a[:, :, 0, :]).mean(axis=0)[None]   # the d_cd term
    G = G.reshape(J * C, -1)
    se = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", G, V, G), 0.0)).reshape(J, C)
    return ame, se
