"""Shared pieces of the likelihood models: the rank and unit-size checks of a design (full_rank, unit_scale), least
squares on unit-length columns (lstsq, xtx_pinv), the search for the maximum from an analytic gradient (fit_ml:
zeroinfl.fit_zinb, hurdle.fit_truncated_nb), and the covariance from the Hessian and each unit's scores (score_sandwich: every model here).
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize


def norms(X):
    """X's column lengths, 1 for a column of 0s."""
    m = np.sqrt((X * X).sum(axis=0))
    return np.where(m > 0, m, 1.0)


def rank(X) -> int:
    """The rank of X judged on its columns scaled to unit length (as anora.stats.linalg.lsq judges OLS's): numpy's
    matrix_rank on raw columns in very different units (GDP in dollars beside a share) takes the small singular
    values for rounding and undercounts a well-identified design."""
    X = np.asarray(X, dtype=np.float64)
    return int(np.linalg.matrix_rank(X / norms(X)))


def lstsq(X, y):
    """np.linalg.lstsq(X, y)'s solution (y a vector or n x p), solved on X's columns scaled to unit length and mapped
    back: on raw columns a regressor in large units (GDP in dollars beside a share) puts the others' singular values
    under lstsq's cutoff, and it silently drops them. A column of 0s gets 0, as lstsq's minimum-norm solution."""
    X = np.asarray(X, dtype=np.float64)
    m = norms(X)
    return (np.linalg.lstsq(X / m, y, rcond=None)[0].T / m).T


def resid(X, v):
    """The residuals of v (a vector or n x p) regressed on X, by lstsq."""
    return v - X @ lstsq(X, v)


def xtx_pinv(X):
    """The pseudo-inverse of X'X, taken on X's columns scaled to unit length (as lstsq) and mapped back."""
    X = np.asarray(X, dtype=np.float64)
    m = norms(X)
    Xs = X / m
    return np.linalg.pinv(Xs.T @ Xs) / np.outer(m, m)


def full_rank(X) -> bool:
    """Whether X's columns are linearly independent, judged as rank() judges them."""
    return rank(X) == np.shape(X)[1]


def unit_scale(M):
    """Each column's root mean square where it is outside 1/16 to 16, else 1 (and 1 for a column of 0s): the search
    is run on the columns divided by it and b, V mapped back (b / c, V / c c'), so a regressor in large units (GDP
    in dollars, b ~ 1e-12) does not defeat BFGS's identity start or fit_ml's finite-difference step, which assume
    parameters of order 1. Columns near unit scale are left alone, so such data fit exactly as before."""
    r = np.sqrt((np.asarray(M, dtype=np.float64) ** 2).mean(axis=0))
    return np.where((r > 16) | ((r > 0) & (r < 1 / 16)), r, 1.0)


def fit_ml(f, t):
    """Maximise log L from t, f(t) -> (log L, its gradient or each unit's scores, summed here): BFGS on the
    analytic gradient, then Newton steps on that gradient's central differences, halved until log L does not fall
    (BFGS's own stop is short of rounding). A non-finite log L counts as -inf. Returns (t, log L, gradient, Hessian),
    the Hessian by central differences of the gradient (step 1e-6 max(1, |t_i|)), symmetrised. No refusal of its
    own: the callers judge convergence and the Hessian."""
    def neg(u):
        """-log L and its gradient; +inf where log L is not finite."""
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            v, g = f(u)
        g = np.asarray(g)
        return (-v, -(g.sum(axis=0) if g.ndim == 2 else g)) if np.isfinite(v) else (np.inf, np.zeros(len(u)))

    def hess(u):
        """log L's Hessian by central differences of the gradient."""
        h = 1e-6 * np.maximum(1, np.abs(u))
        E = np.eye(len(u))
        H = np.array([(neg(u - h[i] * E[i])[1] - neg(u + h[i] * E[i])[1]) / (2 * h[i]) for i in range(len(u))])
        return (H + H.T) / 2
    t = minimize(neg, np.asarray(t, dtype=np.float64), jac=True, method="BFGS", options={"gtol": 1e-10, "maxiter": 5000}).x
    v, gr = neg(t)
    H = hess(t)
    for _ in range(20):                                # v, gr, H stay those at t: a failed step leaves them as they are
        try:
            step = np.linalg.solve(-H, -gr)
        except np.linalg.LinAlgError:
            break
        lam = 1.0
        while lam > 1e-6 and not (new := neg(t + lam * step))[0] <= v:
            lam /= 2
        if lam <= 1e-6 or not np.all(np.isfinite(step)):
            break
        t, (v, gr) = t + lam * step, new
        H = hess(t)
        if np.abs(lam * step).max() < 1e-11 * (1 + np.abs(t).max()):
            break
    return t, -v, -gr, H


def scores_ok(f, t) -> bool:
    """Whether log L is finite at t and the scores sum to about 0 there; f(t) -> (log L, each unit's scores)."""
    v, s = f(t)
    return bool(np.isfinite(v)) and np.abs(s.sum(axis=0)).max() <= 1e-4 * max(1.0, np.abs(s).sum() / len(s))


def newton(f, t, feasible, iters: int, bfgs_iter: int):
    """Maximise log L from t by Newton steps on the analytic Hessian, halved until log L does not fall (by more
    than rounding) and feasible(t) holds; BFGS from where they stopped when they do not converge with a full step
    or the scores are not about 0 there. f(t, hessian=False) -> (log L, each unit's scores[, Hessian]). Returns t;
    the callers judge the fit (negbin.fit_nb2, zeroinfl.fit_zip)."""
    converged = False
    for _ in range(iters):
        ll, S, H = f(t, hessian=True)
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
            if feasible(tn) and f(tn)[0] >= ll - 1e-12 * abs(ll):
                break
            lam /= 2
        else:
            break
        t = tn
        if lam == 1.0 and np.abs(step).max() < 1e-10 * (1 + np.abs(t).max()):   # a full step, not a halved one
            converged = True
            break
    if not converged or not scores_ok(f, t):
        def neg(u):
            """The negative log-likelihood and its gradient at u."""
            v, s = f(u)
            return -v, -s.sum(axis=0)
        t = minimize(neg, t, jac=True, method="BFGS", options={"gtol": 1e-10, "maxiter": bfgs_iter}).x
    return t


def cluster_meat(S, cl):
    """sum over clusters g of s_g s_g', s_g the sum of S's rows (each unit's scores, n x k) in cluster g, and G.
    ValueError for one cluster, where the G / (G - 1) every clustered covariance takes is undefined."""
    _, gi = np.unique(np.asarray(cl), return_inverse=True)
    G = int(gi.max()) + 1
    if G < 2:
        raise ValueError("one cluster: a clustered covariance needs at least two")
    Sg = np.zeros((G, S.shape[1]))
    np.add.at(Sg, gi, S)
    return Sg.T @ Sg, G


def score_sandwich(H, S, cl=None, robust: bool = True):
    """The covariance from log L's Hessian H (or minus the information) and each unit's scores S (n x k): the sandwich
    robust, times n / (n - 1), or clustered by cl, times G / (G - 1), as Stata's vce(robust) and vce(cluster); with
    robust False and no cl the inverse information (Stata's default, oim). ValueError when H is not negative definite
    or nearly singular, judged on H scaled to a unit diagonal so the variables' units do not decide it (the scaled
    smallest eigenvalue under 1e-10 of the largest: a flat ridge, such as the truncated negative binomial's alpha
    running to infinity where only b0 + ln alpha is identified, whose covariance would have nan or negative
    variances), or there is one cluster."""
    dg = np.diag(H)
    ev = np.linalg.eigvalsh(-H / np.sqrt(np.outer(dg, dg))) if (dg < 0).all() else None
    if ev is None or not ev[0] > 1e-10 * ev[-1]:
        raise ValueError("the fit has no proper maximum: a parameter is not identified on these data")
    Hi = np.linalg.inv(-H)
    n = len(S)
    if cl is None:
        return Hi @ (S.T @ S) @ Hi * n / (n - 1) if robust else Hi
    M, G = cluster_meat(S, cl)
    return Hi @ M @ Hi * G / (G - 1)
