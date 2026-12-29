"""The local server: one built frame, read once, served as JSON to the map in `web/`.

Listens on 127.0.0.1 only and refuses any request whose Host header is not 127.0.0.1 or
localhost, so a web page elsewhere cannot reach it through DNS rebinding.

What it serves. `create_app` takes either a project folder (holding anora.toml; `anora open`
passes this) or a bare frame folder written by `write_frame` (the tests use this). With a project,
the frame is the project's build/frame/, the country's name comes from anora.toml, and the checks
written at build time (checks/frame.csv) are read rather than recomputed.

Endpoints (JSON, UTF-8, never compressed: on a loopback connection gzip cost about 0.17 s per
geometry response and saved nothing worth having):

    GET /api/project                 frame.json's contents, the levels, the grid, the country's bounds,
                                     country_name (anora.toml's when serving a project; otherwise the
                                     level-0 row's name when there is exactly one row, else null),
                                     level0_rows (how many level-0 rows the frame has), and
                                     study_area.json's contents when the frame folder has one;
                                     read_only: the sentence every write is refused with (409) when a
                                     newer Anora saved the project, else null
    GET /api/levels/{level}/units    every unit at a level, attributes only
    GET /api/levels/{level}/geometry GeoJSON for the map: build/frame/display/level_<n>.geojson when it
                                     exists and is not older than units.parquet (written by
                                     `anora frame build`); otherwise simplified now, the same way
                                     (anora.frame.display), and cached in memory
    GET /api/grid                    cell ids and the unit holding each one, as parallel arrays
    GET /api/units/{unit_id}         the card: the unit, its parents, children, neighbours, cells
    GET /api/checks                  {"source": "file" | "computed", "rows": [...]}: the seven frame
                                     checks, read from the project's checks/frame.csv when that file
                                     is at least as new as frame.json, otherwise run once and cached
    GET /                            web/dist when it has been built; otherwise a page saying how

Datasets (a project only; anora.ingest):

    GET  /api/datasets                   every recipe with its match counts and its checks
    GET  /api/layers/{key}/{column}?level=N
                                         {unit_id: value or null} for every unit at the level
    POST /api/datasets?filename=NAME     the raw file as the body: stored as
                                         build/sources/uploads/<sha256>.<ext>; returns a preview
                                         (columns, first 20 rows, row count, format, a proposed key)
    POST /api/datasets/{key}/match       {level, key_column, by, parent_column, columns, and sha256 +
                                         filename of an upload (omitted: the dataset's own file)}:
                                         imports with exact matches and saved verdicts; the match table
    PUT  /api/datasets/{key}/verdicts    {verdicts: [{source_key, source_parent, unit_id or null}]}: one
                                         person's verdict per row, saved in matches/<key>.tsv
    POST /api/datasets/{key}/import      replays the recipe with the saved verdicts; the checks

Conjectures (a project only; anora.analysis, the viewer's "Test a conjecture"):

    GET  /api/variables                  per unit level (finest first) its name and size; every variable
                                         with its label, group, count, rate, good, layer and the levels it
                                         exists at; groups, fe_at, expo, the transforms, the Conley cutoffs
    POST /api/conjectures/check          {refused: the viewer's message, or null}: valid_spec, nothing run
    POST /api/conjectures                a specification: 422 with valid_spec's message when it is refused,
                                         else {job}: run in the background, one at a time, and logged
    GET  /api/jobs/{id}                  {state: queued | running | done | failed, result, error, seconds}
    GET  /api/analyses                   the log in order, each entry with its terms' names, its
                                         Benjamini-Hochberg-adjusted p per hypothesis (hidden entries
                                         counted), the codebook's caveats, its saved local runs and its
                                         plan_status (planned, deviation, exploratory, pre-seal;
                                         anora.server.plan_routes has /api/plan) and round (the referee
                                         round it was run in; anora.server.rounds_routes)
    POST /api/analyses/{id}/hide         {hidden: true | false}: hidden from the list, still counted (an
                                         event appended to the log, which is never rewritten)
    {id} in every route is a test id: "rauf-3" (anora.analysis.log), or the integer of a v1 log's test
    GET  /api/analyses/{id}/code/{lang}  the generated Stata, R or Python as text (?download=1: a file)
    GET  /api/tools                      Stata and Rscript found or not, where Anora looked, R packages
                                         missing, and the Python modules the generated Python needs
    POST /api/analyses/{id}/run/{lang}   {job}: run the generated code here (one at a time, 300 s limit)
                                         and compare it with the entry to 1e-6; saved in
                                         analyses/runs/<id>_<lang>.json

The statistics Context is built once per project and again when anora.toml, the frame, a layer or a
recipe changes (anora.analysis.jobs.ContextCache); each request works on its own copy.

Every request that is not GET or HEAD passes the write guard (WriteGuard): an Origin header, when
present, must be this server's own (http://127.0.0.1:<port> or http://localhost:<port>); the header
the request must carry this launch's cookie, which only the browser that opened the one-time link holds, and the
header X-Anora: 1 (anora.server.token; a page elsewhere cannot send the header without a CORS preflight, which this
server never grants); the body must state its length and be at most 200 MB. Browsers always send Origin
with such requests, so an absent Origin is a program on this machine (curl, the tests), which could
write to the project folder anyway.

Every response carries a Content-Security-Policy that follows the basemap's opt-in, and the network ledger has its
routes (/api/ledger, /api/network, /api/tools/r/install): anora.server.ledger_routes.

Every cached value has its own lock, so a slow computation (the checks take over a minute on
India) never holds up another request (a level's geometry, the grid).

Caching in the browser. Every /api/ response carries `Cache-Control: no-cache` (the browser keeps
it but asks again each time) and an `ETag`, a hash of the body; a request whose `If-None-Match`
holds that tag gets 304 Not Modified with no body. The tag is of the bytes served, so it changes
when a rebuilt frame (and a restarted server) serves different data, and only then. The front
end's /assets/* files have hashed names and are sent `public, max-age=31536000, immutable`;
everything else (index.html) is `no-cache`, so a rebuilt front end is picked up.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import webbrowser
from collections.abc import Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Annotated, Any

import numpy as np
import pandas as pd
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from anora import graph
from anora import project as anora_project
from anora.applog import LogErrors
from anora.applog import start as start_log
from anora.frame.checks import read_checks, run_checks
from anora.frame.display import (  # noqa: F401 - re-exported for callers and tests
    COORD_DECIMALS,
    GEOMETRY_BUDGET_BYTES,
    SIMPLIFY_FRACTION,
    SIMPLIFY_MAX_DOUBLINGS,
    SIMPLIFY_MAX_M,
    SIMPLIFY_MIN_M,
    _s,
    fresh_display,
    json_bytes,
    level_geojson,
    simplify_tolerance,
)
from anora.frame.io import FILES, META_FILE, frame_meta, read_frame
from anora.frame.model import Frame
from anora.server import resume_routes
from anora.server import token as launch
from anora.server.ai_routes import add_ai_routes
from anora.server.analysis_more import add_more_analysis_routes, cached_context
from anora.server.code_routes import add_code_routes
from anora.server.course_routes import add_course_routes
from anora.server.crosswalk_routes import add_crosswalk_routes
from anora.server.explore_routes import add_explore_routes
from anora.server.export_routes import add_export_routes
from anora.server.formula_routes import add_formula_routes
from anora.server.ingest_routes import add_ingest_routes, project_or_404, upload_too_large
from anora.server.ledger_routes import ContentSecurityPolicy, add_ledger_routes
from anora.server.manual import add_manual
from anora.server.paper_routes import add_paper_routes
from anora.server.plan_routes import add_plan_routes, spec_keys
from anora.server.port import bind_port
from anora.server.report_routes import add_report_routes
from anora.server.review_routes import add_review_routes
from anora.server.rounds_routes import add_rounds_routes
from anora.server.update_routes import add_update_routes
from anora.server.user_routes import add_user_routes
from anora.server.view_routes import add_view_routes

ALLOWED_HOSTS = ("127.0.0.1", "localhost")
DEFAULT_PORT = 8750
NO_CACHE = "no-cache"
IMMUTABLE = "public, max-age=31536000, immutable"

# The built map: anora/web inside an installed wheel (pyproject's force-include), else the repository's web/dist
# when running from a checkout (src/anora/server/app.py -> parents[3]).
PACKAGE_WEB_DIST = Path(__file__).resolve().parents[1] / "web"
DEFAULT_WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"

NOT_BUILT_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Anora</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 40rem; margin: 3rem auto; line-height: 1.5">
<h1>The map is not built yet</h1>
<p>The server is running and the frame is loaded; the API is at <a href="/api/project">/api/project</a>.</p>
<p>If you installed Anora from a release, this copy came without its map: install it again from the release's
wheel (docs/INSTALL.md). If you run Anora from the repository, build the map: from its <code>web</code> folder run
<code>npm install</code> and then <code>npm run build</code>, and restart the server.</p>
</body></html>
"""


# --- helpers -------------------------------------------------------------------------------------

def _f(v) -> float | None:
    """A float for JSON, or None for a missing, NaN or infinite value (JSON has no NaN)."""
    if v is None:
        return None
    x = float(v)
    return x if math.isfinite(x) else None


_json_bytes = json_bytes


def _levels_text(levels) -> str:
    """"level 1", "levels 1, 2": for a person, never a Python list."""
    levels = list(levels)
    return f"level{'s' if len(levels) != 1 else ''} {', '.join(str(lv) for lv in levels)}"


# --- HTTP caching ---------------------------------------------------------------------------------

def etag_of(body: bytes) -> str:
    """A strong ETag for a response body: a hash of its bytes."""
    return '"' + hashlib.blake2b(body, digest_size=16).hexdigest() + '"'


def _tagged(body: bytes) -> tuple[bytes, str]:
    """(body, its ETag): the form every cached response is kept in, hashed once."""
    return body, etag_of(body)


def if_none_match(header: str | None, etag: str) -> bool:
    """Whether an If-None-Match header names `etag` (or is "*"); weak tags compare by their value."""
    if not header:
        return False
    tags = [t.strip() for t in header.split(",")]
    return any(t == "*" or t.removeprefix("W/") == etag for t in tags)


def tagged_response(request: Request, tagged: tuple[bytes, str], media_type: str) -> Response:
    """The body with its ETag, or 304 with the tag and no body when the client already has it."""
    body, tag = tagged
    if if_none_match(request.headers.get("if-none-match"), tag):
        return Response(status_code=304, headers={"ETag": tag})
    return Response(body, media_type=media_type, headers={"ETag": tag})


class CacheControl:
    """Sets Cache-Control on every response that has none: immutable for a successful /assets/*
    response (the front end's hashed file names), no-cache for everything else."""

    def __init__(self, app):
        """Wrap the ASGI app."""
        self.app = app

    async def __call__(self, scope, receive, send):
        """Pass the request on, adding Cache-Control to an HTTP response that has none."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        assets = scope.get("path", "").startswith("/assets/")

        async def send_with_header(message):
            """Send the message, with Cache-Control added to a response start that lacks one: immutable for a
            found asset, no-cache otherwise."""
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                if not any(k.lower() == b"cache-control" for k, _ in headers):
                    value = IMMUTABLE if assets and message["status"] in (200, 304) else NO_CACHE
                    headers.append((b"cache-control", value.encode("latin-1")))
                    message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_header)


class KeyedCache:
    """Values computed once each, with one lock per key: computing one key never waits on another."""

    def __init__(self):
        """No values yet; _guard protects the table of per-key locks."""
        self._values: dict[str, object] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def get(self, key: str, compute: Callable[[], object]):
        """The value for `key`, computed by `compute` on first request only."""
        if key in self._values:      # no lock once computed: a dict read is atomic under the GIL
            return self._values[key]
        with self._guard:            # the guard only hands out the key's lock, so it is held briefly
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            if key not in self._values:      # another request may have computed it while this one waited
                self._values[key] = compute()
        return self._values[key]


# --- the frame, indexed for the card ------------------------------------------------------------

class FrameIndex:
    """Lookups the endpoints need, computed once from the frame."""

    def __init__(self, frame: Frame):
        """Index the frame's units by (level, unit_id) and by level, with each unit's children, contiguity
        neighbours and number of H3 cells."""
        self.frame = frame
        u = frame.units
        self.levels = sorted(int(v) for v in u["level"].unique())
        bounds = u.geometry.bounds
        self.rows: dict[tuple[int, str], dict] = {}
        self.by_level: dict[int, list[dict]] = {lv: [] for lv in self.levels}
        for i in range(len(u)):
            level = int(u["level"].iat[i])
            uid = _s(u["unit_id"].iat[i])
            if uid is None:
                continue
            b = bounds.iloc[i]
            row = {
                "unit_id": uid,
                "level": level,
                "name": _s(u["name"].iat[i]),
                "name_alt": _s(u["name_alt"].iat[i]),
                "parent_id": _s(u["parent_id"].iat[i]),
                "area_km2": _f(u["area_km2"].iat[i]),
                "bbox": [round(float(b[k]), COORD_DECIMALS) for k in ("minx", "miny", "maxx", "maxy")]
                if all(math.isfinite(float(b[k])) for k in ("minx", "miny", "maxx", "maxy")) else None,
            }
            self.rows.setdefault((level, uid), row)   # a duplicated id keeps its first row
            self.by_level[level].append(row)
        self.children: dict[tuple[int, str], list[dict]] = {}
        for level in self.levels:
            for r in self.by_level[level]:
                if level > 0 and r["parent_id"] is not None:
                    self.children.setdefault((level - 1, r["parent_id"]), []).append(r)
        self.neighbours: dict[tuple[int, str], list[str]] = {}
        nb = frame.neighbours
        nb = nb[nb["kind"] == "contiguity"] if "kind" in nb.columns else nb
        for lev, a, b in zip(nb["level"], nb["unit_id"], nb["neighbour_id"]):
            self.neighbours.setdefault((int(lev), str(a)), []).append(str(b))
        cw = frame.crosswalk
        self.n_cells_total = len(cw)
        self.cell_counts: dict[tuple[int, str], int] = {}
        for level in self.levels:
            col = f"unit_id_l{level}"
            if level > 0 and col in cw.columns:
                for uid, n in cw[col].dropna().astype(str).value_counts().items():
                    self.cell_counts[(level, uid)] = int(n)
        # Level 0 has no crosswalk column: its cells are those of its level-1 children. A study
        # area can hold several level-0 rows, so this is counted per row, not as "every cell".
        if 0 in self.levels and "unit_id_l1" in cw.columns:
            for (lev, uid), n in list(self.cell_counts.items()):
                pid = self.rows[(lev, uid)]["parent_id"] if lev == 1 and (lev, uid) in self.rows else None
                if pid is not None:
                    self.cell_counts[(0, pid)] = self.cell_counts.get((0, pid), 0) + n

    def level_name(self, level: int) -> str | None:
        """The level's name from the frame ("district"), or None."""
        return self.frame.level_names.get(level)

    def n_cells(self, level: int, uid: str) -> int:
        """How many H3 cells of the grid lie in the unit."""
        if level == 0 and self.levels == [0]:
            # A frame with level 0 only: every cell is in its (single) row.
            return self.n_cells_total if len(self.by_level[0]) == 1 else 0
        return self.cell_counts.get((level, uid), 0)

    def brief(self, r: dict) -> dict:
        """A row as the card lists an ancestor: id, name, level and the level's name."""
        return {"unit_id": r["unit_id"], "name": r["name"], "level": r["level"],
                "level_name": self.level_name(r["level"])}

    def card(self, uid: str, level: int | None) -> dict:
        """The unit's card for GET /api/units/{unit_id}; 404 when no level holds the id."""
        at = [lv for lv in self.levels if (lv, uid) in self.rows]
        if not at:
            raise HTTPException(404, detail=f"no unit with id {uid!r} at any level")
        if level is None:
            level = max(at)
        elif level not in at:
            raise HTTPException(404, detail=f"no unit with id {uid!r} at level {level}; "
                                            f"it exists at {_levels_text(at)}")
        r = self.rows[(level, uid)]
        ancestors = []
        seen = {(level, uid)}        # a parent-id cycle in a bad frame must not loop forever
        lev, pid = level, r["parent_id"]
        while lev > 0 and pid is not None and (lev - 1, pid) in self.rows and (lev - 1, pid) not in seen:
            p = self.rows[(lev - 1, pid)]
            seen.add((lev - 1, pid))
            ancestors.append(self.brief(p))
            lev, pid = lev - 1, p["parent_id"]
        ancestors.reverse()
        kids = sorted(self.children.get((level, uid), []), key=lambda x: (x["name"] or "", x["unit_id"]))
        nbs = []
        for n in sorted(set(self.neighbours.get((level, uid), []))):
            nr = self.rows.get((level, n))
            nbs.append({"unit_id": n, "name": nr["name"] if nr else None})
        nbs.sort(key=lambda x: (x["name"] or "", x["unit_id"]))
        child_level = level + 1 if level + 1 in self.levels else None
        return {
            "unit": {**r, "level_name": self.level_name(level)},
            "ancestors": ancestors,
            "children": {
                "level": child_level,
                "level_name": self.level_name(child_level) if child_level is not None else None,
                "level_name_plural": (self.frame.level_names_plural.get(child_level)
                                      if child_level is not None else None),
                "units": [{"unit_id": k["unit_id"], "name": k["name"]} for k in kids],
            },
            "neighbours": nbs,
            "n_cells": self.n_cells(level, uid),
            "levels_with_this_id": at,
        }


# --- the app -------------------------------------------------------------------------------------

class HostGuard:
    """Refuse requests whose Host header is not 127.0.0.1 or localhost (DNS-rebinding guard)."""

    def __init__(self, app, allowed=ALLOWED_HOSTS):
        """Wrap the ASGI app, accepting these host names."""
        self.app = app
        self.allowed = set(allowed)

    async def __call__(self, scope, receive, send):
        """Answer 400 to an HTTP or WebSocket request whose Host is not allowed; pass the rest on."""
        if scope["type"] in ("http", "websocket"):
            host = ""
            for k, v in scope.get("headers", []):
                if k == b"host":
                    host = v.decode("latin-1")
                    break
            # Drop the port; an IPv6 literal ("[::1]:8750") is kept whole, so it is refused.
            name = host.rsplit(":", 1)[0] if not host.startswith("[") else host
            if name.lower() not in self.allowed:
                resp = JSONResponse({"detail": f"refused: Host {host!r} is not one of "
                                               f"{', '.join(sorted(self.allowed))}"}, status_code=400)
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)


# Kept: the upload's preview (ingest_routes.py, describe_file) reads a table or polygons whole into memory, so lifting
# it trades this 413 for running out of memory. The 413 for an upload names `anora data add` (upload_too_large).
MAX_BODY_BYTES = 200 * 1024 * 1024
READ_METHODS = ("GET", "HEAD")
READ_POSTS = ("/api/conjectures/check", "/api/formula/check", "/api/formula/preview", "/api/report")   # write nothing
SETTINGS_WRITES = ("/api/ledger", "/api/network", "/api/settings", "/api/updates", "/api/updates/check")   # the settings folder, never the project


class WriteGuard:
    """Refuse a request that is not GET or HEAD unless it comes from this server's own page (see
    the module's docstring): 403 for a foreign Origin, an X-Anora that is not 1 or no cookie of this launch's, 411 for
    a body without a length, 413 for one over `max_body` bytes. It also answers the one-time link (anora.server.token)."""

    def __init__(self, app, max_body: int = MAX_BODY_BYTES, read_only: str | None = None,
                 session: launch.Session | None = None):
        """Wrap the ASGI app, refusing a body over max_body bytes, a write without the session's cookie (a new session
        when None), and every write with read_only when it is set."""
        self.app = app
        self.session = session or launch.Session()
        self.max_body = max_body
        self.read_only = read_only          # a project saved by a newer Anora (PLAN_1_0 A15)

    def refusal(self, scope) -> tuple[int, str] | None:
        """(status, message) when the request is refused, else None."""
        h = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        server = scope.get("server")     # (host, port) bound; the port makes our own Origin
        own = {f"http://{name}:{server[1]}" for name in ALLOWED_HOSTS} if server else set()
        origin = h.get("origin")
        if origin is not None and origin.lower() not in own:
            return 403, f"refused: Origin {origin!r} is not this server's own page"
        if not launch.matches(h.get("x-anora")):
            return 403, "refused: a change needs the header X-Anora: 1, which Anora's own page sends"
        if not self.session.holds(h.get("cookie"), server[1] if server else None):
            return 403, launch.READ_ONLY
        length = h.get("content-length")
        if self.read_only and scope.get("path") not in READ_POSTS + SETTINGS_WRITES:
            return 409, self.read_only
        if length is None:       # chunked bodies are refused (no size to check); no body at all is fine
            return (411, "refused: a body must state its Content-Length") if "transfer-encoding" in h else None
        if not length.isdigit():
            return 400, f"refused: Content-Length {length!r}"
        if int(length) > self.max_body and scope.get("path", "").endswith("/api/datasets"):   # /p/<id>/ too
            return 413, upload_too_large(scope, int(length), self.max_body)
        if int(length) > self.max_body:
            return 413, f"refused: the body is {int(length):,} bytes; the limit is {self.max_body:,}"
        return None

    async def __call__(self, scope, receive, send):
        """Answer a write that refusal() refuses with its status, and the one-time link; pass the rest on."""
        if scope["type"] == "http" and scope["method"] in READ_METHODS:
            answer = launch.link_answer(self.session, scope)
            if answer is not None:
                await send({"type": "http.response.start", "status": answer[0], "headers": answer[1]})
                await send({"type": "http.response.body", "body": answer[2]})
                return
        if scope["type"] == "http" and scope["method"] not in READ_METHODS:
            refused = self.refusal(scope)
            if refused is not None:
                await JSONResponse({"detail": refused[1]}, status_code=refused[0])(scope, receive, send)
                return
        await self.app(scope, receive, send)


STUDY_AREA_FILE = "study_area.json"
SOURCE_FIELDS = ("key", "url", "sha256", "fetched", "publisher", "licence", "licence_url")


def read_study_area(frame_dir: Path) -> dict | None:
    """The study area written beside the frame by `anora.project.write_study_area`, or None when
    there is no such file. Its keys, as written there: level0_included and level0_excluded (lists
    of {"id", "name"}), all_level0_included, note. A file that is present but unreadable raises
    ValueError naming it: it is not silently ignored."""
    path = Path(frame_dir) / STUDY_AREA_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{path}: not readable as JSON ({e})") from e
    if isinstance(data, dict):
        return data
    raise ValueError(f"{path}: expected a JSON object, got {type(data).__name__}")


def checks_from_file(checks_path: Path | None, frame_dir: Path) -> tuple[list[dict] | None, str | None]:
    """The rows of a project's checks/frame.csv when it can stand for the frame being served: it
    exists and is at least as new as frame.json. Otherwise (None, why not)."""
    if checks_path is None:
        return None, None
    try:
        if not checks_path.is_file():
            return None, f"{checks_path.name} does not exist"
        if checks_path.stat().st_mtime < (frame_dir / META_FILE).stat().st_mtime:
            return None, f"{checks_path.name} is older than {META_FILE}"
        return read_checks(checks_path), None
    except (OSError, UnicodeDecodeError, ValueError) as e:
        return None, f"{checks_path.name} could not be read ({e})"


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def add_dataset_routes(app: FastAPI, proj, index: FrameIndex, json_tagged) -> None:
    """The /api/datasets and /api/layers endpoints (see the module's docstring). Writes are made one
    at a time; errors in what was asked are 400 or 404 with the reason, never a traceback."""
    from anora.ingest import recipe as rc
    from anora.ingest.table import IngestError, safe_filename

    # Recipes, matches/<key>.tsv and layers are read, changed and rewritten: one writer at a time.
    write_lock = app.state.dataset_write_lock = threading.Lock()

    need_project = partial(project_or_404, proj)

    def need_dataset(key: str):
        """The dataset's recipe, or 404 naming why it cannot be read."""
        try:
            return rc.read_recipe(need_project(), key)
        except IngestError as e:
            raise HTTPException(404, detail=str(e)) from None

    def guarded(fn, *args, **kwargs):
        """fn(...) under the write lock, a project error turned into 400 with its message."""
        with write_lock:
            try:
                return fn(*args, **kwargs)
            except anora_project.ProjectError as e:          # IngestError is one
                raise HTTPException(400, detail=str(e)) from None

    def table(res) -> dict:
        """An import's result as the page's match table shows it."""
        return {"key": res.recipe.key, "rows": res.rows, "unresolved": len(res.unresolved), "checks": res.checks,
                "failed": res.failed, "layer": res.layer is not None, "left_out": res.left_out,
                "dropped": res.dropped}

    @app.get("/api/datasets")
    def datasets(request: Request):
        """Every recipe with its match counts and checks."""
        p = need_project()
        listed = guarded(lambda: [rc.describe(p, k) for k in rc.list_keys(p)])      # a broken recipe: 400 naming it
        return tagged_response(request, json_tagged(listed),
                               "application/json")

    @app.get("/api/layers/{key}/{column}")
    def layer(key: str, column: str, level: int, request: Request):
        """{unit_id: value or null} for one imported column, over every unit at its level."""
        r = need_dataset(key)
        if level != r.level:
            raise HTTPException(404, detail=f"dataset {key} is at level {r.level}, not {level}")
        if column not in r.column_names:
            raise HTTPException(404, detail=f"dataset {key} has no column {column!r}; it has "
                                            f"{', '.join(r.column_names)}")
        path = rc.layer_path(proj, key)
        if not path.is_file():
            raise HTTPException(404, detail=f"dataset {key} has no layer: it is not imported or a check FAILed")
        df = pd.read_parquet(path, columns=["unit_id", column])
        have = {str(u): _f(v) for u, v in zip(df["unit_id"], df[column], strict=True)}
        return tagged_response(request, json_tagged({u["unit_id"]: have.get(u["unit_id"])
                                                     for u in index.by_level.get(level, [])}), "application/json")

    @app.post("/api/datasets/{key}/match")
    def match(key: str, body: Annotated[dict, Body()]):
        """Import a dataset (a new upload, or its own file again) and return the match table."""
        p = need_project()
        sha, filename = body.get("sha256"), body.get("filename")
        if sha is not None:
            # An upload is stored as <sha256><ext>; the strict hash keeps the path inside uploads_dir.
            if not isinstance(sha, str) or not SHA256_RE.match(sha) or not filename:
                raise HTTPException(400, detail="sha256 must be an upload's 64-character hash, with its filename")
            name = guarded(safe_filename, str(filename))
            path = p.uploads_dir / f"{sha}{Path(name).suffix.lower()}"
            if not path.is_file():
                raise HTTPException(404, detail=f"no upload {sha} with the extension of {name!r}")
        else:        # the dataset's own file, refused unless it still has the recorded SHA-256
            r = need_dataset(key)
            name, path = r.file, guarded(rc.pinned, p, rc.source_path(p, r), r.sha256, f"dataset {key}")
        try:
            level = int(body["level"])
            key_column = str(body["key_column"])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(400, detail="level (a number) and key_column are required") from None
        res = guarded(rc.add_dataset, p, path, key=key, level=level, key_column=key_column,
                      by=str(body.get("by", "name")), parent_column=str(body.get("parent_column") or ""),
                      columns=body.get("columns"), filename=name)
        return JSONResponse(jsonable_encoder(table(res)))

    @app.put("/api/datasets/{key}/verdicts")
    def verdicts(key: str, body: Annotated[dict, Body()]):
        """Save a person's verdicts (confirm a unit, or null to reject); the rows and how many are left."""
        p = need_project()
        need_dataset(key)
        items = body.get("verdicts")
        if not isinstance(items, list) or not all(isinstance(v, dict) and "source_key" in v and "unit_id" in v
                                                  for v in items):
            raise HTTPException(400, detail="verdicts must be a list of {source_key, source_parent, unit_id} "
                                            "(unit_id null rejects the key)")
        left = None      # the unresolved count after the last verdict is the one reported
        for v in items:
            unit = v["unit_id"]
            parent = v.get("source_parent")
            _, left = guarded(rc.set_verdict, p, key, str(v["source_key"]),
                              None if unit is None else str(unit), None if parent is None else str(parent))
        return JSONResponse(jsonable_encoder({"rows": list(rc.read_matches(p, key).values()), "unresolved": left}))

    @app.post("/api/datasets/{key}/import")
    def import_(key: str):
        """Replay the recipe with the saved verdicts; the match table and checks."""
        need_dataset(key)
        res = guarded(rc.replay, proj, key)
        if res.layer is not None:        # tell `anora rebuild` this step is up to date
            graph.note_built(proj, f"dataset:{key}")
        return JSONResponse(jsonable_encoder(table(res)))


CODE_SUFFIX = {"stata": "do", "r": "R", "python": "py"}


def chain_state(path: Path) -> dict | None:
    """The analysis log's hash chain for the Log view: {ok, report, last}; ok is None for a v1 log (no chain);
    None when there is no log yet or it is empty."""
    from anora.analysis.verify_log import verify as verify_chain
    if not path.is_file():
        return None
    try:
        ok, report = verify_chain(path)
    except (OSError, UnicodeDecodeError) as e:
        return {"ok": False, "report": [f"the log cannot be read: {e}"], "last": None}
    if not ok and report[0] == "the log is empty":
        return None
    if not ok and report[0].startswith("this is not a v2 log"):        # no chain to break: written before it
        return {"ok": None, "report": report, "last": None}
    m = re.search(r"last hash ([0-9a-f]{64})", report[0]) if ok else None
    return {"ok": ok, "report": report, "last": m.group(1) if m else None}


def add_analysis_routes(app: FastAPI, proj, index: FrameIndex, json_tagged) -> list[Callable[[], None]]:
    """The conjecture endpoints (see the module's docstring). Returns what stops their job queues."""
    import importlib.util

    from anora.analysis import jobs as jb
    from anora.analysis import prereg, rounds, unit_names
    from anora.analysis.context import resolve_level_keys
    from anora.analysis.log import LOG, parse_id, read_log, run_and_log, set_hidden
    from anora.codegen.python import python_code
    from anora.codegen.r import r_code
    from anora.codegen.stata import stata_code
    from anora.external import rscript_places, stata_places
    from anora.ingest.remove import retired
    from anora.stats.design import ensure_composite
    from anora.stats.run import TF, bh, valid_spec

    # Tests one at a time, and runs in Stata, R or Python one at a time, apart: a five-minute Stata
    # run does not hold up the next test.
    tests, runs = jb.Jobs("tests"), jb.Jobs("runs")
    cache = jb.ContextCache(proj.folder) if proj is not None else None
    context = partial(cached_context, cache)

    def spec_of(body) -> dict:
        """The body as a spec dict; 422 like any other refused spec."""
        if not isinstance(body, dict):
            raise HTTPException(422, detail="not a conjecture spec")
        return body

    def entry(id_: str) -> dict:
        """The log entry for a test id from the URL, or 404."""
        context()        # 404 first when there is no project (proj is None below)
        key = parse_id(id_)      # "rauf-3" stays a string, "12" (a v1 id) becomes an int; junk is None
        hit = None if key is None else next((e for e in read_log(proj.folder) if e.get("id") == key), None)
        if hit is None:
            raise HTTPException(404, detail=f"no test #{id_} in the log")
        return hit

    def runnable(id_: str):
        """The entry and a Context it can be regenerated from: refused when it did not run, or when
        the data changed since (the code would carry other data than the estimates it ends with)."""
        e = entry(id_)
        ctx, _ = context()
        if e.get("error"):
            raise HTTPException(409, detail=f"test #{id_} did not run ({e['error']}), so it has no code")
        if jb.current_data_id(proj.folder, ctx, e["spec"]) != e.get("dataId"):
            raise HTTPException(409, detail=f"the data changed since test #{id_} was run; run it again for code "
                                            "that matches its estimates")
        # The code carries the test's data inline and its run prints the estimates: as Project.code refuses.
        hit = sorted(spec_keys(e["spec"]) & set(prereg.state(proj.folder)["blinded"]))
        if hit:
            raise HTTPException(403, detail=f"outcome blinding is on until the plan is sealed: {', '.join(hit)} "
                                            f"{'is' if len(hit) == 1 else 'are'} blinded (`anora plan seal` lifts it)")
        if e["spec"].get("composite"):
            ensure_composite(ctx, e["spec"]["composite"], e["spec"]["unit"])
        return e, ctx

    @app.get("/api/variables")
    def variables(request: Request):
        """What the conjecture form offers: the unit levels, every variable, groups and transforms."""
        ctx, codebook = context()
        try:
            gone = set(retired(proj))     # hidden from the pickers, still runnable (anora.ingest.remove)
        except anora_project.ProjectError as e:          # recipes/retired.tsv cannot be read: named, not a 500
            raise HTTPException(400, detail=str(e)) from None
        keys = resolve_level_keys({lv: n for lv, n in index.frame.level_names.items()},
                                  jb.settings(proj.folder)["level_keys"])
        level_of = {k: lv for lv, k in keys.items()}     # a Context unit key -> its frame level
        vs = sorted(ctx.variables.values(), key=lambda v: (v.label.lower(), v.key))
        body = {
            "units": [{"key": u, "name": ctx.unit1[u], "plural": ctx.unitn[u], "n": len(ctx.tables[u]),
                       "level": level_of.get(u), "cuts": ctx.cuts_for(u)} for u in ctx.units],
            "variables": [{"key": v.key, "label": v.label, "group": v.group, "count": v.is_count(), "rate": v.rate,
                           "good": v.good, "layer": v.layer, "units": v.units,
                           "caveat": str((codebook.get(v.key) or {}).get("caveat") or ""),
                           "retired": v.layer in gone} for v in vs],
            "groups": ctx.groups, "fe_at": ctx.fe_at, "expo": ctx.expo, "transforms": list(TF),
            "min_df": ctx.min_df,
        }
        return tagged_response(request, json_tagged(body), "application/json")

    @app.post("/api/conjectures/check")
    def check(body: Annotated[Any, Body()]):
        """The form's live check: the refusal message or null, nothing run or logged."""
        ctx, _ = context()
        return {"refused": valid_spec(ctx, body)}

    @app.post("/api/conjectures")
    def conjecture(body: Annotated[Any, Body()]):
        """Queue a test of the spec; 422 with the reason when it is refused before it is queued."""
        spec = spec_of(body)
        ctx, _ = context()
        msg = valid_spec(ctx, spec)
        if msg is None and not (isinstance(spec.get("statement"), str) and spec["statement"].strip()):
            msg = "Write the conjecture in words first: it is saved with the test."
        if msg is not None:
            raise HTTPException(422, detail=msg)

        return {"job": start_test({"spec": spec, "entries": len(read_log(proj.folder))})}

    def start_test(args: dict, job_id: str | None = None) -> str:
        """Queue the test of args["spec"] with a checkpoint (anora.server.resume_routes); job_id: resumed after a
        restart, when a test of that specification logged since args["entries"] is its result, not logged again."""
        def work():
            """Run and log the test in the worker, on the data as it is when the job starts."""
            e = resume_routes.logged_since(proj.folder, args["spec"], args["entries"]) if job_id else None
            c, _ = cache.get()
            e = e or run_and_log(proj.folder, c, args["spec"])
            if "refused" in e:       # refused at run time: the job fails with the message
                raise ValueError(e["refused"])
            return {"id": e["id"], "error": e.get("error")}
        return resume_routes.submit(tests, proj.folder, "test", work, args, job_id)

    @app.get("/api/jobs/{job_id}")
    def job(job_id: str):
        """A job's state, from either queue, so the page polls one URL."""
        j = tests.status(job_id) or runs.status(job_id)
        if j is None:
            raise HTTPException(404, detail=f"no job {job_id!r} (jobs are kept until the server stops)")
        return JSONResponse(jsonable_encoder(jb._plain(j)))

    @app.get("/api/analyses")
    def analyses(request: Request):
        """The log for the Log view, each entry annotated, with the chain's state."""
        ctx, codebook = context()
        log = read_log(proj.folder)
        b = bh(log)      # over the whole log, hidden tests included, so hiding cannot lower a p
        log = log if proj.redistributable else [unit_names.on_screen(ctx, e) for e in log]   # ids logged, names shown
        views = [jb.entry_view(proj.folder, ctx, codebook, e, b["adjusted"]) for e in log]
        prereg.annotate(proj.folder, views)          # plan_status: planned, deviation, exploratory, pre-seal
        rounds.annotate(proj.folder, views)          # round: the referee round a test was run in, or None
        body = {"entries": views, "m": b["m"], "runs": b["runs"], "hidden": b["hidden"], "n": len(log),
                "chain": chain_state(proj.folder / LOG)}
        return tagged_response(request, _tagged(_json_bytes(jb._plain(body))), "application/json")

    @app.post("/api/analyses/{id_}/hide")
    def hide(id_: str, body: Annotated[dict | None, Body()] = None):
        """Hide a test from the list or show it again (an appended event; the test stays counted)."""
        context()
        hidden = (body or {}).get("hidden", True)
        if not isinstance(hidden, bool):
            raise HTTPException(400, detail="hidden must be true or false")
        try:
            e = set_hidden(proj.folder, parse_id(id_), hidden)
        except KeyError:
            raise HTTPException(404, detail=f"no test #{id_} in the log") from None
        return {"id": e["id"], "hidden": bool(e.get("cleared"))}     # the entry's view calls it "cleared"

    @app.get("/api/analyses/{id_}/code/{lang}")
    def code(id_: str, lang: str, download: bool = False):
        """The test's generated Stata, R or Python as text, or as a file with ?download=1."""
        gen = {"stata": stata_code, "r": r_code, "python": python_code}.get(lang)
        if gen is None:
            raise HTTPException(404, detail=f"no code in {lang!r}; the languages are stata, r and python")
        e, ctx = runnable(id_)
        headers = {"Content-Disposition": f'attachment; filename="anora_test_{e["id"]}.{CODE_SUFFIX[lang]}"'}             if download else {}
        return Response(gen(ctx, e), media_type="text/plain; charset=utf-8", headers=headers)

    @app.get("/api/tools")
    def tools():
        """Which of Stata, R and Python can run the generated code here, and where Anora looked."""
        from anora.codegen.runlocal import r_missing
        stata, rscript = jb.program("stata"), jb.program("r")
        r_packages = ["sandwich", "lmtest"]   # what r_code loads
        try:
            missing = list(r_missing(rscript, tuple(r_packages))) if rscript else None
        except (RuntimeError, OSError) as e:
            missing, note = None, str(e)
        else:
            note = None
        return {
            "stata": {"found": stata is not None, "path": stata, "looked": stata_places()},
            "r": {"found": rscript is not None, "path": rscript, "looked": rscript_places(), "packages": r_packages,
                  "missing": missing, "note": note},
            "python": {"found": True, "path": jb.program("python"),
                       "missing": [m for m in ("numpy", "pandas", "statsmodels") if importlib.util.find_spec(m) is None]},
            "timeout": jb.TIMEOUT,
        }

    @app.post("/api/analyses/{id_}/run/{lang}")
    def run(id_: str, lang: str):
        """Queue a local run of the generated code, compared with the logged estimates."""
        if lang not in jb.LANGS:
            raise HTTPException(404, detail=f"cannot run {lang!r}; the languages are stata, r and python")
        return {"job": start_run({"id": id_, "lang": lang, "runs": resume_routes.runs_logged(proj.folder, id_, lang)})}

    def start_run(args: dict, job_id: str | None = None) -> str:
        """Queue a run with a checkpoint; resumed (job_id), it is not run again when its rerun event was logged."""
        id_, lang = args["id"], args["lang"]
        e, ctx = runnable(id_)
        def work():
            """The run, unless a resumed one was logged before the server stopped."""
            if job_id and resume_routes.runs_logged(proj.folder, id_, lang) > args["runs"]:
                return jb.read_runs(proj.folder, e["id"]).get(lang)
            return jb.run_local(proj.folder, ctx, e, lang)
        return resume_routes.submit(runs, proj.folder, f"run:{lang}", work, args, job_id)

    if proj is not None:                    # Checkpoints and Resume (PLAN_1_0 RESUME): a project's, never a frame's
        resume_routes.add_resume_routes(app, proj.folder, [tests, runs], {"test": start_test, "run": start_run})
    return [tests.shutdown, runs.shutdown]


def create_app(path: Path, web_dist: Path | None = None, max_body: int = MAX_BODY_BYTES,
               session: launch.Session | None = None) -> FastAPI:
    """The FastAPI app for a project folder (holding anora.toml) or a bare frame folder written by
    `write_frame`.

    With a project: the frame is read from its build/frame/, `country_name` comes from anora.toml,
    and /api/checks reads checks/frame.csv when it is at least as new as frame.json. With a frame
    folder: the country's name is the level-0 row's when there is exactly one, and the checks are
    computed on first request.

    web_dist: the built front end to serve at `/`; None looks for the package's `anora/web`, then the repository's
    `web/dist`. session: the launch's one-time link and cookie (anora.server.token), a new one when None.
    If the frame folder holds study_area.json, its contents are returned by /api/project as
    `study_area` (otherwise `study_area` is null).
    """
    path = Path(path)
    proj = anora_project.load(path) if (path / anora_project.TOML_NAME).is_file() else None
    frame_dir = proj.frame_dir if proj is not None else path
    checks_path = proj.checks_path if proj is not None else None
    frame = read_frame(frame_dir)
    study_area = read_study_area(frame_dir)
    # What a researcher cites: the licence and each pinned download (never its local path).
    boundaries = None
    if proj is not None:
        rows = anora_project.read_sources(proj) if proj.sources_path.is_file() else []
        boundaries = {"licence": proj.licence, "redistributable": proj.redistributable, "crs": proj.crs,
                      "sources": [{k: getattr(s, k) for k in SOURCE_FIELDS} for s in rows
                                  if not anora_project.is_dataset_source(s)]}
    index = FrameIndex(frame)
    meta = frame_meta(frame)
    cache = KeyedCache()

    stops: list[Callable[[], None]] = []

    @asynccontextmanager
    async def lifespan(_app):
        """On shutdown, stop the job queues so a queued test or run does not outlive the server."""
        yield
        for stop in stops:
            stop()

    app = FastAPI(title="Anora", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    # No gzip: the server is on 127.0.0.1, where compressing India's taluks (3.4 MB) took 0.17 s a
    # response against 0.003 s to send them as they are (measured with curl, 30 November 2026).
    app.add_middleware(LogErrors)          # a failing route is written to the log file (anora.applog)
    app.add_middleware(CacheControl)
    session = app.state.session = session or launch.Session()   # the guard's; check routes ask it too
    app.add_middleware(WriteGuard, max_body=max_body, read_only=proj.read_only if proj is not None else None,
                       session=session)
    app.add_middleware(HostGuard)          # added last, so it runs first

    def need_level(level: int) -> None:
        """404 naming the levels there are, for a level the frame does not have."""
        if level not in index.levels:
            raise HTTPException(404, detail=f"no level {level}; the levels are "
                                            f"{', '.join(str(lv) for lv in index.levels)}")

    def json_tagged(obj) -> tuple[bytes, str]:
        """obj as JSON bytes with their ETag; passed to the route modules that cache responses."""
        return _tagged(_json_bytes(jsonable_encoder(obj)))

    level0 = index.by_level.get(0, [])
    if proj is not None and proj.country_name:
        country_name = proj.country_name
    else:
        country_name = level0[0]["name"] if len(level0) == 1 else None

    def project_body() -> dict:
        """The body of GET /api/project (see the module's docstring)."""
        bounds = frame.units.loc[frame.units["level"] == 0].total_bounds
        return {
            "meta": meta,
            "country": frame.country,
            "country_name": country_name,
            "level0_rows": len(level0),
            "provider": frame.provider,
            "version": frame.version,
            "levels": [{"level": lv, "name": frame.level_names.get(lv),
                        "name_plural": frame.level_names_plural.get(lv),
                        "n_units": len(index.by_level[lv])} for lv in index.levels],
            "grid": {"h3_res": int(frame.h3_res), "h3_parent_res": int(frame.h3_parent_res),
                     "n_cells": len(frame.grid),
                     "n_assigned_by_nearest": int(frame.crosswalk["assigned_by_nearest"].sum())},
            "bounds": [round(float(x), COORD_DECIMALS) for x in bounds]
            if np.isfinite(bounds).all() else None,
            "study_area": study_area,
            "boundaries": boundaries,
            "read_only": proj.read_only if proj is not None else None,
        }

    @app.get("/api/project")
    def project(request: Request):
        """The frame's metadata, levels, grid, bounds, study area and boundary sources."""
        return tagged_response(request, cache.get("project", lambda: json_tagged(project_body())),
                               "application/json")

    @app.get("/api/levels/{level}/units")
    def level_units(level: int, request: Request):
        """Every unit at a level, attributes only (no geometry)."""
        need_level(level)
        keys = ("unit_id", "name", "name_alt", "parent_id", "area_km2")
        tagged = cache.get(f"units:{level}",
                           lambda: json_tagged([{k: r[k] for k in keys} for r in index.by_level[level]]))
        return tagged_response(request, tagged, "application/json")

    def geometry_bytes(level: int) -> bytes:
        """The level's GeoJSON: the file built by `anora frame build` when fresh, else simplified now."""
        built = fresh_display(frame_dir, level, frame_dir / FILES["units"])
        if built is not None:
            return built.read_bytes()
        return level_geojson(frame, level)

    @app.get("/api/levels/{level}/geometry")
    def level_geometry(level: int, request: Request):
        """The level's GeoJSON for the map, cached in memory after the first request."""
        need_level(level)
        tagged = cache.get(f"geometry:{level}", lambda: _tagged(geometry_bytes(level)))
        return tagged_response(request, tagged, "application/geo+json")

    def grid_bytes() -> bytes:
        """The grid as parallel arrays (cells, the unit at each level, nearest-assigned flags): compact."""
        cw = frame.crosswalk
        units = {f"l{lv}": [_s(v) for v in cw[f"unit_id_l{lv}"]]
                 for lv in index.levels if f"unit_id_l{lv}" in cw.columns}
        return _json_bytes({
            "h3_res": int(frame.h3_res),
            "cells": [str(c) for c in cw["h3_id"]],
            "units": units,
            "assigned_by_nearest": [int(v) for v in cw["assigned_by_nearest"]],
        })

    @app.get("/api/grid")
    def grid(request: Request):
        """Cell ids and the unit holding each one, as parallel arrays."""
        return tagged_response(request, cache.get("grid", lambda: _tagged(grid_bytes())), "application/json")

    @app.get("/api/units/{unit_id}")
    def unit(unit_id: str, request: Request, level: int | None = None):
        """The card for one unit.

        The same id can exist at two levels (a city that is both a district and a tehsil). Pass
        `?level=` to choose; without it the finest level holding the id is returned, and
        `levels_with_this_id` lists every level that has it.
        """
        return tagged_response(request, json_tagged(index.card(unit_id, level)), "application/json")

    def checks_body() -> dict:
        """The seven frame checks: the build's file when fresh, else run now (over a minute on India)."""
        rows, why_not = checks_from_file(checks_path, frame_dir)
        if rows is not None:
            return {"source": "file", "rows": rows, "note": None}
        return {"source": "computed", "rows": run_checks(frame), "note": why_not}

    @app.get("/api/checks")
    def checks(request: Request):
        """The frame checks, computed or read once per server."""
        return tagged_response(request, cache.get("checks", lambda: json_tagged(checks_body())),
                               "application/json")

    # Serving a frame folder, the project-only modules get None (export and paper get the folder) and 404.
    add_dataset_routes(app, proj, index, json_tagged)
    add_ingest_routes(app, proj, index)
    stops.extend(add_analysis_routes(app, proj, index, json_tagged))
    stops.extend(add_more_analysis_routes(app, proj.folder if proj is not None else None))
    add_export_routes(app, path)
    add_crosswalk_routes(app, proj)
    add_paper_routes(app, path)
    stops.extend(add_plan_routes(app, proj.folder if proj is not None else None))
    add_rounds_routes(app, proj.folder if proj is not None else None)
    add_explore_routes(app, proj.folder if proj is not None else None)
    add_review_routes(app, proj.folder if proj is not None else None)
    add_course_routes(app, proj.folder if proj is not None else None)
    stops.extend(add_code_routes(app, proj.folder if proj is not None else None))
    add_formula_routes(app, proj.folder if proj is not None else None)
    add_ai_routes(app, proj.folder if proj is not None else None)
    add_user_routes(app, path)
    add_view_routes(app, proj)      # the column drawn on the map, in build/view.json
    add_ledger_routes(app)
    add_update_routes(app)          # Check for updates (anora.server.update_routes)
    add_report_routes(app, path)
    add_manual(app)                 # the manual at /manual/ (anora.server.manual), before the front end's mount

    dist = Path(web_dist) if web_dist is not None else next(
        (d for d in (PACKAGE_WEB_DIST, DEFAULT_WEB_DIST) if (d / "index.html").is_file()), DEFAULT_WEB_DIST)
    app.add_middleware(ContentSecurityPolicy, index=dist / "index.html")   # every response (anora.server.ledger_routes)
    if (dist / "index.html").is_file():
        @app.get("/", response_class=HTMLResponse)
        @app.get("/index.html", response_class=HTMLResponse)
        def index_page(request: Request):
            """The front end's page, with its ETag (a rebuilt page is a new one); it carries no secret."""
            page = (dist / "index.html").read_text(encoding="utf-8")
            return tagged_response(request, _tagged(page.encode("utf-8")), "text/html; charset=utf-8")
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    else:
        @app.get("/", response_class=HTMLResponse)
        def not_built():
            """A page saying how to build the front end."""
            return NOT_BUILT_PAGE

    return app


def serve(path, host: str = "127.0.0.1", port: int = DEFAULT_PORT, open_browser: bool = True,
          web_dist: Path | None = None) -> None:
    """Run the server until interrupted, on a project folder or a frame folder (see `create_app`).
    Only 127.0.0.1 or localhost are accepted as `host`."""
    import uvicorn

    if host not in ALLOWED_HOSTS:
        raise ValueError(f"the server binds 127.0.0.1 only; got host {host!r}")
    start_log(path)                 # the versions, then warnings and errors, in the log file (PLAN_1_0 A8)
    session = launch.Session()      # the one-time link and its cookie (anora.server.token)
    app = create_app(Path(path), web_dist, session=session)
    sock = bind_port(port)          # bound and listening before the ready line (PLAN_1_0 A5)
    got = sock.getsockname()[1]
    url = session.link(f"http://127.0.0.1:{got}/")
    moved = f"; port {port} is in use" if got != port else ""
    print(f"Anora: serving {Path(path)} at {url} (a one-time link; Ctrl+C stops it){moved}", flush=True)
    launch.offer_new_links(session, f"http://127.0.0.1:{got}/")
    if open_browser:     # the socket is listening: the browser's request waits in its queue
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[sock])
