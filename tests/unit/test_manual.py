"""The manual at /manual/ (PLAN_1_0 0.5 MANUAL; anora.server.manual): `anora open` and `anora start` serve the built
site (the wheel's anora/manual, else the checkout's manual/site), and so does a project the launcher has open, under
/p/<id>/manual/; a checkout without the build answers a page saying how to build it; every answer carries the
Content-Security-Policy. The built site itself, when present, loads nothing from another host and has no inline script
(the policy would refuse one)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_frame import TEST_RES, boundary_set
from test_launcher import W, built, mounted  # noqa: F401 - fixtures: a project made by New study, the launcher

from anora.frame.build import build_frame
from anora.frame.io import write_frame
from anora.server import launcher, manual
from anora.server.app import create_app

BASE = "http://127.0.0.1:8750"
HEADING = "<h1 id=\"anoras-manual\">Anora's manual</h1>"


@pytest.fixture(scope="module")
def frame_dir(tmp_path_factory):
    return write_frame(build_frame(boundary_set("equator"), h3_res=TEST_RES), tmp_path_factory.mktemp("frame"))


@pytest.fixture
def dist(tmp_path):
    d = tmp_path / "dist"
    d.mkdir()
    (d / "index.html").write_text("<!doctype html><html><head><title>Anora</title></head><body><div id=root></div>"
                                  "</body></html>", encoding="utf-8")
    return d


@pytest.fixture
def site(tmp_path, monkeypatch):
    """A built manual where a wheel keeps it; the checkout's build out of the way."""
    s = tmp_path / "anora" / "manual"
    (s / "install").mkdir(parents=True)
    (s / "index.html").write_text(f"<!doctype html><html><body>{HEADING}"
                                  "<a href=\"install/\">Install</a></body></html>", encoding="utf-8")
    (s / "install" / "index.html").write_text("<h1>Install</h1>", encoding="utf-8")
    (s / "404.html").write_text("<h1>No such page in the manual</h1>", encoding="utf-8")
    monkeypatch.setattr(manual, "PACKAGE_MANUAL", s)
    monkeypatch.setattr(manual, "CHECKOUT_MANUAL", tmp_path / "no-checkout" / "manual" / "site")
    return s


@pytest.fixture
def unbuilt(tmp_path, monkeypatch):
    monkeypatch.setattr(manual, "PACKAGE_MANUAL", tmp_path / "no-wheel" / "manual")
    monkeypatch.setattr(manual, "CHECKOUT_MANUAL", tmp_path / "no-checkout" / "manual" / "site")


def has_policy(r) -> bool:
    csp = r.headers.get("content-security-policy", "")
    return "default-src 'self'" in csp and re.search(r"script-src 'self'[;' ]", csp) is not None


def test_anora_open_serves_the_built_manual_with_the_policy(frame_dir, dist, site):
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as c:
        r = c.get("/manual/")
        assert r.status_code == 200 and HEADING in r.text and has_policy(r)
        sub = c.get("/manual/install/")
        assert sub.status_code == 200 and "<h1>Install</h1>" in sub.text and has_policy(sub)
        to = c.get("/manual", follow_redirects=False)
        assert to.status_code == 307 and to.headers["location"] == "manual/"      # relative: right under /p/<id>/ too
        gone = c.get("/manual/no-such-page/")
        assert gone.status_code == 404 and "No such page in the manual" in gone.text and has_policy(gone)
        assert '<div id=root>' in c.get("/").text                                   # the app's page is unchanged


def test_a_checkout_without_the_build_says_how_to_build_it(frame_dir, dist, unbuilt):
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as c:
        for path in ("/manual/", "/manual/install/"):
            r = c.get(path)
            assert r.status_code == 200 and has_policy(r), path
            assert "The manual is not built yet" in r.text and manual.BUILD_COMMAND in r.text
            assert "<script" not in r.text
        assert c.get("/manual", follow_redirects=False).headers["location"] == "manual/"


def test_a_manual_built_while_anora_runs_is_served_on_reload(frame_dir, dist, unbuilt, tmp_path, monkeypatch):
    """The not-built page says to build and reload: the reload must find the build, with no restart."""
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as c:
        assert "The manual is not built yet" in c.get("/manual/").text
        s = tmp_path / "later" / "manual" / "site"
        s.mkdir(parents=True)
        (s / "index.html").write_text(f"<!doctype html><html><body>{HEADING}</body></html>", encoding="utf-8")
        monkeypatch.setattr(manual, "CHECKOUT_MANUAL", s)
        r = c.get("/manual/")
        assert r.status_code == 200 and HEADING in r.text and has_policy(r)

def test_anora_start_serves_the_manual_too(dist, site):
    with TestClient(launcher.create_launcher(dist, opener=lambda folder: "/p/0/"), base_url=BASE) as c:
        r = c.get("/manual/")
        assert r.status_code == 200 and HEADING in r.text and has_policy(r)
        assert launcher.START_META in c.get("/").text                               # the start screen is unchanged


def test_anora_start_without_the_build_says_how_to_build_it(dist, unbuilt):
    with TestClient(launcher.create_launcher(dist, opener=lambda folder: "/p/0/"), base_url=BASE) as c:
        r = c.get("/manual/")
        assert r.status_code == 200 and "The manual is not built yet" in r.text and has_policy(r)


def test_the_open_project_serves_the_manual_under_its_prefix(site, mounted, built):  # noqa: F811 - the fixtures
    c, _ = mounted
    base = c.post("/api/start/open", json={"path": str(built)}, headers=W).json()["url"]
    r = c.get(base + "manual/")
    assert r.status_code == 200 and HEADING in r.text and has_policy(r)
    assert c.get(base + "manual/install/").text == "<h1>Install</h1>"
    to = c.get(base + "manual", follow_redirects=False)
    assert to.status_code == 307 and to.headers["location"] == "manual/"


SITE = Path(__file__).resolve().parents[2] / "manual" / "site"


@pytest.mark.skipif(not (SITE / "index.html").is_file(), reason="the manual is not built (manual/mkdocs.yml)")
def test_the_built_manual_loads_nothing_from_another_host_and_has_no_inline_script():
    pages = sorted(SITE.rglob("*.html"))
    assert len(pages) >= 9
    for page in pages:
        html = page.read_text(encoding="utf-8")
        assert not re.search(r"""(src|href)\s*=\s*["']?(https?:)?//""", html, re.IGNORECASE), page
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html, re.IGNORECASE), page          # every script is a file
        assert not re.search(r"""<(link|script)[^>]*(src|href)=["']/""", html, re.IGNORECASE), page   # nothing from the root
    for css in SITE.rglob("*.css"):
        assert not re.search(r"""url\(\s*["']?(https?:)?//""", css.read_text(encoding="utf-8")), css
        assert "@import" not in css.read_text(encoding="utf-8"), css


@pytest.mark.skipif(not (SITE / "index.html").is_file(), reason="the manual is not built (manual/mkdocs.yml)")
def test_every_page_of_the_manual_leads_back_to_anora():
    """Door B opens the manual in Anora's own window, which has no back button: each page links back to the app, the
    address the manual is served under (/manual/, or /p/<id>/manual/ for the launcher's open project)."""
    from urllib.parse import urljoin
    for page in sorted(SITE.rglob("*.html")):
        if page.name == "404.html":                     # stands alone (manual/theme/404.html)
            continue
        found = re.findall(r'<a [^>]*href="([^"]+)"[^>]*>Back to Anora</a>', page.read_text(encoding="utf-8"))
        at = page.relative_to(SITE).parent.as_posix()
        for mount in ("http://127.0.0.1:8750/", "http://127.0.0.1:8750/p/2d81f2981997/"):
            url = urljoin(mount, "manual/" + ("" if at == "." else at + "/"))
            assert [urljoin(url, f) for f in found] == [mount], (page, found)
