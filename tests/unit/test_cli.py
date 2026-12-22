"""The `anora` command on a synthetic country through the local provider (no network).

The country, in hundredths of a degree from (10 E, 0 N), written as two GeoPackages:

    provinces.gpkg  P1 west column (0..1 x 0..2), P2 east column (1..2 x 0..2) and an island (3..3.5 x 0..0.5)
    districts.gpkg  D1a, D1c in P1; D2b, D2d in P2; D2f the island, in P2

Shared edges have identical vertices (one every 0.01 degree), so the coverage and area checks see
no gaps or overlaps. `--add-country-level` makes level 0 the union of the provinces.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import types
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import MultiPolygon, Polygon

from anora import cli
from anora import project as proj
from anora.fetch import FetchError
from anora.frame.model import ProviderUnavailable

LON0, LAT0 = 10.0, 0.0
REPO = Path(__file__).resolve().parents[2]


def ring(i0, j0, i1, j1):
    pts = ([(i, j0) for i in range(i0, i1)] + [(i1, j) for j in range(j0, j1)]
           + [(i, j1) for i in range(i1, i0, -1)] + [(i0, j) for j in range(j1, j0, -1)])
    return [(LON0 + i / 100, LAT0 + j / 100) for i, j in pts]


def districts(broken: bool = False):
    rows = [
        ("D1a", "West Lower", "P1", Polygon(ring(0, 0, 100, 100))),
        ("D1c", "West Upper", "P1", Polygon(ring(0, 100, 100, 200))),
        ("D2b", "East Lower", "P2", Polygon(ring(100, 0, 200, 100))),
        ("D2d", "East Upper", "P2", Polygon(ring(100, 100, 200, 200))),
        ("D2f", "Island", "P2", Polygon(ring(300, 0, 350, 50))),
    ]
    if broken:     # D2b claims the west province as its parent: it lies wholly outside P1
        rows[2] = ("D2b", "East Lower", "P1", rows[2][3])
    return rows


def provinces():
    return [
        ("P1", "Westprovinz", Polygon(ring(0, 0, 100, 200))),
        ("P2", "Østprovins", MultiPolygon([Polygon(ring(100, 0, 200, 200)), Polygon(ring(300, 0, 350, 50))])),
    ]


def write_country(folder: Path, broken: bool = False) -> tuple[Path, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / "provinces.gpkg"
    d = folder / "districts.gpkg"
    pv = provinces()
    gpd.GeoDataFrame({"code": [r[0] for r in pv], "label": [r[1] for r in pv]},
                     geometry=[r[2] for r in pv], crs=4326).to_file(p, driver="GPKG")
    ds = districts(broken)
    gpd.GeoDataFrame({"code": [r[0] for r in ds], "label": [r[1] for r in ds], "prov": [r[2] for r in ds]},
                     geometry=[r[3] for r in ds], crs=4326).to_file(d, driver="GPKG")
    return p, d


def new_args(folder: Path, p: Path, d: Path, *extra: str) -> list[str]:
    return ["new", str(folder), "--country", "XXX", "--provider", "local",
            "--level", f"{p}:code:label", "--level", f"{d}:code:label:prov",
            "--add-country-level", "--country-name", "Testland", "--level-names", "province,district",
            "--h3", "5", *extra]


def run(capsys, *argv) -> tuple[int, str, str]:
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


@pytest.fixture
def made(tmp_path, capsys):
    p, d = write_country(tmp_path / "data")
    folder = tmp_path / "proj"
    code, out, err = run(capsys, *new_args(folder, p, d))
    assert code == 0, out + err
    return folder, out


# --------------------------------------------------------------------------- the whole flow

def test_new_creates_the_project(made):
    folder, out = made
    assert "Chosen: local files." in out
    assert "--provider local was given" in out
    assert "local files (--provider local): available" in out
    # Real plurals, km², "hexagon" for an H3 cell.
    assert "(s)" not in out and "km2" not in out and " cells" not in out
    assert "area km²" in out and "hexagons over " in out and " km²), parent resolution 4" in out
    assert "sources.tsv: 2 files;" in out
    for rel in ("anora.toml", "sources.tsv", ".gitignore"):
        assert (folder / rel).is_file(), rel
    for rel in ("build/sources", "build/frame", "checks"):
        assert (folder / rel).is_dir(), rel
    assert (folder / ".gitignore").read_bytes() == b"build/\n"
    p = proj.load(folder)
    assert (p.country, p.country_name, p.provider, p.h3_res, p.h3_parent_res) == ("XXX", "Testland", "local", 5, 4)
    assert p.level_names == {0: "country", 1: "province", 2: "district"}
    assert p.level_names_plural[2] == "districts"
    assert p.crs == "+proj=laea +lat_0=1 +lon_0=11 +datum=WGS84 +units=m +no_defs"
    assert p.local["add_country_level"] is True
    assert [r["parent_column"] for r in p.local["levels"] if "parent_column" in r] == ["prov"]
    srcs = proj.read_sources(p)
    assert sorted(s.key for s in srcs) == ["local_l1_provinces.gpkg", "local_l2_districts.gpkg"]


def test_flow_build_check_status_rebuild(made, capsys):
    folder, _ = made
    code, out, err = run(capsys, "frame", "build", "--project", str(folder))
    assert code == 0, out + err
    assert "All 7 checks passed" in out
    for name in ("units.parquet", "grid.parquet", "crosswalk.parquet", "neighbours.parquet", "frame.json"):
        assert (folder / "build" / "frame" / name).is_file(), name
    rows = (folder / "checks" / "frame.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0] == "check,measured,reference,result,detail"
    assert [r.split(",")[0] for r in rows[1:]] == ["parents", "coverage", "ids_and_geometry", "grid_mapping",
                                                   "neighbours", "area_sums", "distortion"]
    assert "1 island: Island (district, 'D2f')" in "\n".join(rows)        # the island is listed, not dropped
    assert rows[-1].endswith(",pass,projection: +proj=laea +lat_0=1 +lon_0=11 +datum=WGS84 +units=m +no_defs")
    # The map's display geometry is written at build time, one file per level.
    display = folder / "build" / "frame" / "display"
    assert sorted(f.name for f in display.iterdir()) == ["level_0.geojson", "level_1.geojson", "level_2.geojson"]
    assert "display/level_2.geojson:" in out and "small parts not drawn" in out

    code, out, err = run(capsys, "frame", "check", "--project", str(folder))
    assert code == 0, out + err
    assert "All 7 checks passed" in out

    code, out, err = run(capsys, "status", "--project", str(folder))
    assert code == 0, out + err
    assert "Testland (XXX); boundaries local files" in out
    assert "present, SHA-256 matches" in out
    assert re.search(r"hexagons [\d,]+ at H3 resolution 5; [\d,]+ assigned to the nearest unit; neighbour rows",
                     out)
    assert " cells " not in out and "(s)" not in out
    assert "units by level: 0 country 1; 1 province 2; 2 district 5" in out
    assert "grid_mapping" in out
    assert "display/: level_0.geojson" in out

    code, out, err = run(capsys, "rebuild", "--project", str(folder))
    assert code == 0, out + err
    assert "SHA-256 equal to sources.tsv" in out


def test_every_written_text_file_has_lf_endings(made, capsys):
    folder, _ = made
    assert run(capsys, "frame", "build", "--project", str(folder))[0] == 0
    for rel in ("anora.toml", "sources.tsv", ".gitignore", "checks/frame.csv", "build/frame/frame.json"):
        data = (folder / rel).read_bytes()
        assert b"\r" not in data, rel
        assert data.endswith(b"\n"), rel
        data.decode("utf-8")
    for f in (folder / "build" / "frame" / "display").glob("*.geojson"):
        data = f.read_bytes()                     # compact JSON, byte for byte what the server sends
        assert b"\r" not in data and b"\n" not in data, f.name
        data.decode("utf-8")


def test_project_found_from_a_subfolder(made, capsys, monkeypatch):
    folder, _ = made
    monkeypatch.chdir(folder / "checks")
    code, out, _ = run(capsys, "status")
    assert code == 0
    assert str(folder.resolve()) in out or str(folder) in out


def test_build_fetches_nothing_for_local_and_refuses_a_changed_source(made, capsys, tmp_path):
    folder, _ = made
    d = tmp_path / "data" / "districts.gpkg"
    gdf = gpd.read_file(d)
    gdf.loc[0, "label"] = "Renamed"
    gdf.to_file(d, driver="GPKG")
    code, out, err = run(capsys, "rebuild", "--project", str(folder))
    assert code == 2
    assert "a source file differs from sources.tsv" in err and "local_l2_districts.gpkg" in err
    assert "Traceback" not in out + err
    code, out, _ = run(capsys, "status", "--project", str(folder))
    assert code == 0 and "SHA-256 DIFFERS" in out


def test_missing_local_source_is_exit_2(made, capsys, tmp_path):
    folder, _ = made
    (tmp_path / "data" / "provinces.gpkg").unlink()
    code, _, err = run(capsys, "frame", "build", "--project", str(folder))
    assert code == 2 and "missing" in err


# --------------------------------------------------------------------------- a broken input

def test_broken_input_exits_1_names_the_check_and_still_writes_the_frame(tmp_path, capsys):
    p, d = write_country(tmp_path / "data", broken=True)
    folder = tmp_path / "proj"
    assert run(capsys, *new_args(folder, p, d))[0] == 0
    code, out, err = run(capsys, "frame", "build", "--project", str(folder))
    assert code == 1, out + err
    assert "FAIL: parents." in out
    assert "East Lower (district, 'D2b') 100.00% outside Westprovinz (province, 'P1')" in (folder / "checks" / "frame.csv").read_text(encoding="utf-8")
    assert "so it can be inspected" in out
    assert (folder / "build" / "frame" / "frame.json").is_file()
    csv_text = (folder / "checks" / "frame.csv").read_text(encoding="utf-8")
    assert "parents," in csv_text and ",FAIL" in csv_text
    code, out, _ = run(capsys, "frame", "check", "--project", str(folder))
    assert code == 1 and "FAIL: parents." in out


# --------------------------------------------------------------------------- errors: exit 2, no traceback

def test_not_a_project(tmp_path, capsys):
    for argv in (["frame", "build"], ["frame", "check"], ["status"], ["rebuild"], ["open"]):
        code, out, err = run(capsys, *argv, "--project", str(tmp_path))
        assert code == 2, argv
        assert "is not an Anora project" in err
        assert "Traceback" not in out + err


def test_frame_check_before_build(made, capsys):
    folder, _ = made
    code, _, err = run(capsys, "frame", "check", "--project", str(folder))
    assert code == 2 and "no frame has been built" in err


def test_new_refuses_an_existing_project(made, capsys, tmp_path):
    folder, _ = made
    p, d = tmp_path / "data" / "provinces.gpkg", tmp_path / "data" / "districts.gpkg"
    code, _, err = run(capsys, *new_args(folder, p, d))
    assert code == 2 and "already holds a project" in err


@pytest.mark.parametrize("argv, message", [
    (["new", "x", "--country", "INDIA"], "not an ISO 3166-1 alpha-3 code"),
    (["new", "x", "--country", "IND", "--provider", "local"], "needs at least one --level"),
    (["new", "x", "--country", "IND", "--provider", "local", "--level", "a.gpkg:id"], "expected path:id_column"),
    (["new", "x", "--country", "IND", "--h3", "16"], "between 1 and 15"),
    (["new", "x", "--country", "IND", "--level", "a:b:c"], "only for --provider local"),
])
def test_bad_arguments(tmp_path, capsys, monkeypatch, argv, message):
    monkeypatch.chdir(tmp_path)
    code, _, err = run(capsys, *argv)
    assert code == 2
    assert message in err
    assert not (tmp_path / "x" / "anora.toml").exists()


def test_argparse_errors_and_help_return_codes(capsys):
    assert cli.main(["frobnicate"]) == 2
    assert cli.main(["--help"]) == 0
    assert cli.main([]) == 2
    capsys.readouterr()


@pytest.mark.parametrize("exc, kind", [
    (ProviderUnavailable("OCHA has no COD-AB for XYZ"), "provider unavailable"),
    (FetchError("Could not reach data.humdata.org after 3 attempts", host="data.humdata.org"), "download failed"),
])
def test_provider_errors_are_one_line_exit_2(tmp_path, capsys, monkeypatch, exc, kind):
    from anora.frame import providers

    def boom(*a, **k):
        raise exc

    monkeypatch.setattr(cli, "_list_providers", lambda *a, **k: None)
    monkeypatch.setattr(providers, "choose_provider", boom)
    code, out, err = run(capsys, "new", str(tmp_path / "p"), "--country", "XYZ")
    assert code == 2
    assert err.strip() == f"anora: {kind}: {exc}"
    assert "Traceback" not in out + err
    assert not (tmp_path / "p" / "anora.toml").exists()


def test_invalid_boundaries_are_exit_2(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    gpd.GeoDataFrame({"code": ["A", "A"], "label": ["One", "Two"]},
                     geometry=[Polygon(ring(0, 0, 10, 10)), Polygon(ring(10, 0, 20, 10))], crs=4326
                     ).to_file(data / "dup.gpkg", driver="GPKG")
    code, out, err = run(capsys, "new", str(tmp_path / "p"), "--country", "XXX", "--provider", "local",
                         "--level", f"{data / 'dup.gpkg'}:code:label", "--add-country-level")
    assert code == 2
    assert err.startswith("anora: invalid boundaries:") and "not unique" in err
    assert "Traceback" not in out + err


# --------------------------------------------------------------------------- open

def test_open_without_the_server_module(made, capsys, monkeypatch):
    folder, _ = made
    assert run(capsys, "frame", "build", "--project", str(folder))[0] == 0
    monkeypatch.setitem(sys.modules, "anora.server.app", None)       # import raises ModuleNotFoundError
    code, out, _ = run(capsys, "open", "--project", str(folder))
    assert code == 2
    assert "not installed in this build" in out


def test_open_calls_serve_on_the_project(made, capsys, monkeypatch):
    folder, _ = made
    assert run(capsys, "frame", "build", "--project", str(folder))[0] == 0
    calls = []
    fake = types.ModuleType("anora.server.app")
    fake.serve = lambda frame_dir, **kw: calls.append((Path(frame_dir), kw))
    monkeypatch.setitem(sys.modules, "anora.server.app", fake)
    code, _, _ = run(capsys, "open", "--project", str(folder), "--no-browser", "--port", "8765")
    assert code == 0
    assert calls == [(folder, {"open_browser": False, "port": 8765})]      # the project, not build/frame


def test_status_reads_a_checks_file_without_the_detail_column(made, capsys):
    folder, _ = made
    (folder / "checks" / "frame.csv").write_text(
        "check,measured,reference,result\nparents,0 unit(s) without exactly one parent,ref,pass\n",
        encoding="utf-8", newline="")
    code, out, _ = run(capsys, "status", "--project", str(folder))
    assert code == 0 and "0 unit(s) without exactly one parent" in out


# --------------------------------------------------------------------------- pieces

def test_level_spec_parsing():
    lv = cli.parse_level_spec("data/d.gpkg:code:name:prov")
    assert (lv.path, lv.id_column, lv.name_column, lv.parent_column) == (Path("data/d.gpkg"), "code", "name",
                                                                         "prov")
    lv = cli.parse_level_spec(r"C:\data\p.gpkg:code:name")
    assert (str(lv.path), lv.parent_column) == (str(Path(r"C:\data\p.gpkg")), None)
    lv = cli.parse_level_spec("d.shp:c:n:<containment>")
    assert lv.parent_column == "<containment>"
    for bad in ("d.gpkg", "d.gpkg:code", "d.gpkg:a:b:c:d", "d.gpkg::name"):
        with pytest.raises(cli.UsageError):
            cli.parse_level_spec(bad)


def test_checks_table_has_no_colour_when_not_a_terminal(capsys):
    rows = [{"check": "parents", "measured": "x " * 100, "reference": "", "result": "FAIL"}]
    text = cli.checks_table(rows)
    assert "\033[" not in text
    assert text.splitlines()[1].startswith("  parents  FAIL")


def test_runs_as_a_module(made):
    folder, _ = made
    env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
    r = subprocess.run([sys.executable, "-m", "anora.cli", "status", "--project", str(folder)],
                       capture_output=True, text=True, encoding="utf-8", env=env, timeout=120,
                       check=False)
    assert r.returncode == 0, r.stderr
    assert "Testland (XXX)" in r.stdout
    r = subprocess.run([sys.executable, "-m", "anora.cli", "frame", "check", "--project", str(folder)],
                       capture_output=True, text=True, encoding="utf-8", env=env, timeout=120,
                       check=False)
    assert r.returncode == 2 and "no frame has been built" in r.stderr


def test_provider_labels_are_the_maps():
    from anora.frame.providers import PROVIDER_LABELS, PROVIDER_NAMES
    assert set(PROVIDER_LABELS) == set(PROVIDER_NAMES)
    assert cli._named("gadm", "4.1") == "GADM 4.1"
    assert cli._named("ocha", "2026-08-14") == "OCHA COD-AB 2026-08-14"
    assert cli._named("local", "") == "local files"
    assert cli._named("other", "1") == "other 1"


def test_output_to_a_console_that_cannot_write_km2(made, capsys):
    """A console whose encoding has no "²" or "°" (PYTHONIOENCODING=ascii stands in for a Windows
    code page): the CLI escapes the character and carries on, it does not raise UnicodeEncodeError."""
    folder, _ = made
    assert run(capsys, "frame", "build", "--project", str(folder))[0] == 0
    env = {**os.environ, "PYTHONPATH": str(REPO / "src"), "PYTHONIOENCODING": "ascii", "NO_COLOR": "1"}
    r = subprocess.run([sys.executable, "-m", "anora.cli", "status", "--project", str(folder)],
                       capture_output=True, env=env, timeout=120, check=False)
    assert r.returncode == 0, r.stderr.decode("ascii", "replace")
    out = r.stdout.decode("ascii")                               # nothing but ASCII was written
    assert "km\\xb2" in out and "\\xb0 N" in out and "Traceback" not in out
    assert "Traceback" not in r.stderr.decode("ascii", "replace")


# --------------------------------------------------------------------------- the study area

def level0_args(folder: Path, p: Path, d: Path, *extra: str) -> list[str]:
    """Provinces as level 0 (two rows, P1 and P2), districts as level 1."""
    return ["new", str(folder), "--country", "XXX", "--provider", "local",
            "--level", f"{p}:code:label", "--level", f"{d}:code:label:prov", "--h3", "5", *extra]


def test_new_lists_level0_rows_and_builds_the_chosen_subset(tmp_path, capsys):
    import json
    p, d = write_country(tmp_path / "data")
    folder = tmp_path / "proj"
    code, out, err = run(capsys, *level0_args(folder, p, d, "--level0", "P1"))
    assert code == 0, out + err
    assert "Level-0 rows in the boundary file (2)" in out
    assert "P1" in out and "Westprovinz" in out and "Østprovins" in out
    assert "P1 included; P2 excluded" in out
    assert "without a stated reason" in out
    code, out, err = run(capsys, "frame", "build", "--project", str(folder))
    assert code == 0, out + err
    from anora.frame.io import read_frame
    f = read_frame(folder / "build" / "frame")
    assert set(f.units["unit_id"]) == {"P1", "D1a", "D1c"}
    assert set(f.crosswalk["unit_id_l1"]) == {"D1a", "D1c"}
    sa = json.loads((folder / "build" / "frame" / "study_area.json").read_text(encoding="utf-8"))
    assert sa["level0_excluded"] == [{"id": "P2", "name": "Østprovins"}]
    code, out, _ = run(capsys, "status", "--project", str(folder))
    assert code == 0
    assert "included: P1 (Westprovinz); excluded: P2 (Østprovins)" in out
    assert "study area note: (none stated)" in out


def test_new_with_a_note_and_all_rows_by_default(tmp_path, capsys):
    p, d = write_country(tmp_path / "data")
    code, out, _ = run(capsys, *level0_args(tmp_path / "a", p, d, "--level0", "P2",
                                            "--study-area-note", "east only, for a test"))
    assert code == 0
    assert "without a stated reason" not in out and "Note recorded: east only, for a test" in out
    assert proj.load(tmp_path / "a").study_area_note == "east only, for a test"
    code, out, _ = run(capsys, *level0_args(tmp_path / "b", p, d))
    assert code == 0 and "all 2 level-0 rows included" in out
    assert proj.load(tmp_path / "b").level0_excluded == []


def test_new_with_an_unknown_level0_id(tmp_path, capsys):
    p, d = write_country(tmp_path / "data")
    code, _, err = run(capsys, *level0_args(tmp_path / "a", p, d, "--level0", "P9"))
    assert code == 2
    assert "level-0 id P9 is not in the boundary file; its level-0 rows are P1, P2" in err
    assert not (tmp_path / "a" / "anora.toml").exists()


@pytest.mark.parametrize("text,want", [("CC0", True), ("CC0 1.0", True), ("CC BY 4.0", True), ("cc-by-sa-4.0", True),
                                       ("ODbL", True), ("CC BY-NC 4.0", False), ("proprietary", False), ("", False)])
def test_open_licences_are_redistributable(text, want):
    assert cli._open_licence(text) is want
