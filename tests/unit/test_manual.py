"""The manual at /manual/ (PLAN_1_0 0.5 MANUAL; anora.server.manual): `anora open` and `anora start` serve the built
site (the wheel's anora/manual, else the checkout's manual/site), and so does a project the launcher has open, under
/p/<id>/manual/; a checkout without the build answers a page saying how to build it; every answer carries the
Content-Security-Policy. The built site itself, when present, loads nothing from another host and has no inline script
(the policy would refuse one)."""
from __future__ import annotations

import json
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


# ---- the third-party notices and the SBOM, beside the manual (PLAN_1_0 0.5, the licence task; decision 9) ----------
@pytest.fixture
def notices(tmp_path, monkeypatch):
    """Each place a copy keeps its notices, out of the way until a test puts a copy there with put(folder, label)."""
    monkeypatch.setenv(manual.NOTICES_ENV, "")
    monkeypatch.delenv(manual.NOTICES_ENV)
    monkeypatch.setattr(manual, "PACKAGE_NOTICES", tmp_path / "no-wheel" / "anora")
    monkeypatch.setattr(manual, "CHECKOUT_NOTICES", tmp_path / "no-checkout" / "build" / "licences" / "wheel")

    def put(folder: Path, label: str) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "THIRD_PARTY_NOTICES.txt").write_text(f"Third-party software in Anora 0.1.0 ({label})\n",
                                                         encoding="utf-8")
        (folder / "sbom.cdx.json").write_text(json.dumps({"bomFormat": "CycloneDX", "label": label}), encoding="utf-8")
        return folder
    return put


def test_the_desktop_apps_own_notices_are_served_before_the_wheels(frame_dir, dist, site, notices, tmp_path,
                                                                     monkeypatch):
    notices(manual.PACKAGE_NOTICES, "wheel")
    monkeypatch.setenv(manual.NOTICES_ENV, str(notices(tmp_path / "Anora" / "resources", "desktop")))
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as c:
        r = c.get("/manual/THIRD_PARTY_NOTICES.txt")
        assert r.status_code == 200 and r.text == "Third-party software in Anora 0.1.0 (desktop)\n" and has_policy(r)
        assert r.headers["content-type"] == "text/plain; charset=utf-8"
        s = c.get("/manual/sbom.cdx.json")
        assert s.status_code == 200 and s.json()["label"] == "desktop"
        assert s.headers["content-type"].startswith("application/json")
        monkeypatch.delenv(manual.NOTICES_ENV)                  # door A: the wheel's copy (hatch_build.py puts it there)
        assert "(wheel)" in c.get("/manual/THIRD_PARTY_NOTICES.txt").text
        assert c.get("/manual/sbom.cdx.json").json()["label"] == "wheel"
        assert HEADING in c.get("/manual/").text                # the manual itself is unchanged


def test_a_desktop_app_without_its_notices_says_so_and_never_shows_the_wheels(frame_dir, dist, site, notices,
                                                                              tmp_path, monkeypatch):
    notices(manual.PACKAGE_NOTICES, "wheel")
    (tmp_path / "resources").mkdir()
    monkeypatch.setenv(manual.NOTICES_ENV, str(tmp_path / "resources"))
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as c:
        for name in ("THIRD_PARTY_NOTICES.txt", "sbom.cdx.json"):
            r = c.get(f"/manual/{name}")
            assert r.status_code == 404 and r.text == manual.NO_NOTICES and has_policy(r), name


def test_a_checkout_serves_the_notices_it_made_and_otherwise_says_how(frame_dir, dist, unbuilt, notices):
    with TestClient(create_app(frame_dir, web_dist=dist), base_url=BASE) as c:
        r = c.get("/manual/THIRD_PARTY_NOTICES.txt")
        assert r.status_code == 404 and "tools/release/licences.py notices" in r.text
        assert r.headers["content-type"] == "text/plain; charset=utf-8"
        notices(manual.CHECKOUT_NOTICES, "wheel")
        assert c.get("/manual/THIRD_PARTY_NOTICES.txt").text.endswith("(wheel)\n")    # found at the next request
        assert "The manual is not built yet" in c.get("/manual/").text


def test_the_open_project_serves_the_notices_under_its_prefix(site, mounted, built, notices, tmp_path,  # noqa: F811
                                                              monkeypatch):
    monkeypatch.setenv(manual.NOTICES_ENV, str(notices(tmp_path / "resources", "desktop")))
    c, _ = mounted
    base = c.post("/api/start/open", json={"path": str(built)}, headers=W).json()["url"]
    assert c.get(base + "manual/THIRD_PARTY_NOTICES.txt").text.endswith("(desktop)\n")
    assert c.get(base + "manual/sbom.cdx.json").json()["label"] == "desktop"
    assert c.get("/manual/sbom.cdx.json").json()["label"] == "desktop"           # and the start screen's server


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
