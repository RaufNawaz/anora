"""Logit by Newton-Raphson for a 0/1 outcome, as Stata's logit fits it, with the covariance the inverse information
(Stata's default), a robust sandwich (times n / (n - 1), vce(robust)) or clustered (times G / (G - 1),
vce(cluster)), and each variable's average slope of the probability, mean of p(1 - p) b_j over the units, with its
delta-method standard error (margins, dydx(*), every variable treated as continuous).

With frac=True the outcome may be any share from 0 to 1: Papke and Wooldridge's (1996) fractional logit, the same
quasi-likelihood (Stata's fracreg logit, a binomial GLM with a logit link), whose standard errors are always the
sandwich since the binomial variance need not hold.

fit_firth: Firth's (1993) penalized logit, as R's logistf, finite where a variable separates the outcome.
"""
from __future__ import annotations

import numpy as np

from anora.stats.mle import score_sandwich, unit_scale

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
    V = score_sandwich(-(X * w[:, None]).T @ X, X * (y - p)[:, None], cl, robust)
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
    V = score_sandwich(-(X * (lam * (lam + eta))[:, None]).T @ X, X * lam[:, None], cl, robust)
    f = norm.pdf(eta)                                  # AME_j = mean(phi) b_j; d phi / d eta = -eta phi
    mf = float(f.mean())
    J = mf * np.eye(k) + np.outer(b, (X * (-eta * f)[:, None]).mean(axis=0))
    Va = J @ V @ J.T
    ll0 = float(n * (ybar * np.log(ybar) + (1 - ybar) * np.log(1 - ybar)))
    return {"b": b.tolist(), "V": V.tolist(), "ame": (mf * b).tolist(),
            "ame_se": np.sqrt(np.maximum(np.diag(Va), 0)).tolist(), "ll": ll, "ll0": ll0, "iter": it}


def fit_cloglog(X, y, cl=None, robust: bool = True) -> dict:
    """As fit_probit for a complementary log-log model of a 0/1 outcome (Stata's cloglog, R's glm(binomial("cloglog"))):
    P(y = 1) = 1 - exp(-exp(eta)), asymmetric, so suited to a rare 1 (exp(b) is the ratio of the hazard when the 1
    is the end of a spell). With w = exp(eta): log L = sum y log(1 - e^-w) - (1 - y) w; the score in eta w / expm1(w)
    for a 1 and -w for a 0; log L is concave in eta, so Newton on the observed Hessian. The covariance its inverse or
    the sandwich (anora.stats.mle.score_sandwich); the average slope of the probability mean(w e^-w) b_j. Same
    returns and refusals as fit_probit."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    if not np.isin(y, (0.0, 1.0)).all():
        raise ValueError("a complementary log-log model is of an outcome that is 0 or 1 in every unit")
    ybar = float(y.mean())
    if ybar in (0.0, 1.0):
        raise ValueError("the outcome never varies")
    if cl is not None and len(np.unique(np.asarray(cl))) < 2:
        raise ValueError("the units left are all in one cluster, so clustered standard errors are not defined")
    if separated(X, y):
        raise ValueError("a variable predicts the outcome perfectly for some units (separation), so the "
                         "complementary log-log coefficients are not finite")
    one = y > 0.5

    def parts(b):
        """log L, each unit's score in eta and its second derivative in eta, at b."""
        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):   # e^w overflows past eta ~ 6.6
            w = np.exp(X @ b)
            em = np.expm1(w)
            g1 = np.where(w < 700, w / em, 0.0)            # w / (e^w - 1); 0 once e^w overflows
            d1 = g1 - np.where(w < 700, g1 * g1 * (em + 1), 0.0)   # d/d eta: g - g^2 e^w
            ll = float(np.where(one, np.log(-np.expm1(-w)), -w).sum())
        return ll, np.where(one, g1, -w), np.where(one, d1, -w)

    b = np.zeros(k)
    b[0] = np.log(-np.log1p(-ybar))                    # start: every unit at the share of 1s
    ll, s, h = parts(b)
    for it in range(1, MAX_ITER + 1):
        try:
            step = np.linalg.solve((X * h[:, None]).T @ X, -X.T @ s)
        except np.linalg.LinAlgError:
            raise ValueError("the information matrix is singular: a variable is collinear or predicts the outcome "
                             "perfectly") from None
        t = 1.0
        while (new := parts(b + t * step))[0] < ll - 1e-12 * abs(ll) and t > 1e-8:   # halve until log L holds
            t /= 2
        b, old, (ll, s, h) = b + t * step, ll, new     # the accepted point's parts, reused by the next step
        if abs(ll - old) <= 1e-12 * (abs(ll) + 1e-12) and np.abs(t * step).max() < 1e-9 * (1 + np.abs(b).max()):
            break
    else:
        raise ValueError("the complementary log-log model did not converge (a variable may predict the outcome "
                         "perfectly)")
    V = score_sandwich((X * h[:, None]).T @ X, X * s[:, None], cl, robust)
    eta = X @ b
    with np.errstate(over="ignore", invalid="ignore"):
        w = np.exp(eta)
        fin = np.isfinite(w)                           # w overflows past eta ~ 709.8: f and its slope are 0 there, not inf * 0
        f = np.where(fin, w * np.exp(-w), 0.0)         # the density in eta
        df = np.where(fin, f * (1 - w), 0.0)           # d f / d eta = f (1 - w)
    mf = float(f.mean())
    J = mf * np.eye(k) + np.outer(b, (X * df[:, None]).mean(axis=0))
    ll0 = float(n * (ybar * np.log(ybar) + (1 - ybar) * np.log(1 - ybar)))
    return {"b": b.tolist(), "V": V.tolist(), "ame": (mf * b).tolist(),
            "ame_se": np.sqrt(np.maximum(np.diag(J @ V @ J.T), 0)).tolist(), "ll": ll, "ll0": ll0, "iter": it}


def fit_firth(X, y, cols=()) -> dict:
    """Firth's (1993) penalized logit, as R's logistf 1.26: the log likelihood plus 1/2 log|X'WX| (the Jeffreys prior),
    whose maximum is finite even where a variable separates the outcome (Heinze and Schemper 2002). X: n x k (the
    intercept included), y: 0/1. Newton on the modified score X'(y - p + h (1/2 - p)), h the hat values of W^1/2 X,
    the information X'WX as the step's matrix, steps capped at 5 and halved until the penalized log likelihood rises,
    as logistf.fit. V: logistf's covariance, the inverse of X' diag(w (1 + h)) X, the information of its augmented
    data (not X'WX's inverse, nor the penalized Hessian's: they differ by a few percent). For each column in cols:
    the penalized likelihood-ratio test that it is 0 (the others refitted, the penalty on the whole design, as
    logistf's p) and the 95% interval from the profile penalized likelihood (logistf's ci.lower and ci.upper; None
    where the profile does not fall far enough within 2^30 standard errors). Returns {b, V, ll (penalized), ll0 (the
    intercept-only model's, the same penalty), tests: [{chi2, p, lo, hi}] in cols' order, iter}. ValueError for an
    outcome that is not 0/1 or never varies, a rank-deficient X, or no convergence."""
    from scipy.optimize import brentq
    from scipy.special import expit
    from scipy.stats import chi2
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    k = X.shape[1]
    if not np.isin(y, (0.0, 1.0)).all():
        raise ValueError("Firth's logit is of an outcome that is 0 or 1 in every unit")
    if y.min() == y.max():
        raise ValueError("the outcome never varies")
    cx = unit_scale(X)                                 # columns in large or small units: fitted rescaled
    X = X / cx
    if np.linalg.matrix_rank(X) < k:
        raise ValueError("the variables are collinear")

    def pll(b):
        """The penalized log likelihood at b, with p, the weights w and the information X'WX."""
        eta = X @ b
        p = expit(eta)
        w = p * (1 - p)
        info = X.T @ (X * w[:, None])
        return float((y * eta - np.logaddexp(0, eta)).sum() + 0.5 * np.linalg.slogdet(info)[1]), p, w, info

    def fit(free, b, maxit=200):
        """Maximise over the coordinates in free, the rest held at b's: (b, penalized ll, h, iterations)."""
        l0, p, w, info = pll(b)
        for it in range(1, maxit + 1):
            h = w * np.einsum("ij,jk,ik->i", X, np.linalg.inv(info), X)
            U = X.T @ (y - p + h * (0.5 - p))
            step = np.zeros(k)
            step[free] = np.linalg.solve(info[np.ix_(free, free)], U[free])
            step *= min(1.0, 5 / max(np.abs(step).max(), 1e-300))
            for _ in range(60):                        # halve until the penalized likelihood does not fall
                l1, p1, w1, i1 = pll(b + step)
                if l1 >= l0 - 1e-12 * abs(l0):
                    break
                step /= 2
            b, l0, p, w, info = b + step, l1, p1, w1, i1
            if np.abs(step).max() < 1e-12 * max(1.0, np.abs(b).max()) and np.abs(U[free]).max() < 1e-8:
                return b, l0, h, it
        raise ValueError("Firth's logit did not converge")

    every = np.arange(k)
    b, top, h, it = fit(every, np.zeros(k), 1000)     # complete separation at large n: b in the thousands, steps of 5
    w = pll(b)[2]
    V = np.linalg.inv(X.T @ (X * (w * (1 + h))[:, None]))
    crit = float(chi2.ppf(0.95, 1)) / 2
    tests = []
    for j in cols:
        free = every[every != j]

        last = [b]                                     # the previous profile point's fit: drop's second start

        def drop(c, j=j, free=free, last=last):
            """How far the profile at b_j = c falls below the top, less the 95% cut (0 at the interval's ends). The
            profile can have more than one stationary point, so the fit starts from the top and from the previous
            profile point and keeps the higher; inf where neither fits (b_j so far out that the weights underflow,
            past the cut: brentq then closes in on the crossing between it and b_j)."""
            best = None
            for s in {id(v): v for v in (b, last[0])}.values():
                bb = s.copy()
                bb[j] = c
                try:
                    r = fit(free, bb)
                except (np.linalg.LinAlgError, ValueError):
                    continue
                if best is None or r[1] > best[1]:
                    best = r
            if best is None:
                return np.inf
            last[0] = best[0]
            return top - best[1] - crit
        stat = max(2 * (drop(0.0) + crit), 0.0)
        se = float(np.sqrt(V[j, j]))
        ends = []
        for sign in (-1, 1):                           # step out (doubling) until the profile falls past the cut
            d, e, last[0] = se, None, b
            for _ in range(30):
                if drop(b[j] + sign * d) > 0:
                    e = brentq(drop, *sorted((b[j], b[j] + sign * d)), xtol=1e-12)
                    break
                d *= 2
            if e is not None and abs(drop(e)) > 1e-6:  # brentq closed on a jump, not a crossing: no end to report
                e = None
            ends.append(e)
        tests.append({"chi2": stat, "p": float(chi2.sf(stat, 1)), "lo": ends[0], "hi": ends[1]})
    shift = float(np.log(cx).sum())                    # the penalty's 1/2 log|X'WX| in the original units
    for j, tst in zip(cols, tests):
        tst["lo"], tst["hi"] = (None if e is None else e / cx[j] for e in (tst["lo"], tst["hi"]))
    return {"b": (b / cx).tolist(), "V": (V / np.outer(cx, cx)).tolist(), "ll": top + shift,
            "ll0": fit(np.array([0]), np.zeros(k))[1] + shift, "tests": tests, "iter": it}
