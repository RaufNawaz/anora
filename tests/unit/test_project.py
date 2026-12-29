"""The project folder: the TOML writer, anora.toml and sources.tsv round trips, LF endings,
creating a project, the download cache, and the hash pinning of sources (no network)."""
from __future__ import annotations

import math
import tomllib
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import box

from anora import fetch
from anora import project as proj
from anora.frame.model import BoundaryLevel, BoundarySet, SourceFile

TRICKY = 'Azad Jammu & Kashmīr — "AJK" \\ C:\\path\ttab\nnewline\rcr \x01\x7f ضلع 県'


def bset(sources=(), notes=("a note with \"quotes\" and ā",)) -> BoundarySet:
    l0 = gpd.GeoDataFrame({"unit_id": ["XX"], "name": ["Testland"], "name_alt": [None], "parent_id": [None]},
                          geometry=[box(10, 0, 12, 1)], crs=4326)
    l1 = gpd.GeoDataFrame({"unit_id": ["XX1", "XX2"], "name": ["Wést", "Ēast"], "name_alt": [None, None],
                           "parent_id": ["XX", "XX"]},
                          geometry=[box(10, 0, 11, 1), box(11, 0, 12, 1)], crs=4326)
    return BoundarySet(country="XXX", country_name="Tëstland", provider="gadm", version="4.1",
                       licence='Non-commercial "only"', redistributable=False,
                       levels=[BoundaryLevel(0, "country", "countries", l0),
                               BoundaryLevel(1, "union territory", "union territories", l1)],
                       sources=list(sources), notes=list(notes))


# --------------------------------------------------------------------------- the TOML writer

def test_toml_round_trip_with_tricky_strings():
    data = {
        "top": "scalar before tables",
        "a": {
            "s": TRICKY, "n": 7, "neg": -3, "f": 0.1, "big": 1e300, "t": True, "no": False,
            "list": ["x", TRICKY, 'q"q'], "ints": [1, 2, 3], "empty": [],
            "long": [f"a long string number {i} to force the multi-line form of an array" for i in range(3)],
            "odd key with spaces": 1, "ključ": "non-ASCII key", "dotted.key": "kept as one key",
        },
        "b": {"inner": {"deep": TRICKY}, "rows": [{"path": "x/y.gpkg", "id": "c"}, {"path": TRICKY}]},
        "skipped": None,
    }
    text = proj.toml_dumps(data)
    back = tomllib.loads(text)
    data.pop("skipped")
    assert back == data
    assert text.endswith("\n") and "\r\n" not in text.replace("\\r", "")


def test_toml_special_floats():
    back = tomllib.loads(proj.toml_dumps({"x": {"inf": math.inf, "ninf": -math.inf, "nan": math.nan}}))
    assert back["x"]["inf"] == math.inf and back["x"]["ninf"] == -math.inf and math.isnan(back["x"]["nan"])


def test_toml_refuses_what_it_cannot_write():
    with pytest.raises(TypeError):
        proj.toml_dumps({"a": {"b": object()}})
    with pytest.raises(TypeError):
        proj.toml_dumps({"a": {"b": [1, {"c": 2}]}})


# --------------------------------------------------------------------------- anora.toml

def test_project_save_load_round_trip(tmp_path):
    p = proj.Project(folder=tmp_path, country="PAK", country_name=TRICKY, provider="ocha",
                     provider_version="2026-08-14", licence=TRICKY, redistributable=True,
                     crs="+proj=laea +lat_0=30 +lon_0=69 +datum=WGS84 +units=m +no_defs", h3_res=6,
                     h3_parent_res=5, cell_cap=60000, level_names={0: "country", 1: "province or territory"},
                     level_names_plural={0: "countries", 1: "provinces or territories"},
                     notes=[TRICKY, "two"], created="2026-11-26T00:00:00+00:00",
                     local={"add_country_level": True, "levels": [{"path": "a/b.gpkg", "id_column": "c"}]})
    path = p.save()
    raw = path.read_bytes()
    assert b"\r\n" not in raw and raw.endswith(b"\n")
    assert "Kashmīr".encode() in raw                  # UTF-8 as itself, not escaped
    q = proj.load(tmp_path)
    assert q == p


def test_load_errors(tmp_path):
    with pytest.raises(proj.ProjectError, match="not an Anora project"):
        proj.load(tmp_path)
    (tmp_path / "anora.toml").write_text("this is = = not toml", encoding="utf-8")
    with pytest.raises(proj.ProjectError, match="not valid TOML"):
        proj.load(tmp_path)
    (tmp_path / "anora.toml").write_text("[project]\nformat_version = 1\n", encoding="utf-8")
    with pytest.raises(proj.ProjectError, match="no 'boundaries'"):
        proj.load(tmp_path)


def test_find_walks_up(tmp_path):
    proj.create(tmp_path / "p", bset())
    deep = tmp_path / "p" / "checks"
    assert proj.find(deep).folder.resolve() == (tmp_path / "p").resolve()
    with pytest.raises(proj.ProjectError):
        proj.find(tmp_path)


# --------------------------------------------------------------------------- sources.tsv

def test_sources_round_trip_relative_and_absolute_paths(tmp_path):
    folder = tmp_path / "p"
    inside = folder / "build" / "sources" / "gadm" / "x.gpkg"
    outside = tmp_path / "elsewhere" / "y.shp"
    srcs = [
        SourceFile(key="gadm41_XXX", url="https://example.org/x.gpkg", path=inside, sha256="a" * 64,
                   fetched="2026-11-26T01:02:03+00:00", publisher="GADM", licence=TRICKY,
                   licence_url="https://gadm.org/license.html", note='tab\there "quoted"\nnext line'),
        SourceFile(key="local_l1_y.shp", url="", path=outside, sha256="b" * 64, fetched="2026-11-26",
                   publisher="Ünïcode Office", licence=""),
    ]
    p = proj.create(folder, bset(srcs))
    raw = p.sources_path.read_bytes()
    assert raw.split(b"\n")[0] == b"\t".join(c.encode() for c in proj.SOURCE_COLUMNS)
    assert b"\r\n" not in raw
    assert b"\tbuild/sources/gadm/x.gpkg\t" in raw               # relative, with "/"
    assert str(outside.resolve()).encode() in raw                # outside the project: absolute
    back = proj.read_sources(p)
    assert [s.path.resolve() for s in back] == [inside.resolve(), outside.resolve()]
    for a, b in zip(back, srcs, strict=True):
        assert (a.key, a.url, a.sha256, a.fetched, a.publisher, a.licence, a.licence_url, a.note) == \
               (b.key, b.url, b.sha256, b.fetched, b.publisher, b.licence, b.licence_url, b.note)


def test_read_sources_rejects_a_bad_header(tmp_path):
    p = proj.create(tmp_path / "p", bset())
    p.sources_path.write_text("key\turl\n", encoding="utf-8")
    with pytest.raises(proj.ProjectError, match="header"):
        proj.read_sources(p)


# --------------------------------------------------------------------------- create

def test_create_writes_the_layout(tmp_path):
    p = proj.create(tmp_path / "p", bset(), cap=100)
    f = tmp_path / "p"
    assert (f / ".gitignore").read_bytes() == b"build/\n.*.anora-tmp\n"
    assert (f / ".gitattributes").read_bytes() == b"* text=auto eol=lf\nanalyses/log.jsonl merge=anora-log\n"
    for d in ("build/sources", "build/frame", "checks"):
        assert (f / d).is_dir()
    assert p.crs == "+proj=laea +lat_0=1 +lon_0=11 +datum=WGS84 +units=m +no_defs"
    # 2 x 1 degree at the equator is about 24,600 km2: resolution 4 (1,770 km2 a cell) gives about 14
    # cells and resolution 5 about 97, both under 100; resolution 6 (about 680) is over.
    assert (p.h3_res, p.h3_parent_res, p.cell_cap) == (5, 4, 100)
    assert p.level_names_plural == {0: "countries", 1: "union territories"}
    assert p.notes == ['a note with "quotes" and ā']
    data = tomllib.loads((f / "anora.toml").read_text(encoding="utf-8"))
    assert data["boundaries"]["redistributable"] is False
    with pytest.raises(proj.ProjectError, match="already holds a project"):
        proj.create(f, bset())


def test_create_with_explicit_resolution_and_bad_resolution(tmp_path):
    assert proj.create(tmp_path / "a", bset(), h3_res=3).h3_res == 3
    with pytest.raises(proj.ProjectError):
        proj.create(tmp_path / "b", bset(), h3_res=0)


def test_local_paths_inside_the_project_become_relative(tmp_path):
    from anora.frame.providers.local import LocalLevel
    inside = tmp_path / "p" / "data" / "a.gpkg"
    outside = tmp_path / "b.gpkg"
    local = proj.local_levels_to_toml([LocalLevel(inside, "id", "nm"), LocalLevel(outside, "id", "nm", parent_column="p")],
                                      add_country_level=False, country_name="", licence="", publisher="")
    p = proj.create(tmp_path / "p", bset(), local=local)
    rows = proj.load(p.folder).local["levels"]
    assert rows[0]["path"] == "data/a.gpkg"
    assert rows[1]["path"] == str(outside.resolve())
    assert "layer" not in rows[0] and rows[1]["parent_column"] == "p"


# --------------------------------------------------------------------------- the download cache

class FakeProvider:
    """Writes one file (with its sidecar) into the cache_dir it is given, as a provider does."""

    name = "gadm"

    def __init__(self, content=b"boundaries v1"):
        self.content = content
        self.calls = []

    def fetch(self, country, cache_dir):
        self.calls.append(Path(cache_dir))
        dest = Path(cache_dir) / "gadm" / f"gadm41_{country}.gpkg"
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.is_file():
            dest.write_bytes(self.content)
        dl = fetch.download("https://example.org/x", dest)          # reuses the file placed there
        return bset([dl.source_file(key=f"gadm41_{country}", publisher="GADM", licence="x")])


def test_cache_files_are_copied_into_the_project(tmp_path):
    cache, sources = tmp_path / "cache", tmp_path / "p" / "build" / "sources"
    bs = proj.fetch_boundaries("gadm", "XXX", sources, provider=FakeProvider(), cache_dir=cache)
    copied = sources / "gadm" / "gadm41_XXX.gpkg"
    assert bs.sources[0].path == copied
    assert copied.read_bytes() == b"boundaries v1"
    assert fetch.read_sidecar(copied) == fetch.sha256_file(copied)
    assert (cache / "gadm" / "gadm41_XXX.gpkg").is_file()
    # a different file already in the project is never overwritten
    copied.write_bytes(b"something else")
    (sources / "gadm" / "gadm41_XXX.gpkg.sha256").unlink()
    with pytest.raises(proj.ProjectError, match="Neither was changed"):
        proj.fetch_boundaries("gadm", "XXX", sources, provider=FakeProvider(), cache_dir=cache)
    assert copied.read_bytes() == b"something else"


def test_obtain_boundaries_pins_the_recorded_hashes(tmp_path, monkeypatch):
    folder = tmp_path / "p"
    fp = FakeProvider()
    bs = proj.fetch_boundaries("gadm", "XXX", folder / "build" / "sources", provider=fp)
    p = proj.create(folder, bs)
    from anora.frame import providers
    monkeypatch.setattr(providers, "get_provider", lambda name, **kw: fp)
    monkeypatch.delenv(proj.CACHE_ENV, raising=False)

    out = proj.obtain_boundaries(p, log=lambda m: None)            # present and equal: read as is
    assert [s.sha256 for s in out.sources] == [s.sha256 for s in proj.read_sources(p)]

    # missing: fetched again; the same bytes pass
    src = folder / "build" / "sources" / "gadm" / "gadm41_XXX.gpkg"
    src.unlink()
    fetch.sidecar_path(src).unlink()
    msgs = []
    proj.obtain_boundaries(p, log=msgs.append)
    assert any("missing" in m for m in msgs)

    # missing, and the source now serves different bytes: refused, not used
    src.unlink()
    fetch.sidecar_path(src).unlink()
    fp.content = b"boundaries v2"
    with pytest.raises(proj.ProjectError, match="changed since the project was created"):
        proj.obtain_boundaries(p, log=lambda m: None)

    # present but changed on disk: refused before anything is read
    src.write_bytes(b"tampered")
    with pytest.raises(proj.ProjectError, match="a source file differs from sources.tsv"):
        proj.obtain_boundaries(p, log=lambda m: None)


def test_level_names_from_the_toml_are_applied(tmp_path, monkeypatch):
    folder = tmp_path / "p"
    fp = FakeProvider()
    p = proj.create(folder, proj.fetch_boundaries("gadm", "XXX", folder / "build" / "sources", provider=fp))
    p.level_names[1], p.level_names_plural[1] = "région", "régions"
    p.save()
    from anora.frame import providers
    monkeypatch.setattr(providers, "get_provider", lambda name, **kw: fp)
    bs = proj.obtain_boundaries(proj.load(folder), log=lambda m: None)
    assert (bs.levels[1].name, bs.levels[1].name_plural) == ("région", "régions")


# --------------------------------------------------------------------------- the study area

def two_rows() -> BoundarySet:
    """Two level-0 rows, like GADM's "IND" and "Z01": AAA (two provinces, four districts) and Z01
    (one province, two districts), side by side."""
    def gdf(rows):
        return gpd.GeoDataFrame({"unit_id": [r[0] for r in rows], "name": [r[1] for r in rows],
                                 "name_alt": [None] * len(rows), "parent_id": [r[2] for r in rows]},
                                geometry=[r[3] for r in rows], crs=4326)
    l0 = gdf([("AAA", "Country", None, box(10, 0, 12, 1)), ("Z01", "Country", None, box(12, 0, 13, 1))])
    l1 = gdf([("A.1", "West", "AAA", box(10, 0, 11, 1)), ("A.2", "East", "AAA", box(11, 0, 12, 1)),
              ("Z.1", "Beyond", "Z01", box(12, 0, 13, 1))])
    l2 = gdf([("A.1.1", "a", "A.1", box(10, 0, 11, 0.5)), ("A.1.2", "b", "A.1", box(10, 0.5, 11, 1)),
              ("A.2.1", "c", "A.2", box(11, 0, 12, 0.5)), ("A.2.2", "d", "A.2", box(11, 0.5, 12, 1)),
              ("Z.1.1", "e", "Z.1", box(12, 0, 13, 0.5)), ("Z.1.2", "f", "Z.1", box(12, 0.5, 13, 1))])
    return BoundarySet(country="AAA", country_name="Country", provider="gadm", version="4.1", licence="",
                       redistributable=False,
                       levels=[BoundaryLevel(0, "country", "countries", l0),
                               BoundaryLevel(1, "province", "provinces", l1),
                               BoundaryLevel(2, "district", "districts", l2)])


def test_level0_rows_lists_every_row():
    rows = proj.level0_rows(two_rows())
    assert [(r["id"], r["name"], r["n_level1"]) for r in rows] == [("AAA", "Country", 2), ("Z01", "Country", 1)]
    assert rows[0]["area_km2"] == pytest.approx(2 * rows[1]["area_km2"], rel=1e-3)


def test_filter_study_area_drops_excluded_rows_and_all_descendants():
    from anora.frame.build import build_frame
    from anora.frame.checks import any_failed, run_checks
    full = two_rows()
    assert proj.filter_study_area(full, ["AAA", "Z01"]) is full          # all included: unchanged
    sub = proj.filter_study_area(full, ["AAA"])
    assert [len(lv.units) for lv in sub.levels] == [1, 2, 4]
    assert [len(lv.units) for lv in full.levels] == [2, 3, 6]             # the input is not changed
    assert "Z01 excluded" in sub.notes[-1]

    f = build_frame(sub, h3_res=5)
    gone = {"Z01", "Z.1", "Z.1.1", "Z.1.2"}
    assert not gone & set(f.units["unit_id"])
    cw_ids = set(f.crosswalk.filter(like="unit_id_l").stack())
    assert not gone & cw_ids
    assert not gone & (set(f.neighbours["unit_id"]) | set(f.neighbours["neighbour_id"]))
    # no grid cell has its centre in the excluded row
    import h3
    centres = [h3.cell_to_latlng(c) for c in f.grid["h3_id"]]
    assert all(lng < 12.0 + 1e-9 for _, lng in centres)
    assert not any_failed(run_checks(f))
    whole = build_frame(full, h3_res=5)
    assert len(f.grid) < len(whole.grid)


def test_filter_study_area_errors():
    with pytest.raises(proj.ProjectError, match="level-0 id Z99 is not in the boundary file; its level-0 rows are AAA, Z01"):
        proj.filter_study_area(two_rows(), ["AAA", "Z99"])
    with pytest.raises(proj.ProjectError, match="includes no level-0 row"):
        proj.filter_study_area(two_rows(), [])


def test_create_records_the_study_area(tmp_path):
    p = proj.create(tmp_path / "all", two_rows())
    assert (p.level0_included, p.level0_excluded) == (["AAA", "Z01"], [])
    p = proj.create(tmp_path / "sub", two_rows(), level0=["AAA"], study_area_note='the "AAA" row only')
    q = proj.load(tmp_path / "sub")
    assert (q.level0_included, q.level0_excluded, q.study_area_note) == (["AAA"], ["Z01"], 'the "AAA" row only')
    assert q.level0_names == {"AAA": "Country", "Z01": "Country"}
    # centred on the included row alone: AAA's centroid is 11.0 E, Z01's 12.5 E
    assert q.crs == "+proj=laea +lat_0=1 +lon_0=11 +datum=WGS84 +units=m +no_defs"
    assert "+lon_0=11 " not in proj.create(tmp_path / "z", two_rows(), level0=["Z01"]).crs
    data = tomllib.loads((tmp_path / "sub" / "anora.toml").read_text(encoding="utf-8"))
    assert data["study_area"]["level0_excluded"] == ["Z01"]
    path = proj.write_study_area(q)
    raw = path.read_bytes()
    assert b"\r" not in raw and raw.endswith(b"\n")
    import json
    sa = json.loads(raw.decode("utf-8"))
    assert sa["level0_included"] == [{"id": "AAA", "name": "Country"}]
    assert sa["level0_excluded"] == [{"id": "Z01", "name": "Country"}]
    assert sa["all_level0_included"] is False and sa["note"] == 'the "AAA" row only'
    with pytest.raises(proj.ProjectError, match="its level-0 rows are AAA, Z01"):
        proj.create(tmp_path / "bad", two_rows(), level0=["XYZ"])
    assert not (tmp_path / "bad" / "anora.toml").exists()


def test_study_area_label_is_read_as_written_and_never_invented():
    """The label is the user's own wording: read back exactly, and empty when not given."""
    from anora import project as proj

    label = 'Åland (incl. "quoted" areas)'
    sa = {"level0_included": ["AAA", "Z01"], "level0_excluded": [], "note": "", "label": label,
          "level0_names": {"AAA": "Åland", "Z01": "Åland"}}
    assert proj._study_area_fields(sa, "test")["study_area_label"] == label
    assert proj._study_area_fields({"level0_included": ["AAA"]}, "test")["study_area_label"] == ""


def _snapshot(root: Path) -> dict:
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in sorted(root.rglob("*")) if f.is_file()}


def test_a_newer_format_opens_read_only(tmp_path, capsys):
    """PLAN_1_0 A15: a project whose format_version is above this build's opens read-only: it is read and served,
    every write route and command refuses with one sentence naming the version needed, and no file changes; a value
    that is not a whole number above 0 is still refused."""
    import shutil

    from fastapi.testclient import TestClient
    from test_server_analysis import BASE, W, make

    from anora import cli
    from anora.server.app import create_app
    root = tmp_path / "p"
    shutil.copytree(make(tmp_path / "built"), root)
    toml = root / proj.TOML_NAME
    toml.write_text(toml.read_text(encoding="utf-8").replace("format_version = 1", "format_version = 3"),
                    encoding="utf-8", newline="\n")
    want = (f"This project was saved by a newer Anora (format 3); this Anora reads format {proj.FORMAT_VERSION}, "
            "so it opens the project read-only. To change it, use an Anora that reads format 3.")
    before = _snapshot(root)
    p = proj.load(root)
    assert p.read_only == want and p.format_version == 3
    with pytest.raises(proj.ProjectError) as e:
        p.save()
    assert str(e.value) == want
    client = TestClient(create_app(root), base_url=BASE)
    r = client.get("/api/project")
    assert r.status_code == 200 and r.json()["read_only"] == want
    r = client.post("/api/conjectures", json={"spec": {}}, headers=W)       # a write route
    assert r.status_code == 409 and r.json()["detail"] == want
    for path, body in (("/api/conjectures/check", {}), ("/api/formula/check", {"text": "z = 1", "unit": "x"}),
                       ("/api/formula/preview", {"text": "z = 1", "unit": "x"})):
        r = client.post(path, json=body, headers=W)                       # POSTs that only read are answered
        assert r.status_code != 409, path
    assert cli.main(["log", "upgrade", "--project", str(root)]) == cli.EXIT_ERROR
    assert capsys.readouterr().err.strip() == f"anora: error: {want}"
    assert cli.main(["status", "--project", str(root)]) == 0              # reading is allowed
    cli.main(["review", "--since", "0" * 64, "--project", str(root)])     # read, past the read-only refusal
    assert "no line of the analysis log has the hash" in capsys.readouterr().err
    assert _snapshot(root) == before
    for bad in ("0", "-1", "1.5", '"2"', "true"):
        toml.write_text(toml.read_text(encoding="utf-8").replace("format_version = 3", f"format_version = {bad}"),
                        encoding="utf-8", newline="\n")
        with pytest.raises(proj.ProjectError, match="format_version"):
            proj.load(root)
        toml.write_text(toml.read_text(encoding="utf-8").replace(f"format_version = {bad}", "format_version = 3"),
                        encoding="utf-8", newline="\n")
