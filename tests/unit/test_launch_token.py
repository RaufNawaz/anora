"""The one-time link and its cookie (Rauf's ruling of 27 December 2026, in place of PLAN_1_0 0.4 LAUNCH-TOKEN's token
in the page; anora.server.token): each server start makes a secret and one-time codes; the address `anora open` and
`anora start` open carries a code (?once=<code>), which the server answers by setting a cookie only that browser holds
(HttpOnly, SameSite=Strict, Path=/) and sending the browser on to the same view without the code (303). The write guard
refuses a change without the cookie, and still wants the custom header X-Anora: 1. The served page carries no secret.
The launcher and the project it mounts share their process's one session. Every other test runs as if its requests held
the cookie (tests/conftest.py); these run with the real check."""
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

REAL_HOLDS = launch.Session.holds       # taken before tests/conftest.py's fixture opens every server to the tests
BASE = "http://127.0.0.1:8750"
W = {"X-Anora": "1"}
BOOT = "\n      document.documentElement.setAttribute('data-theme', 'light');\n    "
INDEX = f"<!doctype html><html><head><script>{BOOT}</script></head><body><div id=root></div></body></html>"


@pytest.fixture(autouse=True)
def _real_check(monkeypatch):
    monkeypatch.setattr(launch.Session, "holds", REAL_HOLDS)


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


def one_sentence(detail) -> bool:
    return isinstance(detail, str) and "\n" not in detail and detail.count(". ") == 0


def follow(client: TestClient, session: launch.Session, path: str = "/") -> str:
    """Open the one-time link to path as the browser does; the address it is sent on to."""
    r = client.get(f"{path}?{launch.PARAM}={session.code()}", follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"]


def test_each_launch_makes_its_own_long_random_secret_and_codes():
    a, b = launch.Session(), launch.Session()
    assert a.secret != b.secret and len(a.secret) >= 43 and re.fullmatch(r"[A-Za-z0-9_-]+", a.secret)
    c, d = a.code(), a.code()
    assert c != d and len(c) >= 22 and c != a.secret
    link = a.link("http://127.0.0.1:8750/")
    m = re.fullmatch(r"http://127\.0\.0\.1:8750/\?once=([A-Za-z0-9_-]{22,})", link)
    assert m and a.redeem(m.group(1)) and not a.redeem(m.group(1))        # single-use
    assert a.redeem(c) and not b.redeem(d)                                 # each launch's codes its own


def test_a_write_without_the_cookie_is_refused_in_one_sentence_saying_how(frame_dir, dist):
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as c:
        r = c.put("/api/settings", headers=W, json={"theme": "dark"})
        assert r.status_code == 403
        detail = r.json()["detail"]
        assert one_sentence(detail) and "only read" in detail and "anora open" in detail and "anora start" in detail
        assert c.post("/api/formula/check", headers=W, json={"text": "x"}).status_code == 403   # READ_POSTS too
        assert c.get("/api/project").status_code == 200                                          # reads are open


def test_the_link_sets_the_cookie_once_and_the_page_can_then_write(frame_dir, dist):
    s = launch.Session()
    with TestClient(create_app(frame_dir, web_dist=dist, session=s), base_url=BASE) as c:
        code = s.code()
        r = c.get(f"/?once={code}", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/"
        cookie = r.headers["set-cookie"]
        assert cookie.startswith(f"anora_8750={s.secret};")
        attrs = {a.strip().split("=")[0].lower() for a in cookie.split(";")[1:]}
        assert {"httponly", "samesite", "path"} <= attrs and "secure" not in attrs
        assert "samesite=strict" in cookie.lower() and re.search(r"(?i);\s*path=/(;|$)", cookie)
        assert "no-store" in r.headers["cache-control"]
        assert c.put("/api/settings", headers=W, json={"theme": "dark"}).status_code == 200
        # X-Anora is still wanted beside the cookie: a form or another port's page cannot send it
        r = c.put("/api/settings", json={"theme": "dark"})
        assert r.status_code == 403 and "X-Anora" in r.json()["detail"]
        # the same browser opening the used link again is sent on, not told it was used
        again = c.get(f"/?once={code}", follow_redirects=False)
        assert again.status_code == 303 and "set-cookie" not in again.headers


def test_a_used_an_expired_or_an_unknown_code_is_refused_with_a_page_saying_how(frame_dir, dist, monkeypatch):
    s = launch.Session()
    app = create_app(frame_dir, web_dist=dist, session=s)
    with TestClient(app, base_url=BASE) as first, TestClient(app, base_url=BASE) as second:
        code = s.code()
        assert first.get(f"/?once={code}", follow_redirects=False).status_code == 303
        r = second.get(f"/?once={code}", follow_redirects=False)          # a second browser, the same link
        assert r.status_code == 403 and "set-cookie" not in r.headers
        assert "was used" in r.text and "anora open" in r.text and "Enter" in r.text
        assert second.put("/api/settings", headers=W, json={"theme": "dark"}).status_code == 403
        assert second.get("/?once=nonsense", follow_redirects=False).status_code == 403
        late = s.code()
        now = launch.time.monotonic()
        monkeypatch.setattr(launch.time, "monotonic", lambda: now + launch.LINK_SECONDS + 1)
        r = second.get(f"/?once={late}", follow_redirects=False)
        assert r.status_code == 403 and "set-cookie" not in r.headers
        assert second.put("/api/settings", headers=W, json={"theme": "dark"}).status_code == 403


def test_the_redirect_keeps_the_rest_of_the_query(frame_dir, dist):
    s = launch.Session()
    with TestClient(create_app(frame_dir, web_dist=dist, session=s), base_url=BASE) as c:
        r = c.get(f"/?safe&once={s.code()}&x=1%202", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/?safe&x=1%202"


def test_the_cookie_of_another_launch_is_refused(frame_dir, dist):
    one, other = launch.Session(), launch.Session()
    with TestClient(create_app(frame_dir, web_dist=dist, session=one), base_url=BASE) as a, \
            TestClient(create_app(frame_dir, web_dist=dist, session=other), base_url=BASE) as b:
        follow(a, one)
        r = b.put("/api/settings", headers={**W, "Cookie": f"anora_8750={one.secret}"}, json={"theme": "dark"})
        assert r.status_code == 403 and one_sentence(r.json()["detail"])
        r = b.put("/api/settings", headers={**W, "Cookie": f"anora_8751={other.secret}"}, json={"theme": "dark"})
        assert r.status_code == 403          # another port's name: each port's cookie is its own
        assert a.put("/api/settings", headers=W, json={"theme": "dark"}).status_code == 200


def test_the_page_carries_no_secret_and_the_policy_still_allows_no_other_inline_script(frame_dir, dist):
    s = launch.Session()
    with TestClient(create_app(frame_dir, web_dist=dist, session=s), base_url=BASE) as c:
        for path in ("/", "/index.html"):
            r = c.get(path)
            assert s.secret not in r.text and "anora-token" not in r.text
            assert s.secret not in str(r.headers)
        scripts = re.findall(r"<script>(.*?)</script>", r.text, flags=re.DOTALL)
        assert scripts == [BOOT]
        csp = r.headers["content-security-policy"]
        digest = base64.b64encode(hashlib.sha256(BOOT.encode("utf-8")).digest()).decode()
        script_src = next(p for p in csp.split(";") if p.strip().startswith("script-src"))
        assert f"'sha256-{digest}'" in script_src and "unsafe-inline" not in script_src
        assert "no-cache" in r.headers["cache-control"]


def test_under_the_launcher_the_cookie_works_for_the_project_it_mounts(frame_dir, dist):
    s = launch.Session()
    app = launcher.create_launcher(dist, session=s)
    mount = next(r.app for r in app.routes if getattr(r, "name", "") == "project")
    with TestClient(app, base_url=BASE) as c:
        page = c.get("/").text
        assert launcher.START_META in page and s.secret not in page and "anora-token" not in page
        url = mount.open(frame_dir)
        assert s.secret not in c.get(url).text
        assert c.put(url + "api/settings", headers=W, json={"theme": "dark"}).status_code == 403
        assert c.put("/api/settings", headers=W, json={"theme": "dark"}).status_code == 403
        assert follow(c, s, url) == url                                     # the link to the project's own page
        assert c.put(url + "api/settings", headers=W, json={"theme": "dark"}).status_code == 200
        assert c.post("/api/start/forget", headers=W, json={"path": "/nowhere"}).status_code == 200
    with TestClient(launcher.create_launcher(dist), base_url=BASE) as again:
        r = again.put("/api/settings", headers={**W, "Cookie": f"anora_8750={s.secret}"}, json={"theme": "dark"})
        assert r.status_code == 403
