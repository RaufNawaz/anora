"""The replication-package endpoints (anora.export), for a project only:

    GET  /api/export/manifest     what a package would hold ({path, what}) and what it leaves out ({what, why})
    POST /api/export              writes the package and its zip under build/exports/<timestamp>/; returns
                                  {name, path, zip, download: /api/export/<name>.zip, included, excluded}
    GET  /api/export/{name}.zip   the zip of an export made earlier

The POST passes the app's WriteGuard like every other write. Exports are written one at a time.
"""
from __future__ import annotations

import re
import shutil
import threading
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from anora import project as anora_project
from anora.export import ExportError, build_package, manifest, plan

NAME = re.compile(r"^\d{8}T\d{6}Z$")


def add_export_routes(app: FastAPI, project_dir) -> None:
    root = Path(project_dir)
    is_project = (root / anora_project.TOML_NAME).is_file()
    exports = root / "build" / "exports"
    lock = threading.Lock()

    def need_project() -> Path:
        if not is_project:
            raise HTTPException(404, detail="a replication package belongs to a project; this server is serving a "
                                            "frame folder")
        return root

    def planned():
        try:
            return plan(need_project())
        except anora_project.ProjectError as e:          # ExportError is one
            raise HTTPException(400, detail=str(e)) from None

    @app.get("/api/export/manifest")
    def export_manifest():
        return manifest(root, _plan=planned())

    @app.post("/api/export")
    def export():
        with lock:
            pl = planned()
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
        need_project()
        path = exports / f"{name}.zip"
        if not NAME.match(name) or not path.is_file():
            raise HTTPException(404, detail=f"no export {name!r}")
        return FileResponse(path, media_type="application/zip", filename=f"anora_export_{name}.zip")
