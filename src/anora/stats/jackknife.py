"""Jackknife standard errors for OLS, as MacKinnon, Nielsen and Webb (2023) recommend for few or unequal clusters:
CV3, (G - 1) / G sum_g (b_-g - b)(b_-g - b)', b_-g refitted without cluster g (Stata's summclust, R's
sandwich::vcovJK with center "estimate"); without clusters HC3, (X'X)^-1 sum x_i x_i' e_i^2 / (1 - h_i)^2 (X'X)^-1
(Stata's vce(hc3), sandwich::vcovHC type "HC3"). A refit that leaves a fixed-effect dummy all 0 is solved by least
squares with the dummy's column free: the other coefficients are the same whichever solution is taken. A unit with
leverage 1 (alone in its fixed-effect group) adds nothing to HC3: leaving it out moves no other coefficient.
jackknife_poisson is CV3 for a Poisson fit (sandwich::vcovJK of a glm): each refit by anora.stats.models'
fit_poisson on the columns that stay independent (a dummy left all 0, or the base group's absence, drops one).
"""
from __future__ import annotations

import numpy as np

from anora.stats.mle import lstsq

MAX_WORK = 4e10                                        # G n k^2 flops of refits at most


def _independent(X) -> list[int]:
    """The columns, in order, that each add to the rank of those before them (terms first, so dummies drop)."""
    keep: list[int] = []
    Q = np.empty((X.shape[0], 0))
    for j in range(X.shape[1]):
        x = X[:, j]
        nx = float(np.linalg.norm(x))
        if nx == 0:
            continue
        r = x - Q @ (Q.T @ x)
        r -= Q @ (Q.T @ r)                             # twice, for orthogonality in floating point
        nr = float(np.linalg.norm(r))
        if nr > 1e-9 * nx:
            keep.append(j)
            Q = np.column_stack([Q, r / nr])
    return keep


def jackknife_poisson(X, y, off=None, cl=None, b=None) -> dict:
    """CV3 of a Poisson fit: X n x k (full rank), y counts, off offset or None, cl cluster labels (required), b the
    full fit's coefficients. Returns as jackknife. ValueError for fewer than two clusters, too much refitting, or
    a refit that fails."""
    from anora.stats.models import fit_poisson
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    if cl is None:
        raise ValueError("the jackknife of a Poisson test is over its clusters, and this test is not clustered")
    labels, gi = np.unique(np.asarray(cl), return_inverse=True)
    G = len(labels)
    if G < 2:
        raise ValueError("one cluster: a jackknife over clusters needs at least two")
    if float(G) * n * k * k * 25 > MAX_WORK:             # about 25 IRLS steps a refit
        raise ValueError(f"{G:,} clusters of {n:,} units and {k:,} columns: too many refits for the jackknife here")
    o = None if off is None else np.asarray(off, dtype=np.float64)
    if b is None:
        F = fit_poisson(list(X.T), y, o, n)
        if "error" in F:
            raise ValueError(f"the Poisson fit failed ({F['error']})")
        b = F["beta"]
    b = np.asarray(b, dtype=np.float64)
    bm = np.full((G, k), np.nan)
    for g in range(G):
        rows = gi != g
        Xg = X[rows]
        cols = _independent(Xg)
        F = fit_poisson(list(Xg[:, cols].T), y[rows], None if o is None else o[rows], int(rows.sum()))
        if "error" in F:
            raise ValueError(f"without cluster {labels[g]} the Poisson fit fails ({F['error']})")
        bm[g, cols] = F["beta"]
    D = np.where(np.isnan(bm), 0.0, bm - b)            # a dropped dummy: no value, and none reported
    return {"V": D.T @ D * (G - 1) / G, "df": G - 1, "G": G, "b": b, "b_minus": bm, "labels": labels}


def jackknife(X, y, cl=None) -> dict:
    """X: n x k (full rank), y: n, cl: cluster labels or None. Returns {V (k x k), df (G - 1 or n - k), G (or None),
    b, b_minus (G x k, b refitted without each cluster; None without clusters), labels (each row's cluster)}.
    ValueError for fewer than two clusters or more refitting than MAX_WORK."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    Q, R = np.linalg.qr(X)
    b = np.linalg.solve(R, Q.T @ y)
    if cl is None:
        e = y - X @ b
        h = np.einsum("ij,ij->i", Q, Q)
        w = np.where(h < 1 - 1e-10, e / np.where(h < 1 - 1e-10, 1 - h, 1.0), 0.0)
        Ri = np.linalg.inv(R)                          # (X'X)^-1 X' = Ri Q'
        S = (Q * w[:, None]) @ Ri.T                    # each unit's (X'X)^-1 x_i e_i / (1 - h_i), as rows
        return {"V": S.T @ S, "df": n - k, "G": None, "b": b, "b_minus": None, "labels": None}
    labels, gi = np.unique(np.asarray(cl), return_inverse=True)
    G = len(labels)
    if G < 2:
        raise ValueError("one cluster: a jackknife over clusters needs at least two")
    if float(G) * n * k * k > MAX_WORK:
        raise ValueError(f"{G:,} clusters of {n:,} units and {k:,} columns: too many refits for the jackknife here")
    bm = np.empty((G, k))
    for g in range(G):
        keep = gi != g
        bm[g] = lstsq(X[keep], y[keep])
    D = bm - b
    return {"V": D.T @ D * (G - 1) / G, "df": G - 1, "G": G, "b": b, "b_minus": bm, "labels": labels}
