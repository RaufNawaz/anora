"""Fragility and the spatial-noise placebo, ported from the Shrines viewer (viewer_index.html 3926-4195).

`fragility(ctx, u, d, F, pois, cls)` refits without the most influential unit, without the district
`ctx.lahore` and without each province in turn. `placebo(ctx, spec, u, d, F, pois, cls)` replaces each
explanatory variable by spatially smooth Gaussian noise (two families, matched to the variable's
Moran's I) and counts the draws whose |t| reaches the real one.

`d` is the design (`cj_data`'s keys: idx, n, k, y, X, off, cl, nFe); `F` the fit of the full sample
(`fit_ols` / `fit_poisson`). The placebo's p-values are counts over seeded draws, so the generator is
used in exactly the JavaScript's order, and every sum whose result feeds a comparison is taken in the
JavaScript's order: vectorised over units only where each unit's own arithmetic is unchanged
(`linalg._seqsum` for sums over units, column-by-column accumulation for sums over neighbours).
"""
from __future__ import annotations

import math

import numpy as np

from anora.stats.absorb import fit_ols_absorbed, leverage, partial_out
from anora.stats.context import Context
from anora.stats.dist import pval
from anora.stats.linalg import EXACT_K, _seqsum
from anora.stats.models import fit_ols, fit_poisson
from anora.stats.rng import mulberry32

MAX_PASSES = 16  # the most neighbour-smoothing passes the placebo tries (the viewer's cap)
BWS = [25, 50, 100, 150, 250, 400, 600]  # Gaussian-kernel bandwidths in km, the viewer's grid


def _f64(c) -> np.ndarray:
    """A float64 view of a column (no copy when it already is one)."""
    return np.asarray(c, dtype=np.float64)


def _div(a: float, b: float) -> float:
    """a / b as JavaScript divides: by zero gives an infinity or NaN instead of raising."""
    if b == 0:
        if a == 0 or math.isnan(a):
            return math.nan
        return math.copysign(math.inf, a) * math.copysign(1.0, b)
    return a / b


def _sqrt(x: float) -> float:
    """Math.sqrt: NaN for a negative number instead of raising."""
    return math.sqrt(x) if x >= 0 else math.nan


def _abs_t(b: float, v: float) -> float:
    """|b / sqrt(v)| as the JavaScript computes it."""
    return abs(_div(b, _sqrt(v)))


# ---------------------------------------------------------------------------------------------
# Fragility (3926-4038)


def refit(ctx: Context, d: dict, keep, pois: bool, cls: bool):
    """Refit on the units i with keep[i] true (transforms and z-scores kept from the full fit).

    Returns {"n", "b", "p"}, or None when the subset cannot be fitted.
    """
    ix = [i for i in range(d["n"]) if keep[i]]
    n = len(ix)
    if n < d["k"] + 2:
        return None
    ixa = np.asarray(ix, dtype=np.intp)
    if d.get("absorbed"):
        # The fixed effects absorbed: the named columns and each kept unit's group (a group dropped entirely
        # simply has no units, as its all-zero dummy is left out below). b and p for the named terms only.
        G = fit_ols_absorbed([_f64(c)[ixa] for c in d["X"]], _f64(d["y"])[ixa], n, np.asarray(d["fe"])[ixa],
                             np.asarray(d["cl"])[ixa] if d.get("cl") is not None else None)
        return _refit_result(ctx, d, G, n, cls)
    n_named = len(d["X"]) - d["nFe"]  # X columns: [const, x, c] then nFe fixed-effect dummies
    X = []
    for j, c in enumerate(d["X"]):
        col = _f64(c)[ixa]
        # A fixed-effect dummy whose group was dropped entirely is all zero: leave it out.
        if j < n_named or bool(np.any(col != 0)):
            X.append(col)
    # With the base group's units all dropped, the dummies left sum to the intercept (collinear: the viewer gave no
    # fit). The lowest group left becomes the base, as in a fit of the kept units alone: its dummy is left out.
    if len(X) > n_named and not bool(np.any(np.sum(X[n_named:], axis=0) == 0)):
        del X[n_named]
    y = _f64(d["y"])[ixa]
    off = _f64(d["off"])[ixa] if d.get("off") is not None else None
    cl = np.asarray(d["cl"])[ixa].astype(np.int32) if d.get("cl") is not None else None
    if pois and not bool(np.any(y > 0)):
        return None
    G = fit_poisson(X, y, off, n, cl) if pois else fit_ols(X, y, n, cl)
    return _refit_result(ctx, d, G, n, cls, pois)


def _refit_result(ctx: Context, d: dict, G: dict, n: int, cls: bool, pois: bool = False):
    """refit's {"n", "b", "p"} from the fit G of the kept units, or None when it failed."""
    if "error" in G or (G["G"] is not None and G["G"] < 2):
        return None
    df = math.inf if pois else G["dfP"]  # Poisson tests are z-tests (normal reference)
    V = G["Vc"] if cls else G["Vr"]
    few = n - d["k"] < ctx.min_df  # too few residual df: report b but no p
    return {
        "n": n,
        "b": list(G["beta"]),
        "p": [None if few else pval(_div(b, _sqrt(V[j][j])), df) for j, b in enumerate(G["beta"])],
    }


def _share_drop(ctx: Context, u: str, d: dict, spec: dict | None, idx: list[int]):
    """The generic rule (ctx.fragility_rule == "share"): which units to drop, and the row describing
    them. ctx.fragility_unit, when set, names the unit (at u's level or above) to drop; otherwise the
    unit one level above u holding the largest share of the first explanatory variable's raw total.

    Returns (keep-predicate or None, row). A skipped check is {"skipped": why}.
    """
    up = ctx.units[ctx.units.index(u) + 1]  # ctx.units runs finest to coarsest
    if ctx.fragility_unit is not None:
        uid = ctx.fragility_unit
        levels = [g for g in ctx.units[ctx.units.index(u):] if g != "hex"]
        # The named id may sit at any level from u upwards; a unit is hit if any of its groups matches.
        hit = [any(ctx.group_of(g, u)[f] == uid for g in levels) for f in idx]
        where = next((g for g in levels if uid in ctx.tables[g].ids), None)
        if where is None or not any(hit):
            return None, {"skipped": f"no {ctx.unit1[u]} in the sample is in {uid}, the unit named in anora.toml"}
        name = ctx.tables[where].names[ctx.tables[where].ids.index(uid)]
        return hit, {"id": uid, "name": name, "level": where, "share": None, "rule": "named in anora.toml"}
    if spec is None or not spec.get("x"):
        return None, {"skipped": "no explanatory variable given"}
    x1 = spec["x"][0]
    if getattr(ctx.variables.get(x1["key"]), "rate", False):
        return None, {"skipped": f"{ctx.label(x1['key'])} is a rate or share (the codebook says so), so a "
                                 "share of its total has no meaning"}
    if x1["tf"].endswith("z") or x1["tf"].startswith("asinh"):
        return None, {"skipped": f"{ctx.label(x1['key'])} is z-scored or asinh-transformed, so a share of its "
                                 "total has no meaning"}
    col = ctx.tables[u].columns.get(x1["key"]) or []
    raw = [col[f] for f in idx]
    if any(v < 0 for v in raw):
        return None, {"skipped": f"{ctx.label(x1['key'])} has negative values, so a share of its total has no "
                                 "meaning"}
    total = 0.0
    by: dict = {}
    gid = ctx.group_of(up, u)
    for f, v in zip(idx, raw):
        total += v
        if gid[f]:
            by[gid[f]] = by.get(gid[f], 0.0) + v
    if not total > 0 or not by:
        return None, {"skipped": f"{ctx.label(x1['key'])} sums to zero in the sample"}
    # The largest total; ties go to the first id in sorted order, so the choice is reproducible.
    uid = max(sorted(by), key=lambda g: by[g])
    t = ctx.tables[up]
    name = t.names[t.ids.index(uid)] if uid in t.ids else uid
    hit = [gid[f] == uid for f in idx]
    return hit, {"id": uid, "name": name, "level": up, "share": by[uid] / total,
                 "rule": "largest share of the first explanatory variable"}


def _alone(ctx: Context, spec: dict, u: str, idx: list[int]) -> np.ndarray:
    """For each sample unit, whether it is the only one of its fixed-effect group (all False without them)."""
    fe = spec.get("fe")
    if not fe:
        return np.zeros(len(idx), dtype=bool)
    gid = ctx.group_of(fe, u)
    g = [gid[f] for f in idx]
    count: dict = {}
    for v in g:
        count[v] = count.get(v, 0) + 1
    return np.array([count[v] == 1 for v in g], dtype=bool)


def fragility(ctx: Context, u: str, d: dict, F: dict, pois: bool, cls: bool, spec: dict | None = None):
    """The largest leverage, the most influential unit (Cook's distance; for Poisson the one-step
    approximation from the weighted hat matrix) refitted away, `ctx.lahore` refitted away, and each
    province in turn. None at province level.

    With ctx.fragility_rule == "share" the Lahore row (key "lahore") is replaced by "drop": the unit
    one level up holding the largest share of x1 (spec["x"][0]) or ctx.fragility_unit, refitted away.
    """
    top = ctx.top_group or "province"
    if u == top:
        return None
    n = d["n"]
    k = d["k"]
    G = F["XtXi"]
    A = ctx.geometry[u]
    idx = [int(f) for f in d["idx"]]
    # The level a hexagon is named by: the district for Pakistan, else the finest polygon level.
    near = "district" if ctx.group_ids is None else ctx.units[1]
    dtab = ctx.tables[near]
    d_at = {v: i for i, v in enumerate(dtab.ids)}
    ptab = ctx.tables[top]
    p_at = {v: i for i, v in enumerate(ptab.ids)}
    utab = ctx.tables[u]

    def d_name(id_):
        """The name of a district-level id, or 'no <district>' for a unit outside every one."""
        j = d_at.get(id_) if id_ else None
        return f"no {ctx.unit1[near]}" if j is None else dtab.names[j]

    near_ids = A.dist if ctx.group_ids is None else ctx.group_of(near, u) if u == "hex" else None

    def nm(i):
        """The display name of sample row i; a hexagon is named by its id and its district."""
        f = idx[i]
        if u == "hex":
            return f"hexagon {utab.ids[f]} ({d_name(near_ids[f])} {ctx.unit1[near]})"
        return utab.names[f]

    def prov_name(id_):
        """The name of a top-level group id (a province for Pakistan)."""
        i = p_at.get(id_)
        return (id_ or "outside any province") if i is None else ptab.names[i]

    resid = _f64(F["resid"])[:n]
    s2 = 0.0
    if not pois:
        s2 = _seqsum(resid * resid)
        s2 /= n - k

    # Leverage h_i = x_i' G x_i, each unit's sums in the JavaScript's order (b inner, a outer).
    X = [_f64(c)[:n] for c in d["X"]]
    h = np.zeros(n)
    if F.get("absorbed"):                                       # fixed effects absorbed: 1/n_g + x~' S x~
        h = leverage(F["absorbed"])
    elif k > EXACT_K:                                           # numpy's order above the viewer's sizes
        Xa = np.array(X)
        h = np.einsum("ij,ij->j", np.asarray(G) @ Xa, Xa)
    for a in range(k if k <= EXACT_K and not F.get("absorbed") else 0):
        r = np.zeros(n)
        for b in range(k):
            r = r + G[a][b] * X[b]
        h = h + X[a] * r
    if pois:
        h = h * _f64(F["fitted"])[:n]  # weighted hat diagonal: W = mu, so h_i = mu_i x_i'(X'WX)^-1 x_i
    # A unit alone in its fixed-effect group (Islamabad, alone in its province) is fitted exactly by its own dummy:
    # h = 1, and dropping it changes no coefficient, so its Cook's D is 0. Computed, h is 1 -+ 1e-16 and the residual
    # 1e-16 of rounding, which made D anything from 0 to infinity, and named such a unit "the most influential"
    # (the viewer did; tests/parity/recording.py checks these points against a direct fit instead).
    alone = _alone(ctx, spec, u, idx) if spec is not None else np.zeros(n, dtype=bool)
    h[alone] = 1.0
    hl = h.tolist()
    e2l = (resid**2).tolist()
    sc = 1.0 if pois else s2  # Poisson resid are Pearson residuals, already scaled (dispersion 1)
    hmax, ih, dmax, id_ = -1.0, -1, -1.0, -1
    al = alone.tolist()
    for i in range(n):
        hi = hl[i]
        # Cook's D = e_i^2 h_i / (k s^2 (1 - h_i)^2); a unit with h_i = 1 is fitted exactly, D infinite.
        D = 0.0 if al[i] else _div(e2l[i] * hi, k * sc * (1 - hi) ** 2) if hi < 1 else math.inf
        if hi > hmax:
            hmax, ih = hi, i
        if D > dmax:
            dmax, id_ = D, i

    def keep_but(pred):
        """The keep mask for refit: every sample row except those pred selects."""
        return [not pred(i) for i in range(n)]

    top_ids = ctx.group_of(top, u)
    prov = [top_ids[f] for f in idx]
    provs = sorted({p for p in prov if p})
    out = {
        "lev": {"h": hmax, "name": nm(ih), "mean": k / n},  # mean leverage is trace(H)/n = k/n
        "top": {"name": nm(id_), "D": dmax, "fit": refit(ctx, d, keep_but(lambda i: i == id_), pois, cls)},
    }
    if ctx.fragility_rule == "share":
        hit, row = _share_drop(ctx, u, d, spec, idx)
        if hit is not None:
            row["nDrop"] = sum(hit)
            row["fit"] = refit(ctx, d, [not h for h in hit], pois, cls)
        out["drop"] = row
    else:
        dist = [A.dist[f] for f in idx]
        # A None lahore would match every unit outside any district.
        n_lah = 0 if ctx.lahore is None else sum(1 for x in dist if x == ctx.lahore)
        out["lahore"] = (
            {"nDrop": n_lah, "fit": refit(ctx, d, keep_but(lambda i: dist[i] == ctx.lahore), pois, cls)}
            if n_lah
            else None
        )
    return {
        **out,
        "lopo": [
            {
                "id": pid,
                "name": prov_name(pid),
                "nDrop": sum(1 for x in prov if x == pid),
                "fit": refit(ctx, d, keep_but(lambda i, pid=pid: prov[i] == pid), pois, cls),
            }
            for pid in provs
        ],
    }


# ---------------------------------------------------------------------------------------------
# Spatial-noise placebo (4039-4195)


class _Pad:
    """Neighbour lists as a padded index matrix, so a sum over each unit's neighbours is taken
    column by column: unit i's sum adds its neighbours in list order, as the JavaScript loop does."""

    def __init__(self, lists):
        """Store, for each position c up to the longest list, every unit's c-th neighbour and a mask."""
        m = len(lists)
        w = max((len(a) for a in lists), default=0)
        self.len = np.array([len(a) for a in lists], dtype=np.float64)
        self.cols = []
        for c in range(w):
            # Units with fewer than c+1 neighbours get index 0, masked out so it is never added.
            mask = np.array([len(a) > c for a in lists], dtype=bool)
            ix = np.array([a[c] if len(a) > c else 0 for a in lists], dtype=np.intp)
            self.cols.append((ix, mask))
        self.m = m

    def acc(self, start, v):
        """start[i] + v[a[0]] + v[a[1]] + ... for every unit i, left to right."""
        out = start.copy()
        for ix, mask in self.cols:
            np.add(out, v[ix], out=out, where=mask)
        return out


def _gauss(rnd, m: int) -> np.ndarray:
    """m draws of the Box-Muller normal, each taking two numbers from rnd in order."""
    u = rnd.take(2 * m).tolist()
    log, sqrt, cos, tau = math.log, math.sqrt, math.cos, 2 * math.pi   # math's, not numpy's: the viewer's digits
    # Box-Muller; a draw can be exactly 0, and log(0) is -inf
    return np.array([sqrt(-2 * log(a or 1e-12)) * cos(tau * c) for a, c in zip(u[0::2], u[1::2])])


def _ols_t(X0: list, j: int, y, n: int, cl, cls: bool, ab: dict | None = None):
    """|t| of column j in the OLS of y on X0 with column j replaced, for many replacements: by Frisch-Waugh-Lovell
    the coefficient, the residuals and every sandwich of column j are those of y and x partialled on the other
    columns (factored once), so each draw is one column, not a refit of k (with fixed effects, hundreds).
    The small-sample factors are fit_ols's, with its k. None for a column the others (nearly) determine.
    ab: fit_ols_absorbed's "absorbed" when X0 holds only the named columns, the fixed effects absorbed: the
    other columns are then the group effects and the other regressors (absorb.partial_out)."""
    if ab is not None:
        project, yt = partial_out(ab, j, y, n)
        k = ab["k"]
    else:
        W = np.column_stack([c[:n] for i, c in enumerate(X0) if i != j])
        Q, _ = np.linalg.qr(W)

        def project(x):
            """x less its projection on the other columns."""
            return x - Q @ (Q.T @ x)

        yt = project(_f64(y)[:n])
        k = len(X0)
    codes = None
    if cl is not None:
        _, codes = np.unique(np.asarray(cl[:n]), return_inverse=True)
        G = int(codes.max()) + 1

    def t_of(x):
        """|t| of x's coefficient beside the other columns, or None when x is collinear with them."""
        x = _f64(x)[:n]
        xt = project(x)
        xx = float(xt @ xt)
        if not xx > 1e-20 * float(x @ x):                     # collinear: fit_ols refuses it
            return None
        b = float(xt @ yt) / xx
        e = yt - xt * b
        if cls:
            v = float(e @ e) / (n - k) / xx
        elif codes is not None:
            sg = np.bincount(codes, weights=xt * e, minlength=G)
            v = float(sg @ sg) / xx**2 * G / (G - 1) * ((n - 1) / (n - k))
        else:
            v = float((xt * xt) @ (e * e)) / xx**2 * n / (n - k)
        return _abs_t(b, v)

    return t_of


def placebo(ctx: Context, spec: dict, u: str, d: dict, F: dict, pois: bool, cls: bool) -> list[dict]:
    """One entry per explanatory variable: {passes, bw, Ix, Inoise, R, pN, pK, p, capped}.

    After Kelly (2019): each explanatory variable in turn is replaced by spatially smooth noise
    matched to its Moran's I (neighbour passes; and, except for hexagons, a Gaussian kernel), the
    regression refitted, and p = (1 + #{|t*| >= |t|}) / (1 + R), the larger of the two families.
    """
    # Noise is drawn and smoothed over every unit at level u (allnb), then read off at the sample (nb).
    allnb = ctx.geometry[u].contiguity
    fs_n = len(allnb)
    idx = np.asarray(d["idx"], dtype=np.intp)
    pos = {int(f): j for j, f in enumerate(idx.tolist())}  # table row -> sample row
    nb = [[pos[g] for g in allnb[f] if g in pos] for f in idx.tolist()]
    rnd = mulberry32(spec["seed"] + 2)  # seed+1 is Moran's permutations; +2 keeps the streams apart

    pad_all = _Pad(allnb)
    deg1 = pad_all.len + 1
    pad_nb = _Pad(nb)
    has_nb = pad_nb.len > 0
    nb_len = pad_nb.len[has_nb]
    s0 = int(np.count_nonzero(has_nb))  # S0 of a row-standardised W: one per unit with a neighbour

    def smooth(z):
        """One pass: each unit becomes the mean of itself and its neighbours."""
        return pad_all.acc(z, z) / deg1

    def moran_i(v):
        """Moran's I with row-standardised contiguity weights among the sample units."""
        v = _f64(v)
        n_ = len(v)
        m = _seqsum(v)
        m /= n_
        zc = v - m
        den = _seqsum(zc * zc)
        lag = pad_nb.acc(np.zeros(n_), zc)
        num = _seqsum((zc[has_nb] * lag[has_nb]) / nb_len)
        # `S0 && den ? ... : 0`: a NaN denominator is falsy in JavaScript.
        return ((n_ / s0) * num) / den if (s0 and den and not math.isnan(den)) else 0

    def draw(passes):
        """Neighbour-family noise: white noise over every unit, smoothed `passes` times."""
        z = _gauss(rnd, fs_n)
        for _ in range(passes):
            z = smooth(z)
        return z[idx]

    # Moran's I of noise after each number of passes, averaged over 12 draws.
    curve = [0.0] * (MAX_PASSES + 1)
    for _ in range(12):
        z = _gauss(rnd, fs_n)
        for s in range(MAX_PASSES + 1):
            if s:
                z = smooth(z)
            curve[s] += moran_i(z[idx]) / 12

    # Kernel family (not for hexagons): the kernel matrix for one bandwidth, row-normalised.
    kernel_ok = u != "hex"
    n = d["n"]
    km = ctx.km
    if kernel_ok:
        cen = ctx.geometry[u].centroids
        lon = np.array([cen[f][0] for f in idx.tolist()], dtype=np.float64)
        lat = np.array([cen[f][1] for f in idx.tolist()], dtype=np.float64)
        # Equirectangular distance in km: longitude shrunk by cos of the mean latitude (pi/360 = half deg->rad).
        DY = (lat[:, None] - lat[None, :]) * km
        DX = (lon[:, None] - lon[None, :]) * km * np.cos((lat[:, None] + lat[None, :]) * (math.pi / 360))
        Q = -(DX * DX + DY * DY)

    def kmat(bw):
        """Gaussian kernel exp(-d^2 / 2 bw^2), each row divided by its (left-to-right) sum."""
        K = np.exp(Q / (2 * bw * bw))
        w = np.add.accumulate(K, axis=1)[:, -1]
        return K / w[:, None]

    def kdraw(K):
        """Kernel-family noise: K times white noise over the sample units."""
        z = _gauss(rnd, n)
        return np.add.accumulate(K * z[None, :], axis=1)[:, -1]

    kcurve = None
    if kernel_ok:
        kcurve = []
        for bw in BWS:
            K = kmat(bw)
            Ik = 0.0
            for _ in range(8):
                Ik += moran_i(kdraw(K)) / 8
            kcurve.append(Ik)

    y, off, cl = d["y"], d.get("off"), d.get("cl")
    X0 = [_f64(c) for c in d["X"]]

    def run(j, gen):
        """Replace column j by gen() placebo_r times; R fits that succeeded and the placebo p."""
        V0 = F["Vc"] if cls else F["Vr"]
        t0 = _abs_t(F["beta"][j], V0[j][j])
        hits = 0
        R = 0
        ols_t = None if pois else _ols_t(X0, j, y, n, cl, cls, F.get("absorbed"))
        for _ in range(ctx.placebo_r):
            if ols_t is not None:
                t = ols_t(gen())
                if t is None:
                    continue
                R += 1
                if t >= t0 - 1e-12:
                    hits += 1
                continue
            X = list(X0)
            X[j] = gen()
            G = fit_poisson(X, y, off, n, cl)
            if "error" in G:
                continue
            V = G["Vc"] if cls else G["Vr"]
            t = _abs_t(G["beta"][j], V[j][j])
            R += 1
            if t >= t0 - 1e-12:  # the tolerance counts a tie with the real |t| as a hit despite rounding
                hits += 1
        return {"R": R, "p": (hits + 1) / (R + 1) if R else None}

    out = []
    for xi in range(len(spec["x"])):
        j = 1 + xi  # X columns: [const, x..., c..., FE dummies] (no dummies when absorbed)
        Ix = moran_i(X0[j])
        # The number of passes (and below, the bandwidth) whose noise I is closest to the variable's.
        passes = 0
        for s in range(1, MAX_PASSES + 1):
            if abs(curve[s] - Ix) < abs(curve[passes] - Ix):
                passes = s
        nbr = run(j, lambda p=passes: draw(p))
        ker = None
        bw = None
        if kernel_ok:
            b = 0
            for q in range(1, len(BWS)):
                if abs(kcurve[q] - Ix) < abs(kcurve[b] - Ix):
                    b = q
            bw = BWS[b]
            K = kmat(bw)
            ker = run(j, lambda K=K: kdraw(K))
        ps = [x for x in (nbr["p"], ker["p"] if ker else None) if x is not None]
        out.append(
            {
                "passes": passes,
                "bw": bw,
                "Ix": Ix,
                "Inoise": curve[passes],
                "R": nbr["R"],
                "pN": nbr["p"],
                "pK": ker["p"] if ker else None,
                "p": max(ps) if ps else None,  # the more conservative family
                # Even the smoothest noise has a lower I than the variable, so the match falls short.
                "capped": passes == MAX_PASSES and Ix > curve[MAX_PASSES],
            }
        )
    return out
