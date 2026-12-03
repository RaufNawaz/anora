"""The zero-inflated Poisson model, as Stata's zip ... inflate(_cons) or inflate(varlist) and statsmodels'
ZeroInflatedPoisson (logit link) fit it: a unit is 0 whatever else with probability pi_i, log(pi_i / (1 - pi_i)) =
Z_i g (Z a constant by default, so one share pi for every unit), and otherwise Poisson with log mu = X b + offset. Newton-Raphson with the analytic
Hessian and step halving (BFGS when a step does not climb); the covariance is the sandwich, robust (times n / (n - 1),
vce(robust)) or clustered (times G / (G - 1)), as a Poisson test's. fit_zinb: the same with negative binomial (NB2)
counts, as Stata's zinb.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize
from scipy.special import digamma, expit, gammaln, logit

from anora.stats.mle import score_sandwich, unit_scale

MAX_ITER = 200


def _separates_up_front(Z, y, cons):
    """ValueError where an inflation variable separates the zeros from the positive counts (logit.separated on Z and
    y == 0: a direction with Z d >= 0 at every zero and <= 0 at every positive count): log L then rises without bound
    along it, one coefficient running off (a dummy that is 1 only where the count is 0, or only where it is above 0,
    pi then running to 0 where it is 1, as a rare dummy does: Stata reports converged with an SE of 1e4), which the fitted share
    stops short of rounding to 1 and the scaled Hessian, flat along that one axis, does not show."""
    from anora.stats.logit import separated
    if not cons and separated(Z, (y == 0).astype(float)):
        raise ValueError(SEPARATES)


SEPARATES = ("a variable separates the excess zeros from the positive counts (every unit with some of its values has "
             "a count of 0, or every one a count above 0): the "
             "inflation's coefficients run off; drop it from inflate")


def _separates(Z, g, cons):
    """ValueError where an inflation variable separates the excess zeros: some units' share pi = expit(Z g) rounds to
    1, its coefficients running off with flat log L (Stata: convergence not achieved), so no SE is real. The other
    direction, pi running to 0, is _separates_up_front's; a coefficient running off without pi reaching 1 is
    score_sandwich's ridge refusal."""
    if not cons and (expit(Z @ g) == 1.0).any():
        raise ValueError(SEPARATES)


def _parts(theta, X, y, off, hessian=False, Z=None):
    """The log likelihood, each unit's score (n x (k + m)) and, if asked, the Hessian at theta = (b, g), g the m
    inflation coefficients on Z (None: a constant)."""
    k = X.shape[1]
    Z = np.ones((len(y), 1)) if Z is None else Z
    b, g = theta[:k], theta[k:]
    mu = np.exp(X @ b + off)
    pi = expit(Z @ g)
    z = y == 0
    e = np.exp(-mu)
    q = (1 - pi) * e
    L0 = pi + q
    ll = np.where(z, np.log(np.where(z, L0, 1.0)), np.log1p(-pi) + y * np.log(mu) - mu - gammaln(y + 1))
    pp = pi * (1 - pi)
    A = pp * (1 - e)
    sg = np.where(z, A / L0, -pi)
    sb = np.where(z, -mu * q / L0, y - mu)
    S = np.column_stack([X * sb[:, None], Z * sg[:, None]])
    if not hessian:
        return float(ll.sum()), S
    m = Z.shape[1]
    hbb = np.where(z, -mu * q * (1 - mu) / L0 - (mu * q / L0) ** 2, -mu)
    hbg = np.where(z, pp * mu * e / L0 + sg * mu * q / L0, 0.0)
    hgg = np.where(z, (1 - 2 * pi) * sg - sg ** 2, -pp)
    H = np.empty((k + m, k + m))
    H[:k, :k] = (X * hbb[:, None]).T @ X
    H[:k, k:] = (X * hbg[:, None]).T @ Z
    H[k:, :k] = H[:k, k:].T
    H[k:, k:] = (Z * hgg[:, None]).T @ Z
    return float(ll.sum()), S, H


def fit_zip(X, y, b_poisson, off=None, cl=None, Z=None) -> dict:
    """X: n x k (the intercept included), y: counts, b_poisson: the Poisson fit's coefficients (the start, and the
    likelihood compared with), off: offset or None, cl: cluster labels or None, Z: the inflation's n x m design (its
    constant first; None: the constant alone). Returns {b, V (k x k), g (m), Vg (m x m), pi (the average share),
    se_pi (delta method, constant inflation only, else None), ll, ll_poisson, zeros: {observed, predicted}}.
    ValueError when there are no zeros, the inflation runs to 0 (no excess zeros: a constant under -15 on the logit
    scale, or no unit's share above 1e-6) or the fit does not converge."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    cons = Z is None
    Z = np.ones((n, 1)) if cons else np.asarray(Z, dtype=np.float64)
    m = Z.shape[1]
    off = np.zeros(n) if off is None else np.asarray(off, dtype=np.float64)[:n]
    cx, cz = unit_scale(X), unit_scale(Z)             # columns in large or small units: fitted rescaled
    X, Z = X / cx, Z / cz
    b0 = np.asarray(b_poisson, dtype=np.float64) * cx
    mu0 = np.exp(X @ b0 + off)
    ll_p = float((y * np.log(mu0) - mu0 - gammaln(y + 1)).sum())
    obs0 = int((y == 0).sum())
    if obs0 == 0:
        raise ValueError("no unit has a count of 0, so there are no zeros to inflate")
    _separates_up_front(Z, y, cons)
    excess = (obs0 - float(np.exp(-mu0).sum())) / n
    t = np.r_[b0, logit(min(max(excess, 0.02), 0.9)), np.zeros(m - 1)]
    converged = False
    for _ in range(MAX_ITER):
        ll, S, H = _parts(t, X, y, off, hessian=True, Z=Z)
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
            if (not cons or tn[-1] > -30) and _parts(tn, X, y, off, Z=Z)[0] >= ll - 1e-12 * abs(ll):
                break
            lam /= 2
        else:
            break
        t = tn
        if lam == 1.0 and np.abs(step).max() < 1e-10 * (1 + np.abs(t).max()):
            converged = True
            break

    def scores_ok(u):
        """True when the log-likelihood at u is finite and the scores sum to about 0."""
        v, s = _parts(u, X, y, off, Z=Z)
        return np.isfinite(v) and np.abs(s.sum(axis=0)).max() <= 1e-4 * max(1.0, np.abs(s).sum() / n)

    if not converged or not scores_ok(t):
        def f(u):
            """The negative log-likelihood and its gradient at u, for the BFGS fallback."""
            v, s = _parts(u, X, y, off, Z=Z)
            return -v, -s.sum(axis=0)
        t = minimize(f, t, jac=True, method="BFGS", options={"gtol": 1e-10, "maxiter": 5000}).x
    if (cons and t[-1] < -15) or (not cons and float(expit(Z @ t[k:]).max()) < 1e-6):
        raise ValueError("the share of excess zeros runs to 0: the Poisson zeros are not too many, and Poisson is the fit")
    _separates(Z, t[k:], cons)                         # before the scores: log(1 - pi) is -inf there
    ll, S, H = _parts(t, X, y, off, hessian=True, Z=Z)
    if not scores_ok(t):
        raise ValueError("the zero-inflated fit did not converge")
    V = score_sandwich(H, S, cl)
    pis = expit(Z @ t[k:])
    pi = float(pis.mean())
    mu = np.exp(X @ t[:k] + off)
    c = np.r_[cx, cz]
    t, V = t / c, V / np.outer(c, c)
    return {"b": t[:k].tolist(), "V": V[:k, :k].tolist(), "g": float(t[k]) if cons else t[k:].tolist(),
            "Vg": V[k:, k:].tolist(), "pi": pi,
            "se_pi": float(pi * (1 - pi) * np.sqrt(max(V[k, k], 0.0))) if cons else None, "ll": ll, "ll_poisson": ll_p,
            "zeros": {"observed": obs0, "predicted": float((pis + (1 - pis) * np.exp(-mu)).sum()),
                      "predicted_poisson": float(np.exp(-mu0).sum())}}


def _nb_parts(theta, X, y, off, Z, full: bool = True):
    """The zero-inflated negative binomial (NB2) log likelihood and each unit's score (n x (k + m + 1)) at theta =
    (b, g, ln alpha): a unit is 0 whatever else with probability pi = expit(Z g), else NB2 with mean mu = exp(X b +
    off) and variance mu + alpha mu². With r = 1 / alpha and q = mu / (r + mu): log f(y) = lgamma(y + r) - lgamma(r)
    - lgamma(y + 1) + r log(1 - q) + y log q; a zero's likelihood pi + (1 - pi) f(0)."""
    k, m = X.shape[1], Z.shape[1]
    b, g, la = theta[:k], theta[k:k + m], theta[-1]
    r = np.exp(-la)
    eta = X @ b + off
    pi = expit(Z @ g)
    q = expit(eta + la)                                # mu / (r + mu)
    l1q = -np.logaddexp(0, eta + la)                   # log(1 - q) = log(r / (r + mu))
    f0 = np.exp(r * l1q)
    z = y == 0
    L0 = pi + (1 - pi) * f0
    lfy = gammaln(y + r) - gammaln(r) - gammaln(y + 1) + r * l1q - y * np.logaddexp(0, -(eta + la))
    ll = np.where(z, np.log(L0), np.log1p(-pi) + lfy)
    w0 = (1 - pi) * f0 / L0                            # a zero's chance of being a negative binomial one
    s_eta = np.where(z, -w0 * r * q, y - (y + r) * q)
    s_zeta = np.where(z, pi * (1 - pi) * (1 - f0) / L0, -pi)
    s_r = np.where(z, w0 * (l1q + q), digamma(y + r) - digamma(r) + l1q + q - y * (1 - q) / r)   # d log L / d r
    if not full:                                       # the gradient alone: the search needs no n x K matrix
        return float(ll.sum()), np.r_[X.T @ s_eta, Z.T @ s_zeta, -(r * s_r).sum()]
    return float(ll.sum()), np.column_stack([X * s_eta[:, None], Z * s_zeta[:, None], -r * s_r])


def fit_zinb(X, y, b_poisson, off=None, cl=None, Z=None) -> dict:
    """Zero-inflated negative binomial (NB2), as Stata's zinb ..., inflate(_cons) or inflate(varlist) and pscl's
    zeroinfl(dist = "negbin") fit it: fit_zip's model with the counts NB2 instead of Poisson. From nbreg's fit
    (anora.stats.negbin) and the excess zeros it leaves, BFGS with _nb_parts' analytic gradient, then Newton on that
    gradient's central differences (anora.stats.mle.fit_ml); the covariance the same sandwich as fit_zip's
    (mle.score_sandwich: robust n / (n - 1), or clustered G / (G - 1)), over (b, g, ln alpha). Returns fit_zip's keys and alpha, se_alpha (delta method), ll_nb (nbreg's),
    zeros.predicted_nb (both absent, None and missing, where nbreg itself refuses: the fit then starts at alpha 0.1).
    ValueError when there are no zeros, the inflation runs to 0 (nbreg is the fit), alpha runs to
    0 (the zero-inflated Poisson is the fit), no proper maximum, or the fit does not converge."""
    from anora.stats.mle import fit_ml, score_sandwich, unit_scale
    from anora.stats.negbin import fit_nb2
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    cons = Z is None
    Z = np.ones((n, 1)) if cons else np.asarray(Z, dtype=np.float64)
    m = Z.shape[1]
    off = np.zeros(n) if off is None else np.asarray(off, dtype=np.float64)[:n]
    cx, cz = unit_scale(X), unit_scale(Z)             # columns in large or small units: fitted rescaled
    X, Z = X / cx, Z / cz
    b0 = np.asarray(b_poisson, dtype=np.float64) * cx
    mu0 = np.exp(X @ b0 + off)
    ll_p = float((y * np.log(mu0) - mu0 - gammaln(y + 1)).sum())
    obs0 = int((y == 0).sum())
    if obs0 == 0:
        raise ValueError("no unit has a count of 0, so there are no zeros to inflate")
    _separates_up_front(Z, y, cons)
    try:
        nb = fit_nb2(X, y, b0, off)
    except ValueError as x:                            # nbreg's alpha runs to 0, yet the excess zeros may hide one: start at 0.1
        if "alpha runs to 0" not in str(x):
            raise
        nb = {"b": b0, "alpha": 0.1, "ll": None}
    a0 = nb["alpha"]
    mun = np.exp(X @ np.asarray(nb["b"]) + off)
    f0nb = (1 + a0 * mun) ** (-1 / a0)
    excess = (obs0 - float(f0nb.sum())) / n
    t = np.r_[nb["b"], logit(min(max(excess, 0.02), 0.9)), np.zeros(m - 1), np.log(a0)]
    t, ll, gr, H = fit_ml(lambda u: _nb_parts(u, X, y, off, Z, full=False), t)
    if (cons and t[k] < -15) or (not cons and float(expit(Z @ t[k:k + m]).max()) < 1e-6):
        raise ValueError("the share of excess zeros runs to 0: negative binomial's zeros are not too many, and it is the fit")
    if t[-1] < np.log(1e-6):
        raise ValueError("alpha runs to 0: the counts are not overdispersed beyond the excess zeros; zero-inflated Poisson is the fit")
    _separates(Z, t[k:k + m], cons)                    # before the scores: log(1 - pi) is -inf there
    S = _nb_parts(t, X, y, off, Z)[1]
    if not np.abs(gr).max() <= 1e-4 * max(1.0, np.abs(S).sum() / n):
        raise ValueError("the zero-inflated negative binomial fit did not converge")
    V = score_sandwich(H, S, cl)
    pis = expit(Z @ t[k:k + m])
    pi = float(pis.mean())
    alpha = float(np.exp(t[-1]))
    mu = np.exp(X @ t[:k] + off)
    f0 = (1 + alpha * mu) ** (-1 / alpha)
    c = np.r_[cx, cz, 1.0]
    t, V = t / c, V / np.outer(c, c)
    return {"b": t[:k].tolist(), "V": V[:k, :k].tolist(), "g": float(t[k]) if cons else t[k:k + m].tolist(),
            "Vg": V[k:k + m, k:k + m].tolist(), "pi": pi,
            "se_pi": float(pi * (1 - pi) * np.sqrt(max(V[k, k], 0.0))) if cons else None, "ll": ll, "ll_poisson": ll_p,
            "ll_nb": nb["ll"], "alpha": alpha, "se_alpha": alpha * float(np.sqrt(max(V[-1, -1], 0.0))),
            "zeros": {"observed": obs0, "predicted": float((pis + (1 - pis) * f0).sum()),
                      "predicted_poisson": float(np.exp(-mu0).sum()), **({} if nb["ll"] is None else {"predicted_nb": float(f0nb.sum())})}}
