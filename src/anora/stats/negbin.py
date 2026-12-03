"""Negative binomial (NB2) regression by maximum likelihood, as Stata's nbreg and R's MASS::glm.nb fit it: Var(y) =
mu + alpha mu², log mu = X b + offset. The covariance is the sandwich of the analytic scores and the observed
information, robust (times n / (n - 1), Stata's vce(robust)) or clustered (times G / (G - 1), vce(cluster)), the
same kinds a Poisson test here takes; with the likelihood-ratio test of alpha = 0 against Poisson, whose p is
half the chi2(1) tail because alpha cannot be negative (Stata's "chibar2(01)").
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize
from scipy.special import digamma, gammaln, polygamma
from scipy.stats import chi2


def _ll_scores(theta, X, y, off, hessian=False):
    """The log likelihood, each unit's score (n x (k + 1)) and, if asked, the Hessian ((k + 1) x (k + 1)) at
    theta = (b, ln alpha)."""
    b, la = theta[:-1], theta[-1]
    mu = np.exp(X @ b + off)
    r = np.exp(-la)                                   # 1 / alpha
    a = 1 / r
    ll = gammaln(y + r) - gammaln(r) - gammaln(y + 1) + r * np.log(r / (r + mu)) + y * np.log(mu / (r + mu))
    sb = X * ((y - mu) / (1 + a * mu))[:, None]
    dr = digamma(y + r) - digamma(r) + np.log(r / (r + mu)) + (mu - y) / (r + mu)
    S = np.column_stack([sb, -r * dr])
    if not hessian:
        return float(ll.sum()), S
    q = (1 + a * mu) ** 2
    k = X.shape[1]
    H = np.empty((k + 1, k + 1))
    H[:k, :k] = -(X * (mu * (1 + a * y) / q)[:, None]).T @ X
    H[:k, k] = H[k, :k] = -X.T @ (a * mu * (y - mu) / q)
    ddr = polygamma(1, y + r) - polygamma(1, r) + 1 / r - 1 / (r + mu) - (mu - y) / (r + mu) ** 2
    H[k, k] = float((r * (dr + r * ddr)).sum())
    return float(ll.sum()), S, H


ALPHA_MIN = 1e-6                                       # below this the counts show no overdispersion


def fit_nb2(X, y, b_poisson, off=None, cl=None) -> dict:
    """X: n x k (the intercept included), y: counts, b_poisson: the Poisson fit's coefficients (the start, and the
    likelihood the LR test compares with), off: offset (log exposure) or None, cl: cluster labels or None.
    Newton-Raphson with the analytic Hessian and step halving (BFGS when a Newton step does not climb).
    Returns {b, alpha, se_alpha, V (k x k, of b), ll, ll_poisson, lr: {stat, p}, converged}. ValueError when the
    fit does not converge or alpha runs to 0."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    off = np.zeros(n) if off is None else np.asarray(off, dtype=np.float64)[:n]
    start = np.asarray(b_poisson, dtype=np.float64)
    mu0 = np.exp(X @ start + off)
    ll_p = float((y * np.log(mu0) - mu0 - gammaln(y + 1)).sum())
    a0 = float(((y - mu0) ** 2 - y).sum() / (mu0 ** 2).sum())   # the moment estimate of alpha, as a start
    t = np.r_[start, np.log(max(a0, 0.05))]
    lo = np.log(ALPHA_MIN) - 2
    converged = False
    for _ in range(200):
        ll, S, H = _ll_scores(t, X, y, off, hessian=True)
        g = S.sum(axis=0)
        try:
            step = np.linalg.solve(-H, g)
        except np.linalg.LinAlgError:
            break
        if not np.all(np.isfinite(step)) or g @ step <= 0:
            break                                     # not an ascent direction: hand over to BFGS
        lam = 1.0
        while lam > 1e-8:
            tn = t + lam * step
            if tn[-1] >= lo and _ll_scores(tn, X, y, off)[0] >= ll - 1e-12 * abs(ll):
                break
            lam /= 2
        else:
            break
        t = tn
        if lam == 1.0 and np.abs(step).max() < 1e-10 * (1 + np.abs(t).max()):   # a full step, not a halved one
            converged = True
            break

    def scores_ok(u):
        """True when the log-likelihood at u is finite and the scores sum to about 0."""
        v, s = _ll_scores(u, X, y, off)
        return np.isfinite(v) and np.abs(s.sum(axis=0)).max() <= 1e-4 * max(1.0, np.abs(s).sum() / n)

    if not converged or not scores_ok(t):
        def f(u):
            """The negative log-likelihood and its gradient at u, for the BFGS fallback."""
            v, s = _ll_scores(u, X, y, off)
            return -v, -s.sum(axis=0)
        t = minimize(f, t, jac=True, method="BFGS", options={"gtol": 1e-10, "maxiter": 2000}).x
    ll, S, H = _ll_scores(t, X, y, off, hessian=True)
    if not np.isfinite(ll) or np.abs(S.sum(axis=0)).max() > 1e-4 * max(1.0, np.abs(S).sum() / n):
        if t[-1] <= lo + 1:
            raise ValueError("alpha runs to 0: the counts show no overdispersion, and Poisson is the fit")
        raise ValueError("the negative binomial fit did not converge")
    if np.exp(t[-1]) < ALPHA_MIN:
        raise ValueError("alpha runs to 0: the counts show no overdispersion, and Poisson is the fit")
    Hi = np.linalg.inv(-H)
    if cl is None:
        meat = S.T @ S * n / (n - 1)
    else:
        _, g = np.unique(np.asarray(cl), return_inverse=True)
        G = int(g.max()) + 1
        Sg = np.zeros((G, k + 1))
        np.add.at(Sg, g, S)
        meat = Sg.T @ Sg * G / (G - 1)
    V = Hi @ meat @ Hi
    alpha = float(np.exp(t[-1]))
    lr = max(2 * (ll - ll_p), 0.0)
    return {"b": t[:-1].tolist(), "V": V[:k, :k].tolist(), "alpha": alpha,
            "se_alpha": float(alpha * np.sqrt(V[k, k])), "ll": ll, "ll_poisson": ll_p,
            "lr": {"stat": lr, "p": 1.0 if lr == 0 else float(0.5 * chi2.sf(lr, 1))}, "converged": True}
