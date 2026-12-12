"""The replication-package endpoints (anora.export), for a project only:

    GET  /api/export/manifest     what a package would hold ({path, what}) and what it leaves out ({what, why})
    POST /api/export              writes the package and its zip under build/exports/<timestamp>/; returns
                                  {name, path, zip, download: /api/export/<name>.zip, included, excluded}.
                                  Body optional: {paper_ids: [test ids]}, the tests paper/table.tex reports
                                  (the Paper section's "Export for submission"). Both are 400 while the plan blinds an outcome
    GET  /api/export/{name}.zip   the zip of an export made earlier; 403 while the plan blinds an outcome

The POST passes the app's WriteGuard like every other write. Exports are written one at a time.
"""
from __future__ import annotations

import re
import shutil
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse

from anora import project as anora_project
from anora.analysis import prereg
from anora.analysis.log import parse_id
from anora.export import ExportError, build_package, manifest, plan

NAME = re.compile(r"^\d{8}T\d{6}Z$")


def add_export_routes(app: FastAPI, project_dir) -> None:
    """Register the endpoints above. project_dir: the folder served, a project or a bare frame folder."""
    root = Path(project_dir)
    is_project = (root / anora_project.TOML_NAME).is_file()  # anora.toml: a project, not a frame
    exports = root / "build" / "exports"
    lock = threading.Lock()  # one export at a time, so the name check and the write below cannot race

    def need_project() -> Path:
        """The project folder, or 404 when a bare frame folder is served."""
        if not is_project:
            raise HTTPException(404, detail="a replication package belongs to a project; this server is serving a "
                                            "frame folder")
        return root

    def planned(paper_ids=None):
        """What the package would hold, or 400 with why it cannot be made."""
        try:
            return plan(need_project(), paper_ids=paper_ids)
        except anora_project.ProjectError as e:          # ExportError is one
            raise HTTPException(400, detail=str(e)) from None

    @app.get("/api/export/manifest")
    def export_manifest():
        """What a package would hold and what it leaves out."""
        return manifest(root, _plan=planned())

    @app.post("/api/export")
    def export(body: Annotated[Any, Body()] = None):
        """Write the package and its zip under build/exports/<UTC timestamp>/."""
        raw = (body or {}).get("paper_ids") if isinstance(body, dict) else None
        ids = list(dict.fromkeys(parse_id(str(x)) for x in raw)) if isinstance(raw, list) else None
        if raw is not None and (ids is None or None in ids):
            raise HTTPException(422, detail="paper_ids must be a list of test ids (rauf-3)")
        with lock:
            pl = planned(ids)
            name = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            out = exports / name
            if out.exists():
                raise HTTPException(409, detail=f"an export named {name} exists; try again in a second")
            try:
                build_package(root, out, make_zip=True, _plan=pl)
            except ExportError as e:
                raise HTTPException(400, detail=str(e)) from None
            except BaseException:
                # a half-written package must not pass for a whole one
                shutil.rmtree(out, ignore_errors=True)
                out.with_name(name + ".zip").unlink(missing_ok=True)
                raise
        m = manifest(root, _plan=pl)
        return {"name": name, "path": str(out), "zip": str(out.with_name(name + ".zip")),
                "download": f"/api/export/{name}.zip", "included": m["included"], "excluded": m["excluded"]}

    @app.get("/api/export/{name}.zip")
    def export_zip(name: str):
        """The zip of an export made earlier."""
        need_project()
        hit = prereg.state(root)["blinded"]
        if hit:     # a zip made before blinding was switched on holds the outcome's values
            raise HTTPException(403, detail=f"outcome blinding is on until the plan is sealed, and a package holds "
                                            f"{', '.join(hit)}; `anora plan seal` lifts it")
        path = exports / f"{name}.zip"
        # Only a timestamp name is served, so no path can leave build/exports.
        if not NAME.match(name) or not path.is_file():
            raise HTTPException(404, detail=f"no export {name!r}")
        return FileResponse(path, media_type="application/zip", filename=f"anora_export_{name}.zip")
