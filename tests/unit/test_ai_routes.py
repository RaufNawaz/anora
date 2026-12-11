"""The AI's endpoints (anora.server.ai_routes): connect, the notice, a message answered in the background, a grant
asked and given, the grants list and its switch, disconnect; the key never sent back; every write refused without
X-Anora: 1 or from another Origin."""
from __future__ import annotations

import json
import shutil
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from test_ai_loop import KEY, Fake, call, say
from test_server_analysis import BASE, W, make

from anora.ai import settings as st
from anora.server.app import create_app

WRITES = ["connect", "disconnect", "notice", "models", "message", "answer", "revoke", "clear"]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("ai_routes"))


@pytest.fixture
def client(built, tmp_path, monkeypatch):
    """(client, fake provider, project folder), nothing connected yet."""
    root = tmp_path / "p"
    shutil.copytree(built, root)
    monkeypatch.setenv(st.ENV_DIR, str(tmp_path / "settings"))
    for v in st.ENV_KEYS.values():
        monkeypatch.delenv(v, raising=False)
    app = create_app(root, web_dist=tmp_path)
    fake = Fake()
    app.state.ai.transport = fake.transport
    with TestClient(app, base_url=BASE) as c:
        yield c, fake, root


def settle(c) -> dict:
    """GET /api/ai once the conversation is no longer busy."""
    for _ in range(500):
        s = c.get("/api/ai").json()
        if not s["busy"]:
            return s
        time.sleep(0.02)
    raise AssertionError("the AI stayed busy")


def test_off_until_connected(client):
    c, fake, _ = client
    s = c.get("/api/ai").json()
    assert s["connection"] is None and s["steps"] == [] and [p["key"] for p in s["providers"]] == ["anthropic", "openai"]
    assert s["kinds"]["7"]["scopes"] == ["once"] and s["kinds"]["8"]["scopes"] == ["once", "session"]
    assert c.post("/api/ai/message", headers=W, json={"text": "hi"}).status_code == 409
    assert c.post("/api/ai/models", headers=W).status_code == 409 and fake.sent == []


def test_a_conversation_through_the_routes(client):
    c, fake, root = client
    r = c.post("/api/ai/connect", headers=W, json={"provider": "openai", "model": "m1", "base_url": "http://localhost:9/v1",
                                                   "key": KEY})
    assert r.status_code == 200 and KEY not in r.text
    con = r.json()["connection"]
    assert con["key_from"] == "file" and con["noticed"] is False and "localhost:9" in con["notice"]
    assert c.post("/api/ai/message", headers=W, json={"text": "hi"}).status_code == 409        # the notice first
    assert c.post("/api/ai/notice", headers=W).json()["connection"]["noticed"] is True
    fake.replies = [{"object": "list", "data": [{"id": "m1"}, {"id": "m2"}]}]
    assert c.post("/api/ai/models", headers=W).json() == {"models": ["m1", "m2"]}

    fake.replies = [call("variables", {}), say("There are five.")]
    assert c.post("/api/ai/message", headers=W, json={"text": "What is there?"}).status_code == 202
    s = settle(c)
    assert s["pending"]["tool"] == "variables" and s["pending"]["text"].startswith("Structure")
    assert c.post("/api/ai/answer", headers=W, json={"choice": "forever"}).status_code == 422
    assert c.post("/api/ai/answer", headers=W, json={"choice": "always"}).status_code == 202
    s = settle(c)
    assert s["pending"] is None and s["steps"][-1]["text"] == "There are five."
    assert s["grants"] == [{"kind": 1, "dataset": None, "scope": "always", "text": s["kinds"]["1"]["text"]}]
    assert c.post("/api/ai/answer", headers=W, json={"choice": "once"}).status_code == 409      # nothing pending
    assert c.post("/api/ai/revoke", headers=W, json={"kind": 1}).json()["grants"] == []
    assert c.post("/api/ai/revoke", headers=W, json={"kind": 12}).status_code == 422
    assert c.post("/api/ai/clear", headers=W).json()["steps"] == []

    c.app.state.ai.transport = httpx.MockTransport(lambda req: httpx.Response(503, json={"error": {"message": "busy"}}))
    c.post("/api/ai/message", headers=W, json={"text": "again"})
    assert "503" in settle(c)["steps"][-1]["text"]

    assert KEY not in c.get("/api/ai").text
    assert c.post("/api/ai/disconnect", headers=W).json()["connection"] is None and st.load() is None
    for f in root.rglob("*"):
        assert not f.is_file() or KEY.encode() not in f.read_bytes(), f
    assert json.loads((root / "analyses" / "ai.jsonl").read_text(encoding="utf-8").splitlines()[0])["tool"] == "variables"


def test_bad_connections(client):
    c = client[0]
    assert c.post("/api/ai/connect", headers=W, json={"provider": "x", "model": "m"}).status_code == 422
    assert c.post("/api/ai/connect", headers=W, json=["openai"]).status_code == 422


def test_the_key_is_never_stored_inside_the_project(client, monkeypatch):
    c, _, root = client
    monkeypatch.setenv(st.ENV_DIR, str(root / "settings"))
    r = c.post("/api/ai/connect", headers=W, json={"provider": "openai", "model": "m", "key": KEY})
    assert r.status_code == 409 and not (root / "settings").exists()


@pytest.mark.parametrize("name", WRITES)
def test_every_write_is_guarded(client, name):
    c = client[0]
    assert c.post(f"/api/ai/{name}", json={}).status_code == 403
    assert c.post(f"/api/ai/{name}", json={}, headers={**W, "Origin": "http://evil.example"}).status_code == 403
    assert c.get(f"/api/ai/{name}").status_code in (404, 405)        # never a GET


def test_a_frame_folder_has_no_ai(tmp_path):
    from test_server_analysis import sp
    sp.build(tmp_path / "f")
    with TestClient(create_app(tmp_path / "f" / "build" / "frame", web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/ai").status_code == 404
