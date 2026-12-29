"""New study's steps 2 and 3 (docs/SPEC_LAUNCHER.md, PLAN_1_0 NEW-STUDY-STEPS): the boundaries read first, their
level-0 parts listed (every one ticked by default) and the hexagons counted over the parts chosen, each count checked
here against h3 itself and against the frame the build then makes; the build uses only the ticked parts and the
boundaries already read, never asking the provider again. No network: own files, and a stand-in provider for the
download's path."""
from __future__ import annotations

import time
from pathlib import Path

import geopandas as gpd
import h3
import pytest
from fastapi.testclient import TestClient
from shapely.geometry import box, mapping

from anora import fetch, resume
from anora import project as proj
from anora.frame.grid import DEFAULT_CELL_CAP, expected_cells
from anora.frame.providers.local import LocalLevel, LocalProvider
from anora.server import launcher, study_steps
from anora.server.app import create_app

W = {"X-Anora": "1"}


def write_country(folder: Path) -> tuple[Path, Path]:
    """Two provinces (level 0 here: two parts) of two one-degree districts each."""
    folder.mkdir(parents=True, exist_ok=True)
    p, d = folder / "provinces.gpkg", folder / "districts.gpkg"
    gpd.GeoDataFrame({"code": ["P0", "P1"], "label": ["Highmoor", "Saltmarsh"]},
                     geometry=[box(60, 40, 61, 42), box(61, 40, 62, 42)], crs=4326).to_file(p, driver="GPKG")
    gpd.GeoDataFrame({"code": ["D00", "D01", "D10", "D11"], "label": ["Alder", "Brindle", "Corvan", "Dunmere"],
                      "prov": ["P0", "P0", "P1", "P1"]},
                     geometry=[box(60, 40, 61, 41), box(60, 41, 61, 42), box(61, 40, 62, 41), box(61, 41, 62, 42)],
                     crs=4326).to_file(d, driver="GPKG")
    return p, d


def form(data: Path, **kw) -> dict:
    """Step 1 on own files, the provinces as level 0 (no country level added): two parts."""
    p, d = write_country(data)
    return {"country": "XXX", "provider": "local", "add_country_level": False, "country_name": "Testland",
            "levels": [{"path": str(p), "id_column": "code", "name_column": "label", "name": "province"},
                       {"path": str(d), "id_column": "code", "name_column": "label", "parent_column": "prov",
                        "name": "district"}], **kw}


def wait(client: TestClient, job: str, timeout: float = 120) -> dict:
    t = time.time()
    while time.time() - t < timeout:
        st = client.get(f"/api/start/jobs/{job}").json()
        if st["state"] in ("done", "failed", "cancelled"):
            return st
        time.sleep(0.05)
    raise AssertionError(f"job {job} still {st['state']}")


def h3_count(polygon, res: int) -> int:
    """H3's own count of the cells whose centre is in the polygon."""
    return len(h3.geo_to_cells(mapping(polygon), res))


@pytest.fixture
def client(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><html><head></head><body></body></html>", encoding="utf-8")
    with TestClient(launcher.create_launcher(dist, opener=lambda f: "/p/x/"), base_url="http://127.0.0.1:8750") as c:
        yield c
    study_steps.release()


@pytest.fixture
def boundaries(tmp_path):
    p, d = write_country(tmp_path / "data")
    return LocalProvider([LocalLevel(path=p, id_column="code", name_column="label", name="province"),
                          LocalLevel(path=d, id_column="code", name_column="label", parent_column="prov",
                                     name="district")], country_name="Testland").fetch("XXX")


# ---- the counts ----------------------------------------------------------------------------------------------------

def test_each_resolutions_count_is_h3s_own_for_the_parts_chosen(boundaries):
    both = study_steps.hexagons(boundaries, ["P0", "P1"])
    one = study_steps.hexagons(boundaries, ["P1"])
    assert [r["res"] for r in both["rows"]] == study_steps.offered(both["area_km2"])
    for row in both["rows"]:
        assert row["counted"] and row["cells"] == h3_count(box(60, 40, 62, 42), row["res"])
    for row in one["rows"]:
        assert row["counted"] and row["cells"] == h3_count(box(61, 40, 62, 42), row["res"])
    assert one["area_km2"] < both["area_km2"]
    at5 = {r["res"]: r["cells"] for r in both["rows"]}[5]
    assert at5 > {r["res"]: r["cells"] for r in one["rows"]}[5] > 0


def test_the_resolutions_offered_are_the_defaults_range_then_finer_ones_under_the_cap():
    assert study_steps.offered(1_000_000) == [3, 4, 5, 6, 7]                       # 194,000 hexagons at 7
    small = study_steps.offered(500)
    assert small[:5] == [3, 4, 5, 6, 7] and small[-1] > 7
    assert all(expected_cells(500, r) < DEFAULT_CELL_CAP for r in small[5:])
    assert expected_cells(500, small[-1] + 1) >= DEFAULT_CELL_CAP or small[-1] == 15


def test_above_the_limit_a_count_is_the_expected_one_and_says_so(boundaries, monkeypatch):
    monkeypatch.setattr(study_steps, "EXACT_MAX", 1000)
    got = study_steps.hexagons(boundaries, ["P0", "P1"])
    area = got["area_km2"]
    big = [r for r in got["rows"] if not r["counted"]]
    assert big and got["exact_max"] == 1000
    for r in got["rows"]:
        if expected_cells(area, r["res"]) > 1000:
            assert not r["counted"] and r["cells"] == round(expected_cells(area, r["res"]))
        else:
            assert r["counted"] and r["cells"] == h3_count(box(60, 40, 62, 42), r["res"])


def test_the_default_is_the_resolution_the_project_takes_when_none_is_chosen(boundaries, tmp_path):
    hexes = study_steps.hexagons(boundaries, ["P0"])
    p = proj.create(tmp_path / "s", boundaries, level0=["P0"])
    assert hexes["default"] == p.h3_res


def test_nothing_ticked_or_a_part_that_is_not_there_is_refused_in_one_sentence(boundaries):
    with pytest.raises(ValueError, match=r"^Tick at least one part"):
        study_steps.hexagons(boundaries, [])
    with pytest.raises(ValueError) as e:
        study_steps.hexagons(boundaries, ["P9"])
    assert "P9" in str(e.value) and "\n" not in str(e.value) and str(e.value)[0].isupper()


# ---- the routes and the build --------------------------------------------------------------------------------------

def test_step_one_lists_the_parts_and_the_hexagons_over_all_of_them(client, tmp_path):
    st = wait(client, client.post("/api/start/parts", json=form(tmp_path / "data"), headers=W).json()["job"])
    assert st["state"] == "done", st["error"]
    r = st["result"]
    assert [(p["id"], p["name"], p["n_level1"]) for p in r["parts"]] == [("P0", "Highmoor", 2), ("P1", "Saltmarsh", 2)]
    assert r["country"] == "XXX" and r["provider"] == "local" and r["study"]
    assert {x["res"]: x["cells"] for x in r["hexagons"]["rows"]}[4] == h3_count(box(60, 40, 62, 42), 4)
    one = client.post("/api/start/hexagons", json={"study": r["study"], "level0": ["P0"]}, headers=W).json()
    assert {x["res"]: x["cells"] for x in one["rows"]}[6] == h3_count(box(60, 40, 61, 42), 6)
    none = client.post("/api/start/hexagons", json={"study": r["study"], "level0": []}, headers=W)
    assert none.status_code == 422 and none.json()["detail"].startswith("Tick at least one part")
    gone = client.post("/api/start/hexagons", json={"study": "nope", "level0": ["P0"]}, headers=W)
    assert gone.status_code == 422 and gone.json()["detail"] == study_steps.GONE


def test_the_build_uses_only_the_parts_ticked_and_their_hexagons_are_the_frames(client, tmp_path):
    r = wait(client, client.post("/api/start/parts", json=form(tmp_path / "data"), headers=W).json()["job"])["result"]
    shown = client.post("/api/start/hexagons", json={"study": r["study"], "level0": ["P1"]}, headers=W).json()
    folder = tmp_path / "s"
    body = {"study": r["study"], "level0": ["P1"], "label": "Saltmarsh only", "h3": 5, "folder": str(folder)}
    st = wait(client, client.post("/api/start/new", json=body, headers=W).json()["job"])
    assert st["state"] == "done", st["error"]
    assert st["result"]["name"] == "Saltmarsh only" and st["result"]["checks"] == "pass"
    p = proj.load(folder)
    assert (p.level0_included, p.level0_excluded, p.study_area_label, p.h3_res) == (["P1"], ["P0"], "Saltmarsh only", 5)
    with TestClient(create_app(folder), base_url="http://127.0.0.1:8765") as c:
        grid = c.get("/api/grid")
        assert c.get("/api/project").json()["grid"]["n_cells"] == {x["res"]: x["cells"] for x in shown["rows"]}[5]
        # The map's bytes as estimated, against what GET /api/grid sends (its few bytes of keys aside).
        est = {x["res"]: x["map_bytes"] for x in shown["rows"]}[5]
        assert abs(len(grid.content) - est) <= 64
    # Built, the boundaries read are let go: a second build from them is refused in one sentence.
    again = client.post("/api/start/new", json={**body, "folder": str(tmp_path / "t")}, headers=W)
    assert again.status_code == 422 and again.json()["detail"] == study_steps.GONE


def test_every_part_is_kept_when_none_is_named_and_the_label_may_be_left_blank(client, tmp_path):
    r = wait(client, client.post("/api/start/parts", json=form(tmp_path / "data"), headers=W).json()["job"])["result"]
    folder = tmp_path / "s"
    st = wait(client, client.post("/api/start/new", json={"study": r["study"], "folder": str(folder)}, headers=W)
              .json()["job"])
    assert st["state"] == "done", st["error"]
    p = proj.load(folder)
    assert (p.level0_included, p.level0_excluded, p.study_area_label) == (["P0", "P1"], [], "")
    assert p.h3_res == r["hexagons"]["default"]


def test_step_one_refuses_in_one_sentence_and_needs_no_folder(client, tmp_path):
    r = client.post("/api/start/parts", json=form(tmp_path / "data", country="PK"), headers=W)
    assert r.status_code == 422 and r.json()["detail"].startswith("PK is not a three-letter ISO code")
    r = client.post("/api/start/new", json={"study": "nope", "folder": str(tmp_path / "s")}, headers=W)
    assert r.status_code == 422 and r.json()["detail"] == study_steps.GONE
    assert not (tmp_path / "s").exists()


class Provider:
    """A stand-in for OCHA or GADM: fetch writes its file (with its sidecar) into the folder it is given, as
    anora.fetch.download does, and reads the boundaries from the files written by write_country."""

    name = "gadm"

    def __init__(self, data: Path):
        self.data, self.calls = data, []

    def fetch(self, country, cache_dir):
        self.calls.append(Path(cache_dir))
        f = Path(cache_dir) / "gadm" / "boundaries.gpkg"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes((self.data / "provinces.gpkg").read_bytes())
        fetch.write_sidecar(f, fetch.sha256_file(f))
        bs = LocalProvider([LocalLevel(path=self.data / "provinces.gpkg", id_column="code", name_column="label",
                                       name="province"),
                            LocalLevel(path=self.data / "districts.gpkg", id_column="code", name_column="label",
                                       parent_column="prov", name="district")], country_name="Testland").fetch(country)
        bs.sources = [fetch.Download(url="https://example.invalid/b.gpkg", path=f, sha256=fetch.sha256_file(f),
                                     fetched="2026-12-27T00:00:00+00:00", size=f.stat().st_size, reused=False)
                      .source_file(key="b", publisher="P", licence="L")]
        bs.provider = self.name
        return bs


@pytest.fixture
def remote(tmp_path, monkeypatch):
    write_country(tmp_path / "data")
    pr = Provider(tmp_path / "data")
    monkeypatch.setattr(launcher, "_provider", lambda spec: (pr, None))
    monkeypatch.setattr("anora.frame.providers.get_provider", lambda name: pr)      # the frame build's reading
    monkeypatch.delenv("ANORA_CACHE_DIR", raising=False)
    made = tmp_path / "staging"
    made.mkdir()

    def mkdtemp(prefix=""):
        d = made / f"{prefix}{len(list(made.iterdir())) + 1}"
        d.mkdir()
        return str(d)

    monkeypatch.setattr(study_steps.tempfile, "mkdtemp", mkdtemp)
    return pr, made


def test_a_providers_files_are_read_into_the_launchers_folder_then_copied_into_the_study(client, tmp_path, remote):
    pr, _ = remote
    job = client.post("/api/start/parts", json={"country": "XXX", "provider": "gadm"}, headers=W).json()["job"]
    r = wait(client, job)
    assert r["state"] == "done", r["error"]
    ours = resume.settings_jobs() / job                      # its checkpoint's folder (PLAN_1_0 RESUME)
    assert pr.calls == [ours / "files"] and not (tmp_path / "s").exists()
    assert not (ours / resume.FILE).exists()                 # done: the checkpoint gone, the files held
    folder = tmp_path / "s"
    st = wait(client, client.post("/api/start/new", json={"study": r["result"]["study"], "level0": ["P0"],
                                                          "folder": str(folder)}, headers=W).json()["job"])
    assert st["state"] == "done", st["error"]
    # Fetched once; the frame build then reads the copy in the study's build/sources/, as `anora frame build` does.
    assert pr.calls == [ours / "files", folder.resolve() / "build" / "sources"]
    assert (folder / "build" / "sources" / "gadm" / "boundaries.gpkg").is_file()
    rows = proj.read_sources(proj.load(folder))
    assert [Path(s.path).resolve() for s in rows] == [(folder / "build" / "sources" / "gadm" / "boundaries.gpkg").resolve()]
    assert not (ours / "files").exists()                     # let go once built


def test_boundaries_let_go_replaced_or_failing_leave_no_folder_of_the_launchers(client, tmp_path, remote, monkeypatch):
    parts = {"country": "XXX", "provider": "gadm"}

    def held_folders():
        return sorted(d.name for d in resume.settings_jobs().iterdir()) if resume.settings_jobs().is_dir() else []
    job = client.post("/api/start/parts", json=parts, headers=W).json()["job"]
    r = wait(client, job)
    assert (resume.settings_jobs() / job / "files").is_dir()
    study_steps.release(r["result"]["study"])
    assert held_folders() == []
    one = wait(client, client.post("/api/start/parts", json=parts, headers=W).json()["job"])["result"]["study"]
    job2 = client.post("/api/start/parts", json=parts, headers=W).json()["job"]
    two = wait(client, job2)["result"]["study"]
    assert held_folders() == [job2]                                   # the second read let the first go
    with pytest.raises(ValueError, match="no longer held"):
        study_steps.held(one)
    assert study_steps.held(two).cache.is_dir()
    study_steps.release()
    monkeypatch.setattr(study_steps.proj, "level0_rows", lambda bs: (_ for _ in ()).throw(ValueError("unreadable")))
    st = wait(client, client.post("/api/start/parts", json=parts, headers=W).json()["job"])
    assert st["state"] == "failed" and st["error"] == "unreadable"
    assert held_folders() == []
