"""The column drawn on the map, kept per project (docs/SPEC_SETTINGS.md Call 7, Rauf's ruling of 27 December 2026): in
the project's build/view.json (build/ is not tracked: never the log, never git), so each project reopens showing its own
column on any port and under the launcher, where the browser's storage was one key per origin.

    GET /api/view   {"layer": {"key", "column"} or null, "stored": bool}: the column the file names when the project
                    still has it (a dataset with a layer and that column), else null; stored: the file is there
    PUT /api/view   {"layer": {"key", "column"} or null}: written (whole, through a temporary file) and answered as
                    GET; a column the project does not have is dropped (null stored), other fields too; 422 for a body
                    that is not such an object; 404 serving a bare frame folder; a write, so behind the write guard

What the address names (#data=...) still wins on the page; this is what a project opens with when it names none.
"""
from __future__ import annotations

import json
import os
import threading
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException

VIEW_FILE = "view.json"


def add_view_routes(app: FastAPI, proj) -> None:
    """Register GET and PUT /api/view for a project (proj None: a bare frame folder, which keeps none)."""
    from anora.ingest import recipe as rc

    def valid(layer) -> dict | None:
        """The layer as {key, column} when the project has that column in a dataset with a layer, else None."""
        if proj is None or not isinstance(layer, dict):
            return None
        key, column = layer.get("key"), layer.get("column")
        if not isinstance(key, str) or not isinstance(column, str) or key not in rc.list_keys(proj):
            return None
        try:
            has = column in rc.read_recipe(proj, key).column_names and rc.layer_path(proj, key).is_file()
        except Exception:  # noqa: BLE001 - a recipe that cannot be read draws nothing
            return None
        return {"key": key, "column": column} if has else None

    def path():
        return proj.build_dir / VIEW_FILE

    def state() -> dict:
        """What GET answers."""
        if proj is None or not path().is_file():
            return {"layer": None, "stored": False}
        try:
            got = json.loads(path().read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            got = None
        return {"layer": valid(got.get("layer")) if isinstance(got, dict) else None, "stored": True}

    @app.get("/api/view")
    def get_view():
        """The column this project draws on the map, if any."""
        return state()

    @app.put("/api/view")
    def put_view(body: Annotated[Any, Body()] = None):
        """Keep the column drawn (null: none) in build/view.json."""
        if proj is None:
            raise HTTPException(404, detail="a frame folder keeps no view; open a project")
        if not isinstance(body, dict) or "layer" not in body:
            raise HTTPException(422, detail='the body is {"layer": {"key": "...", "column": "..."}}, or {"layer": null}')
        p = path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{VIEW_FILE}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps({"v": 1, "layer": valid(body["layer"])}) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, p)                          # whole or not at all
        return state()
