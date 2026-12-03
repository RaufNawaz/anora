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


def separated_ordered(X, yi, J: int) -> bool:
    """Whether the ordered model has no finite maximum (complete or quasi-complete separation): a direction d in b
    and delta in the cutpoints, delta non-decreasing, along which no unit's probability falls, kappa_j - x'b rising
    for every unit below the top and kappa_{j-1} - x'b falling for every unit above the bottom, and some unit's rises.
    The binary case (anora.stats.logit.separated) is J = 2. A linear programme on X's columns scaled to a largest
    value of 1 once centred, slacks maximised in a box; False when it runs past the logit's LP_SECONDS."""
    from scipy.optimize import linprog

    from anora.stats.logit import LP_SECONDS
    X = np.asarray(X, dtype=np.float64)
    n, k = X.shape
    Q = X - X.mean(axis=0)                             # centred: the cutpoints absorb a shift, and a large mean would
    mx = np.abs(Q).max(axis=0)                         # otherwise scale a column's variation below the LP's cutoff
    Q = Q / np.where(mx > 0, mx, 1.0)
    rows = []                                          # each row r: r @ [d, delta] >= 0
    up, lo = yi < J - 1, yi > 0
    E = np.eye(J - 1)
    rows.append(np.column_stack([-Q[up], E[yi[up]]]))  # delta_{y} - x d >= 0
    rows.append(np.column_stack([Q[lo], -E[yi[lo] - 1]]))   # x d - delta_{y-1} >= 0
    A = np.vstack(rows)
    mono = np.column_stack([np.zeros((J - 2, k)), np.diff(E, axis=0)])   # delta_{j+1} - delta_j >= 0
    r = linprog(-A.sum(axis=0), A_ub=-np.vstack([A, mono]), b_ub=np.zeros(len(A) + J - 2),
                bounds=[(-1, 1)] * (k + J - 1), method="highs", options={"time_limit": LP_SECONDS})
    return r.status == 0 and -r.fun > 1e-7 * n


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
    if separated_ordered(X, yi, J):
        raise ValueError("a variable predicts the outcome perfectly for some units (separation), so the ordered "
                         "model's coefficients are not finite")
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
    sc = 1 / np.sqrt(np.abs(np.diag(H)))               # unit diagonal: the units of X alone do not make it singular
    ev = np.linalg.eigvalsh(-H * np.outer(sc, sc))
    if ev[0] <= 1e-10 * ev[-1]:                        # quasi-separation: Newton's steps shrink to rounding while b runs off
        raise ValueError("a variable predicts the outcome perfectly for some units (separation), or is collinear with "
                         "others, so the coefficients are not finite")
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
    ame, ame_se = _ame(X, th[:k], th[k:], V, pdf, dpdf)
    return {"b": th[:k].tolist(), "cuts": th[k:].tolist(), "V": V.tolist(), "ll": ll,
            "ll0": float((counts * np.log(counts / n)).sum()), "levels": levels.tolist(), "counts": counts.tolist(),
            "ame": ame.tolist(), "ame_se": ame_se.tolist(), "iter": it}


def _ame(X, b, cuts, V, pdf, dpdf):
    """Average slopes of the chance of each value (k x J), as Stata's margins, dydx(*) predict(outcome(#)) after
    ologit / oprobit: mean_i of -b_l (f(kappa_j - eta_i) - f(kappa_{j-1} - eta_i)), with delta-method standard errors
    from V (b then the cutpoints)."""
    n, k = X.shape
    J = len(cuts) + 1
    kap = np.r_[-np.inf, cuts, np.inf]
    eta = X @ b
    ame, se = np.zeros((k, J)), np.zeros((k, J))
    for j in range(J):
        a, c = kap[j + 1] - eta, kap[j] - eta
        df = pdf(a) - pdf(c)                           # d P(y = j) / d eta = -(f(a) - f(c))
        ddf = dpdf(a) - dpdf(c)
        mdf, xd = float(df.mean()), X.T @ ddf / n      # mean of (f'(a) - f'(c)) x, one per column
        for l in range(k):
            g = np.zeros(k + J - 1)                    # gradient of -b_l mean(df) in (b, cutpoints)
            g[:k] = b[l] * xd
            g[l] -= mdf
            if j < J - 1:
                g[k + j] = -b[l] * float(dpdf(a).mean())
            if j > 0:
                g[k + j - 1] = b[l] * float(dpdf(c).mean())
            ame[l, j] = -b[l] * mdf
            se[l, j] = np.sqrt(max(float(g @ V @ g), 0.0))
    return ame, se


def brant(X, y) -> dict:
    """Brant's (1990) test that an ordered logit's slopes are the same at every cutpoint (its parallel-lines or
    proportional-odds assumption), as Stata's brant and R's brant::brant: the J - 1 binary logits of y above each
    level but the top, their slopes stacked with Brant's covariance (each logit's inverse information on the
    diagonal; between the splits m < l, (X'W_m X)^-1 X'W_ml X (X'W_l X)^-1 with W_ml = diag(pi_l (1 - pi_m)), X with
    its constant), and Wald tests that they are equal: jointly, chi2((J - 2) k), and per column of X, chi2(J - 2).
    X: n x k with no constant. Returns {joint: {stat, df, p}, cols: [{stat, df, p}]}. ValueError when a binary
    logit cannot be fitted (separation in a split, say)."""
    from scipy.stats import chi2

    from anora.stats.logit import fit_logit
    X = np.asarray(X, dtype=np.float64)
    levels, yi = np.unique(np.asarray(y, dtype=np.float64), return_inverse=True)
    n, k = X.shape
    J = len(levels)
    if J < 3:
        raise ValueError("the parallel-lines test needs an outcome with at least 3 values")
    X1 = np.column_stack([np.ones(n), X])
    fits, pis, Ai = [], [], []
    for m in range(J - 1):
        try:
            r = fit_logit(X1, (yi > m) * 1.0, robust=False)
        except ValueError as e:
            raise ValueError(f"the binary logit of the outcome above {levels[m]:g} cannot be fitted ({e})") from None
        b = np.asarray(r["b"])
        pi = 1 / (1 + np.exp(-(X1 @ b)))
        fits.append(b[1:])
        pis.append(pi)
        Ai.append(np.linalg.inv((X1 * (pi * (1 - pi))[:, None]).T @ X1))   # = the logit's classical V
    V = np.zeros(((J - 1) * k, (J - 1) * k))
    for m in range(J - 1):
        for l in range(m, J - 1):
            B = Ai[m] if m == l else Ai[m] @ ((X1 * (pis[l] * (1 - pis[m]))[:, None]).T @ X1) @ Ai[l]
            V[m * k:(m + 1) * k, l * k:(l + 1) * k] = B[1:, 1:]
            V[l * k:(l + 1) * k, m * k:(m + 1) * k] = B[1:, 1:].T
    beta = np.concatenate(fits)                        # split by split, k slopes each
    C = np.zeros((J - 2, J - 1))                        # the first split's slope minus each later one's
    C[:, 0] = 1.0
    C[np.arange(J - 2), np.arange(1, J - 1)] = -1.0

    def wald(D, b, Vb):
        stat = float((D @ b) @ np.linalg.solve(D @ Vb @ D.T, D @ b))
        return {"stat": stat, "df": D.shape[0], "p": float(chi2.sf(stat, D.shape[0]))}
    cols = []
    for j in range(k):
        s = np.arange(j, (J - 1) * k, k)
        cols.append(wald(C, beta[s], V[np.ix_(s, s)]))
    return {"joint": wald(np.kron(C, np.eye(k)), beta, V), "cols": cols}
