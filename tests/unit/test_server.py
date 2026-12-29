"""The local server on the synthetic country of test_frame.py (no network).

Levels: 0 XX; 1 XX1, XX2; 2 XX1a, XX2b, XX1c, XX2d (with a hole), XX2e (in the hole), XX2f (island).
"""
from __future__ import annotations

import json
import os
import shutil
import threading

import h3
import pytest
from fastapi.testclient import TestClient
from shapely.geometry import shape
from test_frame import TEST_RES, boundary_set, sea_cell

from anora import project as proj
from anora.frame.build import build_frame
from anora.frame.checks import run_checks, write_checks
from anora.frame.display import display_path, level_geojson, write_display
from anora.frame.io import read_frame, write_frame
from anora.frame.model import BoundaryLevel
from anora.server import app as server_app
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
    assert p["country_name"] == "Unit XX"                # a frame folder: the one level-0 row's name
    assert p["level0_rows"] == 1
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
    assert fc["anora"]["parts_dropped"] == 0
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
    assert "content-encoding" not in r.headers                     # never compressed (127.0.0.1 only)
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
    assert r.status_code == 404
    assert r.json()["detail"] == "no unit with id 'XX2d' at level 1; it exists at level 2"
    r = client.get("/api/levels/7/units")
    assert r.json()["detail"] == "no level 7; the levels are 0, 1, 2"


def test_levels_text():
    assert server_app._levels_text([1]) == "level 1"
    assert server_app._levels_text([1, 2]) == "levels 1, 2"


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
        r = c.get("/api/units/XX1?level=0")
        assert r.status_code == 404 and r.json()["detail"].endswith("it exists at levels 1, 2")


def test_checks(client):
    body = client.get("/api/checks").json()
    assert body["source"] == "computed"                  # a frame folder has no checks/frame.csv
    rows = body["rows"]
    assert [r["check"] for r in rows] == ["parents", "coverage", "ids_and_geometry", "grid_mapping",
                                         "neighbours", "area_sums", "distortion"]
    for r in rows:
        assert set(r) == {"check", "measured", "reference", "result", "detail"}
        assert r["result"] == "pass"


def test_slow_checks_do_not_block_the_map(frame_dir, tmp_path, monkeypatch):
    """Each cached value has its own lock: geometry and the grid answer while the checks run."""
    release = threading.Event()
    started = threading.Event()

    def slow(frame):
        started.set()
        release.wait(60)
        return run_checks(frame)

    monkeypatch.setattr(server_app, "run_checks", slow)
    with TestClient(create_app(frame_dir, web_dist=tmp_path), base_url=BASE) as c:
        got = {}
        checks = threading.Thread(target=lambda: got.setdefault("checks", c.get("/api/checks")))
        checks.start()
        try:
            assert started.wait(30)
            other = threading.Thread(target=lambda: (got.setdefault("geometry", c.get("/api/levels/2/geometry")),
                                                     got.setdefault("grid", c.get("/api/grid"))))
            other.start()
            other.join(30)
            assert not other.is_alive(), "geometry and grid waited for the checks"
            assert got["geometry"].status_code == 200 and got["grid"].status_code == 200
            assert "checks" not in got                         # still running
        finally:
            release.set()
            checks.join(60)
        assert got["checks"].json()["source"] == "computed"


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


def test_not_built_page_speaks_to_an_installed_user_too(client):
    assert "install it again from the release's" in client.get("/").text


def test_the_map_inside_the_package_comes_before_the_checkouts(frame_dir, tmp_path, monkeypatch):
    package, checkout = tmp_path / "package_web", tmp_path / "checkout_dist"
    for d, title in ((package, "from the wheel"), (checkout, "from the checkout")):
        d.mkdir()
        (d / "index.html").write_text(f"<!doctype html><title>{title}</title>", encoding="utf-8")
    monkeypatch.setattr(server_app, "PACKAGE_WEB_DIST", package)
    monkeypatch.setattr(server_app, "DEFAULT_WEB_DIST", checkout)
    with TestClient(create_app(frame_dir), base_url=BASE) as c:
        assert "from the wheel" in c.get("/").text
    (package / "index.html").unlink()                              # a checkout: no anora/web in the package
    with TestClient(create_app(frame_dir), base_url=BASE) as c:
        assert "from the checkout" in c.get("/").text


def test_serves_built_front_end(frame_dir, tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>built</title>", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "a.js").write_text("console.log(1)", encoding="utf-8")
    with TestClient(create_app(frame_dir, web_dist=tmp_path), base_url=BASE) as c:
        index = c.get("/")
        assert "built" in index.text
        assert index.headers["cache-control"] == "no-cache"         # a rebuilt front end is picked up
        asset = c.get("/assets/a.js")
        assert asset.text == "console.log(1)"
        assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"   # hashed names
        assert c.get("/assets/missing.js").headers["cache-control"] == "no-cache"
        assert c.get("/api/project").status_code == 200            # the API still wins over the mount


def test_geometry_is_never_gzipped_and_is_utf8(client):
    r = client.get("/api/levels/2/geometry", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200
    assert "content-encoding" not in r.headers and "vary" not in r.headers
    assert int(r.headers["content-length"]) == len(r.content)
    assert len(json.loads(r.content.decode("utf-8"))["features"]) == len(L2)
    names = [m.cls.__name__ for m in client.app.user_middleware]
    assert "CacheControl" in names and not any("GZip" in n for n in names)


API_PATHS = ["/api/project", "/api/levels/2/units", "/api/levels/2/geometry", "/api/grid",
             "/api/units/XX2d", "/api/checks"]


@pytest.mark.parametrize("path", API_PATHS)
def test_api_etag_and_304(client, path):
    """Each API response has an ETag and Cache-Control: no-cache; the same tag in If-None-Match
    gets 304 with no body; another tag gets the body again."""
    r = client.get(path)
    assert r.status_code == 200
    tag = r.headers["etag"]
    assert tag.startswith('"') and tag.endswith('"') and len(tag) > 10
    assert r.headers["cache-control"] == "no-cache"
    assert tag == server_app.etag_of(r.content)                    # the tag is the body's hash
    again = client.get(path, headers={"If-None-Match": tag})
    assert again.status_code == 304 and again.content == b""
    assert again.headers["etag"] == tag and again.headers["cache-control"] == "no-cache"
    assert client.get(path, headers={"If-None-Match": f'W/{tag}, "other"'}).status_code == 304
    other = client.get(path, headers={"If-None-Match": '"not-this-one"'})
    assert other.status_code == 200 and other.content == r.content


def test_etags_differ_between_bodies(client):
    tags = {client.get(p).headers["etag"] for p in API_PATHS}
    assert len(tags) == len(API_PATHS)
    assert client.get("/api/levels/1/geometry").headers["etag"] != client.get("/api/levels/2/geometry").headers["etag"]


def test_etag_changes_when_the_frame_is_rebuilt(frame_dir, tmp_path):
    """A frame rebuilt differently (here at another resolution) serves another tag."""
    other = write_frame(build_frame(boundary_set("equator"), h3_res=TEST_RES - 1), tmp_path / "f")
    with TestClient(create_app(frame_dir, web_dist=tmp_path), base_url=BASE) as a, \
            TestClient(create_app(other, web_dist=tmp_path), base_url=BASE) as b:
        assert a.get("/api/grid").headers["etag"] != b.get("/api/grid").headers["etag"]
        # and the same frame read again serves the same tag
    with TestClient(create_app(frame_dir, web_dist=tmp_path), base_url=BASE) as c:
        tag = c.get("/api/grid").headers["etag"]
    with TestClient(create_app(frame_dir, web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/grid", headers={"If-None-Match": tag}).status_code == 304


def test_errors_are_not_cached(client):
    r = client.get("/api/units/NOPE")
    assert r.status_code == 404 and r.headers["cache-control"] == "no-cache" and "etag" not in r.headers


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
        assert p["level0_rows"] == 2
        w, e = (c.get(f"/api/units/{u}").json() for u in ("XW", "XE"))
        assert w["n_cells"] == c.get("/api/units/XX1").json()["n_cells"] > 0
        assert e["n_cells"] == c.get("/api/units/XX2").json()["n_cells"] > 0
        assert w["n_cells"] + e["n_cells"] == p["grid"]["n_cells"]
        assert [k["unit_id"] for k in w["children"]["units"]] == ["XX1"]


# --- a project folder: anora.toml, checks/frame.csv, build/frame with its display geometry ------

def make_project(folder, frame_dir) -> proj.Project:
    """A project around the synthetic frame: anora.toml names the country "Testland" (the level-0
    row is called "Unit XX"), and build/frame is a copy of `frame_dir`."""
    f = read_frame(frame_dir)
    p = proj.Project(folder=folder, country="XXX", country_name="Testland", provider="local",
                     provider_version="test", licence="none", redistributable=True, crs=f.crs,
                     h3_res=f.h3_res, h3_parent_res=f.h3_parent_res, cell_cap=60_000,
                     level_names=f.level_names, level_names_plural=f.level_names_plural)
    p.save()
    shutil.copytree(frame_dir, p.frame_dir)
    return p


def _age(path, seconds: float) -> None:
    t = path.stat().st_mtime - seconds
    os.utime(path, (t, t))


def test_project_folder_gives_the_country_name_from_anora_toml(frame_dir, tmp_path):
    make_project(tmp_path / "p", frame_dir)
    with TestClient(create_app(tmp_path / "p", web_dist=tmp_path), base_url=BASE) as c:
        p = c.get("/api/project").json()
        assert p["country_name"] == "Testland" and p["level0_rows"] == 1
        assert p["levels"][2]["n_units"] == 6


def test_project_carries_the_licence_and_the_pinned_sources(frame_dir, tmp_path):
    p = make_project(tmp_path / "p", frame_dir)
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        b = c.get("/api/project").json()["boundaries"]
    assert b == {"licence": "none", "redistributable": True, "crs": p.crs, "sources": []}  # no sources.tsv yet
    src = proj.SourceFile(key="k", url="https://example.org/f.gpkg", path=p.folder / "build" / "f.gpkg",
                          sha256="ab" * 32, fetched="2026-12-01T00:00:00+00:00", publisher="Pub",
                          licence="CC BY", licence_url="https://example.org/licence", note="n")
    proj.write_sources(p, [src])
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        s = c.get("/api/project").json()["boundaries"]["sources"]
    assert s == [{"key": "k", "url": "https://example.org/f.gpkg", "sha256": "ab" * 32,
                  "fetched": "2026-12-01T00:00:00+00:00", "publisher": "Pub", "licence": "CC BY",
                  "licence_url": "https://example.org/licence"}]          # never the local path


def test_a_frame_folder_has_no_boundaries_block(client):
    assert client.get("/api/project").json()["boundaries"] is None


def test_checks_read_from_the_project_file_when_it_is_fresh(frame_dir, tmp_path, monkeypatch):
    p = make_project(tmp_path / "p", frame_dir)
    rows = run_checks(read_frame(p.frame_dir))
    rows[0]["measured"] = "written at build time"                  # tells the file from a new run
    write_checks(rows, p.checks_path)

    def refuse(frame):
        raise AssertionError("the checks were recomputed although checks/frame.csv is fresh")

    monkeypatch.setattr(server_app, "run_checks", refuse)
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        body = c.get("/api/checks").json()
    assert body["source"] == "file"
    assert body["rows"][0]["measured"] == "written at build time"
    assert body["rows"] == rows


def test_checks_computed_when_the_project_file_is_stale_or_missing(frame_dir, tmp_path):
    p = make_project(tmp_path / "p", frame_dir)
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        body = c.get("/api/checks").json()
    assert body["source"] == "computed" and "does not exist" in body["note"]
    write_checks([{"check": "parents", "measured": "old", "reference": "", "result": "pass"}], p.checks_path)
    _age(p.checks_path, 3600)                                      # older than frame.json
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        body = c.get("/api/checks").json()
    assert body["source"] == "computed" and "older than frame.json" in body["note"]
    assert len(body["rows"]) == 7


def test_checks_file_without_detail_column_is_read(frame_dir, tmp_path):
    """A checks/frame.csv written before the detail column existed still serves."""
    p = make_project(tmp_path / "p", frame_dir)
    p.checks_path.parent.mkdir(parents=True, exist_ok=True)
    p.checks_path.write_text("check,measured,reference,result\nparents,0 unit(s) without exactly one parent,"
                             "ref,pass\n", encoding="utf-8", newline="")
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        body = c.get("/api/checks").json()
    assert body["source"] == "file"
    assert body["rows"] == [{"check": "parents", "measured": "0 unit(s) without exactly one parent",
                             "reference": "ref", "result": "pass", "detail": ""}]


def test_geometry_served_from_the_display_file_when_fresh(frame_dir, tmp_path, monkeypatch):
    p = make_project(tmp_path / "p", frame_dir)
    written = write_display(read_frame(p.frame_dir), p.frame_dir)
    assert [w[0].name for w in written] == ["level_0.geojson", "level_1.geojson", "level_2.geojson"]
    # The file holds what the endpoint would compute.
    assert display_path(p.frame_dir, 2).read_bytes() == level_geojson(read_frame(p.frame_dir), 2)
    # Mark level 2's file, then make sure the server serves it and does not simplify.
    fc = json.loads(display_path(p.frame_dir, 2).read_bytes())
    fc["anora"]["method"] = "from the file"
    display_path(p.frame_dir, 2).write_bytes(json.dumps(fc, separators=(",", ":")).encode("utf-8"))

    def refuse(frame, level):
        raise AssertionError(f"level {level} was simplified although its display file is fresh")

    monkeypatch.setattr(server_app, "level_geojson", refuse)
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/levels/2/geometry").json()["anora"]["method"] == "from the file"


def test_stale_display_file_is_not_served(frame_dir, tmp_path):
    p = make_project(tmp_path / "p", frame_dir)
    write_display(read_frame(p.frame_dir), p.frame_dir)
    path = display_path(p.frame_dir, 2)
    path.write_bytes(b'{"stale":true}')
    _age(path, 3600)                                               # older than units.parquet
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        fc = c.get("/api/levels/2/geometry").json()
    assert fc["type"] == "FeatureCollection" and len(fc["features"]) == len(L2)


def test_serve_takes_the_next_free_port_and_says_so_after_the_bind(monkeypatch, capsys, tmp_path):
    """PLAN_1_0 A5: the server binds 127.0.0.1 first (the asked port, else the next free one up to 8799), then
    prints the ready line with the port it holds, and hands uvicorn the bound socket."""
    import socket

    import uvicorn
    held = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    port = server_app.DEFAULT_PORT                     # 8750, or the first port after it nothing else holds
    while True:
        try:
            held.bind(("127.0.0.1", port))
            break
        except OSError:
            port += 1
    held.listen()
    seen = {}

    def run(self, sockets=None):
        seen["port"] = sockets[0].getsockname()[1]
        seen["out"] = capsys.readouterr().out          # the ready line was printed before uvicorn ran
        with socket.create_connection(("127.0.0.1", seen["port"]), timeout=5):
            pass                                       # already listening: a browser's request waits in the queue
        sockets[0].close()

    monkeypatch.setattr(uvicorn.Server, "run", run)
    monkeypatch.setattr(server_app, "create_app", lambda *a, **k: object())
    monkeypatch.setattr(server_app, "start_log", lambda *a: None)      # no log file in the user's settings folder
    try:
        server_app.serve(tmp_path, port=port, open_browser=False)
        with pytest.raises(OSError, match="no free port"):
            server_app.bind_port(port, last=port)
    finally:
        held.close()
    assert seen["port"] > port
    assert f"at http://127.0.0.1:{seen['port']}/?once=" in seen["out"] and f"port {port} is in use" in seen["out"]
