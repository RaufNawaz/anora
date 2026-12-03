"""Which units are alike on several variables at once: Ward's hierarchical clustering of the units on the variables
standardized (Stata's egen std() then cluster wardslinkage, its default squared Euclidean distance, and cluster
generate groups(k); R's hclust(dist(scale(X)), "ward.D2"); GeoDa's hierarchical clustering), with the
Calinski-Harabasz pseudo-F for each number of clusters from 2 to MAX_K (Stata's cluster stop, rule(calinski)) as a
guide to how many, and each k's average silhouette width (R cluster's silhouette, Rousseeuw 1987) as another. Over
the units with every variable (listwise). The map is not used: two units far apart can share
a cluster. Descriptive, like explore(): no p-values.

Ward's method joins, at each step, the two clusters whose merger adds least to the sum of squared distances from
each unit to its cluster's mean; cutting the tree at k clusters gives the partition. With W that sum within the k
clusters and T the total (about the overall mean), the pseudo-F is ((T - W) / (k - 1)) / (W / (n - k)) and R^2 is
1 - W / T, the share of the (standardized) variation between the clusters.

method="skater" asks instead for regions: clusters that are also contiguous on the map (SKATER, as R spdep's
skater; anora.spatial.skater), cut from the minimum spanning tree of the units' contiguity graph weighted by how far
apart neighbours are on the standardized variables. The same table and pseudo-F describe them. method="medoids"
gathers the units around k of their own, the medoids, each unit with its nearest (PAM, as R cluster's pam and GeoDa's
k-medoids): a cluster's typical unit is a real one, and a few far-off units pull it less than they pull a mean.
method="kmeans" starts from Ward's clusters and moves each unit to the cluster with the nearest mean until none
moves (Stata's cluster kmeans, start(group()); a Ward start is deterministic where random starts are not).
"""
from __future__ import annotations

import threading

import numpy as np

from anora.analysis.explore import ExploreError, column
from anora.spatial.moran import adjacency, neighbours
from anora.spatial.skater import skater
from anora.stats.context import Context

MAX_VARS = 10
MAX_K = 8           # the map's categorical palette has 8 colours
MAX_UNITS = 5000    # Ward needs every pairwise distance, and linkage copies them: about 200 MB at 5,000 units
MAX_MEDOIDS = 2500  # PAM passes over every pair at each swap, for each k: about 7 s at 2,500 units (28 s at 5,000)
_LOCK = threading.Lock()   # one tree or distance list at a time: a burst of requests (arrow keys on the k select)
                           # would add up


def ward(Z, ks) -> dict:
    """{k: cluster number (1 = the largest) per row of Z} for each k in ks, cut from one Ward tree of Z's rows; a k
    where joins tie in height at the cut (it gives fewer clusters) is left out, as Stata's cluster generate refuses it."""
    from scipy.cluster.hierarchy import fcluster, linkage
    with _LOCK:
        tree = linkage(Z, "ward")
    out = {}
    for k in ks:
        g = fcluster(tree, k, "maxclust") - 1
        if g.max() + 1 < k:
            continue
        out[k] = _by_size(g)
    return out


def kmeans(Z, parts: dict) -> dict:
    """{k: cluster number (1 = the largest) per row of Z}: each partition in parts (labels 1..k, here Ward's)
    refined by k-means, Lloyd's batch steps: every row to the cluster with the nearest mean (the first of equals),
    then the means again, until no row moves (Stata's cluster kmeans, k(k) start(group(g)): the same clusters at
    k = 2 to 8 on the Ward fixture). A k where a cluster empties is left out."""
    from scipy.spatial.distance import cdist
    out = {}
    for k, g in parts.items():
        g = g - 1
        for _ in range(10_000):                       # Stata's iterate() default
            size = np.bincount(g, minlength=k)
            if (size == 0).any():
                break
            C = np.zeros((k, Z.shape[1]))
            np.add.at(C, g, Z)
            new = cdist(Z, C / size[:, None], "sqeuclidean").argmin(axis=1)
            if (new == g).all():
                out[k] = _by_size(g)
                break
            g = new
    return out


def _by_size(g) -> np.ndarray:
    """Labels 0..k-1 renumbered 1..k by size, the largest first (ties by label)."""
    order = np.argsort(-np.bincount(g), kind="stable")
    return np.argsort(order)[g] + 1


def regions(ctx: Context, unit: str, ok: list[int], Z, top: int, min_size: int) -> dict:
    """{k: region number (1 = the largest) per row of Z} for k = 2 to top, SKATER's cuts over the contiguity graph
    among the units ok (table rows); fewer when no allowed cut is left. ExploreError when those units are not one
    connected piece of the map (spdep's mstree needs one) or min_size is out of range."""
    from scipy.sparse.csgraph import connected_components
    if not 1 <= min_size <= len(Z) // 2:
        raise ExploreError(f"a region's least size: 1 to {len(Z) // 2} units")
    nb = neighbours(ctx, {"weights": "contig"}, unit, ok)["nb"]
    if (pieces := connected_components(adjacency(nb), directed=False)[0]) > 1:
        lone = sum(not x for x in nb)
        raise ExploreError(f"the {len(nb):,} units with every variable fall into {pieces:,} separate pieces on the map"
                           + (f" ({lone:,} without a neighbour among them)" if lone else "")
                           + ": regions are cut from one connected piece; Ward's clusters do not need one")
    with _LOCK:                                     # a few seconds at MAX_UNITS: one at a time
        cuts = skater(Z, nb, top, min_size)
    return {r + 2: _by_size(g) for r, g in enumerate(cuts)}


def tied(Z) -> bool:
    """Whether two pairs of distinct units are equally far apart (integer or 0/1 variables): then Ward's joins can
    tie, and programs that break ties differently (scipy and Stata do) may cut other clusters."""
    from scipy.spatial.distance import pdist
    with _LOCK:                                     # n (n - 1) / 2 distances: 100 MB at 5,000 units
        d = pdist(Z, "sqeuclidean")
        d = d[d > 0]
        d.sort()                                    # in place: np.sort would hold a third copy
        return bool((d[1:] == d[:-1]).any())


def pam(D, k: int) -> list[int]:
    """The k medoids (row indices, sorted) of the distance matrix D by Kaufman and Rousseeuw's PAM, as R cluster's
    pam(d, k, diss = TRUE): BUILD adds, one at a time, the unit that most lowers the total distance to the nearest
    medoid (the last of equals, as R's <=); SWAP then makes the exchange of a medoid and another unit that lowers it
    most (the first in R's order: candidate, then medoid), until none lowers it by more than rounding."""
    n = len(D)
    near = np.full(n, D.max() * 1.1 + 1)             # R's start: further than any distance
    med: list[int] = []
    for _ in range(k):
        G = near - D
        np.maximum(G, 0, out=G)
        gain = np.add.accumulate(G, axis=1, out=G)[:, -1].copy()   # summed left to right, as R's loop (ties alike)
        gain[med] = -1
        med.append(int(np.flatnonzero(gain == gain.max())[-1]))
        near = np.minimum(near, D[med[-1]])
    cols, step = np.arange(n), max(1, 2_000_000 // n)
    while True:
        med.sort()                                    # R scans the medoids by unit index
        M = D[med]
        o = np.argsort(M, axis=0, kind="stable")
        first = M[o[0], cols]
        second = M[o[1], cols] if k > 1 else np.full(n, np.inf)
        # dz[h, t], the change in the total from swapping candidate h for medoid t, is what h gains everywhere plus,
        # over the units that lose medoid t (R: dysma[j] == dys), the difference losing it makes: one pass for all t
        # (Schubert and Rousseeuw's FastPAM1 rearrangement; the same sums, added in another order)
        own = (M == first).T.astype(np.float64)       # n x k
        dz = np.empty((n, k))
        for lo in range(0, n, step):
            Dh = D[lo:lo + step]
            gain = np.minimum(Dh - first, 0)
            dz[lo:lo + step] = gain.sum(1)[:, None] + (np.minimum(Dh, second) - first - gain) @ own
        dz[med] = np.inf
        h, t = np.unravel_index(np.argmin(dz), dz.shape)   # row-major: the first candidate, then medoid, of the least
        if dz[h, t] >= -16 * np.finfo(float).eps * first.sum():
            return sorted(med)
        med[t] = int(h)


def medoids(Z, ks) -> tuple[dict, dict]:
    """({k: cluster number (1 = the largest) per row of Z}, {k: the row of each cluster's medoid, by number}) for
    each k in ks: PAM on Z's Euclidean distances, each row in the cluster of its nearest medoid (the first of equals).
    Holds all n x n distances and one more n x n while building: 100 MB at MAX_MEDOIDS."""
    from scipy.spatial.distance import cdist
    D = cdist(Z, Z)
    parts, centre = {}, {}
    for k in ks:
        med = pam(D, k)
        g = np.argmin(D[med], axis=0)
        g[med] = np.arange(k)                         # a medoid keeps its own cluster, even beside an equal one (R's cstat)
        parts[k] = _by_size(g)
        centre[k] = [med[int(g[parts[k] == c][0])] for c in range(1, k + 1)]   # a member's medoid
    return parts, centre


def silhouettes(Z, parts: dict) -> dict:
    """{k: each row's silhouette width} for each partition g (labels 1..k) of Z's rows, Euclidean (R cluster's
    silhouette(g, dist(Z))): (b - a) / max(a, b), a the mean distance to the rest of its own cluster and b the least
    mean distance to another; 0 in a cluster of one, or where a and b are both 0. The distances come in blocks of
    rows (each summed by cluster at once), never all n x n."""
    from scipy.spatial.distance import cdist
    n = len(Z)
    onehot = {k: np.eye(k)[g - 1] for k, g in parts.items()}
    sums = {k: np.empty((n, k)) for k in parts}       # each row's summed distance to each cluster
    step = max(1, 2_000_000 // n)                    # about 16 MB a block
    for lo in range(0, n, step):
        D = cdist(Z[lo:lo + step], Z)
        for k in parts:
            sums[k][lo:lo + step] = D @ onehot[k]
    out, rows = {}, np.arange(n)
    for k, g in parts.items():
        size = np.bincount(g, minlength=k + 1)[1:]
        own = size[g - 1]
        a = sums[k][rows, g - 1] / np.maximum(own - 1, 1)
        M = sums[k] / size
        M[rows, g - 1] = np.inf
        b = M.min(axis=1)
        top = np.maximum(a, b)
        out[k] = np.where((own > 1) & (top > 0), (b - a) / np.where(top > 0, top, 1), 0.0)
    return out


def within(Z, g) -> float:
    """The sum of squared distances from each row of Z to the mean of its cluster g (labels 1..k)."""
    n = np.bincount(g)[1:, None]
    S = np.zeros((len(n), Z.shape[1]))
    np.add.at(S, g - 1, Z)
    return float((Z * Z).sum() - (S * S / n).sum())


def clusters(ctx: Context, unit: str, keys: list[str], k: int | None = None, method: str = "ward",
             min_size: int = 1) -> dict:
    """{unit, units, method, min_size, n, missing, k, ties (tied()), keys: [{key, label}], calinski: [{k, f, r2,
    silhouette (the average width)}] (f None where each cluster's units are alike to rounding), groups: [{cluster, n,
    means (one per key, in its own units), silhouette, and with medoids medoid: {id, name}}], means (overall),
    sd (each key's, n - 1), members: [{id, name, cluster}]}. k: the clusters wanted, 2 to MAX_K (at most n - 1);
    None takes the one with the highest pseudo-F. method: "ward", "skater" (regions, see regions(); min_size its
    least region), "medoids" (PAM, at most MAX_MEDOIDS units) or "kmeans" (from Ward's, see kmeans()). ExploreError
    for under 2 or over MAX_VARS variables, too few units with all of them, over MAX_UNITS, a variable constant over
    them, or a k out of range or where the tree cannot be cut (ties; for kmeans also where a cluster empties)."""
    keys = list(dict.fromkeys(keys))
    if method not in ("ward", "skater", "medoids", "kmeans"):
        raise ExploreError("method: ward (clusters), skater (contiguous regions), medoids (around typical units) or "
                           "kmeans (Ward's clusters moved to the nearest mean)")
    if not 2 <= len(keys) <= MAX_VARS:
        raise ExploreError(f"name 2 to {MAX_VARS} variables")
    cols = [column(ctx, unit, key, "none") for key in keys]
    ok = [i for i in range(len(cols[0])) if all(c[i] is not None for c in cols)]
    if len(ok) < 4:
        raise ExploreError("fewer than 4 units have every one of these variables")
    if len(ok) > MAX_UNITS:
        raise ExploreError(f"{len(ok):,} units: clustering compares every pair, so it is limited to {MAX_UNITS:,} "
                           "(choose a coarser level)")
    if method == "medoids" and len(ok) > MAX_MEDOIDS:
        raise ExploreError(f"{len(ok):,} units: k-medoids passes over every pair at each step, so it is limited to "
                           f"{MAX_MEDOIDS:,} (Ward's clusters take up to {MAX_UNITS:,})")
    X = np.array([[c[i] for c in cols] for i in ok], dtype=np.float64)
    sd = X.std(axis=0, ddof=1)
    if (const := [ctx.variables[key].label for key, s in zip(keys, sd, strict=True) if s == 0]):
        raise ExploreError(f"{', '.join(const)} takes one value over these units")
    Z = (X - X.mean(axis=0)) / sd                                   # egen std(): each variable counts alike
    n, top = len(Z), min(MAX_K, len(Z) - 1)
    if k is not None and not 2 <= k <= top:
        raise ExploreError(f"choose 2 to {top} {'regions' if method == 'skater' else 'clusters'}")
    if method == "skater":
        parts = regions(ctx, unit, ok, Z, top, min_size)
        if not parts or (k is not None and k not in parts):
            raise ExploreError(f"no cut leaves regions of at least {min_size} units"
                               + (f" beyond {max(parts)} regions" if parts else ""))
    elif method == "medoids":
        with _LOCK:                                                 # n x n distances, seconds
            parts, centre = medoids(Z, range(2, top + 1))
    else:
        parts = ward(Z, range(2, top + 1))
        if method == "kmeans":
            parts = kmeans(Z, parts)          # shortcut: a k left out because a cluster emptied is reported as a tie
        if not parts or (k is not None and k not in parts):
            raise ExploreError("these units tie where the tree would be cut into " + (f"{k} clusters; choose "
                               + ", ".join(map(str, parts)) if parts else f"2 to {top} clusters"))
    T = float((Z * Z).sum())                                        # Z has mean 0: the total sum of squares
    with _LOCK:                                                     # n x n distances, in blocks
        sil = silhouettes(Z, parts)
    table = []
    for kk, g in parts.items():
        W = within(Z, g)
        # W of rounding noise (each cluster's units alike) would give an F near 1e16: none
        table.append({"k": kk, "f": (T - W) / (kk - 1) / (W / (n - kk)) if W > 1e-12 * T else None, "r2": 1 - W / T,
                      "silhouette": float(sil[kk].mean())})
    if k is None:                                                   # the highest pseudo-F (a finite one first)
        k = max(table, key=lambda r: (r["f"] is not None, r["f"] or 0))["k"]
    g = parts[k]
    t = ctx.tables[unit]
    return {"unit": unit, "units": ctx.unitn.get(unit, unit), "method": method, "min_size": min_size, "n": n, "missing": len(cols[0]) - n, "k": k,
            "ties": tied(Z),
            "keys": [{"key": key, "label": ctx.variables[key].label} for key in keys], "calinski": table,
            "groups": [{"cluster": c, "n": int((g == c).sum()), "means": X[g == c].mean(axis=0).tolist(),
                        "silhouette": float(sil[k][g == c].mean()),
                        **({"medoid": {"id": t.ids[ok[centre[k][c - 1]]], "name": t.names[ok[centre[k][c - 1]]]}}
                           if method == "medoids" else {})} for c in range(1, k + 1)],
            "means": X.mean(axis=0).tolist(), "sd": sd.tolist(),
            "members": [{"id": t.ids[i], "name": t.names[i], "cluster": int(c)} for i, c in zip(ok, g, strict=True)]}
