"""The crosswalk endpoints (anora.ingest.crosswalk), for a project only:

    GET  /api/crosswalks
            [{key, file, sha256, format, id_column, name_column, level, level_name, sliver_tolerance,
              counts ({kind: n}: old units by kind; "new": frame units no old unit covers; "sliver":
              pieces), checks, failed, built}]
    GET  /api/crosswalks/{key}
            the same for one crosswalk, with rows: [{old_id, old_name, unit_id, unit_name, level,
            share_of_old, share_of_new (null on no-match and new rows), kind}]
    POST /api/crosswalks
            {sha256 + filename of an upload (POST /api/datasets?filename=NAME stores and previews
             it), id_column, name_column, level, key, tolerance}: builds the crosswalk; returns what
            GET /api/crosswalks/{key} returns

Bridging a table through a crosswalk is POST /api/datasets/{key}/add with kind "bridged"
(ingest_routes). Writes pass app.py's WriteGuard; errors are as docs/API.md's "Errors" gives them (422 a body
without its fields, 404 no such crosswalk or upload, 400 a crosswalk that cannot be built).
"""
from __future__ import annotations

import threading
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from anora import graph
from anora import project as anora_project
from anora.server import common


def add_crosswalk_routes(app: FastAPI, proj) -> None:
    """Register the endpoints above. proj: the project, or None when serving a bare frame folder."""
    from anora.ingest import crosswalk as cw

    lock = threading.Lock()  # one crosswalk build at a time: each writes the project's files

    def need_project():
        """The project, or 404 when a bare frame folder is served."""
        return common.need_project(proj, "crosswalks belong to a project")

    @app.get("/api/crosswalks")
    def crosswalks():
        """Every crosswalk with its counts and checks."""
        p = need_project()
        return JSONResponse(jsonable_encoder([cw.describe(p, k) for k in cw.list_crosswalks(p)]))

    @app.get("/api/crosswalks/{key}")
    def crosswalk(key: str):
        """One crosswalk with its rows; 404 when there is none by that key."""
        p = need_project()
        try:
            return JSONResponse(jsonable_encoder(cw.describe(p, key, rows=True)))
        except anora_project.ProjectError as e:
            raise HTTPException(404, detail=str(e)) from None

    @app.post("/api/crosswalks")
    def build(body: Annotated[dict, Body()]):
        """Build a crosswalk from an earlier upload of the old units' boundaries."""
        p = need_project()
        if not body.get("id_column"):
            raise HTTPException(422, detail="sha256 (an upload's 64-character hash), filename and id_column are required")
        name, path = common.upload_path(p, body.get("sha256"), body.get("filename"))
        with lock:
            try:
                level = body.get("level")
                xw = cw.build_crosswalk(p, path, str(body["id_column"]), body.get("name_column") or None,
                                        None if level is None else int(level), key=body.get("key") or None,
                                        tolerance=float(body.get("tolerance", cw.SLIVER_TOLERANCE)), filename=name)
            except (TypeError, ValueError) as e:
                raise HTTPException(422, detail=f"level must be a number and tolerance a share: {e}") from None
            except anora_project.ProjectError as e:          # IngestError is one
                raise HTTPException(common.status_of(e), detail=str(e)) from None
            graph.note_built(p, f"crosswalk:{xw.key}")  # tell `anora rebuild` this step is up to date
        return JSONResponse(jsonable_encoder(cw.describe(p, xw.key, rows=True)))
