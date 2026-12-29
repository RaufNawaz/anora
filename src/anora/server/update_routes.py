"""The updater's routes (PLAN_1_0 P6; decision 15: "Never unasked; asked once, off by default"; anora.updates):

    GET  /api/updates           {"auto": "ask" | "on" | "off", "ask": whether the page asks its one question now,
                                "due": whether an automatic check would ask now, "current", "host": the feed's host,
                                "off": why no check may ask, or null}. Asks no other computer
    PUT  /api/updates           {"auto": "on" | "off", "from": "question" | "settings"}: the person's answer, kept in
                                the settings folder (updates.json); a ledger grant line when it changes
    POST /api/updates/check     {"auto": false}: Check for updates, pressed in Settings, About; {"auto": true}: the
                                automatic check the page makes when it opens, refused (409) unless turned on, and
                                answered {"checked": false, "next"} within a day of the last. Else {"checked": true,
                                "current", "latest", "newer", "url", "published", "host", "t"}; 502 with the reason in
                                one sentence when the feed gave no answer Anora could use. One ledger line a request

All three touch only the settings folder, so a read-only project allows them (anora.server.app SETTINGS_WRITES); a
change carries X-Anora, as every write does (WriteGuard), so no other site's page can make Anora ask.
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException

from anora import updates

FROM = {"question": "your answer to the question", "settings": "Settings: About"}


def add_update_routes(app: FastAPI) -> None:
    """Register the endpoints above."""

    @app.get("/api/updates")
    def get_updates():
        """The automatic check's setting, whether to ask about it now, and this version."""
        return updates.state()

    @app.put("/api/updates")
    def put_updates(body: Annotated[Any, Body()] = None):
        """Turn the automatic check on or off."""
        if (not isinstance(body, dict) or body.get("auto") not in ("on", "off")
                or body.get("from", "settings") not in FROM or set(body) - {"auto", "from"}):
            raise HTTPException(422, detail='the body is {"auto": "on" or "off", "from": "question" or "settings"}')
        try:
            updates.set_auto(body["auto"], FROM[body.get("from", "settings")])
        except OSError as e:
            raise HTTPException(500, detail=f"could not write {updates.FILE} in the settings folder: "
                                            f"{type(e).__name__}") from None
        return updates.state()

    @app.post("/api/updates/check")
    def post_check(body: Annotated[Any, Body()] = None):
        """Ask the release feed for its latest release (see the module's docstring)."""
        if not isinstance(body, dict) or not isinstance(body.get("auto", False), bool) or set(body) - {"auto"}:
            raise HTTPException(422, detail='the body is {"auto": true or false}')
        try:
            return updates.check(auto=body.get("auto", False))
        except updates.NotAllowed as e:
            raise HTTPException(409, detail=str(e)) from None
        except updates.UpdateError as e:
            raise HTTPException(502, detail=str(e)) from None
        except OSError as e:
            raise HTTPException(500, detail=f"could not write {updates.FILE} in the settings folder: "
                                            f"{type(e).__name__}") from None
