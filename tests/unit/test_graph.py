"""The build graph (anora.graph, `anora rebuild [--plan] [--all]`) on test_cli_data's small country with a
crosswalk and a dataset bridged through it: a second rebuild does nothing; an edited recipe, crosswalk or a
deleted layer rebuilds only what depends on it, and the plan names why; a step rebuilt to identical bytes
leaves the steps after it alone; a dataset is recorded when it is added."""
from __future__ import annotations

import json

import geopandas as gpd
import pytest
from shapely.geometry import box
from test_cli import run
from test_cli_data import built_template, folder  # noqa: F401 - fixtures

from anora import graph
from anora import project as proj


@pytest.fixture
def bridged(folder, capsys, tmp_path):  # noqa: F811
    gpd.GeoDataFrame({"code": ["W", "E1", "E2", "I"], "dname": ["West", "East Lower", "East Upper", "Island"]},
                     geometry=[box(10, 0, 11, 2), box(11, 0, 12, 1), box(11, 1, 12, 2), box(13, 0, 13.5, 0.5)],
                     crs=4326).to_file(tmp_path / "dist1991.gpkg", driver="GPKG")
    assert run(capsys, "crosswalk", "add", str(tmp_path / "dist1991.gpkg"), "--project", str(folder),
               "--id", "code", "--name", "dname")[0] == 0
    (tmp_path / "old.csv").write_text("code,people\nW,100\nE1,30\nE2,40\nI,5\n", encoding="utf-8", newline="\n")
    assert run(capsys, "data", "add", str(tmp_path / "old.csv"), "--project", str(folder), "--old-boundaries",
               "dist1991", "--key", "code", "--by", "code", "--extensive", "people")[0] == 0
    code, out, err = run(capsys, "rebuild", "--project", str(folder))
    assert code == 0, out + err
    return folder


def stale(root) -> dict[str, str]:
    return {r["name"]: r["why"] for r in graph.plan(proj.load(root)) if r["stale"]}


def test_order_and_needs(bridged):
    ns = graph.nodes(proj.load(bridged))
    names = list(ns)
    assert names[0] == "frame" and names.index("crosswalk:dist1991") < names.index("dataset:old")
    assert set(ns["dataset:old"].needs) == {"frame", "crosswalk:dist1991"}


def test_a_second_rebuild_does_nothing(bridged, capsys):
    assert stale(bridged) == {}
    code, out, _ = run(capsys, "rebuild", "--project", str(bridged))
    assert code == 0 and "0 steps rebuilt" in out and "frame: up to date" in out
    code, out, _ = run(capsys, "rebuild", "--plan", "--project", str(bridged))
    assert code == 0 and "0 steps of" in out and "nothing was done" in out


def test_an_edited_recipe_rebuilds_only_its_dataset(bridged, capsys):
    r = bridged / "recipes" / "old.toml"
    r.write_text(r.read_text(encoding="utf-8").replace('label = ""', 'label = "People in 1991"', 1), encoding="utf-8")
    assert stale(bridged) == {"dataset:old": "changed: recipes/old.toml"}
    code, out, _ = run(capsys, "rebuild", "--project", str(bridged))
    assert code == 0 and "1 step rebuilt" in out and "crosswalk:dist1991: up to date" in out
    assert stale(bridged) == {}


def test_a_deleted_layer_is_rebuilt(bridged):
    (bridged / "build" / "layers" / "old.parquet").unlink()
    assert stale(bridged) == {"dataset:old": "its output is missing or not as built"}


def test_identical_output_stops_there(bridged, capsys):
    t = bridged / "crosswalks" / "dist1991.toml"
    t.write_text(t.read_text(encoding="utf-8") + "\n# a comment changes the bytes, not the crosswalk\n", encoding="utf-8")
    s = stale(bridged)
    assert s["crosswalk:dist1991"] == "changed: crosswalks/dist1991.toml"
    assert s["dataset:old"] == "needs crosswalk:dist1991, rebuilt first"
    code, out, _ = run(capsys, "rebuild", "--project", str(bridged))
    assert code == 0 and "1 step rebuilt" in out and "dataset:old: up to date" in out


def test_a_new_dataset_is_recorded_when_added(bridged, capsys, tmp_path):
    (tmp_path / "more.csv").write_text("district,more\nWest Upper,1\n", encoding="utf-8", newline="\n")
    code, out, err = run(capsys, "data", "add", str(tmp_path / "more.csv"), "--project", str(bridged), "--level", "2",
                         "--key", "district", "--by", "name")
    assert code == 0, out + err
    rec = graph.read_record(proj.load(bridged))
    assert "dataset:more" in rec and stale(bridged) == {}
    del rec["dataset:more"]                       # as before a dataset was recorded at import: only it is stale
    (bridged / "build" / "graph.json").write_text(json.dumps(rec), encoding="utf-8")
    assert set(stale(bridged)) == {"dataset:more"}


def test_all_rebuilds_everything(bridged, capsys):
    rows = graph.plan(proj.load(bridged), everything=True)
    assert all(r["stale"] for r in rows)
    code, out, _ = run(capsys, "rebuild", "--all", "--project", str(bridged))
    assert code == 0 and f"{len(rows)} steps rebuilt" in out


def test_a_record_that_is_not_a_table_is_read_as_empty(bridged):
    p = proj.load(bridged)
    for junk in ("[]", "null", '{"frame": 3}'):
        (bridged / "build" / "graph.json").write_text(junk, encoding="utf-8")
        assert "frame" not in graph.read_record(p)
        assert graph.note_built(p, "dataset:old") is not None          # an import is never failed by it


def test_tests_on_changed_data_are_named(tmp_path):
    import synthetic_project as sp
    from test_server_analysis import make

    from anora.analysis.context import project_context_for
    from anora.analysis.log import run_and_log, set_hidden
    root = make(tmp_path)
    p = proj.load(root)
    assert graph.stale_tests(p) == []
    e = run_and_log(root, project_context_for(root), sp.spec())
    assert graph.stale_tests(p) == []
    edited = list((root / "recipes").glob("*.toml"))
    assert edited
    for r in edited:
        r.write_text(r.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    assert graph.stale_tests(p) == [e["id"]]
    set_hidden(root, e["id"], True)
    assert graph.stale_tests(p) == []                 # a hidden test is not named
