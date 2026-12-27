"""The launcher (PLAN_1_0 0.2): the start screen's routes, recent projects kept in the settings folder, New study and
the sample as cancellable jobs, and a fetch cancelled mid-file leaving no folder. No network: New study runs on local
boundary files, and the one download is anora.fetch's HTTP seam replaced."""
from __future__ import annotations

import shutil
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import geopandas as gpd
import pytest
from fastapi.testclient import TestClient
from shapely.geometry import box

from anora import applog, fetch, userconf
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


def test_index_html_is_the_same_page_as_the_root(client):
    """GET /index.html is the start screen, as / is (it fell through to the built file, which has no start marker, so
    the page there drew a project's front end with no project; the branch audit's finding). The page carries no secret:
    a write's key is the one-time link's cookie (anora.server.token)."""
    r, root = client.get("/index.html"), client.get("/")
    assert r.status_code == 200 and launcher.START_META in r.text and r.text == root.text


def test_every_launcher_response_carries_the_projects_policy(client, tmp_path):
    """The start screen's pages carry the Content-Security-Policy project pages do (anora.server.ledger_routes, decision
    11): connect-src and img-src 'self' plus only the hosts opted into in network.json."""
    from anora import ledger
    def every():
        return [client.get("/"), client.get("/api/start"), client.get("/index.html"), client.get("/nothing-here"),
                client.post("/api/start/open", json={"path": str(tmp_path)}),            # refused: no header
                client.get("/", headers={"Host": "evil.example"}),                       # refused: another host
                client.post("/api/start/forget", json={"path": "x"}, headers=W)]
    for r in every():
        assert r.headers.get("content-security-policy") == ledger.csp(), (r.request.url, r.status_code)
        assert "connect-src 'self';" in r.headers["content-security-policy"]
    ledger.grant("openfreemap", True, "Settings: Basemap, OpenFreeMap")
    for r in every():
        assert "connect-src 'self' https://tiles.openfreemap.org;" in r.headers["content-security-policy"]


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


def test_a_card_says_a_course_project_kind_read_from_the_folder(built, client):
    """The branch audit (firstrun 6): the sample, its lab and a student's project share one name, so a card says what
    the folder holds: a student's project (course_sheet.toml) or a course's lab or course (course/course.toml), with
    the course's title; any other project says nothing."""
    from anora import course
    assert "kind" not in launcher.card({"path": str(built)})
    course.new(built / course.FOLDER, "Week 3")
    assert launcher.card({"path": str(built)})["kind"] == {"kind": "course", "title": "Week 3"}
    c = course.load(built / course.FOLDER)
    c["course"]["lab"] = "civic_index"
    course.save(built / course.FOLDER, c)
    assert launcher.card({"path": str(built)})["kind"] == {"kind": "lab", "title": "Week 3"}
    (built / course.SHEET).write_text('[course]\ntitle = "Week 4"\n', encoding="utf-8")
    assert launcher.card({"path": str(built)})["kind"] == {"kind": "student", "title": "Week 4"}
    (built / course.SHEET).write_text("not toml [", encoding="utf-8")
    try:
        assert "kind" not in launcher.card({"path": str(built)})
        (built / course.SHEET).write_bytes(b'[course]\ntitle = "\xe9"\n')     # not UTF-8 (a cp1252 editor's)
        assert "kind" not in launcher.card({"path": str(built)})
        (built / course.SHEET).unlink()
        (built / course.FOLDER / course.COURSE).write_text('course = "x"\n', encoding="utf-8")
        assert "kind" not in launcher.card({"path": str(built)})
        (built / course.FOLDER / course.COURSE).write_bytes(b'[course]\ntitle = "\xff"\n')
        assert "kind" not in launcher.card({"path": str(built)})
        userconf.add_recent(built)                  # one such card never takes down the start screen's list
        r = client.get("/api/start")
        assert r.status_code == 200 and str(built) in [c["path"] for c in r.json()["recent"]]
    finally:                                        # the module's project, as the other tests had it
        (built / course.SHEET).unlink(missing_ok=True)
        shutil.rmtree(built / course.FOLDER)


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


@pytest.fixture
def mounted(tmp_path, monkeypatch):
    """The launcher with its own opener: each project mounted under /p/<id>/ in its process. Each app it mounts is
    recorded, with whether its lifespan (the job queues' stop) has ended."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><html><head><title>Anora</title><script>var x = 1;</script>"
                                     "</head><body></body></html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1);", encoding="utf-8")
    apps = []
    real = launcher.create_app

    def create_app(folder, web_dist=None, **kw):
        app = real(folder, web_dist, **kw)
        inner, rec = app.router.lifespan_context, {"folder": Path(folder), "ended": False}

        @asynccontextmanager
        async def lifespan(a):
            async with inner(a):
                yield
            rec["ended"] = True

        app.router.lifespan_context = lifespan
        apps.append(rec)
        return app

    monkeypatch.setattr(launcher, "create_app", create_app)
    with TestClient(launcher.create_launcher(dist), base_url="http://127.0.0.1:8750") as c:
        yield c, apps
    applog.stop()                                      # ProjectMount.open starts the log file, as `anora open` does
    assert all(rec["ended"] for rec in apps)          # the launcher's end unmounts the open project


def test_a_project_is_mounted_under_p_id_in_the_launchers_process(mounted, built):
    c, apps = mounted
    pid = launcher.project_id(built)
    assert len(pid) == 12 and pid == launcher.project_id(Path(str(built) + "/")) == launcher.project_id(built / ".")
    r = c.post("/api/start/open", json={"path": str(built)}, headers=W)
    assert r.status_code == 200 and r.json()["url"] == f"/p/{pid}/"
    base = r.json()["url"]
    assert c.get(base + "api/project").json()["country_name"] == "Testland"
    page = c.get(base + "?level=2")
    assert page.status_code == 200 and launcher.START_META not in page.text and "<title>Anora</title>" in page.text
    # the project's own middleware: its policy (the page's inline script allowed by its hash) and its cache rules
    assert "sha256-" in page.headers["content-security-policy"]
    assert "default-src 'self'" in c.get(base + "api/project").headers["content-security-policy"]
    assert "immutable" in c.get(base + "assets/app.js").headers["cache-control"]
    assert "no-cache" in page.headers["cache-control"]
    # the write guard: a change needs X-Anora and the launcher's own Origin
    assert c.put(base + "api/user", json={"initials": "zq"}).status_code == 403
    assert c.put(base + "api/user", json={"initials": "zq"},
                 headers={**W, "Origin": "http://evil.example"}).status_code == 403
    assert c.put(base + "api/user", json={"initials": "zq"},
                 headers={**W, "Origin": "http://127.0.0.1:8750"}).json()["initials"] == "zq"
    assert c.get(base + "api/project", headers={"Host": "evil.example"}).status_code == 400
    # the address without its last slash goes to the one with it, its query kept
    r = c.get(f"/p/{pid}?level=1", follow_redirects=False)
    assert r.status_code in (307, 308) and r.headers["location"] == f"/p/{pid}/?level=1"
    # opened again: the same app, not read again
    assert c.post("/api/start/open", json={"path": str(built)}, headers=W).json()["url"] == base
    assert len(apps) == 1 and not apps[0]["ended"]


def test_opening_another_project_unmounts_the_first(mounted, built, tmp_path):
    import shutil
    c, apps = mounted
    other = tmp_path / "other"
    shutil.copytree(built, other)
    first = c.post("/api/start/open", json={"path": str(built)}, headers=W).json()["url"]
    second = c.post("/api/start/open", json={"path": str(other)}, headers=W).json()["url"]
    assert first != second and second == f"/p/{launcher.project_id(other)}/"
    assert apps[0]["ended"] and not apps[1]["ended"]
    assert c.get(second + "api/project").json()["country_name"] == "Testland"
    # the first project's address no longer reaches any project's data: the API says so, the page links home
    r = c.get(first + "api/project")
    assert r.status_code == 404 and r.json() == {"detail": launcher.NOT_OPEN}
    page = c.get(first + "?level=2")
    assert page.status_code == 404 and launcher.NOT_OPEN in page.text and 'href="/"' in page.text
    assert "Testland" not in page.text
    assert c.post(first + "api/conjectures/check", json={}, headers=W).status_code == 404
    assert c.get("/p/").status_code == 404 and c.get("/p/nothing/api/grid").status_code == 404


def test_a_project_that_cannot_be_opened_says_why_in_one_sentence(mounted, built, tmp_path):
    import shutil
    c, apps = mounted
    broken = tmp_path / "broken"
    shutil.copytree(built, broken)
    (broken / "build" / "frame" / "grid.parquet").unlink()    # frame.json kept: the frame reads as built
    first = c.post("/api/start/open", json={"path": str(built)}, headers=W).json()["url"]
    r = c.post("/api/start/open", json={"path": str(broken)}, headers=W)
    assert r.status_code == 422 and "grid.parquet" in r.json()["detail"] and "\n" not in r.json()["detail"]
    assert c.get(first + "api/project").status_code == 404     # the first was unmounted before the second was read
    assert len(apps) == 1 and apps[0]["ended"]


def test_nothing_mounted_answers_not_open(client):
    r = client.get("/p/0123456789ab/")
    assert r.status_code == 404 and launcher.NOT_OPEN in r.text and 'href="/"' in r.text


# ---- review findings -----------------------------------------------------------------------------------------------

def run(q: jb.Jobs, job: str, timeout: float = 120) -> dict:
    t = time.time()
    while time.time() - t < timeout:
        st = q.status(job)
        if st["state"] not in ("queued", "running"):
            return st
        time.sleep(0.05)
    raise AssertionError(f"job {job} still {q.status(job)['state']} after {timeout} s")


def test_a_second_study_into_the_same_folder_never_undoes_the_first(tmp_path):
    folder = tmp_path / "s"
    folder.mkdir()
    body = study(tmp_path / "data", folder)
    one, two = launcher.study_spec(body), launcher.study_spec(body)       # both checked while the folder is empty
    q = jb.Jobs("t")
    a = q.submit("new-study", launcher.new_study, one, handle=True)
    b = q.submit("new-study", launcher.new_study, two, handle=True)
    assert run(q, a)["state"] == "done"
    st = run(q, b)
    q.shutdown()
    assert st["state"] == "failed" and "is not empty" in st["error"]
    assert (folder / "anora.toml").is_file() and (folder / "build" / "frame" / "frame.json").is_file()


def newer(built: Path, where: Path) -> Path:
    import shutil
    shutil.copytree(built, where)
    shutil.rmtree(where / "build" / "frame")
    toml = where / "anora.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace("format_version = 1", "format_version = 99"),
                    encoding="utf-8", newline="\n")
    return where


def test_a_project_a_newer_anora_saved_is_not_offered_a_frame_build(client, built, tmp_path):
    copy = newer(built, tmp_path / "newer")
    r = client.post("/api/start/open", json={"path": str(copy)}, headers=W)
    assert r.status_code == 422 and r.json()["detail"].startswith("This project was saved by a newer Anora")
    r = client.post("/api/start/build", json={"path": str(copy)}, headers=W)
    assert r.status_code == 422 and r.json()["detail"].startswith("This project was saved by a newer Anora")
    q = jb.Jobs("t")
    st = run(q, q.submit("frame-build", launcher.build_job, copy.resolve(), handle=True))
    q.shutdown()
    assert st["state"] == "failed" and st["error"].startswith("This project was saved by a newer Anora")
    assert not (copy / "build" / "frame").exists()


def test_a_frame_already_built_is_not_built_again_from_the_start_screen(client, built):
    r = client.post("/api/start/build", json={"path": str(built)}, headers=W)
    assert r.status_code == 409 and "already built" in r.json()["detail"]


@pytest.mark.parametrize("spoil", [
    lambda t: t.replace("h3_res = 4", 'h3_res = "four"'),
    lambda t: t + "# caf\u00e9\n",
])
def test_one_broken_recent_project_does_not_break_the_start_screen(client, built, tmp_path, spoil):
    import shutil
    copy = tmp_path / "broken"
    shutil.copytree(built, copy)
    toml = copy / "anora.toml"
    text = spoil(toml.read_text(encoding="utf-8"))
    toml.write_bytes(text.encode("latin-1") if "\u00e9" in text else text.encode("utf-8"))
    userconf.add_recent(built)
    userconf.add_recent(copy)
    r = client.get("/api/start")
    assert r.status_code == 200
    bad, good = r.json()["recent"]
    assert bad["found"] and bad["problem"] and "\n" not in bad["problem"] and good["name"] == "Testland"
    assert client.post("/api/start/open", json={"path": str(copy)}, headers=W).status_code == 422
    assert client.post("/api/start/forget", json={"path": str(copy)}, headers=W).status_code == 200


def test_a_frame_build_cancelled_at_a_check_leaves_no_frame(client, built, tmp_path, monkeypatch):
    import shutil
    copy = tmp_path / "copy"
    shutil.copytree(built, copy)
    shutil.rmtree(copy / "build" / "frame")
    at, go = threading.Event(), threading.Event()
    real = jb.Handle.progress

    def progress(self, step, text, done=None, total=None):
        if text.startswith("Running check 2 of"):
            at.set()
            go.wait(10)
        return real(self, step, text, done, total)

    monkeypatch.setattr(jb.Handle, "progress", progress)
    job = client.post("/api/start/build", json={"path": str(copy)}, headers=W).json()["job"]
    assert at.wait(120)
    assert (copy / "build" / "frame" / "frame.json").is_file()          # written before the checks
    client.post(f"/api/start/jobs/{job}/cancel", headers=W)
    go.set()
    assert wait(client, job)["state"] == "cancelled"
    assert not (copy / "build" / "frame").exists()
    userconf.add_recent(copy)
    assert client.get("/api/start").json()["recent"][0]["built"] is False
    assert client.post("/api/start/open", json={"path": str(copy)}, headers=W).status_code == 409


def test_a_frame_build_shows_its_download_and_stops_mid_file(client, built, tmp_path, monkeypatch):
    import shutil

    from anora import project as proj
    copy = tmp_path / "copy"
    shutil.copytree(built, copy)
    shutil.rmtree(copy / "build" / "frame")
    first, go = threading.Event(), threading.Event()
    monkeypatch.setattr(fetch, "_http_request", lambda *a, **k: SlowResponse(first, go))
    seen = []

    def obtain(p, log=print):                       # a project whose source must be fetched again (GADM's case)
        seen.append(fetch.on_chunk.get() is not None)
        fetch.download("https://example.org/b.gpkg", p.folder / "build" / "sources" / "b.gpkg")
        raise AssertionError("not reached")

    monkeypatch.setattr(proj, "obtain_boundaries", obtain)
    job = client.post("/api/start/build", json={"path": str(copy)}, headers=W).json()["job"]
    assert first.wait(30)
    time.sleep(0.1)
    st = client.get(f"/api/start/jobs/{job}").json()
    assert st["progress"] == {"step": "fetch", "text": "Fetching b.gpkg", "done": 1024, "total": 3072}
    client.post(f"/api/start/jobs/{job}/cancel", headers=W)
    go.set()
    assert wait(client, job)["state"] == "cancelled" and seen == [True]
    assert list(copy.rglob("*.part")) == [] and fetch.on_chunk.get() is None


def test_a_frame_build_says_it_is_reading_the_boundaries_first(built, tmp_path, monkeypatch):
    import shutil

    from anora import cli
    copy = tmp_path / "copy"
    shutil.copytree(built, copy)
    shutil.rmtree(copy / "build" / "frame")
    steps = []
    from anora import project as proj
    cli.build_project(proj.load(copy), step=steps.append)
    assert steps[0] == "Reading the boundaries" and steps[1].startswith("Building the frame")


def test_recent_json_takes_writes_from_several_threads(tmp_path):
    errors = []

    def many(k):
        try:
            for i in range(60):
                userconf.add_recent(tmp_path / f"t{k}-{i % 5}")
                if i % 7 == 0:
                    userconf.forget_recent(tmp_path / f"t{k}-0")
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=many, args=(k,)) for k in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    rows = [r["path"] for r in userconf.recent()]
    assert 0 < len(rows) <= userconf.MAX_RECENT and len(set(rows)) == len(rows)
    assert list(userconf.recent_path().parent.glob("*.tmp")) == []


def test_stopping_the_launcher_stops_its_running_job(tmp_path, monkeypatch):
    first, go = threading.Event(), threading.Event()
    monkeypatch.setattr(fetch, "_http_request", lambda *a, **k: SlowResponse(first, go))
    monkeypatch.delenv("ANORA_CACHE_DIR", raising=False)
    folder = tmp_path / "pak"
    dist = tmp_path / "dist"
    dist.mkdir()
    app = launcher.create_launcher(dist, opener=lambda f: "")      # kept, so its job queue is still found
    with TestClient(app, base_url="http://127.0.0.1:8750") as c:
        job = c.post("/api/start/new", json={"folder": str(folder), "country": "PAK", "provider": "gadm"},
                     headers=W).json()["job"]
        assert first.wait(10)
    go.set()                                        # the launcher has stopped; the download goes on to its next chunk
    st = run(jb.Jobs("probe"), job)
    assert st["state"] == "stopped"                 # PLAN_1_0 RESUME: stopped, not cancelled; a New study, which
    assert not folder.exists()                      # cannot be split, still undoes what it wrote
