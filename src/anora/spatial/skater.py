"""SKATER regions (Assuncao, Neves, Camara and Freitas 2006), as R spdep's mstree and skater build them: clusters of
units alike on several variables that are also contiguous on the map. The units' neighbour graph is weighted by how
far apart neighbours are on the variables (Euclidean distance, spdep's nbcosts); Prim's algorithm from the first
unit gives the minimum spanning tree (spdep's mstree, ini = 1); then, one cut at a time, the tree edge whose removal
most lowers its region's dissimilarity is cut, among the edges of every region (spdep's skater). A region's
dissimilarity is spdep's ssw: the sum of each unit's Euclidean distance (not squared) to the region's mean.

Ties (two edges of equal cost or gain) are broken here by position; spdep sorts with R's unstable quicksort, so with
ties the two can cut differently. A minimum region size is spdep's crit: a cut leaving a smaller piece is skipped,
and a region none of whose remaining cuts is allowed is not cut again.
"""
from __future__ import annotations

import numpy as np


def mst(Z, nb) -> np.ndarray:
    """The minimum spanning tree as spdep's mstree(nbcosts, ini = 1): rows (from, to, cost) in the order Prim adds
    them; ValueError when the graph is not connected."""
    n = len(Z)
    done, parent, best = np.zeros(n, bool), np.zeros(n, int), np.full(n, np.inf)

    def reach(i):                                        # the cost to each neighbour of i not yet in the tree
        js = np.asarray(nb[i], dtype=int)
        js = js[~done[js]]
        c = np.sqrt(((Z[js] - Z[i]) ** 2).sum(axis=1))
        better = c < best[js]
        parent[js[better]], best[js[better]] = i, c[better]

    done[0] = True
    reach(0)
    out = np.zeros((n - 1, 3))
    for r in range(n - 1):
        i = int(np.argmin(best))                         # the first minimum, as which.min
        if not np.isfinite(best[i]):
            raise ValueError("the neighbour graph is not connected")
        done[i] = True
        out[r] = parent[i], i, best[i]
        best[i] = np.inf
        reach(i)
    return out


def ssw(Z, nodes) -> float:
    """spdep's ssw: the sum of each unit's Euclidean distance to the mean of nodes."""
    S = Z[nodes]
    return float(np.sqrt(((S - S.mean(axis=0)) ** 2).sum(axis=1)).sum())


def split(edges, cut: int):
    """Removing edges[cut] (rows (from, to)): (nodes, edges) of the piece holding its from-node, then of the rest,
    each piece's edges in their order in edges (spdep's prunemst)."""
    rest = np.delete(edges, cut, axis=0)
    a, b = int(edges[cut, 0]), int(edges[cut, 1])
    adj: dict[int, list[int]] = {}
    for u, v in rest.astype(int):
        adj.setdefault(u, []).append(v)
        adj.setdefault(v, []).append(u)
    seen, stack = {a}, [a]
    while stack:
        for v in adj.get(stack.pop(), ()):
            if v not in seen:
                seen.add(v)
                stack.append(v)
    nodes = np.unique(edges[:, :2].astype(int))
    one = np.fromiter(seen, int)
    inside = np.isin(rest[:, 0].astype(int), one)
    two = np.setdiff1d(nodes, one) if len(nodes) else np.array([b])
    return (np.sort(one), rest[inside]), (two if len(two) else np.array([b]), rest[~inside])


def _gains(Z, nodes, edges) -> np.ndarray:
    """Each edge's prunecost: the region's ssw less the sum of its two pieces' ssw once the edge is cut. The tree is
    rooted and laid out in depth-first order, so the piece below an edge is one slice of that order: its mean comes
    from running sums, and each unit's distance to either piece's mean is one column of a units x edges block."""
    from scipy.spatial.distance import cdist
    adj: dict[int, list[int]] = {}
    for u, v in edges.astype(int):
        adj.setdefault(u, []).append(v)
        adj.setdefault(v, []).append(u)
    root = int(edges[0, 0])
    order, parent, stack = [], {root: -1}, [root]
    while stack:                                         # preorder: a subtree is a contiguous run
        u = stack.pop()
        order.append(u)
        for v in reversed(adj[u]):
            if v not in parent:
                parent[v] = u
                stack.append(v)
    pos = {u: i for i, u in enumerate(order)}
    size = dict.fromkeys(order, 1)
    for u in reversed(order[1:]):
        size[parent[u]] += size[u]
    below = [b if parent.get(b) == a else a for a, b in edges.astype(int)]   # the endpoint below each edge
    lo = np.array([pos[c] for c in below])
    hi = lo + np.array([size[c] for c in below])
    S = Z[order]
    run = np.vstack([np.zeros(S.shape[1]), np.cumsum(S, axis=0)])
    inner = run[hi] - run[lo]
    m_in = inner / (hi - lo)[:, None]
    m_out = (run[-1] - inner) / (len(S) - (hi - lo))[:, None]
    at = np.arange(len(S))[:, None]
    out = np.empty(len(edges))
    step = max(1, 2_000_000 // len(S))                   # about 16 MB per block
    for a in range(0, len(edges), step):
        e = slice(a, a + step)
        inside = (at >= lo[e]) & (at < hi[e])
        out[e] = np.where(inside, cdist(S, m_in[e]), cdist(S, m_out[e])).sum(axis=0)
    return ssw(Z, nodes) - out


def _region(Z, nodes, edges) -> dict:
    """A region: its nodes, its edges ordered by gain (largest first, ties by position) with the gains, its ssw."""
    if not len(edges):
        return {"nodes": nodes, "edges": np.zeros((0, 2)), "gain": np.zeros(0), "ssw": ssw(Z, nodes)}
    g = _gains(Z, nodes, edges[:, :2])
    o = np.argsort(-g, kind="stable")
    return {"nodes": nodes, "edges": edges[o, :2], "gain": g[o], "ssw": ssw(Z, nodes)}


def skater(Z, nb, regions: int, min_size: int = 1) -> list[np.ndarray]:
    """The partitions after each cut, up to `regions` regions: a list whose item r is a label (0-based, in region
    creation order, as spdep's groups less 1) per unit for r + 2 regions; shorter when no allowed cut is left."""
    Z = np.asarray(Z, dtype=np.float64)
    tree = mst(Z, nb)
    groups = [_region(Z, np.arange(len(Z)), tree[:, :2])]
    stuck: set[int] = set()
    out = []
    while len(groups) < regions:
        cand = [i for i in range(len(groups)) if i not in stuck and len(groups[i]["edges"])]
        rows = [(groups[i]["gain"][e], i, e) for i in cand for e in range(len(groups[i]["edges"]))]
        rows.sort(key=lambda r: -r[0])                  # stable: ties keep region, then edge order
        for k, (_, i, e) in enumerate(rows):
            (n1, e1), (n2, e2) = split(groups[i]["edges"], e)
            if min(len(n1), len(n2)) >= min_size:
                groups[i] = _region(Z, n1, e1)
                groups.append(_region(Z, n2, e2))
                break
            left = {r[1] for r in rows[k + 1:]}          # regions with no edge left to try are not cut again
            stuck |= {j for j in cand if j not in left}
        else:
            break
        lab = np.empty(len(Z), int)
        for j, g in enumerate(groups):
            lab[g["nodes"]] = j
        out.append(lab)
    return out
