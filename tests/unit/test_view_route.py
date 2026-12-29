"""The column drawn on the map, kept per project (SPEC_SETTINGS Call 7, Rauf, 27 December 2026; anora.server.view_routes):
build/view.json holds {"v": 1, "layer": {"key", "column"} or null}, read and written through GET and PUT /api/view; a
column the project does not have (any more) is dropped, never stored or answered; never in the log, never in git."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from test_server import BASE, make_project
from test_server_data import W, _imported

from anora.project import GITIGNORE_TEXT
from anora.server.app import create_app
from anora.server.view_routes import VIEW_FILE


@pytest.fixture(scope="module")
def frame_dir(tmp_path_factory):
    from test_frame import TEST_RES, boundary_set

    from anora.frame.build import build_frame
    from anora.frame.io import write_frame
    return write_frame(build_frame(boundary_set("equator"), h3_res=TEST_RES), tmp_path_factory.mktemp("frame"))


@pytest.fixture
def setup(frame_dir, tmp_path):
    p = make_project(tmp_path / "p", frame_dir)
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        _imported(p, c)
        yield p, c


def test_nothing_stored_answers_no_layer(setup):
    p, c = setup
    assert c.get("/api/view").json() == {"layer": None, "stored": False}
    assert not (p.build_dir / VIEW_FILE).exists()


def test_a_column_put_is_kept_in_build_and_answered_on_any_server(setup, frame_dir, tmp_path):
    p, c = setup
    log = (p.folder / "analyses" / "log.jsonl")
    before = log.read_bytes() if log.is_file() else b""
    r = c.put("/api/view", headers=W, json={"layer": {"key": "pop", "column": "pop"}})
    assert r.status_code == 200 and r.json() == {"layer": {"key": "pop", "column": "pop"}, "stored": True}
    assert json.loads((p.build_dir / VIEW_FILE).read_text(encoding="utf-8")) == {
        "v": 1, "layer": {"key": "pop", "column": "pop"}}
    assert (log.read_bytes() if log.is_file() else b"") == before                    # never the log
    assert GITIGNORE_TEXT.startswith("build/\n") and (p.build_dir / VIEW_FILE).parent == p.folder / "build"   # never git
    # another server on the project (another port, or under the launcher) answers the same column
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url="http://127.0.0.1:8751") as other:
        assert other.get("/api/view").json()["layer"] == {"key": "pop", "column": "pop"}
    assert c.put("/api/view", headers=W, json={"layer": None}).json() == {"layer": None, "stored": True}
    assert c.get("/api/view").json() == {"layer": None, "stored": True}


def test_an_unknown_column_or_dataset_is_dropped(setup):
    p, c = setup
    for bad in ({"key": "pop", "column": "nope"}, {"key": "nope", "column": "pop"}, {"key": "../x", "column": "pop"},
                {"key": "pop"}, "pop", 3):
        r = c.put("/api/view", headers=W, json={"layer": bad})
        assert r.status_code == 200 and r.json()["layer"] is None, bad
    assert c.put("/api/view", headers=W, json={"layer": {"key": "pop", "column": "pop", "x": 1}}).json()["layer"] == {
        "key": "pop", "column": "pop"}                                                  # other fields dropped
    assert c.put("/api/view", headers=W, json=["layer"]).status_code == 422
    # a file whose column is gone (or hand-edited) is answered without it
    (p.build_dir / VIEW_FILE).write_text('{"v": 1, "layer": {"key": "pop", "column": "gone"}}', encoding="utf-8")
    assert c.get("/api/view").json() == {"layer": None, "stored": True}
    (p.build_dir / VIEW_FILE).write_text("not json", encoding="utf-8")
    assert c.get("/api/view").json() == {"layer": None, "stored": True}
    assert c.put("/api/view", headers=W, json={"layer": {"key": "pop", "column": "pop"}}).status_code == 200


def test_a_change_needs_the_write_guard(setup):
    _, c = setup
    assert c.put("/api/view", json={"layer": None}).status_code == 403


def test_a_frame_folder_keeps_no_view(frame_dir, tmp_path):
    with TestClient(create_app(frame_dir, web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/view").json() == {"layer": None, "stored": False}
        assert c.put("/api/view", headers=W, json={"layer": None}).status_code == 404
