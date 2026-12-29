"""The manual (PLAN_1_0 0.5 MANUAL): the user's manual, written in manual/ and built by MkDocs, served at /manual/ by
both `anora open` (anora.server.app.create_app) and `anora start` (anora.server.launcher.create_launcher), and so also
at /p/<id>/manual/ for the project the launcher has open. Its pages link each other relatively, so one build serves
every mount. The server's middleware (HostGuard, the Content-Security-Policy, the cache rules) applies to it as to every
response; the build keeps to that policy (manual/mkdocs.yml: no inline script, nothing from another host).

Which build: anora/manual inside an installed wheel (hatch_build.py puts manual/site there), else the checkout's
manual/site, looked for on each request, so a build made while Anora runs is served at the next reload. When neither
holds an index.html (a developer's checkout before the build), /manual/ answers a short page saying how to build it.

    GET /manual          -> 307 to manual/ (relative, so /p/<id>/manual goes to /p/<id>/manual/)
    GET /manual/...      the built site's files (a missing one: the build's 404.html, status 404), or NOT_BUILT_PAGE

Beside it, the third-party notices and the SBOM of this copy (PLAN_1_0 0.5, the licence task; decision 9), which
Settings, About shows: the desktop app's own, from the folder its sidecar names in ANORA_NOTICES (the app's resource
folder, desktop/sidecar/anora_sidecar.py), and only those there; else the wheel's (anora/, hatch_build.py), else a
checkout's build/licences/wheel; when none is found, NO_NOTICES with status 404.

    GET /manual/THIRD_PARTY_NOTICES.txt   text/plain
    GET /manual/sbom.cdx.json             the CycloneDX SBOM
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

PACKAGE_MANUAL = Path(__file__).resolve().parents[1] / "manual"
CHECKOUT_MANUAL = Path(__file__).resolve().parents[3] / "manual" / "site"
BUILD_COMMAND = "uv run --only-group docs mkdocs build -f manual/mkdocs.yml"
NOTICES = {"THIRD_PARTY_NOTICES.txt": "text/plain; charset=utf-8", "sbom.cdx.json": "application/json"}
NOTICES_ENV = "ANORA_NOTICES"       # the desktop app's resource folder, set by its sidecar
PACKAGE_NOTICES = Path(__file__).resolve().parents[1]
CHECKOUT_NOTICES = Path(__file__).resolve().parents[3] / "build" / "licences" / "wheel"
NO_NOTICES = ("This copy of Anora carries no third-party notices. A release carries them; a checkout makes them with "
              "python tools/release/licences.py notices wheel.\n")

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


def notices_file(name: str) -> Path | None:
    """This copy's THIRD_PARTY_NOTICES.txt or sbom.cdx.json: the desktop app's (only), else the wheel's, else a
    checkout's; None when it has none."""
    env = os.environ.get(NOTICES_ENV)
    folders = [Path(env)] if env else [PACKAGE_NOTICES, CHECKOUT_NOTICES]
    return next((d / name for d in folders if (d / name).is_file()), None)


class _Manual:
    """The ASGI app at /manual: the build manual_site() finds now (one StaticFiles per build), else NOT_BUILT_PAGE."""

    def __init__(self) -> None:
        self._static: dict[Path, StaticFiles] = {}

    async def __call__(self, scope, receive, send) -> None:
        site = manual_site()
        if site is None:
            await HTMLResponse(NOT_BUILT_PAGE)(scope, receive, send)
            return
        if site not in self._static:
            self._static[site] = StaticFiles(directory=site, html=True)
        await self._static[site](scope, receive, send)


def add_manual(app: FastAPI) -> None:
    """Serve the manual at /manual/ (before the front end's mount at /, which takes every other path)."""

    @app.get("/manual", include_in_schema=False)
    def to_manual():
        """The manual's address with its last slash, so its relative links resolve."""
        return RedirectResponse("manual/", status_code=307)

    def notices(name: str, media_type: str):
        def serve():
            f = notices_file(name)
            return FileResponse(f, media_type=media_type) if f else PlainTextResponse(NO_NOTICES, status_code=404)
        serve.__doc__ = f"This copy's {name} (notices_file)."
        app.get(f"/manual/{name}", include_in_schema=False)(serve)

    for name, media_type in NOTICES.items():        # before the mount, which would take these paths
        notices(name, media_type)
    app.mount("/manual", _Manual(), name="manual")
