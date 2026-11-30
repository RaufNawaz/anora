"""The local server: one built frame, read once, served as JSON to the map in `web/`.

Listens on 127.0.0.1 only and refuses any request whose Host header is not 127.0.0.1 or
localhost, so a web page elsewhere cannot reach it through DNS rebinding.

What it serves. `create_app` takes either a project folder (holding anora.toml; `anora open`
passes this) or a bare frame folder written by `write_frame` (the tests use this). With a project,
the frame is the project's build/frame/, the country's name comes from anora.toml, and the checks
written at build time (checks/frame.csv) are read rather than recomputed.

Endpoints (JSON, UTF-8; responses over 1 kB are gzipped when the client accepts it):

    GET /api/project                 frame.json's contents, the levels, the grid, the country's bounds,
                                     country_name (anora.toml's when serving a project; otherwise the
                                     level-0 row's name when there is exactly one row, else null),
                                     level0_rows (how many level-0 rows the frame has), and
                                     study_area.json's contents when the frame folder has one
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

Every cached value has its own lock, so a slow computation (the checks take over a minute on
India) never holds up another request (a level's geometry, the grid).
"""
from __future__ import annotations

import json
import math
import threading
import webbrowser
from collections.abc import Callable
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from anora import project as anora_project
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

ALLOWED_HOSTS = ("127.0.0.1", "localhost")
DEFAULT_PORT = 8750
GZIP_LEVEL = 6

# src/anora/server/app.py -> the repository's web/dist, when running from a checkout.
DEFAULT_WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"

NOT_BUILT_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Anora</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 40rem; margin: 3rem auto; line-height: 1.5">
<h1>The map is not built yet</h1>
<p>The server is running and the frame is loaded; the API is at <a href="/api/project">/api/project</a>.</p>
<p>To build the map, from the repository's <code>web</code> folder run <code>npm install</code> and then
<code>npm run build</code>, and restart the server.</p>
</body></html>
"""


# --- helpers -------------------------------------------------------------------------------------

def _f(v) -> float | None:
    if v is None:
        return None
    x = float(v)
    return x if math.isfinite(x) else None


_json_bytes = json_bytes


class KeyedCache:
    """Values computed once each, with one lock per key: computing one key never waits on another."""

    def __init__(self):
        self._values: dict[str, object] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def get(self, key: str, compute: Callable[[], object]):
        if key in self._values:
            return self._values[key]
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            if key not in self._values:
                self._values[key] = compute()
        return self._values[key]


# --- the frame, indexed for the card ------------------------------------------------------------

class FrameIndex:
    """Lookups the endpoints need, computed once from the frame."""

    def __init__(self, frame: Frame):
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
        return self.frame.level_names.get(level)

    def n_cells(self, level: int, uid: str) -> int:
        if level == 0 and self.levels == [0]:
            # A frame with level 0 only: every cell is in its (single) row.
            return self.n_cells_total if len(self.by_level[0]) == 1 else 0
        return self.cell_counts.get((level, uid), 0)

    def brief(self, r: dict) -> dict:
        return {"unit_id": r["unit_id"], "name": r["name"], "level": r["level"],
                "level_name": self.level_name(r["level"])}

    def card(self, uid: str, level: int | None) -> dict:
        at = [lv for lv in self.levels if (lv, uid) in self.rows]
        if not at:
            raise HTTPException(404, detail=f"no unit with id {uid!r} at any level")
        if level is None:
            level = max(at)
        elif level not in at:
            raise HTTPException(404, detail=f"no unit with id {uid!r} at level {level}; "
                                            f"it exists at level(s) {at}")
        r = self.rows[(level, uid)]
        ancestors = []
        seen = {(level, uid)}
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
        self.app = app
        self.allowed = set(allowed)

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            host = ""
            for k, v in scope.get("headers", []):
                if k == b"host":
                    host = v.decode("latin-1")
                    break
            name = host.rsplit(":", 1)[0] if not host.startswith("[") else host
            if name.lower() not in self.allowed:
                resp = JSONResponse({"detail": f"refused: Host {host!r} is not one of "
                                               f"{', '.join(sorted(self.allowed))}"}, status_code=400)
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)


STUDY_AREA_FILE = "study_area.json"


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


def create_app(path: Path, web_dist: Path | None = None) -> FastAPI:
    """The FastAPI app for a project folder (holding anora.toml) or a bare frame folder written by
    `write_frame`.

    With a project: the frame is read from its build/frame/, `country_name` comes from anora.toml,
    and /api/checks reads checks/frame.csv when it is at least as new as frame.json. With a frame
    folder: the country's name is the level-0 row's when there is exactly one, and the checks are
    computed on first request.

    web_dist: the built front end to serve at `/`; None looks for the repository's `web/dist`.
    If the frame folder holds study_area.json, its contents are returned by /api/project as
    `study_area` (otherwise `study_area` is null).
    """
    path = Path(path)
    proj = anora_project.load(path) if (path / anora_project.TOML_NAME).is_file() else None
    frame_dir = proj.frame_dir if proj is not None else path
    checks_path = proj.checks_path if proj is not None else None
    frame = read_frame(frame_dir)
    study_area = read_study_area(frame_dir)
    index = FrameIndex(frame)
    meta = frame_meta(frame)
    cache = KeyedCache()

    app = FastAPI(title="Anora", docs_url=None, redoc_url=None, openapi_url=None)
    # Level 6, not Starlette's default 9: on Pakistan's tehsils (2.8 MB of GeoJSON) 0.14 s instead of
    # 0.52 s per response, for 0.3 % more bytes. The responses are compressed on every request.
    app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=GZIP_LEVEL)
    app.add_middleware(HostGuard)

    def need_level(level: int) -> None:
        if level not in index.levels:
            raise HTTPException(404, detail=f"no level {level}; the levels are {index.levels}")

    level0 = index.by_level.get(0, [])
    if proj is not None and proj.country_name:
        country_name = proj.country_name
    else:
        country_name = level0[0]["name"] if len(level0) == 1 else None

    @app.get("/api/project")
    def project():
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
        }

    @app.get("/api/levels/{level}/units")
    def level_units(level: int):
        need_level(level)
        keys = ("unit_id", "name", "name_alt", "parent_id", "area_km2")
        return [{k: r[k] for k in keys} for r in index.by_level[level]]

    def geometry_bytes(level: int) -> bytes:
        built = fresh_display(frame_dir, level, frame_dir / FILES["units"])
        if built is not None:
            return built.read_bytes()
        return level_geojson(frame, level)

    @app.get("/api/levels/{level}/geometry")
    def level_geometry(level: int):
        need_level(level)
        body = cache.get(f"geometry:{level}", lambda: geometry_bytes(level))
        return Response(body, media_type="application/geo+json")

    def grid_bytes() -> bytes:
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
    def grid():
        return Response(cache.get("grid", grid_bytes), media_type="application/json")

    @app.get("/api/units/{unit_id}")
    def unit(unit_id: str, level: int | None = None):
        """The card for one unit.

        The same id can exist at two levels (a city that is both a district and a tehsil). Pass
        `?level=` to choose; without it the finest level holding the id is returned, and
        `levels_with_this_id` lists every level that has it.
        """
        return index.card(unit_id, level)

    def checks_body() -> dict:
        rows, why_not = checks_from_file(checks_path, frame_dir)
        if rows is not None:
            return {"source": "file", "rows": rows, "note": None}
        return {"source": "computed", "rows": run_checks(frame), "note": why_not}

    @app.get("/api/checks")
    def checks():
        return cache.get("checks", checks_body)

    dist = Path(web_dist) if web_dist is not None else DEFAULT_WEB_DIST
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    else:
        @app.get("/", response_class=HTMLResponse)
        def not_built():
            return NOT_BUILT_PAGE

    return app


def serve(path, host: str = "127.0.0.1", port: int = DEFAULT_PORT, open_browser: bool = True,
          web_dist: Path | None = None) -> None:
    """Run the server until interrupted, on a project folder or a frame folder (see `create_app`).
    Only 127.0.0.1 or localhost are accepted as `host`."""
    import uvicorn

    if host not in ALLOWED_HOSTS:
        raise ValueError(f"the server binds 127.0.0.1 only; got host {host!r}")
    app = create_app(Path(path), web_dist)
    url = f"http://127.0.0.1:{port}/"
    if open_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    print(f"Anora: serving {Path(path)} at {url} (Ctrl+C stops it)")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
