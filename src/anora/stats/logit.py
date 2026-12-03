"""Logit by Newton-Raphson for a 0/1 outcome, as Stata's logit fits it, with the covariance the inverse information
(Stata's default), a robust sandwich (times n / (n - 1), vce(robust)) or clustered (times G / (G - 1),
vce(cluster)), and each variable's average slope of the probability, mean of p(1 - p) b_j over the units, with its
delta-method standard error (margins, dydx(*), every variable treated as continuous).

With frac=True the outcome may be any share from 0 to 1: Papke and Wooldridge's (1996) fractional logit, the same
quasi-likelihood (Stata's fracreg logit, a binomial GLM with a logit link), whose standard errors are always the
sandwich since the binomial variance need not hold.
"""
from __future__ import annotations

import numpy as np

MAX_ITER = 100


LP_SECONDS = 10                                        # past this the LP gives up and Newton is the backstop


def separated(X, y) -> bool:
    """Whether the 0/1 outcome is completely or quasi-completely separated (Albert and Anderson 1984), so the logit
    has no finite maximum: a direction d with X d >= 0 where y = 1, <= 0 where y = 0, and not 0 everywhere. A
    linear programme (Konis 2007, R's detectseparation) on columns scaled to a largest value of 1, or, when X is
    ill-conditioned, on an orthonormal basis of its columns (times sqrt(n)): separation is a property of the space
    they span, and near-collinear columns in large units would hide it from the scaled ones.
    False when the LP runs past LP_SECONDS (Newton then fails to converge instead)."""
    from scipy.optimize import linprog
    X = np.asarray(X, dtype=np.float64)
    n = len(y)
    U, sv, _ = np.linalg.svd(X, full_matrices=False)
    if sv[-1] > 1e-6 * sv[0]:                          # well-conditioned: the scaled columns keep the dummies' zeros
        m = np.abs(X).max(axis=0)
        Q = X / np.where(m > 0, m, 1.0)
    else:
        Q = U[:, sv > 1e-10 * sv[0]] * np.sqrt(n)
    sign = np.where(np.asarray(y) > 0.5, 1.0, -1.0)
    A = -Q * sign[:, None]                             # sign_i q_i d >= 0
    r = linprog(A.sum(axis=0), A_ub=A, b_ub=np.zeros(n), bounds=[(-1, 1)] * Q.shape[1], method="highs",
                options={"time_limit": LP_SECONDS})
    return r.status == 0 and -r.fun > 1e-7 * n


def fit_logit(X, y, cl=None, robust: bool = True, frac: bool = False) -> dict:
    """X: n x k (the intercept included), y: 0/1 (frac: shares from 0 to 1), cl: cluster labels or None, robust: the
    sandwich (else the inverse information, when cl is None and not frac). Returns {b, V (k x k), ame, ame_se,
    ll, ll0, iter} (for frac the quasi-log likelihoods). ValueError for an outcome that is not 0/1 (or a share), one
    that never varies, or separation (a variable that predicts the outcome perfectly, so the coefficients run off)."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    if frac and not ((y >= 0) & (y <= 1)).all():
        raise ValueError("a fractional logit is of a share from 0 to 1 in every unit")
    if not frac and not np.isin(y, (0.0, 1.0)).all():
        raise ValueError("a logit is of an outcome that is 0 or 1 in every unit")
    robust = robust or frac
    ybar = float(y.mean())
    if ybar in (0.0, 1.0):
        raise ValueError("the outcome never varies")
    if cl is not None and len(np.unique(np.asarray(cl))) < 2:
        raise ValueError("the units left are all in one cluster, so clustered standard errors are not defined")
    if not frac and separated(X, y):
        raise ValueError("a variable predicts the outcome perfectly for some units (separation), so the logit "
                         "coefficients are not finite")
    b = np.zeros(k)
    b[0] = np.log(ybar / (1 - ybar))
    ll_old = -np.inf
    for it in range(1, MAX_ITER + 1):
        eta = X @ b
        p = 1 / (1 + np.exp(-eta))
        w = p * (1 - p)
        g = X.T @ (y - p)
        H = (X * w[:, None]).T @ X
        try:
            step = np.linalg.solve(H, g)
        except np.linalg.LinAlgError:
            raise ValueError("the information matrix is singular: a variable is collinear or predicts the outcome "
                             "perfectly") from None
        b = b + step
        eta = X @ b
        ll = float((y * eta - np.logaddexp(0, eta)).sum())
        if abs(ll - ll_old) <= 1e-12 * (abs(ll) + 1e-12) and np.abs(step).max() < 1e-9 * (1 + np.abs(b).max()):
            break
        ll_old = ll
    else:
        raise ValueError("the logit did not converge (a variable may predict the outcome perfectly)")
    p = 1 / (1 + np.exp(-(X @ b)))
    w = p * (1 - p)
    Hi = np.linalg.inv((X * w[:, None]).T @ X)
    S = X * (y - p)[:, None]
    if cl is None and not robust:
        meat = np.linalg.inv(Hi)
    elif cl is None:
        meat = S.T @ S * n / (n - 1)
    else:
        _, gi = np.unique(np.asarray(cl), return_inverse=True)
        G = int(gi.max()) + 1
        Sg = np.zeros((G, k))
        np.add.at(Sg, gi, S)
        meat = Sg.T @ Sg * G / (G - 1)
    V = Hi @ meat @ Hi
    # AME_j = mean(w) b_j; its gradient in b: mean(w) e_j + b_j mean(w (1 - 2p) x)
    mw = float(w.mean())
    dw = (X * (w * (1 - 2 * p))[:, None]).mean(axis=0)
    J = mw * np.eye(k) + np.outer(b, dw)
    Va = J @ V @ J.T
    ll0 = float(n * (ybar * np.log(ybar) + (1 - ybar) * np.log(1 - ybar)))
    return {"b": b.tolist(), "V": V.tolist(), "ame": (mw * b).tolist(),
            "ame_se": np.sqrt(np.maximum(np.diag(Va), 0)).tolist(), "ll": ll, "ll0": ll0, "iter": it}


def fit_probit(X, y, cl=None, robust: bool = True) -> dict:
    """As fit_logit for a probit of a 0/1 outcome (Stata's probit, statsmodels' Probit): Newton on the observed
    Hessian, sum lambda (lambda + eta) x x' with lambda the generalised residual phi / Phi (y = 1) or -phi / (1 - Phi)
    (y = 0); the covariance its inverse, or the sandwich with the same factors as the logit's; the average slope of
    the probability mean phi(eta) b_j. Same returns and refusals (no fractional probit)."""
    from scipy.stats import norm
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    if not np.isin(y, (0.0, 1.0)).all():
        raise ValueError("a probit is of an outcome that is 0 or 1 in every unit")
    ybar = float(y.mean())
    if ybar in (0.0, 1.0):
        raise ValueError("the outcome never varies")
    if cl is not None and len(np.unique(np.asarray(cl))) < 2:
        raise ValueError("the units left are all in one cluster, so clustered standard errors are not defined")
    if separated(X, y):
        raise ValueError("a variable predicts the outcome perfectly for some units (separation), so the probit "
                         "coefficients are not finite")
    one = y > 0.5

    def parts(b):
        """The linear index, the generalised residuals and the log-likelihood at b."""
        eta = X @ b
        lam = np.where(one, np.exp(norm.logpdf(eta) - norm.logcdf(eta)), -np.exp(norm.logpdf(eta) - norm.logsf(eta)))
        ll = float(np.where(one, norm.logcdf(eta), norm.logsf(eta)).sum())
        return eta, lam, ll

    b = np.zeros(k)
    b[0] = norm.ppf(ybar)
    ll_old = -np.inf
    for it in range(1, MAX_ITER + 1):
        eta, lam, _ = parts(b)
        H = (X * (lam * (lam + eta))[:, None]).T @ X
        try:
            step = np.linalg.solve(H, X.T @ lam)
        except np.linalg.LinAlgError:
            raise ValueError("the information matrix is singular: a variable is collinear or predicts the outcome "
                             "perfectly") from None
        b = b + step
        ll = parts(b)[2]
        if abs(ll - ll_old) <= 1e-12 * (abs(ll) + 1e-12) and np.abs(step).max() < 1e-9 * (1 + np.abs(b).max()):
            break
        ll_old = ll
    else:
        raise ValueError("the probit did not converge (a variable may predict the outcome perfectly)")
    eta, lam, ll = parts(b)
    Hi = np.linalg.inv((X * (lam * (lam + eta))[:, None]).T @ X)
    S = X * lam[:, None]
    if cl is None and not robust:
        V = Hi
    elif cl is None:
        V = Hi @ (S.T @ S) @ Hi * n / (n - 1)
    else:
        _, gi = np.unique(np.asarray(cl), return_inverse=True)
        G = int(gi.max()) + 1
        Sg = np.zeros((G, k))
        np.add.at(Sg, gi, S)
        V = Hi @ (Sg.T @ Sg) @ Hi * G / (G - 1)
    f = norm.pdf(eta)                                  # AME_j = mean(phi) b_j; d phi / d eta = -eta phi
    mf = float(f.mean())
    J = mf * np.eye(k) + np.outer(b, (X * (-eta * f)[:, None]).mean(axis=0))
    Va = J @ V @ J.T
    ll0 = float(n * (ybar * np.log(ybar) + (1 - ybar) * np.log(1 - ybar)))
    return {"b": b.tolist(), "V": V.tolist(), "ame": (mf * b).tolist(),
            "ame_se": np.sqrt(np.maximum(np.diag(Va), 0)).tolist(), "ll": ll, "ll0": ll0, "iter": it}
