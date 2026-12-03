"""Contiguity neighbours at every level, and the islands that have none.

Two units are neighbours when their polygons share at least one point: a shared edge, a single
shared corner, or an overlap. Holes count: an enclosed unit shares its whole outline with the
ring of the hole it sits in, so it and its encloser are neighbours (spec 4.1; the Shrines viewer
missed this for enclosed city units). Found with one spatial-index query per level
(`intersects`), never a loop over pairs.

Level 0 is skipped: it holds the country alone, which can have no neighbour inside the frame.
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

NEIGHBOUR_COLUMNS = ["level", "unit_id", "neighbour_id", "kind"]
ISLAND_COLUMNS = ["level", "unit_id"]


def _pairs_one_level(ids: np.ndarray, geoms: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(unit_id, neighbour_id) arrays of every intersecting pair at one level, self-pairs dropped."""
    # Repaired copies only: `intersects` on an invalid polygon can raise or miss a touch.
    bad = ~shapely.is_valid(geoms)
    if bad.any():
        geoms = geoms.copy()
        geoms[bad] = shapely.make_valid(geoms[bad])
    tree = shapely.STRtree(geoms)
    left, right = tree.query(geoms, predicate="intersects")
    a, b = ids[left], ids[right]
    keep = a != b
    return a[keep], b[keep]


def contiguity(units: gpd.GeoDataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(neighbours, islands) for every level above 0 of a units table.

    neighbours: level, unit_id, neighbour_id, kind="contiguity"; both directions present, no
    self-pairs, no duplicates, sorted by level, unit_id, neighbour_id.
    islands: level, unit_id of every unit with no neighbour at its level, sorted.
    """
    frames = []
    for level in sorted(int(v) for v in units["level"].unique()):
        if level == 0:
            continue
        lv = units[units["level"] == level]
        ids = lv["unit_id"].astype(str).to_numpy(dtype=object)
        geoms = np.asarray(lv.geometry.values, dtype=object)
        a, b = _pairs_one_level(ids, geoms)
        # The predicate is symmetric; adding the reverse guards against any asymmetry anyway.
        frames.append(pd.DataFrame({"level": level,
                                    "unit_id": np.concatenate([a, b]),
                                    "neighbour_id": np.concatenate([b, a])}))
    if frames:
        nb = pd.concat(frames, ignore_index=True)
    else:
        nb = pd.DataFrame({"level": pd.Series(dtype="int64"), "unit_id": pd.Series(dtype="str"),
                           "neighbour_id": pd.Series(dtype="str")})
    nb = nb.drop_duplicates().sort_values(["level", "unit_id", "neighbour_id"], kind="stable")
    nb["level"] = nb["level"].astype("int64")
    nb["unit_id"] = nb["unit_id"].astype("str")
    nb["neighbour_id"] = nb["neighbour_id"].astype("str")
    nb["kind"] = pd.Series("contiguity", index=nb.index, dtype="str")
    nb = nb[NEIGHBOUR_COLUMNS].reset_index(drop=True)
    return nb, islands(units, nb)


def islands(units: gpd.GeoDataFrame, neighbours: pd.DataFrame) -> pd.DataFrame:
    """Units at levels above 0 with no row in `neighbours` at their level."""
    lv = units.loc[units["level"] > 0, ["level", "unit_id"]].drop_duplicates()
    have = set(zip(neighbours["level"].astype(int), neighbours["unit_id"].astype(str)))
    mask = [(int(lev), str(uid)) not in have for lev, uid in zip(lv["level"], lv["unit_id"])]
    out = lv[mask].copy()
    out["level"] = out["level"].astype("int64")
    out["unit_id"] = out["unit_id"].astype("str")
    return out.sort_values(["level", "unit_id"], kind="stable")[ISLAND_COLUMNS].reset_index(drop=True)
