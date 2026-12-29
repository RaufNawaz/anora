"""The endpoints of anora.server.ingest_routes on the synthetic country of tests/synthetic_project.py
(36 squares D<c><r>, 60-66 E, 40-46 N; provinces P0-P2; H3 resolution 3): uploads of every kind,
/add for each kind, /import replaying it, and the per-level and hexagon layer."""
from __future__ import annotations

import io
import shutil
import zipfile

import geopandas as gpd
import openpyxl
import pytest
from fastapi.testclient import TestClient
from shapely.geometry import box
from test_ingest_points import synthetic
from test_ingest_raster import tif, values
from test_server import BASE

from anora import project as proj
from anora.ingest import recipe as rc
from anora.server.app import create_app

W = {"X-Anora": "1"}
POINTS = b"id,lat,lon,kind\n1,40.5,60.5,U\n2,40.2,60.7,R\n3,45.5,65.5,U\n"


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    return synthetic(tmp_path_factory.mktemp("syn") / "p")


@pytest.fixture
def setup(template, tmp_path):
    shutil.copytree(template.folder, tmp_path / "p")
    p = proj.load(tmp_path / "p")
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        yield p, c


def upload(c, name, body, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    return c.post(f"/api/datasets?filename={name}" + (f"&{q}" if q else ""), content=body, headers=W)


def xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook()
    wb.active.title = "notes"
    wb.active.append(["read me"])
    ws = wb.create_sheet("data")
    for r in (["code", "pop"], ["D00", 1], ["D55", 2]):
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def shapefile_zip(tmp_path) -> bytes:
    gpd.GeoDataFrame({"zid": ["A", "B"], "people": [10.0, 20.0]}, geometry=[box(60, 40, 63, 46), box(63, 40, 66, 46)],
                     crs=4326).to_file(tmp_path / "zones.shp")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in tmp_path.glob("zones.*"):
            z.write(f, f.name)
    return buf.getvalue()


def test_uploads_of_every_kind(setup, tmp_path):
    _, c = setup
    r = upload(c, "pop.xlsx", xlsx_bytes())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["kind"] == "table" and d["format"] == "xlsx" and d["sheets"] == ["notes", "data"] and d["sheet"] == "notes"
    d = upload(c, "pop.xlsx", xlsx_bytes(), sheet="data").json()
    assert d["columns"] == ["code", "pop"] and d["rows"] == [["D00", 1], ["D55", 2]] and d["n_rows"] == 2
    d = upload(c, "lights.tif", tif(tmp_path / "l.tif", values()).read_bytes()).json()
    assert d["kind"] == "raster" and d["raster"]["crs"] == "EPSG:4326" and d["raster"]["width"] == 50
    assert d["raster"]["resolution"] == "468-arc-second" and d["columns"] == []
    d = upload(c, "zones.zip", shapefile_zip(tmp_path)).json()
    assert d["kind"] == "polygons" and d["columns"] == ["zid", "people"] and d["n_rows"] == 2 and "4326" in d["crs"]
    d = upload(c, "pts.csv", POINTS).json()
    assert d["kind"] == "table" and d["columns"] == ["id", "lat", "lon", "kind"]
    for name, body in (("x.tif", b"code,pop\n1,2\n"), ("x.zip", b"not a zip"), ("x.xlsx", b"code\n1\n")):
        r = upload(c, name, body)
        assert r.status_code == 400, (name, r.text)
    assert upload(c, "x.shp", b"...").status_code == 400 and "zip the .shp" in upload(c, "x.shp", b"...").text
    # A CSV not in UTF-8: the preview names the reading it found (never applied unasked: the import states it)
    d = upload(c, "latin.csv", "code\nSão\n".encode("cp1252")).json()
    assert d["dialect"]["encoding"] == "latin-1" and d["rows"] == [["São"]] and "Latin-1" in d["dialect"]["found"]
    assert upload(c, "none.csv", b"code\nx\x81\n").status_code == 422                  # fits no encoding
    assert "fits none" in upload(c, "none.csv", b"code\nx\x81\n").json()["detail"]


def test_a_csv_read_as_chosen_and_recorded(setup):
    p, c = setup
    body = "code;pop\nD00;1,5\nD55;2,25\n".encode("cp1252")
    d = upload(c, "pop.csv", body).json()
    assert d["dialect"] == {"encoding": "utf-8", "delimiter": ";", "decimal": ",",
                            "found": d["dialect"]["found"]} and "decimal comma" in d["dialect"]["found"]
    assert d["columns"] == ["code", "pop"] and d["rows"] == [["D00", "1,5"], ["D55", "2,25"]]
    d = upload(c, "pop.csv", body, encoding="windows-1252", delimiter="%3B", decimal="%2C").json()
    assert d["dialect"]["encoding"] == "windows-1252" and d["dialect"]["found"].endswith("as chosen.")
    r = upload(c, "pop.csv", body, encoding="utf-16")                                    # a reading that does not fit
    assert r.status_code == 422 and "byte-order mark" in r.json()["detail"]
    r = c.post("/api/datasets/pop/add", headers=W, json={"kind": "table", "sha256": d["sha256"], "filename": "pop.csv",
                                                         "level": 2, "key_column": "code", "by": "code",
                                                         "delimiter": ";", "decimal": ","})
    assert r.status_code == 200 and not r.json()["failed"] and r.json()["layer"], r.text
    assert c.get("/api/datasets/pop/layer/pop?level=2").json()["D55"] == 2.25
    toml = rc.recipe_path(p, "pop").read_text(encoding="utf-8")
    assert 'delimiter = ";"' in toml and 'decimal = ","' in toml and "encoding" not in toml
    (ds,) = c.get("/api/datasets").json()
    assert (ds["delimiter"], ds["decimal"], ds["encoding"]) == (";", ",", None)


def test_points_add_import_and_layers(setup):
    p, c = setup
    sha = upload(c, "pts.csv", POINTS).json()["sha256"]
    r = c.post("/api/datasets/pts/add", headers=W, json={"kind": "points", "sha256": sha, "filename": "pts.csv",
                                                         "lat": "lat", "lon": "lon"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["kind"] == "points" and not d["failed"] and d["layer"] and d["rows"] == [] and d["unresolved"] == 0
    assert d["columns"][0]["name"] == "n_pts" and d["columns"][0]["count"] is True
    assert {x["check"] for x in d["checks"]} >= {"coordinates", "range", "outside", "duplicates", "counted_hex"}
    lv2 = c.get("/api/datasets/pts/layer/n_pts?level=2").json()
    assert len(lv2) == 36 and lv2["D00"] == 2 and lv2["D55"] == 1 and lv2["D10"] == 0
    assert c.get("/api/datasets/pts/layer/n_pts?level=0").json() == {"XX": 3.0}
    hexes = c.get("/api/datasets/pts/layer/n_pts?level=hex").json()
    assert list(hexes) == c.get("/api/grid").json()["cells"] and sum(hexes.values()) == 3
    assert c.get("/api/datasets/pts/layer/n_pts?level=9").status_code == 404
    assert c.get("/api/datasets/pts/layer/n_pts?level=x").status_code == 400
    assert c.get("/api/datasets/pts/layer/nope?level=2").status_code == 404
    r = c.post("/api/datasets/pts/import", headers=W)                           # replays: no matching step
    assert r.status_code == 200 and not r.json()["failed"] and r.json()["layer"]
    (ds,) = c.get("/api/datasets").json()
    assert ds["kind"] == "points" and ds["level"] is None and ds["options"]["contains_coordinates"] is True
    # DHS displacement on the dataset's own file (no upload), and its errors
    r = c.post("/api/datasets/pts/add", headers=W, json={"kind": "points", "lat": "lat", "lon": "lon",
                                                         "urban_column": "kind", "displacement": "dhs"})
    assert r.status_code == 200 and r.json()["columns"][0]["modelled"] is True
    for body, status in (({"kind": "points", "lat": "lat"}, 400), ({"kind": "nope"}, 400),
                         ({"kind": "points", "lat": "lat", "lon": "lon", "displacement": "dhs"}, 400),
                         ({"kind": "points", "sha256": "0" * 64, "filename": "x.csv", "lat": "a", "lon": "b"}, 404)):
        r = c.post("/api/datasets/pts/add", headers=W, json=body)
        assert r.status_code == status, (body, r.text)
    assert c.post("/api/datasets/new/add", headers=W, json={"kind": "points", "lat": "a", "lon": "b"}).status_code == 404
    # the dataset's own file, changed since it was pinned: refused, not re-pinned
    src = rc.source_path(p, rc.read_recipe(p, "pts"))
    src.write_bytes(src.read_bytes() + b"9,40.5,60.5,urban\n")
    r = c.post("/api/datasets/pts/add", headers=W, json={"kind": "points", "lat": "lat", "lon": "lon"})
    assert r.status_code == 400 and "the recipe is pinned to the recorded file" in r.text, r.text


def test_raster_with_weights_polygons_and_an_excel_table(setup, tmp_path):
    _, c = setup
    sha = upload(c, "pm.tif", tif(tmp_path / "pm.tif", values(1)).read_bytes()).json()["sha256"]
    wsha = upload(c, "pop.tif", tif(tmp_path / "pop.tif", values(2)).read_bytes()).json()["sha256"]
    r = c.post("/api/datasets/pm/add", headers=W, json={"kind": "raster", "sha256": sha, "filename": "pm.tif",
                                                        "weights_sha256": wsha, "weights_filename": "pop.tif"})
    assert r.status_code == 200 and not r.json()["failed"], r.text
    assert "by the cell's value in pop.tif" in r.json()["columns"][0]["method"]
    assert c.post("/api/datasets/pm/import", headers=W).json()["layer"]          # the weights are replayed too
    assert len(c.get("/api/datasets/pm/layer/pm_mean?level=1").json()) == 3

    zsha = upload(c, "zones.zip", shapefile_zip(tmp_path)).json()["sha256"]
    r = c.post("/api/datasets/zones/add", headers=W, json={"kind": "polygons", "sha256": zsha, "filename": "zones.zip",
                                                           "id_column": "zid", "extensive": ["people"]})
    assert r.status_code == 200 and not r.json()["failed"], r.text
    assert c.get("/api/datasets/zones/layer/people?level=0").json()["XX"] == pytest.approx(30.0, rel=1e-9)
    r = c.post("/api/datasets/zones/add", headers=W, json={"kind": "polygons", "sha256": zsha, "filename": "zones.zip",
                                                           "id_column": "zid", "extensive": "people"})
    assert r.status_code == 400 and "list of column names" in r.text

    xsha = upload(c, "pop.xlsx", xlsx_bytes()).json()["sha256"]
    r = c.post("/api/datasets/xl/add", headers=W, json={"kind": "table", "sha256": xsha, "filename": "pop.xlsx",
                                                        "sheet": "data", "level": 2, "key_column": "code", "by": "code"})
    assert r.status_code == 200 and r.json()["layer"] and r.json()["rows"][0]["how"] == "exact_code", r.text
    assert c.get("/api/datasets/xl/layer/pop?level=2").json()["D55"] == 2.0
    assert c.get("/api/datasets/xl/layer/pop?level=1").status_code == 404        # a table has one level
    assert c.get("/api/layers/xl/pop?level=2").json()["D00"] == 1.0              # app.py's own endpoint still works


def test_a_broken_recipe_is_named_not_a_500(setup):
    p, c = setup
    sha = upload(c, "pts.csv", POINTS).json()["sha256"]
    c.post("/api/datasets/pts/add", headers=W, json={"kind": "points", "sha256": sha, "filename": "pts.csv",
                                                     "lat": "lat", "lon": "lon"})
    (p.folder / "recipes" / "bad.toml").write_text('[source]\nfile = "x.csv"\n\n[match]\nby = "code"\n', encoding="utf-8")
    r = c.get("/api/datasets")
    assert r.status_code == 400 and "bad.toml is not a valid recipe" in r.json()["detail"], r.text


def test_add_and_the_codebook_take_the_dataset_routes_lock(setup):
    """/add and the codebook rewrite the recipes and matches app.py's /verdicts and /import do: one lock for all."""
    import threading
    _, c = setup
    sha = upload(c, "pop.csv", b"code,pop\nD00,1\nD55,2\n").json()["sha256"]
    lock = c.app.state.dataset_write_lock
    done = []
    lock.acquire()
    try:
        t = threading.Thread(target=lambda: done.append(c.post("/api/datasets/pop/add", headers=W, json={
            "kind": "table", "sha256": sha, "filename": "pop.csv", "level": 2, "key_column": "code", "by": "code"})))
        t.start()
        t.join(0.5)
        assert t.is_alive() and not done                                  # waits for app.py's routes to finish
    finally:
        lock.release()
    t.join(30)
    assert done and done[0].status_code == 200, done
    lock.acquire()
    try:
        t = threading.Thread(target=lambda: done.append(c.put("/api/datasets/pop/codebook", headers=W, json={
            "column": "pop", "fields": {"label": "People"}})))
        t.start()
        t.join(0.5)
        assert t.is_alive() and len(done) == 1
    finally:
        lock.release()
    t.join(30)
    assert done[1].status_code == 200, done[1].text


def test_the_preview_of_a_chosen_layer(setup, tmp_path):
    """A GeoPackage of two layers: the preview lists the attributes of the layer asked for (review finding)."""
    _, c = setup
    path = tmp_path / "two.gpkg"
    gpd.GeoDataFrame({"zid": ["A"], "people": [1.0]}, geometry=[box(60, 40, 66, 46)], crs=4326).to_file(path, layer="a")
    gpd.GeoDataFrame({"code": ["B"], "rate": [2.0], "pop": [3.0]}, geometry=[box(60, 40, 66, 46)],
                     crs=4326).to_file(path, layer="b")
    d = upload(c, "two.gpkg", path.read_bytes()).json()
    assert d["layers"] == ["a", "b"] and d["layer"] == "a" and d["columns"] == ["zid", "people"]
    d = upload(c, "two.gpkg", path.read_bytes(), layer="b").json()
    assert d["layer"] == "b" and d["columns"] == ["code", "rate", "pop"]
    r = upload(c, "two.gpkg", path.read_bytes(), layer="c")
    assert r.status_code == 422 and "c" in r.json()["detail"]
