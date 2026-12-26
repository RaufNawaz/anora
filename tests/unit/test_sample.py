"""The sample (anora.sample, `anora demo FOLDER`; docs/PLAN_1_0.md A4a): a made-up country of 4 provinces and 48
districts built offline through the local provider, and its three datasets. No log line is written: the study
(plan, tests, table) is A4b and waits for decision 21."""
from __future__ import annotations

import csv
import shutil
import socket
import time
import tomllib
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest

from anora import cli, sample
from anora.author import author, fixed
from anora.ingest import recipe as rc

MADE_UP = "made up for the sample"


def _no_network(*args, **kwargs):
    raise AssertionError("the sample opened a network connection")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Two builds of the sample, each with sockets disabled; (first folder, second folder, seconds of the first)."""
    out = []
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(socket.socket, "connect", _no_network)
        mp.setattr(socket, "create_connection", _no_network)
        mp.setattr(socket, "getaddrinfo", _no_network)
        for name in ("one", "two"):
            folder = tmp_path_factory.mktemp("sample") / name
            t = time.perf_counter()
            sample.build(folder, say=lambda m: None)
            out.append((folder, time.perf_counter() - t))
    return out[0][0], out[1][0], out[0][1]


def _toml(folder: Path) -> dict:
    return tomllib.loads((folder / "anora.toml").read_text(encoding="utf-8"))


def test_the_country_has_4_provinces_48_districts_and_about_1200_hexagons(built):
    folder, _, _ = built
    units = gpd.read_parquet(folder / "build" / "frame" / "units.parquet")
    counts = units.groupby("level").size().to_dict()
    assert counts == {0: 1, 1: 4, 2: 48}
    provinces = units[units["level"] == 1]
    districts = units[units["level"] == 2]
    assert districts.groupby("parent_id").size().tolist() == [12, 12, 12, 12]
    assert set(districts["parent_id"]) == set(provinces["unit_id"])
    assert districts["name"].is_unique and provinces["name"].is_unique
    assert all(g.geom_type == "Polygon" for g in provinces.geometry)      # each province in one piece
    hexes = pd.read_parquet(folder / "build" / "frame" / "crosswalk.parquet", columns=["h3_id"])
    assert 1_000 <= hexes["h3_id"].nunique() <= 1_400
    with open(folder / "checks" / "frame.csv", encoding="utf-8") as f:
        checks = list(csv.DictReader(f))
    assert checks and all(r["result"] != "FAIL" for r in checks)


def test_the_boundaries_may_travel_and_say_they_are_made_up(built):
    folder, _, _ = built
    t = _toml(folder)
    b = t["boundaries"]
    assert b["provider"] == "local" and b["redistributable"] is True and b["licence"] == "CC0-1.0"
    assert MADE_UP in t["project"]["country_name"]
    assert MADE_UP in t["study_area"]["note"]
    # the boundary files sit inside the project, recorded relative to it, so the folder can be copied whole
    for lv in t["local"]["levels"]:
        assert not Path(lv["path"]).is_absolute() and (folder / lv["path"]).is_file()
    readme = (folder / "made_up" / "README.md").read_text(encoding="utf-8")
    assert MADE_UP in readme and "CC0" in readme


def test_the_xlsx_matches_exactly_and_every_column_says_made_up(built):
    folder, _, _ = built
    p = sample.project(folder)
    xlsx = rc.read_recipe(p, sample.TABLE_KEY)
    assert xlsx.format == "xlsx"
    rows = rc.read_matches(p, sample.TABLE_KEY).values()
    assert len(rows) == 48 and all(r["how"] == "exact_name" for r in rows)
    assert rc.layer_path(p, sample.TABLE_KEY).is_file()
    for key in rc.list_keys(p):
        for c in rc.read_recipe(p, key).columns:
            assert MADE_UP in c["label"] and MADE_UP in c["caveat"], (key, c["name"])


def test_the_csv_ships_its_two_inexact_keys_undecided(built):
    folder, _, _ = built
    p = sample.project(folder)
    rows = list(rc.read_matches(p, sample.CSV_KEY).values())
    assert len(rows) == 48
    open_rows = [r for r in rows if r["how"] not in ("exact_name", "exact_code")]
    assert len(open_rows) == 2
    assert all(r["how"] == "unmatched" and r["by"] == "" and r["decided"] == "" for r in open_rows)
    names = set(gpd.read_parquet(folder / "build" / "frame" / "units.parquet")["name"])
    misspelt = [r for r in open_rows if r["source_key"] not in names]
    other_parent = [r for r in open_rows if r["source_key"] in names]
    assert len(misspelt) == 1 and len(other_parent) == 1
    assert other_parent[0]["source_parent"] not in names          # the parent is spelt differently
    assert not rc.layer_path(p, sample.CSV_KEY).is_file()       # nothing is used until a person decides


def test_every_decided_match_is_by_sample_and_no_log_line_is_written(built):
    folder, _, _ = built
    p = sample.project(folder)
    for key in (sample.TABLE_KEY, sample.CSV_KEY):
        for r in rc.read_matches(p, key).values():
            assert r["by"] in ("sample", "") and (r["by"] == "sample") == bool(r["decided"])
    assert not (folder / "analyses" / "log.jsonl").exists()
    assert not (folder / "analyses" / "plan.toml").exists()


def test_the_clinics_are_points_counted_into_the_districts(built):
    folder, _, _ = built
    p = sample.project(folder)
    pts = pd.read_csv(folder / "made_up" / "data" / "clinics.csv")
    assert list(pts.columns[:3]) == ["clinic_id", "lat", "lon"]
    layer = pd.read_parquet(rc.layer_path(p, sample.POINTS_KEY))
    districts = set(gpd.read_parquet(folder / "build" / "frame" / "units.parquet").query("level == 2")["unit_id"])
    col = rc.read_recipe(p, sample.POINTS_KEY).column_names[0]
    assert int(layer[layer["unit_id"].isin(districts)][col].sum()) == len(pts)


def test_two_builds_write_the_same_frame_and_data(built):
    one, two, _ = built
    stamped = {"anora.toml", "sources.tsv"} | {f"matches/{k}.tsv" for k in (sample.TABLE_KEY, sample.CSV_KEY)}
    files = sorted(f.relative_to(one).as_posix() for f in one.rglob("*") if f.is_file())
    assert files == sorted(f.relative_to(two).as_posix() for f in two.rglob("*") if f.is_file())
    for rel in files:
        if rel.startswith("build/graph") or rel in stamped:
            continue
        assert (one / rel).read_bytes() == (two / rel).read_bytes(), rel
    # the time-stamped files differ only in their stamps (the time `anora demo` ran)
    for key in (sample.TABLE_KEY, sample.CSV_KEY):
        a, b = (rc.read_matches(sample.project(f), key) for f in (one, two))
        assert {k: {**v, "decided": ""} for k, v in a.items()} == {k: {**v, "decided": ""} for k, v in b.items()}


def test_the_build_is_quick(built):
    _, _, seconds = built
    assert seconds < 15


def test_a_newcomers_first_ols_prints_a_p(built, tmp_path):
    """Welfare on clinics at districts, robust: at least 10 residual df, so the headline prints p. Run in a copy."""
    import anora
    folder, _, _ = built
    copy = tmp_path / "copy"
    shutil.copytree(folder, copy)
    e = anora.open(copy).test("Districts with more clinics have higher welfare.", "welfare", "clinics_per_10k", "+",
                              unit="district", perms=99, mperms=99)
    assert "error" not in e and e["by"] != "sample"          # her test, not the sample's
    assert e["n"] == 48 and e["n"] - e["k"] >= 10 and not e["few"]
    assert e["terms"][1]["key"] == "clinics_per_10k" and e["terms"][1]["pH"] is not None


def test_the_demo_command_builds_into_a_new_folder_and_refuses_one_in_use(tmp_path, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(sample, "build", lambda folder, say: seen.append(folder))
    assert cli.main(["demo", str(tmp_path / "s")]) == cli.EXIT_OK and seen == [tmp_path / "s"]
    assert "anora open --project" in capsys.readouterr().out
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "notes.txt").write_text("mine")
    monkeypatch.undo()
    assert cli.main(["demo", str(tmp_path / "busy")]) == cli.EXIT_ERROR
    assert "not empty" in capsys.readouterr().err
    assert (tmp_path / "busy" / "notes.txt").read_text() == "mine"


def test_a_fixed_author_holds_for_its_block_only(tmp_path):
    before = author(tmp_path)
    with fixed("sample"):
        assert author(tmp_path) == "sample"
    assert author(tmp_path) == before


def test_the_boundaries_and_readme_are_written_with_lf_on_every_platform(built):
    """sources.tsv pins the boundary files' bytes; git's `* text=auto eol=lf` would turn CRLF into LF on commit."""
    folder, _, _ = built
    for rel in ("boundaries/provinces.geojson", "boundaries/districts.geojson", "README.md"):
        assert b"\r" not in (folder / "made_up" / rel).read_bytes(), rel


def test_every_source_row_says_it_was_generated_and_carries_cc0(built):
    from anora import project as proj
    folder, _, _ = built
    rows = proj.read_sources(sample.project(folder))
    assert {r.key for r in rows if r.key.startswith(proj.DATASET_SOURCE_PREFIX)} == {
        f"dataset:{k}" for k in (sample.TABLE_KEY, sample.CSV_KEY, sample.POINTS_KEY)}
    for r in rows:
        assert "supplied by the user" not in r.note, r.key
        assert r.licence == "CC0-1.0" and r.publisher == sample.PUBLISHER, r.key
    assert all(MADE_UP in r.note for r in rows if r.key.startswith(proj.DATASET_SOURCE_PREFIX))


def test_the_folder_is_expanded_and_a_failed_build_leaves_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    seen = []

    def country(folder, say):
        seen.append(folder)
        (folder / "made_up").mkdir(parents=True)
        (folder / "made_up" / "README.md").write_text("partial")
        raise RuntimeError("a step failed")
    monkeypatch.setattr(sample, "_country", country)
    with pytest.raises(RuntimeError):
        sample.build("~/s", say=lambda m: None)
    assert seen == [tmp_path / "home" / "s"] and not (tmp_path / "~").exists()
    assert not (tmp_path / "home" / "s").exists()            # nothing left to block the next try
    (tmp_path / "empty").mkdir()
    with pytest.raises(RuntimeError):
        sample.build("empty", say=lambda m: None)
    assert seen[-1] == tmp_path / "empty" and list((tmp_path / "empty").iterdir()) == []
