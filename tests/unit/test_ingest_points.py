"""Points from latitude and longitude (anora.ingest.points) on the synthetic country of
tests/synthetic_project.py: 36 one-degree squares D<c><r> (60-66 E, 40-46 N) in provinces P0-P2
(two columns each), the country XX, H3 resolution 3."""
from __future__ import annotations

import json
import shutil
import tomllib

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import pytest
import shapely
import synthetic_project as sp

from anora import project as proj
from anora.ingest import points as pt
from anora.ingest import recipe as rc
from anora.ingest.layers import read_targets
from anora.ingest.table import IngestError


def synthetic(root) -> proj.Project:
    """The synthetic country as a project with no datasets."""
    sp.build(root)
    shutil.rmtree(root / "recipes")
    shutil.rmtree(root / "build" / "layers")
    meta = json.loads((root / "build" / "frame" / "frame.json").read_text(encoding="utf-8"))
    names = {int(k): v for k, v in meta["level_names"].items()}
    p = proj.Project(folder=root, country="XXX", country_name="Testland", provider="local", provider_version="1",
                     licence="", redistributable=True, crs=meta["crs"], h3_res=meta["h3_res"],
                     h3_parent_res=meta["h3_parent_res"], cell_cap=60_000, level_names=names,
                     level_names_plural={k: v + "s" for k, v in names.items()})
    p.save()
    return p


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    return synthetic(tmp_path_factory.mktemp("syn") / "p")


@pytest.fixture
def project(template, tmp_path):
    shutil.copytree(template.folder, tmp_path / "p")
    return proj.load(tmp_path / "p")


# (lat, lon): two in D00, one in D11, one in D55, one on the edge D00 | D10 (lon 61), and their rows.
PTS = [(40.5, 60.5), (40.2, 60.7), (41.5, 61.5), (45.5, 65.5), (40.5, 61.0)]


def csv(path, rows, header="id,lat,lon,kind,v"):
    path.write_text(header + "\n" + "".join(",".join(map(str, r)) + "\n" for r in rows), encoding="utf-8",
                    newline="\n")
    return path


def layer(p, key):
    df = pd.read_parquet(rc.layer_path(p, key))
    return df.set_index("unit_id")


def test_counts_at_every_level_and_hexagon(project, tmp_path):
    rows = [(i, la, lo, "U", 10 * (i + 1)) for i, (la, lo) in enumerate(PTS)]
    res = pt.add_points(project, csv(tmp_path / "clinics.csv", rows), key="clinics", lat="lat", lon="lon",
                        value_column="v", value_stat="sum")
    assert not res.failed, res.checks
    df = layer(project, "clinics")
    n = df["n_clinics"]
    assert n["D00"] == 3 and n["D10"] == 0 and n["D11"] == 1 and n["D55"] == 1     # the edge point: D00, first in order
    assert n["P0"] == 4 and n["P1"] == 0 and n["P2"] == 1 and n["XX"] == 5
    assert df.loc[[f"D{c}{r}" for c in range(6) for r in range(6)], "n_clinics"].sum() == 5   # every unit, 0s included
    assert df.loc["D00", "v_sum"] == 10 + 20 + 50 and df.loc["P2", "v_sum"] == 40
    t = read_targets(project)
    grid = list(t.sets[-1].ids)
    expected = pd.Series([h3.latlng_to_cell(la, lo, 3) for la, lo in PTS]).value_counts()
    assert all(df.loc[c, "n_clinics"] == expected.get(c, 0) for c in grid)
    assert df.loc[grid, "n_clinics"].sum() == sum(expected.get(c, 0) for c in grid)
    r = tomllib.loads(rc.recipe_path(project, "clinics").read_text(encoding="utf-8"))
    assert r["source"]["kind"] == "points" and r["points"]["contains_coordinates"] is True
    (n_col, v_col) = r["columns"]
    assert v_col["name"] == "v_sum" and "sum of 'v'" in v_col["method"]
    assert n_col["name"] == "n_clinics" and n_col["count"] is True and n_col["modelled"] is False
    assert "count of the points" in n_col["method"] and "match" not in r
    # a rebuild gives the same layer
    rc.layer_path(project, "clinics").unlink()
    again = rc.replay(project, "clinics")
    assert not again.failed and layer(project, "clinics").equals(df)


def test_rows_outside_the_area_and_bad_coordinates(project, tmp_path):
    rows = [(0, 40.5, 60.5, "U", 1), (1, 10.0, 10.0, "U", 1), (2, "x", 60.5, "U", 1), (3, "", 60.5, "U", 1),
            (4, 95.0, 60.5, "U", 1), (0, 40.5, 60.5, "U", 1)]
    res = pt.add_points(project, csv(tmp_path / "p.csv", rows), key="p", lat="lat", lon="lon")
    c = {x["check"]: x for x in res.checks}
    assert res.failed and res.layer is None and not rc.layer_path(project, "p").exists()
    assert c["coordinates"]["result"] == "FAIL" and "'lat' row 3 'x'" in c["coordinates"]["measured"]
    assert "1 row without a coordinate: rows 4" in c["coordinates"]["measured"]
    assert c["range"]["result"] == "FAIL" and "rows 5" in c["range"]["measured"]
    assert c["outside"]["result"] == "FAIL" and "1 point outside the study area: rows 2" in c["outside"]["measured"]
    assert c["duplicates"]["result"] == "warn" and "rows 1, 6" in c["duplicates"]["measured"]
    # with the out-of-area row allowed and the bad rows gone, the import passes and the duplicate counts twice
    res = pt.add_points(project, csv(tmp_path / "p.csv", [rows[0], rows[1], rows[5]]), key="p", lat="lat", lon="lon",
                        max_outside=1)
    c = {x["check"]: x for x in res.checks}
    assert not res.failed and c["outside"]["result"] == "warn" and layer(project, "p").loc["D00", "n_p"] == 2


def test_dhs_disc_shares_sum_to_one_per_point(project):
    t = read_targets(project)
    sets_m, outline_m = t.in_crs(t.crs), t.outline_in(t.crs)
    lonlat = [(60.5, 40.5), (61.0, 41.0), (60.02, 40.02), (63.0, 43.5)]      # inside, on a corner, at the edge, on an edge
    pts_m = gpd.GeoSeries(shapely.points(lonlat), crs=4326).to_crs(t.crs).to_numpy()
    kinds = ["urban", "rural", "rural", "urban"]
    shares = pt.disc_shares(pts_m, kinds, outline_m, sets_m)
    for k, (ip, it, w) in enumerate(shares[:-1]):         # every level tiles the study area exactly
        total = np.bincount(ip, weights=w, minlength=len(pts_m))
        assert np.allclose(total, 1.0, rtol=0, atol=1e-12), (k, total)
    ip, it, w = shares[2]                                   # districts: the corner point splits four ways
    corner: dict[str, float] = {}
    for i, j, s in zip(ip, it, w, strict=True):             # a rural point's 5 km and 10 km discs add up
        if i == 1:
            corner[t.sets[2].ids[j]] = corner.get(t.sets[2].ids[j], 0.0) + s
    assert set(corner) == {"D00", "D01", "D10", "D11"}
    # not exactly a quarter each: parallels and meridians are not straight, square lines in the projection
    assert all(abs(s - 0.25) < 0.005 for s in corner.values())
    inner = {t.sets[2].ids[j]: s for i, j, s in zip(ip, it, w, strict=True) if i == 0}
    assert inner == {"D00": pytest.approx(1.0, abs=1e-12)}


def test_dhs_import_is_modelled_and_preserves_the_total(project, tmp_path):
    rows = [(0, 40.5, 60.5, "U", 1), (1, 41.0, 61.0, "R", 1), (2, 40.02, 60.02, "rural", 1)]
    res = pt.add_points(project, csv(tmp_path / "dhs.csv", rows), key="dhs", lat="lat", lon="lon",
                        urban_column="kind", displacement="dhs")
    assert not res.failed, res.checks
    df = layer(project, "dhs")
    assert df.loc["XX", "n_dhs"] == pytest.approx(3.0, abs=1e-9)
    d = df.loc[[f"D{c}{r}" for c in range(6) for r in range(6)], "n_dhs"]
    assert d.sum() == pytest.approx(3.0, abs=1e-9) and 0 < d["D10"] < 1         # expected counts, not whole numbers
    col = rc.read_recipe(project, "dhs").columns[0]
    assert col["modelled"] is True and "Burgert" in col["method"] and "10 km (weight 0.01)" in col["method"]
    bad = pt.add_points(project, csv(tmp_path / "dhs.csv", [(0, 40.5, 60.5, "town", 1)]), key="dhs", lat="lat",
                        lon="lon", urban_column="kind", displacement="dhs")
    assert bad.failed and "row 1 'town'" in {x["check"]: x for x in bad.checks}["urban_rural"]["measured"]


def test_bad_arguments_write_nothing(project, tmp_path):
    path = csv(tmp_path / "x.csv", [(0, 40.5, 60.5, "U", 1)])
    for kw, msg in (({"lat": "nope", "lon": "lon"}, "no latitude column 'nope'"),
                    ({"lat": "lat", "lon": "lon", "displacement": "dhs"}, "needs the urban/rural column"),
                    ({"lat": "lat", "lon": "lon", "displacement": "jitter"}, "displacement must be one of"),
                    ({"lat": "lat", "lon": "lon", "value_column": "v", "value_stat": "max"}, "must be one of sum, mean")):
        with pytest.raises(IngestError, match=msg):
            pt.add_points(project, path, key="x", **kw)
    assert not rc.recipe_path(project, "x").exists()
