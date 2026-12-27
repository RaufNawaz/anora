"""The page's settings in a file (PLAN_1_0 0.4; docs/SPEC_SETTINGS.md Call 6, replacing Call 1): settings.json in the
settings folder, outside every project, read and written through GET and PUT /api/settings (anora.userconf,
anora.server.user_routes), validated against the known fields, unknown fields dropped, written whole or not at all;
the same file for every port's page, `anora open`'s and the launcher's alike."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_frame import TEST_RES, boundary_set, sea_cell

from anora import userconf
from anora.frame.build import build_frame
from anora.frame.io import write_frame
from anora.server import launcher
from anora.server.app import WriteGuard, create_app

BASE = "http://127.0.0.1:8750"
W = {"X-Anora": "1"}
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def frame_dir(tmp_path_factory):
    f = build_frame(boundary_set("equator"), h3_res=TEST_RES, extra_cells=[sea_cell("equator")])
    return write_frame(f, tmp_path_factory.mktemp("frame"))


@pytest.fixture
def dist(tmp_path):
    d = tmp_path / "dist"
    d.mkdir()
    (d / "index.html").write_text("<!doctype html><html><head></head><body></body></html>", encoding="utf-8")
    return d


@pytest.fixture
def client(frame_dir, dist):
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as c:
        yield c


def test_no_file_is_no_settings_and_writes_nothing(client):
    r = client.get("/api/settings")
    assert r.status_code == 200 and r.json() == {"settings": {}, "stored": False}
    assert not userconf.settings_path().exists()


def test_a_change_is_kept_in_the_settings_folder_and_unknown_fields_are_dropped(client):
    r = client.put("/api/settings", headers=W, json={"theme": "dark", "accent": {"light": "#123abc", "dark": None},
                                                     "widths": {"data": 720}, "classes": "jenks", "aiKey": "sk-1",
                                                     "v": 7})
    assert r.status_code == 200, r.text
    want = {"theme": "dark", "accent": {"light": "#123abc", "dark": None}, "widths": {"data": 720}, "classes": "jenks"}
    assert r.json() == {"settings": want, "stored": True}
    p = userconf.settings_path()
    assert p.parent == userconf.path().parent and p.name == "settings.json"
    assert json.loads(p.read_text(encoding="utf-8")) == {"v": 1, **want}
    assert client.get("/api/settings").json() == {"settings": want, "stored": True}
    assert [x.name for x in p.parent.iterdir() if x.name.endswith(".tmp")] == []      # whole, through a temporary file


def test_a_put_changes_only_the_fields_it_names(client):
    client.put("/api/settings", headers=W, json={"theme": "dark", "text": "large"})
    client.put("/api/settings", headers=W, json={"text": "small", "css": ".rail { color: red }"})
    assert client.get("/api/settings").json()["settings"] == {"theme": "dark", "text": "small",
                                                              "css": ".rail { color: red }"}


@pytest.mark.parametrize("body", [{"theme": "purple"}, {"accent": {"light": "red"}}, {"widths": {"data": 500}},
                                  {"widths": {"Data!": 720}}, {"classes": "magic"}, {"css": 3}, ["theme"],
                                  {"css": "x" * (userconf.MAX_CSS + 1)}])
def test_a_known_field_with_a_value_it_cannot_take_is_refused_in_one_sentence(client, body):
    r = client.put("/api/settings", headers=W, json=body)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert isinstance(detail, str) and "\n" not in detail
    assert not userconf.settings_path().exists()


def test_a_hand_edited_file_is_read_for_what_it_holds_that_is_valid(client):
    p = userconf.settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"v": 1, "theme": "dark", "text": "huge", "other": 1}), encoding="utf-8")
    assert client.get("/api/settings").json() == {"settings": {"theme": "dark"}, "stored": True}
    p.write_text("{not json", encoding="utf-8")
    assert client.get("/api/settings").json() == {"settings": {}, "stored": False}


def test_a_file_saved_with_a_byte_order_mark_and_crlf_is_read_and_kept(client):
    """Notepad's UTF-8 starts with a BOM: the file is read, and a change keeps what it held."""
    p = userconf.settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b'\xef\xbb\xbf{\r\n "v": 1,\r\n "theme": "dark",\r\n "css": ".rail{color:red}"\r\n}\r\n')
    assert client.get("/api/settings").json() == {"settings": {"theme": "dark", "css": ".rail{color:red}"},
                                                  "stored": True}
    assert client.put("/api/settings", headers=W, json={"text": "large"}).status_code == 200
    assert json.loads(p.read_text(encoding="utf-8")) == {"v": 1, "theme": "dark", "css": ".rail{color:red}",
                                                         "text": "large"}


@pytest.mark.parametrize("held", ["{not json", "[1, 2]", '"dark"'])
def test_a_file_that_cannot_be_read_is_refused_a_change_not_overwritten(client, held):
    p = userconf.settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(held, encoding="utf-8")
    r = client.put("/api/settings", headers=W, json={"theme": "dark"})
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert isinstance(detail, str) and "\n" not in detail and "settings.json" in detail
    assert p.read_text(encoding="utf-8") == held


def test_a_change_needs_the_page(client):
    assert client.put("/api/settings", json={"theme": "dark"}).status_code == 403
    assert client.put("/api/settings", headers={**W, "Origin": "http://evil.example"},
                      json={"theme": "dark"}).status_code == 403
    assert not userconf.settings_path().exists()


def test_a_read_only_project_still_takes_a_change_of_settings():
    guard = WriteGuard(None, read_only="saved by a newer Anora: opened read-only")
    scope = {"path": "/api/settings", "headers": [(b"x-anora", b"1"), (b"content-length", b"2")],
             "server": ("127.0.0.1", 8750)}
    assert guard.refusal(scope) is None


def test_the_launcher_and_a_project_on_another_port_share_one_file(client, dist):
    with TestClient(launcher.create_launcher(dist, opener=lambda f: ""), base_url="http://127.0.0.1:8751") as start:
        assert start.put("/api/settings", headers=W, json={"theme": "dark", "panels": "floating"}).status_code == 200
        assert client.get("/api/settings").json()["settings"] == {"theme": "dark", "panels": "floating"}
        client.put("/api/settings", headers=W, json={"theme": "light"})
        assert start.get("/api/settings").json()["settings"] == {"theme": "light", "panels": "floating"}


def test_the_fields_are_the_pages_own():
    """userconf's table of fields and values is settingsStore.ts's CHOICES and classes.ts's CLASS_METHODS, so neither
    can gain a choice the other refuses."""
    store = (ROOT / "web/src/settingsStore.ts").read_text(encoding="utf-8")
    block = store[store.index("export const CHOICES = {"):store.index("} as const;")]
    page = {}
    for name, body in re.findall(r"^  (\w+): \{(.*?)\},$", block, flags=re.MULTILINE | re.DOTALL):
        page[name] = tuple(re.findall(r"(\w+): \"", body))
    methods = (ROOT / "web/src/classes.ts").read_text(encoding="utf-8")
    page["classes"] = tuple(re.findall(r'\{ value: "(\w+)"', methods))
    assert page == {k: v for k, v in userconf.PAGE_CHOICES.items()}
    assert re.search(r"SNAP_WIDTHS = \[(\d+), (\d+)\]", (ROOT / "web/src/Rail.tsx").read_text(encoding="utf-8")).groups() \
        == tuple(str(w) for w in userconf.WIDTHS)
    assert re.search(r"export const MAX_CSS = ([\d_]+);", store).group(1).replace("_", "") == str(userconf.MAX_CSS)
