"""Ordered logit and probit for an outcome with a few ordered values, as Stata's ologit and oprobit (R's MASS::polr):
P(y <= j) = F(kappa_j - x'b) with F logistic or normal, J values, J - 1 cutpoints kappa and no constant (the
cutpoints take its place). Fitted by Newton-Raphson on the analytic Hessian; the covariance the inverse
information, a robust sandwich (times n / (n - 1), vce(robust)) or clustered (times G / (G - 1), vce(cluster)),
the same factors as anora.stats.logit's.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import logistic, norm

MAX_ITER = 200


def _F(link):
    """(cdf, pdf, d pdf / d a) for the link, each 0 at a = +-inf."""
    if link == "logit":
        def dpdf(a):
            return logistic.pdf(a) * (1 - 2 * logistic.cdf(a))
        return logistic.cdf, logistic.pdf, dpdf

    def dnorm(a):
        return np.where(np.isfinite(a), -np.nan_to_num(a) * norm.pdf(a), 0.0)
    return norm.cdf, norm.pdf, dnorm


def fit_ordered(X, y, cl=None, robust: bool = True, link: str = "logit") -> dict:
    """X: n x k with no constant, y: the outcome (its distinct values, sorted, are the J ordered levels), cl: cluster
    labels or None, robust: the sandwich (else the inverse information, when cl is None). Returns {b (k), cuts
    (J - 1), V ((k + J - 1) x (k + J - 1), b then the cuts), ll, ll0, levels, counts, iter}. ValueError for fewer
    than 3 levels, one cluster, a singular information matrix, or no convergence (a variable that predicts the
    outcome perfectly, so a coefficient runs off)."""
    if link not in ("logit", "probit"):
        raise ValueError("link: logit or probit")
    X = np.asarray(X, dtype=np.float64)
    levels, yi, counts = np.unique(np.asarray(y, dtype=np.float64), return_inverse=True, return_counts=True)
    n, k = X.shape
    J = len(levels)
    if J < 3:
        raise ValueError("an ordered model needs an outcome with at least 3 values; with 2 it is a logit or probit")
    if cl is not None and len(np.unique(np.asarray(cl))) < 2:
        raise ValueError("the units left are all in one cluster, so clustered standard errors are not defined")
    cdf, pdf, dpdf = _F(link)
    m = k + J - 1
    rows = np.arange(n)
    # A and C: d a_i / d theta and d c_i / d theta for a_i = kappa_{y_i} - x_i'b, c_i = kappa_{y_i - 1} - x_i'b
    A = np.zeros((n, m))
    C = np.zeros((n, m))
    A[:, :k] = C[:, :k] = -X
    top, bottom = yi == J - 1, yi == 0
    A[rows[~top], k + yi[~top]] = 1.0
    C[rows[~bottom], k + yi[~bottom] - 1] = 1.0

    def parts(th):
        """(a, c, p): each unit's upper and lower bound kappa - x'b and the probability of its own level."""
        kap = np.r_[-np.inf, th[k:], np.inf]
        eta = X @ th[:k]
        a, c = kap[yi + 1] - eta, kap[yi] - eta
        p = cdf(a) - cdf(c)
        return a, c, p

    def ll_of(th):
        if np.any(np.diff(th[k:]) <= 0):
            return -np.inf
        _, _, p = parts(th)
        return float(np.log(p).sum()) if np.all(p > 0) else -np.inf

    def derivs(th):
        a, c, p = parts(th)
        fa, fc = pdf(a), pdf(c)
        ga, gc = fa / p, -fc / p
        haa, hcc = dpdf(a) / p - ga * ga, -dpdf(c) / p - gc * gc
        S = A * ga[:, None] + C * gc[:, None]          # the scores, one row per unit
        AC = (A * (ga * gc)[:, None]).T @ C            # d2 ll / da dc = -g_a g_c
        H = (A * haa[:, None]).T @ A + (C * hcc[:, None]).T @ C - AC - AC.T
        return S, H

    q = np.cumsum(counts)[:-1] / n                     # start: b = 0, the cutpoints at the cumulative shares
    th = np.r_[np.zeros(k), np.log(q / (1 - q)) if link == "logit" else norm.ppf(q)]
    ll = ll_of(th)
    for it in range(1, MAX_ITER + 1):
        S, H = derivs(th)
        try:
            step = np.linalg.solve(H, -S.sum(axis=0))
        except np.linalg.LinAlgError:
            raise ValueError("the information matrix is singular: a variable is collinear or predicts the outcome "
                             "perfectly") from None
        t = 1.0
        while (new := ll_of(th + t * step)) < ll - 1e-12 * abs(ll) and t > 1e-8:
            t /= 2                                     # step halving keeps the cutpoints ordered and ll rising
        th, ll_old, ll = th + t * step, ll, new
        if abs(ll - ll_old) <= 1e-12 * (abs(ll) + 1e-12) and np.abs(t * step).max() < 1e-9 * (1 + np.abs(th).max()):
            break
    else:
        raise ValueError("the ordered model did not converge (a variable may predict the outcome perfectly)")
    S, H = derivs(th)
    Hi = np.linalg.inv(-H)
    if cl is None and not robust:
        V = Hi
    elif cl is None:
        V = Hi @ (S.T @ S) @ Hi * n / (n - 1)
    else:
        _, gi = np.unique(np.asarray(cl), return_inverse=True)
        G = int(gi.max()) + 1
        Sg = np.zeros((G, m))
        np.add.at(Sg, gi, S)
        V = Hi @ (Sg.T @ Sg) @ Hi * G / (G - 1)
    return {"b": th[:k].tolist(), "cuts": th[k:].tolist(), "V": V.tolist(), "ll": ll,
            "ll0": float((counts * np.log(counts / n)).sum()), "levels": levels.tolist(), "counts": counts.tolist(),
            "iter": it}
