"""Wild cluster bootstrap p-value for one OLS coefficient (Cameron, Gelbach and Miller 2008; MacKinnon, Nielsen and
Webb 2023), as Stata's boottest and the wildboottest package compute it by default: WCR, the null b_j = 0 imposed,
Rademacher weights drawn per cluster, the bootstrap t with the CRV1 variance (G/(G-1) (n-1)/(n-k)), and the
symmetric two-sided p = share of |t*| >= |t|. With 2^G <= B every sign pattern is used once (full enumeration),
so the p is exact and needs no seed; the all-plus pattern and its mirror give |t*| = |t| and count, the
conservative convention (wildboottest's strict > counts them or not as rounding falls, so its p can be 2/2^G less). Clustered t-tests over-reject with few clusters; this is the usual remedy.

Each draw's outcome is f + r v_g (v_g its cluster's sign), so its b_j and cluster scores are sums over clusters
(Roodman et al. 2019, boottest's algebra): the draws cost G k per draw, with no n x G indicator or n x B outcomes.
"""
from __future__ import annotations

import itertools

import numpy as np

from anora.stats.mle import lstsq, xtx_pinv

MAX_ENUM = 2**16
CHUNK = 2000                                           # draws at a time: bounds the G x draws temporaries


class _Setup:
    """What every draw shares: the clusters g (G of them), (X'X)^+, w (b_j = w'y), the CRV1 factor adj, and the
    sign draws V (G x B; every pattern when 2^G <= min(B, MAX_ENUM))."""

    def __init__(self, X, y, cl, j: int, B: int, seed: int):
        self.X = np.asarray(X, dtype=np.float64)
        self.y = np.asarray(y, dtype=np.float64)
        n, k = self.X.shape
        _, self.g = np.unique(np.asarray(cl), return_inverse=True)
        self.G = G = int(self.g.max()) + 1
        if G < 2:
            raise ValueError("one cluster: there is nothing to bootstrap over")
        self.XtXi = xtx_pinv(self.X)
        self.w = self.X @ self.XtXi[j]
        self.adj = G / (G - 1) * (n - 1) / (n - k)
        self.P = self.csum(self.w[:, None] * self.X) @ self.XtXi     # G x k: each cluster's w'X (X'X)^+
        self.enumerated = 2**G <= min(B, MAX_ENUM)
        if self.enumerated:
            self.V = np.array(list(itertools.product((1.0, -1.0), repeat=G))).T          # G x 2^G
        else:
            self.V = np.random.default_rng(seed).choice((-1.0, 1.0), size=(G, B))

    def csum(self, A):
        """Each cluster's sum of A's rows (A: n or n x m)."""
        if A.ndim == 1:
            return np.bincount(self.g, weights=A, minlength=self.G)
        return np.stack([np.bincount(self.g, weights=A[:, c], minlength=self.G) for c in range(A.shape[1])], axis=1)

    def draws(self, f, r):
        """For the outcomes y* = f + r v_g, CHUNK draws at a time: w'y* (b_j of each draw) and each cluster's score
        for b_j (G x draws), sum over the cluster of w_i e_i, e the residuals of y* on X."""
        wr, M = self.csum(self.w * r), self.csum(self.X * r[:, None])          # X'(r v_g) = M'V
        a, Sf = float(self.w @ f), self.csum(self.w * f) - self.P @ (self.X.T @ f)
        for c in range(0, self.V.shape[1], CHUNK):
            V = self.V[:, c:c + CHUNK]
            yield a + wr @ V, Sf[:, None] + wr[:, None] * V - self.P @ (M.T @ V)

    def se(self, v):
        """v's clustered standard error of b_j (v an outcome: n)."""
        e = v - self.X @ (self.XtXi @ (self.X.T @ v))
        return float(np.sqrt(self.adj * (self.csum(self.w * e) ** 2).sum()))


def _p(ts, t) -> float:
    """The share of |t*| >= |t|, to rounding."""
    return float(np.mean(np.abs(ts) >= abs(t) - 1e-12 * max(1.0, abs(t))))


def wild_cluster_p(X, y, cl, j: int, B: int = 9999, seed: int = 1, b0: float = 0.0) -> dict:
    """X: n x k (the intercept included), y: n, cl: each unit's cluster label, j: the coefficient's column, b0: the
    null value (0 by default). Returns {t, p, B, G, enumerated}. ValueError with fewer than 2 clusters."""
    s = _Setup(X, y, cl, j, B, seed)
    X, y = s.X, s.y
    t = (float(s.w @ y) - b0) / s.se(y)
    Xr = np.delete(X, j, axis=1)
    fit_r = Xr @ lstsq(Xr, y - b0 * X[:, j]) + b0 * X[:, j]
    ts = np.concatenate([(num - b0) / np.sqrt(s.adj * (S * S).sum(axis=0)) for num, S in s.draws(fit_r, y - fit_r)])
    return {"t": t, "p": _p(ts, t), "B": int(s.V.shape[1]), "G": s.G, "enumerated": bool(s.enumerated)}


def wild_cluster_ci(X, y, cl, j: int, B: int = 9999, seed: int = 1, level: float = 0.95) -> dict:
    """The wild cluster bootstrap confidence interval for b_j by test inversion, as boottest reports it: the null
    values b0 whose WCR p (the draws of wild_cluster_p, the same for every b0) is above 1 - level, found by
    bisection out from the estimate, where p is 1. Under b_j = b0 each bootstrap outcome is linear in b0, so every
    draw's t is a closed form in b0 and an evaluation costs O(B). Returns {lo, hi, level} and wild_cluster_p's
    {t, p, B, G, enumerated} for b0 = 0 (the same draws: one pass gives both); a bound is None when p stays above
    1 - level out to 1000 standard errors (too few clusters to bound it). Assumes the set is an interval (boottest
    can report a union of intervals in rare cases)."""
    s = _Setup(X, y, cl, j, B, seed)
    X, y = s.X, s.y
    b = float(s.w @ y)
    se = s.se(y)
    Xr = np.delete(X, j, axis=1)

    def resid_r(v):
        """The residuals of v regressed on every column but j."""
        return v - Xr @ lstsq(Xr, v)
    uy, ux = resid_r(y), resid_r(X[:, j])              # u(b0) = uy - b0 ux; fit(b0) = (y - uy) + b0 ux
    # y*(b0) = A + b0 Bm: A = (y - uy) + uy v_g, Bm = ux (1 - v_g)
    parts = [(na, nb_, (SA * SA).sum(axis=0), (SA * SB).sum(axis=0), (SB * SB).sum(axis=0))
             for (na, SA), (nb_, SB) in zip(s.draws(y - uy, uy), s.draws(ux, -ux), strict=True)]
    na, nb_, qa, qb, qc = (np.concatenate(v) for v in zip(*parts, strict=True))
    alpha = 1 - level

    def p_of(b0):
        """The wild bootstrap p-value of b_j = b0."""
        ts = (na + b0 * nb_ - b0) / np.sqrt(s.adj * np.maximum(qa + 2 * b0 * qb + b0 * b0 * qc, 1e-300))
        return _p(ts, (b - b0) / se)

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
    return {"lo": bound(-1), "hi": bound(1), "level": level, "t": b / se, "p": p_of(0.0), "B": int(s.V.shape[1]),
            "G": s.G, "enumerated": bool(s.enumerated)}
