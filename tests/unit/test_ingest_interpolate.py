"""Areal interpolation from other polygons (anora.ingest.interpolate) on the synthetic country of
tests/synthetic_project.py (36 one-degree squares D<c><r>, 60-66 E, 40-46 N). The sources are three
north-south strips whose edges (62 E, 64.5 E) do not all follow the units'."""
from __future__ import annotations

import shutil
import zipfile

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box
from test_ingest_points import synthetic

from anora import project as proj
from anora.ingest import interpolate as ip
from anora.ingest import recipe as rc
from anora.ingest.table import IngestError

STRIPS = [("A", 60, 62, 100.0, 1.0), ("B", 62, 64.5, 250.0, 2.0), ("C", 64.5, 66, 60.0, 3.0)]


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    return synthetic(tmp_path_factory.mktemp("syn") / "p")


@pytest.fixture
def project(template, tmp_path):
    shutil.copytree(template.folder, tmp_path / "p")
    return proj.load(tmp_path / "p")


def strips(path, rows=STRIPS, crs=4326):
    gdf = gpd.GeoDataFrame({"zid": [r[0] for r in rows], "pop": [r[3] for r in rows], "dens": [r[4] for r in rows]},
                           geometry=[box(r[1], 40, r[2], 46) for r in rows], crs=crs)
    gdf.to_file(path, driver="GPKG" if path.suffix == ".gpkg" else "ESRI Shapefile")
    return path


def layer(p, key):
    return pd.read_parquet(rc.layer_path(p, key)).set_index("unit_id")


def districts(c):
    return [f"D{c}{r}" for r in range(6)]


def test_extensive_totals_are_kept_and_intensive_means(project, tmp_path):
    res = ip.add_polygons(project, strips(tmp_path / "zones.gpkg"), key="zones", id_column="zid",
                          extensive=["pop"], intensive=["dens"])
    assert not res.failed, res.checks
    df = layer(project, "zones")
    all_d = [d for c in range(6) for d in districts(c)]
    assert df.loc[all_d, "pop"].sum() == pytest.approx(410.0, rel=1e-12)              # the total is kept
    assert df.loc[["P0", "P1", "P2"], "pop"].sum() == pytest.approx(410.0, rel=1e-12)
    assert df.loc["XX", "pop"] == pytest.approx(410.0, rel=1e-12)
    assert df.loc["P0", "pop"] == pytest.approx(100.0, rel=1e-12)                     # strip A is province P0
    assert df.loc[districts(2) + districts(3), "pop"].sum() == pytest.approx(200.0, rel=1e-3)   # 2 of B's 2.5 columns
    assert all(df.loc[d, "dens"] == pytest.approx(2.0, rel=1e-12) for d in districts(2))
    assert all(df.loc[d, "dens"] == pytest.approx(2.5, abs=2e-3) for d in districts(4))  # half B, half C
    cols = {c["name"]: c for c in rc.read_recipe(project, "zones").columns}
    assert cols["pop"]["modelled"] is True and "(extensive)" in cols["pop"]["method"]
    assert "(intensive)" in cols["dens"]["method"]
    c = {x["check"]: x for x in res.checks}
    assert c["coverage"]["result"] == "pass" and c["received_2"]["result"] == "pass"
    rc.layer_path(project, "zones").unlink()
    assert not rc.replay(project, "zones").failed and layer(project, "zones").equals(df)


def test_overlapping_sources_fail(project, tmp_path):
    rows = [*STRIPS[:2], ("C", 64.0, 66, 60.0, 3.0)]                    # C reaches back over B's 64-64.5
    res = ip.add_polygons(project, strips(tmp_path / "o.gpkg", rows), key="o", id_column="zid", extensive=["pop"])
    c = {x["check"]: x for x in res.checks}
    assert res.failed and c["overlaps"]["result"] == "FAIL" and "B and C share" in c["overlaps"]["measured"]
    assert not rc.layer_path(project, "o").exists()


def test_partial_coverage_and_missing_crs(project, tmp_path):
    res = ip.add_polygons(project, strips(tmp_path / "w.gpkg", STRIPS[:1]), key="w", id_column="zid", intensive=["dens"])
    c = {x["check"]: x for x in res.checks}
    assert not res.failed and c["coverage"]["result"] == "warn" and "33.3" in c["coverage"]["measured"]
    df = layer(project, "w")
    assert df.loc["D00", "dens"] == 1.0 and pd.isna(df.loc["D50", "dens"])           # no source: no value
    gdf = gpd.read_file(strips(tmp_path / "n.gpkg"))
    with pytest.warns(UserWarning, match="crs"):                     # GDAL warns that it has none
        gdf.set_crs(None, allow_override=True).to_file(tmp_path / "nocrs.gpkg")
    res = ip.add_polygons(project, tmp_path / "nocrs.gpkg", key="n", id_column="zid", extensive=["pop"])
    assert res.failed and {x["check"]: x for x in res.checks}["crs"]["result"] == "FAIL"


def test_a_table_joined_to_a_zipped_shapefile(project, tmp_path):
    shp = tmp_path / "shp"
    shp.mkdir()
    strips(shp / "zones.shp")
    zpath = tmp_path / "zones.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        for f in shp.iterdir():
            z.write(f, f.name)
    table = tmp_path / "values.csv"
    table.write_text("zid,people\nA,100\nB,250\nC,60\n", encoding="utf-8", newline="\n")
    res = ip.add_polygons(project, table, key="vals", id_column="zid", extensive=["people"], polygons=zpath)
    assert not res.failed, res.checks
    assert layer(project, "vals").loc["P0", "people"] == pytest.approx(100.0, rel=1e-12)
    assert (project.datasets_dir / "vals" / "polygons" / "zones.zip").is_file()
    rc.layer_path(project, "vals").unlink()
    assert not rc.replay(project, "vals").failed
    table.write_text("zid,people\nA,100\nZ,1\n", encoding="utf-8", newline="\n")
    res = ip.add_polygons(project, table, key="vals", id_column="zid", extensive=["people"], polygons=zpath)
    assert res.failed and "1 table row whose id has no polygon: Z" in {x["check"]: x for x in res.checks}["joined"]["measured"]


def test_bad_arguments(project, tmp_path):
    path = strips(tmp_path / "z.gpkg")
    for kw, msg in (({}, "name the value columns"), ({"extensive": ["pop"], "intensive": ["pop"]}, "both extensive"),
                    ({"extensive": ["nope"]}, "no column 'nope'")):
        with pytest.raises(IngestError, match=msg):
            ip.add_polygons(project, path, key="z", id_column="zid", **kw)
    with pytest.raises(IngestError, match="give the polygons"):
        ip.add_polygons(project, tmp_path / "v.csv", key="z", id_column="zid", extensive=["pop"])


def test_a_values_table_is_read_in_the_reading_stated(project, tmp_path):
    """--polygons with a semicolon, decimal-comma table: read as stated, recorded, replayed (review finding)."""
    poly = strips(tmp_path / "zones.gpkg")
    table = tmp_path / "values.csv"
    table.write_text("zid;people\nA;100,5\nB;250\nC;60\n", encoding="utf-8", newline="\n")
    with pytest.raises(IngestError, match="one column holding semicolons"):
        ip.add_polygons(project, table, key="vals", id_column="zid", extensive=["people"], polygons=poly)
    res = ip.add_polygons(project, table, key="vals", id_column="zid", extensive=["people"], polygons=poly,
                          delimiter=";", decimal=",")
    assert not res.failed, res.checks
    assert layer(project, "vals").loc["XX", "people"] == pytest.approx(410.5, rel=1e-9)
    assert rc.read_recipe(project, "vals").dialect.decimal == ","
    rc.layer_path(project, "vals").unlink()
    assert not rc.replay(project, "vals").failed
    with pytest.raises(IngestError, match="not a CSV"):              # the polygons' own values: no reading to state
        ip.add_polygons(project, poly, key="z", id_column="zid", extensive=["pop"], encoding="latin-1")
