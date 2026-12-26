"""The sample (anora.sample, `anora demo FOLDER`; docs/PLAN_1_0.md A4): a made-up country of 4 provinces and 48
districts built offline through the local provider, its three datasets (A4a), and its generated study (A4b, by
Rauf's decision 21 of 26 December 2026): a sealed plan, six tests (one hidden, one without a p), Table 1 and a
package, every log line by "sample" under a header saying no person did these steps; the match verdicts undecided."""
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
from anora.analysis import jobs
from anora.analysis.log import read_log
from anora.author import author, fixed
from anora.ingest import recipe as rc

MADE_UP = "made up for the sample"
RERUNS: list[tuple[str, str]] = []


def _no_network(*args, **kwargs):
    raise AssertionError("the sample opened a network connection")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Two builds of the sample, each with sockets disabled; (first folder, second folder, seconds of the first)."""
    out = []
    real = jobs.run_local

    def rerun(folder, ctx, e, lang):          # who runs each planned test again, and in what order
        RERUNS.append((e["id"], author(folder)))
        return real(folder, ctx, e, lang)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(jobs, "run_local", rerun)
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
    rows = rc.read_matches(p, sample.PROVINCE_KEY).values()          # its provinces sheet: 4 rows, exact
    assert len(rows) == 4 and all(r["how"] == "exact_name" for r in rows)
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


def test_every_decided_match_is_by_sample(built):
    folder, _, _ = built
    p = sample.project(folder)
    for key in (sample.TABLE_KEY, sample.PROVINCE_KEY, sample.CSV_KEY):
        for r in rc.read_matches(p, key).values():
            assert r["by"] in ("sample", "") and (r["by"] == "sample") == bool(r["decided"])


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
    stamped = {"anora.toml", "sources.tsv", "analyses/log.jsonl"} | {
        f"matches/{k}.tsv" for k in (sample.TABLE_KEY, sample.PROVINCE_KEY, sample.CSV_KEY)}
    files = sorted(f.relative_to(one).as_posix() for f in one.rglob("*") if f.is_file())
    assert files == sorted(f.relative_to(two).as_posix() for f in two.rglob("*") if f.is_file())
    for rel in files:
        # The package and the runs carry the log's hashes, the build's time and the machine's Python.
        if rel.startswith(("build/graph", "package/", "analyses/runs/")) or rel in stamped:
            continue
        assert (one / rel).read_bytes() == (two / rel).read_bytes(), rel
    # the time-stamped files differ only in their stamps (the time `anora demo` ran)
    for key in (sample.TABLE_KEY, sample.PROVINCE_KEY, sample.CSV_KEY):
        a, b = (rc.read_matches(sample.project(f), key) for f in (one, two))
        assert {k: {**v, "decided": ""} for k, v in a.items()} == {k: {**v, "decided": ""} for k, v in b.items()}


def test_the_build_is_quick(built):
    _, _, seconds = built
    assert seconds < 15


THREE = [  # (outcome, x, options): the README's three tests to try (A4c), as a newcomer types them
    ("welfare", "clinics_per_10k", {}),
    ("welfare", "clinics_per_10k", {"fe": "province", "se": "cl_province"}),
    ("n_clinics", "welfare", {"model": "poisson", "exposure": "population"}),
]


@pytest.fixture(scope="module")
def newcomer(built, tmp_path_factory):
    """The three tests run by a person (not "sample") in a copy of the sample: their entries, and the sample's log."""
    import anora
    folder, _, _ = built
    copy = tmp_path_factory.mktemp("newcomer") / "copy"
    shutil.copytree(folder, copy)
    p = anora.open(copy)
    return [p.test("Her test.", y, x, "+", **kw) for y, x, kw in THREE], read_log(folder)


@pytest.mark.parametrize("i", range(3))
def test_the_three_tests_a_newcomer_tries_each_print_a_p(newcomer, i):
    from anora.stats.run import head_p
    mine, theirs = newcomer
    e = mine[i]
    assert "error" not in e and e["by"] != "sample" and not e["id"].startswith("sample-")   # hers, not the sample's
    assert e["n"] == 48 and e["n"] - e["k"] >= 10 and not e["few"]                            # the rule of 10 passes
    x = e["terms"][1]
    assert x["key"] == THREE[i][1] and head_p(x) is not None and 0 < head_p(x) < 1
    assert x["placebo"]["R"] > 0 and x["placebo"]["p"] >= 1 / (1 + x["placebo"]["R"])        # a rank, not a t
    assert x["b"] == theirs[i]["terms"][1]["b"]                    # the same estimate as the sample's planned test


def test_with_province_fixed_effects_43_df_but_the_clustered_p_rests_on_t3(newcomer):
    e = newcomer[0][1]
    assert e["n"] - e["k"] == 43 == e["df"] and e["G"] == 4 and e["dfP"] == 3
    assert newcomer[0][2]["model"] == "poisson"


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
        f"dataset:{k}" for k in (sample.TABLE_KEY, sample.PROVINCE_KEY, sample.CSV_KEY, sample.POINTS_KEY)}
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


# ---- the study (A4b, A4c) ----------------------------------------------------------------------------

def _lines(folder: Path) -> list[dict]:
    import json
    return [json.loads(s) for s in (folder / "analyses" / "log.jsonl").read_text(encoding="utf-8").splitlines()]


def test_the_log_says_it_is_generated_and_every_line_is_by_sample(built):
    from anora.analysis.verify_log import verify
    folder, _, _ = built
    lines = _lines(folder)
    assert lines[0]["format"] == "anora-log" and lines[0]["note"] == sample.NOTE
    assert sample.NOTE == "generated by anora demo; no person did these steps"
    assert all(o["by"] == "sample" for o in lines)
    assert [o["id"] for o in lines if o.get("type") == "test"] == [f"sample-{n}" for n in range(1, 7)]
    assert verify(folder / "analyses" / "log.jsonl")[0]


def test_the_planned_tests_are_rerun_by_sample_one_after_another(built):
    # in worker threads author() lost fixed("sample"), and a rerun's log line would name the person
    assert RERUNS == [(f"sample-{n}", "sample") for n in (1, 2, 3)] * 2


def test_the_plan_is_sealed_before_the_tests_and_each_test_is_labelled(built):
    from anora.analysis import prereg
    folder, _, _ = built
    lines = _lines(folder)
    seal = next(i for i, o in enumerate(lines) if o.get("event") == "plan-sealed")
    assert seal < min(i for i, o in enumerate(lines) if o.get("type") == "test")
    st = prereg.state(folder)
    assert st["sealed"] and not st["modified"]
    labs = prereg.labels(folder)
    status = {e["id"]: prereg.label_of(labs, e)["status"] for e in read_log(folder)}
    assert status == {"sample-1": "planned", "sample-2": "planned", "sample-3": "planned",
                      "sample-4": "exploratory", "sample-5": "exploratory", "sample-6": "deviation"}


def test_six_tests_one_hidden_one_without_a_p(built):
    from anora.stats.run import head_p
    folder, _, _ = built
    log = read_log(folder)
    assert len(log) == 6 and not any(e.get("error") for e in log)
    assert [e["id"] for e in log if e.get("cleared")] == ["sample-5"]
    no_p = [e["id"] for e in log if all(head_p(t) is None for t in e["terms"] if t["role"] == "x")]
    assert no_p == ["sample-4"]
    four = log[3]
    assert four["unit"] == "province" and four["n"] == 4 and four["few"]


def test_the_planted_lesson_holds(built):
    """Few clusters: with province fixed effects 43 residual df, so the headline prints p, but 4 clusters, so
    the clustered p rests on t(3), the wild cluster bootstrap enumerates 16 sign patterns; the residuals cluster in
    space (Moran's I near p 0.03)."""
    from anora.stats.run import head_p
    folder, _, _ = built
    log = {e["id"]: e for e in read_log(folder)}
    for i in ("sample-1", "sample-2", "sample-3"):                 # the three planned tests print p
        x = next(t for t in log[i]["terms"] if t["role"] == "x")
        assert head_p(x) is not None and x["sign"] == "+" and x["b"] > 0, i
    two = log["sample-2"]
    assert two["df"] == 43 and two["G"] == 4 and two["dfP"] == 3 and not two["few"]
    assert 0.01 < two["moran"]["p"] < 0.06
    assert log["sample-3"]["model"] == "poisson"


def test_the_wild_cluster_bootstrap_has_16_sign_patterns(built, tmp_path):
    import anora
    folder, _, _ = built
    copy = tmp_path / "copy"
    shutil.copytree(folder, copy)
    w = anora.open(copy).wildboot("sample-2")
    assert w["B"] == 16 and w["G"] == 4 and w["enumerated"]
    assert w["p"] >= 0.125


def test_table_1_holds_the_three_district_columns(built):
    folder, _, _ = built
    md = (folder / "paper" / "table_1.md").read_text(encoding="utf-8")
    tex = (folder / "paper" / "table_1.tex").read_text(encoding="utf-8")
    for i in ("sample-1", "sample-2", "sample-6"):
        assert i in md and i in tex
    assert "sample-3" not in md and "\\toprule" in tex


def test_python_reran_the_planned_tests_and_the_missing_languages_read_not_run_here(built):
    import json

    from anora.analysis.jobs import program
    folder, _, _ = built
    for i in ("sample-1", "sample-2", "sample-3"):
        r = json.loads((folder / "analyses" / "runs" / f"{i}_python.json").read_text(encoding="utf-8"))
        assert r["ok"] and r["worst"] < 1e-6, i
    readme = (folder / "README.md").read_text(encoding="utf-8")
    assert sample.NOTE in readme and "Python agrees to 1e-6" in readme
    for lang, name in (("stata", "Stata"), ("r", "R")):
        assert (f"{name} not run here" in readme) == (program(lang) is None)
        assert not (folder / "analyses" / "runs" / f"sample-1_{lang}.json").exists()


def test_the_package_says_each_datasets_licence_as_sources_tsv_records_it(built):
    """The sample's sources.tsv gives every dataset CC0-1.0: the package's "Left out" lines and its README say so
    (anora.export.package), not that the licence is not recorded."""
    folder, _, _ = built
    readme = (folder / "package" / "README.md").read_text(encoding="utf-8")
    assert "licence is not recorded" not in readme and "does not record a licence for the datasets" not in readme
    left = [x for x in readme.splitlines() if x.startswith("- source file dataset:")]
    assert len(left) == 4 and all("its licence, CC0-1.0, is in sources.tsv" in x for x in left), left
    kept = [x for x in readme.splitlines() if x.startswith("The original file is **not included**")]
    assert len(kept) == 4 and all("(its licence: CC0-1.0)" in x for x in kept), kept


def test_the_package_verifies_with_python(built):
    from anora.export.verify import verify
    folder, _, _ = built
    res = verify(folder / "package", langs=("python",))
    rows = {r["check"]: r["result"] for r in res["rows"]}
    assert res["ok"], res["rows"]
    assert rows["files"] == "PASS" and rows["chain"] == "PASS" and rows["plan"] == "PASS"
    runs = {r["check"]: r["result"] for r in res["rows"] if r["check"].startswith("run python")}
    # every test that ran has its script, and each agrees with the log (sample-4 has no p, but has estimates)
    assert runs == {f"run python #sample-{n}": "PASS" for n in range(1, 7)}


def test_the_build_graph_knows_the_frame_and_datasets_were_built(built):
    from anora import graph
    folder, _, _ = built
    rows = {r["name"]: r for r in graph.plan(sample.project(folder))}
    assert not rows["frame"]["stale"], rows["frame"]["why"]
    for key in (sample.TABLE_KEY, sample.PROVINCE_KEY, sample.POINTS_KEY):
        assert not rows[f"dataset:{key}"]["stale"], rows[f"dataset:{key}"]["why"]
    # the survey's layer waits for a person to decide its two keys, so it was never built, and says so
    assert rows[f"dataset:{sample.CSV_KEY}"]["stale"]


def test_a_log_is_begun_only_once(tmp_path):
    from anora.analysis import log as lg
    lg.begin(tmp_path, note=sample.NOTE)
    with pytest.raises(ValueError, match="already holds a log"):
        lg.begin(tmp_path, note="again")
    assert [o["note"] for o in _lines(tmp_path)] == [sample.NOTE]
