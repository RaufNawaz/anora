"""Geographically weighted regression (Fotheringham, Brunsdon and Charlton 2002), as PySAL's mgwr fits it: at each
unit an OLS fit weighting the others by an adaptive bisquare kernel, (1 - (d / b)²)² inside b, the distance to the
unit's bw-th nearest centroid (itself counted, great-circle km), and 0 beyond; bw chosen by golden-section search on
AICc over whole numbers of neighbours. Local standard errors with sigma² = RSS / (n - tr S). The local coefficients
describe how the fit varies over the map in this sample; their t-values are many and not adjusted.
"""
from __future__ import annotations

import math

import numpy as np

MAX_N = 2000                       # n x n distances and n local fits per bandwidth tried: about 8 s at the limit
DELTA = 0.38197                    # 1 - (sqrt(5) - 1) / 2


def distances(lon, lat) -> np.ndarray:
    """n x n great-circle distances in km (haversine, R = 6371), as mgwr's spherical local_cdist."""
    lo, la = np.radians(np.asarray(lon, float)), np.radians(np.asarray(lat, float))
    a = (np.sin((la[:, None] - la[None, :]) / 2) ** 2
         + np.cos(la[:, None]) * np.cos(la[None, :]) * np.sin((lo[:, None] - lo[None, :]) / 2) ** 2)
    return 2 * 6371.0 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def _fit(y, X, D, bw: int, full: bool):
    """GWR with an adaptive bisquare kernel over the bw nearest units: each unit's coefficients, its influence
    (the hat matrix's diagonal), the residuals and, with full, each unit's diagonal of C C'."""
    n, k = X.shape
    b_i = np.partition(D, bw - 1, axis=1)[:, bw - 1] * 1.0000001
    beta = np.empty((n, k))
    influ = np.empty(n)
    cct = np.empty((n, k)) if full else None
    for i in range(n):
        j = np.nonzero(D[i] < b_i[i])[0]                        # the kernel is 0 beyond b_i: only these count
        z = D[i, j] / b_i[i]
        XtW = X[j].T * (1 - z * z) ** 2
        C = np.linalg.solve(XtW @ X[j], XtW)                    # k x |j|
        beta[i] = C @ y[j]
        influ[i] = X[i] @ C[:, np.searchsorted(j, i)]
        if full:
            cct[i] = (C * C).sum(axis=1)
    resid = y - (X * beta).sum(axis=1)
    return beta, influ, resid, cct


def _aicc(resid, influ) -> float:
    """The AICc of a GWR fit from its residuals and influence; infinite when n - tr(S) - 2 is not positive."""
    n = len(resid)
    tr = float(influ.sum())
    rss = float(resid @ resid)
    llf = -n / 2 * (1 + math.log(2 * math.pi) + math.log(rss / n))
    return -2 * llf + 2 * n * (tr + 1) / (n - tr - 2) if n - tr - 2 > 0 else math.inf


def gwr(y, X, lon, lat, bw: int | None = None) -> dict:
    """y: n; X: n x k, the intercept first; lon, lat: the units' centroids. bw: neighbours, or None to search.
    Returns {bw, aicc, tr_s, r2, sigma2, beta: n x k, se: n x k, searched: [[bw, aicc]]}. ValueError for too few or
    too many units, or a local fit that cannot be solved (a variable constant among a unit's neighbours)."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n, k = X.shape
    if n > MAX_N:
        raise ValueError(f"{n:,} units: a geographically weighted regression here is limited to {MAX_N:,}")
    lo = 40 + 2 * k                                   # mgwr's lower end for an adaptive bandwidth
    if n < lo + 10:
        raise ValueError(f"{n} units: a geographically weighted regression needs at least {lo + 10} here")
    if not (np.isfinite(lon).all() and np.isfinite(lat).all()):
        raise ValueError("a unit has no centroid (empty geometry), so distances to it are undefined")
    D = distances(lon, lat)
    searched: dict[int, float] = {}

    def score(b):
        """The AICc at bandwidth b, each computed once; infinite when a local fit is singular."""
        b = int(b)
        if b not in searched:
            try:
                _, influ, resid, _ = _fit(y, X, D, b, False)
                searched[b] = _aicc(resid, influ)
            except np.linalg.LinAlgError:
                searched[b] = math.inf
        return searched[b]

    if bw is None:                                     # mgwr's golden_section with int_score
        a, c = float(lo), float(n)
        b_, d_ = a + DELTA * abs(c - a), c - DELTA * abs(c - a)
        diff, it, opt = 1e9, 0, None
        while abs(diff) > 1e-5 and it < 200:
            it += 1
            b_, d_ = float(np.round(b_)), float(np.round(d_))
            sb, sd = score(b_), score(d_)
            if sb <= sd:
                opt, c, d_ = b_, d_, b_
                b_ = a + DELTA * abs(c - a)
            else:
                opt, a, b_ = d_, b_, d_
                d_ = c - DELTA * abs(c - a)
            diff = sb - sd
        bw = int(opt)
    if not 2 <= bw <= n:
        raise ValueError(f"bw: a number of neighbours from 2 to {n}")
    try:
        beta, influ, resid, cct = _fit(y, X, D, bw, True)
    except np.linalg.LinAlgError:
        raise ValueError("a local fit cannot be solved: a variable does not vary among some unit's neighbours") from None
    tr = float(influ.sum())
    rss = float(resid @ resid)
    yc = y - y.mean()
    sigma2 = rss / (n - tr)
    return {"bw": bw, "aicc": _aicc(resid, influ), "tr_s": tr, "r2": 1 - rss / float(yc @ yc), "sigma2": sigma2,
            "beta": beta.tolist(), "se": np.sqrt(cct * sigma2).tolist(),
            "searched": sorted([b, s] for b, s in searched.items())}
