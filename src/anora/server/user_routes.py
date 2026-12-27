"""The person's own settings (anora.userconf, user.json and settings.json outside every project):

    GET /api/user       {"initials": "rn" or null, "asked": bool, "author": the author slug `by` records, "langs": the
                        order the code views show Stata, R and Python in: R first when this person's own reruns in the
                        served project's log are mostly in R (anora.analysis.review.code_langs)}
    PUT /api/user       {"initials": "RN"} ("" for none: the app then does not ask again); the same answer as GET.
                        422 for initials that are not 1 to 6 letters, or "sample" (the sample's ids name no person)

    GET /api/settings   {"settings": the page's settings settings.json holds (only its valid fields), "stored": bool}
    PUT /api/settings   the fields to change, merged into settings.json (written whole; unknown fields dropped); the
                        same answer as GET. 422, in one sentence, for a value a known field cannot take. A change of
                        settings writes the settings folder, never the project, so a read-only project takes it
    POST /api/settings/remove   Remove Anora's settings (anora.userstate: the settings folder's files Anora wrote and
                        the AI key in the keychain): {"removed": [names], "key": bool, "folder": path}. 409 when the
                        settings folder is inside the served project (nothing removed)

The app asks once, before the first test is logged, when "asked" is false (web/src/Conjecture.tsx); Settings
changes them. New ids take the initials ("rn-4"); logged ids never change (Rauf's decision 4).
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException

from anora import userconf, userstate
from anora.analysis.log import LOG, _raw
from anora.analysis.review import code_langs
from anora.author import author


def add_user_routes(app: FastAPI, path: Path) -> None:
    """Register the endpoints above; path: the folder served (the author slug is read there)."""

    def state() -> dict:
        """What GET answers."""
        who = author(path)
        log = Path(path) / LOG
        return {"initials": userconf.initials(), "asked": userconf.asked(), "author": who,
                "langs": code_langs(_raw(log) if log.is_file() else [], who)}

    @app.get("/api/user")
    def get_user():
        """The initials, whether the person was asked, and the author slug."""
        return state()

    @app.put("/api/user")
    def put_user(body: Annotated[Any, Body()] = None):
        """Set the initials ("" for none)."""
        if not isinstance(body, dict) or not isinstance(body.get("initials"), str):
            raise HTTPException(422, detail='the body is {"initials": "RN"}, or {"initials": ""} for none')
        try:
            userconf.set_initials(body["initials"])
        except ValueError as e:
            raise HTTPException(422, detail=str(e)) from None
        return state()

    add_settings_routes(app, path)


def add_settings_routes(app: FastAPI, project: Path | None = None) -> None:
    """GET and PUT /api/settings (above): a project's app (add_user_routes) and the launcher's (anora.server.launcher)
    read and write the same file, so a page on any port shows the same settings."""

    @app.get("/api/settings")
    def get_settings():
        """The page's settings as settings.json holds them, and whether it is there."""
        held, stored = userconf.page_settings()
        return {"settings": held, "stored": stored}

    @app.put("/api/settings")
    def put_settings(body: Annotated[Any, Body()] = None):
        """Change the settings the body names."""
        try:
            return {"settings": userconf.set_page_settings(body), "stored": True}
        except ValueError as e:
            raise HTTPException(422, detail=str(e)) from None

    @app.post("/api/settings/remove")
    def remove_settings():
        """Remove Anora's settings and the AI key; never a file Anora did not write, never in the project."""
        try:
            return userstate.remove(project)
        except ValueError as e:
            raise HTTPException(409, detail=str(e)) from None
