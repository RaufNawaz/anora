"""Task C: geometry against geometry/<unit>.json.gz, from the recorded polygons and H3 ids."""
import random

import goldens
import pytest

from anora.spatial.geometry import (
    admin_of,
    bbox_of,
    centroid_hex,
    centroid_polygon,
    contiguity_hex,
    contiguity_polygons,
    feat_at,
    feat_at_many,
    in_geom,
)

POLY_UNITS = ["province", "district", "tehsil"]


def _polys(u):
    p = goldens.load(f"geometry/{u}_polygons.json.gz")
    t = goldens.load(f"tables/{u}.json.gz")
    assert p["ids"] == t["ids"], f"{u}: polygon ids are not in table order"
    return p["ids"], p["geometry"]


@pytest.mark.parametrize("u", POLY_UNITS)
def test_contiguity_polygons(u):
    _, geoms = _polys(u)
    want = goldens.load(f"geometry/{u}.json.gz")["contiguity"]
    assert contiguity_polygons(geoms) == want


@pytest.mark.parametrize("u", POLY_UNITS)
def test_centroid_polygon(u):
    _, geoms = _polys(u)
    want = goldens.load(f"geometry/{u}.json.gz")["centroids"]
    goldens.assert_close([centroid_polygon(g) for g in geoms], want, path=f"{u}.centroids")


@pytest.mark.parametrize("u", POLY_UNITS)
def test_admin_of_polygons(u):
    ids, _ = _polys(u)
    g = goldens.load(f"geometry/{u}.json.gz")
    got = admin_of(u, ids)
    assert got["dist"] == g["dist"]
    assert got["prov"] == g["prov"]


def test_hex_ids_match_geometry():
    ids = goldens.load("tables/hex.json.gz")["ids"]
    assert len(ids) == len(goldens.load("geometry/hex.json.gz")["contiguity"]) == 19197


def test_contiguity_hex():
    ids = goldens.load("tables/hex.json.gz")["ids"]
    assert contiguity_hex(ids) == goldens.load("geometry/hex.json.gz")["contiguity"]


def test_centroid_hex():
    ids = goldens.load("tables/hex.json.gz")["ids"]
    want = goldens.load("geometry/hex.json.gz")["centroids"]
    goldens.assert_close([centroid_hex(c) for c in ids], want, path="hex.centroids")


@pytest.mark.slow
def test_admin_of_hex():
    ids = goldens.load("tables/hex.json.gz")["ids"]
    t_ids, t_geoms = _polys("tehsil")
    d_ids, d_geoms = _polys("district")
    g = goldens.load("geometry/hex.json.gz")
    got = admin_of("hex", ids, t_ids, t_geoms, d_ids, d_geoms)
    assert got["dist"] == g["dist"]
    assert got["prov"] == g["prov"]


def test_feat_at_many_matches_scalar():
    """The vectorised lookup used for hexagons gives the literal port's answer, point by point."""
    _, geoms = _polys("tehsil")
    boxes = [bbox_of(g) for g in geoms]
    rnd = random.Random(1)
    pts = [(rnd.uniform(23.5, 37.2), rnd.uniform(60.8, 77.9)) for _ in range(400)]
    # and the hexagon centres, which is what admin_of places
    ids = goldens.load("tables/hex.json.gz")["ids"]
    pts += [(la, lo) for lo, la in (centroid_hex(c) for c in ids[::97])]
    want = [feat_at(geoms, la, lo, boxes) for la, lo in pts]
    got = feat_at_many(geoms, [p[0] for p in pts], [p[1] for p in pts], boxes)
    assert got == want
    assert any(i >= 0 for i in want) and any(i < 0 for i in want)


def test_in_geom_hole_and_multipolygon():
    square = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
    hole = [[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]]
    poly = {"type": "Polygon", "coordinates": [square, hole]}
    assert in_geom(1, 1, poly)
    assert not in_geom(5, 5, poly)
    assert not in_geom(11, 5, poly)
    far = [[20, 20], [21, 20], [21, 21], [20, 21], [20, 20]]
    multi = {"type": "MultiPolygon", "coordinates": [[square, hole], [far]]}
    assert in_geom(20.5, 20.5, multi)
    assert not in_geom(5, 5, multi)
    assert not in_geom(1, 1, {"type": "Point", "coordinates": [1, 1]})
