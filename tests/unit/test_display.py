"""Display geometry (anora.frame.display): islets and delta slivers dropped from the map only."""
from __future__ import annotations

import json

import numpy as np
import pytest
import shapely
from shapely.geometry import MultiPolygon, Polygon, shape
from test_frame import TEST_RES, boundary_set, level_gdf

from anora.frame.build import build_frame
from anora.frame.display import (
    SLIVER_FACTOR,
    display_path,
    drop_slivers,
    level_display,
    level_geojson,
    write_display,
)
from anora.frame.model import BoundaryLevel


def sq(x, y, side):
    return Polygon([(x, y), (x + side, y), (x + side, y + side), (x, y + side)])


def test_drop_slivers_keeps_the_large_part_and_drops_the_tiny_ones():
    big = sq(0, 0, 10_000)                                   # 100 km², in metres
    tiny = [sq(20_000 + 1_000 * i, 0, 100) for i in range(4)]   # 0.01 km² each
    medium = sq(50_000, 0, 2_000)                            # 4 km²
    geoms = np.asarray([MultiPolygon([big, *tiny, medium]), big], dtype=object)
    out, dropped = drop_slivers(geoms, (SLIVER_FACTOR * 100.0) ** 2)    # tolerance 100 m: 0.16 km²
    assert dropped == 4
    assert out[0].geom_type == "MultiPolygon" and len(out[0].geoms) == 2
    assert out[0].area == pytest.approx(big.area + medium.area)
    assert out[1] is big                                     # a Polygon is left as it is
    assert len(shapely.get_parts(geoms[0])) == 6             # the input is not changed


def test_drop_slivers_never_removes_a_unit():
    """A unit made only of parts below the threshold keeps its largest part."""
    parts = [sq(0, 0, 10), sq(100, 0, 20), sq(200, 0, 5)]
    out, dropped = drop_slivers(np.asarray([MultiPolygon(parts)], dtype=object), 1e6)
    assert dropped == 2
    assert out[0].geom_type == "Polygon" and out[0].area == pytest.approx(400)


def islets_set():
    """The synthetic country with three islets of about 0.0001 square degree (about 1.2 km²)
    added to district XX2f, and to its province and the country."""
    bs = boundary_set("equator")
    islets = [sq(13.6 + 0.02 * i, 0.1, 0.01) for i in range(3)]
    for lv in bs.levels:
        target = {0: "XX", 1: "XX2", 2: "XX2f"}[lv.level]
        rows = []
        for uid, pid, g in zip(lv.units["unit_id"], lv.units["parent_id"], lv.units.geometry, strict=True):
            if uid == target:
                g = MultiPolygon([*getattr(g, "geoms", [g]), *islets])
            rows.append([uid, pid, g])
        bs.levels[lv.level] = BoundaryLevel(lv.level, lv.name, lv.name_plural, level_gdf(rows))
    return bs


def test_level_geojson_drops_islets_from_the_map_only():
    f = build_frame(islets_set(), h3_res=TEST_RES)
    before = f.units.copy()
    body, info = level_display(f, 2)
    assert body == level_geojson(f, 2)
    fc = json.loads(body.decode("utf-8"))
    assert fc["anora"] == info
    # District level: median area about 12,000 km², tolerance about 440 m; islets of about 1.2 km²
    # are below (4 x 440 m)² = 3.1 km² and are dropped. XX2f keeps its main square.
    assert info["parts_dropped"] == 3
    g = {ft["properties"]["unit_id"]: shape(ft["geometry"]) for ft in fc["features"]}
    assert g["XX2f"].geom_type == "Polygon" and g["XX2f"].bounds[0] == pytest.approx(13.0, abs=1e-3)
    assert len(g) == 6                                       # no unit lost
    # The frame keeps every part.
    xx2f = f.units[(f.units["level"] == 2) & (f.units["unit_id"] == "XX2f")].geometry.iloc[0]
    assert len(xx2f.geoms) == 4
    assert f.units.equals(before)


def test_write_display_writes_one_file_per_level(tmp_path):
    f = build_frame(boundary_set("equator"), h3_res=TEST_RES)
    stale = display_path(tmp_path, 7)
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"{}")
    written = write_display(f, tmp_path)
    assert [p.name for p, _ in written] == ["level_0.geojson", "level_1.geojson", "level_2.geojson"]
    assert not stale.exists()                                # a level no longer in the frame is removed
    for level, (path, info) in enumerate(written):
        raw = path.read_bytes()
        assert raw == level_geojson(f, level)
        assert b"\r" not in raw and b"\n" not in raw         # compact UTF-8 JSON
        assert json.loads(raw.decode("utf-8"))["anora"] == info
        assert info["level"] == level and "parts_dropped" in info and info["tolerance_m"] > 0
    assert not list(tmp_path.glob("display/*.part"))
