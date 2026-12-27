"""A per-launch token in place of X-Anora: 1 (PLAN_1_0 0.4 LAUNCH-TOKEN; anora.server.token): each server start makes
a random token, the served index.html carries it in a meta tag (not a script, so the page's policy still allows no
inline script but index.html's own, by hash), and the write guard refuses a change whose X-Anora header is not it. The
launcher and the project it mounts share their process's one token. Every other test runs with the token "1"
(tests/conftest.py); these run with real ones."""
from __future__ import annotations

import base64
import hashlib
import re

import pytest
from fastapi.testclient import TestClient
from test_frame import TEST_RES, boundary_set, sea_cell

from anora.frame.build import build_frame
from anora.frame.io import write_frame
from anora.server import launcher
from anora.server import token as launch
from anora.server.app import create_app

REAL_NEW = launch.new                   # taken before tests/conftest.py's fixture puts "1" in its place
BASE = "http://127.0.0.1:8750"
BOOT = "\n      document.documentElement.setAttribute('data-theme', 'light');\n    "
INDEX = f"<!doctype html><html><head><script>{BOOT}</script></head><body><div id=root></div></body></html>"


@pytest.fixture(autouse=True)
def _real_tokens(monkeypatch):
    monkeypatch.setattr(launch, "new", REAL_NEW)


@pytest.fixture(scope="module")
def frame_dir(tmp_path_factory):
    f = build_frame(boundary_set("equator"), h3_res=TEST_RES, extra_cells=[sea_cell("equator")])
    return write_frame(f, tmp_path_factory.mktemp("frame"))


@pytest.fixture
def dist(tmp_path):
    d = tmp_path / "dist"
    d.mkdir()
    (d / "index.html").write_text(INDEX, encoding="utf-8")
    return d


def page_token(client: TestClient, path: str = "/") -> str:
    """The token the page reads, from the served index.html."""
    html = client.get(path).text
    got = re.findall(r'<meta name="anora-token" content="([^"]*)">', html)
    assert len(got) == 1, html
    return got[0]


def one_sentence(detail) -> bool:
    return isinstance(detail, str) and "\n" not in detail and detail.count(". ") == 0


def test_each_launch_makes_its_own_long_random_token():
    a, b = launch.new(), launch.new()
    assert a != b and len(a) >= 43 and re.fullmatch(r"[A-Za-z0-9_-]+", a)


def test_a_write_without_the_token_or_with_x_anora_1_is_refused(frame_dir, dist):
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as c:
        tok = page_token(c)
        assert tok != "1" and len(tok) >= 43
        for headers in ({}, {"X-Anora": "1"}, {"X-Anora": tok[:-1]}, {"X-Anora": tok + "x"}, {"X-Anora": b"\xe9"}):
            r = c.put("/api/settings", headers=headers, json={"theme": "dark"})
            assert r.status_code == 403, (headers, r.text)
            assert one_sentence(r.json()["detail"]) and "X-Anora" in r.json()["detail"]
        assert c.put("/api/settings", headers={"X-Anora": tok}, json={"theme": "dark"}).status_code == 200
        # the read-only POSTs (READ_POSTS) are writes to the guard as before: the token too
        assert c.post("/api/formula/check", json={"text": "x"}).status_code == 403


def test_a_write_with_another_launchs_token_is_refused(frame_dir, dist):
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as one, \
            TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as other:
        a, b = page_token(one), page_token(other)
        assert a != b
        r = other.put("/api/settings", headers={"X-Anora": a}, json={"theme": "dark"})
        assert r.status_code == 403 and one_sentence(r.json()["detail"])
        assert other.put("/api/settings", headers={"X-Anora": b}, json={"theme": "dark"}).status_code == 200


def test_the_token_is_a_meta_tag_and_the_policy_still_allows_no_other_inline_script(frame_dir, dist):
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as c:
        r = c.get("/")
        tok = page_token(c)
        scripts = re.findall(r"<script>(.*?)</script>", r.text, flags=re.DOTALL)
        assert scripts == [BOOT] and all(tok not in s for s in scripts)
        csp = r.headers["content-security-policy"]
        digest = base64.b64encode(hashlib.sha256(BOOT.encode("utf-8")).digest()).decode()
        script_src = next(p for p in csp.split(";") if p.strip().startswith("script-src"))
        assert f"'sha256-{digest}'" in script_src and "unsafe-inline" not in script_src
        assert "no-cache" in r.headers["cache-control"]
        assert page_token(c, "/index.html") == tok


def test_the_launcher_and_the_project_it_mounts_share_their_processs_token(frame_dir, dist):
    app = launcher.create_launcher(dist)
    mount = next(r.app for r in app.routes if getattr(r, "name", "") == "project")
    with TestClient(app, base_url=BASE) as c:
        tok = page_token(c)
        assert launcher.START_META in c.get("/").text
        url = mount.open(frame_dir)
        assert page_token(c, url) == tok
        assert launcher.START_META not in c.get(url).text
        assert c.put(url + "api/settings", headers={"X-Anora": "1"}, json={"theme": "dark"}).status_code == 403
        assert c.put("/api/settings", headers={"X-Anora": "1"}, json={"theme": "dark"}).status_code == 403
        assert c.put(url + "api/settings", headers={"X-Anora": tok}, json={"theme": "dark"}).status_code == 200
        assert c.post("/api/start/forget", headers={"X-Anora": tok}, json={"path": "/nowhere"}).status_code == 200
    with TestClient(launcher.create_launcher(dist), base_url=BASE) as again:
        assert page_token(again) != tok
        assert again.put("/api/settings", headers={"X-Anora": tok}, json={"theme": "dark"}).status_code == 403
