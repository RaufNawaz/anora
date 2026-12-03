"""The zero-truncated Poisson model, the count part of a hurdle model (R's pscl::hurdle with zero.dist "binomial",
statsmodels' TruncatedLFPoisson): the positive counts, P(y | y > 0) = Poisson(y; mu) / (1 - exp(-mu)), log mu = X b
+ offset. Newton-Raphson with the analytic Hessian (the likelihood is concave in b), from the Poisson fit. The
covariance is the sandwich, robust (times n / (n - 1)) or clustered (times G / (G - 1)), as a Poisson test's.
fit_truncated_nb: the same with negative binomial (NB2) counts, as Stata's tnbreg y x, ll(0) and pscl::hurdle with dist
"negbin".
"""
from __future__ import annotations

import numpy as np
from scipy.special import digamma, expit, gammaln

from anora.stats.mle import fit_ml, full_rank, score_sandwich, unit_scale

MAX_ITER = 100


def _parts(b, X, y, off):
    """The zero-truncated Poisson log-likelihood, each unit's score and the Hessian at b."""
    mu = np.exp(X @ b + off)
    q = -np.expm1(-mu)                                 # 1 - exp(-mu), accurate for small mu
    h = mu / q                                         # E[y | y > 0]
    ll = float((y * np.log(mu) - mu - np.log(q) - gammaln(y + 1)).sum())
    w = mu * (q - mu * np.exp(-mu)) / (q * q)          # mu dh/dmu
    return ll, X * (y - h)[:, None], -(X * w[:, None]).T @ X


def fit_truncated_poisson(X, y, off=None, cl=None) -> dict:
    """X: n x k, y: positive counts, off: offset or None, cl: cluster labels or None. Returns {b, V, ll}.
    ValueError for a zero count, collinear columns or a fit that does not converge."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n = len(X)
    if (y <= 0).any():
        raise ValueError("the truncated part is of the positive counts")
    off = np.zeros(n) if off is None else np.asarray(off, dtype=np.float64)
    if not full_rank(X):
        raise ValueError("the columns are collinear among the units with a positive count")
    b = np.linalg.lstsq(X, np.log(y) - off, rcond=None)[0]
    for _ in range(MAX_ITER):
        ll, S, H = _parts(b, X, y, off)
        try:
            step = np.linalg.solve(-H, S.sum(axis=0))
        except np.linalg.LinAlgError:
            raise ValueError("the truncated Poisson fit has no proper maximum: too few positive counts for its "
                             "variables") from None
        lam = 1.0
        while lam > 1e-10 and _parts(b + lam * step, X, y, off)[0] < ll - 1e-12 * abs(ll):
            lam /= 2
        b = b + lam * step
        if np.abs(lam * step).max() < 1e-10 * (1 + np.abs(b).max()):
            break
    else:
        raise ValueError("the truncated Poisson fit did not converge")
    ll, S, H = _parts(b, X, y, off)
    return {"b": b.tolist(), "V": score_sandwich(H, S, cl).tolist(), "ll": ll}


def _tnb_parts(theta, X, y, off, full: bool = True):
    """The zero-truncated NB2 log likelihood and each unit's score (n x (k + 1)) at theta = (b, ln alpha):
    P(y | y > 0) = f(y) / (1 - f(0)), f NB2 with mean mu = exp(X b + off) and variance mu + alpha mu². With r = 1 /
    alpha and q = mu / (r + mu): log f(y) = lgamma(y + r) - lgamma(r) - lgamma(y + 1) + r log(1 - q) + y log q.
    full False: the scores' sums (the gradient) instead."""
    k = X.shape[1]
    la = theta[-1]
    r = np.exp(-la)
    eta = X @ theta[:k] + off
    q = expit(eta + la)                                # mu / (r + mu)
    l1q = -np.logaddexp(0, eta + la)                   # log(1 - q)
    p1 = -np.expm1(r * l1q)                            # 1 - f(0), accurate when f(0) is near 1
    c = np.exp(r * l1q) / p1                           # f(0) / (1 - f(0))
    ll = gammaln(y + r) - gammaln(r) - gammaln(y + 1) + r * l1q - y * np.logaddexp(0, -(eta + la)) - np.log(p1)
    s_eta = y - (y + r) * q - r * q * c
    s_r = digamma(y + r) - digamma(r) + l1q + q - y * (1 - q) / r + c * (l1q + q)   # d log L / d r
    if not full:                                       # the gradient alone: the search needs no n x K matrix
        return float(ll.sum()), np.r_[X.T @ s_eta, -(r * s_r).sum()]
    return float(ll.sum()), np.column_stack([X * s_eta[:, None], -r * s_r])


def fit_truncated_nb(X, y, off=None, cl=None) -> dict:
    """X: n x k, y: positive counts, off: offset or None, cl: cluster labels or None. The zero-truncated negative
    binomial (NB2), as Stata's tnbreg y x, ll(0) vce(robust | cluster), from the truncated Poisson's fit and alpha 1,
    by anora.stats.mle.fit_ml; the sandwich over (b, ln alpha). Returns {b, V (b's), ll, alpha, se_alpha (delta
    method)}. ValueError as fit_truncated_poisson's, alpha running to 0 (the truncated Poisson is the fit), no proper
    maximum, or no convergence."""
    X = np.asarray(X, dtype=np.float64)
    cx = unit_scale(X)                                 # columns in large or small units: fitted rescaled
    X = X / cx
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    off = np.zeros(n) if off is None else np.asarray(off, dtype=np.float64)
    b0 = fit_truncated_poisson(X, y, off)["b"]          # its checks too: positive counts, full rank
    t, ll, gr, H = fit_ml(lambda u: _tnb_parts(u, X, y, off, full=False), np.r_[b0, 0.0])
    S = _tnb_parts(t, X, y, off)[1]
    if t[-1] < np.log(1e-6):
        raise ValueError("alpha runs to 0: the positive counts are not overdispersed, and the truncated Poisson is the fit")
    if not np.abs(gr).max() <= 1e-4 * max(1.0, np.abs(S).sum() / n):
        raise ValueError("the truncated negative binomial fit did not converge")
    V = score_sandwich(H, S, cl)
    alpha = float(np.exp(t[-1]))
    c = np.r_[cx, 1.0]                                 # back to the original units (ln alpha has none)
    t, V = t / c, V / np.outer(c, c)
    return {"b": t[:k].tolist(), "V": V[:k, :k].tolist(), "ll": ll, "alpha": alpha,
            "se_alpha": alpha * float(np.sqrt(V[-1, -1]))}
