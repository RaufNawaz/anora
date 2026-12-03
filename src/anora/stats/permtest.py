"""Freedman and Lane's (1983) permutation test of one OLS coefficient, as R's permuco (lmperm, method =
"freedman_lane") and Stata's permute after regress compute it: fit the model without column j, permute its
residuals, add them back to its fitted values, refit the full model and take x_j's t; the two-sided p is
(1 + #{|t*| >= |t|}) / (B + 1), the observed order counted once. The t uses the test's own standard errors
(classical, HC1, or clustered with Stata's factor), so it is studentised as the test is.

It drops the assumption of normal errors, not that of exchangeable units: under spatial dependence or clusters the
permuted residuals are not alike and the p can be too small. With blocks (a province or district per unit) the
residuals are shuffled only within each block (a restricted permutation, as permute's strata()), which keeps
what differs between regions in place.
"""
from __future__ import annotations

import numpy as np

from anora.stats.mle import full_rank

PERM_B = 9999
MAX_WORK = 200_000_000                                 # n * B: about a minute at the most
_BATCH = 512
_CELLS = 4_000_000                                     # a batch's m x n arrays stay about 32 MB each


def freedman_lane(X, y, j: int, B: int = PERM_B, seed: int = 1, vc: str = "classical", cl=None, blocks=None) -> dict:
    """X: n x k (the intercept included), y: n, j: the coefficient's column, vc: "classical", "hc1" or "cluster"
    (cl: each unit's cluster label), blocks: each unit's block (shuffled within) or None (shuffled across all).
    Returns {t, p, B, seed}. ValueError for an unsolvable fit, bad B, or blocks of one unit each."""
    X = np.asarray(X, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n, k = X.shape
    if isinstance(B, bool) or not isinstance(B, (int, np.integer)) or not 99 <= B <= 99999:
        raise ValueError("B: a whole number from 99 to 99999")
    if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)) or seed < 0:
        raise ValueError("seed: a whole number, 0 or more")
    if n * B > MAX_WORK:
        raise ValueError(f"{n:,} units times {B:,} permutations is past {MAX_WORK:,}: choose fewer permutations")
    if not full_rank(X):   # judged on unit-length columns, as OLS's
        raise ValueError("the columns are collinear, so the coefficient is not identified")
    if n - k < 1:
        raise ValueError("no residual degrees of freedom")
    A = np.linalg.solve(X.T @ X, X.T)                 # k x n: b = A y
    a = A[j]
    Z = np.delete(X, j, axis=1)
    fit_r = Z @ np.linalg.lstsq(Z, y, rcond=None)[0]           # the model without column j
    e_r = y - fit_r
    if vc == "cluster":
        _, g = np.unique(np.asarray(cl), return_inverse=True)
        G = int(g.max()) + 1
        if G < 2:
            raise ValueError("one cluster: the clustered standard error is undefined")
        order = np.argsort(g, kind="stable")             # the units grouped by cluster; starts: each cluster's first
        starts = np.flatnonzero(np.r_[True, np.diff(g[order]) != 0])
        factor = G / (G - 1) * (n - 1) / (n - k)
    elif vc not in ("classical", "hc1"):
        raise ValueError(f"no covariance {vc!r}")
    XtXi_jj = float(np.linalg.inv(X.T @ X)[j, j])

    def t_of(Y):                                       # Y: m x n outcomes -> m t-statistics of column j
        """Each row of Y's t-statistic of column j, with the test's kind of standard error."""
        b = Y @ A.T
        E = Y - b @ X.T
        if vc == "classical":
            se = np.sqrt((E * E).sum(axis=1) / (n - k) * XtXi_jj)
        elif vc == "hc1":
            se = np.sqrt(((E * a) ** 2).sum(axis=1) * n / (n - k))
        else:
            se = np.sqrt((np.add.reduceat((E * a)[:, order], starts, axis=1) ** 2).sum(axis=1) * factor)
        with np.errstate(divide="ignore", invalid="ignore"):
            return b[:, j] / se

    t0 = float(t_of(y[None, :])[0])
    if not np.isfinite(t0):
        raise ValueError("the fit is exact, so the t-statistic is undefined")
    if blocks is not None:
        _, bl = np.unique(np.asarray(blocks), return_inverse=True)
        if np.bincount(bl).max() < 2:
            raise ValueError("every block holds one unit: there is nothing to shuffle within")
        base = np.argsort(bl, kind="stable")              # the units grouped by block, in order
    rng = np.random.default_rng(seed)
    hits = 0
    left = B
    while left:
        m = min(left, _BATCH, max(1, _CELLS // n))     # the draws are the same however they are batched
        R = rng.random((m, n))
        if blocks is None:
            P = np.argsort(R, axis=1)
        else:                                             # each block's places refilled by its own units, shuffled
            P = np.empty((m, n), dtype=np.int64)
            P[:, base] = np.lexsort((R, np.broadcast_to(bl, (m, n))), axis=1)
        hits += int((np.abs(t_of(fit_r + e_r[P])) >= abs(t0) * (1 - 1e-12)).sum())
        left -= m
    return {"t": t0, "p": (1 + hits) / (B + 1), "B": B, "seed": seed}
