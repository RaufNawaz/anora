"""Exploration before a test ("A day in 2029", item 5, docs/VISION.md): one variable's distribution at a unit, or
two variables against each other, read from the project's Context as a test would read them; with y also Lee's L
(anora.spatial.lisa.lee_l under contiguity): how the two vary together once each is averaged over a unit's neighbours.

explore(ctx, unit, x, tf_x, y=None, tf_y="none") returns, for each variable: n, missing (no value, or a value its
transform cannot take, e.g. log1p of a number below -1), mean, standard deviation, minimum, quartiles, maximum and
histogram bins (numpy's "auto" rule); with y, every unit's pair and Pearson's r and Spearman's rho. No p-value is
given: neighbouring units are not independent, and an exploration is not a test; a conjecture is tested with its
sign stated first. Outcome blinding (anora.server.plan_routes) withholds a planned outcome here as everywhere.

lisa(ctx, unit, x, tf, ...) maps one variable's local Moran's I (anora.spatial.lisa): each unit's quadrant (HH, LL,
HL, LH) and its permutation pseudo p-value, adjusted across the units. It describes where like values sit
together; it is not a test of a conjecture.
"""
from __future__ import annotations

import math

import numpy as np

from anora.spatial.lisa import (
    ADJUST,
    eb_rate,
    general_g,
    getis_ord,
    lee_l,
    local_geary,
    local_geary_mv,
    local_join_count,
    local_moran,
    local_moran_bv,
    losh,
    neighbor_match,
)
from anora.spatial.moran import neighbours
from anora.stats.context import Context
from anora.stats.corr import spearman
from anora.stats.design import tf_fn
from anora.stats.mle import resid
from anora.stats.run import TF

NOTE = ("Descriptive only: no p-value is given, because neighbouring units are not independent. To test an "
        "association, state its sign first and run it as a conjecture.")


MAX_DRAWS = 200_000_000          # permutations x units: about 10 s (20,000 units x 999 take about 1 s)
LISA_NOTE = ("Local Moran's I with pseudo p-values from conditional permutations, adjusted for testing every unit. "
             "It shows where similar values are near each other, not why; a cluster is not a finding until a "
             "conjecture, its sign stated first, is tested.")

GI_NOTE = ("Getis-Ord {}: each unit's sum {} against {}, as a z-score with a normal "
           "p-value, adjusted for testing every unit. A hot or cold spot shows where values run high or low together, "
           "not why; it is not a finding until a conjecture, its sign stated first, is tested.")


GEARY_NOTE = ("Local Geary c with pseudo p-values from conditional permutations, adjusted for testing every unit: "
              "small where a unit is like its neighbours. HH, LL and other positive mark like values together, "
              "negative marks a unit unlike its neighbours. It shows where, not why; a cluster is not a finding "
              "until a conjecture, its sign stated first, is tested.")


JC_NOTE = ("Local join count (Anselin and Li 2019): for each unit with a 1, how many of its neighbours also have a 1, "
           "with the exact chance of that many or more if the 1s were scattered at random, adjusted for testing every "
           "unit. A join cluster shows where the 1s sit together, not why; it is not a finding until a conjecture, its "
           "sign stated first, is tested.")


LOSH_NOTE = ("Local spatial heteroskedasticity (Ord and Getis 2012, esda's LOSH): around each unit, how far it and its "
             "neighbours spread from their own local mean, against the map's average spread (1). p from the chi-square "
             "approximation, adjusted for testing every unit; volatile marks a patch more uneven than the map. It shows "
             "where, not why.")


MATCH_NOTE = ("Local neighbour match (Anselin and Li 2020, GeoDa's Local Neighbor Match Test): how many of each unit's "
              "nearest neighbours on the map are also its nearest in the variables, standardised. p is the chance of "
              "that many or more if the nearest in the variables were any of the other units, adjusted for testing "
              "every unit. A match shows where neighbours are alike, not why.")


MV_GEARY_NOTE = ("Multivariate local Geary c (Anselin 2019, GeoDa's Multivariate Local Geary): each unit's squared "
                 "differences from its neighbours on both variables, standardised, averaged; pseudo p-values from "
                 "conditional permutations, adjusted for testing every unit. Like neighbours marks a unit close to its "
                 "neighbours on the two together, unlike one far from them. It shows where, not why.")


BV_NOTE = ("Bivariate local Moran's I: each unit's value of the first variable against its neighbours' mean of the "
           "second, both standardised, with pseudo p-values from conditional permutations, adjusted for testing every "
           "unit. It mixes how the two go together within a unit with how they spread over space, and shows where, "
           "not why; a cluster is not a finding until a conjecture, its sign stated first, is tested.")


class ExploreError(ValueError):
    """The unit, variable or transform asked for does not exist (the message says which)."""


def column(ctx: Context, unit: str, key: str, tf: str) -> list[float | None]:
    """The variable at the unit after its transform; None where there is no value or the transform cannot take it."""
    if unit not in ctx.units:
        raise ExploreError(f"no unit {unit!r}; the units are {', '.join(ctx.units)}")
    v = ctx.variables.get(key)
    if v is None:
        raise ExploreError(f"no variable {key!r}")
    if unit not in v.units:
        raise ExploreError(f"{v.label} has no values at the {ctx.unitn.get(unit, unit)}")
    if tf not in TF:
        raise ExploreError(f"no transform {tf!r}; the transforms are {', '.join(TF)}")
    t = ctx.tables[unit]
    f = tf_fn(tf)
    out: list[float | None] = []
    for i in range(len(t)):
        x = t.value(key, i)
        if x is None or (isinstance(x, float) and math.isnan(x)):
            out.append(None)
            continue
        x = float(x)
        if f is not None:
            with np.errstate(invalid="ignore", divide="ignore"):
                x = float(f(x))
        out.append(x if math.isfinite(x) else None)  # log of 0 or less, sqrt of a negative: no value
    # A "...z" transform standardises after the rest of it, over the units with a value (sd with n - 1).
    if tf.endswith("z"):
        ok = np.array([x for x in out if x is not None])
        m, s = (ok.mean(), ok.std(ddof=1)) if len(ok) > 1 else (0.0, 0.0)
        out = [None if x is None or s == 0 else (x - m) / s for x in out]
    return out


def summary(vals: list[float | None]) -> dict:
    """n, missing, mean, sd (n - 1), min, quartiles, max and histogram bins of the values that are not None."""
    a = np.array([x for x in vals if x is not None], dtype=float)
    s: dict = {"n": len(a), "missing": int(len(vals) - len(a))}
    if not len(a):
        return s | {"bins": []}
    q = np.quantile(a, [0, 0.25, 0.5, 0.75, 1])
    # A constant variable gets one bar of width 1 around its value: the "auto" rule needs a spread.
    edges = np.histogram_bin_edges(a, bins="auto") if np.ptp(a) > 0 else np.array([a[0] - 0.5, a[0] + 0.5])
    edges = edges if len(edges) <= 61 else np.linspace(a.min(), a.max(), 61)        # at most 60 bars
    counts, edges = np.histogram(a, bins=edges)
    return s | {"mean": float(a.mean()), "sd": float(a.std(ddof=1)) if len(a) > 1 else None,
                "min": float(q[0]), "q25": float(q[1]), "median": float(q[2]), "q75": float(q[3]), "max": float(q[4]),
                "bins": [{"lo": float(lo), "hi": float(hi), "n": int(n)} for lo, hi, n in zip(edges[:-1], edges[1:], counts)]}


def kdensity(vals: list[float | None], points: int = 50) -> dict | None:
    """Stata's kdensity with its defaults, over the values that are not None: the Epanechnikov kernel as Stata scales
    it (variance 1: K(z) = 3 / (4 sqrt 5) (1 - z^2 / 5) for |z| < sqrt 5), the bandwidth h = 0.9 m / N^(1/5) with
    m = min(sd, IQR / 1.349) (the sd where the IQR is 0; the quartiles as summarize, detail takes them), at min(N, 50)
    points evenly from min - h to max + h. {h, at, density}; None for fewer than 2 values or a constant."""
    a = np.sort(np.array([v for v in vals if v is not None], dtype=np.float64))
    if len(a) < 2 or a[0] == a[-1]:
        return None
    sd = a.std(ddof=1)
    q25, q75 = np.quantile(a, [0.25, 0.75], method="averaged_inverted_cdf")
    m = min(sd, (q75 - q25) / 1.349)
    h = 0.9 * (m if m > 0 else sd) / len(a) ** 0.2
    n = min(len(a), points)
    at = (a[0] - h) + np.arange(n) * ((a[-1] - a[0] + 2 * h) / (n - 1))   # Stata's arithmetic: linspace differs by an ulp
    lo, hi = np.searchsorted(a, at - h * 5 ** 0.5), np.searchsorted(a, at + h * 5 ** 0.5, side="right")
    # Only the values within the kernel's reach of each point: short sorted slices, never a points x N matrix.
    d = [float(np.clip(1 - ((g - a[i:j]) / h) ** 2 / 5, 0, None).sum()) for g, i, j in zip(at, lo, hi, strict=True)]
    return {"h": float(h), "at": at.tolist(), "density": (np.array(d) * 0.75 / 5 ** 0.5 / (len(a) * h)).tolist()}


def lowess(x, y, bwidth: float = 0.8, points: int = 100) -> list[dict]:
    """Stata's lowess y x at its defaults (local linear, tricube weights, no robustness iterations): with the units in
    x's order (ties in input order) and k = floor((N bwidth - 0.5) / 2), unit i's line is fitted to the k units either
    side of it, weighted (1 - (|x_j - x_i| / D)^3)^3, D = 1.0001 times the distance to the farther end of that window.
    Evaluated at up to `points` units evenly spaced in rank (every unit when N <= points), so the cost is points x N,
    not N^2. [{x, y}] in x's order, leaving out a unit whose window has no width (D = 0: N = 3, or a window of one
    tied x), as Stata gives it missing; [] for under 3 units or a constant x."""
    o = np.argsort(np.asarray(x, dtype=np.float64), kind="stable")
    xs, ys = np.asarray(x, dtype=np.float64)[o], np.asarray(y, dtype=np.float64)[o]
    N = len(xs)
    if N < 3 or xs[0] == xs[-1]:
        return []
    k = int((N * bwidth - 0.5) // 2)
    out = []
    for i in np.unique(np.linspace(0, N - 1, min(N, points)).round().astype(int)):
        lo, hi = max(0, i - k), min(N - 1, i + k)
        D = 1.0001 * max(xs[hi] - xs[i], xs[i] - xs[lo])
        if D == 0:
            continue
        # Centred at x_i (exact): x - mean(x) would cancel at large x (1e-7 off at 1e9). The window is 0.8 N long,
        # so each step writes into w or t (out=, *=) rather than a new array: 1.8x faster at 500,000 units.
        d, yy = xs[lo:hi + 1] - xs[i], ys[lo:hi + 1]
        w = np.abs(d) / D
        t = w * w * w                                   # t*t*t beats ** 3's pow
        np.subtract(1, t, out=t)                        # t = 1 - (|x_j - x_i| / D)^3
        np.multiply(t, t, out=w)
        w *= t                                          # w = t^3, the tricube weight
        S = w.sum()
        md, my = (w @ d) / S, (w @ yy) / S
        d -= md
        sxx = w @ np.multiply(d, d, out=t)              # t is free again: scratch for d^2, then d y
        sxy = w @ np.multiply(d, yy, out=t)
        out.append({"x": float(xs[i]), "y": float(my - sxy / sxx * md if sxx > 0 else my)})
    return out


def _drawn_density(vals) -> dict | None:
    """kdensity() for the histogram, or None where its curve would mislead: 10 or fewer distinct values (a smooth hump
    between categories), or a grid step wider than the bandwidth (a long tail: 50 points step over the peaks)."""
    if len({v for v in vals if v is not None}) <= 10:
        return None
    kd = kdensity(vals)
    return kd if kd and kd["at"][1] - kd["at"][0] <= kd["h"] else None


def binned(x, y, W=None, J: int | None = None) -> list[dict]:
    """A binned scatter (Cattaneo, Crump, Farrell and Feng 2024, "On binscatter"): J bins of x at its quantiles
    (default min(20, n // 10), at least 2), and in each the mean of y. With controls W (n x m), each bin's point is
    beta_b + mean(W) gamma from one regression of y on the bin indicators and W, the adjustment the paper shows is
    right; residualising x and y on W first is not. Ties can merge bins; a bin with no unit is left out."""
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    n = len(x)
    J = J or max(2, min(20, n // 10))
    edges = np.unique(np.quantile(x, np.linspace(0, 1, J + 1)))
    if len(edges) < 2:
        return []
    # Bin index per unit; the clip puts x == max (past the last edge with side="right") in the last bin.
    b = np.clip(np.searchsorted(edges, x, side="right") - 1, 0, len(edges) - 2)
    used = np.unique(b)
    D = (b[:, None] == used[None, :]).astype(np.float64)  # n x bins indicators, no constant
    if W is not None and np.asarray(W).size:
        W = np.asarray(W, dtype=np.float64).reshape(n, -1)
        coef = np.linalg.lstsq(np.hstack([D, W]), y, rcond=None)[0]
        point = coef[: len(used)] + W.mean(axis=0) @ coef[len(used):]
    else:
        point = (D.T @ y) / D.sum(axis=0)
    return [{"lo": float(edges[k]), "hi": float(edges[k + 1]), "x": float(x[b == k].mean()), "y": float(v),
             "n": int((b == k).sum())} for k, v in zip(used, point, strict=True)]


def between(ctx: Context, unit: str, vals: list[float | None]) -> list[dict]:
    """For each grouping the unit's tests may cluster by (a province, a district): the share of the variable's
    variance between the groups (eta squared, the R² of the variable on group dummies), over the units with a
    value and a group, with the number of groups. A high share means fixed effects by that group would absorb
    much of it, and clustering by it matters."""
    out = []
    for g, units in ctx.groups.items():
        if unit not in units:
            continue
        ids = ctx.group_of(g, unit)
        keep = [i for i, v in enumerate(vals) if v is not None and ids[i]]  # a unit with no group is left out
        if len(keep) < 3:
            continue
        v = np.array([vals[i] for i in keep])
        _, inv = np.unique([ids[i] for i in keep], return_inverse=True)
        G = int(inv.max()) + 1
        tss = float(((v - v.mean()) ** 2).sum())
        if G < 2 or tss == 0:
            continue
        # eta squared = between-group sum of squares / total sum of squares.
        means = np.bincount(inv, weights=v) / np.bincount(inv)
        out.append({"group": g, "name": ctx.group_label(g), "plural": ctx.group_label(g, True), "G": G,
                    "n": len(keep), "share": float(((means[inv] - v.mean()) ** 2).sum()) / tss})
    return out


def explore(ctx: Context, unit: str, x: str, tf_x: str = "none", y: str | None = None, tf_y: str = "none",
            c: list[tuple[str, str]] | None = None) -> dict:
    """c: controls (key, transform) for the binned scatter and the partial r (Stata's pcorr: r of x and y each
    residualised on the controls, over the units with every value); the pairs, r and rho stay unadjusted."""
    t = ctx.tables.get(unit)
    xs = column(ctx, unit, x, tf_x)
    out = {"unit": unit, "units": ctx.unitn.get(unit, unit), "n_units": len(t.ids), "note": NOTE,
           "x": {"key": x, "tf": tf_x, "label": ctx.variables[x].label, **summary(xs)}}
    if y is None:
        out["x"]["density"] = _drawn_density(xs)
        return out | {"between": between(ctx, unit, xs)}
    ys = column(ctx, unit, y, tf_y)
    both = [i for i in range(len(xs)) if xs[i] is not None and ys[i] is not None]
    px, py = np.array([xs[i] for i in both]), np.array([ys[i] for i in both])
    cs = [column(ctx, unit, k, tf) for k, tf in c or []]
    # Positions in both (not table rows) with every control too; reshape keeps W n x 0 without controls.
    full = [j for j, i in enumerate(both) if all(col[i] is not None for col in cs)]
    W = np.array([[col[both[j]] for col in cs] for j in full]).reshape(len(full), len(cs))
    # ptp, not std: a constant column's float std can be 1e-15, which gave a garbage r and divided rho by 0
    r = float(np.corrcoef(px, py)[0, 1]) if len(both) > 2 and np.ptp(px) > 0 and np.ptp(py) > 0 else None
    rho = spearman(list(px), list(py)) if r is not None else None
    r, rho = (v if v is not None and math.isfinite(v) else None for v in (r, rho))
    # Lee's L only where r exists: it needs the same variation in both.
    lee = lee_l(px, py, neighbours(ctx, {}, unit, both)["nb"]) if r is not None else None
    return out | {"y": {"key": y, "tf": tf_y, "label": ctx.variables[y].label, **summary(ys)},
                  "pairs": [{"id": t.ids[i], "name": t.names[i], "x": xs[i], "y": ys[i]} for i in both],
                  "n_pairs": len(both), "r": r, "rho": rho, "lee": lee, "lowess": lowess(px, py),
                  "binned": binned(px[full], py[full], W) if len(full) >= 4 else [],
                  "binned_controls": [{"key": k, "tf": tf, "label": ctx.variables[k].label} for k, tf in c or []],
                  "binned_n": len(full), "partial_r": _partial_r(px[full], py[full], W) if cs else None}


def _partial_r(x, y, W) -> float | None:
    """r of x and y after each is residualised on [1, W]; None without at least 3 residual df or variation."""
    n = len(x)
    Z = np.column_stack([np.ones(n), W])
    if n - np.linalg.matrix_rank(Z) < 3:  # with fewer residual df the partial r is 1 or undefined
        return None
    ex_, ey = (resid(Z, v) for v in (np.asarray(x, float), np.asarray(y, float)))
    sx, sy = float(ex_ @ ex_), float(ey @ ey)
    cx, cy = (np.asarray(v, float) - np.mean(v) for v in (x, y))
    if sx <= 1e-12 * float(cx @ cx) or sy <= 1e-12 * float(cy @ cy):     # nothing left once W is taken out
        return None
    return float(ex_ @ ey) / math.sqrt(sx * sy)


MAX_CORR = 30


def correlations(ctx: Context, unit: str, keys: list[str], method: str = "pearson") -> dict:
    """Pearson's r (method "pearson") or Spearman's rho ("spearman") of every pair of the variables at a unit
    (untransformed), each over the units with both values, with that count. No p-value, as for explore(). 2 to
    MAX_CORR distinct variables."""
    if method not in ("pearson", "spearman"):
        raise ExploreError(f"no method {method!r}; the methods are pearson and spearman")
    keys = list(dict.fromkeys(keys))
    if not 2 <= len(keys) <= MAX_CORR:
        raise ExploreError(f"name 2 to {MAX_CORR} variables")
    cols = [np.array([np.nan if v is None else v for v in column(ctx, unit, k, "none")]) for k in keys]
    m = len(keys)
    r = [[None] * m for _ in range(m)]
    n = [[0] * m for _ in range(m)]
    for i in range(m):
        for j in range(i, m):
            ok = ~np.isnan(cols[i]) & ~np.isnan(cols[j])
            a, b = cols[i][ok], cols[j][ok]
            n[i][j] = n[j][i] = int(ok.sum())
            if len(a) > 2 and np.ptp(a) > 0 and np.ptp(b) > 0:
                v = float(np.corrcoef(a, b)[0, 1]) if method == "pearson" else spearman(a.tolist(), b.tolist())
                r[i][j] = r[j][i] = v if v is not None and math.isfinite(v) else None
    return {"unit": unit, "units": ctx.unitn.get(unit, unit), "method": method, "keys": keys,
            "labels": [ctx.variables[k].label for k in keys], "r": r, "n": n, "note": NOTE}


MAX_CORRELOGRAM = 5000           # units: the pairwise distance matrix is n x n
MAX_CG_WORK = 4_000_000_000      # permutations x n² x bands: about 10 s


def correlogram(ctx: Context, unit: str, x: str, tf: str = "none", perms: int = 999, seed: int = 1) -> dict:
    """Moran's I of one variable among pairs of units whose centroids lie in each distance band, the bands ending at
    the project's Conley cutoffs ((0, c1], (c1, c2], ...): binary weights, I = (n / S0) sum_ij w_ij z_i z_j / sum z^2,
    with a folded pseudo p from permuting the values (seed fixed). Distances in km between centroids as the Conley
    kernel measures them. Where I falls to about 0 suggests how far the dependence reaches, and so which Conley
    cutoffs matter. Each band's semivariance too, gamma = sum (v_i - v_j)^2 / (2 N) over its N pairs (Matheron's,
    as gstat's variogram), which rises towards the variance (variance, n - 1) as the dependence runs out.
    Descriptive, no test of a conjecture."""
    if not isinstance(perms, int) or not 99 <= perms <= 9999:
        raise ExploreError("perms: a whole number from 99 to 9999")
    vals = column(ctx, unit, x, tf)
    idx = [i for i, v in enumerate(vals) if v is not None]
    n = len(idx)
    if n < 4:
        raise ExploreError(f"{n} units have a value; a correlogram needs at least 4")
    rows = band_moran(ctx, unit, idx, [vals[i] for i in idx], ctx.cuts_for(unit), perms, seed)
    return {"unit": unit, "units": ctx.unitn.get(unit, unit), "key": x, "tf": tf, "label": ctx.variables[x].label,
            "n": n, "perms": perms, "seed": seed, "rows": rows, "note": CORRELOGRAM_NOTE,
            "variance": float(np.var([vals[i] for i in idx], ddof=1))}


def band_moran(ctx: Context, unit: str, idx, values, cuts, perms: int = 999, seed: int = 1) -> list[dict]:
    """Moran's I of values (one per table row in idx) in each distance band (0, c1], (c1, c2], ... between the
    rows' centroids, with a folded permutation p, and the band's semivariance (gamma): the rows of correlogram(). ExploreError past MAX_CORRELOGRAM
    units or MAX_CG_WORK."""
    n = len(idx)
    if n > MAX_CORRELOGRAM:
        raise ExploreError(f"{n:,} units: a correlogram here is limited to {MAX_CORRELOGRAM:,}")
    if perms * n * n * max(1, len(cuts)) > MAX_CG_WORK:
        raise ExploreError(f"{perms:,} permutations of {n:,} units in {len(cuts)} bands would take minutes: at most "
                           f"{MAX_CG_WORK // (n * n * max(1, len(cuts))):,} permutations at this unit")
    cen = ctx.geometry[unit].centroids
    lon = np.array([cen[i][0] for i in idx], dtype=np.float64)
    lat = np.array([cen[i][1] for i in idx], dtype=np.float64)
    DY = (lat[:, None] - lat[None, :]) * ctx.km
    # Equirectangular km: longitude scaled by the cosine of each pair's mean latitude (pi / 360 = half, in radians).
    DX = (lon[:, None] - lon[None, :]) * ctx.km * np.cos((lat[:, None] + lat[None, :]) * (math.pi / 360))
    D = np.sqrt(DX * DX + DY * DY)
    np.fill_diagonal(D, np.inf)  # a unit is never its own neighbour in any band
    z = np.array(values, dtype=np.float64)
    z = z - z.mean()
    zz = float(z @ z)
    rng = np.random.default_rng(seed)
    Z = np.stack([rng.permutation(z) for _ in range(perms)], axis=1)              # n x perms
    rows, lo = [], 0.0
    for hi in cuts:
        W = (((D >= 0) if lo == 0 else (D > lo)) & (D <= hi)).astype(np.float64)    # a shared centroid is distance 0
        S0 = float(W.sum())
        Wz = W @ z
        # W is symmetric, so S0 counts each pair twice and sum d_i z_i^2 - z'Wz = half of sum_ij w_ij (z_i - z_j)^2.
        row = {"lo": lo, "hi": hi, "pairs": int(S0 // 2), "I": None, "p": None,
               "gamma": float(z @ (W.sum(axis=1) * z) - z @ Wz) / S0 if S0 else None}
        if S0 and zz > 0:
            I = n / S0 * float(z @ Wz) / zz
            sims = n / S0 * np.einsum("ip,ip->p", Z, W @ Z) / zz
            tol = 1e-12 * max(1.0, abs(I))  # a draw equal to I up to rounding counts on both sides
            ge, le = int((sims >= I - tol).sum()), int((sims <= I + tol).sum())
            # Folded: the rarer tail, with the observed value counted as one of the draws.
            row |= {"I": I, "p": (min(ge, le) + 1) / (perms + 1), "expected": -1 / (n - 1)}
        rows.append(row)
        lo = hi
    return rows


CORRELOGRAM_NOTE = ("Moran's I among pairs of units in each distance band (binary weights), with a pseudo p from "
                    "permuting the values; its expectation without dependence is -1/(n - 1). Where it falls to about "
                    "that, the dependence has run out, which bears on the Conley cutoffs. Descriptive only.")


MAX_DESCRIBE = 500
MAX_PATTERNS = 10                                      # the commonest missingness patterns listed


def describe(ctx: Context, unit: str, keys: list[str]) -> dict:
    """Every named variable's summary at a unit, untransformed (Stata's summarize, detail-lite): n, missing, mean,
    sd, min, quartiles, max, and skewness and kurtosis from the moments about the mean, as summarize, detail reports
    them (m3 / m2^1.5 and m4 / m2^2, 3 for a normal; None for a constant). No histogram and no p-value. 1 to MAX_DESCRIBE distinct variables. With them, how the
    gaps fall together (Stata's misstable patterns, R's mice::md.pattern): complete, the units with every variable,
    and patterns, the MAX_PATTERNS commonest sets of variables missing together ({missing: [keys], n}, the most units
    first; the complete pattern left out), and how many units the rest hold."""
    keys = list(dict.fromkeys(keys))
    if not 1 <= len(keys) <= MAX_DESCRIBE:
        raise ExploreError(f"name 1 to {MAX_DESCRIBE} variables")
    rows, gaps = [], {}
    for k in keys:
        col = column(ctx, unit, k, "none")
        s = summary(col)
        s.pop("bins")
        a = np.array([v for v in col if v is not None], dtype=np.float64)
        d = a - a.mean() if len(a) else a
        m2 = float((d * d).mean()) if len(a) else 0.0
        mom = ({"skewness": float((d ** 3).mean() / m2 ** 1.5), "kurtosis": float((d ** 4).mean() / m2 ** 2)} if m2 > 0
               else {"skewness": None, "kurtosis": None})
        rows.append({"key": k, "label": ctx.variables[k].label, **s, **mom})
        if s["missing"]:
            gaps[k] = [x is None for x in col]
    n = len(ctx.tables[unit])
    by: dict[tuple, int] = {}
    if gaps:                                           # rows as patterns, counted at once (hexagons x hundreds)
        names = list(gaps)
        # One row per unit, one column per variable with a gap; each distinct row is a pattern.
        pats, cnt = np.unique(np.array([gaps[k] for k in names], dtype=bool).T, axis=0, return_counts=True)
        by = {tuple(k for k, m in zip(names, row, strict=True) if m): int(c) for row, c in zip(pats, cnt, strict=True)}
    complete = by.pop((), n if not gaps else 0)  # the empty pattern: units missing nothing
    top = sorted(by.items(), key=lambda kv: (-kv[1], len(kv[0]), kv[0]))
    return {"unit": unit, "units": ctx.unitn.get(unit, unit), "rows": rows, "note": NOTE, "complete": complete,
            "patterns": [{"missing": list(p), "n": c} for p, c in top[:MAX_PATTERNS]],
            "rest": sum(c for _, c in top[MAX_PATTERNS:])}


def lisa(ctx: Context, unit: str, x: str, tf: str = "none", weights: str = "contig", k: int = 6, perms: int = 999,
         seed: int = 1, alpha: float = 0.05, adjust: str = "fdr", stat: str = "moran", y: str | None = None,
         tf_y: str = "none", per: str | None = None) -> dict:
    """Local Moran's I (stat "moran") of one variable at a unit, among the units with a value: per unit its value,
    spatial lag, I, pseudo p, adjusted p, quadrant and cluster, and how many units fall in each cluster. stat "gi":
    Getis-Ord Gi* instead, per unit its z, normal p, adjusted p and cluster (hot, cold, ns, isolate); "g": Gi, the
    unit itself left out (GeoDa's Local G). With y (Moran
    only): the bivariate local Moran's I, each unit's x against its neighbours' y, over the units with both. With per
    (a population column, x a count, untransformed): each statistic of x's Empirical Bayes standardised rate per per
    (Assuncao and Reis 1999, GeoDa's EB Moran), over the units with a positive population."""
    if stat not in ("moran", "gi", "g", "geary", "join", "match", "losh"):
        raise ExploreError(f"no statistic {stat!r}; the statistics are moran, gi, g, geary, join, match and losh")
    if stat == "match":
        weights = "knn"                   # nearest neighbours on the map against nearest in the variables
    if weights not in ("contig", "knn", "dist"):
        raise ExploreError(f"no weights {weights!r}; the weights are contig, knn and dist (the least distance band "
                           "that gives every unit a neighbour)")
    if adjust not in ADJUST:
        raise ExploreError(f"no adjustment {adjust!r}; the adjustments are {', '.join(ADJUST)}")
    if not isinstance(perms, int) or not 99 <= perms <= 99999:
        raise ExploreError("perms: a whole number from 99 to 99999")
    if not 0 < alpha < 1:
        raise ExploreError("alpha: a number between 0 and 1")
    if y is not None and stat not in ("moran", "geary", "match"):
        raise ExploreError("a second variable is for local Moran's I, local Geary c or the neighbour match only")
    vals = column(ctx, unit, x, tf)
    if per is not None:
        if y is not None or tf != "none":
            raise ExploreError("a rate per population is of one untransformed count")
        if per == x:
            raise ExploreError("a count per itself is 1 everywhere: choose another population")
        if per not in ctx.expo:
            raise ExploreError(f"{per} is not a population column (they are {', '.join(ctx.expo) or 'none'})")
        if not ctx.variables[x].is_count():
            raise ExploreError(f"{ctx.variables[x].label} is not a count, so it has no rate per population")
        pops = column(ctx, unit, per, "none")
        at = [i for i, (v, b) in enumerate(zip(vals, pops, strict=True)) if v is not None and b is not None and b > 0]
        z = eb_rate([vals[i] for i in at], [pops[i] for i in at]) if at else []
        # x is replaced by its EB rate; a unit without a positive population drops out below.
        vals = [None] * len(vals)
        for i, v in zip(at, z, strict=True):
            vals[i] = float(v) if math.isfinite(v) else None
    ys = column(ctx, unit, y, tf_y) if y is not None else None
    t = ctx.tables[unit]
    idx = [i for i, v in enumerate(vals) if v is not None and (ys is None or ys[i] is not None)]
    if len(idx) < 3:
        raise ExploreError(f"{len(idx)} units have a value; local Moran's I needs at least 3")
    # Gi*, join count, match and LOSH take analytic or exact p-values, so only the rest permute.
    if stat not in ("gi", "g", "join", "match", "losh") and perms * len(idx) > MAX_DRAWS:
        raise ExploreError(f"{perms:,} permutations of {len(idx):,} units would take minutes: at most "
                           f"{MAX_DRAWS // len(idx):,} permutations at this unit")
    try:
        nbw = neighbours(ctx, {"weights": weights, "k": k}, unit, idx)
    except ValueError as err:                            # a distance band too wide to list
        raise ExploreError(str(err)) from None

    def num(v):
        """A float for JSON: None for NaN or infinity."""
        return float(v) if math.isfinite(v) else None

    head = {"unit": unit, "units": ctx.unitn.get(unit, unit), "key": x, "tf": tf, "label": ctx.variables[x].label,
            "stat": stat, "n": len(idx), "missing": len(vals) - len(idx), "w": nbw["w"], "alpha": alpha, "adjust": adjust,
            "per": None if per is None else {"key": per, "label": ctx.label(per)}}
    if stat == "losh":
        try:
            g = losh([vals[i] for i in idx], nbw["nb"], alpha, adjust)
        except ValueError as err:
            raise ExploreError(str(err)) from None
        rows = [{"id": t.ids[f], "name": t.names[f], "value": vals[f], "lag": num(g["lag"][j]), "H": num(g["H"][j]),
                 "p": num(g["p"][j]), "p_adj": num(g["p_adj"][j]), "cluster": g["cluster"][j]} for j, f in enumerate(idx)]
        counts = {c: sum(1 for x in rows if x["cluster"] == c) for c in ("volatile", "ns", "isolate")}
        return head | {"counts": counts, "rows": rows, "note": LOSH_NOTE}
    if stat == "match":
        cols = [[vals[i] for i in idx]] + ([[ys[i] for i in idx]] if ys is not None else [])
        try:
            g = neighbor_match(np.column_stack(cols), nbw["nb"], alpha, adjust)
        except ValueError as err:
            raise ExploreError(str(err)) from None
        rows = [{"id": t.ids[f], "name": t.names[f], "value": vals[f], **({"y": ys[f]} if ys is not None else {}),
                 "matches": int(g["matches"][j]), "prob": num(g["prob"][j]), "p": num(g["p"][j]),
                 "p_adj": num(g["p_adj"][j]), "cluster": g["cluster"][j]} for j, f in enumerate(idx)]
        counts = {c: sum(1 for x in rows if x["cluster"] == c) for c in ("match", "ns", "none", "isolate")}
        return head | ({"y": {"key": y, "tf": tf_y, "label": ctx.variables[y].label}} if ys is not None else {}) | {
            "k": k, "counts": counts, "rows": rows, "note": MATCH_NOTE}
    if ys is not None and stat == "geary":
        try:
            g = local_geary_mv(np.column_stack([[vals[i] for i in idx], [ys[i] for i in idx]]), nbw["nb"], perms, seed,
                               alpha, adjust)
        except ValueError as err:
            raise ExploreError(str(err)) from None
        rows = [{"id": t.ids[f], "name": t.names[f], "value": vals[f], "y": ys[f], "c": num(g["c"][j]), "p": num(g["p"][j]),
                 "p_adj": num(g["p_adj"][j]), "cluster": g["cluster"][j]} for j, f in enumerate(idx)]
        counts = {c: sum(1 for x in rows if x["cluster"] == c) for c in ("POS", "NEG", "ns", "isolate")}
        return head | {"y": {"key": y, "tf": tf_y, "label": ctx.variables[y].label}, "perms": perms, "seed": seed,
                       "counts": counts, "rows": rows, "note": MV_GEARY_NOTE}
    if ys is not None:
        r = local_moran_bv([vals[i] for i in idx], [ys[i] for i in idx], nbw["nb"], perms, seed, alpha, adjust)
        rows = [{"id": t.ids[f], "name": t.names[f], "value": vals[f], "y": ys[f], "lag": num(r["lag"][j]),
                 "I": num(r["I"][j]), "p": num(r["p"][j]), "p_adj": num(r["p_adj"][j]), "quadrant": r["quadrant"][j],
                 "cluster": r["cluster"][j]} for j, f in enumerate(idx)]
        counts = {c: sum(1 for x in rows if x["cluster"] == c) for c in ("HH", "LL", "HL", "LH", "ns", "isolate")}
        return head | {"missing": len(vals) - len(idx), "y": {"key": y, "tf": tf_y, "label": ctx.variables[y].label},
                       "perms": perms, "seed": seed, "global_I": num(r["global_I"]), "counts": counts, "rows": rows,
                       "note": BV_NOTE}
    if stat in ("gi", "g"):
        g = getis_ord([vals[i] for i in idx], nbw["nb"], alpha, adjust, star=stat == "gi")
        rows = [{"id": t.ids[f], "name": t.names[f], "value": vals[f], "z": num(g["z"][j]), "p": num(g["p"][j]),
                 "p_adj": num(g["p_adj"][j]), "cluster": g["cluster"][j]} for j, f in enumerate(idx)]
        counts = {c: sum(1 for x in rows if x["cluster"] == c) for c in ("hot", "cold", "ns", "isolate")}
        gg = general_g([vals[i] for i in idx], nbw["nb"])
        return head | {"counts": counts, "rows": rows,
                       "note": GI_NOTE.format(*(("Gi*", "with its neighbours", "the whole map's") if stat == "gi"
                                                else ("Gi", "of its neighbours", "the rest of the map's (itself left out)"))),
                       "global_G": None if gg is None else {k: num(v) if v is not None else None for k, v in gg.items()}}
    if stat == "join":
        try:
            g = local_join_count([vals[i] for i in idx], nbw["nb"], alpha, adjust)
        except ValueError as err:
            raise ExploreError(f"{ctx.variables[x].label}: {err}") from None
        rows = [{"id": t.ids[f], "name": t.names[f], "value": vals[f], "joins": num(g["joins"][j]), "p": num(g["p"][j]),
                 "p_adj": num(g["p_adj"][j]), "cluster": g["cluster"][j]} for j, f in enumerate(idx)]
        counts = {c: sum(1 for x in rows if x["cluster"] == c) for c in ("join", "ns", "zero", "isolate")}
        return head | {"counts": counts, "rows": rows, "note": JC_NOTE}
    if stat == "geary":
        g = local_geary([vals[i] for i in idx], nbw["nb"], perms, seed, alpha, adjust)
        rows = [{"id": t.ids[f], "name": t.names[f], "value": vals[f], "lag": num(g["lag"][j]), "c": num(g["c"][j]),
                 "p": num(g["p"][j]), "p_adj": num(g["p_adj"][j]), "cluster": g["cluster"][j]} for j, f in enumerate(idx)]
        counts = {c: sum(1 for x in rows if x["cluster"] == c) for c in ("HH", "LL", "OP", "NEG", "ns", "isolate")}
        return head | {"perms": perms, "seed": seed, "global_C": num(g["C"]), "counts": counts, "rows": rows,
                       "note": GEARY_NOTE}
    r = local_moran([vals[i] for i in idx], nbw["nb"], perms, seed, alpha, adjust)
    rows = [{"id": t.ids[f], "name": t.names[f], "value": vals[f], "lag": num(r["lag"][j]), "I": num(r["I"][j]),
             "p": num(r["p"][j]), "p_adj": num(r["p_adj"][j]), "quadrant": r["quadrant"][j], "cluster": r["cluster"][j]}
            for j, f in enumerate(idx)]
    counts = {c: sum(1 for x in rows if x["cluster"] == c) for c in ("HH", "LL", "HL", "LH", "ns", "isolate")}
    s0 = sum(1 for x in rows if x["I"] is not None)
    glob = float(np.nansum(r["I"])) / s0 if s0 else None            # (n / S0) sum z lag / sum z^2
    return head | {"perms": perms, "seed": seed, "global_I": glob, "counts": counts, "rows": rows, "note": LISA_NOTE}
