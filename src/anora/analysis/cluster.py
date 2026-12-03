"""Which units are alike on several variables at once: Ward's hierarchical clustering of the units on the variables
standardized (Stata's egen std() then cluster wardslinkage, its default squared Euclidean distance, and cluster
generate groups(k); R's hclust(dist(scale(X)), "ward.D2"); GeoDa's hierarchical clustering), with the
Calinski-Harabasz pseudo-F for each number of clusters from 2 to MAX_K (Stata's cluster stop, rule(calinski)) as a
guide to how many. Over the units with every variable (listwise). The map is not used: two units far apart can share
a cluster. Descriptive, like explore(): no p-values.

Ward's method joins, at each step, the two clusters whose merger adds least to the sum of squared distances from
each unit to its cluster's mean; cutting the tree at k clusters gives the partition. With W that sum within the k
clusters and T the total (about the overall mean), the pseudo-F is ((T - W) / (k - 1)) / (W / (n - k)) and R^2 is
1 - W / T, the share of the (standardized) variation between the clusters.
"""
from __future__ import annotations

import numpy as np

from anora.analysis.explore import ExploreError, column
from anora.stats.context import Context

MAX_VARS = 10
MAX_K = 8           # the map's categorical palette has 8 colours
MAX_UNITS = 5000    # Ward needs every pairwise distance: n^2 / 2 doubles, 100 MB at 5,000 units


def ward(Z, ks) -> dict:
    """{k: cluster number (1 = the largest) per row of Z} for each k in ks, cut from one Ward tree of Z's rows."""
    from scipy.cluster.hierarchy import fcluster, linkage
    tree = linkage(Z, "ward")
    out = {}
    for k in ks:
        g = fcluster(tree, k, "maxclust") - 1
        order = np.argsort(-np.bincount(g), kind="stable")        # renumbered by size, largest first
        out[k] = np.argsort(order)[g] + 1
    return out


def within(Z, g) -> float:
    """The sum of squared distances from each row of Z to the mean of its cluster g (labels 1..k)."""
    n = np.bincount(g)[1:, None]
    S = np.zeros((len(n), Z.shape[1]))
    np.add.at(S, g - 1, Z)
    return float((Z * Z).sum() - (S * S / n).sum())


def clusters(ctx: Context, unit: str, keys: list[str], k: int | None = None) -> dict:
    """{unit, units, n, missing, k, keys: [{key, label}], calinski: [{k, f, r2}], groups: [{cluster, n, means (one per
    key, in its own units)}], means (overall), members: [{id, name, cluster}]}. k: the clusters wanted, 2 to MAX_K (at most
    n - 1); None takes the one with the highest pseudo-F. ExploreError for under 2 or over MAX_VARS variables, too few
    units with all of them, over MAX_UNITS, a variable constant over them, or a k out of range."""
    keys = list(dict.fromkeys(keys))
    if not 2 <= len(keys) <= MAX_VARS:
        raise ExploreError(f"name 2 to {MAX_VARS} variables")
    cols = [column(ctx, unit, key, "none") for key in keys]
    ok = [i for i in range(len(cols[0])) if all(c[i] is not None for c in cols)]
    if len(ok) < 4:
        raise ExploreError("fewer than 4 units have every one of these variables")
    if len(ok) > MAX_UNITS:
        raise ExploreError(f"{len(ok):,} units: clustering compares every pair, so it is limited to {MAX_UNITS:,} "
                           "(choose a coarser level)")
    X = np.array([[c[i] for c in cols] for i in ok], dtype=np.float64)
    sd = X.std(axis=0, ddof=1)
    if (const := [ctx.variables[key].label for key, s in zip(keys, sd, strict=True) if s == 0]):
        raise ExploreError(f"{', '.join(const)} takes one value over these units")
    Z = (X - X.mean(axis=0)) / sd                                   # egen std(): each variable counts alike
    n, top = len(Z), min(MAX_K, len(Z) - 1)
    if k is not None and not 2 <= k <= top:
        raise ExploreError(f"choose 2 to {top} clusters")
    parts = ward(Z, range(2, top + 1))
    T = float((Z * Z).sum())                                        # Z has mean 0: the total sum of squares
    table = []
    for kk, g in parts.items():
        W = within(Z, g)
        table.append({"k": kk, "f": (T - W) / (kk - 1) / (W / (n - kk)) if W > 0 else None, "r2": 1 - W / T})
    if k is None:                                                   # the highest pseudo-F (a finite one first)
        k = max(table, key=lambda r: (r["f"] is not None, r["f"] or 0))["k"]
    g = parts[k]
    t = ctx.tables[unit]
    return {"unit": unit, "units": ctx.unitn.get(unit, unit), "n": n, "missing": len(cols[0]) - n, "k": k,
            "keys": [{"key": key, "label": ctx.variables[key].label} for key in keys], "calinski": table,
            "groups": [{"cluster": c, "n": int((g == c).sum()), "means": X[g == c].mean(axis=0).tolist()}
                       for c in range(1, k + 1)],
            "means": X.mean(axis=0).tolist(),
            "members": [{"id": t.ids[i], "name": t.names[i], "cluster": int(c)} for i, c in zip(ok, g, strict=True)]}
