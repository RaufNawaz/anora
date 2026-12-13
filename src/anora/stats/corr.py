"""Ranks and correlations with permutation p-values.

A literal port of the Shrines viewer (tests/parity/pakistan/source/viewer_index.html): `ranks`,
`pctRanks`, `spearman`, `rankOf` (lines 1397-1457) and `corrPerm` (lines 3541-3594).
"""
from __future__ import annotations

import math

import numpy as np

from anora.stats.rng import mulberry32, shuffle


def _ok(v) -> bool:
    """The viewer's ok(v): not null and not NaN (0 is a value), nor infinite (the viewer lets ±Infinity through,
    as anora.stats.design._ok no longer does)."""
    return v is not None and not (isinstance(v, float) and not math.isfinite(v))


def ranks(a) -> list[float]:
    """Mid-ranks from 1, ties sharing the average of their positions (the viewer's ranks)."""
    a = list(a)
    order = sorted(range(len(a)), key=lambda i: a[i])  # stable, as JavaScript's sort
    r = [0.0] * len(a)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and a[order[j + 1]] == a[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def pct_ranks(vals) -> list[float | None]:
    """Percentile rank in [0, 1] (mid-rank for ties) among the units with a value; None elsewhere."""
    vals = list(vals)
    idx = [i for i, v in enumerate(vals) if _ok(v)]
    r = ranks([vals[i] for i in idx])
    n = len(idx)
    out: list[float | None] = [None] * len(vals)
    for j, i in enumerate(idx):
        out[i] = (r[j] - 1) / (n - 1) if n > 1 else 0.5
    return out


def spearman(x, y) -> float:
    """Spearman's rho: Pearson's r of the mid-ranks."""
    rx, ry = ranks(x), ranks(y)
    n = len(x)
    mx = (n + 1) / 2  # mid-ranks 1..n always average (n + 1) / 2, ties or not
    s = a = c = 0.0
    for i in range(n):
        s += (rx[i] - mx) * (ry[i] - mx)
        a += (rx[i] - mx) ** 2
        c += (ry[i] - mx) ** 2
    return s / math.sqrt(a * c)


def _js_round(x: float) -> int:
    """Math.round: the nearest integer, halves towards +infinity."""
    r = math.floor(x)
    return r + 1 if x - r >= 0.5 else r


def rank_of(vals, i: int) -> dict | None:
    """Rank among the units with a value (1 = highest) and the mid-rank percentile."""
    v = vals[i]
    if not _ok(v):
        return None
    n = above = below = 0
    for x in vals:
        if _ok(x):
            n += 1
            if x > v:
                above += 1
            elif x < v:
                below += 1
    # pct: the share strictly below plus half the ties (v itself included), in percent.
    return {"rank": above + 1, "n": n, "pct": _js_round((100 * (below + (n - above - below) / 2)) / n)}


def _prep(a: list[float]) -> tuple[list[float], float]:
    """Centred values and the root of their sum of squares, summed in the viewer's order."""
    n = len(a)
    m = 0.0
    for t in a:
        m += t
    m /= n
    c = [t - m for t in a]
    s = 0.0
    for t in c:
        s += t * t
    return c, math.sqrt(s)


def _dot_perm(a: list[float], b: list[float], p: list[int]) -> float:
    """sum_i a[i] b[p[i]], left to right as the viewer sums it."""
    s = 0.0
    for i in range(len(a)):
        s += a[i] * b[p[i]]
    return s


# Bound on the difference between numpy's dot product and the viewer's left-to-right sum, on the
# scale of a correlation: |error| <= n * eps * sum|a_i b_i| / (|a| |b|) <= n * eps (Cauchy-Schwarz),
# about 3e-12 at 15,000 units. Closer to the threshold than this, the sum is redone in order.
_MARGIN = 1e-10


def corr_perm(y, xs, R: int, seed: int) -> list[dict]:
    """Pearson and Spearman between the outcome and each regressor, with two-sided permutation
    p-values (1 + #{|r*| >= |r|}) / (1 + R), the same R shuffles of the outcome for every test."""
    y = [float(t) for t in y]
    n = len(y)
    Yc, Ys = _prep(y)
    YRc, YRs = _prep(ranks(y))
    out = []
    for x in xs:
        x = [float(t) for t in x]
        Pc, Ps = _prep(x)
        PRc, PRs = _prep(ranks(x))
        out.append({
            "Pc": Pc, "Ps": Ps, "PRc": PRc, "PRs": PRs,
            "r": _dot_perm(Pc, Yc, range(n)) / (Ps * Ys),
            "rho": _dot_perm(PRc, YRc, range(n)) / (PRs * YRs),
            "cr": 0, "cs": 0,
        })
    if out:
        PcM = np.array([o["Pc"] for o in out], dtype=np.float64)
        PRcM = np.array([o["PRc"] for o in out], dtype=np.float64)
    Yc_a = np.array(Yc, dtype=np.float64)
    YRc_a = np.array(YRc, dtype=np.float64)
    rnd = mulberry32(seed)
    p = list(range(n))
    for _ in range(R):
        shuffle(p, rnd)
        if not out:
            continue
        pa = np.array(p, dtype=np.intp)
        # Every regressor's permuted dot product at once (fast, but not in the viewer's order; see _MARGIN).
        A = PcM @ Yc_a[pa]
        B = PRcM @ YRc_a[pa]
        for j, o in enumerate(out):
            for stat, key, cnt, c, s, Yv, YS in (
                (A[j], "r", "cr", o["Pc"], o["Ps"], Yc, Ys),
                (B[j], "rho", "cs", o["PRc"], o["PRs"], YRc, YRs),
            ):
                thr = abs(o[key]) - 1e-12  # the viewer's tolerance: a rounding-level tie counts as a hit
                v = abs(float(stat) / (s * YS))
                if abs(v - thr) <= _MARGIN:
                    v = abs(_dot_perm(c, Yv, p) / (s * YS))
                if v >= thr:
                    o[cnt] += 1
    return [
        {"r": o["r"], "pr": (o["cr"] + 1) / (R + 1), "rho": o["rho"], "ps": (o["cs"] + 1) / (R + 1)}
        for o in out
    ]
