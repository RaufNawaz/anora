"""The person's own settings (anora.userconf, user.json outside every project):

    GET /api/user       {"initials": "rn" or null, "asked": bool, "author": the author slug `by` records, "langs": the
                        order the code views show Stata, R and Python in: R first when this person's own reruns in the
                        served project's log are mostly in R (anora.analysis.review.code_langs)}
    PUT /api/user       {"initials": "RN"} ("" for none: the app then does not ask again); the same answer as GET.
                        422 for initials that are not 1 to 6 letters, or "sample" (the sample's ids name no person)

The app asks once, before the first test is logged, when "asked" is false (web/src/Conjecture.tsx); Settings
changes them. New ids take the initials ("rn-4"); logged ids never change (Rauf's decision 4).
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException

from anora import userconf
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
