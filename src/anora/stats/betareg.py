"""Beta regression for shares strictly between 0 and 1, as Stata's betareg (R's betareg::betareg): y ~ Beta with mean
mu = expit(X b) and precision phi (variance mu (1 - mu) / (1 + phi)), ln phi a constant (Stata's default scale
equation, slink(log)). By maximum likelihood with the analytic gradient (anora.stats.mle.fit_ml); the covariance the
inverse information (Stata's default, oim), robust or clustered (mle.score_sandwich).
"""
from __future__ import annotations

import numpy as np
from scipy.special import digamma, expit, gammaln

from anora.stats.mle import fit_ml, score_sandwich


def _parts(theta, X, y, ly, l1y, full=True):
    """log L and the scores at theta = (b, ln phi): log f = lgamma(phi) - lgamma(mu phi) - lgamma((1 - mu) phi) +
    (mu phi - 1) log y + ((1 - mu) phi - 1) log(1 - y). With y* = log(y / (1 - y)) and mu* = psi(mu phi) -
    psi((1 - mu) phi): d/d eta = phi (y* - mu*) mu (1 - mu); d/d ln phi = phi (mu (y* - mu*) + log(1 - y) -
    psi((1 - mu) phi) + psi(phi)). full: each unit's scores (n x (k + 1)), else their sums."""
    k = X.shape[1]
    mu = expit(X @ theta[:k])
    phi = np.exp(theta[k])
    a, c = mu * phi, (1 - mu) * phi
    ll = gammaln(phi) - gammaln(a) - gammaln(c) + (a - 1) * ly + (c - 1) * l1y
    dmu = (ly - l1y) - (digamma(a) - digamma(c))      # y* - mu*
    s_eta = phi * dmu * mu * (1 - mu)
    s_phi = phi * (mu * dmu + l1y - digamma(c) + digamma(phi))
    if not full:
        return float(ll.sum()), np.r_[X.T @ s_eta, s_phi.sum()]
    return float(ll.sum()), np.column_stack([X * s_eta[:, None], s_phi])


def fit_beta(X, y, cl=None, robust: bool = False, ame_cols=()) -> dict:
    """X: n x k with the constant, y: shares strictly between 0 and 1, cl: clusters or None, robust: the sandwich
    (else the inverse information, when cl is None). ame_cols: the columns whose average slope of the expected share,
    mean(mu (1 - mu)) b_c (Stata's margins, dydx(x)), is wanted with its delta-method SE. Returns {b, V (over b),
    ln_phi, se_ln_phi, phi, ll, ame, ame_se}. ValueError for a share at or outside 0 or 1, collinear columns, or no
    proper maximum."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    if not ((y > 0) & (y < 1)).all():
        raise ValueError("beta regression is of shares strictly between 0 and 1; with 0s or 1s, refit as the "
                         "fractional logit")
    if np.linalg.matrix_rank(X) < k:
        raise ValueError("the variables are collinear")
    ly, l1y = np.log(y), np.log1p(-y)
    b0 = np.linalg.lstsq(X, ly - l1y, rcond=None)[0]   # start: OLS of the logit of y, phi from the moments
    m = expit(X @ b0)
    v = float(np.mean((y - m) ** 2 / (m * (1 - m))))
    t = np.r_[b0, np.log(max(1 / max(v, 1e-12) - 1, 0.1))]
    t, ll, _, H = fit_ml(lambda u: _parts(u, X, y, ly, l1y, full=False), t)
    S = _parts(t, X, y, ly, l1y)[1]
    if not np.abs(S.sum(axis=0)).max() <= 1e-4 * max(1.0, np.abs(S).sum() / n):
        raise ValueError("the beta regression did not converge")
    V = score_sandwich(H, S, cl, robust)
    mu = expit(X @ t[:k])
    w = mu * (1 - mu)
    cols = list(ame_cols)
    ame = [float(w.mean() * t[c]) for c in cols]
    # d ame_c / d b_d = mean(w (1 - 2 mu) x_d) b_c + [c = d] mean(w); nothing in ln phi
    G = np.zeros((len(cols), k + 1))
    for i, c in enumerate(cols):
        G[i, :k] = (w * (1 - 2 * mu)) @ X / n * t[c]
        G[i, c] += w.mean()
    ame_se = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", G, V, G), 0.0)).tolist()
    return {"b": t[:k].tolist(), "V": V[:k, :k].tolist(), "ln_phi": float(t[k]), "se_ln_phi": float(np.sqrt(V[k, k])),
            "phi": float(np.exp(t[k])), "ll": ll, "ame": ame, "ame_se": ame_se}
