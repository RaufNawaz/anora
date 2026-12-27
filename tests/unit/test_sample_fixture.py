"""web/scripts/fixtures/sample.json, the browser checks' fixture for `anora demo`'s sample, CI's project (PLAN_1_0
F5): its names are the sample's, its files are Testland's under those names as make_sample.py writes them, and what
the scripts confirm (the misspelt key's suggestion, the parent offers, the old districts) is what the sample gives."""
from __future__ import annotations

import csv
import importlib.util
import json
import re
import shutil
from pathlib import Path

import pytest

from anora import project as proj
from anora.frame.io import read_frame

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "web" / "scripts" / "fixtures"
FIXTURE = FIXTURES / "sample.json"


def _make():
    spec = importlib.util.spec_from_file_location("make_sample", FIXTURES / "make_sample.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _rows(path: Path, **kw) -> list[list[str]]:
    with path.open(encoding=kw.pop("encoding", "utf-8"), newline="") as f:
        return list(csv.reader(f, **kw))


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    from anora import sample
    folder = tmp_path_factory.mktemp("demo") / "sample"
    sample.build(folder, say=lambda m: None)
    return folder


@pytest.fixture(scope="module")
def fx():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_the_files_are_testlands_under_the_samples_names(tmp_path):
    """make_sample.py, run again, writes the committed files: the CSVs, lines, points and 1252 file byte for byte,
    the workbook cell for cell (its zip carries the time it was written) and the grid value for value."""
    import openpyxl
    import rasterio
    assert _make().main([str(tmp_path)]) == 0
    committed = FIXTURES / "sample"
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(p.name for p in committed.iterdir())
    for p in tmp_path.iterdir():
        if p.suffix == ".xlsx":
            def cells(f):
                wb = openpyxl.load_workbook(f)
                return {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb}
            assert cells(p) == cells(committed / p.name)
        elif p.suffix == ".tif":
            with rasterio.open(p) as a, rasterio.open(committed / p.name) as b:
                assert (a.read(1) == b.read(1)).all() and a.transform == b.transform and a.crs == b.crs
        else:
            assert p.read_bytes() == (committed / p.name).read_bytes(), p.name
    # row for row and value for value: only the names changed
    for name in ("test_values.csv", "test_outcome.csv", "test_map_values.csv", "literacy.csv", "few_values.csv",
                 "test_old_values.csv", "parent_survey.csv"):
        tl, sm = _rows(FIXTURES / "testland" / name), _rows(committed / name)
        assert len(tl) == len(sm) and tl[0] == sm[0]
        assert [r[-1] for r in tl] == [r[-1] for r in sm], name


def test_the_fixture_names_the_sample(sample, fx):
    """sample.json's level, units and every key of its CSVs but the two made to miss are the sample's."""
    units = read_frame(sample / "build" / "frame").units
    level = units[units.level == fx["level"]]
    names = dict(zip(level.unit_id, level.name, strict=True))
    assert proj.load(sample).level_names[fx["level"]] == fx["unit"]
    assert proj.load(sample).level_names[fx["level"] - 1] == fx["fe"]
    assert names[fx["meant"]["id"]] == fx["meant"]["name"]
    parent = units.loc[units.unit_id == level.set_index("unit_id").loc[fx["meant"]["id"], "parent_id"], "name"]
    assert list(parent) == [fx["meant"]["parent"]]
    assert {fx["no_value"], fx["map_unit"], fx["drops"]["dialect_value"]["name"]} <= set(names.values())
    assert len(level) >= fx["figure_min"]
    assert set(fx["old"]["merge"]) <= set(names) and fx["old"]["meant"] in names.values()
    assert len([u for u in names if re.match(fx["old"]["keep"], u)]) == 12
    for d in [fx["values"], fx["outcome"], *fx["extra"], fx["few"], {"file": fx["map_values"]}]:
        with (FIXTURE.parent / d["file"]).open(encoding="utf-8", newline="") as fh:
            keys = [row[fx["key_column"]] for row in csv.DictReader(fh)]
        assert not set(keys) - set(names.values()) - {fx["misspelt"], fx["unknown"]}, d["file"]
    # none of the fixture's dataset keys is one of the sample's own
    have = {p.stem for p in (sample / "recipes").glob("*.toml")}
    assert not have & {fx["values"]["key"], fx["outcome"]["key"], fx["extra"][0]["key"], fx["few"]["key"],
                       fx["parents"]["key"]}


def test_the_misspelt_keys_suggest_the_unit_meant(sample, fx):
    from anora.ingest import match as m
    lu = m.read_level_units(proj.load(sample), fx["level"])
    best = m.suggest(lu, fx["misspelt"], "name")[0]
    assert (best["unit_id"], best["parent_name"], f"{best['ratio']:.2f}") == (fx["meant"]["id"], fx["meant"]["parent"],
                                                                              fx["meant"]["ratio"])
    assert m.suggest(lu, fx["old"]["misspelt"], "name")[0]["name"] == fx["old"]["meant"]
    assert m.suggest(lu, fx["parents"]["fuzzy"], "name")[0]["ratio"] < 1
    assert m.suggest(lu, fx["unknown"], "name") == []


def test_the_parent_values_are_offered_as_it_says(sample, fx, tmp_path):
    """verify_parent_map.cjs's file: the provinces spelt in part, each offered as the province the fixture names
    with the rows it turns exact; the orphan's parent offered none."""
    from anora.ingest import recipe as rc
    p = fx["parents"]
    folder = tmp_path / "copy"
    shutil.copytree(sample, folder)
    project = proj.load(folder)
    res = rc.add_dataset(project, FIXTURE.parent / p["file"], key=p["key"], level=fx["level"],
                         key_column=fx["key_column"], by="name", parent_column=p["column"])
    assert all(x["how"] == "unmatched" for x in res.rows)
    got = {x["source_parent"]: x["choices"] for x in rc.parent_proposals(project, p["key"])}
    assert got.pop(p["orphan"]["parent"]) == []
    assert got == {o["parent"]: [{"unit_id": o["unit"], "name": o["name"], "turns_exact": o["turns"]}]
                   for o in p["offers"]}


def test_points_and_lines_lie_inside_the_sample(sample, fx):
    """The points (DHS-displaced by up to 10 km) and every vertex of the lines lie 40 km inside the coast or more,
    so no check of theirs fails for a point or line outside the study area."""
    import geopandas as gpd
    from shapely.geometry import Point, shape
    coast = gpd.read_file(sample / "made_up" / "boundaries" / "provinces.geojson").to_crs(3857).union_all()
    inner = coast.buffer(-30_000)
    pts = gpd.GeoSeries([Point(float(r["lon"]), float(r["lat"])) for r in csv.DictReader(
        (FIXTURE.parent / fx["drops"]["points"]).open(encoding="utf-8"))], crs=4326).to_crs(3857)
    assert len(pts) == fx["drops"]["points_rows"] and pts.within(inner).all()
    lines = json.loads((FIXTURE.parent / fx["lines"]).read_text(encoding="utf-8"))["features"]
    assert len(lines) == 3
    assert gpd.GeoSeries([shape(f["geometry"]) for f in lines], crs=4326).to_crs(3857).within(inner).all()
