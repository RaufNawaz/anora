"""The course in the app (anora.course; PLAN_1_0 0.4 COURSE; docs/VISION_1_0.md Move 7), for a project only:

    GET  /api/course                  {role, sees, ...} (role "none" for a bare frame). A student's project (it holds course_sheet.toml, made by
                                      `anora course pack`): role "student", title, tasks [{id, prompt, points}],
                                      lab (what a lab asks, or null) and the sheet as Markdown. Any other project: role "lecturer" and course, the
                                      project's course folder (course/) as {title, tasks (with the answers), sheet},
                                      or null before one is made.
    POST /api/course                  {title}: make the course folder (409 when there is one, or in a student's project)
    POST /api/course/task             {test, prompt, points?, tol?}: a task from a test of the log (400 for a test
                                      that is not there or did not run)
    POST /api/course/pack             {out}: a student's project written into the folder out (new or empty)
    POST /api/course/grade            {folder}: every .zip in the folder graded against this project, refitting each
                                      answer on its data and running no submitted code: {results, shared, table, csv}
    POST /api/course/debrief          {folder}: the forking-paths lab's debrief from the students' zips (course.debrief):
                                      {outcome, rows, curve, entry}
    POST /api/course/handin           a student's Hand in: the zip, verified first ({ok, name, download, checks}); 409
                                      with the reason when it does not verify
    GET  /api/course/handin/{name}.zip  that zip

Every POST passes the app's WriteGuard. sees is the sentence the sheet starts with and Log shows beside Hide.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse

from anora import course as cs
from anora import project as anora_project

NAME = re.compile(r"^\d{8}T\d{6}Z(-\d+)?$")


def add_course_routes(app: FastAPI, project_dir) -> None:
    """Register the endpoints above. project_dir: the project's folder, or None for a bare frame."""
    lock = threading.Lock()          # one hand-in, pack or grading at a time

    def root() -> Path:
        if project_dir is None:
            raise HTTPException(404, detail="a course belongs to a project; this server is serving a frame folder")
        return Path(project_dir)

    def course_dir() -> Path:
        r = root()
        if cs.student(r) is not None:
            raise HTTPException(409, detail="this is a student's project: its course is the lecturer's to change")
        return r / cs.FOLDER

    def field(body, key: str, kind=str, need: bool = True):
        v = (body or {}).get(key) if isinstance(body, dict) else None
        if v is None and not need:
            return None
        if not isinstance(v, kind) or isinstance(v, bool) or (kind is str and not v.strip()):
            raise HTTPException(422, detail=f"{key}: required")
        return v

    def call(f, *a, **k):
        try:
            return f(*a, **k)
        except cs.CourseError as e:
            raise HTTPException(409 if "already exists" in str(e) or "student's" in str(e) else 400,
                                detail=str(e)) from None
        except anora_project.ProjectError as e:
            raise HTTPException(400, detail=str(e)) from None

    @app.get("/api/course")
    def course_state():
        if project_dir is None:                           # a bare frame: no course, and no error for the page to log
            return {"role": "none", "sees": cs.SEES}
        r = root()
        s = cs.student(r)
        if s is not None:
            return {"role": "student", "sees": cs.SEES, "title": s["course"]["title"], "tasks": s["task"],
                    "lab": cs.lab_prompt(s), "sheet": cs.readme(s)}
        d = r / cs.FOLDER
        if not (d / cs.COURSE).is_file():
            return {"role": "lecturer", "sees": cs.SEES, "course": None}
        c = call(cs.load, d)
        return jsonable_encoder({"role": "lecturer", "sees": cs.SEES, "course": {
            "title": c["course"]["title"], "tasks": c["task"], "lab": c["course"].get("lab"), "sheet": cs.readme(c)}})

    @app.post("/api/course")
    def course_new(body: Annotated[Any, Body()] = None):
        call(cs.new, course_dir(), field(body, "title").strip())
        return course_state()

    @app.post("/api/course/task")
    def course_task(body: Annotated[Any, Body()] = None):
        d = course_dir()
        points = field(body, "points", (int, float), need=False)
        tol = field(body, "tol", (int, float), need=False)
        t = call(cs.task_from_test, d, root(), str(field(body, "test", (str, int))), field(body, "prompt").strip(),
                 1 if points is None else points, cs.TOL if tol is None else tol)
        return jsonable_encoder({"task": t, "course": course_state()["course"]})

    @app.post("/api/course/pack")
    def course_pack(body: Annotated[Any, Body()] = None):
        d = course_dir()
        with lock:
            res = call(cs.pack, d, root(), Path(field(body, "out")).expanduser())
        return {"out": str(res["out"]), "left_out": res["left_out"]}

    @app.post("/api/course/grade")
    def course_grade(body: Annotated[Any, Body()] = None):
        d = course_dir()
        with lock:
            res = call(cs.grade_folder, d, Path(field(body, "folder")).expanduser(), root())
        for r in res["results"]:
            r.pop("hashes", None)                     # the log lines' hashes: only shared() reads them
        return jsonable_encoder(res)

    @app.post("/api/course/debrief")
    def course_debrief(body: Annotated[Any, Body()] = None):
        d = course_dir()
        with lock:
            res = call(cs.debrief, d, Path(field(body, "folder")).expanduser(), root())
        return jsonable_encoder(res)

    @app.post("/api/course/handin")
    def course_handin():
        with lock:
            try:
                res = cs.hand_in(root())
            except anora_project.ProjectError as e:      # CourseError is one: the reason the zip was not handed in
                raise HTTPException(409, detail=str(e)) from None
        return {"ok": True, "name": res["name"], "download": f"/api/course/handin/{res['name']}.zip",
                "checks": res["checks"]}

    @app.get("/api/course/handin/{name}.zip")
    def course_handin_zip(name: str):
        path = root() / cs.HANDIN / f"{name}.zip"
        if not NAME.match(name) or not path.is_file():      # only a hand-in's own name: no path leaves build/handin
            raise HTTPException(404, detail=f"no hand-in {name!r}")
        return FileResponse(path, media_type="application/zip", filename=f"handin_{name}.zip")
