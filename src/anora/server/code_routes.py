"""The workbench's endpoints, all under /api/code (a project only; anora.workbench; the table in
docs/PLAN_WORKBENCH_CONTRACT.md):

    GET    /state                   the language, the languages found here, its extension, each level's main file
    PUT    /language    {language}  set [code] language in anora.toml; the state
    GET    /tree                    {entries}: as files.tree
    GET    /file?path=              as files.read
    PUT    /file        {path, text, base_sha256}               {path, sha256}; 409 when the file is not base_sha256's
                                                                 version now (null: no file was read); 422 without it
    POST   /file        {path, unit}                            201, as files.read (unit null: a note)
    POST   /rename      {from, to}                              {path}
    DELETE /file?path=                                          204
    POST   /run         {path}                                  202 {id}; the run queued (one at a time)
    GET    /runs/{id}                                           a Run result, state "running" until it ends
    POST   /keep        {run: id, picks: [{name, label, replace}]}            {kept}
    POST   /add-to-main {path, write, base_sha256}              {main, before, after, sha256}; base_sha256 as in PUT
                                                                 when write is true (the sha256 shown)
    POST   /run-all                                             202 {ids}: each main file in turn

Errors are {"detail"}: 400 a bad request (a path outside code/ or the project included), 404 no such file or run,
409 a conflict, 422 a write without base_sha256, 403 a run result while the plan blinds a variable its file names. The write guard (the launch's
token in X-Anora, anora.server.token, and the page's own Origin) covers every route that is not GET, as it does the
whole server.
"""
from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response

from anora import workbench as wb
from anora.analysis import jobs as jb
from anora.workbench import conjecture, files
from anora.workbench import run as wr
from anora.workbench import variables as wv


def add_code_routes(app: FastAPI, project_dir) -> list[Callable[[], None]]:
    """Register the routes above. project_dir: the project's folder, or None for a bare frame (every route 404).
    Returns what stops the run queue."""
    root = Path(project_dir) if project_dir is not None else None
    queue = jb.Jobs("code")
    live: dict[str, dict] = {}          # runs queued or running, until their result is saved
    lock = threading.Lock()

    def call(fn, *args, **kw):
        """fn(*args, **kw) for the project, its WorkbenchError as an HTTP error."""
        if root is None:
            raise HTTPException(404, detail="the code workbench belongs to a project; this server is serving a frame folder")
        try:
            return fn(root, *args, **kw)
        except wb.Blinded as e:
            raise HTTPException(403, detail=str(e)) from None
        except wb.NotFound as e:
            raise HTTPException(404, detail=str(e)) from None
        except wb.Conflict as e:
            raise HTTPException(409, detail=str(e)) from None
        except wb.WorkbenchError as e:
            raise HTTPException(400, detail=str(e)) from None

    def need(body, *keys) -> list:
        """The body's values for keys, 400 when the body is not an object or one is missing."""
        if not isinstance(body, dict) or any(k not in body for k in keys):
            raise HTTPException(400, detail=f"the body must be a JSON object with {', '.join(keys)}")
        return [body[k] for k in keys]

    def base(body) -> str | None:
        """The body's base_sha256, 422 without one: no client writes a file without saying which version it read."""
        if not isinstance(body, dict) or "base_sha256" not in body:
            raise HTTPException(422, detail="send base_sha256, the file's sha256 as it was read (null: there was no "
                                            "file)")
        if body["base_sha256"] is not None and not isinstance(body["base_sha256"], str):
            raise HTTPException(422, detail="base_sha256 is the file's sha256 as text, or null")
        return body["base_sha256"]

    def queued(rel: str) -> str:
        """Queue a run of rel (checked first, so a bad path answers now) and return its id."""
        call(wr.runnable, rel)
        run_id = uuid.uuid4().hex[:12]
        with lock:
            # The Run result's whole shape from the start, so the page can read new and refused while it runs.
            live[run_id] = {"id": run_id, "path": rel, "unit": None, "language": None, "state": "running", "ok": False,
                            "seconds": None, "output": "", "error": None, "units": None, "dropped": None, "new": [],
                            "refused": []}

        def work():
            """Run it; whatever stops it before a result is saved is the result's error."""
            try:
                wr.run_file(root, rel, by="page", run_id=run_id)
            except Exception as e:
                with lock:
                    live[run_id].update(state="failed", error=str(e) or type(e).__name__)
                raise
            with lock:
                live.pop(run_id, None)

        queue.submit("code-run", work)
        return run_id

    @app.get("/api/code/state")
    def get_state():
        """The language and each level's main file."""
        return call(wb.state)

    @app.put("/api/code/language")
    def put_language(body: Annotated[Any, Body()]):
        """Set the project's code language."""
        [lang] = need(body, "language")
        call(wb.set_language, lang)
        return call(wb.state)

    @app.get("/api/code/tree")
    def tree():
        """Every file the editor lists."""
        return {"entries": call(files.tree)}

    @app.get("/api/code/file")
    def get_file(path: str):
        """One file's text and SHA-256."""
        return call(files.read, path)

    @app.put("/api/code/file")
    def put_file(body: Annotated[Any, Body()]):
        """Save a file under code/, refused when it changed on disk since base_sha256."""
        path, text = need(body, "path", "text")
        return call(files.write, path, text, base(body))

    @app.post("/api/code/file", status_code=201)
    def new_file(body: Annotated[Any, Body()]):
        """A new file, its table lines written (unit null: a note)."""
        [path] = need(body, "path")
        return call(files.create, path, body.get("unit"))

    @app.post("/api/code/rename")
    def rename(body: Annotated[Any, Body()]):
        """Move a file under code/; the variables it owns follow it."""
        src, dst = need(body, "from", "to")
        return call(files.rename, src, dst)

    @app.delete("/api/code/file", status_code=204)
    def delete(path: str):
        """Delete a file under code/ (409 while it owns kept variables)."""
        call(files.delete, path)
        return Response(status_code=204)

    @app.post("/api/code/run", status_code=202)
    def run(body: Annotated[Any, Body()]):
        """Queue a run of the file."""
        [path] = need(body, "path")
        return {"id": queued(path)}

    @app.get("/api/code/runs/{run_id}")
    def get_run(run_id: str):
        """The run's result, or its state while it is queued or running; 403 while it shows a blinded variable."""
        with lock:
            now = live.get(run_id)
        if now is not None:
            return dict(now)
        res = call(wr.load, run_id)
        hit = call(wr.blinded_in, res)
        if hit:
            raise HTTPException(403, detail=f"outcome blinding is on until the plan is sealed: {res['path']} names "
                                            f"{', '.join(hit)} (`anora plan seal` lifts it)")
        return JSONResponse(jsonable_encoder(res))

    @app.post("/api/code/keep")
    def keep(body: Annotated[Any, Body()]):
        """Keep the picked new variables of a run."""
        run_id, picks = need(body, "run", "picks")
        return {"kept": call(wv.keep, call(wr.load, str(run_id)), picks)}

    @app.post("/api/code/add-to-main")
    def add_to_main(body: Annotated[Any, Body()]):
        """The level's main file with the file's body appended: shown, or written when write is true."""
        [path] = need(body, "path")
        write = bool(body.get("write"))
        return call(conjecture.add_to_main, path, write, base(body) if write else None)

    @app.post("/api/code/run-all", status_code=202)
    def run_all():
        """Queue each main file in turn, in the order of the variables they own."""
        return {"ids": [queued(m) for m in call(conjecture.main_files)]}

    return [queue.shutdown]
