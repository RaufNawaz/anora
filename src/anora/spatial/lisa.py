"""Local Moran's I (Anselin 1995): where a variable's high or low values sit beside each other.

Row-standardised weights among the units with a value. With z the centred values and m2 = sum(z^2) / n,
    I_i = z_i * mean_{j in N(i)} z_j / m2              (spdep::localmoran; esda.Moran_Local)
and each unit's quadrant from the signs of z_i and its spatial lag: HH and LL are clusters of like values,
HL and LH are units unlike their neighbours. A unit with no neighbour in the sample is an isolate (no I).

Significance by conditional permutation, as GeoDa and PySAL compute it: z_i held fixed, its neighbours'
values redrawn from the other n - 1 units, the same draws for every unit (one table of perms rows). The
pseudo p-value is folded: (min(#{I* >= I}, #{I* <= I}) + 1) / (perms + 1), a draw equal to I counted in
both tails (esda's p_sim counts it in one only, which gives p = 1/(perms + 1) to a unit at the mean or one
whose neighbours are all the other units, and too small a p to discrete data). Every unit is a test, so the
p-values are adjusted for multiplicity (Benjamini-Hochberg by default; Anselin 2019 discusses why the raw
0.05 overstates clusters). The smallest pseudo p-value is 1 / (perms + 1).

Getis-Ord Gi* (Getis and Ord 1992; Ord and Getis 1995), the hot-spot statistic: binary weights that
include the unit itself, W_i = k_i + 1 = S1_i, and
    Gi*_i = (sum_{j in N(i) + i} x_j - xbar W_i) / (S sqrt((n S1_i - W_i^2) / (n - 1)))
with xbar and S = sqrt(sum x^2 / n - xbar^2) over all n units. Gi* is a z-score; its two-sided normal p is
adjusted across the units as above. Positive and significant: a hot spot; negative: a cold spot.

Local Geary (Anselin 2019): with z standardised by the population standard deviation and row-standardised weights,
    c_i = sum_{j in N(i)} w_ij (z_i - z_j)^2                    (esda.Geary_Local; GeoDa)
small where a unit is like its neighbours. The global Geary's C = (n - 1) sum_ij w_ij (x_i - x_j)^2 /
(2 S0 sum (x - xbar)^2) with the same weights (esda.Geary, transformation "r") is 1 when neighbours are no more
alike than any two units and below 1 when they are. Its pseudo p comes from the same conditional permutations, folded as
above. A significant unit with c_i below the mean of c is positive association, labelled as GeoDa does: HH
(z_i and its neighbours' mean both above 0), LL (both below) or OP (other positive); above the mean it is NEG.

Descriptive: a cluster says where similar values are near each other, not why.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.spatial import cKDTree
from scipy.stats import false_discovery_control, norm

ADJUST = ("fdr", "bonferroni", "none")
QUADRANTS = ("HH", "LL", "HL", "LH")


def local_moran(x, nb: list[list[int]], perms: int = 999, seed: int = 1, alpha: float = 0.05,
                adjust: str = "fdr") -> dict:
    """x: n values (no missing); nb[i]: positions of unit i's neighbours. Returns arrays of length n:
    I, lag (the mean of the neighbours' centred values), p, p_adj (NaN for isolates), quadrant and
    cluster (the quadrant where p_adj <= alpha, "ns" where not, "isolate" without neighbours)."""
    if adjust not in ADJUST:
        raise ValueError(f"no adjustment {adjust!r}; the adjustments are {', '.join(ADJUST)}")
    if not isinstance(perms, int) or not 99 <= perms <= 99999:
        raise ValueError("perms: a whole number from 99 to 99999")
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    z = x - x.mean()
    m2 = float(z @ z) / n
    deg = np.array([len(a) for a in nb])
    has = deg > 0
    lag = np.array([z[a].mean() if len(a) else np.nan for a in nb])
    I = z * lag / m2 if m2 > 0 else np.full(n, np.nan)
    quad = np.where(~has, None, np.where(z >= 0, np.where(lag >= 0, "HH", "HL"), np.where(lag < 0, "LL", "LH")))
    p = _pseudo_p(I, deg, perms, seed, lambda i, j: z[i] * z[j].mean(axis=1) / m2) if m2 > 0 else np.full(n, np.nan)
    p_adj, ok = _adjusted(p, adjust)
    cluster = np.where(~has, "isolate", np.where(ok & (p_adj <= alpha), quad, "ns"))
    return {"I": I, "lag": lag, "p": p, "p_adj": p_adj, "quadrant": quad, "cluster": cluster}


def local_moran_bv(x, y, nb: list[list[int]], perms: int = 999, seed: int = 1, alpha: float = 0.05,
                   adjust: str = "fdr") -> dict:
    """Bivariate local Moran's I (Anselin, Syabri and Smirnov 2002; esda's Moran_Local_BV): each unit's standardised
    x times its neighbours' mean standardised y, with the same conditional-permutation p (the neighbours' y redrawn,
    x_i held). esda scales I by (n - 1) / n; the clusters and p are the same. Returns the arrays of local_moran, with
    lag the neighbours' mean standardised y, and the global I (sum x_i lag_i over the units with neighbours, divided
    by their number: esda's Moran_BV with row-standardised weights)."""
    if adjust not in ADJUST:
        raise ValueError(f"no adjustment {adjust!r}; the adjustments are {', '.join(ADJUST)}")
    if not isinstance(perms, int) or not 99 <= perms <= 99999:
        raise ValueError("perms: a whole number from 99 to 99999")
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n = len(x)
    sx, sy = x.std(), y.std()
    ok_sd = sx > 0 and sy > 0
    zx = (x - x.mean()) / sx if sx > 0 else np.zeros(n)
    zy = (y - y.mean()) / sy if sy > 0 else np.zeros(n)
    deg = np.array([len(a) for a in nb])
    has = deg > 0
    lag = np.array([zy[a].mean() if len(a) else np.nan for a in nb])
    I = zx * lag if ok_sd else np.full(n, np.nan)
    quad = np.where(~has, None, np.where(zx >= 0, np.where(lag >= 0, "HH", "HL"), np.where(lag < 0, "LL", "LH")))
    p = _pseudo_p(I, deg, perms, seed, lambda i, j: zx[i] * zy[j].mean(axis=1)) if ok_sd else np.full(n, np.nan)
    p_adj, ok = _adjusted(p, adjust)
    cluster = np.where(~has, "isolate", np.where(ok & (p_adj <= alpha), quad, "ns"))
    s0 = int(has.sum())
    glob = float(np.nansum(I)) / s0 if s0 and ok_sd else float("nan")
    return {"I": I, "lag": lag, "p": p, "p_adj": p_adj, "quadrant": quad, "cluster": cluster, "global_I": glob}


def _pseudo_p(stat, deg, perms: int, seed: int, sim_of):
    """Folded conditional-permutation pseudo p of each unit's stat: unit i's neighbours redrawn from the other
    n - 1 units, one shared table of draws; sim_of(i, j) gives the perms simulated values from drawn positions j."""
    n = len(stat)
    p = np.full(n, np.nan)
    kmax = int(deg.max()) if n else 0
    if not kmax or kmax >= n:
        return p
    rng = np.random.default_rng(seed)
    draws = np.stack([rng.choice(n - 1, kmax, replace=False) for _ in range(perms)])       # perms x kmax
    for i in np.nonzero(deg > 0)[0]:
        j = draws[:, : deg[i]]
        j = j + (j >= i)                                         # skip unit i itself
        sim = sim_of(i, j)
        tol = 1e-12 * max(1.0, abs(stat[i]))             # a draw equal to what is seen counts in both tails
        ge, le = int((sim >= stat[i] - tol).sum()), int((sim <= stat[i] + tol).sum())
        p[i] = (min(ge, le) + 1) / (perms + 1)
    return p


def local_geary(x, nb: list[list[int]], perms: int = 999, seed: int = 1, alpha: float = 0.05,
                adjust: str = "fdr") -> dict:
    """Local Geary c of each unit (NaN for isolates), its lag (the neighbours' mean standardised value), pseudo p,
    p_adj and cluster: HH, LL, OP (other positive), NEG, ns or isolate."""
    if adjust not in ADJUST:
        raise ValueError(f"no adjustment {adjust!r}; the adjustments are {', '.join(ADJUST)}")
    if not isinstance(perms, int) or not 99 <= perms <= 99999:
        raise ValueError("perms: a whole number from 99 to 99999")
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    sd = x.std()
    z = (x - x.mean()) / sd if sd > 0 else np.zeros(n)
    deg = np.array([len(a) for a in nb])
    has = deg > 0
    c = np.array([((z[i] - z[a]) ** 2).mean() if len(a) else np.nan for i, a in enumerate(nb)])
    lag = np.array([z[a].mean() if len(a) else np.nan for a in nb])
    p = (_pseudo_p(c, deg, perms, seed, lambda i, j: ((z[i] - z[j]) ** 2).mean(axis=1)) if sd > 0
         else np.full(n, np.nan))
    p_adj, ok = _adjusted(p, adjust)
    sig = ok & (p_adj <= alpha)
    mean_c = np.nanmean(c) if has.any() else np.nan
    with np.errstate(invalid="ignore"):
        pos = c < mean_c
        kind = np.where(pos, np.where((z > 0) & (lag > 0), "HH", np.where((z < 0) & (lag < 0), "LL", "OP")), "NEG")
    cluster = np.where(~has, "isolate", np.where(sig, kind, "ns"))
    S0 = float(has.sum())                                             # row-standardised: each row sums to 1
    C = float((n - 1) * np.nansum(c) / (2 * S0 * n)) if S0 and sd > 0 else float("nan")       # sum z^2 = n
    return {"c": c, "lag": lag, "p": p, "p_adj": p_adj, "cluster": cluster, "C": C}


def local_geary_mv(X, nb: list[list[int]], perms: int = 999, seed: int = 1, alpha: float = 0.05,
                   adjust: str = "fdr") -> dict:
    """Multivariate local Geary c (Anselin 2019; GeoDa 1.22, esda's Geary_Local_MV) of the columns of X (n x k, each
    standardised): per unit the mean over the variables of its mean squared difference from its neighbours, with a
    folded conditional-permutation pseudo p (whole rows of X drawn together). cluster: "POS" (significant and below
    the mean c: like its neighbours on the variables together), "NEG" (significant and above), "ns" or "isolate"."""
    if adjust not in ADJUST:
        raise ValueError(f"no adjustment {adjust!r}; the adjustments are {', '.join(ADJUST)}")
    if not isinstance(perms, int) or not 99 <= perms <= 99999:
        raise ValueError("perms: a whole number from 99 to 99999")
    X = np.asarray(X, dtype=np.float64)
    sd = X.std(axis=0)
    if (sd == 0).any():
        raise ValueError("a variable has the same value in every unit")
    Z = (X - X.mean(axis=0)) / sd
    deg = np.array([len(a) for a in nb])
    has = deg > 0
    c = np.array([((Z[i] - Z[a]) ** 2).mean() if len(a) else np.nan for i, a in enumerate(nb)])
    p = _pseudo_p(c, deg, perms, seed, lambda i, j: ((Z[i] - Z[j]) ** 2).mean(axis=(1, 2)))
    p_adj, ok = _adjusted(p, adjust)
    sig = ok & (p_adj <= alpha)
    with np.errstate(invalid="ignore"):
        kind = np.where(c < (np.nanmean(c) if has.any() else np.nan), "POS", "NEG")
    return {"c": c, "p": p, "p_adj": p_adj, "cluster": np.where(~has, "isolate", np.where(sig, kind, "ns"))}


def neighbor_match(X, nb: list[list[int]], alpha: float = 0.05, adjust: str = "fdr") -> dict:
    """Anselin and Li's (2020) local neighbor match test (GeoDa's Local Neighbor Match Test, pygeoda's
    neighbor_match_test): for each unit, how many of its k nearest neighbours on the map (nb) are also among its k
    nearest in the variables (the columns of X, standardised, Euclidean distance). prob is GeoDa's probability of
    exactly that many matches when the k attribute neighbours are any k of the other n - 1 units, C(k, v)
    C(n - 1 - k, k - v) / C(n - 1, k); p is the tail, that many or more, adjusted. Units with no match get none.
    cluster: "match" (p_adj <= alpha), "ns", "none" (no match) or "isolate"."""
    from scipy.stats import hypergeom
    if adjust not in ADJUST:
        raise ValueError(f"no adjustment {adjust!r}; the adjustments are {', '.join(ADJUST)}")
    X = np.asarray(X, dtype=np.float64).reshape(len(nb), -1)
    n = len(X)
    sd = X.std(axis=0, ddof=1)
    if n < 3 or (sd == 0).any():
        raise ValueError("a variable has the same value in every unit")
    Z = (X - X.mean(axis=0)) / sd
    v = np.zeros(n, dtype=np.int64)
    k = np.array([len(a) for a in nb])
    has = np.flatnonzero(k > 0)
    if has.size:
        # The tree gives each unit's k-th nearest distance r; every unit within r (and rounding) is a candidate,
        # ranked by the exact squared distance with ties to the lower position, as a stable sort over all units.
        tree = cKDTree(Z)
        r = tree.query(Z[has], k=int(k.max()) + 1)[0].reshape(len(has), -1)[np.arange(len(has)), k[has]]
        for i, c in zip(has, tree.query_ball_point(Z[has], r * (1 + 1e-9) + 1e-12), strict=True):
            c = np.array(sorted(j for j in c if j != i), dtype=np.intp)
            d = ((Z[c] - Z[i]) ** 2).sum(axis=1)
            v[i] = len(set(c[np.argsort(d, kind="stable")[: k[i]]].tolist()) & set(nb[i]))
    with np.errstate(invalid="ignore"):
        prob = np.where(v > 0, hypergeom.pmf(v, n - 1, k, k), np.nan)
        p = np.where(v > 0, hypergeom.sf(v - 1, n - 1, k, k), np.nan)
    p_adj, ok = _adjusted(p, adjust)
    cluster = np.where(k == 0, "isolate", np.where(~ok, "none", np.where(p_adj <= alpha, "match", "ns")))
    return {"matches": v, "k": k, "prob": prob, "p": p, "p_adj": p_adj, "cluster": cluster}


def losh(x, nb: list[list[int]], alpha: float = 0.05, adjust: str = "fdr") -> dict:
    """Ord and Getis's (2012) local spatial heteroskedasticity H_i (esda's LOSH, spdep's LOSH with include.self), a = 2,
    binary weights with the unit itself: around each unit, its and its neighbours' squared deviations from their own
    local mean, over the map's average squared deviation (1 on average). p from the chi-square approximation (upper
    tail: more variable than the map), adjusted. cluster: "volatile" (p_adj <= alpha), "ns" or "isolate"."""
    from scipy.stats import chi2 as chi2_
    if adjust not in ADJUST:
        raise ValueError(f"no adjustment {adjust!r}; the adjustments are {', '.join(ADJUST)}")
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    if n < 3 or x.std() == 0:
        raise ValueError("the variable has the same value in every unit")
    sets = [np.array([i, *a], dtype=np.int64) for i, a in enumerate(nb)]
    k = np.array([len(s) for s in sets], dtype=np.float64)            # row sums = sums of squared weights (binary)
    lag = np.array([x[s].mean() for s in sets])
    r = np.abs(x - lag) ** 2
    rbar = r.mean()
    if rbar == 0:
        raise ValueError("every unit equals its neighbours' mean, so local spatial heteroskedasticity is undefined")
    H = np.array([r[s].sum() for s in sets]) / (rbar * k)
    var = 1 / (n - 1) / (rbar * k) ** 2 * ((r * r).sum() / n - rbar * rbar) * (n * k - k * k)
    with np.errstate(divide="ignore", invalid="ignore"):
        p = np.where(var > 0, chi2_.sf(2 * H / var, 2 / var), np.nan)
    has = np.array([len(a) > 0 for a in nb])
    p = np.where(has, p, np.nan)
    p_adj, ok = _adjusted(p, adjust)
    cluster = np.where(~has, "isolate", np.where(ok & (p_adj <= alpha), "volatile", "ns"))
    return {"H": H, "lag": lag, "var": var, "p": p, "p_adj": p_adj, "cluster": cluster}


def _adjusted(p, adjust: str):
    """The p-values adjusted over the units that have one ("fdr": Benjamini-Hochberg, "bonferroni"; else as
    they are), and the mask of those units."""
    ok = ~np.isnan(p)
    p_adj = p.copy()
    if ok.any() and adjust == "fdr":
        p_adj[ok] = false_discovery_control(p[ok])
    elif adjust == "bonferroni":
        p_adj[ok] = np.minimum(p[ok] * ok.sum(), 1.0)
    return p_adj, ok


def eb_rate(e, b) -> np.ndarray:
    """Assuncao and Reis's (1999) Empirical Bayes standardised rate of events e over populations b (all b > 0), as
    esda's assuncao_rate and GeoDa's EB Moran: (r_i - B) / sqrt(A + B / b_i), r_i = e_i / b_i, B = sum e / sum b,
    A = sum b_i (r_i - B)² / sum b - B / mean(b); where A + B / b_i < 0, B / b_i alone. A rate over a small
    population, which varies more by chance, counts for less."""
    e = np.asarray(e, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    r = e / b
    B = e.sum() / b.sum()
    A = float((b * (r - B) ** 2).sum()) / b.sum() - B / b.mean()
    v = A + B / b
    v = np.where(v < 0, B / b, v)
    with np.errstate(divide="ignore", invalid="ignore"):
        return (r - B) / np.sqrt(v)


def general_g(x, nb: list[list[int]]) -> dict | None:
    """Getis and Ord's (1992) global General G with binary weights (w_ij = 1 for j in nb[i]), as esda's G: G =
    sum_ij w_ij x_i x_j / sum_(i != j) x_i x_j, its expectation S0 / (n (n - 1)), its variance from the moments, z and
    a two-sided normal p. High when high values sit near each other. None for a negative value, fewer than 4 units,
    or no neighbour pairs (G is defined for non-negative values)."""
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    if n < 4 or (x < 0).any():
        return None
    pairs = [(i, j) for i, a in enumerate(nb) for j in a]
    if not pairs:
        return None
    sy, sy2, sy3, sy4 = x.sum(), (x * x).sum(), (x ** 3).sum(), (x ** 4).sum()
    den = sy * sy - sy2
    if den <= 0:
        return None
    i_, j_ = np.array(pairs).T
    G = float((x[i_] * x[j_]).sum()) / den
    s0 = float(len(pairs))
    links = set(pairs)
    s1 = 0.5 * sum((1 + ((j, i) in links)) ** 2 for i, j in pairs) + 0.5 * sum(1 for i, j in pairs if (j, i) not in links)
    out_deg = np.bincount(i_, minlength=n)
    in_deg = np.bincount(j_, minlength=n)
    s2 = float(((out_deg + in_deg) ** 2).sum())
    n2 = n * n
    b0 = (n2 - 3 * n + 3) * s1 - n * s2 + 3 * s0 * s0
    b1 = -((n2 - n) * s1 - 2 * n * s2 + 6 * s0 * s0)
    b2 = -(2 * n * s1 - (n + 3) * s2 + 6 * s0 * s0)
    b3 = 4 * (n - 1) * s1 - 2 * (n + 1) * s2 + 8 * s0 * s0
    b4 = s1 - s2 + s0 * s0
    EG = s0 / (n * (n - 1))
    EG2 = (b0 * sy2 ** 2 + b1 * sy4 + b2 * sy ** 2 * sy2 + b3 * sy * sy3 + b4 * sy ** 4) / (
        den ** 2 * n * (n - 1) * (n - 2) * (n - 3))
    VG = EG2 - EG * EG
    z = (G - EG) / math.sqrt(VG) if VG > 0 else None
    return {"G": G, "EG": EG, "VG": VG, "z": z, "p": None if z is None else float(2 * norm.sf(abs(z)))}


def lee_l(x, y, nb: list[list[int]]) -> float | None:
    """Lee's (2001) L, as R spdep's lee with row-standardised weights: n / S2 * sum_i (W zx)_i (W zy)_i / (|zx| |zy|),
    z the deviations from the mean, S2 the sum of the squared row sums (the number of units with a neighbour). Near
    Pearson's r when both variables are smooth across the map, near 0 when either varies at random from place to
    place. None without a neighbour or without variation."""
    from anora.spatial.lmtests import _lag, _row_std
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    n = len(x)
    s2 = sum(1 for a in nb if a)
    zx, zy = x - x.mean(), y - y.mean()
    d = math.sqrt(float(zx @ zx) * float(zy @ zy))
    if not s2 or d <= 0:
        return None
    W = _row_std(nb, n)
    return n / s2 * float(_lag(W, zx) @ _lag(W, zy)) / d


def local_join_count(x, nb: list[list[int]], alpha: float = 0.05, adjust: str = "fdr") -> dict:
    """Anselin and Li's (2019) local join count of a 0/1 variable (esda's Join_Counts_Local, GeoDa's Local Join
    Count): for each unit with a 1, how many of its neighbours also have a 1 (binary weights), and the exact
    one-sided p of that many or more when the other units' values are shuffled with its own held fixed: a
    hypergeometric tail, the limit esda's conditional-permutation p tends to. Units with a 0 or no joins get no p.
    cluster: "join" (p_adj <= alpha), "ns", "zero" (a 0 or no joins) or "isolate". ValueError for values other than 0
    and 1, or fewer than 2 ones."""
    from scipy.stats import hypergeom
    if adjust not in ADJUST:
        raise ValueError(f"no adjustment {adjust!r}; the adjustments are {', '.join(ADJUST)}")
    x = np.asarray(x, dtype=np.float64)
    if not np.isin(x, (0.0, 1.0)).all():
        raise ValueError("a join count is of a variable that is 0 or 1 in every unit")
    n, n1 = len(x), int(x.sum())
    if n1 < 2:
        raise ValueError(f"{n1} units have a 1: a join needs at least 2")
    has = np.array([len(a) > 0 for a in nb])
    joins = np.array([x[i] * x[a].sum() if len(a) else 0.0 for i, a in enumerate(nb)])
    k = np.array([len(a) for a in nb])
    p = np.where(joins > 0, hypergeom.sf(joins - 1, n - 1, n1 - 1, k), np.nan)
    p_adj, ok = _adjusted(p, adjust)
    cluster = np.where(~has, "isolate", np.where(~ok, "zero", np.where(p_adj <= alpha, "join", "ns")))
    return {"joins": joins, "p": p, "p_adj": p_adj, "cluster": cluster}


def getis_ord(x, nb: list[list[int]], alpha: float = 0.05, adjust: str = "fdr", star: bool = True) -> dict:
    """Gi* of each unit (NaN for isolates, which have only themselves): z (the statistic), p (two-sided normal),
    p_adj, and cluster: "hot", "cold", "ns" or "isolate". star=False: Gi, the neighbours' sum without the unit
    itself, against the mean and sd of the other n - 1 units (Getis and Ord 1992; GeoDa's Local G). Binary weights;
    both as R spdep's localG (Gi* with include.self) to 1e-14 (tests/unit/spdep_local_g.json), but for isolates,
    where spdep gives Gi* of the unit alone."""
    if adjust not in ADJUST:
        raise ValueError(f"no adjustment {adjust!r}; the adjustments are {', '.join(ADJUST)}")
    x = np.asarray(x, dtype=np.float64)
    x = x - x.mean()             # z is the same for any shift; centred, 1e8 + small values keep their sd (no cancellation)
    n = len(x)
    xbar = x.mean()
    S = np.sqrt(max(float(x @ x) / n - xbar * xbar, 0.0))
    has = np.array([len(a) > 0 for a in nb])
    Wi = np.array([len(a) + 1 for a in nb], dtype=np.float64)
    local = np.array([x[i] + x[a].sum() for i, a in enumerate(nb)])
    with np.errstate(invalid="ignore", divide="ignore"):
        if star:
            z = (local - xbar * Wi) / (S * np.sqrt((n * Wi - Wi * Wi) / (n - 1)))
        else:                                         # the unit left out of the sum, the mean and the sd
            Wi, m = Wi - 1, (n * xbar - x) / (n - 1)
            s = np.sqrt(np.maximum((float(x @ x) - x * x) / (n - 1) - m * m, 0.0))
            z = (local - x - m * Wi) / (s * np.sqrt(((n - 1) * Wi - Wi * Wi) / (n - 2)))
    z = np.where(has & np.isfinite(z), z, np.nan)
    p = 2 * norm.sf(np.abs(z))
    p_adj, ok = _adjusted(p, adjust)
    sig = ok & (p_adj <= alpha)
    cluster = np.where(~has, "isolate", np.where(sig & (z > 0), "hot", np.where(sig & (z < 0), "cold", "ns")))
    return {"z": z, "p": p, "p_adj": p_adj, "cluster": cluster}
