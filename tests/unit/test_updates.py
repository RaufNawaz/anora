"""The updater (PLAN_1_0 P6; decision 15, Rauf, 27 Dec 2026: "Never unasked; asked once, off by default";
anora.updates, anora.server.update_routes): a check asks the release feed only when called, compares its tag with
this Anora's version in PEP 440 order, says in plain words why it could not, and writes one network-ledger line each
time; the automatic check is "ask" until the person answers, behaves as off until then, and runs at most once a day.
Every request here goes to a stub feed on 127.0.0.1 (ANORA_UPDATE_FEED), never to GitHub."""
from __future__ import annotations

import json
import socket
import threading
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import anora
from anora import ledger, updates, userstate
from anora.ai.settings import folder
from anora.server.app import SETTINGS_WRITES, WriteGuard
from anora.server.update_routes import add_update_routes

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2027, 3, 1, 9, 30, tzinfo=UTC)
W = {"X-Anora": "1"}


def release(tag: str, **over) -> dict:
    return {"tag_name": tag, "html_url": f"https://github.com/example/anora/releases/tag/{tag}",
            "published_at": "2027-02-27T12:00:00Z", "draft": False, "prerelease": False, **over}


class Feed(BaseHTTPRequestHandler):
    """The stub release feed: answers what `reply` holds (status, body bytes, seconds to wait first)."""

    reply: tuple[int, bytes, float] = (200, b"{}", 0.0)
    trickle: float = 0.0                 # seconds between the body's bytes, sent one at a time
    seen: ClassVar[list[dict]] = []

    def do_GET(self):
        Feed.seen.append({"path": self.path, "headers": dict(self.headers)})
        status, body, wait = Feed.reply
        if wait:
            time.sleep(wait)
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not Feed.trickle:
                self.wfile.write(body)
            for i in range(len(body) if Feed.trickle else 0):
                self.wfile.write(body[i:i + 1])
                self.wfile.flush()
                time.sleep(Feed.trickle)
        except OSError:          # the check gave up waiting (the timeout test) and closed the connection
            pass

    def log_message(self, *a):
        pass


def answer(obj, status: int = 200, wait: float = 0.0, trickle: float = 0.0):
    Feed.reply = (status, obj if isinstance(obj, bytes) else json.dumps(obj).encode(), wait)
    Feed.trickle = trickle


@pytest.fixture
def feed(monkeypatch):
    Feed.seen = []
    answer(release("v0.1.0"))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Feed)
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/releases/latest"
    monkeypatch.setenv(updates.FEED_ENV, url)
    yield url
    srv.shutdown()
    srv.server_close()


def lines() -> list[dict]:
    p = folder() / "logs" / "ledger.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.is_file() else []


# ---- where the feed is ------------------------------------------------------------------------------------------

def test_the_repository_is_named_once_in_pyproject_and_the_feed_is_githubs_latest_release(monkeypatch):
    monkeypatch.delenv(updates.FEED_ENV, raising=False)
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'Repository = "https://github.com/' in text
    owner_repo = updates.repository()
    assert owner_repo and owner_repo.count("/") == 1
    assert updates.feed_url() == f"https://api.github.com/repos/{owner_repo}/releases/latest"
    for p in (ROOT / "src" / "anora").rglob("*.py"):           # not written a second time in the code
        assert owner_repo not in p.read_text(encoding="utf-8"), p


def test_the_feed_is_overridden_or_turned_off_by_the_variable(monkeypatch):
    monkeypatch.setenv(updates.FEED_ENV, "http://127.0.0.1:9/feed")
    assert updates.feed_url() == "http://127.0.0.1:9/feed"
    monkeypatch.setenv(updates.FEED_ENV, "off")
    assert updates.feed_url() is None
    monkeypatch.setenv(updates.FEED_ENV, "http://example.org/feed")     # plain http only on this machine
    with pytest.raises(updates.UpdateError, match="https"):
        updates.feed_url()


# ---- the order of versions --------------------------------------------------------------------------------------

@pytest.mark.parametrize(("current", "tag", "newer"), [
    ("0.1.0-dev", "v0.1.0", True),         # a dev build is older than its release
    ("0.1.0", "v0.1.0", False),
    ("0.1.0", "0.1.0", False),
    ("0.2.0", "v0.1.9", False),
    ("0.1.0rc1", "v0.1.0", True),
    ("0.1.0.dev3", "v0.1.0rc1", True),     # dev < rc < final
    ("0.1.0rc2", "v0.1.0rc1", False),
    ("0.1.0", "v0.1.1rc1", True),
    ("1.0.0", "v0.10.0", False),           # numbers, not text
    ("0.9.0", "v0.10.0", True),
])
def test_versions_are_compared_in_pep_440_order(current, tag, newer):
    assert updates.is_newer(current, tag) is newer


def test_a_tag_that_is_not_a_version_is_said_so():
    with pytest.raises(updates.UpdateError, match="not a version"):
        updates.is_newer("0.1.0", "latest-build")


# ---- a check against the stub feed ------------------------------------------------------------------------------

def test_a_newer_release_is_found_and_written_in_the_ledger(feed, monkeypatch):
    monkeypatch.setattr(anora, "__version__", "0.1.0-dev")
    answer(release("v0.2.0"))
    got = updates.check(auto=False, now=NOW)
    assert got["current"] == "0.1.0-dev" and got["latest"] == "0.2.0" and got["newer"] is True
    assert got["url"] == "https://github.com/example/anora/releases/tag/v0.2.0"
    assert got["published"] == "2027-02-27" and got["host"] == "127.0.0.1"
    (line,) = lines()
    assert line["kind"] == "request" and line["host"] == "127.0.0.1" and line["method"] == "GET"
    assert line["status"] == 200 and line["sent"] == 0 and line["received"] > 0
    assert "Check for updates" in line["action"] and "0.2.0 is newer than this 0.1.0-dev" in line["action"]


def test_the_same_release_is_not_newer(feed, monkeypatch):
    monkeypatch.setattr(anora, "__version__", "0.1.0")
    answer(release("v0.1.0"))
    got = updates.check(auto=False, now=NOW)
    assert got["newer"] is False and got["latest"] == "0.1.0"
    (line,) = lines()
    assert "no newer version" in line["action"]


def test_an_older_release_is_not_newer(feed, monkeypatch):
    monkeypatch.setattr(anora, "__version__", "0.3.0")
    answer(release("v0.2.0"))
    assert updates.check(auto=False, now=NOW)["newer"] is False
    assert len(lines()) == 1


def test_the_request_holds_nothing_of_the_person(feed):
    updates.check(auto=False, now=NOW)
    (seen,) = Feed.seen
    assert seen["path"] == "/releases/latest"                               # no query
    h = {k.lower(): v for k, v in seen["headers"].items()}
    assert h["user-agent"] == updates.USER_AGENT == "anora-update-check"   # no version, system or name
    assert "cookie" not in h and "authorization" not in h


def test_no_network_is_said_in_plain_words_and_written(monkeypatch):
    with socket.socket() as s:                                              # a port nothing listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setenv(updates.FEED_ENV, f"http://127.0.0.1:{port}/releases/latest")
    with pytest.raises(updates.UpdateError, match=r"could not reach 127\.0\.0\.1: no network, or a proxy blocks it"):
        updates.check(auto=False, now=NOW)
    (line,) = lines()
    assert line["host"] == "127.0.0.1" and line["error"] == "ConnectError" and "status" not in line
    assert "no answer" in line["action"]


def test_a_refusal_is_said_with_its_status(feed):
    answer({"message": "API rate limit exceeded"}, status=403)
    with pytest.raises(updates.UpdateError, match="refused the check \\(HTTP 403\\)"):
        updates.check(auto=False, now=NOW)
    answer({"message": "Not Found"}, status=404)
    with pytest.raises(updates.UpdateError, match="no published release"):
        updates.check(auto=False, now=NOW)
    assert [x["status"] for x in lines()] == [403, 404]


def test_a_feed_that_does_not_answer_in_time_is_said_so(feed, monkeypatch):
    monkeypatch.setattr(updates, "TIMEOUT_S", 0.3)
    answer(release("v9.0.0"), wait=1.5)
    with pytest.raises(updates.UpdateError, match="did not answer within"):
        updates.check(auto=False, now=NOW)
    (line,) = lines()
    assert line["error"] == "ReadTimeout"


def test_a_feed_that_trickles_its_answer_is_stopped_at_the_limit_for_the_whole_answer(feed, monkeypatch):
    monkeypatch.setattr(updates, "TIMEOUT_S", 0.6)
    answer(release("v9.0.0"), trickle=0.05)                 # each byte within the limit, the whole answer not
    start = time.monotonic()
    with pytest.raises(updates.UpdateError, match="did not answer within 0.6 seconds"):
        updates.check(auto=False, now=NOW)
    assert time.monotonic() - start < 1.5
    (line,) = lines()
    assert line["error"] == "ReadTimeout" and "no answer" in line["action"]


def test_an_answer_longer_than_the_limit_is_not_read_to_its_end(feed, monkeypatch):
    monkeypatch.setattr(updates, "MAX_BYTES", 200)
    answer(release("v9.0.0", body="x" * 200_000))
    with pytest.raises(updates.UpdateError, match="not a release Anora can read"):
        updates.check(auto=False, now=NOW)
    (line,) = lines()
    assert line["status"] == 200 and line["received"] <= 200 + 65536 and "not a release" in line["action"]


@pytest.mark.parametrize("body", [b"not json", b"[1, 2]", json.dumps({"name": "no tag"}).encode(),
                                  json.dumps(release("v1.0.0", html_url="javascript:alert(1)")).encode()])
def test_an_answer_that_is_not_a_release_is_said_so(feed, body):
    answer(body)
    with pytest.raises(updates.UpdateError, match="not a release Anora can read"):
        updates.check(auto=False, now=NOW)
    (line,) = lines()
    assert line["status"] == 200 and "not a release" in line["action"]


# ---- the automatic check's setting ------------------------------------------------------------------------------

def test_the_setting_starts_not_asked_and_behaves_as_off(feed):
    assert updates.state(now=NOW)["auto"] == "ask"
    with pytest.raises(updates.NotAllowed, match="off"):
        updates.check(auto=True, now=NOW)
    assert Feed.seen == [] and lines() == []                                # nothing asked, nothing written
    assert not (folder() / updates.FILE).exists() or "auto" not in json.loads((folder() / updates.FILE).read_text())


def test_on_and_off_are_kept_in_the_settings_folder_with_a_grant_line(feed):
    updates.set_auto("on", "a test")
    assert json.loads((folder() / updates.FILE).read_text())["auto"] == "on"
    assert updates.state(now=NOW)["auto"] == "on"
    updates.set_auto("off", "a test")
    assert updates.state(now=NOW)["auto"] == "off"
    updates.set_auto("off", "a test")                                       # no change, no line
    assert [(x["kind"], x["host"], x["on"]) for x in lines()] == [("grant", "127.0.0.1", True),
                                                                   ("grant", "127.0.0.1", False)]
    with pytest.raises(ValueError):
        updates.set_auto("ask", "a test")                                   # once answered, never "not asked" again
    assert updates.FILE in [p.name for p in userstate.written(folder())]   # Remove Anora's settings takes it
    nsh = (ROOT / "desktop" / "src-tauri" / "windows" / "hooks.nsh").read_text(encoding="utf-8")
    assert f'Delete "${{FOLDER}}\\{updates.FILE}"' in nsh                    # and so does the Windows uninstaller


def test_the_automatic_check_runs_at_most_once_a_day(feed):
    updates.set_auto("on", "a test")
    answer(release("v99.0.0"))
    first = updates.check(auto=True, now=NOW)
    assert first["newer"] is True and "daily automatic" in lines()[-1]["action"]
    assert updates.check(auto=True, now=NOW + timedelta(hours=23)) == {"checked": False,
                                                                        "next": "2027-03-02T09:30:00Z"}
    assert len(Feed.seen) == 1 and len(lines()) == 2                        # the grant and one request
    assert updates.check(auto=True, now=NOW + timedelta(hours=24, minutes=1))["checked"] is True
    assert len(Feed.seen) == 2
    updates.check(auto=False, now=NOW + timedelta(hours=24, minutes=2))    # a check asked for is never held back
    assert len(Feed.seen) == 3


def test_a_failed_automatic_check_also_waits_a_day(monkeypatch):
    monkeypatch.setenv(updates.FEED_ENV, "http://127.0.0.1:9/releases/latest")
    updates.set_auto("on", "a test")
    with pytest.raises(updates.UpdateError):
        updates.check(auto=True, now=NOW)
    assert updates.check(auto=True, now=NOW + timedelta(hours=1))["checked"] is False


def test_the_question_is_asked_on_a_later_day_and_never_after_an_answer(feed):
    assert updates.state(now=NOW)["ask"] is False                           # the first launch: never asked
    assert updates.state(now=NOW + timedelta(hours=3))["ask"] is False      # the same day
    assert updates.state(now=NOW + timedelta(days=1))["ask"] is True        # a later launch
    updates.set_auto("off", "the question")
    assert updates.state(now=NOW + timedelta(days=2))["ask"] is False
    updates.set_auto("on", "Settings")
    assert updates.state(now=NOW + timedelta(days=3))["ask"] is False


def test_the_question_waits_a_whole_day_not_a_change_of_date_in_utc(feed):
    late = datetime(2027, 3, 1, 23, 50, tzinfo=UTC)                   # 15:50 in California, 04:50 in Pakistan
    assert updates.state(now=late)["ask"] is False
    assert updates.state(now=late + timedelta(minutes=15))["ask"] is False   # a reload in the first session
    assert updates.state(now=late + timedelta(hours=23))["ask"] is False
    assert updates.state(now=late + timedelta(hours=24))["ask"] is True


def test_the_desktop_app_is_told_apart_so_it_is_not_given_the_uv_command(feed, monkeypatch):
    import importlib.util
    import sys
    monkeypatch.setenv(updates.DESKTOP_ENV, "")                       # put back as it was after the test
    assert updates.state(now=NOW)["door"] == "package"
    spec = importlib.util.spec_from_file_location("anora_sidecar", ROOT / "desktop" / "sidecar" / "anora_sidecar.py")
    sidecar = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sidecar)
    import anora.cli
    monkeypatch.setattr(anora.cli, "main", lambda argv: 0)
    monkeypatch.setattr(sys, "stdin", None)                            # no input to watch
    assert sidecar.main(["--port", "8750"]) == 0                       # the desktop app's sidecar says so
    assert updates.state(now=NOW)["door"] == "desktop"


def test_turned_off_on_this_computer_nothing_is_asked(monkeypatch):
    monkeypatch.setenv(updates.FEED_ENV, "off")
    updates.state(now=NOW)
    got = updates.state(now=NOW + timedelta(days=1))
    assert got["ask"] is False and got["host"] is None and "ANORA_UPDATE_FEED" in got["off"]
    with pytest.raises(updates.NotAllowed, match="ANORA_UPDATE_FEED"):
        updates.check(auto=False, now=NOW)
    assert lines() == []


# ---- the routes --------------------------------------------------------------------------------------------------

@pytest.fixture
def client(feed):
    app = FastAPI()
    add_update_routes(app)
    with TestClient(WriteGuard(app), base_url="http://127.0.0.1:8750") as c:
        yield c


def test_the_routes_check_and_keep_the_setting(client, monkeypatch):
    monkeypatch.setattr(anora, "__version__", "0.1.0-dev")
    got = client.get("/api/updates").json()
    assert got["auto"] == "ask" and got["ask"] is False and got["current"] == "0.1.0-dev" and got["host"] == "127.0.0.1"
    assert client.post("/api/updates/check", json={"auto": False}).status_code == 403          # no X-Anora
    answer(release("v0.2.0"))
    r = client.post("/api/updates/check", json={"auto": False}, headers=W)
    assert r.status_code == 200 and r.json()["newer"] is True
    r = client.post("/api/updates/check", json={"auto": True}, headers=W)
    assert r.status_code == 409 and "off" in r.json()["detail"]
    assert client.put("/api/updates", json={"auto": "maybe"}, headers=W).status_code == 422
    assert client.put("/api/updates", json={"auto": "on"}, headers=W).json()["auto"] == "on"
    assert client.post("/api/updates/check", json={"auto": True}, headers=W).json()["newer"] is True
    assert client.post("/api/updates/check", json={"auto": True}, headers=W).json()["checked"] is False
    answer(b"nope")
    r = client.post("/api/updates/check", json={"auto": False}, headers=W)
    assert r.status_code == 502 and "not a release Anora can read" in r.json()["detail"]
    assert sum(1 for x in lines() if x["kind"] == "request") == 3


def test_the_routes_are_settings_writes_and_their_words_are_masked():
    from anora import report
    assert "/api/updates" in SETTINGS_WRITES and "/api/updates/check" in SETTINGS_WRITES     # a read-only project too
    assert "updates" in report.ROUTE_WORDS


def test_the_app_serves_them(tmp_path):
    from test_frame import TEST_RES, boundary_set
    from test_ledger import INDEX

    from anora.frame.build import build_frame
    from anora.frame.io import write_frame
    from anora.server.app import create_app
    frame = write_frame(build_frame(boundary_set("equator"), h3_res=TEST_RES), tmp_path / "frame")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(INDEX, encoding="utf-8")
    with TestClient(create_app(frame, web_dist=dist), base_url="http://127.0.0.1:8750") as c:
        assert c.get("/api/updates").json()["auto"] == "ask"
        assert ledger.read() == []                                          # opening asks nothing
