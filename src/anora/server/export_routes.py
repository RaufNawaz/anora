"""The replication-package endpoints (anora.export), for a project only:

    GET  /api/export/manifest     what a package would hold ({path, what}) and what it leaves out ({what, why})
    POST /api/export              writes the package and its zip under build/exports/<timestamp>/; returns
                                  {name, path, zip, download: /api/export/<name>.zip, included, excluded}
    GET  /api/export/{name}.zip   the zip of an export made earlier
    POST /api/export/submit       Ready to submit (anora.export.submit): the package and zip as POST /api/export
                                  writes them, checked in a clean folder by its verify_package.py and by anora
                                  verify in every language installed, and the referee's view beside the zip
                                  (<name>.referee.md); returns {name, download, report_download, ok, checks, care,
                                  report}
    GET  /api/export/{name}.referee.md   that referee's view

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
from anora.export import submit as sb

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

    def planned():
        """What the package would hold, or 400 with why it cannot be made."""
        try:
            return plan(need_project())
        except anora_project.ProjectError as e:          # ExportError is one
            raise HTTPException(400, detail=str(e)) from None

    @app.get("/api/export/manifest")
    def export_manifest():
        """What a package would hold and what it leaves out."""
        return manifest(root, _plan=planned())

    @app.post("/api/export")
    def export():
        """Write the package and its zip under build/exports/<UTC timestamp>/."""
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

    @app.post("/api/export/submit")
    def ready_to_submit():
        """Build the package, verify it in a clean folder and write the referee's view (anora.export.submit)."""
        with lock:
            need_project()
            name = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            if (exports / name).exists():
                raise HTTPException(409, detail=f"an export named {name} exists; try again in a second")
            try:
                res = sb.ready(root, exports, name)
            except anora_project.ProjectError as e:          # ExportError is one
                raise HTTPException(400, detail=str(e)) from None
        return {"name": name, "download": f"/api/export/{name}.zip",
                "report_download": f"/api/export/{name}.referee.md",
                **{k: res[k] for k in ("ok", "checks", "care", "report")}}

    @app.get("/api/export/{name}.referee.md")
    def export_report(name: str):
        """The referee's view written by Ready to submit."""
        need_project()
        path = exports / f"{name}{sb.REPORT}"
        if not NAME.match(name) or not path.is_file():
            raise HTTPException(404, detail=f"no referee's view {name!r}")
        return FileResponse(path, media_type="text/markdown; charset=utf-8", filename=f"anora_referee_{name}.md")

    @app.get("/api/export/{name}.zip")
    def export_zip(name: str):
        """The zip of an export made earlier."""
        need_project()
        path = exports / f"{name}.zip"
        # Only a timestamp name is served, so no path can leave build/exports.
        if not NAME.match(name) or not path.is_file():
            raise HTTPException(404, detail=f"no export {name!r}")
        return FileResponse(path, media_type="application/zip", filename=f"anora_export_{name}.zip")
