"""The Tobit model (censored normal regression), as Stata's tobit y x, ll(L) [ul(U)] and R's survival::survreg
(dist "gaussian") fit it: y* = X b + e, e ~ N(0, sigma^2), y = y* between the limits and the limit beyond them.
Newton-Raphson on (b, log sigma) with the analytic Hessian and step halving, from OLS. The covariance is the inverse
information (Stata's default), a robust sandwich (times n / (n - 1), vce(robust)) or clustered (times G / (G - 1)),
as an OLS test's. The average slope of E[y | x] (the censored mean; margins, dydx(*) predict(ystar(L, U))) is b times
the average chance a unit lies between the limits, with its delta-method standard error.
"""
from __future__ import annotations

import numpy as np
from scipy.special import log_ndtr, ndtr

MAX_ITER = 200
_LOG2PI = float(np.log(2 * np.pi))


def _mills(a):
    """phi(a) / Phi(a), computed in logs so a far below 0 does not divide 0 by 0."""
    return np.exp(-0.5 * a * a - 0.5 * _LOG2PI - log_ndtr(a))


def _parts(theta, X, y, lo, hi, hessian=False):
    """The log likelihood, each unit's score (n x (k + 1)) and, if asked, the Hessian at theta = (b, log sigma).
    lo / hi: boolean masks of the units at the lower / upper limit, whose values are y there."""
    k = X.shape[1]
    b, t = theta[:k], theta[k]
    s = np.exp(t)
    xb = X @ b
    mid = ~(lo | hi)
    z = np.where(mid, (y - xb) / s, 0.0)
    a = np.where(lo, (y - xb) / s, 0.0)                # lower: log Phi(a)
    c = np.where(hi, (xb - y) / s, 0.0)                # upper: log Phi(c)
    ll = np.where(mid, -t - 0.5 * _LOG2PI - 0.5 * z * z, 0.0) + np.where(lo, log_ndtr(a), 0.0) + np.where(hi, log_ndtr(c), 0.0)
    la, lc = np.where(lo, _mills(a), 0.0), np.where(hi, _mills(c), 0.0)
    sb = (np.where(mid, z, 0.0) - la + lc) / s         # d ll / d xb, times 1 (X carries x)
    st = np.where(mid, z * z - 1, 0.0) - la * a - lc * c
    S = np.column_stack([X * sb[:, None], st])
    if not hessian:
        return float(ll.sum()), S
    da, dc = -la * (a + la), -lc * (c + lc)            # the Mills ratio's own slopes, times lambda
    hbb = (np.where(mid, -1.0, 0.0) + da + dc) / (s * s)
    hbt = (np.where(mid, -2 * z, 0.0) + (da * a + la) - (dc * c + lc)) / s
    htt = np.where(mid, -2 * z * z, 0.0) + da * a * a + la * a + dc * c * c + lc * c
    H = np.empty((k + 1, k + 1))
    H[:k, :k] = (X * hbb[:, None]).T @ X
    H[:k, k] = H[k, :k] = X.T @ hbt
    H[k, k] = float(htt.sum())
    return float(ll.sum()), S, H


def fit_tobit(X, y, lower=None, upper=None, cl=None, robust: bool = True) -> dict:
    """X: n x k (the intercept included), y: the outcome, lower / upper: the censoring limits (None: not censored
    that side; a unit at or beyond a limit is censored there), cl: cluster labels or None, robust: the sandwich (else
    the inverse information, unless clustered). Returns {b, V (k x k), sigma, se_sigma, ll, n_lower, n_upper,
    p_between (the average chance of lying between the limits), ame (k), ame_se (k)}. ValueError when no unit is
    censored, the limits leave no unit between them, or the fit does not converge."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64).copy()
    n, k = X.shape
    lo = np.zeros(n, bool) if lower is None else y <= lower
    hi = np.zeros(n, bool) if upper is None else y >= upper
    if lower is not None:
        y[lo] = lower
    if upper is not None:
        y[hi] = upper
    if not (lo.any() or hi.any()):
        raise ValueError("no unit is at a limit, so nothing is censored and OLS is the fit")
    if (lo | hi).all():
        raise ValueError("every unit is at a limit, so the slopes are not identified")
    b0 = np.linalg.lstsq(X, y, rcond=None)[0]
    r0 = y - X @ b0
    t = np.r_[b0, np.log(max(float(np.sqrt(r0 @ r0 / n)), 1e-8))]
    converged = False
    for _ in range(MAX_ITER):
        ll, S, H = _parts(t, X, y, lo, hi, hessian=True)
        grad = S.sum(axis=0)
        try:
            step = np.linalg.solve(-H, grad)
        except np.linalg.LinAlgError:
            break
        if not np.all(np.isfinite(step)) or grad @ step <= 0:
            step = grad / max(1.0, float(np.abs(grad).max()))   # not concave here: a short climb instead
        lam = 1.0
        while lam > 1e-10:
            tn = t + lam * step
            if _parts(tn, X, y, lo, hi)[0] >= ll - 1e-12 * abs(ll):
                break
            lam /= 2
        else:
            break
        t = tn
        if lam == 1.0 and np.abs(step).max() < 1e-10 * (1 + np.abs(t).max()):
            converged = True
            break
    ll, S, H = _parts(t, X, y, lo, hi, hessian=True)
    if not converged or not np.all(np.isfinite(S)):
        raise ValueError("the Tobit fit did not converge")
    try:
        Hi = np.linalg.inv(-H)
    except np.linalg.LinAlgError:
        raise ValueError("the Tobit fit's information matrix is singular (collinear columns)") from None
    if cl is not None:
        _, gi = np.unique(np.asarray(cl), return_inverse=True)
        G = int(gi.max()) + 1
        if G < 2:
            raise ValueError("one cluster: a clustered covariance needs at least two")
        Sg = np.zeros((G, k + 1))
        np.add.at(Sg, gi, S)
        V = Hi @ (Sg.T @ Sg * G / (G - 1)) @ Hi
    elif robust:
        V = Hi @ (S.T @ S * n / (n - 1)) @ Hi
    else:
        V = Hi
    b, s = t[:k], float(np.exp(t[k]))
    xb = X @ b
    u = (upper - xb) / s if upper is not None else np.full(n, np.inf)
    lw = (lower - xb) / s if lower is not None else np.full(n, -np.inf)
    P = ndtr(u) - ndtr(lw)
    pbar = float(P.mean())
    fu = np.where(np.isfinite(u), np.exp(-0.5 * np.where(np.isfinite(u), u, 0) ** 2) / np.sqrt(2 * np.pi), 0.0)
    fl = np.where(np.isfinite(lw), np.exp(-0.5 * np.where(np.isfinite(lw), lw, 0) ** 2) / np.sqrt(2 * np.pi), 0.0)
    dP = np.r_[((fl - fu) / s) @ X / n,                 # d pbar / d b
               float((-fu * np.where(np.isfinite(u), u, 0) + fl * np.where(np.isfinite(lw), lw, 0)).mean())]
    ame, ame_se = [], []
    for j in range(k):
        gj = b[j] * dP
        gj[j] += pbar
        ame.append(float(b[j] * pbar))
        ame_se.append(float(np.sqrt(max(gj @ V @ gj, 0.0))))
    return {"b": b.tolist(), "V": V[:k, :k].tolist(), "sigma": s, "se_sigma": float(s * np.sqrt(max(V[k, k], 0.0))),
            "ll": ll, "n_lower": int(lo.sum()), "n_upper": int(hi.sum()), "p_between": pbar,
            "ame": ame, "ame_se": ame_se}
