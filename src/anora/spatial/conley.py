"""Conley (1999) spatial HAC covariance, a port of viewer_index.html lines 3682-3759.

B (sum_i sum_j K(d_ij) g_i g_j') B, g_i = u_i x_i, with the Bartlett kernel K = 1 - d/c inside the
cutoff c and 0 beyond. Distances in km between centroids on a local tangent plane (east-west
scaled by the cosine of the pair's mean latitude). fac is the robust standard errors' small-sample
factor. Every cutoff is computed in one pass over the pairs within the largest, found through the
same grid index as the viewer's. A covariance with a non-positive variance is returned as None.

The viewer loops over i and then over every j in the 3 x 3 grid cells around i. Here the units of
one grid cell are taken together and the kernel sums are matrix products; the pairs, distances and
weights are the viewer's, only the order of the additions differs (inside 1e-9 for the estimates).
"""
from __future__ import annotations

import math

import numpy as np

KM = (6371.0088 * math.pi) / 180  # km per degree of arc on the IUGG mean Earth radius

_BLOCK = 2_000_000  # pairs per block of the distance matrix


def mm(A: list, B: list) -> list[list[float]]:
    """Matrix product in the viewer's order (line 3287): each entry summed left to right."""
    Bc = [[row[j] for row in B] for j in range(len(B[0]))]
    out = []
    for r in A:
        row = []
        for col in Bc:
            s = 0.0
            for x, y in zip(r, col):
                s += x * y
            row.append(s)
        out.append(row)
    return out


def conley(B, X, u, C, n: int, cuts, fac: float, km: float = KM) -> list:
    """One covariance matrix (list of lists) per cutoff in km, or None where a variance is not > 0.

    B: the k x k bread ((X'X)^-1 or the Poisson information inverse). X: list of k columns, one
    value per unit. u: the score per unit (residual for OLS, y - mu for Poisson). C: [lon, lat] per
    unit. n: the number of units.
    """
    k = len(X)
    nc = len(cuts)
    cmax = max(cuts)
    uu = np.asarray(u, dtype=np.float64)[:n]
    G = np.empty((n, k), dtype=np.float64)  # row i is the score g_i = u_i x_i
    for q in range(k):
        G[:, q] = np.asarray(X[q], dtype=np.float64)[:n] * uu
    M = [np.zeros((k, k), dtype=np.float64) for _ in cuts]
    # A bucket is 1.1 * cmax * cos(lat) / cl km wide east-west, so the 3x3 neighbourhood finds every
    # pair within cmax only where cos(lat) >= cl / 1.1. The viewer's cos(30°) holds that to about
    # 38°; beyond, cl is the cosine of the sample's largest |lat| (Pakistan's buckets are unchanged).
    cl = math.cos(math.pi / 6)
    worst = max((abs(C[i][1]) for i in range(n)), default=0.0)
    if math.cos(math.radians(worst)) < cl / 1.1:
        cl = max(math.cos(math.radians(min(worst, 89.9))), 1e-9)
    cell = (1.1 * cmax) / km  # cell side in degrees; the 1.1 is slack over the largest cutoff
    lon = np.array([C[i][0] for i in range(n)], dtype=np.float64)
    lat = np.array([C[i][1] for i in range(n)], dtype=np.float64)
    gx = [math.floor((C[i][0] * cl) / cell) for i in range(n)]
    gy = [math.floor(C[i][1] / cell) for i in range(n)]
    grid: dict[tuple[int, int], list[int]] = {}  # (gx, gy) -> units in that cell, in index order
    for i in range(n):
        grid.setdefault((gx[i], gy[i]), []).append(i)
    rad = math.pi / 360  # (lat_i + lat_j) * pi/360 is the pair's mean latitude in radians
    # A unit's own g_i enters M only where it is non-zero (the viewer's `if (!ga) continue`).
    live = (G != 0) & ~np.isnan(G)
    for (cx, cy), members in grid.items():
        J = []
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                lst = grid.get((cx + a, cy + b))
                if lst:
                    J.extend(lst)
        J = np.asarray(J, dtype=np.int64)
        xj, yj, Gj = lon[J], lat[J], G[J]
        step = max(1, _BLOCK // len(J))  # rows of I per block, so a block's matrices stay near _BLOCK
        for s0 in range(0, len(members), step):
            I = np.asarray(members[s0 : s0 + step], dtype=np.int64)
            xi = lon[I][:, None]
            yi = lat[I][:, None]
            dy = (yi - yj) * km
            dx = (xi - xj) * km * np.cos((yi + yj) * rad)
            d = np.sqrt(dx * dx + dy * dy)
            Gi = G[I]
            Li = live[I]
            for c in range(nc):
                # d >= cmax and d >= cuts[c] are skipped; cuts[c] <= cmax, so one test covers both.
                W = np.where(~(d >= cuts[c]), 1 - d / cuts[c], 0.0)
                S = W @ Gj  # S[i] = sum_j K(d_ij) g_j, the pair i = j included at weight 1
                for a in range(k):
                    m = Li[:, a]
                    if m.any():
                        M[c][a] += Gi[m, a] @ S[m]
    out = []
    for Mc in M:
        Ml = Mc.tolist()
        # M is symmetric in exact arithmetic; averaging removes the rounding asymmetry of the block sums.
        for a in range(k):
            for b in range(a + 1, k):
                Ml[a][b] = Ml[b][a] = (Ml[a][b] + Ml[b][a]) / 2
        V = [[x * fac for x in r] for r in mm(mm(B, Ml), B)]
        out.append(V if all(r[j] > 0 for j, r in enumerate(V)) else None)
    return out
