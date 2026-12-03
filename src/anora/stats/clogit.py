"""The conditional (fixed-effects) logit, as Stata's clogit y x, group(g) and xtlogit, fe (R's survival::clogit):
each group's likelihood conditioned on its number of 1s, so the groups' intercepts drop out instead of being
estimated (Chamberlain 1980). A logit with one dummy per group estimates those intercepts too, which biases its
coefficients when groups are small (the incidental-parameter problem; with 2 units per group the slopes double);
the conditional logit does not. A group whose outcome is all 0 or all 1 carries no information and is left out.

P(the group's 1s are where they are | s of them) = exp(sum_{y=1} x'b) / sum over every set S of s units of
exp(sum_S x'b). The denominator, its gradient and Hessian by the recursion over units of Gail, Lubin and Rubinstein
(1981) in logs, so large groups neither over- nor underflow (one shared rescaling lost the largest sets of a group of
1000 below 1e-308), over groups of one size at once, counting the 0s where they are fewer. Newton-Raphson on the
analytic Hessian (log L is concave); the covariance the inverse information, or the sandwich over groups (Stata's
clogit, vce(robust): the groups are the units, times G / (G - 1)) or over clusters that nest the groups.
"""
from __future__ import annotations

import numpy as np

from anora.stats.mle import full_rank, score_sandwich

MAX_ITER = 100
SEPARATED = ("a variable separates the outcome within groups (it predicts which units are 1 in some groups), so the "
             "conditional logit has no finite maximum")


def _groups(X, eta, s):
    """(log denominator, its gradient, its Hessian) for B groups of one size n at once: X (B x n x K), eta = X b
    (B x n), s (B) ones. L[m]: the log of the sum, over sets of m of the units so far, of exp(sum eta); G[m] and H[m]:
    the means of sum x and of (sum x)(sum x)' over those sets weighted by exp(sum eta) (convex combinations, so they
    stay bounded), each updated by the new unit's weight w in the new sum. Where the 1s outnumber the 0s the 0s are
    counted instead (sum over sets of s of exp(eta_S) = exp(sum eta) times the sum over sets of n - s of exp(-eta_T)),
    so the arrays are at most n / 2 + 1 long."""
    B, n, K = X.shape
    flip = s > n - s
    sgn = np.where(flip, -1.0, 1.0)
    X, eta, s = X * sgn[:, None, None], eta * sgn[:, None], np.where(flip, n - s, s)
    S = int(s.max())
    L = np.full((B, S + 1), -np.inf)
    L[:, 0] = 0.0
    G = np.zeros((B, S + 1, K))
    H = np.zeros((B, S + 1, K, K))
    for i in range(n):
        x = X[:, i]
        add = L[:, :-1] + eta[:, i:i + 1]              # the sets of m - 1 so far, with unit i
        new = np.logaddexp(L[:, 1:], add)
        with np.errstate(invalid="ignore"):
            w = np.where(np.isneginf(new), 0.0, np.exp(add - new))
        xg = x[:, None, :, None] * G[:, :-1, None, :]
        Hp = H[:, :-1] + x[:, None, :, None] * x[:, None, None, :] + xg + xg.transpose(0, 1, 3, 2)
        G[:, 1:] += w[..., None] * (x[:, None, :] + G[:, :-1] - G[:, 1:])
        H[:, 1:] += w[..., None, None] * (Hp - H[:, 1:])
        L[:, 1:] = new
    r = np.arange(B)
    lf, g, h = L[r, s], G[r, s], H[r, s]
    V = h - g[:, :, None] * g[:, None, :]              # the variance of sum x over the sets: the flip's sign cancels
    g = np.where(flip[:, None], g - X.sum(axis=1), g)  # undo the flip: + sum x, + sum eta (X, eta are negated there)
    lf = np.where(flip, lf - eta.sum(axis=1), lf)
    return lf, g, V


def _separated(Xd, y, gi, G) -> bool:
    """logit.separated on [X, a dummy per group] (the conditional logit has no finite maximum exactly where that logit
    has none), with X replaced by an orthonormal basis of its within-group part (the same span beside the dummies)
    and the dummies sparse: the dense n x (k + G) matrix and its SVD took 39 s at 2000 groups of 10."""
    from scipy import sparse
    from scipy.optimize import linprog

    from anora.stats.logit import LP_SECONDS
    n = len(y)
    U, sv, _ = np.linalg.svd(Xd, full_matrices=False)
    Q = U[:, sv > 1e-10 * sv[0]] * np.sqrt(n)
    D = sparse.csr_matrix((np.ones(n), (np.arange(n), gi)), shape=(n, G))
    A = -sparse.diags(np.where(y > 0.5, 1.0, -1.0)) @ sparse.hstack([sparse.csr_matrix(Q), D]).tocsr()
    r = linprog(np.asarray(A.sum(axis=0)).ravel(), A_ub=A, b_ub=np.zeros(n), bounds=[(-1, 1)] * A.shape[1],
                method="highs", options={"time_limit": LP_SECONDS})
    return r.status == 0 and -r.fun > 1e-7 * n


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
    sizes = np.bincount(gi)
    Xd = X - (means / sizes[:, None])[gi]              # within groups: what the conditional logit identifies
    if not full_rank(Xd):
        raise ValueError("a variable is constant within every group, or the variables are collinear within groups: "
                         "the groups absorb it")
    if _separated(Xd, y, gi, G):
        raise ValueError(SEPARATED)
    if cl is not None:
        cl = np.asarray(cl)[keep]
        first = cl[np.unique(gi, return_index=True)[1]]   # each group's cluster: its first unit's
        if (first[gi] != cl).any():
            raise ValueError("the clusters must nest the groups (every unit of a group in one cluster)")
        cl = first                                     # the sandwich is over groups: one cluster label each
    s_of = np.bincount(gi, weights=y).astype(int)
    sx = np.zeros((G, k))
    np.add.at(sx, gi[y == 1], X[y == 1])                # each group's sum of x over its 1s
    order, starts = np.argsort(gi, kind="stable"), np.r_[0, np.cumsum(sizes)[:-1]]
    by_size = [(gs, order[starts[gs][:, None] + np.arange(m)])            # the groups of size m, their units' rows
               for m in np.unique(sizes) for gs in [np.flatnonzero(sizes == m)]]

    def parts(b, second=True):
        """(log L, each group's score (G x k), Hessian or None)."""
        eta = X @ b
        ll, S, H = 0.0, np.empty((G, k)), np.zeros((k, k))
        for gs, rows in by_size:
            lf, d1, var = _groups(X[rows], eta[rows], s_of[gs])
            ll += float((sx[gs] @ b).sum() - lf.sum())
            S[gs] = sx[gs] - d1
            if second:
                H -= var.sum(axis=0)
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
