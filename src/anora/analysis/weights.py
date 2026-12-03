"""What the neighbours of a unit level look like before a local statistic or a spatial model uses them (R spdep's
summary.nb and n.comp.nb, GeoDa's connectivity histogram): how many each unit has, the units with none (islands,
which every spatial statistic leaves out or treats apart), and how many separate pieces the map falls into (a
spatial model's lag never crosses between them). Contiguity is the frame's shared boundary point (H3 ring-1 for
hexagons); k nearest neighbours are the k nearest centroids, as anora.spatial.moran.neighbours builds both for the
tests and the local statistics. Reads no variable, so it answers while the plan blinds an outcome.
"""
from __future__ import annotations

import numpy as np

from anora.analysis.explore import ExploreError
from anora.spatial.moran import neighbours
from anora.stats.context import Context

MOST = 5   # the best-connected units listed


def summary(ctx: Context, unit: str, weights: str = "contig", k: int = 6) -> dict:
    """{unit, units, w (description), n, links (i -> j pairs), mean, median, min, max, nonzero (share of the n x n
    weights that are not 0), asymmetric (links i -> j without j -> i: k nearest only), islands: [{id, name}],
    components (connected pieces, links taken both ways), largest (units in the biggest), histogram: [{neighbours,
    units}], most: [{id, name, neighbours}]}. ExploreError for an unknown unit or weights, or k nearest at hexagons."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    if unit not in ctx.tables:
        raise ExploreError(f"no unit {unit!r}")
    if weights not in ("contig", "knn", "dist"):
        raise ExploreError("weights: contig (shared boundary), knn (nearest centroids) or dist (a distance band)")
    if weights != "contig" and unit == "hex":
        raise ExploreError("hexagons' neighbours are their six adjacent cells; nearest centroids and distance bands "
                           "are for a boundary level")
    if weights == "knn" and k < 1:
        raise ExploreError("k: one or more nearest centroids")
    t = ctx.tables[unit]
    n = len(t.ids)
    try:
        nb = neighbours(ctx, {"weights": weights, "k": k}, unit, list(range(n)))
    except ValueError as err:                            # a distance band too wide to list
        raise ExploreError(str(err)) from None
    card = np.array([len(x) for x in nb["nb"]], dtype=np.int64)
    rows = np.repeat(np.arange(n), card)
    cols = np.fromiter((j for x in nb["nb"] for j in x), dtype=np.int64, count=int(card.sum()))
    A = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()
    A.data[:] = 1                                        # a neighbour listed twice is still one link
    pieces, label = connected_components(A, directed=True, connection="weak")
    links = int(card.sum())
    counts = np.bincount(card)
    top = np.argsort(-card, kind="stable")[:MOST]
    return {"unit": unit, "units": ctx.unitn.get(unit, unit), "w": nb["w"] if weights != "knn" else
            f"the {min(k, n - 1)} nearest centroids", "n": n, "links": links, "mean": float(card.mean()) if n else 0.0,
            "median": float(np.median(card)) if n else 0.0, "min": int(card.min()) if n else 0, "max": int(card.max()) if n else 0,
            "nonzero": links / n ** 2 if n else 0.0, "asymmetric": int((A - A.multiply(A.T)).count_nonzero()),
            "islands": [{"id": t.ids[i], "name": t.names[i]} for i in np.flatnonzero(card == 0)],
            "components": int(pieces), "largest": int(np.bincount(label).max(initial=0)),
            "histogram": [{"neighbours": c, "units": int(m)} for c, m in enumerate(counts) if m],
            "most": [{"id": t.ids[i], "name": t.names[i], "neighbours": int(card[i])} for i in top if card[i] > 0]}
