"""tools/ci/make_ci_project.py, the project CI's browser job opens until `anora demo` exists (PLAN_1_0 F2, F5):
Testland of web/scripts/fixtures/make_testland.py (36 named one-degree districts D<c><r> in three provinces P0-P2)
built offline through the real `anora new --provider local` and `frame build`, with nothing imported, so that every
browser check runs on it with VERIFY_FIXTURE=web/scripts/fixtures/testland.json: one project for all of them."""
from __future__ import annotations

import csv
import importlib.util
import json
import socket
from pathlib import Path

import pandas as pd
import pytest

from anora import project as proj
from anora.frame.io import read_frame

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "web" / "scripts" / "fixtures" / "testland.json"


def _tool():
    spec = importlib.util.spec_from_file_location("make_ci_project", REPO / "tools" / "ci" / "make_ci_project.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("ci") / "proj"
    real = socket.socket

    def refuse(*a, **k):
        raise AssertionError("the CI project must be built without the network")
    socket.socket = refuse
    try:
        code = _tool().main([str(folder)])
    finally:
        socket.socket = real
    return folder, code


def test_builds_testland_offline(built):
    folder, code = built
    assert code == 0
    p = proj.load(folder)
    assert (p.country, p.country_name, p.provider) == ("XXX", "Testland", "local")
    f = read_frame(folder / "build" / "frame")
    counts = f.units.groupby("level").size().to_dict()
    assert counts == {0: 1, 1: 3, 2: 36}
    assert 1_000 <= len(f.grid) <= 1_600
    assert sorted(f.units.loc[f.units.level == 2, "unit_id"]) == sorted(f"D{c}{r}" for c in range(6) for r in range(6))


def test_every_check_passes_and_nothing_is_imported(built):
    """The write-type checks import their own datasets into a fresh copy each (fixture.cjs, as a program, imports
    the fixture's for those that expect them, verify.cjs and verify_a11y.cjs among them: tools/ci/browser_checks.sh)."""
    folder, _ = built
    assert set(pd.read_csv(folder / "checks" / "frame.csv")["result"]) <= {"pass", "warn"}
    assert not list(folder.glob("recipes/*.toml"))
    assert not list(folder.glob("build/layers/*"))


def test_the_fixture_names_this_project(built):
    """testland.json describes the CI project: its level, its names (the misspelt key's unit, the unit with no value,
    the unit verify_maps.cjs reads, the parent named in the match review) and every key of its CSVs but the two made
    to miss are district names here, so the fixture and the project cannot drift apart again."""
    folder, _ = built
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    f = read_frame(folder / "build" / "frame")
    units = f.units
    level = units[units.level == fx["level"]]
    names = dict(zip(level.unit_id, level.name, strict=True))
    assert names[fx["meant"]["id"]] == fx["meant"]["name"]
    parent = units.loc[units.unit_id == level.set_index("unit_id").loc[fx["meant"]["id"], "parent_id"], "name"]
    assert list(parent) == [fx["meant"]["parent"]]
    assert {fx["no_value"], fx["map_unit"]} <= set(names.values())
    assert len(level) >= fx["figure_min"]
    files = [fx["values"], fx["outcome"], *fx["extra"], fx["few"], {"file": fx["map_values"]}]
    for d in files:
        with (FIXTURE.parent / d["file"]).open(encoding="utf-8", newline="") as fh:
            keys = [row[fx["key_column"]] for row in csv.DictReader(fh)]
        missing = set(keys) - set(names.values()) - {fx["misspelt"], fx["unknown"]}
        assert not missing, (d["file"], missing)


def test_the_fixtures_parent_values_are_offered_as_it_says(built, tmp_path):
    """verify_parent_map.cjs's file (testland.json "parents", decision 18): its provinces spelt as the frame does not,
    each offered as the province the fixture names with the rows it turns exact, its orphan's parent offered none."""
    import shutil

    from anora.ingest import recipe as rc
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))["parents"]
    folder = tmp_path / "proj"
    shutil.copytree(built[0], folder)
    p = proj.load(folder)
    res = rc.add_dataset(p, FIXTURE.parent / fx["file"], key=fx["key"], level=2, key_column="district", by="name",
                         parent_column=fx["column"])
    assert all(x["how"] == "unmatched" for x in res.rows)                       # nothing decided before a mapping
    got = {x["source_parent"]: x["choices"] for x in rc.parent_proposals(p, fx["key"])}
    assert got.pop(fx["orphan"]["parent"]) == []
    assert got == {o["parent"]: [{"unit_id": o["unit"], "name": o["name"], "turns_exact": o["turns"]}]
                   for o in fx["offers"]}


def test_refuses_an_existing_folder(built, capsys):
    folder, _ = built
    assert _tool().main([str(folder)]) == 2
    assert "already exists" in capsys.readouterr().err
