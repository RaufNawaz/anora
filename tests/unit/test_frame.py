"""The frame builder and its checks, on a synthetic country (no network).

The country, in degrees from a corner (LON0, LAT0), three levels:

    level 0  XX   the union of everything below
    level 1  XX1  west column            XX2  east column, the enclosed unit and the island
    level 2  XX1a (0..1, 0..1)   XX2b (1..2, 0..1)
             XX1c (0..1, 1..2)   XX2d (1..2, 1..2) with a hole (1.4..1.6, 1.4..1.6)
             XX2e the hole       XX2f an island offshore (3..3.5, 0..0.5)

It is built twice: on the equator and at 60 degrees north. A degree square there has about half
the area it has at the equator, so areas that match the geodesic truth at both places come from
the projection, not from degrees. Edges are densified every 0.01 degree from an integer grid, so
shared edges have identical vertices and the geodesic area of each polygon is unambiguous.
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import pytest
import shapely
from geopandas.testing import assert_geodataframe_equal
from pyproj import Geod
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.geometry.polygon import orient as orient_polygon

from anora.frame.build import build_frame
from anora.frame.checks import (
    CHECK_COLUMNS,
    CSV_COLUMNS,
    DISTORTION_WARN,
    _signed_km2,
    any_failed,
    check_area_sums,
    check_coverage,
    check_distortion,
    read_checks,
    run_checks,
    write_checks,
)
from anora.frame.grid import default_resolution, expected_cells
from anora.frame.io import read_frame, write_frame
from anora.frame.model import UNIT_COLUMNS, BoundaryLevel, BoundarySet
from anora.frame.neighbours import contiguity
from anora.frame.projection import distortion, laea_for

HERE = Path(__file__).resolve().parent
PK_PROVINCES = HERE.parent / "parity" / "pakistan" / "golden" / "geometry" / "province_polygons.json.gz"

PLACES = {"equator": (10.0, 0.0), "north60": (10.0, 60.0)}
TEST_RES = 6
GEOD = Geod(ellps="WGS84")


def orient(geom, sign=1.0):
    if isinstance(geom, MultiPolygon):
        return MultiPolygon([orient_polygon(p, sign) for p in geom.geoms])
    return orient_polygon(geom, sign)


def ring(lon0, lat0, i0, j0, i1, j1):
    """A closed rectangle in hundredths of a degree from (lon0, lat0), a vertex every 0.01 degree."""
    pts = ([(i, j0) for i in range(i0, i1)] + [(i1, j) for j in range(j0, j1)]
           + [(i, j1) for i in range(i1, i0, -1)] + [(i0, j) for j in range(j1, j0, -1)])
    return [(lon0 + i / 100, lat0 + j / 100) for i, j in pts]


def districts(lon0, lat0, change=None):
    """Level-2 rows: (unit_id, parent_id, geometry); `change` edits them to break the input."""
    def r(*a):
        return ring(lon0, lat0, *a)

    rows = {
        "XX1a": ["XX1", Polygon(r(0, 0, 100, 100))],
        "XX2b": ["XX2", Polygon(r(100, 0, 200, 100))],
        "XX1c": ["XX1", Polygon(r(0, 100, 100, 200))],
        "XX2d": ["XX2", Polygon(r(100, 100, 200, 200), [r(140, 140, 160, 160)])],
        "XX2e": ["XX2", Polygon(r(140, 140, 160, 160))],
        "XX2f": ["XX2", Polygon(r(300, 0, 350, 50))],
    }
    out = [[uid, pid, g] for uid, (pid, g) in rows.items()]
    if change:
        change(out, r)
    return out


def level_gdf(rows):
    return gpd.GeoDataFrame({
        "unit_id": [x[0] for x in rows],
        "name": [f"Unit {x[0]}" for x in rows],
        "name_alt": [None] * len(rows),
        "parent_id": [x[1] for x in rows],
    }, geometry=[x[2] for x in rows], crs=4326)


def boundary_set(place="equator", change=None) -> BoundarySet:
    lon0, lat0 = PLACES[place]
    clean = districts(lon0, lat0)                    # levels 0 and 1 always from the clean input
    l2 = districts(lon0, lat0, change)
    prov = {p: shapely.union_all([g for _, pid, g in clean if pid == p]) for p in ("XX1", "XX2")}
    country = shapely.union_all(list(prov.values()))
    return BoundarySet(
        country="XXX", country_name="Testland", provider="local", version="test", licence="none",
        redistributable=True,
        levels=[
            BoundaryLevel(0, "country", "countries", level_gdf([["XX", None, country]])),
            BoundaryLevel(1, "province", "provinces", level_gdf([[p, "XX", g] for p, g in prov.items()])),
            BoundaryLevel(2, "district", "districts", level_gdf(l2)),
        ],
    )


def sea_cell(place):
    """A cell in the sea between the block (x <= 2) and the island (x >= 3), nearer the island."""
    lon0, lat0 = PLACES[place]
    return h3.latlng_to_cell(lat0 + 0.25, lon0 + 2.7, TEST_RES)


@pytest.fixture(scope="module", params=list(PLACES))
def built(request):
    place = request.param
    bs = boundary_set(place)
    return place, bs, build_frame(bs, h3_res=TEST_RES, extra_cells=[sea_cell(place)])


def by_id(frame, level=None):
    u = frame.units if level is None else frame.units[frame.units["level"] == level]
    return u.set_index("unit_id")


# --- the clean frame ---------------------------------------------------------------------------

def test_units_table_shape_and_parents(built):
    _, _, f = built
    assert list(f.units.columns) == UNIT_COLUMNS + ["area_km2", "cx_m", "cy_m"]
    assert f.units.crs.equals("EPSG:4326")
    assert f.units.groupby("level").size().to_dict() == {0: 1, 1: 2, 2: 6}
    parents = by_id(f)["parent_id"].to_dict()
    assert pd.isna(parents["XX"])
    assert {k: parents[k] for k in ("XX1", "XX2")} == {"XX1": "XX", "XX2": "XX"}
    assert {k: parents[k] for k in ("XX1a", "XX1c")} == {"XX1a": "XX1", "XX1c": "XX1"}
    assert {k: parents[k] for k in ("XX2b", "XX2d", "XX2e", "XX2f")} == dict.fromkeys(
        ("XX2b", "XX2d", "XX2e", "XX2f"), "XX2")
    assert f.level_names == {0: "country", 1: "province", 2: "district"}
    assert f.h3_res == TEST_RES and f.h3_parent_res == TEST_RES - 1


def test_areas_match_geodesic_truth(built):
    """Every unit's area against pyproj.Geod's WGS84 area of the same polygon, within 0.5 %."""
    _, _, f = built
    for uid, row in by_id(f).iterrows():
        # orient: Geod adds signed ring areas, so a hole must run clockwise to be subtracted.
        true_km2 = GEOD.geometry_area_perimeter(orient(row.geometry, 1.0))[0] / 1e6
        assert row.area_km2 == pytest.approx(true_km2, rel=0.005), uid


def test_areas_come_from_the_projection_not_degrees():
    """The same one-degree square has half the area at 60 N; an area in square degrees would not change."""
    fe = build_frame(boundary_set("equator"), h3_res=4)
    fn = build_frame(boundary_set("north60"), h3_res=4)
    ge, gn = (by_id(f).loc["XX1a"] for f in (fe, fn))
    assert ge.geometry.area == pytest.approx(gn.geometry.area)          # 1 square degree both
    assert 12_000 < ge.area_km2 < 12_500
    true_ratio = (GEOD.geometry_area_perimeter(orient(gn.geometry))[0]
                  / GEOD.geometry_area_perimeter(orient(ge.geometry))[0])
    assert 0.49 < true_ratio < 0.50                                      # WGS84, not cos(60.5)/cos(0.5)
    assert gn.area_km2 / ge.area_km2 == pytest.approx(true_ratio, rel=0.001)


def test_representative_points_inside_units(built):
    _, _, f = built
    pts = gpd.GeoSeries(gpd.points_from_xy(f.units["cx_m"], f.units["cy_m"]), crs=f.crs).to_crs(4326)
    for uid, g, p in zip(f.units["unit_id"], f.units.geometry, pts):
        assert g.buffer(1e-6).contains(p), uid


def test_enclosed_unit_and_island(built):
    _, _, f = built
    nb = f.neighbours
    assert list(nb.columns) == ["level", "unit_id", "neighbour_id", "kind"]
    l2 = nb[nb["level"] == 2]
    got = {u: sorted(l2.loc[l2["unit_id"] == u, "neighbour_id"]) for u in l2["unit_id"].unique()}
    assert got == {
        "XX1a": ["XX1c", "XX2b", "XX2d"],          # XX2d through the corner at (1, 1)
        "XX2b": ["XX1a", "XX1c", "XX2d"],
        "XX1c": ["XX1a", "XX2b", "XX2d"],
        "XX2d": ["XX1a", "XX1c", "XX2b", "XX2e"],
        "XX2e": ["XX2d"],                          # the enclosed unit and its encloser
    }
    l1 = nb[nb["level"] == 1]
    assert sorted(zip(l1["unit_id"], l1["neighbour_id"])) == [("XX1", "XX2"), ("XX2", "XX1")]
    assert (nb["kind"] == "contiguity").all()
    assert not (nb["unit_id"] == nb["neighbour_id"]).any()
    pairs = set(zip(nb["level"], nb["unit_id"], nb["neighbour_id"]))
    assert all((lev, b, a) in pairs for lev, a, b in pairs)
    assert nb.equals(nb.sort_values(["level", "unit_id", "neighbour_id"]).reset_index(drop=True))
    _, isl = contiguity(f.units)
    assert list(zip(isl["level"], isl["unit_id"])) == [(2, "XX2f")]


def test_every_cell_mapped_once(built):
    _, _, f = built
    g, cw = f.grid, f.crosswalk
    assert list(g.columns) == ["h3_id", "h3_parent", "area_km2", "cx_m", "cy_m", "geometry"]
    assert list(cw.columns) == ["h3_id", "unit_id_l1", "unit_id_l2", "assigned_by_nearest"]
    assert g["h3_id"].is_unique and cw["h3_id"].is_unique
    assert set(g["h3_id"]) == set(cw["h3_id"])
    assert cw[["unit_id_l1", "unit_id_l2"]].notna().all().all()
    assert (g["h3_parent"] == [h3.cell_to_parent(c, TEST_RES - 1) for c in g["h3_id"]]).all()
    # Level 1 follows from level 2 through parent_id.
    parent = by_id(f, 2)["parent_id"]
    assert (cw["unit_id_l1"].to_numpy() == parent.loc[cw["unit_id_l2"]].to_numpy()).all()
    # The enclosed unit gets cells of its own; cell areas are near H3's mean at this resolution.
    assert (cw["unit_id_l2"] == "XX2e").sum() >= 5
    mean = h3.average_hexagon_area(TEST_RES, unit="km^2")
    assert 0.5 * mean < g["area_km2"].median() < 1.5 * mean


def test_extra_cell_outside_outline_assigned_by_nearest(built):
    place, bs, f = built
    cell = sea_cell(place)
    plain = build_frame(bs, h3_res=TEST_RES)
    assert cell not in set(plain.grid["h3_id"])                  # its centre is outside the outline
    row = f.crosswalk.set_index("h3_id").loc[cell]
    assert row["assigned_by_nearest"] == 1
    assert row["unit_id_l2"] == "XX2f" and row["unit_id_l1"] == "XX2"
    assert len(f.grid) == len(plain.grid) + 1


def test_every_check_passes(built, tmp_path):
    _, _, f = built
    rows = run_checks(f)
    assert [r["check"] for r in rows] == ["parents", "coverage", "ids_and_geometry", "grid_mapping",
                                         "neighbours", "area_sums", "distortion"]
    for r in rows:
        assert set(r) == set(CSV_COLUMNS)
        assert r["result"] == "pass", r
    assert not any_failed(rows)
    assert "'XX2f' (level 2)" in rows[4]["measured"]              # the island is listed
    path = write_checks(rows, tmp_path / "checks" / "frame.csv")
    raw = path.read_bytes()
    assert b"\r" not in raw
    assert raw.decode("utf-8").splitlines()[0] == "check,measured,reference,result,detail"
    assert len(pd.read_csv(path)) == 7
    assert read_checks(path) == rows


def test_check_wording(built):
    """Plurals, km², no signed zero, one "; "-separated clause per level, the projection in detail."""
    _, _, f = built
    rows = {r["check"]: r for r in run_checks(f)}
    text = " ".join(r["measured"] + " " + r["reference"] for r in rows.values())
    assert "(s)" not in text and "km2" not in text and "-0.0" not in text
    assert "+proj" not in text                                     # the projection is not in reference
    assert rows["parents"]["measured"] == ("0 units without exactly one parent; "
                                           "0 units more than 0.1% outside their parent")
    assert rows["ids_and_geometry"]["measured"] == "9 units; 0 problems"
    assert "; 1 island: 'XX2f' (level 2)" in rows["neighbours"]["measured"]
    for name in ("coverage", "area_sums"):                         # levels 1 and 2: two clauses
        clauses = rows[name]["measured"].split("; ")
        assert [c.split(":")[0].split(" (")[0] for c in clauses] == ["level 1", "level 2"], name
    assert "km²" in rows["coverage"]["measured"] and "km²" in rows["area_sums"]["reference"]
    assert rows["distortion"]["detail"] == f"projection: {f.crs}"
    assert rows["distortion"]["reference"] == "below 2% (warn above; never a failure)"
    assert all(r["detail"] == "" for name, r in rows.items() if name != "distortion")


def test_signed_zero_is_printed_without_a_sign():
    assert _signed_km2(-0.0) == "0.0" and _signed_km2(-0.04) == "0.0" and _signed_km2(0.04) == "0.0"
    assert _signed_km2(-12.34) == "-12.3" and _signed_km2(1234.56) == "+1,234.6"


def test_area_sums_never_print_minus_zero():
    """A level whose sum is a hair below the outline's (as on India and Pakistan) reads 0.0."""
    f = build_frame(boundary_set("equator"), h3_res=4)
    u = f.units.copy()
    u.loc[u["level"] == 2, "area_km2"] -= 1e-7
    f.units = u
    m = check_area_sums(f)["measured"]
    assert "difference 0.0 km²" in m and "-0.0" not in m


def test_read_checks_tolerates_a_file_without_detail(tmp_path):
    path = tmp_path / "frame.csv"
    path.write_text("check,measured,reference,result\nparents,0 unit(s),ref,pass\n", encoding="utf-8", newline="")
    assert read_checks(path) == [{"check": "parents", "measured": "0 unit(s)", "reference": "ref",
                                  "result": "pass", "detail": ""}]
    path.write_text("check,measured,result\nparents,x,pass\n", encoding="utf-8", newline="")
    with pytest.raises(ValueError, match="reference"):
        read_checks(path)
    assert CHECK_COLUMNS == CSV_COLUMNS[:4]


def test_round_trip(built, tmp_path):
    _, _, f = built
    out = write_frame(f, tmp_path / "frame")
    assert sorted(p.name for p in out.iterdir()) == ["crosswalk.parquet", "frame.json", "grid.parquet",
                                                     "neighbours.parquet", "units.parquet"]
    raw = (out / "frame.json").read_bytes()
    assert b"\r" not in raw
    meta = json.loads(raw.decode("utf-8"))
    assert list(meta) == sorted(meta)
    assert meta["counts"]["units_by_level"] == {"0": 1, "1": 2, "2": 6}
    assert meta["crs"] == f.crs and meta["h3_res"] == TEST_RES
    g = read_frame(out)
    for attr in ("country", "provider", "version", "crs", "h3_res", "h3_parent_res",
                 "level_names", "level_names_plural"):
        assert getattr(g, attr) == getattr(f, attr), attr
    assert_geodataframe_equal(g.units, f.units)
    assert_geodataframe_equal(g.grid, f.grid)
    pd.testing.assert_frame_equal(g.crosswalk, f.crosswalk)
    pd.testing.assert_frame_equal(g.neighbours, f.neighbours)


# --- broken input: the right check fails and names the offender --------------------------------

def _set(uid, *, geom=None, parent=None, new_id=None):
    def change(rows, r):
        for row in rows:
            if row[0] == uid:
                if geom is not None:
                    row[2] = Polygon(r(*geom))
                if parent is not None:
                    row[1] = parent
                if new_id is not None:
                    row[0] = new_id
    return change


def _checks(change):
    rows = run_checks(build_frame(boundary_set("equator", change), h3_res=5))
    assert any_failed(rows)
    return {r["check"]: r for r in rows}


def test_overlap_fails_coverage():
    r = _checks(_set("XX2b", geom=(90, 0, 200, 100)))["coverage"]   # XX2b reaches 0.1 deg into XX1a
    assert r["result"] == "FAIL"
    assert "'XX1a' and 'XX2b' share" in r["measured"]


def test_gap_fails_coverage_and_area_sums():
    rows = _checks(_set("XX1a", geom=(0, 0, 80, 100)))             # XX1a stops 0.2 deg short
    assert rows["coverage"]["result"] == "FAIL"
    assert "bordering" in rows["coverage"]["measured"] and "'XX1a'" in rows["coverage"]["measured"]
    assert rows["area_sums"]["result"] == "FAIL"
    assert "level 2 (district)" in rows["area_sums"]["measured"]


def test_orphan_parent_fails_parents():
    rows = _checks(_set("XX2e", parent="XX9"))
    assert rows["parents"]["result"] == "FAIL"
    assert "'XX2e' (level 2) has parent_id 'XX9'" in rows["parents"]["measured"]
    assert rows["grid_mapping"]["result"] == "FAIL"                # its cells have no known province


def test_duplicate_id_fails_ids():
    rows = _checks(_set("XX1c", new_id="XX1a"))
    assert rows["ids_and_geometry"]["result"] == "FAIL"
    assert "'XX1a' appears 2 times at level 2" in rows["ids_and_geometry"]["measured"]


def test_coverage_is_clean_on_the_clean_input():
    assert check_coverage(build_frame(boundary_set("equator"), h3_res=4))["result"] == "pass"


# --- projection and resolution -----------------------------------------------------------------

def test_laea_for_pakistan():
    """Pakistan's outline (the union of the 7 province polygons in the parity fixture, Shrines
    commit c62afe95) has its area centroid at about 69.22 E, 29.91 N, so laea_for gives
    "+lat_0=30 +lon_0=69": the string the Shrines pipeline set by hand."""
    want = "+proj=laea +lat_0=30 +lon_0=69 +datum=WGS84 +units=m +no_defs"
    with gzip.open(PK_PROVINCES, "rt", encoding="utf-8") as fh:
        d = json.load(fh)
    outline = shapely.union_all(shapely.make_valid([shape(g) for g in d["geometry"]]))
    assert laea_for(outline) == want
    # A small square centred on the same point gives the same string.
    assert laea_for(shapely.box(69.12, 29.81, 69.32, 30.01)) == want
    # Accepts a GeoSeries; rounds halves up; works at 60 N.
    assert laea_for(gpd.GeoSeries([shapely.box(10, 60, 12, 62)], crs=4326)) == \
        "+proj=laea +lat_0=61 +lon_0=11 +datum=WGS84 +units=m +no_defs"


def test_distortion_small_near_centre_larger_far_away():
    crs = "+proj=laea +lat_0=30 +lon_0=69 +datum=WGS84 +units=m +no_defs"
    near = distortion(shapely.box(68, 29, 70, 31), crs)
    far = distortion(shapely.box(60, 20, 100, 50), crs)
    assert near["max_linear_scale_error"] < 1e-3
    assert far["max_linear_scale_error"] > near["max_linear_scale_error"]
    assert far["max_areal_scale_error"] < 1e-6                     # equal-area everywhere


def test_distortion_is_measured_over_the_study_area(built):
    _, _, f = built
    r = check_distortion(f)
    assert r["result"] == "pass"
    assert "over the study area" in r["measured"] and "bounding box" not in r["measured"]
    n_inside = int((f.crosswalk["assigned_by_nearest"] == 0).sum())
    assert f"({n_inside:,} cell centres and " in r["measured"]
    # Inside the outline the worst error is at most the bounding box's worst.
    outline = shapely.union_all(f.units.loc[f.units["level"] == 0].geometry.values)
    worst = float(r["measured"].split("error ")[1].split("%")[0]) / 100
    assert worst <= distortion(outline, f.crs)["max_linear_scale_error"] + 1e-12


def cross_set() -> BoundarySet:
    """A plus sign centred on (10 E, 0 N): arms 40 degrees long and 2 wide. Its bounding box's
    corners, about 28 degrees of arc from the centre, lie far outside it; its arm tips are 20."""
    arms = shapely.union_all([shapely.box(-10, -1, 30, 1), shapely.box(9, -20, 11, 20)])
    arms = shapely.segmentize(arms, 0.5)
    return BoundarySet(country="XXX", country_name="Crossland", provider="local", version="test",
                       licence="none", redistributable=True,
                       levels=[BoundaryLevel(0, "country", "countries", level_gdf([["X", None, arms]])),
                               BoundaryLevel(1, "region", "regions", level_gdf([["X1", "X", arms]]))])


def test_distortion_ignores_a_bounding_box_corner_outside_the_outline():
    f = build_frame(cross_set(), h3_res=3)
    assert f.crs == "+proj=laea +lat_0=0 +lon_0=10 +datum=WGS84 +units=m +no_defs"
    outline = f.units.loc[f.units["level"] == 0].geometry.iloc[0]
    bbox = distortion(outline, f.crs)
    assert bbox["max_linear_scale_error"] > DISTORTION_WARN           # the box's corner: about 3.1 %
    r = check_distortion(f)
    worst = float(r["measured"].split("error ")[1].split("%")[0]) / 100
    assert 0.014 < worst < 0.017                                       # the arm tips: about 1.55 %
    assert r["result"] == "pass"


def test_default_resolution():
    # Pakistan, about 880,000 km2: resolution 6 (about 24,400 expected cells; 7 would be ~170,500).
    assert default_resolution(880_000) == 6
    assert 24_000 < expected_cells(880_000, 6) < 25_000
    # India, about 3,290,000 km2: resolution 5 (about 13,000 cells), since 6 would be ~91,000.
    assert default_resolution(3_290_000) == 5
    assert 90_000 < expected_cells(3_290_000, 6) < 92_000
    assert default_resolution(10.0) == 7                              # never finer than 7
    assert default_resolution(5e8) == 3                               # never coarser than 3
    assert default_resolution(880_000, cap=20_000) == 5               # the cap decides
    exact = expected_cells(880_000, 6)
    assert default_resolution(880_000, cap=int(np.ceil(exact))) == 6
    assert default_resolution(880_000, cap=int(np.floor(exact))) == 5
    with pytest.raises(ValueError):
        default_resolution(0)


def test_default_resolution_used_when_none():
    f = build_frame(boundary_set("equator"), h3_res=None, cap=1_000)
    # About 52,500 km2: res 4 gives ~30 expected cells, res 5 ~208, so a cap of 1,000 picks 5.
    assert f.h3_res == 5 and f.h3_parent_res == 4
