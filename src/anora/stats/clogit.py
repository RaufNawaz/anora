"""The conditional (fixed-effects) logit, as Stata's clogit y x, group(g) and xtlogit, fe (R's survival::clogit):
each group's likelihood conditioned on its number of 1s, so the groups' intercepts drop out instead of being
estimated (Chamberlain 1980). A logit with one dummy per group estimates those intercepts too, which biases its
coefficients when groups are small (the incidental-parameter problem; with 2 units per group the slopes double);
the conditional logit does not. A group whose outcome is all 0 or all 1 carries no information and is left out.

P(the group's 1s are where they are | s of them) = exp(sum_{y=1} x'b) / sum over every set S of s units of
exp(sum_S x'b). The denominator, its gradient and Hessian by the recursion over units of Gail, Lubin and Rubinstein
(1981), rescaled at each step so large groups do not overflow. Newton-Raphson on the analytic Hessian (log L is
concave); the covariance the inverse information, or the sandwich over groups (Stata's clogit, vce(robust): the
groups are the units, times G / (G - 1)) or over clusters that nest the groups.
"""
from __future__ import annotations

import numpy as np

from anora.stats.mle import score_sandwich

MAX_ITER = 100
SEPARATED = ("a variable separates the outcome within groups (it predicts which units are 1 in some groups), so the "
             "conditional logit has no finite maximum")


def _group(Xg, eta, s):
    """(log denominator, its gradient, its Hessian) for one group: X (n x K), eta = X b, s ones. f[m], g[m], h[m]:
    the sum over sets of size m of the first units of exp(sum eta), and its first and second derivatives, all
    divided by exp(scale), the running log rescaling."""
    n, K = Xg.shape
    e = np.exp(eta - eta.max())                        # a shift by c multiplies every size-s term by exp(s c)
    f = np.zeros(s + 1)
    g = np.zeros((s + 1, K))
    h = np.zeros((s + 1, K, K))
    f[0] = 1.0
    scale = s * eta.max()
    for i in range(n):
        x = Xg[i]
        f1, g1, h1 = f[:-1].copy(), g[:-1].copy(), h[:-1].copy()
        xg = x[None, :, None] * g1[:, None, :]
        h[1:] += e[i] * (np.outer(x, x)[None] * f1[:, None, None] + xg + xg.transpose(0, 2, 1) + h1)
        g[1:] += e[i] * (x[None] * f1[:, None] + g1)
        f[1:] += e[i] * f1
        top = f.max()                                  # rescale: only the ratios g / f, h / f and log f matter
        f, g, h, scale = f / top, g / top, h / top, scale + np.log(top)
    return np.log(f[s]) + scale, g[s] / f[s], h[s] / f[s]


def fit_clogit(X, y, groups, cl=None, robust: bool = False) -> dict:
    """X: n x k without a constant, y: 0/1, groups: the fixed-effect group of each unit, cl: clusters that nest the
    groups or None, robust: the sandwich over groups. Returns {b, V, ll, n (units kept), groups (groups kept),
    dropped (units in groups all 0 or all 1), iter}. ValueError for an outcome not 0/1, no group with both values,
    a variable constant within every group (its coefficient is not identified: the groups absorb it), clusters that
    do not nest the groups, or no finite maximum (separation)."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    if not np.isin(y, (0.0, 1.0)).all():
        raise ValueError("a conditional logit is of an outcome that is 0 or 1 in every unit")
    _, gi = np.unique(np.asarray(groups), return_inverse=True)
    ones, size = np.bincount(gi, weights=y), np.bincount(gi)
    keep = (ones[gi] > 0) & (ones[gi] < size[gi])     # a group all 0 or all 1: its conditional likelihood is 1
    if not keep.any():
        raise ValueError("no group has both a 0 and a 1, so the conditional logit has nothing to fit")
    X, y, gi = X[keep], y[keep], gi[keep]
    _, gi = np.unique(gi, return_inverse=True)
    G = int(gi.max()) + 1
    k = X.shape[1]
    means = np.zeros((G, k))
    np.add.at(means, gi, X)
    Xd = X - (means / np.bincount(gi)[:, None])[gi]    # within groups: what the conditional logit identifies
    if np.linalg.matrix_rank(Xd) < k:
        raise ValueError("a variable is constant within every group, or the variables are collinear within groups: "
                         "the groups absorb it")
    from anora.stats.logit import separated
    if separated(np.column_stack([X, (gi[:, None] == np.arange(G)).astype(float)]), y):
        # within the groups kept, the same as the logit with a dummy per group: x d >= x' d for every 1 and 0 of a group
        raise ValueError(SEPARATED)
    if cl is not None:
        cl = np.asarray(cl)[keep]
        first = {}
        for g_, c_ in zip(gi.tolist(), cl.tolist(), strict=True):
            if first.setdefault(g_, c_) != c_:
                raise ValueError("the clusters must nest the groups (every unit of a group in one cluster)")
        cl = np.array([first[g_] for g_ in range(G)])
    members = [np.flatnonzero(gi == g_) for g_ in range(G)]
    s_of = [int(y[m].sum()) for m in members]
    sx = np.stack([X[m][y[m] == 1].sum(axis=0) for m in members])   # each group's sum of x over its 1s

    def parts(b, second=True):
        """(log L, each group's score (G x k), Hessian or None)."""
        eta = X @ b
        ll, S, H = 0.0, np.empty((G, k)), np.zeros((k, k))
        for g_, (m, s) in enumerate(zip(members, s_of, strict=True)):
            lf, d1, d2 = _group(X[m], eta[m], s)
            ll += float(sx[g_] @ b) - lf
            S[g_] = sx[g_] - d1
            if second:
                H -= d2 - np.outer(d1, d1)
        return ll, S, H if second else None

    b = np.zeros(k)
    ll, S, H = parts(b)
    for it in range(1, MAX_ITER + 1):
        try:
            step = np.linalg.solve(-H, S.sum(axis=0))
        except np.linalg.LinAlgError:
            raise ValueError(SEPARATED) from None
        t = 1.0
        while parts(b + t * step, second=False)[0] < ll - 1e-12 * abs(ll) and t > 1e-8:
            t /= 2
        b = b + t * step
        old, (ll, S, H) = ll, parts(b)
        if abs(ll - old) <= 1e-13 * (abs(ll) + 1) and np.abs(t * step).max() < 1e-10 * (1 + np.abs(b).max()):
            break
    else:
        raise ValueError("the conditional logit did not converge (a variable may separate the outcome within groups)")
    try:
        V = score_sandwich(H, S, cl, robust)
    except ValueError:
        raise ValueError(SEPARATED) from None
    return {"b": b.tolist(), "V": V.tolist(), "ll": ll, "n": int(keep.sum()), "groups": G,
            "dropped": int((~keep).sum()), "iter": it}
