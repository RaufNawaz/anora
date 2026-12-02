"""Raster zonal statistics (anora.ingest.raster) on the synthetic country of tests/synthetic_project.py,
with GeoTIFFs written here by rasterio: partial-pixel weighting against the exact computation
(every cell intersected with every polygon), nodata, negative values, the extent, weights."""
from __future__ import annotations

import shutil

import numpy as np
import pandas as pd
import pytest
import rasterio
import shapely
from rasterio.transform import from_origin
from test_ingest_points import synthetic

from anora import project as proj
from anora.ingest import raster as ra
from anora.ingest import recipe as rc
from anora.ingest.layers import read_targets
from anora.ingest.table import IngestError

CELL = 0.13                     # not a divisor of one degree: most unit edges cut cells
WEST, NORTH = 59.95, 46.07      # the grid's corner, outside the country (60-66 E, 40-46 N)
NX, NY = 50, 50                 # up to 66.45 E, 39.57 N


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    return synthetic(tmp_path_factory.mktemp("syn") / "p")


@pytest.fixture
def project(template, tmp_path):
    shutil.copytree(template.folder, tmp_path / "p")
    return proj.load(tmp_path / "p")


def tif(path, data, *, west=WEST, north=NORTH, cell=CELL, crs="EPSG:4326", nodata=None):
    data = np.asarray(data, dtype="float32")
    with rasterio.open(path, "w", driver="GTiff", width=data.shape[1], height=data.shape[0], count=1,
                       dtype="float32", crs=crs, transform=from_origin(west, north, cell, cell), nodata=nodata) as dst:
        dst.write(data, 1)
    return path


def values(seed=3):
    # float32, as the GeoTIFF stores them, so the exact computation sees the same numbers
    return np.random.default_rng(seed).uniform(1, 100, size=(NY, NX)).astype("float32").astype(float)


def exact(geom, data, valid, weights=None, west=WEST, north=NORTH, cell=CELL):
    """The definition: every cell's square intersected with the polygon, no shortcut."""
    rows, cols = np.mgrid[0:data.shape[0], 0:data.shape[1]]
    x0, y1 = west + cols.ravel() * cell, north - rows.ravel() * cell
    f = shapely.area(shapely.intersection(shapely.box(x0, y1 - cell, x0 + cell, y1), geom)) / cell ** 2
    x, ok = data.ravel(), valid.ravel()
    w = np.ones_like(x) if weights is None else weights.ravel()
    return (f * w * x)[ok].sum(), (f * w)[ok].sum(), (f * x)[ok].sum()


def layer(p, key):
    return pd.read_parquet(rc.layer_path(p, key)).set_index("unit_id")


@pytest.mark.parametrize("stat", ["mean", "sum"])
def test_partial_pixel_weighting_equals_the_exact_computation(project, tmp_path, stat):
    data = values()
    res = ra.add_raster(project, tif(tmp_path / "lights.tif", data), key="lights", stat=stat)
    assert not res.failed, res.checks
    got = layer(project, "lights")[f"lights_{stat}"]
    t = read_targets(project)
    checked = 0
    for ts in t.sets:
        for uid, g in zip(ts.ids, ts.geoms, strict=True):
            fwx, fw, fx = exact(g, data, np.ones_like(data, bool))
            want = fwx / fw if stat == "mean" else fx
            assert got[uid] == pytest.approx(want, rel=1e-9, abs=1e-9), (ts.label, uid)
            checked += 1
    assert checked == len(got) + 0 and checked > 40          # every level and hexagon (no id shared here)
    col = rc.read_recipe(project, "lights").columns[0]
    assert col["modelled"] is False and f"zonal {stat} of a 468-arc-second raster (EPSG:4326)" in col["method"]


def test_coverage_of_detailed_and_holed_polygons_equals_cell_by_cell_intersection():
    """Pixel coordinates: cell (r, c) is the square [c, c + 1] x [r, r + 1]."""
    ring = shapely.Point(50, 50).buffer(33.3, quad_segs=500)                    # 2,000 vertices
    holed = ring.difference(shapely.box(40.5, 41.25, 60.2, 47.0))              # a hole
    multi = shapely.MultiPolygon([shapely.box(80, 80, 81.5, 80.5), shapely.Polygon([(90, 90), (97.3, 91.1), (92, 99)])])
    geoms = np.array([holed, multi, ring], dtype=object)                       # 0 and 2 overlap
    (cp, cr, cc, cs), (rp, rr, c0, c1, rs) = ra.coverage(geoms)
    rows, cols = np.mgrid[0:100, 0:100]
    boxes = shapely.box(cols.ravel(), rows.ravel(), cols.ravel() + 1, rows.ravel() + 1)
    for i, g in enumerate(geoms):
        want = shapely.area(shapely.intersection(boxes, g)).reshape(100, 100)
        got = np.zeros((100, 100))
        np.add.at(got, (cr[cp == i], cc[cp == i]), cs[cp == i])
        for r, a, b, w in zip(rr[rp == i], c0[rp == i], c1[rp == i], rs[rp == i], strict=True):
            got[r, a:b] += w
        assert np.abs(got - want).max() < 1e-9, i
        assert abs(got.sum() - g.area) < 1e-9


def test_nodata_is_left_out_and_counted(project, tmp_path):
    data = values()
    data[10:14, 10:14] = -9999                                      # inside D(1..2)(3..4)
    valid = data != -9999
    res = ra.add_raster(project, tif(tmp_path / "n.tif", data, nodata=-9999), key="n", stat="mean")
    c = {x["check"]: x for x in res.checks}
    assert not res.failed and c["nodata"]["result"] == "warn" and "nodata value -9999.0" in c["nodata"]["measured"]
    assert c["negatives"]["result"] == "pass"                       # nodata is not a negative value
    got = layer(project, "n")["n_mean"]
    t = read_targets(project)
    for uid, g in zip(t.sets[2].ids, t.sets[2].geoms, strict=True):
        fwx, fw, _ = exact(g, data, valid)
        assert got[uid] == pytest.approx(fwx / fw, rel=1e-9)


def test_negative_values_fail_unless_valid(project, tmp_path):
    data = values() - 50
    path = tif(tmp_path / "temp.tif", data)
    res = ra.add_raster(project, path, key="temp")
    c = {x["check"]: x for x in res.checks}
    assert res.failed and c["negatives"]["result"] == "FAIL" and res.layer is None
    assert not rc.layer_path(project, "temp").exists()
    res = ra.add_raster(project, path, key="temp", negatives_valid=True)
    assert not res.failed and {x["check"]: x for x in res.checks}["negatives"]["result"] == "warn"
    assert rc.read_recipe(project, "temp").options["negatives_valid"] is True


def test_extent_and_crs(project, tmp_path):
    part = tif(tmp_path / "west.tif", values()[:, :20])             # 59.95-62.55 E only
    res = ra.add_raster(project, part, key="west")
    c = {x["check"]: x for x in res.checks}
    assert res.failed and c["extent"]["result"] == "FAIL" and "of the study area's area lies outside" in c["extent"]["measured"]
    share = float(c["extent"]["measured"].split("%")[0]) / 100
    assert share == pytest.approx((66 - 62.55) / 6, abs=0.01)
    nocrs = tif(tmp_path / "nocrs.tif", values(), crs=None)
    res = ra.add_raster(project, nocrs, key="nocrs")
    assert res.failed and {x["check"]: x for x in res.checks}["crs"]["result"] == "FAIL"


def test_population_weighted_mean_and_replay(project, tmp_path):
    data, pop = values(1), values(2)
    res = ra.add_raster(project, tif(tmp_path / "pm25.tif", data), key="pm25", weights=tif(tmp_path / "pop.tif", pop))
    assert not res.failed, res.checks
    got = layer(project, "pm25")["pm25_mean"]
    t = read_targets(project)
    for uid, g in zip(t.sets[1].ids, t.sets[1].geoms, strict=True):
        fwx, fw, _ = exact(g, data, np.ones_like(data, bool), weights=pop)
        assert got[uid] == pytest.approx(fwx / fw, rel=1e-9)
    assert (project.datasets_dir / "pm25" / "weights" / "pop.tif").is_file()
    assert {s.key for s in proj.read_sources(project)} >= {"dataset:pm25", "dataset:pm25:weights"}
    rc.layer_path(project, "pm25").unlink()
    assert not rc.replay(project, "pm25").failed and layer(project, "pm25")["pm25_mean"].equals(got)
    with pytest.raises(IngestError, match="must be on the raster's grid"):
        ra.add_raster(project, tif(tmp_path / "a.tif", data), key="a", weights=tif(tmp_path / "b.tif", pop, cell=0.12))
    with pytest.raises(IngestError, match="weights a mean"):
        ra.add_raster(project, tif(tmp_path / "a.tif", data), key="a", stat="sum", weights=tmp_path / "pop.tif")
    (tmp_path / "bad.tif").write_bytes(b"not a tiff")
    with pytest.raises(IngestError, match="could not be read as a GeoTIFF"):
        ra.add_raster(project, tmp_path / "bad.tif", key="bad")


def test_read_in_bands_equals_one_read(project, tmp_path, monkeypatch):
    """A window larger than MAX_CELLS is read in bands of rows; every sum adds up to the one-read result,
    with weights, nodata and negatives (the level-0 checks) included."""
    data, pop = values(4), values(5)
    data[7, 9], data[20, 30] = -9999, -3                        # a nodata cell and a negative one
    a, w = tif(tmp_path / "x.tif", data, nodata=-9999), tif(tmp_path / "w.tif", pop)
    one = ra.add_raster(project, a, key="one", weights=w, negatives_valid=True)
    monkeypatch.setattr(ra, "MAX_CELLS", NX * 3)                # 3 rows a band: edges cut every unit
    banded = ra.add_raster(project, a, key="banded", weights=w, negatives_valid=True)
    assert [(c["check"], c["measured"], c["result"]) for c in one.checks] == [
        (c["check"], c["measured"], c["result"]) for c in banded.checks]
    x, y = layer(project, "one")["one_mean"], layer(project, "banded")["banded_mean"]
    assert np.allclose(x, y, rtol=1e-12, atol=0, equal_nan=True) and x.notna().sum() > 40


def test_a_band_only_bounding_boxes_reach_adds_nothing():
    """A multipolygon with parts above and below a band, and a box touching its edge: zero sums, not a crash."""
    t = from_origin(0, 6, 1, 1)
    parts = shapely.MultiPolygon([shapely.box(1, 7, 3, 9), shapely.box(1, 1, 3, 3)])
    z = ra.zonal(np.array([parts, shapely.box(5, 2, 7, 4)], dtype=object), np.ones((2, 10)), np.ones((2, 10), bool), t)
    assert all((a == 0).all() for a in z.values())
