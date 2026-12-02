"""The zero-inflated Poisson model with a constant inflation probability, as Stata's zip ... inflate(_cons) and
statsmodels' ZeroInflatedPoisson (exog_infl a constant, logit link) fit it: a share pi of the units is 0 whatever
the variables (log(pi / (1 - pi)) = g), the rest Poisson with log mu = X b + offset. Newton-Raphson with the analytic
Hessian and step halving (BFGS when a step does not climb); the covariance is the sandwich, robust (times n / (n - 1),
vce(robust)) or clustered (times G / (G - 1)), as a Poisson test's.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, gammaln, logit

MAX_ITER = 200


def _parts(theta, X, y, off, hessian=False):
    """The log likelihood, each unit's score (n x (k + 1)) and, if asked, the Hessian at theta = (b, g)."""
    b, g = theta[:-1], theta[-1]
    mu = np.exp(X @ b + off)
    pi = expit(g)
    z = y == 0
    e = np.exp(-mu)
    q = (1 - pi) * e
    L0 = pi + q
    ll = np.where(z, np.log(np.where(z, L0, 1.0)), np.log1p(-pi) + y * np.log(mu) - mu - gammaln(y + 1))
    pp = pi * (1 - pi)
    A = pp * (1 - e)
    sg = np.where(z, A / L0, -pi)
    sb = np.where(z, -mu * q / L0, y - mu)
    S = np.column_stack([X * sb[:, None], sg])
    if not hessian:
        return float(ll.sum()), S
    k = X.shape[1]
    hbb = np.where(z, -mu * q * (1 - mu) / L0 - (mu * q / L0) ** 2, -mu)
    hbg = np.where(z, pp * mu * e / L0 + sg * mu * q / L0, 0.0)
    hgg = np.where(z, (1 - 2 * pi) * sg - sg ** 2, -pp)
    H = np.empty((k + 1, k + 1))
    H[:k, :k] = (X * hbb[:, None]).T @ X
    H[:k, k] = H[k, :k] = X.T @ hbg
    H[k, k] = float(hgg.sum())
    return float(ll.sum()), S, H


def fit_zip(X, y, b_poisson, off=None, cl=None) -> dict:
    """X: n x k (the intercept included), y: counts, b_poisson: the Poisson fit's coefficients (the start, and the
    likelihood compared with), off: offset or None, cl: cluster labels or None. Returns {b, V (k x k), pi, se_pi
    (delta method), g, ll, ll_poisson, zeros: {observed, predicted}}. ValueError when there are no zeros, the
    inflation runs to 0 (no excess zeros) or the fit does not converge."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    off = np.zeros(n) if off is None else np.asarray(off, dtype=np.float64)[:n]
    b0 = np.asarray(b_poisson, dtype=np.float64)
    mu0 = np.exp(X @ b0 + off)
    ll_p = float((y * np.log(mu0) - mu0 - gammaln(y + 1)).sum())
    obs0 = int((y == 0).sum())
    if obs0 == 0:
        raise ValueError("no unit has a count of 0, so there are no zeros to inflate")
    excess = (obs0 - float(np.exp(-mu0).sum())) / n
    t = np.r_[b0, logit(min(max(excess, 0.02), 0.9))]
    converged = False
    for _ in range(MAX_ITER):
        ll, S, H = _parts(t, X, y, off, hessian=True)
        grad = S.sum(axis=0)
        try:
            step = np.linalg.solve(-H, grad)
        except np.linalg.LinAlgError:
            break
        if not np.all(np.isfinite(step)) or grad @ step <= 0:
            break
        lam = 1.0
        while lam > 1e-8:
            tn = t + lam * step
            if tn[-1] > -30 and _parts(tn, X, y, off)[0] >= ll - 1e-12 * abs(ll):
                break
            lam /= 2
        else:
            break
        t = tn
        if lam == 1.0 and np.abs(step).max() < 1e-10 * (1 + np.abs(t).max()):
            converged = True
            break

    def scores_ok(u):
        v, s = _parts(u, X, y, off)
        return np.isfinite(v) and np.abs(s.sum(axis=0)).max() <= 1e-4 * max(1.0, np.abs(s).sum() / n)

    if not converged or not scores_ok(t):
        def f(u):
            v, s = _parts(u, X, y, off)
            return -v, -s.sum(axis=0)
        t = minimize(f, t, jac=True, method="BFGS", options={"gtol": 1e-10, "maxiter": 5000}).x
    ll, S, H = _parts(t, X, y, off, hessian=True)
    if t[-1] < -15:
        raise ValueError("the share of excess zeros runs to 0: the Poisson zeros are not too many, and Poisson is the fit")
    if not scores_ok(t):
        raise ValueError("the zero-inflated fit did not converge")
    Hi = np.linalg.inv(-H)
    if cl is None:
        meat = S.T @ S * n / (n - 1)
    else:
        _, gi = np.unique(np.asarray(cl), return_inverse=True)
        G = int(gi.max()) + 1
        Sg = np.zeros((G, k + 1))
        np.add.at(Sg, gi, S)
        meat = Sg.T @ Sg * G / (G - 1)
    V = Hi @ meat @ Hi
    pi = float(expit(t[-1]))
    mu = np.exp(X @ t[:-1] + off)
    return {"b": t[:-1].tolist(), "V": V[:k, :k].tolist(), "g": float(t[-1]), "pi": pi,
            "se_pi": float(pi * (1 - pi) * np.sqrt(max(V[k, k], 0.0))), "ll": ll, "ll_poisson": ll_p,
            "zeros": {"observed": obs0, "predicted": float((pi + (1 - pi) * np.exp(-mu)).sum()),
                      "predicted_poisson": float(np.exp(-mu0).sum())}}
