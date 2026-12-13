"""Lines (anora.ingest.lines) on the synthetic country of tests/synthetic_project.py: 36 one-degree
squares D<c><r> (60-66 E, 40-46 N; D<c><r> spans 60+c..61+c E, 40+r..41+r N) in provinces P0-P2 (two
columns each), the country XX, H3 resolution 3, the frame's projection LAEA centred on 43 N 63 E.

The made-up lines: a straight road along 40.5 N from 60.2 to 61.8 E (across D00 and D10), a river
along 63 E from 41.5 to 43.5 N (the border of D2x and D3x, and the projection's central meridian, so
it is a straight line x = 0 there), and a short spur at 59-59.5 E, outside the study area."""
from __future__ import annotations

import math
import shutil

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import pytest
import rasterio
import shapely
from fastapi.testclient import TestClient
from pyproj import Geod, Transformer
from rasterio.transform import from_origin
from shapely.geometry import LineString, MultiLineString, Point, box
from test_cli import run
from test_cli_data import built_template, folder  # noqa: F401 - fixtures
from test_ingest_points import synthetic
from test_server import BASE

from anora import project as proj
from anora.frame.checks import FAIL
from anora.ingest import lines as ln
from anora.ingest import raster
from anora.ingest import recipe as rc
from anora.ingest.layers import read_targets
from anora.ingest.table import IngestError
from anora.server.app import create_app

ROAD = LineString([(60.2, 40.5), (61.8, 40.5)])
RIVER = LineString([(63, 41.5), (63, 43.5)])
SPUR = LineString([(59.0, 43.0), (59.5, 43.0)])
A, F = 6378137.0, 1 / 298.257223563          # WGS84
E2 = F * (2 - F)


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    return synthetic(tmp_path_factory.mktemp("syn") / "p")


@pytest.fixture
def project(template, tmp_path):
    shutil.copytree(template.folder, tmp_path / "p")
    return proj.load(tmp_path / "p")


def net(path, geoms=(ROAD, RIVER, SPUR), kinds=("primary", "river", "track"), crs=4326):
    gpd.GeoDataFrame({"kind": list(kinds)}, geometry=list(geoms), crs=crs).to_file(path, driver="GPKG")
    return path


def layer(p, key):
    return pd.read_parquet(rc.layer_path(p, key)).set_index("unit_id")


def units_m(p) -> dict:
    t = read_targets(p)
    return {u: g for ts, gs in zip(t.sets[:-1], t.in_crs(p.crs)[:-1], strict=True) for u, g in zip(ts.ids, gs, strict=True)}


def to_m(p, line):
    """The line in the frame's projection, with a vertex every 0.01 degree, by pyproj directly."""
    c = shapely.get_coordinates(shapely.segmentize(line, 0.01))
    x, y = Transformer.from_crs(4326, p.crs, always_xy=True).transform(c[:, 0], c[:, 1])
    return LineString(np.column_stack([x, y]))


def parallel_km(lat, dlon):
    """Length along a parallel of the WGS84 ellipsoid, by its formula."""
    phi = math.radians(lat)
    return math.radians(dlon) * A * math.cos(phi) / math.sqrt(1 - E2 * math.sin(phi) ** 2) / 1000


def check(res, name):
    return next(c for c in res.checks if c["check"] == name)


def test_density_conservation_and_the_border_river(project, tmp_path):
    res = ln.add_lines(project, net(tmp_path / "net.gpkg"), key="net", measures=["density", "distance"])
    assert not res.failed, res.checks
    for name in ("conservation_0", "conservation_1", "conservation_2", "conservation_hex"):
        assert check(res, name)["result"] == "pass", check(res, name)
    out = check(res, "outside")
    assert out["result"] == "warn" and "1 feature wholly outside the study area: rows 3" in out["measured"]
    df = layer(project, "net")
    g = units_m(project)
    road, river = to_m(project, ROAD), to_m(project, RIVER)
    for u in ("D00", "D10"):
        km = shapely.length(shapely.intersection(road, g[u])) / 1000
        assert df.loc[u, "net_km"] == pytest.approx(km, rel=1e-9)
        assert df.loc[u, "net_km_per_km2"] == pytest.approx(km / (g[u].area / 1e6), rel=1e-9)
        # against the ellipsoid: 0.8 degree of the parallel, within the projection's scale error
        assert df.loc[u, "net_km"] == pytest.approx(parallel_km(40.5, 0.8), rel=1e-3)
    # the river on the D2x | D3x border counts half to each side, once in all
    whole = shapely.length(shapely.intersection(river, g["D22"])) / 1000
    assert whole == pytest.approx(Geod(ellps="WGS84").inv(63, 42, 63, 43)[2] / 1000, rel=1e-3)
    assert df.loc["D22", "net_km"] == pytest.approx(whole / 2, rel=1e-9) == df.loc["D32", "net_km"]
    assert df.loc["P1", "net_km"] == pytest.approx(river.length / 1000, rel=1e-9)
    ids = [f"D{c}{r}" for c in range(6) for r in range(6)]
    assert df.loc[ids, "net_km"].sum() == pytest.approx(df.loc["XX", "net_km"], rel=1e-9)
    assert df.loc["XX", "net_km"] == pytest.approx((road.length + river.length) / 1000, rel=1e-9)
    assert df.loc["D55", "net_km"] == 0
    cols = {c["name"]: c for c in res.recipe.columns}
    assert cols["net_km"]["unit"] == "km" and cols["net_km_per_km2"]["unit"] == "km/km²"
    assert cols["net_km_per_km2"]["rate"] is True and not any(c["modelled"] for c in cols.values())
    assert "equal-area projection" in cols["net_km"]["method"]
    assert "within 0.0" in check(res, "length_scale")["measured"]      # the scale error is reported


def test_nearest_distances_equal_shapelys(project, tmp_path):
    res = ln.add_lines(project, net(tmp_path / "net.gpkg"), key="net", measures=["distance"])
    assert not res.failed and list(layer(project, "net").columns) == ["net_dist_km"]
    df = layer(project, "net")
    every = shapely.multilinestrings([to_m(project, x) for x in (ROAD, RIVER, SPUR)])
    units = pd.read_parquet(project.frame_dir / "units.parquet", columns=["unit_id", "cx_m", "cy_m"])
    for u, x, y in units.itertuples(index=False):
        assert df.loc[u, "net_dist_km"] == pytest.approx(shapely.distance(Point(x, y), every) / 1000, rel=1e-9, abs=1e-9)
    t = Transformer.from_crs(4326, project.crs, always_xy=True)
    for c in read_targets(project).sets[-1].ids:
        lat, lon = h3.cell_to_latlng(c)
        expected = shapely.distance(Point(*t.transform(lon, lat)), every) / 1000
        assert df.loc[c, "net_dist_km"] == pytest.approx(expected, rel=1e-9, abs=1e-9)
    assert df.loc["D21", "net_dist_km"] < 50 < df.loc["D55", "net_dist_km"]


def test_buffer_shares_equal_hand_computed_areas(project, tmp_path):
    res = ln.add_lines(project, net(tmp_path / "net.gpkg"), key="net", measures=["buffer:10"])
    assert not res.failed, res.checks
    df = layer(project, "net")
    g = units_m(project)
    # the river is x = 0 and reaches 0.5 degree past D22 and D32: its buffer there is the strip |x| <= 10 km
    for u, strip in (("D22", box(-10_000, -1e7, 0, 1e7)), ("D32", box(0, -1e7, 10_000, 1e7))):
        assert df.loc[u, "net_within_10km"] == pytest.approx(g[u].intersection(strip).area / g[u].area, rel=1e-9)
    assert df.loc["D55", "net_within_10km"] == 0
    col = res.recipe.columns[0]
    assert col["unit"] == "share" and col["rate"] is True and col["modelled"] is False and "area" in col["method"]


def test_population_weighted_shares(project, tmp_path):
    # people only in D22 (42-43 N): ten 0.1-degree cells at 62.0-62.1 E (far from the river) and ten
    # at 62.9-63.0 E (inside its 10 km strip, which reaches 62.87 E at 42 N), one person each
    # (the grid reaches a cell past the country on every side, so it covers the study area)
    pop = np.zeros((62, 62), dtype="float32")
    pop[31:41, 21] = pop[31:41, 30] = 1
    tif = tmp_path / "pop.tif"
    with rasterio.open(tif, "w", driver="GTiff", width=62, height=62, count=1, dtype="float32", crs="EPSG:4326",
                       transform=from_origin(59.9, 46.1, 0.1, 0.1)) as dst:
        dst.write(pop, 1)
    assert not raster.add_raster(project, tif, key="pop", stat="sum").failed
    res = ln.add_lines(project, net(tmp_path / "net.gpkg"), key="net", measures=["buffer:10"], population="pop.pop_sum")
    assert not res.failed, res.checks
    df = layer(project, "net")
    # the pieces are cut in metres and carried back to degrees for the raster: overlay rounding, ~1e-9
    assert df.loc["D22", "net_within_10km"] == pytest.approx(0.5, rel=1e-7)
    assert np.isnan(df.loc["D32", "net_within_10km"])                   # nobody lives there
    assert df.loc["P1", "net_within_10km"] == pytest.approx(0.5, rel=1e-7)
    col = res.recipe.columns[0]
    assert col["modelled"] is True and "population in pop.pop_sum" in col["method"] and "modelled" in col["method"]
    assert check(res, "population")["result"] == "pass"
    assert res.recipe.options["population_sha256"] == rc.read_recipe(project, "pop").sha256

    # a population per district (a table layer), spread evenly over each district
    rows = [f"D{c}{r},{1000 * (c + 1) + r}" for c in range(6) for r in range(6)]
    (tmp_path / "census.csv").write_text("code,people\n" + "\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    assert not rc.add_dataset(project, tmp_path / "census.csv", key="census", level=2, key_column="code", by="code").failed
    area = ln.add_lines(project, net(tmp_path / "net.gpkg"), key="area", measures=["buffer:10"])
    res = ln.add_lines(project, net(tmp_path / "net.gpkg"), key="net", measures=["buffer:10"], population="census.people")
    assert not res.failed, res.checks
    df, a = layer(project, "net"), layer(project, "area")
    people = {f"D{c}{r}": 1000 * (c + 1) + r for c in range(6) for r in range(6)}
    for u in people:                                                  # at its own level: the area share
        assert df.loc[u, "net_within_10km"] == pytest.approx(a.loc[u, "area_within_10km"], rel=1e-9, abs=1e-12)
    p1 = [u for u in people if u[1] in "23"]
    expected = sum(people[u] * a.loc[u, "area_within_10km"] for u in p1) / sum(people[u] for u in p1)
    assert df.loc["P1", "net_within_10km"] == pytest.approx(expected, rel=1e-9)
    assert not area.failed and area.recipe.columns[0]["modelled"] is False

    # the population dataset changed since: the replay refuses
    rc.add_dataset(project, tmp_path / "census.csv", key="census", level=2, key_column="code", by="code")
    (tmp_path / "census.csv").write_text("code,people\n" + "\n".join(rows[:-1]) + "\nD55,1\n", encoding="utf-8",
                                         newline="\n")
    rc.add_dataset(project, tmp_path / "census.csv", key="census", level=2, key_column="code", by="code")
    with pytest.raises(IngestError, match="add the lines again"):
        rc.replay(project, "net")


def test_filter_checks_and_failures(project, tmp_path):
    res = ln.add_lines(project, net(tmp_path / "net.gpkg"), key="net", filter="kind=primary")
    assert not res.failed and "1 feature of 3 with kind in {primary}" in check(res, "filter")["measured"]
    assert res.recipe.options["filter_column"] == "kind" and res.recipe.options["filter_values"] == ["primary"]
    df = layer(project, "net")
    assert df.loc["D00", "net_km"] > 0 and df.loc["D22", "net_km"] == 0 and check(res, "outside")["result"] == "pass"

    # a zero-length line is listed; a point is not a line; no CRS; nothing left after the filter
    res = ln.add_lines(project, net(tmp_path / "z.gpkg", (ROAD, LineString([(61, 41), (61, 41)])), ("a", "b")), key="z")
    assert not res.failed and "1 feature empty or zero-length: rows 2" in check(res, "empty")["measured"]
    # a zero-length part of a longer line is dropped, the rest measured (it crashed the projection)
    part = MultiLineString([[(61.5, 41.5), (61.5, 41.5)], [(60.2, 40.5), (60.8, 40.5)]])
    res = ln.add_lines(project, net(tmp_path / "mp.gpkg", (ROAD, part), ("a", "b")), key="mp")
    assert not res.failed and "0 features empty or zero-length" in check(res, "empty")["measured"]
    assert layer(project, "mp").loc["D00", "mp_km"] > 0
    res = ln.add_lines(project, net(tmp_path / "pt.gpkg", (ROAD, Point(61, 41)), ("a", "b")), key="pt")
    assert res.failed and "1 feature not a line (Point): rows 2" in check(res, "geometry")["measured"]
    assert not rc.layer_path(project, "pt").exists()
    res = ln.add_lines(project, net(tmp_path / "nocrs.gpkg", crs=None), key="nocrs")
    assert res.failed and check(res, "crs")["result"] == FAIL
    res = ln.add_lines(project, net(tmp_path / "net.gpkg"), key="none", filter="kind=motorway")
    assert res.failed and check(res, "lines")["result"] == FAIL
    for kw, message in (({"filter": "highway=primary"}, "no column 'highway'"), ({"filter": "kind"}, "COLUMN=VALUE"),
                        ({"measures": ["nope"]}, "not one of density"), ({"measures": ["buffer:-1"]}, "above 0"),
                        ({"population": "x.y"}, "buffer:B"),
                        ({"measures": ["buffer:2"], "population": "nope.x"}, "no dataset 'nope'")):
        with pytest.raises(IngestError, match=message):
            ln.add_lines(project, tmp_path / "net.gpkg", key="bad", **kw)


def test_tampered_unit_fails_conservation_and_replay(project, tmp_path):
    res = ln.add_lines(project, net(tmp_path / "net.gpkg"), key="net", measures=["density", "distance", "buffer:2"])
    assert not res.failed
    before = layer(project, "net")
    rc.layer_path(project, "net").unlink()
    again = rc.replay(project, "net")
    assert not again.failed and layer(project, "net").equals(before)

    # D00 shrunk to 60-60.9 E: a tenth of a degree of the road lies in no district
    path = project.frame_dir / "units.parquet"
    units = gpd.read_parquet(path)
    units.loc[units["unit_id"] == "D00", "geometry"] = box(60, 40, 60.9, 41)
    units.to_parquet(path)
    res = rc.replay(project, "net")
    assert res.failed and check(res, "conservation_2")["result"] == FAIL
    assert check(res, "conservation_0")["result"] == "pass" and not rc.layer_path(project, "net").exists()

    (project.datasets_dir / "net" / "net.gpkg").write_bytes(b"changed")
    with pytest.raises(IngestError, match="SHA-256"):
        rc.replay(project, "net")


def test_cli_lines_then_rebuild(folder, capsys, tmp_path):  # noqa: F811
    roads = tmp_path / "roads.geojson"
    gpd.GeoDataFrame({"highway": ["primary", "track"]},
                     geometry=[LineString([(10.2, 0.5), (11.8, 0.5)]), LineString([(10.5, 1.5), (10.6, 1.5)])],
                     crs=4326).to_file(roads, driver="GeoJSON")
    code, out, err = run(capsys, "data", "add", str(roads), "--project", str(folder), "--lines",
                         "--filter", "highway=primary", "--measures", "density,distance,buffer:2")
    assert code == 0, out + err
    assert "Dataset roads: roads.geojson (geojson, 2 rows" in out and "lines measured on every unit and hexagon" in out
    assert "roads_km: km of the lines of roads.geojson with highway in {primary} inside the unit" in out
    assert "roads_within_2km: share of the unit's area within 2 km" in out
    assert "Layer written: build/layers/roads.parquet (4 columns" in out
    df = pd.read_parquet(folder / "build" / "layers" / "roads.parquet").set_index("unit_id")
    assert df.loc["D1a", "roads_km"] > 80 and df.loc["D1c", "roads_km"] == 0 and df.loc["D2f", "roads_dist_km"] > 100
    code, out, _ = run(capsys, "data", "list", "--project", str(folder))
    assert code == 0 and "roads: roads.geojson (geojson, 2 rows), lines measured" in out
    for argv, message in ((["--lines", "--id", "x"], "--id belong to another kind"),
                          (["--lines", "--measures", "nope"], "not one of density"),
                          (["--filter", "highway=primary"], "is read as polygons; --filter belong to another kind")):
        code, out, err = run(capsys, "data", "add", str(roads), "--project", str(folder), *argv)
        assert code == 2 and message in err and "Traceback" not in out + err, (argv, out, err)

    (folder / "build" / "layers" / "roads.parquet").unlink()
    code, out, err = run(capsys, "rebuild", "--project", str(folder))
    assert code == 0, out + err
    assert "replaying recipes/roads.toml" in out and "rebuilt, 0 up to date." in out
    assert pd.read_parquet(folder / "build" / "layers" / "roads.parquet").set_index("unit_id").equals(df)


def test_server_upload_add_import_and_layer(project, tmp_path):
    with TestClient(create_app(project.folder, web_dist=tmp_path), base_url=BASE) as c:
        w = {"X-Anora": "1"}
        body = net(tmp_path / "net.gpkg").read_bytes()
        d = c.post("/api/datasets?filename=net.gpkg", content=body, headers=w).json()
        assert d["kind"] == "lines" and d["columns"] == ["kind"] and d["n_rows"] == 3 and "4326" in d["crs"]
        r = c.post("/api/datasets/net/add", headers=w, json={"kind": "lines", "sha256": d["sha256"], "filename": "net.gpkg",
                                                             "measures": ["density", "buffer:10"],
                                                             "filter": "kind=primary,river"})
        assert r.status_code == 200, r.text
        res = r.json()
        assert res["kind"] == "lines" and not res["failed"] and res["layer"] and res["rows"] == []
        assert [x["name"] for x in res["columns"]] == ["net_km", "net_km_per_km2", "net_within_10km"]
        assert {"conservation_2", "conservation_hex", "outside", "filter"} <= {x["check"] for x in res["checks"]}
        lv2 = c.get("/api/datasets/net/layer/net_km?level=2").json()
        assert len(lv2) == 36 and lv2["D22"] == pytest.approx(lv2["D32"]) and lv2["D55"] == 0
        assert len(c.get("/api/datasets/net/layer/net_within_10km?level=hex").json()) == len(read_targets(project).sets[-1].ids)
        r = c.post("/api/datasets/net/import", headers=w)
        assert r.status_code == 200 and r.json()["layer"] and not r.json()["failed"]
        for bad, status in (({"kind": "lines", "measures": "density"}, 422),       # malformed
                            ({"kind": "lines", "measures": ["buffer:x"]}, 400), ({"kind": "lines", "filter": "nope=1"}, 400)):
            assert c.post("/api/datasets/net/add", headers=w, json=bad).status_code == status, bad
