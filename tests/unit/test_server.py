"""The local server on the synthetic country of test_frame.py (no network).

Levels: 0 XX; 1 XX1, XX2; 2 XX1a, XX2b, XX1c, XX2d (with a hole), XX2e (in the hole), XX2f (island).
"""
from __future__ import annotations

import json
import shutil

import h3
import pytest
from fastapi.testclient import TestClient
from shapely.geometry import shape
from test_frame import TEST_RES, boundary_set, sea_cell

from anora.frame.build import build_frame
from anora.frame.io import write_frame
from anora.frame.model import BoundaryLevel
from anora.server.app import COORD_DECIMALS, create_app, simplify_tolerance

BASE = "http://127.0.0.1:8750"
L2 = ["XX1a", "XX1c", "XX2b", "XX2d", "XX2e", "XX2f"]


@pytest.fixture(scope="module")
def frame_dir(tmp_path_factory):
    bs = boundary_set("equator")
    f = build_frame(bs, h3_res=TEST_RES, extra_cells=[sea_cell("equator")])
    return write_frame(f, tmp_path_factory.mktemp("frame"))


@pytest.fixture(scope="module")
def client(frame_dir, tmp_path_factory):
    empty = tmp_path_factory.mktemp("no_dist")          # no index.html: the "not built" page
    with TestClient(create_app(frame_dir, web_dist=empty), base_url=BASE) as c:
        yield c


def test_project(client):
    r = client.get("/api/project")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    p = r.json()
    assert p["country"] == "XXX" and p["provider"] == "local" and p["version"] == "test"
    assert p["country_name"] == "Unit XX"
    assert [(lv["level"], lv["name"], lv["n_units"]) for lv in p["levels"]] == [
        (0, "country", 1), (1, "province", 2), (2, "district", 6)]
    assert p["levels"][2]["name_plural"] == "districts"
    assert p["grid"]["h3_res"] == TEST_RES
    assert p["grid"]["n_cells"] == p["meta"]["counts"]["grid"] > 0
    assert p["grid"]["n_assigned_by_nearest"] == 1
    assert p["meta"]["format_version"] == 1
    assert p["study_area"] is None                       # no study_area.json beside the frame
    minx, miny, maxx, maxy = p["bounds"]
    assert minx == pytest.approx(10.0) and maxx == pytest.approx(13.5)
    assert miny == pytest.approx(0.0) and maxy == pytest.approx(2.0)


def test_level_units(client):
    rows = client.get("/api/levels/2/units").json()
    assert sorted(r["unit_id"] for r in rows) == L2
    for r in rows:
        assert set(r) == {"unit_id", "name", "name_alt", "parent_id", "area_km2"}
        assert r["name_alt"] is None and r["area_km2"] > 0
    assert {r["unit_id"]: r["parent_id"] for r in rows}["XX2e"] == "XX2"
    top = client.get("/api/levels/0/units").json()
    assert len(top) == 1 and top[0]["parent_id"] is None
    assert client.get("/api/levels/7/units").status_code == 404


def _coords(geom: dict):
    def walk(x):
        if isinstance(x[0], (int, float)):
            yield x
        else:
            for y in x:
                yield from walk(y)
    yield from walk(geom["coordinates"])


@pytest.mark.parametrize("level,ids", [(0, ["XX"]), (1, ["XX1", "XX2"]), (2, L2)])
def test_level_geometry(client, level, ids):
    r = client.get(f"/api/levels/{level}/geometry")
    assert r.status_code == 200
    fc = r.json()
    assert fc["type"] == "FeatureCollection"
    assert fc["anora"]["method"] == "shapely.coverage_simplify"
    assert fc["anora"]["tolerance_m"] > 0
    assert sorted(f["properties"]["unit_id"] for f in fc["features"]) == ids
    for f in fc["features"]:
        assert set(f["properties"]) == {"unit_id", "name", "parent_id"}
        g = shape(f["geometry"])
        assert g.geom_type in ("Polygon", "MultiPolygon") and not g.is_empty and g.area > 0
        for x, y in _coords(f["geometry"]):
            assert round(x, COORD_DECIMALS) == x and round(y, COORD_DECIMALS) == y
    # Cached: the second response is the same bytes.
    assert client.get(f"/api/levels/{level}/geometry").content == r.content


def test_geometry_neighbours_still_share_edges(client):
    """Coverage simplification keeps shared edges shared: no gaps or overlaps appear."""
    fc = client.get("/api/levels/2/geometry").json()
    g = {f["properties"]["unit_id"]: shape(f["geometry"]) for f in fc["features"]}
    assert g["XX1a"].intersection(g["XX2b"]).length > 0.9          # the 1-degree edge between them
    assert g["XX1a"].intersection(g["XX2b"]).area == pytest.approx(0, abs=1e-9)
    assert g["XX2d"].intersection(g["XX2e"]).area == pytest.approx(0, abs=1e-9)
    assert g["XX2d"].union(g["XX2e"]).area == pytest.approx(1.0, rel=1e-3)   # the hole stays filled
    # Densified straight edges (a vertex every 0.01 degree) lose their collinear vertices.
    assert len(list(_coords(fc["features"][0]["geometry"]))) < 50


def test_simplify_tolerance_rule():
    assert simplify_tolerance([]) == 20.0
    assert simplify_tolerance([1.0, 400.0, 1e9]) == pytest.approx(0.004 * 20_000)   # median 400 km2
    assert simplify_tolerance([0.0001]) == 20.0                                # floor
    assert simplify_tolerance([1e9]) == 5000.0                                 # ceiling


def test_grid(client, frame_dir):
    r = client.get("/api/grid", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200
    assert r.headers.get("content-encoding") == "gzip"
    g = r.json()
    assert set(g) == {"h3_res", "cells", "units", "assigned_by_nearest"}
    assert g["h3_res"] == TEST_RES
    n = len(g["cells"])
    assert n == client.get("/api/project").json()["grid"]["n_cells"]
    assert set(g["units"]) == {"l1", "l2"}
    assert len(g["units"]["l1"]) == len(g["units"]["l2"]) == len(g["assigned_by_nearest"]) == n
    assert len(set(g["cells"])) == n and all(h3.is_valid_cell(c) for c in g["cells"])
    i = g["cells"].index(sea_cell("equator"))
    assert g["assigned_by_nearest"][i] == 1
    assert (g["units"]["l1"][i], g["units"]["l2"][i]) == ("XX2", "XX2f")
    assert sum(g["assigned_by_nearest"]) == 1
    assert set(g["units"]["l2"]) <= set(L2)


def test_unit_card(client):
    c = client.get("/api/units/XX2d").json()
    assert c["unit"]["unit_id"] == "XX2d" and c["unit"]["level"] == 2
    assert c["unit"]["level_name"] == "district" and c["unit"]["parent_id"] == "XX2"
    assert c["unit"]["area_km2"] > 0 and len(c["unit"]["bbox"]) == 4
    assert [(a["unit_id"], a["level"], a["level_name"]) for a in c["ancestors"]] == [
        ("XX", 0, "country"), ("XX2", 1, "province")]
    assert sorted(n["unit_id"] for n in c["neighbours"]) == ["XX1a", "XX1c", "XX2b", "XX2e"]
    assert all(n["name"] == f"Unit {n['unit_id']}" for n in c["neighbours"])
    assert c["children"]["level"] is None and c["children"]["units"] == []
    assert c["n_cells"] > 0
    assert c["levels_with_this_id"] == [2]


def test_card_of_a_parent_and_the_country(client):
    p = client.get("/api/units/XX2").json()
    assert [k["unit_id"] for k in p["children"]["units"]] == ["XX2b", "XX2d", "XX2e", "XX2f"]
    assert p["children"]["level_name_plural"] == "districts"
    assert [n["unit_id"] for n in p["neighbours"]] == ["XX1"]
    kids = sum(client.get(f"/api/units/{k}").json()["n_cells"] for k in ("XX2b", "XX2d", "XX2e", "XX2f"))
    assert p["n_cells"] == kids
    c = client.get("/api/units/XX").json()
    assert c["ancestors"] == [] and c["neighbours"] == []
    assert c["n_cells"] == client.get("/api/project").json()["grid"]["n_cells"]
    island = client.get("/api/units/XX2f").json()
    assert island["neighbours"] == []


def test_unknown_unit_is_404(client):
    r = client.get("/api/units/NOPE")
    assert r.status_code == 404
    assert "NOPE" in r.json()["detail"]
    r = client.get("/api/units/XX2d?level=1")
    assert r.status_code == 404 and "level(s) [2]" in r.json()["detail"]


def test_same_id_at_two_levels(tmp_path):
    """An id used at levels 1 and 2: the finest by default, the other with ?level=."""
    bs = boundary_set("equator")
    l2 = bs.levels[2].units
    l2.loc[l2["unit_id"] == "XX2f", "unit_id"] = "XX1"
    f = build_frame(bs, h3_res=5)
    with TestClient(create_app(write_frame(f, tmp_path / "f"), web_dist=tmp_path), base_url=BASE) as c:
        fine = c.get("/api/units/XX1").json()
        assert fine["unit"]["level"] == 2 and fine["levels_with_this_id"] == [1, 2]
        assert [a["unit_id"] for a in fine["ancestors"]] == ["XX", "XX2"]
        coarse = c.get("/api/units/XX1?level=1").json()
        assert coarse["unit"]["level"] == 1
        assert [k["unit_id"] for k in coarse["children"]["units"]] == ["XX1a", "XX1c"]


def test_checks(client):
    rows = client.get("/api/checks").json()
    assert [r["check"] for r in rows] == ["parents", "coverage", "ids_and_geometry", "grid_mapping",
                                         "neighbours", "area_sums", "distortion"]
    for r in rows:
        assert set(r) == {"check", "measured", "reference", "result"}
        assert r["result"] == "pass"


def test_host_guard(client):
    for host in ("evil.example", "127.0.0.1.evil.example", "localhost.evil.example"):
        r = client.get("/api/project", headers={"Host": host})
        assert r.status_code == 400, host
        assert "refused" in r.json()["detail"]
    for host in ("localhost:8750", "127.0.0.1", "LOCALHOST"):
        assert client.get("/api/project", headers={"Host": host}).status_code == 200, host
    with TestClient(client.app) as default:                     # Host: testserver
        assert default.get("/api/project").status_code == 400


def test_not_built_page(client):
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "npm run build" in r.text


def test_serves_built_front_end(frame_dir, tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>built</title>", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "a.js").write_text("console.log(1)", encoding="utf-8")
    with TestClient(create_app(frame_dir, web_dist=tmp_path), base_url=BASE) as c:
        assert "built" in c.get("/").text
        assert c.get("/assets/a.js").text == "console.log(1)"
        assert c.get("/api/project").status_code == 200            # the API still wins over the mount


def test_geometry_gzips_and_is_utf8(client):
    r = client.get("/api/levels/2/geometry", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"
    plain = client.get("/api/levels/2/geometry", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers
    assert r.content == plain.content                              # the client decompressed it
    assert len(json.loads(plain.content.decode("utf-8"))["features"]) == len(L2)


STUDY_AREA = {
    "all_level0_included": False,
    "level0_included": [{"id": "XX", "name": "Testland"}],
    "level0_excluded": [{"id": "ZZ", "name": "Elsewhere"}],
    "note": "",
}


def test_study_area_is_passed_through(frame_dir, tmp_path):
    """build/frame/study_area.json (written by anora.project) appears in /api/project as written."""
    folder = tmp_path / "frame"
    shutil.copytree(frame_dir, folder)
    (folder / "study_area.json").write_text(json.dumps(STUDY_AREA, ensure_ascii=False) + "\n",
                                            encoding="utf-8", newline="\n")
    with TestClient(create_app(folder, web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/project").json()["study_area"] == STUDY_AREA


def test_unreadable_study_area_fails_loudly(frame_dir, tmp_path):
    folder = tmp_path / "frame"
    shutil.copytree(frame_dir, folder)
    (folder / "study_area.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="study_area.json"):
        create_app(folder, web_dist=tmp_path)


def test_two_level0_rows_count_their_own_cells(tmp_path):
    """A study area can keep several level-0 rows: each row's cells are those of its level-1 units."""
    bs = boundary_set("equator")
    l1 = bs.levels[1].units
    west = l1[l1["unit_id"] == "XX1"].geometry.iloc[0]
    east = l1[l1["unit_id"] == "XX2"].geometry.iloc[0]
    l0 = bs.levels[0].units.iloc[[0, 0]].reset_index(drop=True)
    l0["unit_id"] = ["XW", "XE"]
    l0["name"] = ["West", "East"]
    l0 = l0.set_geometry([west, east], crs=4326)
    bs.levels[0] = BoundaryLevel(0, "country", "countries", l0)
    l1.loc[l1["unit_id"] == "XX1", "parent_id"] = "XW"
    l1.loc[l1["unit_id"] == "XX2", "parent_id"] = "XE"
    f = build_frame(bs, h3_res=5)
    with TestClient(create_app(write_frame(f, tmp_path / "f"), web_dist=tmp_path), base_url=BASE) as c:
        p = c.get("/api/project").json()
        assert p["country_name"] is None and p["levels"][0]["n_units"] == 2
        w, e = (c.get(f"/api/units/{u}").json() for u in ("XW", "XE"))
        assert w["n_cells"] == c.get("/api/units/XX1").json()["n_cells"] > 0
        assert e["n_cells"] == c.get("/api/units/XX2").json()["n_cells"] > 0
        assert w["n_cells"] + e["n_cells"] == p["grid"]["n_cells"]
        assert [k["unit_id"] for k in w["children"]["units"]] == ["XX1"]
