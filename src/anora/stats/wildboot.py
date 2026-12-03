"""Wild cluster bootstrap p-value for one OLS coefficient (Cameron, Gelbach and Miller 2008; MacKinnon, Nielsen and
Webb 2023), as Stata's boottest and the wildboottest package compute it by default: WCR, the null b_j = 0 imposed,
Rademacher weights drawn per cluster, the bootstrap t with the CRV1 variance (G/(G-1) (n-1)/(n-k)), and the
symmetric two-sided p = share of |t*| >= |t|. With 2^G <= B every sign pattern is used once (full enumeration),
so the p is exact and needs no seed; the all-plus pattern and its mirror give |t*| = |t| and count, the
conservative convention (wildboottest's strict > counts them or not as rounding falls, so its p can be 2/2^G less). Clustered t-tests over-reject with few clusters; this is the usual remedy.
"""
from __future__ import annotations

import itertools

import numpy as np

MAX_ENUM = 2**16


def wild_cluster_p(X, y, cl, j: int, B: int = 9999, seed: int = 1, b0: float = 0.0) -> dict:
    """X: n x k (the intercept included), y: n, cl: each unit's cluster label, j: the coefficient's column, b0: the
    null value (0 by default). Returns {t, p, B, G, enumerated}. ValueError with fewer than 2 clusters."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    _, g = np.unique(np.asarray(cl), return_inverse=True)
    G = int(g.max()) + 1
    if G < 2:
        raise ValueError("one cluster: there is nothing to bootstrap over")
    C = np.zeros((n, G))
    C[np.arange(n), g] = 1.0
    XtXi = np.linalg.pinv(X.T @ X)
    w = X @ XtXi[j]                                   # b_j = w'y
    adj = G / (G - 1) * (n - 1) / (n - k)

    def t_of(Y):                                      # Y: n x m outcomes -> the m t-statistics of b_j
        """Each column of Y's clustered t-statistic of b_j."""
        E = Y - X @ (XtXi @ (X.T @ Y))
        S = C.T @ (w[:, None] * E)                    # each cluster's score for b_j
        return (w @ Y) / np.sqrt(adj * (S * S).sum(axis=0))

    t = float(t_of(y[:, None])[0]) - b0 / float(np.sqrt(adj * ((C.T @ (w * (y - X @ (XtXi @ (X.T @ y))))) ** 2).sum()))
    Xr = np.delete(X, j, axis=1)
    y0 = y - b0 * X[:, j]
    fit_r = Xr @ np.linalg.lstsq(Xr, y0, rcond=None)[0] + b0 * X[:, j]
    u = y - fit_r
    enumerated = 2**G <= min(B, MAX_ENUM)
    if enumerated:
        V = np.array(list(itertools.product((1.0, -1.0), repeat=G))).T          # G x 2^G
    else:
        V = np.random.default_rng(seed).choice((-1.0, 1.0), size=(G, B))
    ts = np.concatenate([t_of(fit_r[:, None] + u[:, None] * (C @ V[:, a:a + 2000])) for a in range(0, V.shape[1], 2000)])
    if b0:                                             # t_of tests b_j = 0; the bootstrap t is about b0
        se_s = np.concatenate([_se_of(X, XtXi, w, C, adj, fit_r[:, None] + u[:, None] * (C @ V[:, a:a + 2000]))
                               for a in range(0, V.shape[1], 2000)])
        ts = ts - b0 / se_s
    return {"t": t, "p": float(np.mean(np.abs(ts) >= abs(t) - 1e-12 * max(1.0, abs(t)))), "B": int(V.shape[1]), "G": G,
            "enumerated": bool(enumerated)}


def _se_of(X, XtXi, w, C, adj, Y):
    """Each column of Y's clustered standard error of b_j."""
    E = Y - X @ (XtXi @ (X.T @ Y))
    S = C.T @ (w[:, None] * E)
    return np.sqrt(adj * (S * S).sum(axis=0))


def wild_cluster_ci(X, y, cl, j: int, B: int = 9999, seed: int = 1, level: float = 0.95) -> dict:
    """The wild cluster bootstrap confidence interval for b_j by test inversion, as boottest reports it: the null
    values b0 whose WCR p (the draws of wild_cluster_p, the same for every b0) is above 1 - level, found by
    bisection out from the estimate, where p is 1. Under b_j = b0 each bootstrap outcome is linear in b0, so every
    draw's t is a closed form in b0 and an evaluation costs O(B). Returns {lo, hi, level}; a bound is None when
    p stays above 1 - level out to 1000 standard errors (too few clusters to bound it). Assumes the set is an
    interval (boottest can report a union of intervals in rare cases)."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    _, g = np.unique(np.asarray(cl), return_inverse=True)
    G = int(g.max()) + 1
    if G < 2:
        raise ValueError("one cluster: there is nothing to bootstrap over")
    C = np.zeros((n, G))
    C[np.arange(n), g] = 1.0
    XtXi = np.linalg.pinv(X.T @ X)
    w = X @ XtXi[j]
    adj = G / (G - 1) * (n - 1) / (n - k)
    b = float(w @ y)
    se = float(_se_of(X, XtXi, w, C, adj, y[:, None])[0])
    xj = X[:, j]
    Xr = np.delete(X, j, axis=1)

    def resid_r(v):
        """The residuals of v regressed on every column but j."""
        return v - Xr @ np.linalg.lstsq(Xr, v, rcond=None)[0]
    uy, ux = resid_r(y), resid_r(xj)                   # u(b0) = uy - b0 ux; fit(b0) = (y - uy) + b0 ux
    if 2**G <= min(B, MAX_ENUM):
        V = np.array(list(itertools.product((1.0, -1.0), repeat=G))).T
    else:
        V = np.random.default_rng(seed).choice((-1.0, 1.0), size=(G, B))
    num_a, num_b, saa, sab, sbb = [], [], [], [], []
    for a in range(0, V.shape[1], 2000):
        CV = C @ V[:, a:a + 2000]
        A = (y - uy)[:, None] + uy[:, None] * CV       # y*(b0) = A + b0 Bm
        Bm = ux[:, None] * (1 - CV)
        num_a.append(w @ A)
        num_b.append(w @ Bm)
        SA = C.T @ (w[:, None] * (A - X @ (XtXi @ (X.T @ A))))
        SB = C.T @ (w[:, None] * (Bm - X @ (XtXi @ (X.T @ Bm))))
        saa.append((SA * SA).sum(axis=0))
        sab.append((SA * SB).sum(axis=0))
        sbb.append((SB * SB).sum(axis=0))
    na, nb_, qa, qb, qc = (np.concatenate(v) for v in (num_a, num_b, saa, sab, sbb))
    alpha = 1 - level

    def p_of(b0):
        """The wild bootstrap p-value of b_j = b0."""
        ts = (na + b0 * nb_ - b0) / np.sqrt(adj * np.maximum(qa + 2 * b0 * qb + b0 * b0 * qc, 1e-300))
        t = (b - b0) / se
        return float(np.mean(np.abs(ts) >= abs(t) - 1e-12 * max(1.0, abs(t))))

    def bound(sign):
        """The interval's end on one side (sign +1 or -1): the step doubles until p falls to alpha, then
        bisection; None beyond 1000 standard errors."""
        inside, step = b, se
        while p_of(b + sign * step) > alpha:
            inside, step = b + sign * step, 2 * step
            if step > 1000 * se:
                return None
        out = b + sign * step
        for _ in range(100):
            mid = (inside + out) / 2
            if p_of(mid) > alpha:
                inside = mid
            else:
                out = mid
            if abs(out - inside) <= 1e-10 * max(se, abs(b)):
                break
        return (inside + out) / 2
    return {"lo": bound(-1), "hi": bound(1), "level": level}
