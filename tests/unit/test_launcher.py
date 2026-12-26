"""The launcher (PLAN_1_0 0.2): the start screen's routes, recent projects kept in the settings folder, New study and
the sample as cancellable jobs, and a fetch cancelled mid-file leaving no folder. No network: New study runs on local
boundary files, and the one download is anora.fetch's HTTP seam replaced."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import geopandas as gpd
import pytest
from fastapi.testclient import TestClient
from shapely.geometry import box

from anora import fetch, userconf
from anora.analysis import jobs as jb
from anora.server import launcher

W = {"X-Anora": "1"}


def write_country(folder: Path) -> tuple[Path, Path]:
    """Two provinces of two one-degree districts each, as GeoPackages (Testland's shape, smaller)."""
    folder.mkdir(parents=True, exist_ok=True)
    p, d = folder / "provinces.gpkg", folder / "districts.gpkg"
    gpd.GeoDataFrame({"code": ["P0", "P1"], "label": ["Highmoor", "Saltmarsh"]},
                     geometry=[box(60, 40, 61, 42), box(61, 40, 62, 42)], crs=4326).to_file(p, driver="GPKG")
    gpd.GeoDataFrame({"code": ["D00", "D01", "D10", "D11"], "label": ["Alder", "Brindle", "Corvan", "Dunmere"],
                      "prov": ["P0", "P0", "P1", "P1"]},
                     geometry=[box(60, 40, 61, 41), box(60, 41, 61, 42), box(61, 40, 62, 41), box(61, 41, 62, 42)],
                     crs=4326).to_file(d, driver="GPKG")
    return p, d


def study(data: Path, where: Path, **kw) -> dict:
    p, d = write_country(data)
    return {"folder": str(where), "country": "XXX", "provider": "local", "h3": 4, "add_country_level": True,
            "country_name": "Testland",
            "levels": [{"path": str(p), "id_column": "code", "name_column": "label", "name": "province"},
                       {"path": str(d), "id_column": "code", "name_column": "label", "parent_column": "prov",
                        "name": "district"}], **kw}


def wait(client: TestClient, job: str, until=("done", "failed", "cancelled"), timeout: float = 120) -> dict:
    t = time.time()
    while time.time() - t < timeout:
        st = client.get(f"/api/start/jobs/{job}").json()
        if st["state"] in until:
            return st
        time.sleep(0.05)
    raise AssertionError(f"job {job} still {st['state']} after {timeout} s")


@pytest.fixture
def opened():
    return []


@pytest.fixture
def client(tmp_path, opened):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><html><head><title>Anora</title></head><body></body></html>",
                                     encoding="utf-8")

    def opener(folder):
        opened.append(folder)
        return "http://127.0.0.1:8799/"

    with TestClient(launcher.create_launcher(dist, opener=opener), base_url="http://127.0.0.1:8750") as c:
        yield c


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """One project made by New study's job on local files, for the routes that open one."""
    root = tmp_path_factory.mktemp("built")
    q = jb.Jobs("t")
    job = q.submit("new-study", launcher.new_study, launcher.study_spec(study(root / "data", root / "proj")),
                   handle=True)
    for _ in range(2400):
        if q.status(job)["state"] not in ("queued", "running"):
            break
        time.sleep(0.05)
    st = q.status(job)
    q.shutdown()
    assert st["state"] == "done", st["error"]
    return root / "proj"


# ---- the job runner ------------------------------------------------------------------------------------------------

def test_a_job_reports_progress_and_stops_at_its_next_check():
    go, seen = threading.Event(), threading.Event()

    def work(h, n):
        for i in range(n):
            h.progress("count", f"step {i + 1}", i + 1, n)
            seen.set()
            go.wait(5)
        return "finished"

    q = jb.Jobs("t")
    job = q.submit("count", work, 3, handle=True)
    assert seen.wait(5)
    st = q.status(job)
    assert st["state"] == "running" and st["progress"] == {"step": "count", "text": "step 1", "done": 1, "total": 3}
    assert q.cancel(job)["cancel"] is True
    go.set()
    for _ in range(200):
        if q.status(job)["state"] != "running":
            break
        time.sleep(0.01)
    assert q.status(job)["state"] == "cancelled" and q.status(job)["result"] is None
    # a job still queued never starts; a job without a handle is unchanged
    block = threading.Event()
    first = q.submit("block", block.wait, 5)
    queued = q.submit("count", work, 1, handle=True)
    assert q.cancel(queued)["state"] == "cancelled"
    block.set()
    for _ in range(200):
        if q.status(first)["state"] == "done":
            break
        time.sleep(0.01)
    assert q.status(first)["result"] is True and q.status(queued)["started"] is None
    assert q.cancel("nope") is None
    q.shutdown()


# ---- recent projects -----------------------------------------------------------------------------------------------

def test_recent_projects_live_in_the_settings_folder_latest_first(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    userconf.add_recent(a)
    userconf.add_recent(b)
    userconf.add_recent(a)
    assert [r["path"] for r in userconf.recent()] == [str(a.resolve()), str(b.resolve())]
    assert userconf.recent_path().parent == userconf.path().parent      # beside user.json
    assert not (a / "recent.json").exists()
    for i in range(userconf.MAX_RECENT + 3):
        userconf.add_recent(tmp_path / f"p{i}")
    assert len(userconf.recent()) == userconf.MAX_RECENT
    userconf.forget_recent(tmp_path / f"p{userconf.MAX_RECENT + 2}")
    assert str((tmp_path / f"p{userconf.MAX_RECENT + 2}").resolve()) not in [r["path"] for r in userconf.recent()]
    userconf.recent_path().write_text("not json", encoding="utf-8")
    assert userconf.recent() == []


# ---- the routes ----------------------------------------------------------------------------------------------------

def test_the_page_is_marked_as_the_start_screen(client):
    r = client.get("/")
    assert r.status_code == 200 and launcher.START_META in r.text
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400


def test_writes_need_the_header(client, tmp_path):
    assert client.post("/api/start/open", json={"path": str(tmp_path)}).status_code == 403


def test_start_lists_recent_projects_found_and_not(client, built, tmp_path):
    userconf.add_recent(tmp_path / "gone")
    userconf.add_recent(built)
    got = client.get("/api/start").json()
    assert [p["name"] for p in got["providers"]] == ["ocha", "gadm", "local"]
    first, second = got["recent"]
    assert first["found"] and first["name"] == "Testland" and first["country"] == "XXX" and first["built"]
    assert first["provider"] == "local files" and first["tests"] == 0
    assert first["outline"].startswith("M") and first["outline"].endswith("Z")
    assert second == {"path": str((tmp_path / "gone").resolve()), "opened": second["opened"], "found": False}
    r = client.post("/api/start/forget", json={"path": str(tmp_path / "gone")}, headers=W)
    assert [c["path"] for c in r.json()["recent"]] == [str(built)]


def test_open_starts_the_project_and_remembers_it(client, built, opened, tmp_path):
    r = client.post("/api/start/open", json={"path": str(built)}, headers=W)
    assert r.status_code == 200 and r.json()["url"] == "http://127.0.0.1:8799/"
    assert opened == [built] and userconf.recent()[0]["path"] == str(built)
    r = client.post("/api/start/open", json={"path": str(tmp_path)}, headers=W)
    assert r.status_code == 404 and r.json()["detail"] == f"{tmp_path} holds no Anora project (no anora.toml)."


def test_open_says_when_the_frame_is_not_built_and_builds_it_as_a_job(client, built, tmp_path):
    import shutil
    copy = tmp_path / "copy"
    shutil.copytree(built, copy)
    shutil.rmtree(copy / "build" / "frame")
    r = client.post("/api/start/open", json={"path": str(copy)}, headers=W)
    assert r.status_code == 409 and r.json()["detail"] == f"No frame is built in {copy.resolve()} yet."
    st = wait(client, client.post("/api/start/build", json={"path": str(copy)}, headers=W).json()["job"])
    assert st["state"] == "done" and st["result"]["checks"] == "pass"
    assert client.post("/api/start/open", json={"path": str(copy)}, headers=W).status_code == 200


def test_columns_of_a_boundary_file(client, tmp_path):
    p, _ = write_country(tmp_path / "data")
    assert client.post("/api/start/columns", json={"path": str(p)}, headers=W).json() == {
        "columns": ["code", "label"], "features": 2}
    assert client.post("/api/start/columns", json={"path": str(tmp_path / "no.gpkg")}, headers=W).status_code == 404


@pytest.mark.parametrize(("change", "says"), [
    ({"folder": ""}, "Name a folder for the study."),
    ({"folder": "relative/x"}, "Give the folder's whole path"),
    ({"provider": "osm"}, "Choose where the boundaries come from"),
    ({"country": "PK"}, "PK is not a three-letter ISO code"),
    ({"h3": 16}, "H3 resolution 16 is not a whole number from 1 to 15."),
    ({"levels": []}, "Your own files need at least one level"),
])
def test_new_study_refuses_in_one_sentence(client, tmp_path, change, says):
    r = client.post("/api/start/new", json=study(tmp_path / "data", tmp_path / "s", **change), headers=W)
    assert r.status_code == 422 and r.json()["detail"].startswith(says)
    assert "\n" not in r.json()["detail"]


def test_new_study_refuses_a_folder_that_is_not_empty(client, tmp_path):
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "mine.txt").write_text("x", encoding="utf-8")
    r = client.post("/api/start/new", json=study(tmp_path / "data", tmp_path / "s"), headers=W)
    assert r.status_code == 422 and "is not empty" in r.json()["detail"]
    assert (tmp_path / "s" / "mine.txt").read_text(encoding="utf-8") == "x"


def test_new_study_builds_with_progress_and_is_remembered(client, tmp_path):
    seen = []
    job = client.post("/api/start/new", json=study(tmp_path / "data", tmp_path / "s"), headers=W).json()["job"]
    while (st := client.get(f"/api/start/jobs/{job}").json())["state"] in ("queued", "running"):
        if st["progress"]:
            seen.append(st["progress"]["step"])
        time.sleep(0.01)
    assert st["state"] == "done", st["error"]
    assert st["result"] == {"path": str((tmp_path / "s").resolve()), "name": "Testland", "checks": "pass"}
    assert (tmp_path / "s" / "build" / "frame" / "frame.json").is_file()
    assert set(seen) <= {"fetch", "create", "frame"} and "frame" in seen
    assert userconf.recent()[0]["path"] == str((tmp_path / "s").resolve())


def test_a_failed_new_study_leaves_no_folder_and_says_one_sentence(client, tmp_path):
    body = study(tmp_path / "data", tmp_path / "s")
    body["levels"][1]["parent_column"] = "label"          # names no province: the boundaries are refused
    st = wait(client, client.post("/api/start/new", json=body, headers=W).json()["job"])
    assert st["state"] == "failed" and st["error"] and "\n" not in st["error"]
    assert not (tmp_path / "s").exists()


class SlowResponse:
    """A download of three chunks that waits after the first until the test lets it go on."""

    def __init__(self, first: threading.Event, go: threading.Event):
        self.status_code, self.headers, self.first, self.go = 200, {"Content-Length": str(3 * 1024)}, first, go

    def iter_content(self, chunk_size=1024):
        yield b"a" * 1024
        self.first.set()
        self.go.wait(10)
        yield b"b" * 1024
        yield b"c" * 1024

    def close(self):
        pass


def test_a_fetch_cancelled_mid_file_leaves_no_folder(client, tmp_path, monkeypatch):
    first, go = threading.Event(), threading.Event()
    asked = []

    def http(method, url, *, stream=False, params=None):
        asked.append(url)
        return SlowResponse(first, go)

    monkeypatch.setattr(fetch, "_http_request", http)
    monkeypatch.delenv("ANORA_CACHE_DIR", raising=False)
    folder = tmp_path / "pak"
    r = client.post("/api/start/new", json={"folder": str(folder), "country": "PAK", "provider": "gadm"}, headers=W)
    job = r.json()["job"]
    assert first.wait(10)
    time.sleep(0.1)
    st = client.get(f"/api/start/jobs/{job}").json()
    assert st["progress"] == {"step": "fetch", "text": "Fetching gadm41_PAK.gpkg", "done": 1024, "total": 3072}
    assert any(p.suffix == ".part" for p in folder.rglob("*"))          # mid-file
    client.post(f"/api/start/jobs/{job}/cancel", headers=W)
    go.set()
    st = wait(client, job)
    assert st["state"] == "cancelled" and st["error"] is None
    assert asked == ["https://geodata.ucdavis.edu/gadm/gadm4.1/gpkg/gadm41_PAK.gpkg"]
    assert not folder.exists()
    assert list(tmp_path.rglob("*.part")) == []
    assert fetch.on_chunk.get() is None


def test_a_cancelled_new_study_leaves_the_empty_folder_it_was_given(client, tmp_path, monkeypatch):
    first, go = threading.Event(), threading.Event()
    monkeypatch.setattr(fetch, "_http_request", lambda *a, **k: SlowResponse(first, go))
    monkeypatch.delenv("ANORA_CACHE_DIR", raising=False)
    folder = tmp_path / "empty"
    folder.mkdir()
    job = client.post("/api/start/new", json={"folder": str(folder), "country": "PAK", "provider": "gadm"},
                      headers=W).json()["job"]
    assert first.wait(10)
    client.post(f"/api/start/jobs/{job}/cancel", headers=W)
    go.set()
    assert wait(client, job)["state"] == "cancelled"
    assert folder.is_dir() and list(folder.iterdir()) == []


def test_the_sample_cancelled_at_once_writes_nothing(client, tmp_path, monkeypatch):
    from anora import sample
    started = threading.Event()
    real = sample.build

    def slow(folder, say):
        started.wait(10)
        return real(folder, say)

    monkeypatch.setattr(sample, "build", slow)
    job = client.post("/api/start/sample", json={"folder": str(tmp_path / "sample")}, headers=W).json()["job"]
    client.post(f"/api/start/jobs/{job}/cancel", headers=W)
    started.set()
    assert wait(client, job)["state"] == "cancelled"
    assert not (tmp_path / "sample").exists()
    assert client.get("/api/start/jobs/nope").status_code == 404


def test_one_project_server_at_a_time_from_the_launchers_port(built, tmp_path):
    import shutil
    import urllib.error
    import urllib.request

    from anora.server.port import bind_port

    def name(url):
        with urllib.request.urlopen(url + "api/project", timeout=30) as r:
            return json.load(r)["country_name"]

    hold = bind_port(8760)                       # a port the launcher's children must step over
    first = hold.getsockname()[1]
    other = tmp_path / "other"
    shutil.copytree(built, other)
    servers = launcher.ProjectServers(first)
    try:
        url = servers.open(built)
        assert url.startswith("http://127.0.0.1:") and int(url.rsplit(":", 1)[1].strip("/")) > first
        assert name(url) == "Testland" and servers.open(built) == url
        proc = servers._running[1]
        url2 = servers.open(other)                # another project: the first one's server is stopped
        assert proc.poll() is not None and name(url2) == "Testland"
    finally:
        servers.stop_all()
        hold.close()
    with pytest.raises(urllib.error.URLError):
        name(url2)
    with pytest.raises(ValueError, match="anora.toml"):
        launcher.start_server(built.parent / "data")
