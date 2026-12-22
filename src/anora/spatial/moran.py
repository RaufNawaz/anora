"""Moran's I of the residuals and the neighbour lists it uses (viewer_index.html 3760-3920).

Row-standardised weights among the units in the fit:
I = (n / S0) * sum_i z_i * mean_{j in N(i)} z_j / sum_i z_i^2, with z the centred residuals and S0
the number of units with a neighbour (isolates keep a zero row, as spdep's zero.policy = TRUE).

OLS: the Cliff-Ord test for regression residuals (spdep::lm.morantest), with A = W,
H = X(X'X)^-1 X', M = I - H and every trace computed sparsely:
  E[I] = (n/S0) tr(MA) / (n-k)
  Var[I] = (n/S0)^2 [tr(MAMA') + tr(MAMA) + tr(MA)^2] / ((n-k)(n-k+2)) - E[I]^2
and a two-sided normal p. Poisson (Pearson residuals): the permutation distribution, two-sided
about its own mean, which is the E[I] reported.

Every sum is taken in the JavaScript's order. Sums over a unit's neighbours are vectorised slot by
slot over a padded neighbour table (slot t of every unit is added in one step, so each unit still
adds its neighbours in list order), and sums over units use `numpy.add.accumulate`, which adds
left to right. The permutation statistics are therefore bit-identical to the viewer's, which the
permutation p-value (a count of comparisons) needs.
"""
import math

import numpy as np
from scipy.stats import norm

from anora.stats.linalg import _seqsum, mm
from anora.stats.rng import mulberry32, shuffle


def _f(x) -> float:
    """A NumPy scalar as a Python float."""
    return float(x)


def _js_max(a: float, b: float) -> float:
    """Math.max(a, b): NaN if either is NaN."""
    if math.isnan(a) or math.isnan(b):
        return math.nan
    return max(a, b)


def neighbours(ctx, spec, u, idx) -> dict:
    """The neighbour lists among the units in the fit: {"nb": [[j, ...], ...], "w": description}.

    nb[i] holds positions in idx (not table indices). Contiguity (H3 ring-1 for hexagons) unless the
    specification asks for k-nearest-neighbour weights at a polygon level; then the k nearest
    centroids, distance on longitude scaled by cos(30 degrees) (by the cosine of the sample's mean
    latitude when ctx.knn_mean_lat), ties broken by position; weights "dist" at a polygon level asks
    for a distance band instead (distance_band(): spec["d"] km, else least_band() of the whole level).
    """
    n = len(idx)
    pos = {f: j for j, f in enumerate(idx)}
    if u != "hex" and spec.get("weights") == "dist":
        # the band of the whole level (GeoDa's), so it does not move with which units have a value
        cents = ctx.geometry[u].centroids
        return distance_band([cents[f] for f in idx], spec.get("d") or least_band(cents))
    if u == "hex" or spec.get("weights") != "knn":
        allnb = ctx.geometry[u].contiguity
        return {
            "nb": [[pos[g] for g in allnb[f] if g in pos] for f in idx],
            "w": "H3 ring-1 neighbours" if u == "hex" else "contiguity (shared boundary point)",
        }
    kk = spec.get("k")
    if not kk or (isinstance(kk, float) and math.isnan(kk)):
        kk = 6  # the viewer's default k
    k = max(1, min(kk, n - 1))  # a unit can have at most n - 1 others
    coords = ctx.geometry[u].centroids
    C = [coords[f] for f in idx]
    cl = math.cos(math.pi / 6)  # cos(30 deg): the viewer's fixed scale, about Pakistan's mean latitude
    if ctx.knn_mean_lat and C:
        cl = math.cos(math.radians(sum(c[1] for c in C) / len(C)))
    nb: list[list[int]] = [[] for _ in C]
    X = np.asarray(C, dtype=np.float64).reshape(-1, 2)
    for i in range(len(C) if len(C) > 1 else 0):     # one unit has no other to be near
        with np.errstate(invalid="ignore"):          # a degenerate polygon's inf centroid: inf - inf
            dx = (X[i, 0] - X[:, 0]) * cl
            dy = X[i, 1] - X[:, 1]
            d = dx * dx + dy * dy                    # squared, no sqrt or hypot: equal distances stay tied
        d[i] = np.inf
        cand = np.flatnonzero(~(d > np.partition(d, k - 1)[k - 1]))   # ascending j; NaN kept, as the old sort did
        cand = cand[cand != i]                       # never itself, even when every other distance is inf
        nb[i] = sorted(cand[np.argsort(d[cand], kind="stable")[:k]].tolist())   # by distance, then by j
    return {"nb": nb, "w": f"{k} nearest centroids"}


EARTH_KM = 6371.0   # haversine's radius, as GWR's distances (anora.stats.gwr)
MAX_BAND = 100   # the most neighbours a distance band may give a unit on average: past it, a few remote units set
                 # a band that links everything to hundreds of others (and permutations crawl)


def _sphere(C) -> tuple[np.ndarray, np.ndarray]:
    """Centroids (lon, lat in degrees) as points on the unit sphere, and which are finite (a degenerate polygon's are
    not): a chord between two points grows with the arc, so a k-d tree on them searches great-circle distances."""
    X = np.radians(np.asarray(C, dtype=np.float64).reshape(-1, 2))
    P = np.column_stack([np.cos(X[:, 1]) * np.cos(X[:, 0]), np.cos(X[:, 1]) * np.sin(X[:, 0]), np.sin(X[:, 1])])
    return P, np.isfinite(P).all(axis=1)


def least_band(C) -> float:
    """The largest distance (km) from a centroid to its nearest other: the least band that leaves no unit without a
    neighbour (GeoDa's default distance band). 0 with fewer than 2 finite centroids."""
    from scipy.spatial import cKDTree
    P, ok = _sphere(C)
    P = P[ok]
    if len(P) < 2:
        return 0.0
    chord = cKDTree(P).query(P, k=2)[0][:, 1].max()
    return 2 * EARTH_KM * float(np.arcsin(min(chord / 2, 1.0)))


def adjacency(nb):
    """The neighbour lists nb as a sparse n x n matrix: 1 where j is among i's neighbours (listed twice: still 1)."""
    from scipy.sparse import csr_matrix
    card = np.array([len(x) for x in nb], dtype=np.int64)
    cols = np.fromiter((j for x in nb for j in x), dtype=np.int64, count=int(card.sum()))
    A = csr_matrix((np.ones(len(cols)), (np.repeat(np.arange(len(nb)), card), cols)), shape=(len(nb), len(nb)))
    A.data[:] = 1
    return A


def distance_band(C, d: float | None = None) -> dict:
    """Each centroid's neighbours within d km (great-circle, haversine with R = 6371 as GWR's distances; spdep's
    dnearneigh(coords, 0, d, longlat = TRUE), GeoDa's distance band; spdep measures on the WGS84 ellipsoid, so a pair
    within about 0.3% of d can fall the other side): {"nb", "w", "d"}. d None: least_band(C). A centroid that is not
    finite has no neighbours. ValueError when the band would give units over MAX_BAND neighbours on average."""
    from scipy.spatial import cKDTree
    P, ok = _sphere(C)
    at = np.flatnonzero(ok)
    nb: list[list[int]] = [[] for _ in P]
    d = least_band(C) if d is None else d
    if len(at) < 2:
        return {"nb": nb, "w": "no other centroid", "d": 0.0}
    tree = cKDTree(P[at])
    r = 2 * np.sin(min(d / (2 * EARTH_KM), np.pi / 2)) * (1 + 1e-12)   # a hair over: the nearest pair stays in at default
    if (links := int(tree.query_ball_point(P[at], r, return_length=True).sum()) - len(at)) > MAX_BAND * len(at):
        raise ValueError(f"within {d:,.0f} km the units would have {links / len(at):,.0f} neighbours each on average "
                         f"(a few remote units set the band): use contiguity or nearest centroids")
    for i, js in zip(at, tree.query_ball_point(P[at], r), strict=True):
        nb[i] = sorted(int(at[j]) for j in js if at[j] != i)
    far = f"{d:,.0f} km" if d >= 1 else f"{d * 1000:,.0f} m"
    return {"nb": nb, "w": f"centroids within {far}", "d": float(d)}


class _Padded:
    """Neighbour lists as a padded table: rows[:, t] is each unit's t-th neighbour (0 when absent)."""

    def __init__(self, lists, n):
        """Pad the lists to the largest degree; deg holds each unit's number of neighbours."""
        self.deg = np.array([len(a) for a in lists], dtype=np.int64)
        width = int(self.deg.max()) if n else 0
        self.rows = np.zeros((n, width), dtype=np.intp)
        for i, a in enumerate(lists):
            if a:
                self.rows[i, : len(a)] = a
        self.slots = [np.nonzero(self.deg > t)[0] for t in range(width)]  # units with a t-th neighbour
        self.has = np.nonzero(self.deg > 0)[0]  # units with any neighbour (non-isolates)

    def sums(self, v) -> np.ndarray:
        """For each unit, 0 + v[a[0]] + v[a[1]] + ... in list order."""
        out = np.zeros(len(self.deg), dtype=np.float64)
        for t, rows in enumerate(self.slots):
            out[rows] += v[self.rows[rows, t]]
        return out


def _transpose(nb, n):
    """For each j, the units i with j in nb[i], ascending in i (the order lagCols adds them in)."""
    src = [[] for _ in range(n)]
    for i in range(n):
        for j in nb[i]:
            src[j].append(i)
    return src


def lag_cols(nb, cols, n, transpose) -> list[np.ndarray]:
    """W applied to each column (the spatial lag, Wx), or its transpose (W'x) when transpose is True.

    W is row-standardised over nb; a unit without neighbours has a zero row.
    """
    deg = np.array([len(a) for a in nb], dtype=np.float64)
    out = []
    if transpose:
        # o[j] += c[i] / len(nb[i]) for i ascending: per j, a left-to-right sum over its sources.
        P = _Padded(_transpose(nb, n), n)
        for c in cols:
            c = np.asarray(c, dtype=np.float64)[:n]
            v = np.zeros(n, dtype=np.float64)
            m = deg > 0
            v[m] = c[m] / deg[m]
            out.append(P.sums(v))
    else:
        P = _Padded(nb, n)
        for c in cols:
            c = np.asarray(c, dtype=np.float64)[:n]
            o = np.zeros(n, dtype=np.float64)
            o[P.has] = P.sums(c)[P.has] / deg[P.has]
            out.append(o)
    return out


def _cross(A, B):
    """A'B for lists of columns: [[dot(a, b) for b in B] for a in A] (numpy's order of additions: it feeds
    only the analytic moments, held to 1e-9, never a permutation count)."""
    Am = np.array(A, dtype=np.float64).reshape(len(A), -1)
    Bm = np.array(B, dtype=np.float64).reshape(len(B), -1)
    return (Am @ Bm.T).tolist()


def _tr_prod(P, Q) -> float:
    """trace(PQ) of two square matrices, summed over a then b."""
    Pm = np.array(P, dtype=np.float64)
    Qm = np.array(Q, dtype=np.float64)
    return _seqsum((Pm * Qm.T).ravel())


def _moran_padded(P, z, zz, n, s0, p=None) -> float:
    """moran_i on a prebuilt _Padded table, so permutations reuse it; zz is unchanged by permuting."""
    zp = z if p is None else z[p]
    lsum = P.sums(zp)
    has = P.has
    s = _seqsum((zp[has] * lsum[has]) / P.deg[has])
    with np.errstate(all="ignore"):
        return _f(((np.float64(n) / s0) * s) / np.float64(zz))


def moran_i(nb, z, zz, s0, p=None) -> float:
    """Moran's I of the centred vector z under row-standardised weights nb (moranOf's `I`).

    z must already be centred (z = e - mean(e)) and zz = sum z_i^2 summed left to right; s0 is the
    number of units with at least one neighbour. With a permutation p (an integer array), the
    statistic of z permuted, z[p[i]] in place of z[i]. Isolates contribute nothing. Summation follows
    the JavaScript exactly, so permutation counts built on it match the viewer's. Note that the
    placebo's own `moranI` (viewer line 4076) centres inside its loop and sums differently; it is
    not this function.
    """
    z = np.asarray(z, dtype=np.float64)
    n = len(z)
    if p is not None:
        p = np.asarray(p, dtype=np.intp)
    return _moran_padded(_Padded(nb, n), z, zz, n, s0, p)


def _hat_traces_absorbed(nb, n: int, ab: dict):
    """moran_of's traces of products with the hat matrix H, for a fit with its fixed effects absorbed:
    (tr(MA), tr(HAA'), tr(HA'A), tr(HAA), tr(GP G P'), tr(GP GP)) with G and P as moran_of's.

    H is the projection on the group indicators plus that on the demeaned regressors X~, which is Z G Z' with
    Z = [each group's indicator / sqrt(its size), X~] and G = blockdiag(I, S): the dummy fit's H, written with
    columns that are sparse but for X~'s few. So moran_of's k x k traces are computed as sparse products, with
    no n x G dense matrix (at 160,000 hexagons and 700 districts, 900 MB and minutes of products)."""
    import scipy.sparse as sp
    grp, Xt, S = ab["groups"], ab["Xt"], ab["S"]
    deg = np.array([len(a) for a in nb], dtype=np.float64)
    rows = np.repeat(np.arange(n), deg.astype(np.intp))
    cols = np.fromiter((j for a in nb for j in a), dtype=np.intp, count=len(rows))
    W = sp.csr_matrix((1 / deg[rows], (rows, cols)), shape=(n, n))      # row-standardised, as lag_cols
    D = sp.csr_matrix((1 / np.sqrt(grp.size[grp.g]), (np.arange(n), grp.g)), shape=(n, grp.G))
    Z = sp.hstack([D, sp.csr_matrix(Xt)]).tocsr()
    Gi = sp.block_diag([sp.identity(grp.G), sp.csr_matrix(S)]).tocsr()
    AZ, AtZ = (W @ Z).tocsr(), (W.T @ Z).tocsr()
    Pm = (Z.T @ AZ).tocsr()                                               # X'AX
    GP = (Gi @ Pm).tocsr()

    def tr(P, Q) -> float:
        """trace(PQ) of two sparse square matrices."""
        return float(P.multiply(Q.T).sum())

    return (-float(GP.diagonal().sum()), tr(Gi, AtZ.T @ AtZ), tr(Gi, AZ.T @ AZ), tr(Gi, AtZ.T @ AZ),
            tr(GP, Gi @ Pm.T), tr(GP, GP))


def moran_of(ctx, spec, u, idx, e, X):
    """Moran's I of the residuals e on the units idx, with its expectation, variance, z and p.

    X = {"cols": regressor columns, "XtXi": (X'X)^-1} gives the analytic Cliff-Ord moments (OLS), as does
    X = {"absorbed": fit_ols_absorbed's "absorbed"} for an OLS with its fixed effects absorbed;
    X = None gives the permutation distribution of spec["mperms"] shuffles seeded spec["seed"] + 1
    (Poisson). Returns None when no unit has a neighbour.
    """
    n = len(idx)
    nbw = neighbours(ctx, spec, u, idx)
    nb, w = nbw["nb"], nbw["w"]
    iso = sum(1 for a in nb if not a)
    S0 = n - iso
    if not S0:
        return None
    e = np.asarray(e, dtype=np.float64)[:n]
    with np.errstate(all="ignore"):
        m = np.float64(_seqsum(e)) / n
    z = e - m
    zz = _seqsum(z * z)
    P = _Padded(nb, n)
    I0 = _moran_padded(P, z, zz, n, S0)

    if X is not None and X.get("absorbed") is not None:  # fixed effects absorbed (anora.stats.absorb)
        k = X["absorbed"]["k"]
        trMA, trHAAt, trHAtA, trHAA, GPGPt, GPGP = _hat_traces_absorbed(nb, n, X["absorbed"])
    elif X is not None and X.get("XtXi") is not None:  # JS `X && X.XtXi`: any array is truthy
        cols = [np.asarray(c, dtype=np.float64)[:n] for c in X["cols"]]
        k = len(cols)
        G = X["XtXi"]
        AX = lag_cols(nb, cols, n, False)
        AtX = lag_cols(nb, cols, n, True)
        Pm = _cross(cols, AX)  # X'AX
        GP = mm(G, Pm)
        tr = 0
        for a, r in enumerate(GP):
            tr = tr + r[a]
        # tr(MA) = tr(A) - tr(HA) = -tr((X'X)^-1 X'AX): A has a zero diagonal (no unit neighbours itself).
        trMA = -tr
        # Each trace of a product with H = X G X' is reduced to a k x k trace via tr(XGX'Q) = tr(G X'QX).
        trHAAt = _tr_prod(G, _cross(AtX, AtX))
        trHAtA = _tr_prod(G, _cross(AX, AX))
        trHAA = _tr_prod(G, _cross(AtX, AX))
        Pt = [[r[b] for r in Pm] for b in range(len(Pm[0]))]
        GPGPt = _tr_prod(GP, mm(G, Pt))
        GPGP = _tr_prod(GP, GP)
    if X is not None and (X.get("absorbed") is not None or X.get("XtXi") is not None):
        sets = [set(a) for a in nb]
        trAAt = 0.0
        trAA = 0.0
        # Sparse traces: tr(AA') = sum_i sum_j a_ij^2 = sum_i 1/deg_i; tr(AA) sums a_ij a_ji over mutual pairs.
        for i in range(n):
            a = nb[i]
            if not a:
                continue
            trAAt += 1 / len(a)
            for j in a:
                if i in sets[j]:
                    trAA += 1 / (len(a) * len(nb[j]))
        # Expanding M = I - H: tr(MAMA') and tr(MAMA), using tr(HA'HA) etc. computed above.
        trMAMAt = trAAt - trHAAt - trHAtA + GPGPt
        trMAMA = trAA - 2 * trHAA + GPGP
        with np.errstate(all="ignore"):
            c = np.float64(n) / S0
            EI = (c * trMA) / np.float64(n - k)
            VI = (c * c * (trMAMAt + trMAMA + trMA * trMA)) / np.float64((n - k) * (n - k + 2)) - EI * EI
        EI, VI = _f(EI), _f(VI)
        # A variance at rounding level (every unit neighbours every other) is no variance.
        if not (VI > 1e-12 * _js_max(1.0, EI * EI)):
            return {"I": I0, "EI": EI, "VI": None, "z": None, "p": None, "iso": iso, "w": w, "n": n,
                    "method": "analytic"}
        zI = (I0 - EI) / math.sqrt(VI)
        return {
            "I": I0,
            "EI": EI,
            "VI": VI,
            "z": zI,
            "p": float(2 * norm.cdf(-abs(zI), 0, 1)),
            "iso": iso,
            "w": w,
            "n": n,
            "method": "analytic",
        }

    R = spec["mperms"]
    rnd = mulberry32(spec["seed"] + 1)  # +1: a stream apart from corr_perm's (seed) and the placebo's (+2)
    p = list(range(n))
    sims = []
    for _ in range(R):
        shuffle(p, rnd)
        sims.append(_moran_padded(P, z, zz, n, S0, np.asarray(p, dtype=np.intp)))
    ms = 0.0
    for s in sims:
        ms += s
    with np.errstate(all="ignore"):
        ms = _f(np.float64(ms) / R)
        vs = 0.0
        for s in sims:
            d = s - ms
            vs += d * d
        sd = _f(np.sqrt(np.float64(vs) / np.float64(R - 1)))
        dev = abs(I0 - ms)
        # Two-sided about the permutation mean; 1e-12 counts a rounding-level tie as at least as extreme.
        larger = sum(1 for s in sims if abs(s - ms) >= dev - 1e-12)
        zval = _f(np.float64(I0 - ms) / np.float64(sd))
    return {
        "I": I0,
        "EI": ms,
        "VI": sd * sd,
        "z": zval,
        "p": (larger + 1) / (R + 1),
        "iso": iso,
        "w": w,
        "n": n,
        "method": "permutation",
    }
