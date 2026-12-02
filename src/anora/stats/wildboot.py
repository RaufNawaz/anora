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


def wild_cluster_p(X, y, cl, j: int, B: int = 9999, seed: int = 1) -> dict:
    """X: n x k (the intercept included), y: n, cl: each unit's cluster label, j: the coefficient's column.
    Returns {t, p, B, G, enumerated}. ValueError with fewer than 2 clusters."""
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
        E = Y - X @ (XtXi @ (X.T @ Y))
        S = C.T @ (w[:, None] * E)                    # each cluster's score for b_j
        return (w @ Y) / np.sqrt(adj * (S * S).sum(axis=0))

    t = float(t_of(y[:, None])[0])
    Xr = np.delete(X, j, axis=1)
    fit_r = Xr @ np.linalg.lstsq(Xr, y, rcond=None)[0]
    u = y - fit_r
    enumerated = 2**G <= min(B, MAX_ENUM)
    if enumerated:
        V = np.array(list(itertools.product((1.0, -1.0), repeat=G))).T          # G x 2^G
    else:
        V = np.random.default_rng(seed).choice((-1.0, 1.0), size=(G, B))
    ts = np.concatenate([t_of(fit_r[:, None] + u[:, None] * (C @ V[:, a:a + 2000])) for a in range(0, V.shape[1], 2000)])
    return {"t": t, "p": float(np.mean(np.abs(ts) >= abs(t) - 1e-12 * max(1.0, abs(t)))), "B": int(V.shape[1]), "G": G,
            "enumerated": bool(enumerated)}
