"""Polygons, contiguity, centroids and the administrative units holding each unit.

A literal port of the Shrines viewer (tests/parity/pakistan/source/viewer_index.html):
lines 1280-1313 (bboxOf, inRing, inPoly, inGeom), 1338-1350 (featAt), 3599-3628 (contiguity),
3629-3658 (centroidOf) and 3659-3680 (adminOf).

The functions take plain data: GeoJSON geometries as dicts ({"type": "Polygon" | "MultiPolygon",
"coordinates": ...}), lists of unit ids, H3 cell ids as strings. Coordinates are [lon, lat].

`feat_at` is the scalar port. `feat_at_many` gives the same answer for many points at once (the
crossing test is the same IEEE arithmetic, vectorised over points), and `admin_of` uses it to place
about 19,000 hexagon centres in reasonable time.
"""
from __future__ import annotations

import math

import h3
import numpy as np


def _polys(g: dict) -> list:
    """The polygons of a geometry as a list (a Polygon is a list of one); each polygon a list of rings."""
    return [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]


# ---- lines 1280-1313 ---------------------------------------------------------------------------
def bbox_of(g: dict) -> list[float]:
    """[min x, min y, max x, max y] over the outer ring of every polygon."""
    b = [math.inf, math.inf, -math.inf, -math.inf]
    for p in _polys(g):
        for pt in p[0]:
            x, y = pt[0], pt[1]
            # min(m, v) keeps m unless v < m: the viewer's `if (v < m) m = v`, NaN included
            b[0] = min(b[0], x)
            b[1] = min(b[1], y)
            b[2] = max(b[2], x)
            b[3] = max(b[3], y)
    return b


def in_ring(x: float, y: float, r: list) -> bool:
    """Even-odd ray casting: is (x, y) inside ring r? Points on an edge may fall either way."""
    c = False
    j = len(r) - 1
    for i in range(len(r)):
        xi, yi = r[i][0], r[i][1]
        xj, yj = r[j][0], r[j][1]
        # Edge (j, i) straddles the horizontal line through y, and crosses it to the right of x.
        if (yi > y) != (yj > y) and x < ((xj - xi) * (y - yi)) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def in_poly(x: float, y: float, rings: list) -> bool:
    """Inside the outer ring (rings[0]) and in none of the holes (rings[1:])."""
    if not in_ring(x, y, rings[0]):
        return False
    for k in range(1, len(rings)):
        if in_ring(x, y, rings[k]):
            return False
    return True


def in_geom(x: float, y: float, g: dict) -> bool:
    """Is (lon x, lat y) in a Polygon or MultiPolygon? Any other geometry type holds nothing."""
    if g["type"] == "Polygon":
        return in_poly(x, y, g["coordinates"])
    if g["type"] == "MultiPolygon":
        return any(in_poly(x, y, p) for p in g["coordinates"])
    return False


# ---- lines 1338-1350 ---------------------------------------------------------------------------
def feat_at(geoms: list[dict], lat: float, lng: float, bboxes: list | None = None) -> int:
    """Index of the first polygon (in table order) containing the point, or -1."""
    if bboxes is None:
        bboxes = [bbox_of(g) for g in geoms]
    for i, g in enumerate(geoms):
        b = bboxes[i]
        if lng < b[0] or lng > b[2] or lat < b[1] or lat > b[3]:
            continue
        if in_geom(lng, lat, g):
            return i
    return -1


def feat_at_hex(ids: list[str], lat: float, lng: float) -> int:
    """The hexagon branch of featAt: the index of the H3 cell holding the point, or -1."""
    if not ids:
        return -1
    by_id = {c: i for i, c in enumerate(ids)}
    i = by_id.get(h3.latlng_to_cell(lat, lng, h3.get_resolution(ids[0])))
    return -1 if i is None else i


def _in_ring_many(x: np.ndarray, y: np.ndarray, ring: np.ndarray) -> np.ndarray:
    """in_ring for many points at once: same comparisons and arithmetic, an edge at a time."""
    c = np.zeros(x.shape[0], dtype=bool)
    m = ring.shape[0]
    j = m - 1
    with np.errstate(divide="ignore", invalid="ignore"):
        for i in range(m):
            xi, yi = ring[i, 0], ring[i, 1]
            xj, yj = ring[j, 0], ring[j, 1]
            straddle = (yi > y) != (yj > y)
            if straddle.any():
                hit = straddle & (x < ((xj - xi) * (y - yi)) / (yj - yi) + xi)
                c ^= hit
            j = i
    return c


def _in_geom_many(x: np.ndarray, y: np.ndarray, g: dict) -> np.ndarray:
    """in_geom for many points; holes are tested only while some point is still inside."""
    if g["type"] not in ("Polygon", "MultiPolygon"):
        return np.zeros(x.shape[0], dtype=bool)
    out = np.zeros(x.shape[0], dtype=bool)
    for rings in _polys(g):
        inside = _in_ring_many(x, y, np.asarray(rings[0], dtype=np.float64)[:, :2])
        for k in range(1, len(rings)):
            if not inside.any():
                break
            inside &= ~_in_ring_many(x, y, np.asarray(rings[k], dtype=np.float64)[:, :2])
        out |= inside
    return out


def feat_at_many(geoms: list[dict], lats, lngs, bboxes: list | None = None) -> list[int]:
    """feat_at for each (lat, lng): the first polygon in table order containing it, else -1."""
    if bboxes is None:
        bboxes = [bbox_of(g) for g in geoms]
    lat = np.asarray(lats, dtype=np.float64)
    lng = np.asarray(lngs, dtype=np.float64)
    res = np.full(lat.shape[0], -1, dtype=np.int64)
    open_ = np.ones(lat.shape[0], dtype=bool)  # not yet placed: a point keeps its first polygon, as feat_at
    for i, g in enumerate(geoms):
        b = bboxes[i]
        cand = open_ & ~((lng < b[0]) | (lng > b[2]) | (lat < b[1]) | (lat > b[3]))
        if not cand.any():
            continue
        w = np.nonzero(cand)[0]
        hit = w[_in_geom_many(lng[w], lat[w], g)]
        res[hit] = i
        open_[hit] = False
    return [int(v) for v in res]


# ---- lines 3599-3628 ---------------------------------------------------------------------------
def contiguity_polygons(geoms: list[dict]) -> list[list[int]]:
    """Neighbours share a boundary vertex (any ring, holes included). Sorted index lists."""
    by_v: dict = {}
    for i, g in enumerate(geoms):
        for p in _polys(g):
            for ring in p:
                for pt in ring:
                    key = (pt[0], pt[1])  # -0.0 == 0.0 and hashes alike, as String(-0) is "0"
                    s = by_v.get(key)
                    if s is None:
                        by_v[key] = [i]
                    elif i not in s:
                        s.append(i)
    nb = [set() for _ in geoms]
    for s in by_v.values():
        if len(s) > 1:
            for a in s:
                for b in s:
                    if a != b:
                        nb[a].add(b)
    return [sorted(s) for s in nb]


def contiguity_hex(ids: list[str]) -> list[list[int]]:
    """H3 ring-1 neighbours present in the table, as sorted index lists."""
    by_id = {c: i for i, c in enumerate(ids)}
    out = []
    for c in ids:
        nb = [by_id.get(d) for d in h3.grid_disk(c, 1) if d != c]
        out.append(sorted(i for i in nb if i is not None))
    return out


# ---- lines 3629-3658 ---------------------------------------------------------------------------
def _sign(a: float) -> float:
    """Math.sign: -1, 0 or 1, and NaN for NaN."""
    if math.isnan(a):
        return math.nan
    return 1.0 if a > 0 else (-1.0 if a < 0 else 0.0)


def centroid_polygon(geom: dict) -> list[float]:
    """Area-weighted centroid in degrees, holes subtracted: [lon, lat]."""
    A = 0.0
    cx = 0.0
    cy = 0.0
    for p in _polys(geom):
        for k, r in enumerate(p):
            a = 0.0
            x = 0.0
            y = 0.0
            # Shoelace sums over the closed ring (GeoJSON repeats the first point last): 2*area and moments.
            for m in range(len(r) - 1):
                c = r[m][0] * r[m + 1][1] - r[m + 1][0] * r[m][1]
                a += c
                x += (r[m][0] + r[m + 1][0]) * c
                y += (r[m][1] + r[m + 1][1]) * c
            # Whatever the ring's winding, the outer ring adds and a hole (k > 0) subtracts.
            s = (1 if k == 0 else -1) * _sign(a)
            A += (s * a) / 2
            cx += s * x
            cy += s * y
    return [_div(cx, 6 * A), _div(cy, 6 * A)]


def _div(a: float, b: float) -> float:
    """JavaScript division: never raises."""
    try:
        return a / b
    except ZeroDivisionError:
        if math.isnan(a) or a == 0:
            return math.nan
        return math.copysign(math.inf, a) * math.copysign(1.0, b)


def centroid_hex(cell: str) -> list[float]:
    """The H3 centre of a cell, as [lon, lat]."""
    la, lo = h3.cell_to_latlng(cell)
    return [lo, la]


# ---- lines 3659-3680 ---------------------------------------------------------------------------
def admin_of(
    unit: str,
    ids: list[str],
    tehsil_ids: list[str] | None = None,
    tehsil_geoms: list[dict] | None = None,
    district_ids: list[str] | None = None,
    district_geoms: list[dict] | None = None,
) -> dict:
    """The district and province id holding each unit: {"dist": [...], "prov": [...]}.

    Tehsil PK61701 is in district PK617, in province PK6. A hexagon (`unit == "hex"`, `ids` the H3
    cells) is placed by its centre: the tehsil polygon containing it (its district is the tehsil
    id's first five characters), else the district polygon containing it, else None. Hexagons need
    the tehsil and district ids and geometries.
    """
    # Pakistan's ids nest by prefix: a district id is a tehsil id's first 5 characters, a province its first 3.
    if unit == "tehsil":
        dist = [f[:5] for f in ids]
    elif unit == "district":
        dist = list(ids)
    elif unit == "province":
        dist = [None for _ in ids]
    else:
        lat_lng = [h3.cell_to_latlng(c) for c in ids]  # h3 returns (lat, lng), the reverse of GeoJSON
        las = [p[0] for p in lat_lng]
        los = [p[1] for p in lat_lng]
        t = feat_at_many(tehsil_geoms, las, los)
        dist = [None] * len(ids)
        rest = [i for i, ti in enumerate(t) if ti < 0]
        for i, ti in enumerate(t):
            if ti >= 0:
                dist[i] = tehsil_ids[ti][:5]
        if rest:
            d = feat_at_many(district_geoms, [las[i] for i in rest], [los[i] for i in rest])
            for i, di in zip(rest, d):
                dist[i] = district_ids[di] if di >= 0 else None
    prov = [f if unit == "province" else (dist[i][:3] if dist[i] else None) for i, f in enumerate(ids)]
    return {"dist": dist, "prov": prov}
