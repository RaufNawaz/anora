"""The network ledger and the Content-Security-Policy (PLAN_1_0 0.3, decision 11; anora.ledger,
anora.server.ledger_routes): every request Anora makes or permits is a line in the settings folder, with host, time,
bytes and the action, and nothing of a project; anora.fetch and the AI connector write theirs; every served page
carries a CSP whose connect-src and img-src name no host but the page's own until the person opts into OpenFreeMap,
and follow that choice both ways; Stata and R reruns are "may use the network" lines; R's packages are installed only
after a yes, from a list of two, as a ledger line. No network: HTTP is replaced, R is a fake Rscript."""
from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from test_fetch import BODY, URL, FakeResponse, calls  # noqa: F401 - calls is the fixture replacing HTTP
from test_frame import TEST_RES, boundary_set, sea_cell

from anora import fetch, ledger
from anora.ai import providers as pv
from anora.ai.settings import folder
from anora.codegen import runlocal
from anora.frame.build import build_frame
from anora.frame.io import write_frame
from anora.server.app import create_app

BASE = "http://127.0.0.1:8750"
BOOT = "\n      document.documentElement.setAttribute('data-theme', 'light');\n    "
INDEX = f"<!doctype html><html><head><script>{BOOT}</script></head><body><div id=root></div></body></html>"


def lines() -> list[dict]:
    p = folder() / "logs" / "ledger.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.is_file() else []


# ---- the file -----------------------------------------------------------------------------------------------------

def test_a_line_has_host_time_bytes_and_action_and_lives_in_the_settings_folder():
    ledger.request("GET", "https://data.example.org/files/my_study_secret.csv?q=welfare", "a test", status=200,
                   sent=0, received=12)
    p = folder() / "logs" / "ledger.jsonl"
    assert p.is_file()
    (line,) = lines()
    assert line["kind"] == "request" and line["host"] == "data.example.org" and line["method"] == "GET"
    assert line["status"] == 200 and line["sent"] == 0 and line["received"] == 12 and line["action"] == "a test"
    assert line["t"].endswith("Z") and len(line["t"]) == 20
    text = p.read_text(encoding="utf-8")
    assert "secret" not in text and "welfare" not in text and "/files" not in text     # the host, nothing else


def test_record_refuses_fields_and_hosts_that_are_not_its_own():
    with pytest.raises(ValueError):
        ledger.record("request", "x", path="/a/b")
    with pytest.raises(ValueError):
        ledger.record("request", "x", host="https://example.org/a")
    with pytest.raises(ValueError):
        ledger.record("gossip", "x")
    assert lines() == []


def test_read_is_newest_first_and_survives_a_bad_line():
    ledger.record("may", "first")
    (folder() / "logs" / "ledger.jsonl").open("a").write("not json\n")
    ledger.record("may", "second")
    assert [x["action"] for x in ledger.read()] == ["second", "first"]


def test_an_unwritable_ledger_never_stops_the_request(monkeypatch, tmp_path):
    blocker = tmp_path / "a-file"
    blocker.write_text("")
    monkeypatch.setenv("ANORA_SETTINGS_DIR", str(blocker))     # a file where the folder should be
    assert ledger.record("may", "x") is None


# ---- anora.fetch --------------------------------------------------------------------------------------------------

def test_fetch_writes_a_line_per_request(tmp_path, calls):  # noqa: F811 - the fixture
    calls.respond = lambda method, url: (FakeResponse(200, b"", json_body={"ok": 1}) if "api" in url
                                         else FakeResponse(200, BODY))
    with ledger.because("anora new: boundaries"):
        fetch.download(URL, tmp_path / "thing.gpkg")
    fetch.get_json("https://api.example.org/action?id=my-dataset")
    fetch.head(URL)
    fetch.download(URL, tmp_path / "thing.gpkg")          # reused: no request, no line
    got = lines()
    assert [(x["method"], x["host"]) for x in got] == [("GET", "data.example.org"), ("GET", "api.example.org"),
                                                       ("HEAD", "data.example.org")]
    assert got[0]["received"] == len(BODY) and got[0]["status"] == 200 and got[0]["action"] == "anora new: boundaries"
    assert got[1]["action"] == "an API lookup (anora.fetch)" and got[2]["action"] == "a size check (anora.fetch)"
    assert "my-dataset" not in json.dumps(got)


def test_fetch_writes_failed_attempts_too(tmp_path, calls):  # noqa: F811
    import requests

    def refuse(method, url):
        raise requests.exceptions.ConnectionError("no route")
    calls.respond = refuse
    with pytest.raises(fetch.FetchError):
        fetch.download(URL, tmp_path / "thing.gpkg")
    got = lines()
    assert len(got) == fetch.MAX_RETRIES + 1
    assert all(x["host"] == "data.example.org" and x["error"] == "ConnectionError" and "status" not in x for x in got)


# ---- the AI connector ---------------------------------------------------------------------------------------------

def test_ai_requests_are_lines_without_the_prompt_or_the_key():
    def handle(req: httpx.Request):
        if req.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "m1"}]})
        return httpx.Response(200, json={"content": [{"type": "text", "text": "Five districts."}], "stop_reason": "end_turn"})
    cfg = {"provider": "anthropic", "model": "m", "base_url": "https://api.anthropic.com", "key": "sk-secret-123"}
    p = pv.make(cfg, transport=httpx.MockTransport(handle))
    p.chat("system words", [{"role": "user", "text": "Which districts have welfare below 3?"}], [])
    p.models()
    got = lines()
    assert [(x["method"], x["host"], x["action"]) for x in got] == [
        ("POST", "api.anthropic.com", "AI: a model turn"), ("GET", "api.anthropic.com", "AI: the list of models")]
    assert got[0]["sent"] > 0 and got[0]["received"] > 0 and got[0]["status"] == 200
    text = (folder() / "logs" / "ledger.jsonl").read_text()
    for private in ("welfare", "districts", "system words", "sk-secret", "/v1/messages", "Five"):
        assert private not in text


def test_an_ai_request_that_fails_is_a_line():
    def handle(req):
        raise httpx.ConnectError("refused")
    cfg = {"provider": "openai", "model": "m", "base_url": "https://llm.example.org/v1", "key": None}
    with pytest.raises(pv.ProviderError):
        pv.make(cfg, transport=httpx.MockTransport(handle)).models()
    (line,) = lines()
    assert line["host"] == "llm.example.org" and line["error"] == "ConnectError"


# ---- the server: the CSP and the routes ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def frame_dir(tmp_path_factory):
    f = build_frame(boundary_set("equator"), h3_res=TEST_RES, extra_cells=[sea_cell("equator")])
    return write_frame(f, tmp_path_factory.mktemp("frame"))


@pytest.fixture
def client(frame_dir, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(INDEX, encoding="utf-8")
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as c:
        yield c


def policy(r) -> dict[str, list[str]]:
    out = {}
    for part in r.headers["content-security-policy"].split(";"):
        name, *values = part.split()
        out[name] = values
    return out


W = {"X-Anora": "1"}


def test_every_served_page_carries_the_policy_and_no_host_without_a_grant(client):
    for path in ("/", "/api/project", "/api/ledger"):
        r = client.get(path)
        assert r.status_code == 200, path
        p = policy(r)
        assert p["default-src"] == ["'self'"]
        assert p["connect-src"] == ["'self'"]
        assert p["img-src"] == ["'self'", "data:", "blob:"]
        assert p["worker-src"] == ["'self'", "blob:"] and p["object-src"] == ["'none'"]
        assert not any("openfreemap" in v for vs in p.values() for v in vs)
    # The page's inline settings script is allowed by its hash, and nothing else inline.
    digest = base64.b64encode(hashlib.sha256(BOOT.encode()).digest()).decode()
    assert policy(client.get("/"))["script-src"] == ["'self'", f"'sha256-{digest}'"]
    assert client.get("/", headers={"If-None-Match": client.get("/").headers["etag"]}).status_code == 304
    r304 = client.get("/", headers={"If-None-Match": client.get("/").headers["etag"]})
    assert policy(r304)["script-src"] == ["'self'", f"'sha256-{digest}'"]     # a revalidated page keeps its script


def test_the_policy_follows_the_openfreemap_choice_on_and_off(client):
    assert client.get("/api/network").json() == {"grants": {"openfreemap": False}, "hosts": []}
    r = client.put("/api/network", json={"openfreemap": True}, headers=W)
    assert r.status_code == 200 and r.json()["grants"] == {"openfreemap": True}
    assert client.get("/api/network").json()["hosts"] == ["tiles.openfreemap.org"]
    p = policy(client.get("/"))
    assert p["connect-src"] == ["'self'", "https://tiles.openfreemap.org"]
    assert p["img-src"] == ["'self'", "data:", "blob:", "https://tiles.openfreemap.org"]
    assert json.loads((folder() / "network.json").read_text()) == {"openfreemap": True}
    client.put("/api/network", json={"openfreemap": False}, headers=W)
    p = policy(client.get("/"))
    assert p["connect-src"] == ["'self'"] and "https://tiles.openfreemap.org" not in p["img-src"]
    grants = [x for x in lines() if x["kind"] == "grant"]
    assert [(x["host"], x["on"]) for x in grants] == [("tiles.openfreemap.org", True), ("tiles.openfreemap.org", False)]
    assert all(x["action"] == "Settings: Basemap, OpenFreeMap" for x in grants)


def test_a_grant_needs_the_page_and_a_known_name(client):
    assert client.put("/api/network", json={"openfreemap": True}).status_code == 403            # no X-Anora
    assert client.put("/api/network", json={"openfreemap": True}, headers={**W, "Origin": "https://evil.example"}).status_code == 403
    assert client.put("/api/network", json={"anything.example": True}, headers=W).status_code == 422
    assert client.put("/api/network", json={"openfreemap": "yes"}, headers=W).status_code == 422
    assert ledger.grants() == {"openfreemap": False}


def test_the_ledger_route_lists_lines_opt_ins_and_what_may_use_the_network(client):
    ledger.request("GET", "https://a.example.org/x", "a test", status=200, sent=0, received=1)
    body = client.get("/api/ledger").json()
    assert body["lines"][0]["host"] == "a.example.org"
    assert body["opt_ins"]["openfreemap"]["hosts"] == ["tiles.openfreemap.org"]
    assert [m["program"] for m in body["may"]] == ["Stata", "R"]
    assert body["path"].endswith("ledger.jsonl")


def test_the_page_reports_what_it_fetched_and_what_its_policy_blocked(client):
    r = client.post("/api/ledger", json={"kind": "page", "host": "tiles.openfreemap.org", "n": 12, "received": 4096},
                    headers=W)
    assert r.status_code == 200
    client.post("/api/ledger", json={"kind": "blocked", "host": "example.org", "directive": "connect-src"}, headers=W)
    page, blocked = lines()
    assert page == {**page, "kind": "page", "host": "tiles.openfreemap.org", "n": 12, "received": 4096,
                    "action": "requests the page made (counted by the page)"}
    assert blocked["kind"] == "blocked" and blocked["host"] == "example.org"
    assert blocked["action"] == "refused by the page's Content-Security-Policy (connect-src)"
    for bad in ({"kind": "grant", "host": "x.org"}, {"kind": "page", "host": "https://x.org/a"},
                {"kind": "page", "host": "x.org", "n": -1}, {"kind": "blocked", "host": "x.org", "directive": "a b"},
                {"kind": "page", "host": "x.org", "action": "free words"}):
        assert client.post("/api/ledger", json=bad, headers=W).status_code == 422, bad
    assert len(lines()) == 2


# ---- R and Stata: "may use the network", and an install only after a yes ------------------------------------------

FAKE = """#!{python}
import json, sys
with open({calls!r}, "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
args = sys.argv[1:]
if args[:1] == ["-e"] and "install.packages" in args[1]:
    print("ANORA_REPOS https://cloud.r-project.org")
    open({done!r}, "w").write("1")
elif args[:1] == ["-e"] and "requireNamespace" in args[1]:
    import os
    if not os.path.exists({done!r}):
        print("sandwich")
        print("lmtest")
"""


@pytest.fixture
def fake_r(tmp_path, monkeypatch):
    if sys.platform == "win32":
        pytest.skip("the fake Rscript is a POSIX script")
    seen, done = tmp_path / "calls.jsonl", tmp_path / "installed"
    exe = tmp_path / "bin" / "Rscript"
    exe.parent.mkdir()
    exe.write_text(FAKE.format(python=sys.executable, calls=str(seen), done=str(done)))
    exe.chmod(0o755)
    monkeypatch.setenv("ANORA_RSCRIPT", str(exe))
    runlocal.r_missing.cache_clear()
    yield exe, lambda: [json.loads(x) for x in seen.read_text().splitlines()] if seen.is_file() else []
    runlocal.r_missing.cache_clear()


def test_r_install_is_two_packages_after_a_yes_and_a_ledger_line(fake_r):
    exe, seen = fake_r
    assert runlocal.r_missing(str(exe), ("sandwich", "lmtest")) == ("sandwich", "lmtest")
    with pytest.raises(ValueError):
        runlocal.r_install(str(exe), ["sandwich", "evilpkg"])
    assert not any("install.packages" in " ".join(a) for a in seen())
    got = runlocal.r_install(str(exe), ["sandwich", "lmtest"])
    assert got["missing"] == []                         # asked of R again, not remembered from before
    (args,) = [a for a in seen() if "install.packages" in " ".join(a)]
    assert 'pk <- c("sandwich", "lmtest")' in args[1] and "install.packages(pk, " in args[1]
    (line,) = [x for x in lines() if x["kind"] == "install"]
    assert line["host"] == "cloud.r-project.org" and line["action"] == "R: install.packages for sandwich, lmtest, after a yes"


def test_the_install_route_asks_nothing_else_of_r(client, fake_r):
    _, seen = fake_r
    assert client.post("/api/tools/r/install", json={"packages": ["sandwich", "lmtest"]}).status_code == 403
    assert client.post("/api/tools/r/install", json={"packages": ["ggplot2"]}, headers=W).status_code == 422
    assert not any("install.packages" in " ".join(a) for a in seen())
    r = client.post("/api/tools/r/install", json={"packages": ["sandwich", "lmtest"]}, headers=W)
    assert r.status_code == 200 and r.json()["missing"] == []


def test_a_rerun_in_r_is_a_may_use_the_network_line(fake_r, tmp_path, monkeypatch):
    exe, _ = fake_r
    (tmp_path / "installed").write_text("1")            # both packages present: the script starts
    monkeypatch.setattr(runlocal, "r_code", lambda ctx, e: "library(sandwich)\nx <- 1\n")
    entry = {"id": "rn-3", "spec": {"se": "hc1"}, "terms": [], "n": 1}
    runlocal.run_r(entry, None, tmp_path / "work", rscript=Path(exe))
    (line,) = [x for x in lines() if x["kind"] == "may"]
    assert line["action"] == "R: a rerun of a logged test" and "host" not in line
    assert "rn-3" not in json.dumps(line)


# ---- review findings: hosts the regex refused, a race, a broken download, a read-only project, a timeout ----------

def test_a_host_name_the_request_used_is_never_an_error():
    for url, host in (("http://ollama_box:11434/v1/models", "ollama_box"), ("https://bücher.example/x", "xn--bcher-kva.example"),
                      ("https://example.org./x", "example.org"), ("http://[::1]:8080/x", "::1")):
        line = ledger.request("GET", url, "a test", status=200)
        assert line is not None and line["host"] == host, url
    # A page's report is still held to a plain host name.
    assert not ledger.is_host("https://example.org/a") and not ledger.is_host("a b")


def test_an_ai_connector_at_a_compose_service_name_lists_its_models():
    def handle(req):
        return httpx.Response(200, json={"data": [{"id": "m1"}]})
    cfg = {"provider": "openai", "model": "m", "base_url": "http://ollama_box:11434/v1", "key": None}
    assert pv.make(cfg, transport=httpx.MockTransport(handle)).models() == ["m1"]
    (line,) = lines()
    assert line["host"] == "ollama_box" and line["status"] == 200


def test_grants_from_many_threads_never_fail_and_leave_a_whole_file():
    import threading
    errors = []

    def flip(on):
        try:
            for _ in range(40):
                ledger.grant("openfreemap", on, "t")
        except Exception as e:  # noqa: BLE001 - any error is the failure
            errors.append(e)
    threads = [threading.Thread(target=flip, args=(i % 2 == 0,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert json.loads((folder() / "network.json").read_text()) in ({"openfreemap": True}, {"openfreemap": False})
    assert not list(folder().glob("*.tmp"))


def test_a_download_that_breaks_off_is_a_line_with_its_error(tmp_path, calls):  # noqa: F811
    import requests

    class Broken(FakeResponse):
        def iter_content(self, chunk_size=1024):
            yield BODY[:10]
            raise requests.exceptions.ChunkedEncodingError("connection reset")
    calls.respond = lambda method, url: Broken(200, BODY)
    with pytest.raises(fetch.FetchError):
        fetch.download(URL, tmp_path / "thing.gpkg")
    (line,) = lines()
    assert line["status"] == 200 and line["error"] == "ChunkedEncodingError" and line["received"] == 10


def test_a_read_only_project_still_takes_the_settings_folders_writes():
    from anora.server.app import WriteGuard
    guard = WriteGuard(None, read_only="saved by a newer Anora: opened read-only")

    def scope(path):
        return {"path": path, "headers": [(b"x-anora", b"1"), (b"content-length", b"2")], "server": ("127.0.0.1", 8750)}
    assert guard.refusal(scope("/api/ledger")) is None
    assert guard.refusal(scope("/api/network")) is None
    assert guard.refusal(scope("/api/datasets/pop/retire"))[0] == 409


SLOW = """#!{python}
import sys, time
print("ANORA_REPOS https://cran.example.org", flush=True)
time.sleep(30)
"""


def test_an_install_that_runs_out_of_time_is_still_a_ledger_line(tmp_path):
    if sys.platform == "win32":
        pytest.skip("the fake Rscript is a POSIX script")
    import subprocess
    exe = tmp_path / "Rscript"
    exe.write_text(SLOW.format(python=sys.executable))
    exe.chmod(0o755)
    with pytest.raises(subprocess.TimeoutExpired):
        runlocal.r_install(str(exe), ["sandwich"], timeout=1.5)
    (line,) = [x for x in lines() if x["kind"] == "install"]
    assert line["host"] == "cran.example.org"


def test_scripts_run_from_the_code_view_and_by_anora_verify_may_use_the_network(fake_r, tmp_path):
    from anora.export import verify
    from anora.workbench import run as wr
    exe, _ = fake_r
    (tmp_path / "installed").write_text("1")
    wr._execute(tmp_path, "r", "code/clean.R", "x <- 1\n")
    script = tmp_path / "anora_test_1.R"
    script.write_text("library(sandwich)\nx <- 1\n")
    verify.run_script(script, {"id": "rn-1", "spec": {"se": "hc1"}, "terms": [], "n": 1}, "r", exe, 60)
    got = [x for x in lines() if x["kind"] == "may"]
    assert [x["action"] for x in got] == ["R: a script run from the Code view", "R: a script run by anora verify"]
    assert "clean" not in json.dumps(got) and "rn-1" not in json.dumps(got)
