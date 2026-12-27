"""The launcher (PLAN_1_0 0.2, decision 1): `anora start` serves the start screen (web/src/Start.tsx) at / on a port
of its own, with no project; choosing a project mounts its app (anora.server.app.create_app, what `anora open` serves)
under /p/<id>/ in this process, and the page goes there; one project at a time (opening another unmounts the first).
docs/SPEC_LAUNCHER.md says how <id> is made and what an address that names no open project answers (decision 12).

Routes (JSON; behind the same HostGuard and WriteGuard as a project's server, anora.server.app):

    GET  /                         the built front end's index.html, marked <meta name="anora-start">, so main.tsx
                                   draws the start screen and not a project
    GET  /api/start                {version, recent: one card per recent project (anora.userconf's recent.json,
                                   in the settings folder, never in a project), providers, home}
    POST /api/start/open           {path}: the folder's project mounted (or kept, when it is the one open) ->
                                   {url: "/p/<id>/"}; 404 when the folder holds no project, 409 when its frame is
                                   not built
    GET, PUT /api/settings         the page's settings in the settings folder (anora.server.user_routes), as a project's
    POST /api/start/forget         {path}: off the recent list (the folder is not touched) -> {recent}
    POST /api/start/columns        {path}: a boundary file's columns and feature count, for New study's pickers
    POST /api/start/sample         {folder}: a job writing the sample (`anora demo`, offline) into the folder
    POST /api/start/new            {folder, country, provider, h3?, levels?, add_country_level?, country_name?}:
                                   a job fetching the boundaries, creating the project and building its frame; or
                                   {folder, study, level0, label?, h3?}: from the boundaries POST /api/start/parts read
    POST /api/start/parts, /api/start/hexagons
                                   New study's steps 2 and 3: the level-0 parts and the hexagons (study_steps)
    POST /api/start/build          {path}: a job building the frame of a project that has none
    POST /api/start/verify         {path}: a job checking a replication package (package_check)
    GET  /api/start/jobs/{id}      {state: queued | running | done | failed | cancelled, progress: {step, text, done,
                                   total}, result, error: one sentence}
    POST /api/start/jobs/{id}/cancel
                                   the job stops at its next check (a download between two chunks); a New study or
                                   sample cancelled, or failed, leaves no folder (or the empty folder it was given)
    POST /api/start/jobs/{id}/stop, /resume, /discard
                                   Checkpoints and Resume (PLAN_1_0 RESUME; docs/SPEC_LAUNCHER.md): stop keeps what
                                   the job finished; resume continues a stopped job, or one a restart left (its
                                   checkpoint); discard removes its checkpoint's folder only
    GET  /api/start/unfinished     {jobs: the checkpoints in the settings folder's jobs/ of jobs not running now}
    *    /p/<id>/...               the open project's own routes and page (ProjectMount); /p/<id> goes to /p/<id>/; a
                                   project not open answers 404 with NOT_OPEN
    GET  /manual/                  the manual (anora.server.manual), as `anora open` serves it

A refusal is one sentence in `detail`, as everywhere in Anora (a FetchError's first line, anora.fetch).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import shutil
import threading
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from anora import __version__, fetch, resume, userconf
from anora import project as proj
from anora.analysis.jobs import Handle, Jobs
from anora.applog import start as start_log
from anora.frame.providers import PROVIDER_LABELS, PROVIDER_NAMES
from anora.server import package_check, study_steps
from anora.server import token as launch
from anora.server.app import (
    ALLOWED_HOSTS,
    DEFAULT_PORT,
    DEFAULT_WEB_DIST,
    NOT_BUILT_PAGE,
    PACKAGE_WEB_DIST,
    CacheControl,
    HostGuard,
    WriteGuard,
    create_app,
)
from anora.server.ledger_routes import ContentSecurityPolicy
from anora.server.manual import add_manual
from anora.server.port import bind_port
from anora.server.user_routes import add_settings_routes

START_META = '<meta name="anora-start" content="1">'
ISO3 = re.compile(r"[A-Za-z]{3}")
# What New study says of each source (docs/VISION_1_0.md, "New study"), in PROVIDER_NAMES' order.
PROVIDER_NOTES = {"ocha": "OCHA's common operational boundaries, from HDX; needs the network",
                  "gadm": "fetched on this computer, never shared; needs the network",
                  "local": "boundary files on this computer (GeoPackage, shapefile, GeoJSON); no network"}
OUTLINE_POINTS = 400                # the most points a card's outline keeps
# What proj.load raises on an anora.toml it cannot read: ProjectError, and a hand-edited value int() refuses or a
# byte that is not UTF-8 (ValueError, UnicodeDecodeError among them), or a file it may not open.
LOAD_ERRORS = (proj.ProjectError, ValueError, OSError)


def first_line(text) -> str:
    """The first line of an error, the sentence the page shows."""
    return (str(text or "").strip().splitlines() or [""])[0]


# ---- the cards -----------------------------------------------------------------------------------------------------

_OUTLINES: dict[tuple[str, int], str | None] = {}


def outline(frame_dir: Path) -> str | None:
    """The study area's outline as an SVG path in a 100 x 100 box (x scaled by the cosine of the middle latitude),
    from the map's level-0 geometry (build/frame/display/level_0.geojson); None when there is none. Exterior rings
    only, thinned evenly to about OUTLINE_POINTS points. Cached by the file's time."""
    f = Path(frame_dir) / "display" / "level_0.geojson"
    try:
        key = (str(f), f.stat().st_mtime_ns)
    except OSError:
        return None
    if key in _OUTLINES:
        return _OUTLINES[key]
    try:
        gj = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    rings = []
    for feat in gj.get("features") or []:
        g = feat.get("geometry") or {}
        polys = [g.get("coordinates")] if g.get("type") == "Polygon" else g.get("coordinates") or []
        rings += [p[0] for p in polys if p and len(p[0]) >= 4]
    pts = [pt for r in rings for pt in r]
    if not pts:
        _OUTLINES[key] = None
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    k = math.cos(math.radians((min(ys) + max(ys)) / 2))
    w, h = (max(xs) - min(xs)) * k or 1e-9, (max(ys) - min(ys)) or 1e-9
    s = 96 / max(w, h)
    ox, oy = (100 - w * s) / 2, (100 - h * s) / 2
    every = max(1, math.ceil(len(pts) / OUTLINE_POINTS))
    out = []
    for r in rings:
        kept = r[::every]
        if len(kept) < 3:
            continue
        out.append("M" + " L".join(f"{ox + (x - min(xs)) * k * s:.1f} {oy + (max(ys) - y) * s:.1f}" for x, y, *_ in kept)
                   + "Z")
    _OUTLINES[key] = " ".join(out) or None
    return _OUTLINES[key]


def card(row: dict) -> dict:
    """What the start screen shows of one recent project: whether it is still there, its name (the study area's
    label, else the country's), country, source, whether its frame is built, how many tests its log holds, its
    outline, and a course's project's kind (anora.course.kind). Only what the folder says; nothing guessed."""
    folder = Path(row["path"])
    out = {"path": row["path"], "opened": row.get("opened"), "found": False}
    if not (folder / proj.TOML_NAME).is_file():
        return out
    try:
        p = proj.load(folder)
    except LOAD_ERRORS as e:
        return {**out, "found": True, "problem": first_line(e)}
    from anora.analysis.log import read_log
    from anora.course import kind as course_kind
    from anora.frame.io import META_FILE
    try:
        tests = len(read_log(folder))
    except (OSError, ValueError):
        tests = None
    return {**out, "found": True, "name": p.study_area_label or p.country_name, "country": p.country,
            "provider": PROVIDER_LABELS.get(p.provider, p.provider), "built": (p.frame_dir / META_FILE).is_file(),
            "tests": tests, "outline": outline(p.frame_dir), "read_only": p.read_only,
            **({"kind": k} if (k := course_kind(folder)) else {})}


# ---- the project, mounted under /p/<id>/ ---------------------------------------------------------------------------

NOT_OPEN = "This project is not open here; the start screen opens one project at a time, so open it there again."
NOT_OPEN_PAGE = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Anora</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 40rem; margin: 3rem auto; line-height: 1.5">
<h1>This project is not open</h1>
<p>{NOT_OPEN}</p>
<p><a href="/">Go to the start screen</a></p>
</body></html>
"""


def project_id(folder) -> str:
    """The folder's part of its address, /p/<id>/: the first 12 hexadecimal digits of the SHA-256 of its resolved path
    (os.path.normcase'd, so one folder on Windows has one id whatever its letters' case; UTF-8). The same folder has
    the same address whenever the launcher runs, so a bookmark or a copied link keeps its project."""
    key = os.path.normcase(str(Path(folder).resolve()))
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def _enter(app):
    """Run the mounted app's lifespan start (a sub-app is never sent one) on a loop of its own; returns its end, which
    stops the project's job queues as `anora open`'s end does."""
    loop = asyncio.new_event_loop()
    cm = app.router.lifespan_context(app)
    loop.run_until_complete(cm.__aenter__())

    def end():
        """The lifespan's end, on the loop it began on."""
        try:
            loop.run_until_complete(cm.__aexit__(None, None, None))
        finally:
            loop.close()
    return end


class ProjectMount:
    """The project this launcher has open: create_app(folder), the app `anora open` serves, mounted under /p/<id>/ in
    the launcher's own process (an ASGI app at /p). One project at a time, as the vision's launcher mounts one project
    app at a time (a frame in memory can be large): opening another unmounts the first and ends its job queues, and so
    does the launcher's end. The mounted app sees itself at the root, as under `anora open` (its routes, its HostGuard,
    WriteGuard, Content-Security-Policy and cache rules unchanged); /p/<id>/ of a project that is not open answers 404
    with NOT_OPEN (a page linking to the start screen, or JSON under api/), never another project's data."""

    def __init__(self, web_dist: Path | None = None, session: launch.Session | None = None):
        """Nothing open; web_dist the built front end each project's app serves (the launcher's own), session the
        launcher's, which each project's app takes (anora.server.token: one per process)."""
        self._lock = threading.Lock()
        self.web_dist = web_dist
        self.session = session
        self._open: tuple[str, object, object] | None = None      # (id, app, its lifespan's end)

    def open(self, folder: Path) -> str:
        """The folder's address, /p/<id>/, its project mounted (and another unmounted) unless it is the one open."""
        pid = project_id(folder)
        with self._lock:
            if self._open is not None and self._open[0] == pid:
                return f"/p/{pid}/"
            self._close()
            start_log(folder)             # the log file's paths relative to this project, as `anora open` does
            try:                          # any failure to read the project is the page's one sentence (a 422)
                app = create_app(Path(folder).resolve(), self.web_dist, session=self.session)
                self._open = (pid, app, _enter(app))
            except Exception as e:  # a missing frame file, a bad table: each one sentence
                raise ValueError(first_line(e) or type(e).__name__) from e
            return f"/p/{pid}/"

    def _close(self) -> None:
        """Unmount the open project, if any, ending its lifespan (under the lock)."""
        if self._open is not None:
            end = self._open[2]
            self._open = None
            end()

    def close(self) -> None:
        """Unmount the open project."""
        with self._lock:
            self._close()

    async def __call__(self, scope, receive, send):
        """Pass /p/<id>/... to the open project with the prefix taken off; /p/<id> to /p/<id>/; the rest NOT_OPEN."""
        if scope["type"] != "http":
            return
        rest = scope["path"][len(scope.get("root_path", "")):]     # "/<id>/api/project", "/<id>/", "/<id>"
        pid, slash, tail = rest.lstrip("/").partition("/")
        mounted = self._open
        if mounted is None or pid != mounted[0]:
            if tail.startswith("api/"):
                resp = JSONResponse({"detail": NOT_OPEN}, status_code=404)
            else:
                resp = HTMLResponse(NOT_OPEN_PAGE, status_code=404)
            await resp(scope, receive, send)
            return
        prefix = f"{scope.get('root_path', '')}/{pid}"
        if not slash:
            q = scope.get("query_string", b"").decode("latin-1")
            await RedirectResponse(f"{prefix}/" + (f"?{q}" if q else ""), status_code=307)(scope, receive, send)
            return
        raw = scope.get("raw_path") or scope["path"].encode("utf-8")
        cut = prefix.encode("utf-8")
        child = {**scope, "path": "/" + tail, "root_path": "",
                 "raw_path": raw[len(cut):] if raw.startswith(cut) else ("/" + tail).encode("utf-8")}
        await mounted[1](child, receive, send)


# ---- the jobs ------------------------------------------------------------------------------------------------------

def _folder(text, what: str = "the study") -> Path:
    """A new or empty folder named by its whole path; ValueError with the sentence the page shows otherwise."""
    t = str(text or "").strip()
    if not t:
        raise ValueError(f"Name a folder for {what}.")
    f = Path(t).expanduser()
    if not f.is_absolute():
        raise ValueError(f"Give the folder's whole path, such as {Path.home() / 'my-study'}.")
    if f.exists() and (not f.is_dir() or any(f.iterdir())):
        raise ValueError(f"{f} is not empty; {what} goes into a new or empty folder, so nothing of yours is changed.")
    return f.resolve()


def _undo(folder: Path, existed: bool) -> None:
    """After a cancelled or failed build: the folder removed when the job made it, else emptied (it was empty)."""
    if not existed:
        shutil.rmtree(folder, ignore_errors=True)
        return
    for child in folder.iterdir() if folder.is_dir() else []:
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)


def _h3(h3) -> int | None:
    """New study's H3 resolution: None when blank; ValueError unless a whole number from 1 to 15."""
    if h3 not in (None, "") and (not str(h3).isdigit() or not 1 <= int(h3) <= 15):
        raise ValueError(f"H3 resolution {h3} is not a whole number from 1 to 15.")
    return None if h3 in (None, "") else int(h3)


def study_spec(body, folder: bool = True) -> dict:
    """New study's form, checked before any job starts: ValueError with one sentence for the first thing wrong.
    folder False: step 1's form, for reading the boundaries (no folder, no H3); a body naming a `study` (boundaries
    already read): the folder, the H3 resolution and study_steps.chosen."""
    if not isinstance(body, dict):
        raise ValueError("New study takes a JSON object.")  # noqa: TRY004 - one error type, its sentence shown
    folder = _folder(body.get("folder")) if folder else None
    if body.get("study") is not None:
        return {"folder": folder, "h3": _h3(body.get("h3")), **study_steps.chosen(body)}
    provider = str(body.get("provider") or "").strip().lower()
    if provider not in PROVIDER_NAMES:
        raise ValueError(f"Choose where the boundaries come from: {', '.join(PROVIDER_LABELS[p] for p in PROVIDER_NAMES)}.")
    country = str(body.get("country") or "").strip().upper()
    if not ISO3.fullmatch(country):
        raise ValueError(f"{country or 'The country'} is not a three-letter ISO code (such as PAK).")
    spec = {"folder": folder, "provider": provider, "country": country, "h3": _h3(body.get("h3"))}
    if provider != "local":
        return spec
    levels = body.get("levels") or []
    if not levels:
        raise ValueError("Your own files need at least one level: a file, its id column and its name column.")
    for i, lv in enumerate(levels, 1):
        if not isinstance(lv, dict) or not Path(str(lv.get("path") or "")).expanduser().is_file():
            raise ValueError(f"Level {i}: no file at {(lv or {}).get('path') or '(no path given)'}.")
        if not lv.get("id_column") or not lv.get("name_column"):
            raise ValueError(f"Level {i}: choose its id column and its name column.")
    return {**spec, "levels": levels, "add_country_level": bool(body.get("add_country_level")),
            "country_name": str(body.get("country_name") or "").strip()}


def _provider(spec: dict):
    """(the provider, the [local] table for anora.toml or None) for a checked New study."""
    if spec["provider"] != "local":
        from anora.frame.providers import choose_provider
        return choose_provider(spec["country"], spec["provider"])[0], None
    from anora.frame.providers.local import LocalLevel, LocalProvider
    levels = [LocalLevel(path=Path(str(lv["path"])).expanduser(), id_column=str(lv["id_column"]),
                         name_column=str(lv["name_column"]), parent_column=lv.get("parent_column") or None,
                         name=str(lv.get("name") or "")) for lv in spec["levels"]]
    kw = {"add_country_level": spec["add_country_level"], "country_name": spec["country_name"]}
    return (LocalProvider(levels, **kw, licence="", publisher=""),
            proj.local_levels_to_toml(levels, **kw, licence="", publisher=""))


def new_study(h: Handle, spec: dict) -> dict:
    """The New study job: fetch the boundaries into the folder (a download shows its bytes and stops mid-file when
    cancelled), or copy in those step 1 read (spec["staged"]), write the project with the level-0 parts chosen and its
    label, build its frame and run the checks (cli.build_project, stopping between steps). Cancelled or failed, it
    leaves no folder, or the empty folder it was given."""
    from anora import cli
    folder = _folder(str(spec["folder"]))   # again: an earlier job may have filled it since the form was checked
    existed = folder.exists()               # and empty, so undoing empties only what this job wrote
    token = fetch.on_chunk.set(lambda name, done, total: h.progress("fetch", f"Fetching {name}", done, total))
    try:
        if spec.get("staged") is not None:
            h.progress("fetch", "Copying the boundaries read into the study")
            bs, local = study_steps.into(spec["staged"], folder / "build" / "sources"), spec["staged"].local
        else:
            h.progress("fetch", "Asking for the boundaries")
            provider, local = _provider(spec)
            bs = proj.fetch_boundaries(provider.name, spec["country"], folder / "build" / "sources", provider=provider,
                                       cache_dir=None if local is not None else proj.cache_dir_from_env())
        h.progress("create", f"Writing the project for {bs.country_name}")
        p = proj.create(folder, bs, h3_res=spec["h3"], local=local, level0=spec.get("level0"),
                        study_area_label=spec.get("label", ""))
        code = cli.build_project(p, step=lambda text: h.progress("frame", text))
    except BaseException:
        _undo(folder, existed)
        raise
    finally:
        fetch.on_chunk.reset(token)
    userconf.add_recent(folder)
    if spec.get("token"):
        study_steps.release(spec["token"])
    return {"path": str(folder), "name": p.study_area_label or p.country_name,
            "checks": "pass" if code == cli.EXIT_OK else "fail"}


def sample_job(h: Handle, folder: Path) -> dict:
    """The sample (`anora demo`, offline) written into the folder, each line it says shown; cancelled, it stops at
    its next line and anora.sample removes what it wrote."""
    from anora import sample
    p = sample.build(folder, say=lambda m: h.progress("sample", str(m).strip()))
    userconf.add_recent(p.folder)
    return {"path": str(p.folder)}


def build_job(h: Handle, folder: Path) -> dict:
    """The frame of a project that has none, built (cli.build_project): a download shows its bytes and stops
    mid-file when cancelled, and the build stops between steps. Refused, as `anora frame build` refuses, for a
    project a newer Anora saved (PLAN_1_0 A15). Cancelled or failed, the frame folder it made is removed, so a
    frame whose checks never ran is never read as built."""
    from anora import cli
    p = proj.load(folder)
    if p.read_only:
        raise proj.ProjectError(p.read_only)
    from anora.frame.io import META_FILE
    if (p.frame_dir / META_FILE).is_file():         # an earlier job built it since this one was asked for
        raise proj.ProjectError(f"The frame of {folder} is already built; open it.")
    existed = p.frame_dir.exists()
    token = fetch.on_chunk.set(lambda name, done, total: h.progress("fetch", f"Fetching {name}", done, total))

    def step(text: str) -> None:
        """The build's step shown; the boundaries are in hand once the frame is being built (the checkpoint's
        "fetch": a resumed build reuses them by their .sha256, then builds the frame from its start)."""
        if h.checkpoint is not None and not text.startswith("Reading the boundaries"):
            h.checkpoint.done("fetch")
        h.progress("frame", text)
    try:
        code = cli.build_project(p, step=step)
    except BaseException:
        if not existed:
            shutil.rmtree(p.frame_dir, ignore_errors=True)
        else:
            (p.frame_dir / META_FILE).unlink(missing_ok=True)
        raise
    finally:
        fetch.on_chunk.reset(token)
    return {"path": str(folder), "checks": "pass" if code == cli.EXIT_OK else "fail"}


# ---- Checkpoints and Resume (PLAN_1_0 RESUME) ----------------------------------------------------------------------

# The start screen's jobs that keep a checkpoint, and how each starts again from its arguments: step 1's read (each file
# fetched is a step) and a frame build (its downloads, then the build from its start).
RESUMABLE = {"new-study-parts": lambda a: (study_steps.read_job, a["spec"]),
             "frame-build": lambda a: (build_job, Path(a["path"]))}


def _args(kind: str, arg) -> dict:
    """What a checkpoint keeps to start the job again: step 1's form, or the project's folder."""
    return {"spec": arg} if kind == "new-study-parts" else {"path": str(arg)}


def submit_checkpointed(jobs: Jobs, kind: str, fn, arg, job_id: str | None = None) -> str:
    """Queue fn(handle, arg) with a checkpoint in the settings folder's jobs/<id>/ (anora.resume), so a limit or the
    start screen stopping leaves it resumable, after a restart too. job_id: a checkpoint's, to start it again."""
    import uuid
    job_id = job_id or uuid.uuid4().hex[:16]
    cp = resume.find(resume.settings_jobs(), job_id) or resume.Checkpoint.new(
        resume.settings_jobs(), job_id, kind, _args(kind, arg), splittable=True)
    return jobs.submit(kind, fn, arg, handle=True, checkpoint=cp, job_id=job_id)


def add_resume_routes(app, jobs: Jobs, status_of) -> None:
    """GET /api/start/unfinished and POST /api/start/jobs/{id}/stop, /resume and /discard (see the module's
    docstring)."""

    @app.get("/api/start/unfinished")
    def unfinished():
        """The jobs stopped by a limit or by the start screen stopping, with their checkpoints, oldest first."""
        return {"jobs": [c.view() for c in resume.unfinished(resume.settings_jobs(), live=jobs.live())
                         if c.read().get("kind") in RESUMABLE]}

    @app.post("/api/start/jobs/{job_id}/stop")
    def stop(job_id: str):
        """Stop the job and keep what it finished: one waiting out a limit stops waiting."""
        return status_of(job_id, jobs.stop(job_id))

    @app.post("/api/start/jobs/{job_id}/resume")
    def resume_(job_id: str):
        """Continue a stopped job from its checkpoint; one a restart left is queued again under its id."""
        try:
            got = jobs.resume(job_id)               # a job of this run, stopped
        except ValueError as e:
            raise HTTPException(409, first_line(e)) from None
        if got is not None:
            return {"job": job_id, **status_of(job_id, got)}
        cp = resume.find(resume.settings_jobs(), job_id)
        if cp is None or cp.read().get("kind") not in RESUMABLE:
            raise HTTPException(404, f"No unfinished job {job_id} to resume.")
        kind = cp.read()["kind"]
        fn, arg = RESUMABLE[kind](cp.read()["args"])
        return {"job": submit_checkpointed(jobs, kind, fn, arg, job_id)}

    @app.post("/api/start/jobs/{job_id}/discard")
    def discard(job_id: str):
        """Remove a stopped job's checkpoint folder (and nothing else); a job still running is refused."""
        if job_id in jobs.live():
            raise HTTPException(409, "The job is still running; stop or cancel it first.")
        jobs.cancel(job_id)                         # a stopped job of this run: cancelled, its checkpoint removed
        cp = resume.find(resume.settings_jobs(), job_id)
        if cp is not None:
            cp.discard()
        return {"discarded": job_id}


# ---- the app -------------------------------------------------------------------------------------------------------

def _project_folder(body) -> Path:
    """The folder a body's "path" names, which must hold a project (404 otherwise)."""
    t = str((body or {}).get("path") or "").strip()
    if not t:
        raise HTTPException(422, "Type the folder's path.")
    f = Path(t).expanduser()
    if not (f / proj.TOML_NAME).is_file():
        raise HTTPException(404, f"{f} holds no Anora project (no {proj.TOML_NAME}).")
    return f.resolve()


def create_launcher(web_dist: Path | None = None, opener=None, session: launch.Session | None = None) -> FastAPI:
    """The launcher's app. opener(folder) -> address opens the folder's project (by default ProjectMount's open, which
    mounts it under /p/<id>/ in this process; the tests pass their own); session the launch's one-time link and cookie
    (anora.server.token), a new one when None."""
    from anora.frame.io import META_FILE
    dist = Path(web_dist) if web_dist is not None else next(
        (d for d in (PACKAGE_WEB_DIST, DEFAULT_WEB_DIST) if (d / "index.html").is_file()), DEFAULT_WEB_DIST)
    session = session or launch.Session()   # the launcher's, and the project's it mounts (anora.server.token)
    mount = ProjectMount(dist, session)
    opener = opener or mount.open
    jobs = Jobs("start")

    def stop():
        """On shutdown: every job stopped (a running one stops at its next check: one with a checkpoint keeps it,
        the others undo what they wrote), the job queue, and the open project unmounted (its own job queues stopped)."""
        jobs.stop_all()                 # a job with a checkpoint keeps it, for Resume after the restart
        jobs.shutdown()
        mount.close()
        study_steps.release()

    @asynccontextmanager
    async def lifespan(_app):
        """Stop the jobs and unmount the project when the launcher stops (in a thread: the project's lifespan ends on
        a loop of its own)."""
        yield
        await run_in_threadpool(stop)

    app = FastAPI(title="Anora", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(CacheControl)
    app.add_middleware(WriteGuard, session=session)
    app.add_middleware(HostGuard)          # after the policy, the first to run
    app.add_middleware(ContentSecurityPolicy, index=dist / "index.html")   # outermost: refusals carry it too

    def checked(fn, *args):
        """fn(*args), its ValueError the page's 422 sentence."""
        try:
            return fn(*args)
        except ValueError as e:
            raise HTTPException(422, first_line(e)) from None

    @app.get("/api/start")
    def start():
        """The cards of the recent projects, New study's sources, and the home folder for the placeholders."""
        return {"version": __version__, "recent": [card(r) for r in userconf.recent()], "home": str(Path.home()),
                "providers": [{"name": n, "label": PROVIDER_LABELS[n], "note": PROVIDER_NOTES[n]}
                              for n in PROVIDER_NAMES]}

    @app.post("/api/start/open")
    def open_(body: Annotated[dict | None, Body()] = None):
        """The project's address, /p/<id>/, the project mounted there when it is not the one open."""
        folder = _project_folder(body)
        try:
            p = proj.load(folder)
        except LOAD_ERRORS as e:
            raise HTTPException(422, first_line(e)) from None
        if not (p.frame_dir / META_FILE).is_file():
            if p.read_only:                 # no frame can be built in it here, so none is offered
                raise HTTPException(422, first_line(p.read_only))
            raise HTTPException(409, f"No frame is built in {folder} yet.")
        url = checked(opener, folder)
        userconf.add_recent(folder)
        return {"url": url, "path": str(folder)}

    @app.post("/api/start/forget")
    def forget(body: Annotated[dict | None, Body()] = None):
        """Off the recent list; the folder is not touched."""
        return {"recent": [card(r) for r in userconf.forget_recent(str((body or {}).get("path") or ""))]}

    @app.post("/api/start/columns")
    def columns(body: Annotated[dict | None, Body()] = None):
        """A boundary file's columns (not its geometry) and how many features it holds."""
        import pyogrio
        f = Path(str((body or {}).get("path") or "")).expanduser()
        if not f.is_file():
            raise HTTPException(404, f"No file at {f}.")
        try:
            info = pyogrio.read_info(f)
        except Exception as e:  # noqa: BLE001 - whatever GDAL says, the person's answer is one sentence
            raise HTTPException(422, f"{f.name} could not be read as boundaries: {first_line(e)}") from None
        return {"columns": [str(c) for c in info["fields"]], "features": int(info["features"])}

    @app.post("/api/start/sample")
    def sample(body: Annotated[dict | None, Body()] = None):
        """A job writing the sample into a new or empty folder."""
        folder = checked(_folder, (body or {}).get("folder"), "the sample")
        return {"job": jobs.submit("sample", sample_job, folder, handle=True)}

    @app.post("/api/start/new")
    def new(body: Annotated[dict | None, Body()] = None):
        """A job making a new study: fetch, project, frame, checks."""
        spec = checked(study_spec, body)
        return {"job": jobs.submit("new-study", new_study, spec, handle=True)}

    study_steps.add_routes(app, jobs, checked)
    package_check.add_routes(app, jobs, checked)

    @app.post("/api/start/build")
    def build(body: Annotated[dict | None, Body()] = None):
        """A job building the frame of a project that has none (one a newer Anora saved is refused)."""
        folder = _project_folder(body)
        try:
            p = proj.load(folder)
        except LOAD_ERRORS as e:
            raise HTTPException(422, first_line(e)) from None
        if p.read_only:
            raise HTTPException(422, first_line(p.read_only))
        if (p.frame_dir / META_FILE).is_file():
            raise HTTPException(409, f"The frame of {folder} is already built; open it.")
        return {"job": submit_checkpointed(jobs, "frame-build", build_job, folder)}

    def status_of(job_id: str, got: dict | None) -> dict:
        """A job's status for the page: its error as one sentence."""
        if got is None:
            raise HTTPException(404, f"No job {job_id} (the start screen was restarted?).")
        return {**got, "error": first_line(got["error"]) if got["error"] else None}

    @app.get("/api/start/jobs/{job_id}")
    def job(job_id: str):
        """Where the job is."""
        return status_of(job_id, jobs.status(job_id))

    @app.post("/api/start/jobs/{job_id}/cancel")
    def cancel(job_id: str):
        """Stop the job at its next check."""
        return status_of(job_id, jobs.cancel(job_id))

    add_resume_routes(app, jobs, status_of)

    add_settings_routes(app)                         # the page's settings, the same file as every project's

    @app.get("/", response_class=HTMLResponse)
    @app.get("/index.html", response_class=HTMLResponse)
    def index():
        """The front end's page, marked as the start screen."""
        try:
            html = (dist / "index.html").read_text(encoding="utf-8")
        except OSError:
            return NOT_BUILT_PAGE
        return html.replace("<head>", "<head>\n    " + START_META, 1)

    add_manual(app)                                  # /manual/, as `anora open` serves it
    app.mount("/p", mount, name="project")           # before the front end's files, which take every other path
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist), name="web")
    return app


def serve_launcher(host: str = "127.0.0.1", port: int = DEFAULT_PORT, open_browser: bool = True,
                   web_dist: Path | None = None) -> None:
    """Run the start screen until interrupted; the project it has open is unmounted with it."""
    import uvicorn
    if host not in ALLOWED_HOSTS:
        raise ValueError(f"the start screen binds 127.0.0.1 only; got host {host!r}")
    sock = bind_port(port)
    got = sock.getsockname()[1]
    start_log()                     # the versions, then warnings and errors, in the log file (PLAN_1_0 A8)
    session = launch.Session()      # the one-time link and its cookie (anora.server.token)
    app = create_launcher(web_dist, session=session)
    url = session.link(f"http://127.0.0.1:{got}/")
    moved = f"; port {port} is in use" if got != port else ""
    print(f"Anora: the start screen at {url} (a one-time link; Ctrl+C stops it and the project it opened){moved}",
          flush=True)
    launch.offer_new_links(session, f"http://127.0.0.1:{got}/")
    if open_browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[sock])
