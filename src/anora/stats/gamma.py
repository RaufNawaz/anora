"""The gamma GLM with a log link, as Stata's glm y x, family(gamma) link(log) (R's glm(family = Gamma("log"))): for
an outcome above 0 whose spread grows with its mean (a constant coefficient of variation), log E[y] = X b. b solves
sum_i x_i (y_i / mu_i - 1) = 0, which does not involve the dispersion phi; Newton on the observed information
X' diag(y / mu) X. Standard errors: classical, the observed information scaled by Pearson's phi = sum((y - mu) /
mu)^2 / (n - k) (Stata's default); robust or clustered, the score sandwich (anora.stats.mle.score_sandwich: n / (n - 1)
or G / (G - 1)).
"""
from __future__ import annotations

import numpy as np

from anora.stats.mle import full_rank, score_sandwich

MAX_ITER = 100


def fit_gamma(X, y, cl=None, robust: bool = True, ame_cols=()) -> dict:
    """X: n x k with the constant, y: above 0, cl: cluster labels or None, robust: the sandwich (else classical).
    ame_cols: the columns whose average slope of E[y] is wanted, mean(mu) b_c (Stata's margins, dydx(x)), with its
    delta-method SE. Returns {b, V, phi (Pearson's dispersion), mean_mu, ame, ame_se, iter}. ValueError for an
    outcome not above 0, collinear columns, no more units than columns, or no convergence."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    if not (y > 0).all():
        raise ValueError("a gamma model is of an outcome above 0 in every unit; with zeros, refit the test as Poisson")
    if not full_rank(X):
        raise ValueError("the variables are collinear")
    if n <= k:
        raise ValueError("a gamma model needs more units than variables (its dispersion is estimated from the rest)")

    def q(b):
        """The quasi log likelihood in b alone: -sum(y / mu + log mu)."""
        eta = X @ b
        return float(-(y * np.exp(-eta) + eta).sum())

    b = np.linalg.lstsq(X, np.log(y), rcond=None)[0]   # start: OLS of log y, its constant shifted to the mean's
    b[0] += np.log(np.mean(y / np.exp(X @ b))) if np.allclose(X[:, 0], 1) else 0.0
    v = q(b)
    for it in range(1, MAX_ITER + 1):
        r = y * np.exp(-(X @ b))                       # y / mu
        H = (X * r[:, None]).T @ X
        step = np.linalg.solve(H, X.T @ (r - 1))
        t = 1.0
        while (new := q(b + t * step)) < v - 1e-12 * abs(v) and t > 1e-8:
            t /= 2
        b, old, v = b + t * step, v, new
        if abs(v - old) <= 1e-13 * (abs(v) + 1) and np.abs(t * step).max() < 1e-10 * (1 + np.abs(b).max()):
            break
    else:
        raise ValueError("the gamma model did not converge")
    mu = np.exp(X @ b)
    r = y / mu
    phi = float(((r - 1) ** 2).sum() / (n - k))
    H = -(X * r[:, None]).T @ X                        # log L's Hessian in b, phi = 1
    S = X * (r - 1)[:, None]
    V = score_sandwich(H, S, cl) if cl is not None or robust else np.linalg.inv(-H) * phi
    cols = list(ame_cols)
    mm = float(mu.mean())
    ame = [mm * b[c] for c in cols]
    G = np.outer(b[cols], mu @ X / n) + mm * np.eye(k)[cols]   # d ame_c / d b = mean(mu x) b_c + mean(mu) e_c
    ame_se = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", G, V, G), 0.0)).tolist()
    return {"b": b.tolist(), "V": V.tolist(), "phi": phi, "mean_mu": mm, "ame": ame, "ame_se": ame_se,
            "iter": it}
