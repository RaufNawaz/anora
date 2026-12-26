"""The launcher (PLAN_1_0 0.2, decision 1): `anora start` serves the start screen (web/src/Start.tsx) at / on a port
of its own, with no project; choosing a project starts that project's own server, `anora open` as it is, on the first
free port after the launcher's, and the page goes there; one project at a time (opening another stops the first).
docs/SPEC_LAUNCHER.md says why a project server of its own for now, and what changes when the `/p/<id>/` base path
comes (decision 12).

Routes (JSON; behind the same HostGuard and WriteGuard as a project's server, anora.server.app):

    GET  /                         the built front end's index.html, marked <meta name="anora-start">, so main.tsx
                                   draws the start screen and not a project
    GET  /api/start                {version, recent: one card per recent project (anora.userconf's recent.json,
                                   in the settings folder, never in a project), providers, home}
    POST /api/start/open           {path}: the folder's project served (started, or reused while it runs) -> {url};
                                   404 when the folder holds no project, 409 when its frame is not built
    POST /api/start/forget         {path}: off the recent list (the folder is not touched) -> {recent}
    POST /api/start/columns        {path}: a boundary file's columns and feature count, for New study's pickers
    POST /api/start/sample         {folder}: a job writing the sample (`anora demo`, offline) into the folder
    POST /api/start/new            {folder, country, provider, h3?, levels?, add_country_level?, country_name?}:
                                   a job fetching the boundaries, creating the project and building its frame
    POST /api/start/build          {path}: a job building the frame of a project that has none
    GET  /api/start/jobs/{id}      {state: queued | running | done | failed | cancelled, progress: {step, text, done,
                                   total}, result, error: one sentence}
    POST /api/start/jobs/{id}/cancel
                                   the job stops at its next check (a download between two chunks); a New study or
                                   sample cancelled, or failed, leaves no folder (or the empty folder it was given)

A refusal is one sentence in `detail`, as everywhere in Anora (a FetchError's first line, anora.fetch).
"""
from __future__ import annotations

import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from anora import __version__, fetch, userconf
from anora import project as proj
from anora.analysis.jobs import Handle, Jobs
from anora.frame.providers import PROVIDER_LABELS, PROVIDER_NAMES
from anora.server.app import (
    ALLOWED_HOSTS,
    DEFAULT_PORT,
    DEFAULT_WEB_DIST,
    NOT_BUILT_PAGE,
    PACKAGE_WEB_DIST,
    CacheControl,
    HostGuard,
    WriteGuard,
)
from anora.server.ledger_routes import ContentSecurityPolicy
from anora.server.port import bind_port

START_META = '<meta name="anora-start" content="1">'
READY = re.compile(r" at (http://127\.0\.0\.1:\d+/) \(Ctrl\+C")      # serve's ready line (anora.server.app)
READY_TIMEOUT_S = 180               # reading a large frame (India's taluks) takes a while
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
    label, else the country's), country, source, whether its frame is built, how many tests its log holds, and its
    outline. Only what the folder says; nothing guessed."""
    folder = Path(row["path"])
    out = {"path": row["path"], "opened": row.get("opened"), "found": False}
    if not (folder / proj.TOML_NAME).is_file():
        return out
    try:
        p = proj.load(folder)
    except LOAD_ERRORS as e:
        return {**out, "found": True, "problem": first_line(e)}
    from anora.analysis.log import read_log
    from anora.frame.io import META_FILE
    try:
        tests = len(read_log(folder))
    except (OSError, ValueError):
        tests = None
    return {**out, "found": True, "name": p.study_area_label or p.country_name, "country": p.country,
            "provider": PROVIDER_LABELS.get(p.provider, p.provider), "built": (p.frame_dir / META_FILE).is_file(),
            "tests": tests, "outline": outline(p.frame_dir), "read_only": p.read_only}


# ---- the project, on its own server --------------------------------------------------------------------------------

class ProjectServers:
    """The project this launcher serves: `anora open --no-browser` in a child process, one project at a time (as the
    vision's launcher mounts one project app at a time), reused while it runs; opening another stops it first, and
    the launcher's end stops it. Its port is the first free one from `port` (the launcher's own plus one)."""

    def __init__(self, port: int | None = None):
        """Nothing started yet; `port` the first port the project's server tries (None: `anora open`'s own)."""
        self._lock = threading.Lock()
        self.port = port
        self._running: tuple[str, subprocess.Popen, str] | None = None

    def open(self, folder: Path) -> str:
        """The address of the folder's project, starting its server (and stopping another project's) when it is
        not the one running; ValueError with the server's own one-line reason when it does not start."""
        key = str(Path(folder).resolve())
        with self._lock:
            if self._running is not None and self._running[0] == key and self._running[1].poll() is None:
                return self._running[2]
            self._stop()
            proc, url = start_server(Path(key), port=self.port)
            self._running = (key, proc, url)
            return url

    def _stop(self) -> None:
        """Stop the running project's server, if any (under the lock)."""
        if self._running is None:
            return
        proc = self._running[1]
        self._running = None
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()

    def stop_all(self) -> None:
        """Stop the project's server this launcher started."""
        with self._lock:
            self._stop()


def start_server(folder: Path, port: int | None = None, timeout: float = READY_TIMEOUT_S) -> tuple[subprocess.Popen, str]:
    """Start `anora open --project folder --no-browser [--port port]` and return it with the address its ready line
    names (it binds the first free port from there, anora.server.port); what it prints after that goes on to this
    process's output."""
    cmd = [sys.executable, "-m", "anora.cli", "open", "--project", str(folder), "--no-browser",
           *(["--port", str(port)] if port is not None else [])]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace", env=env)
    lines: queue.Queue = queue.Queue()

    def pump():
        """Every line the server prints: queued until its ready line is read, then passed on."""
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    threading.Thread(target=pump, daemon=True, name="anora-project-out").start()
    said, deadline = [], time.monotonic() + timeout
    while True:
        try:
            line = lines.get(timeout=max(0.0, deadline - time.monotonic()))
        except queue.Empty:
            proc.terminate()
            raise ValueError(f"the project's server did not say it was ready within {timeout:.0f} s") from None
        if line is None:
            why = next((ln.split(": ", 2)[-1] for ln in reversed(said) if ln.startswith("anora:")), None)
            raise ValueError(first_line(why or (said[-1] if said else "the project's server stopped at once")))
        said.append(line.strip())
        m = READY.search(line)
        if m:
            break

    def relay():
        """The server's later output, on to the launcher's."""
        while (ln := lines.get()) is not None:
            sys.stdout.write(ln)
            sys.stdout.flush()

    threading.Thread(target=relay, daemon=True, name="anora-project-relay").start()
    return proc, m.group(1)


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


def study_spec(body) -> dict:
    """New study's form, checked before any job starts: ValueError with one sentence for the first thing wrong."""
    if not isinstance(body, dict):
        raise ValueError("New study takes a JSON object.")  # noqa: TRY004 - one error type, its sentence shown
    folder = _folder(body.get("folder"))
    provider = str(body.get("provider") or "").strip().lower()
    if provider not in PROVIDER_NAMES:
        raise ValueError(f"Choose where the boundaries come from: {', '.join(PROVIDER_LABELS[p] for p in PROVIDER_NAMES)}.")
    country = str(body.get("country") or "").strip().upper()
    if not ISO3.fullmatch(country):
        raise ValueError(f"{country or 'The country'} is not a three-letter ISO code (such as PAK).")
    h3 = body.get("h3")
    if h3 not in (None, "") and (not str(h3).isdigit() or not 1 <= int(h3) <= 15):
        raise ValueError(f"H3 resolution {h3} is not a whole number from 1 to 15.")
    spec = {"folder": folder, "provider": provider, "country": country, "h3": None if h3 in (None, "") else int(h3)}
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
    cancelled), write the project, build its frame and run the checks (cli.build_project, stopping between steps).
    Cancelled or failed, it leaves no folder, or the empty folder it was given."""
    from anora import cli
    folder = _folder(str(spec["folder"]))   # again: an earlier job may have filled it since the form was checked
    existed = folder.exists()               # and empty, so undoing empties only what this job wrote
    token = fetch.on_chunk.set(lambda name, done, total: h.progress("fetch", f"Fetching {name}", done, total))
    try:
        h.progress("fetch", "Asking for the boundaries")
        provider, local = _provider(spec)
        bs = proj.fetch_boundaries(provider.name, spec["country"], folder / "build" / "sources", provider=provider,
                                   cache_dir=None if local is not None else proj.cache_dir_from_env())
        h.progress("create", f"Writing the project for {bs.country_name}")
        p = proj.create(folder, bs, h3_res=spec["h3"], local=local)
        code = cli.build_project(p, step=lambda text: h.progress("frame", text))
    except BaseException:
        _undo(folder, existed)
        raise
    finally:
        fetch.on_chunk.reset(token)
    userconf.add_recent(folder)
    return {"path": str(folder), "name": p.country_name, "checks": "pass" if code == cli.EXIT_OK else "fail"}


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
    try:
        code = cli.build_project(p, step=lambda text: h.progress("frame", text))
    except BaseException:
        if not existed:
            shutil.rmtree(p.frame_dir, ignore_errors=True)
        else:
            (p.frame_dir / META_FILE).unlink(missing_ok=True)
        raise
    finally:
        fetch.on_chunk.reset(token)
    return {"path": str(folder), "checks": "pass" if code == cli.EXIT_OK else "fail"}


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


def create_launcher(web_dist: Path | None = None, opener=None, project_port: int | None = None) -> FastAPI:
    """The launcher's app. opener(folder) -> address starts or finds the folder's project server
    (ProjectServers(project_port).open by default; the tests pass their own)."""
    from anora.frame.io import META_FILE
    servers = ProjectServers(project_port) if opener is None else None
    opener = opener or servers.open
    jobs = Jobs("start")

    def stop():
        """On shutdown: every job cancelled (a running one stops at its next check and undoes what it wrote), the
        job queue, and every project server this launcher started."""
        jobs.cancel_all()
        jobs.shutdown()
        if servers is not None:
            servers.stop_all()

    @asynccontextmanager
    async def lifespan(_app):
        """Stop the jobs and the project servers when the launcher stops."""
        yield
        stop()

    app = FastAPI(title="Anora", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(CacheControl)
    app.add_middleware(WriteGuard)
    app.add_middleware(HostGuard)          # added last, so it runs first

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
        """The project's address, its server started when none serves it."""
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
        return {"job": jobs.submit("frame-build", build_job, folder, handle=True)}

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

    dist = Path(web_dist) if web_dist is not None else next(
        (d for d in (PACKAGE_WEB_DIST, DEFAULT_WEB_DIST) if (d / "index.html").is_file()), DEFAULT_WEB_DIST)
    app.add_middleware(ContentSecurityPolicy, index=dist / "index.html")   # as a project's pages (ledger_routes)

    @app.get("/", response_class=HTMLResponse)
    def index():
        """The front end's page, marked as the start screen."""
        try:
            html = (dist / "index.html").read_text(encoding="utf-8")
        except OSError:
            return NOT_BUILT_PAGE
        return html.replace("<head>", "<head>\n    " + START_META, 1)

    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist), name="web")
    return app


def serve_launcher(host: str = "127.0.0.1", port: int = DEFAULT_PORT, open_browser: bool = True,
                   web_dist: Path | None = None) -> None:
    """Run the start screen until interrupted; the project servers it started stop with it."""
    import uvicorn
    if host not in ALLOWED_HOSTS:
        raise ValueError(f"the start screen binds 127.0.0.1 only; got host {host!r}")
    sock = bind_port(port)
    got = sock.getsockname()[1]
    app = create_launcher(web_dist, project_port=got + 1)
    url = f"http://127.0.0.1:{got}/"
    moved = f"; port {port} is in use" if got != port else ""
    print(f"Anora: the start screen at {url} (Ctrl+C stops it and the projects it opened){moved}", flush=True)
    if open_browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[sock])
