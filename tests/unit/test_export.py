"""The replication package (anora.export) on the made-up project of tests/synthetic_project.py, set up
as a GADM-like project whose boundaries may not be redistributed: the README's sections, the
excluded source with its fetch instructions and SHA-256, nothing from build/sources copied, the
layer, unit and codebook CSVs equal to the project's Parquet and recipes, three scripts per test, the
exported Python run here and compared with the log to 1e-6, the log with its Benjamini-Hochberg p,
the zip, a redistributable project's GeoPackage, `anora export` and the server's endpoints."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import zipfile

import geopandas as gpd
import pandas as pd
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient

from anora import __version__, cli
from anora import project as proj
from anora.analysis import jobs as jb
from anora.analysis.context import project_context_for
from anora.analysis.log import _plain, append, entry_of, read_log, run_and_log
from anora.codegen import runlocal
from anora.codegen.python import python_code
from anora.export import build_package, manifest
from anora.frame.io import read_frame
from anora.frame.model import SourceFile
from anora.server.app import create_app
from anora.stats.run import bh, hyp_key, run_spec

GADM_URL = "https://example.org/gadm/gadm41_XXX.gpkg"
SECTIONS = ["## Overview", "## Data availability and provenance statements", "### Statement about rights",
            "### Summary of availability", "### Details on each data source",
            "### Boundaries and coordinate reference system", "## Dataset list", "## Computational requirements",
            "### Software requirements", "### Controlled randomness", "### Memory, runtime and storage requirements",
            "## Description of programs", "## Instructions to replicators", "## List of tables and results",
            "## References", "## Not recorded"]
README_CONLEY = ("Conley standard errors: the comment on them in the Stata and R scripts names the centroid columns "
                 "`cent_lat` and `cent_lon`, which the scripts' own data does not carry. They are in the unit data CSV "
                 "of the test's level, which is not included in this package; in Anora, \"Download the data (CSV)\" "
                 "under \"The result in full\" on the test's card writes it (`anora_test_<id>_<level>.csv`).")


def make(root, redistributable: bool):
    sp.build(root)
    f = read_frame(root / "build" / "frame")
    p = proj.Project(folder=root, country="XXX", country_name="Testland", provider="gadm" if not redistributable
                     else "ocha", provider_version="4.1", licence="no redistribution" if not redistributable
                     else "CC BY-IGO", redistributable=redistributable, crs=f.crs, h3_res=f.h3_res,
                     h3_parent_res=f.h3_parent_res, cell_cap=60_000, level_names=f.level_names,
                     level_names_plural=f.level_names_plural, level0_included=["XXX"], level0_excluded=["Z01"],
                     level0_names={"XXX": "Testland mainland", "Z01": "Neighbourland"})
    p.save()
    raw = root / "build" / "sources" / "gadm" / "gadm41_XXX.gpkg"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(b"a GADM-like boundary file, not to be redistributed\n")
    ds = root / "build" / "sources" / "datasets" / "welfare" / "welfare.csv"
    ds.parent.mkdir(parents=True)
    ds.write_bytes(b"code,welfare,lights\nD00,1.5,2\n")
    sha = {x: hashlib.sha256(x.read_bytes()).hexdigest() for x in (raw, ds)}
    proj.write_sources(p, [
        SourceFile("gadm41_XXX", GADM_URL, raw, sha[raw], "2026-12-01T00:00:00+00:00", "GADM", "no redistribution",
                   "https://gadm.org/license.html", ""),
        SourceFile("dataset:welfare", "", ds, sha[ds], "2026-12-01T00:00:00+00:00", "", "", "",
                   "dataset welfare: welfare.csv, supplied by the user")])
    (root / "matches").mkdir()
    (root / "matches" / "welfare.tsv").write_text(
        "source_key\tsource_parent\tunit_id\tunit_name\thow\tdecided\nD00\t\tD00\tDistrict 00\texact_code\t\n",
        encoding="utf-8", newline="\n")
    run_and_log(root, project_context_for(root), sp.spec())
    run_and_log(root, project_context_for(root), sp.spec(model="poisson", y={"key": "cases", "tf": "none"},
                                                          exposure="population", se="cl_" + sp.TOP_KEY, c=[]))
    s = sp.spec(statement="did not run")
    append(root, entry_of(s, {"unit": s["unit"], "error": "made-up failure"}, 3, "2026-12-01T00:00:00Z", None))
    ctx, _ = jb.ContextCache(root).get()
    jb.run_local(root, ctx, read_log(root)[0], "python")
    return root


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = make(tmp_path_factory.mktemp("export") / "p", redistributable=False)
    out = build_package(root, root.parent / "pkg", make_zip=True)
    return root, out


def files(folder):
    return sorted(f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file())


def test_readme_has_the_templates_sections(built):
    _, out = built
    text = (out / "README.md").read_text(encoding="utf-8")
    at = [text.index(s + "\n") for s in SECTIONS]
    assert at == sorted(at)
    assert "\r" not in text and "Testland (XXX)" in text
    assert "Python " in text and f"Anora {__version__}" in text


def test_a_source_that_may_not_be_redistributed_is_left_out_and_explained(built):
    root, out = built
    text = (out / "README.md").read_text(encoding="utf-8")
    raw = proj.read_sources(proj.load(root))[0]
    assert "**Not included**: the licence does not allow redistribution" in text
    assert f"download {GADM_URL} (publisher GADM) and save it as `gadm41_XXX.gpkg`" in text
    assert f"Check the file's SHA-256 is `{raw.sha256}`" in text
    assert not (out / "data" / "boundaries.gpkg").exists() and not (out / "data" / "project_crs.prj").exists()
    m = manifest(root)
    assert any(x["what"].startswith("boundary geometry") for x in m["excluded"])
    assert "data/boundaries.gpkg" not in {x["path"] for x in m["included"]}
    assert set(files(out)) == {x["path"] for x in m["included"]}
    # what the project does not record is said, not filled in
    assert "| licence | not recorded |" in text and "- dataset welfare: URL" in text


def test_nothing_under_build_sources_is_copied(built):
    root, out = built
    raw = [f for f in (root / "build" / "sources").rglob("*") if f.is_file()]
    assert len(raw) == 2
    digests = {hashlib.sha256(f.read_bytes()).digest() for f in raw}
    for f in out.rglob("*"):
        if f.is_file():
            assert f.suffix != ".gpkg", f
            assert hashlib.sha256(f.read_bytes()).digest() not in digests, f
            assert b"a GADM-like boundary file" not in f.read_bytes(), f


def test_layers_units_and_codebook_equal_the_project(built):
    root, out = built
    for layer in sorted((root / "build" / "layers").glob("*.parquet")):
        want = pd.read_parquet(layer)
        got = pd.read_csv(out / "data" / "layers" / f"{layer.stem}.csv", dtype={"unit_id": str})
        pd.testing.assert_frame_equal(got, want, check_dtype=False)
    units = gpd.read_parquet(root / "build" / "frame" / "units.parquet")
    for lv in (0, 1, 2):
        got = pd.read_csv(out / "data" / f"units_level_{lv}.csv", dtype={"unit_id": str, "name": str,
                                                                        "parent_id": str}, keep_default_na=False)
        want = units[units["level"] == lv]
        # Not redistributable: ids only, no names or areas from the boundary source.
        assert list(got.columns) == ["unit_id", "parent_id"]
        assert got["unit_id"].tolist() == want["unit_id"].tolist()
    assert pd.read_csv(out / "data" / "units_level_2.csv", dtype=str)["parent_id"].str.startswith("P").all()
    with (out / "data" / "codebook.csv").open(encoding="utf-8", newline="") as f:
        cb = {(r["dataset"], r["column"]): r for r in csv.DictReader(f)}
    assert set(cb) == {("cases", "value"), ("census", "population"), ("shrines", "n_shrines"),
                       ("welfare", "welfare"), ("welfare", "lights")}
    assert cb[("cases", "value")]["variable"] == "cases" and cb[("cases", "value")]["caveat"] == "made up"
    assert cb[("shrines", "n_shrines")]["count"] == "true" and cb[("shrines", "n_shrines")]["label"] == "Shrines (count)"
    assert cb[("welfare", "welfare")]["direction"] == "higher is better" and cb[("welfare", "lights")]["direction"] == ""
    assert cb[("census", "population")]["level"] == "" and cb[("census", "population")]["year"] == "2023"
    assert cb[("welfare", "lights")]["sha256"] == "welfare0000" and cb[("welfare", "lights")]["source_file"] == "welfare.csv"
    # Not redistributable: the verdicts without the boundary source's unit names, every other cell as it is.
    def tsv(path):
        with path.open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f, delimiter="	"))
    got, want = tsv(out / "data" / "matches" / "welfare.tsv"), tsv(root / "matches" / "welfare.tsv")
    assert any(r["unit_name"] for r in want) and not any(r["unit_name"] for r in got)
    assert [{**r, "unit_name": ""} for r in want] == got


def test_each_test_gets_three_scripts_and_the_failed_one_none(built):
    root, out = built
    code = [x for x in files(out) if x.startswith("code/")]
    t1, t2 = sp.tid(root, 1), sp.tid(root, 2)
    assert code == sorted([f"code/{lang}/{n}" for lang, ext in (("stata", "do"), ("r", "R"), ("python", "py"))
                           for n in (f"test_{t1}.{ext}", f"test_{t2}.{ext}", f"run_all.{ext}")])
    assert f"do test_{t1}.do\ndo test_{t2}.do\n" in (out / "code" / "stata" / "run_all.do").read_text(encoding="utf-8")
    excluded = {x["what"]: x["why"] for x in manifest(root)["excluded"]}
    assert "made-up failure" in excluded["code for test #3"]


def test_the_exported_python_runs_and_prints_the_logged_estimates(built, tmp_path):
    root, out = built
    ctx, _ = jb.ContextCache(root).get()
    for e in read_log(root)[:2]:
        script = out / "code" / "python" / f"test_{e['id']}.py"
        assert script.read_text(encoding="utf-8") == python_code(jb.copy_context(ctx), e)
        p = subprocess.run([sys.executable, script.name], cwd=script.parent, capture_output=True, text=True,
                           check=True, timeout=300)
        n, terms = runlocal.parse_python(p.stdout)
        assert runlocal.compare(e, {"n": n, "terms": terms})["ok"]
        got = runlocal.run_python(e, jb.copy_context(ctx), tmp_path / str(e["id"]))
        assert runlocal.compare(e, got)["ok"] and got["terms"] == terms


def test_the_log_has_the_bh_column_and_the_runs(built):
    root, out = built
    log = read_log(root)
    adj = bh(log)["adjusted"]
    with (out / "results" / "log.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert "bh_adjusted_p" in rows[0]
    xs = [r for r in rows if r["role"] == "x"]
    assert [float(r["bh_adjusted_p"]) for r in xs] == [adj[hyp_key(e, t)] for e in log[:2] for t in e["terms"]
                                                        if t["role"] == "x"]
    assert next(r for r in rows if r["id"] == "3")["error"] == "made-up failure"
    j = json.loads((out / "results" / "log.json").read_text(encoding="utf-8"))
    t1 = sp.tid(root, 1)
    assert [e["id"] for e in j["entries"]] == [t1, sp.tid(root, 2), 3] and j["m"] == 2
    assert j["entries"][0]["bh"][1] == adj[hyp_key(log[0], log[0]["terms"][1])]
    assert "| test | statement |" in (out / "results" / "log.md").read_text(encoding="utf-8")
    run = json.loads((out / "results" / "runs" / f"{t1}_python.json").read_text(encoding="utf-8"))
    assert run["ok"] is True
    assert f"| {t1} | Python |" in (out / "README.md").read_text(encoding="utf-8")


def test_the_zip_holds_the_folder(built):
    _, out = built
    with zipfile.ZipFile(out.with_name(out.name + ".zip")) as z:
        assert sorted(z.namelist()) == [f"{out.name}/{x}" for x in files(out)]
        assert z.read(f"{out.name}/README.md") == (out / "README.md").read_bytes()


def test_a_redistributable_project_includes_its_geometry(tmp_path):
    root = make(tmp_path / "p", redistributable=True)
    out = build_package(root, tmp_path / "pkg", include=("data",))
    for lv in (0, 1, 2):
        g = gpd.read_file(out / "data" / "boundaries.gpkg", layer=f"level_{lv}")
        assert g.crs.to_epsg() == 4326 and len(g) == {0: 1, 1: 3, 2: 36}[lv]
    assert "PROJCRS" in (out / "data" / "project_crs.prj").read_text(encoding="utf-8")
    assert (out / "data" / "matches" / "welfare.tsv").read_bytes() == (root / "matches" / "welfare.tsv").read_bytes()
    assert not (out / "code").exists() and not (out / "results").exists()
    assert "The raw file is not copied" in (out / "README.md").read_text(encoding="utf-8")
    assert "named by their unit_id" not in (out / "README.md").read_text(encoding="utf-8")   # OCHA: unchanged


@pytest.mark.parametrize("redistributable", [True, False])
def test_boundary_files_with_no_url_are_said_to_have_none(tmp_path, redistributable):
    """Local boundary files record no URL: the README and the left-out reason say so, as the dataset branch does,
    never "download it from not recorded", "the README gives its URL" or "raw downloads" (the audit's finding)."""
    root = make(tmp_path / "p", redistributable=redistributable)
    p = proj.load(root)
    proj.write_sources(p, [s.__class__(**{**s.__dict__, "url": ""}) if not proj.is_dataset_source(s) else s
                           for s in proj.read_sources(p)])
    out = build_package(root, tmp_path / "pkg", include=("data",))
    readme = (out / "README.md").read_text(encoding="utf-8")
    for bad in ("download it from not recorded", "download not recorded", "gives its URL", "raw downloads",
                "says how to fetch it"):
        assert bad not in readme, bad
    assert "its origin is not recorded; it was supplied by the project's user" in readme
    left = [x for x in readme.splitlines() if x.startswith("- source file gadm41_XXX")]
    assert len(left) == 1 and "its URL is not recorded" in left[0], left


def test_cli_export(built, tmp_path, capsys):
    root, _ = built
    assert cli.main(["export", "--project", str(root), str(tmp_path / "out"), "--zip"]) == 0
    assert (tmp_path / "out" / "README.md").is_file() and (tmp_path / "out.zip").is_file()
    assert "Left out:" in capsys.readouterr().out
    assert cli.main(["export", "--project", str(root), str(tmp_path / "out")]) == 2
    assert "not an empty folder" in capsys.readouterr().err


def test_server_export(built, tmp_path):
    src, _ = built
    root = tmp_path / "p"
    shutil.copytree(src, root)
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        m = c.get("/api/export/manifest").json()
        assert {"included", "excluded"} <= set(m) and "README.md" in {x["path"] for x in m["included"]}
        assert c.post("/api/export").status_code == 403
        r = c.post("/api/export", headers={"X-Anora": "1"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert (root / "build" / "exports" / body["name"] / "README.md").is_file()
        z = c.get(body["download"])
        assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
        assert f"{body['name']}/README.md" in zipfile.ZipFile(io.BytesIO(z.content)).namelist()
        assert c.get("/api/export/..%2Fanora.zip").status_code == 404
        assert c.get("/api/export/20990101T000000Z.zip").status_code == 404


_NAME = re.compile(r"(District|Province) [0-9]|Testland mainland|Neighbourland")   # unit names of the boundaries


def test_units_by_id_where_boundaries_may_not_travel(built):
    """Rauf's ruling of 26 December 2026 (decision 16): where the boundaries may not be redistributed the log names
    units by id when the test is run (the chain allows no redaction later), so results/ and paper/ carry no unit
    name; the README says how to put the names back."""
    root, out = built
    e = read_log(root)[0]
    f = e["frag"]
    ids = set(project_context_for(root).tables[sp.FINE_KEY].ids)
    assert f["lev"]["name"] in ids and f["top"]["name"] in ids
    assert [r["name"] for r in f["lopo"]] == [r["id"] for r in f["lopo"]] == ["P0", "P1", "P2"]
    assert f["drop"]["name"] == f["drop"]["id"] == "P2"
    assert not _NAME.search((root / "analyses" / "log.jsonl").read_text(encoding="utf-8"))
    for rel in files(out):
        if rel.startswith(("results/", "paper/")) and not rel.endswith((".docx", ".zip")):
            assert not _NAME.search((out / rel).read_text(encoding="utf-8")), rel
    methods = (out / "paper" / "methods.md").read_text(encoding="utf-8")
    assert "leaving out P2," in methods
    assert "The study area is the level-0 row XXX; Z01 is left out." in methods
    assert "level-0 row XXX; Z01 is left out." in (out / "paper" / "methods.tex").read_text(encoding="utf-8")
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert "named by their unit_id" in readme and "GID_" in readme


def test_names_stay_on_screen(built):
    """The Log view still names the units: the server puts the names back for the screen only."""
    root, _ = built
    with TestClient(create_app(root, web_dist=root), base_url="http://127.0.0.1:8750") as c:
        e = c.get("/api/analyses").json()["entries"][0]
    f = e["frag"]
    assert _NAME.fullmatch(f["top"]["name"][:10]) and _NAME.fullmatch(f["lev"]["name"][:10])
    assert [r["name"] for r in f["lopo"]] == ["Province 0", "Province 1", "Province 2"]
    assert f["drop"]["name"] == "Province 2" and f["drop"]["id"] == "P2"
    assert e["frag"]["top"]["fit"] == read_log(root)[0]["frag"]["top"]["fit"]


def test_a_redistributable_project_logs_names_as_before(tmp_path):
    """An OCHA (redistributable) project is unchanged: the logged entry is run_spec's result with the names, the
    same object, so the same bytes, as before the ruling; the Log view gives it back as logged."""
    root = make(tmp_path / "p", redistributable=True)
    e = read_log(root)[0]
    ctx = project_context_for(root)
    res = run_spec(ctx, e["spec"], e["spec"]["unit"], True)
    want = {**entry_of(e["spec"], res, e["id"], e["ts"], e["dataId"]), "dataIdFull": e["dataIdFull"], "by": e["by"]}
    assert _plain(want) == {k: v for k, v in e.items() if k not in ("type", "prev", "hash")}
    assert e["frag"]["drop"]["name"] == "Province 2" and _NAME.match(e["frag"]["top"]["name"])
    pkg = build_package(root, tmp_path / "pkg")
    assert ("The study area is the level-0 row Testland mainland (XXX); Neighbourland (Z01) is left out."
            in (pkg / "paper" / "methods.md").read_text(encoding="utf-8"))
    with TestClient(create_app(root, web_dist=root), base_url="http://127.0.0.1:8750") as c:
        assert c.get("/api/analyses").json()["entries"][0]["frag"] == json.loads(json.dumps(_plain(e["frag"])))


def test_runs_in_the_package_name_versions_not_paths(built, tmp_path, monkeypatch):
    """PLAN_1_0 F10: a run records the program's name and version, never where it is installed; the package writer
    strips the path from run files an older project already holds."""
    import os
    import tempfile
    root, out = built
    run = json.loads((out / "results" / "runs" / f"{sp.tid(root, 1)}_python.json").read_text(encoding="utf-8"))
    assert run["program"] == {"name": "Python", "version": jb.platform.python_version(), "edition": None}
    copy = tmp_path / "p"
    shutil.copytree(root, copy)
    home = str(jb.Path.home())
    old = {"id": 9, "lang": "stata", "program": "C:/Program Files/Stata18/StataSE-64.exe", "ok": False,
           "error": f"stata: exit code 1 in {home}{os.sep}x", "log_tail": f"{home}{os.sep}a.do\nnext {sys.prefix}/b",
           "ran": "2026-12-01T00:00:00Z"}
    (copy / jb.RUNS / "9_stata.json").write_text(json.dumps(old), encoding="utf-8")
    pkg = build_package(copy, tmp_path / "pkg", include=("results",))
    roots = [home, sys.prefix, tempfile.gettempdir()]

    def strings(v):
        if isinstance(v, dict):
            for x in v.values():
                yield from strings(x)
        elif isinstance(v, list):
            for x in v:
                yield from strings(x)
        elif isinstance(v, str):
            yield v
            yield from v.splitlines()
    files_ = sorted((pkg / "results" / "runs").glob("*.json"))
    assert len(files_) == 2
    for f in files_:
        for s in strings(json.loads(f.read_text(encoding="utf-8"))):
            assert not any(s.startswith(r) for r in roots), (f.name, s)
    got = json.loads((pkg / "results" / "runs" / "9_stata.json").read_text(encoding="utf-8"))
    assert got["program"] == {"name": "Stata", "version": "18", "edition": "SE"}
    assert got["log_tail"].startswith(f"~{os.sep}a.do") and got["error"].endswith(f"~{os.sep}x")


def test_the_readme_states_the_rerun_rule(built, tmp_path):
    """The README's run table and instruction 4 state the rerun rule (relative 1e-6 or, near zero, absolute 1e-12,
    PLAN_1_0 RERUN-FLOOR), and a run that agreed by the floor says so instead of "agrees to 1e-6"."""
    root, _ = built
    copy = tmp_path / "p"
    shutil.copytree(root, copy)
    run = {"id": 9, "lang": "python", "ok": True, "floor": ["constant b"], "ran": "2026-12-27T00:00:00Z", "seconds": 1}
    (copy / jb.RUNS / "9_python.json").write_text(json.dumps(run), encoding="utf-8")
    readme = (build_package(copy, tmp_path / "pkg", include=("results",)) / "README.md").read_text(encoding="utf-8")
    assert "agrees to 1e-6" not in readme and "comparison is to a relative 1e-6." not in readme
    assert "| agrees (relative 1e-6 or absolute 1e-12) |" in readme
    assert "| 9 | Python |" in readme and "| yes (constant b agrees within 1e-12 absolute) |" in readme
    assert "a relative 1e-6 or, for a value near zero, an absolute 1e-12." in readme


def test_the_readme_says_where_the_conley_centroids_are(built, tmp_path):
    """The Stata and R scripts' comment on Conley SEs (the viewer's, held by the goldens) names cent_lat and cent_lon,
    which their own data does not carry: the README says, beside the code, that they are in the level's unit data CSV,
    which the package does not hold, and how to get it in Anora; only when a packaged test has Conley SEs (PLAN_1_0
    CONLEYNOTE, Rauf, 27 December 2026)."""
    _, out = built
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert README_CONLEY in readme
    assert readme.index(README_CONLEY) > readme.index("## Description of programs") > 0
    assert readme.index(README_CONLEY) < readme.index("## Instructions to replicators")
    assert "at hexagons, its `lat`" not in readme   # no packaged test is at hexagons
    assert not any("cent_lat" in f.read_text(encoding="utf-8").split("\n* The viewer's Conley SEs")[0]
                   for f in (out / "code" / "stata").glob("test_*.do"))   # as the note says: not in the data block
    # A log whose one test has no Conley SEs (no cutoffs; every run today has them, so it is written by hand, as the
    # fixture writes its failed test): no sentence.
    root, _ = built
    copy = tmp_path / "p"
    shutil.copytree(root, copy)
    shutil.rmtree(copy / "analyses")
    ctx, s = project_context_for(copy), sp.spec()
    res = {**run_spec(ctx, s, s["unit"], True), "cuts": []}
    append(copy, entry_of(s, res, 1, "2026-12-27T00:00:00Z", jb.current_data_id(copy, ctx, s)))
    pkg = build_package(copy, tmp_path / "pkg", include=("code",))
    assert (pkg / "code" / "stata" / "test_1.do").is_file()
    assert "cent_lat" not in (pkg / "README.md").read_text(encoding="utf-8")


def test_the_conley_note_puts_hexagons_lat_and_lon_on_the_unit_data():
    """At hexagons the scripts' comment still names cent_lat and cent_lon (codegen.stata and codegen.r print them at
    every unit); only the unit data CSV's columns differ (more.unit_csv writes h3, lat, lon), so the hexagon clause sits
    on the unit data, as the Code view's note does, never on what the comment names (PLAN_1_0 CONLEYNOTE)."""
    from types import SimpleNamespace

    from anora.export.package import _conley_note
    hexed = {"id": 2, "unit": "hex", "cuts": [100]}
    note = _conley_note(SimpleNamespace(log=[{"id": 1, "unit": "district", "cuts": [100]}, hexed]), [1, 2])[1]
    assert note == README_CONLEY.replace("unit data CSV of the test's level,",
                                         "unit data CSV of the test's level (at hexagons, its `lat` and `lon` columns),")
    assert "`cent_lon`, which" in note
    assert _conley_note(SimpleNamespace(log=[hexed]), [1]) == []   # the hexagon test's code is not packaged
