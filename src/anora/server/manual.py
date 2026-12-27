"""The manual (PLAN_1_0 0.5 MANUAL): the user's manual, written in manual/ and built by MkDocs, served at /manual/ by
both `anora open` (anora.server.app.create_app) and `anora start` (anora.server.launcher.create_launcher), and so also
at /p/<id>/manual/ for the project the launcher has open. Its pages link each other relatively, so one build serves
every mount. The server's middleware (HostGuard, the Content-Security-Policy, the cache rules) applies to it as to every
response; the build keeps to that policy (manual/mkdocs.yml: no inline script, nothing from another host).

Which build: anora/manual inside an installed wheel (hatch_build.py puts manual/site there), else the checkout's
manual/site. When neither holds an index.html (a developer's checkout before the build), /manual/ answers a short page
saying how to build it.

    GET /manual          -> 307 to manual/ (relative, so /p/<id>/manual goes to /p/<id>/manual/)
    GET /manual/...      the built site's files (a missing one: the build's 404.html, status 404), or NOT_BUILT_PAGE
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

PACKAGE_MANUAL = Path(__file__).resolve().parents[1] / "manual"
CHECKOUT_MANUAL = Path(__file__).resolve().parents[3] / "manual" / "site"
BUILD_COMMAND = "uv run --only-group docs mkdocs build -f manual/mkdocs.yml"

NOT_BUILT_PAGE = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Anora's manual</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 40rem; margin: 3rem auto; line-height: 1.5">
<h1>The manual is not built yet</h1>
<p>This copy of Anora runs from a checkout, where the manual is built by one command in the repository's folder:</p>
<pre>{BUILD_COMMAND}</pre>
<p>Then reload this page. A copy installed from a release carries the manual built.</p>
</body></html>
"""


def manual_site() -> Path | None:
    """The built manual this server serves: the wheel's, else the checkout's; None when neither is built."""
    return next((d for d in (PACKAGE_MANUAL, CHECKOUT_MANUAL) if (d / "index.html").is_file()), None)


def add_manual(app: FastAPI) -> None:
    """Serve the manual at /manual/ (before the front end's mount at /, which takes every other path)."""
    site = manual_site()

    @app.get("/manual", include_in_schema=False)
    def to_manual():
        """The manual's address with its last slash, so its relative links resolve."""
        return RedirectResponse("manual/", status_code=307)

    if site is not None:
        app.mount("/manual", StaticFiles(directory=site, html=True), name="manual")
        return

    @app.get("/manual/{rest:path}", response_class=HTMLResponse, include_in_schema=False)
    def not_built(rest: str):
        """A page saying how to build the manual."""
        return NOT_BUILT_PAGE
