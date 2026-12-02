"""`anora data add` for points, rasters and other polygons, and `anora rebuild` replaying every kind,
on test_cli_data's country (local provider): D1a 10-11 E 0-1 N, D1c 10-11 E 1-2 N, D2b 11-12 E
0-1 N, D2d 11-12 E 1-2 N, D2f the island 13-13.5 E 0-0.5 N; provinces P1 (D1a, D1c), P2 (the rest)."""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box
from test_cli import run
from test_cli_data import built_template, folder, pop_csv  # noqa: F401 - fixtures


def points_csv(path):
    path.write_text("site,latitude,longitude,beds\n1,0.5,10.5,10\n2,0.6,10.4,20\n3,1.5,11.5,5\n4,0.25,13.25,1\n",
                    encoding="utf-8", newline="\n")
    return path


def raster(path, value=2.0, west=9.9, north=2.1, cell=0.05, n=(50, 80)):
    data = np.full(n, value, dtype="float32")
    with rasterio.open(path, "w", driver="GTiff", width=n[1], height=n[0], count=1, dtype="float32",
                       crs="EPSG:4326", transform=from_origin(west, north, cell, cell)) as dst:
        dst.write(data, 1)
    return path


def zones(path):
    gpd.GeoDataFrame({"zid": ["W", "E"], "people": [100.0, 300.0]},
                     geometry=[box(10, 0, 11, 2), box(11, 0, 13.5, 2)], crs=4326).to_file(path, driver="GPKG")
    return path


def layer(proj_dir, key):
    return pd.read_parquet(proj_dir / "build" / "layers" / f"{key}.parquet").set_index("unit_id")


def test_points_raster_and_polygons_then_rebuild(folder, capsys, tmp_path):  # noqa: F811
    code, out, err = run(capsys, "data", "add", str(points_csv(tmp_path / "clinics.csv")), "--project", str(folder),
                         "--lat", "latitude", "--lon", "longitude", "--value", "beds")
    assert code == 0, out + err
    assert "Dataset clinics: clinics.csv (csv, 4 rows" in out and "points counted into every unit and hexagon" in out
    assert "n_clinics: count of the points" in out and "Layer written: build/layers/clinics.parquet" in out
    df = layer(folder, "clinics")
    assert df.loc["D1a", "n_clinics"] == 2 and df.loc["D2f", "n_clinics"] == 1 and df.loc["P2", "n_clinics"] == 2
    assert df.loc["D1a", "beds_sum"] == 30

    code, out, err = run(capsys, "data", "add", str(raster(tmp_path / "lights.tif")), "--project", str(folder),
                         "--raster-stat", "sum")
    assert code == 0, out + err
    assert "lights_sum: zonal sum of a 180-arc-second raster (EPSG:4326)" in out
    assert abs(layer(folder, "lights").loc["D2f", "lights_sum"] - 200.0) < 1e-9        # 100 whole cells of 2

    code, out, err = run(capsys, "data", "add", str(zones(tmp_path / "zones.gpkg")), "--project", str(folder),
                         "--id", "zid", "--extensive", "people")
    assert code == 0, out + err
    assert "people: modelled; areal interpolation from the polygons of zones.gpkg" in out
    df = layer(folder, "zones")
    assert abs(df.loc["P1", "people"] - 100) < 1e-6 and abs(df.loc[["D1a", "D1c", "D2b", "D2d", "D2f"], "people"].sum()
                                                            - 100 - 300 * (2.25 / 5)) < 0.5   # E's sea is lost

    code, out, _ = run(capsys, "data", "list", "--project", str(folder))
    assert code == 0 and "clinics: clinics.csv (csv, 4 rows), points counted" in out
    assert "lights: lights.tif (geotiff), raster summarised" in out and "checks pass; layer written" in out

    for key in ("clinics", "lights", "zones"):
        (folder / "build" / "layers" / f"{key}.parquet").unlink()
    code, out, err = run(capsys, "rebuild", "--project", str(folder))
    assert code == 0, out + err
    assert "3 datasets replayed; every check passed." in out
    assert layer(folder, "clinics").loc["D1a", "n_clinics"] == 2 and (folder / "build" / "layers" / "zones.parquet").is_file()


def test_failing_and_wrong_options(folder, capsys, tmp_path):  # noqa: F811
    path = points_csv(tmp_path / "p.csv")
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write("5,45.0,10.0,1\n")
    code, out, err = run(capsys, "data", "add", str(path), "--project", str(folder), "--lat", "latitude",
                         "--lon", "longitude")
    assert code == 1 and "1 point outside the study area: rows 5" in out and "FAIL: outside." in out
    code, out, err = run(capsys, "data", "add", str(path), "--project", str(folder), "--lat", "latitude",
                         "--lon", "longitude", "--max-outside", "1")
    assert code == 0, out + err
    for argv, message in (
            (["--lat", "latitude", "--lon", "longitude", "--level", "2"], "--level belong to another kind"),
            (["--lat", "latitude"], "give --lon"),
            (["--raster-stat", "sum"], "is read as table; --raster-stat belong to another kind"),
            (["--lat", "latitude", "--lon", "longitude", "--displacement", "dhs"], "needs the urban/rural column")):
        code, out, err = run(capsys, "data", "add", str(path), "--project", str(folder), *argv)
        assert code == 2 and message in err and "Traceback" not in out + err, (argv, out, err)
    code, out, err = run(capsys, "data", "add", str(raster(tmp_path / "t.tif", value=-1.0)), "--project", str(folder))
    assert code == 1 and "FAIL: negatives." in out
    code, out, err = run(capsys, "data", "add", str(tmp_path / "t.tif"), "--project", str(folder), "--negatives-valid")
    assert code == 0, out + err
    code, out, err = run(capsys, "data", "add", str(pop_csv(tmp_path / "pop.csv")), "--project", str(folder),
                         "--polygons", str(zones(tmp_path / "z.gpkg")), "--id", "district", "--extensive", "pop")
    assert code == 2 and "have no column 'district'" in err
