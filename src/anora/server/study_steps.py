"""New study's steps 2 and 3 (docs/SPEC_LAUNCHER.md; docs/VISION_1_0.md, "New study"): the boundaries are read first,
so the start screen can list the level-0 parts, each ticked (nothing is dropped by default), with the study's label,
and show for each H3 resolution offered how many hexagons the chosen parts make and what the map fetches to draw them,
before the person chooses; the build then uses only the ticked parts and the boundaries already read.

Routes, added to the launcher (anora.server.launcher) by add_routes:

    POST /api/start/parts      New study's step 1 ({country, provider, levels?, add_country_level?, country_name?}, as
                               POST /api/start/new takes them, without folder or h3): a job reading the boundaries
                               (fetched into a folder of the launcher's own, or $ANORA_CACHE_DIR, never the study's) ->
                               {study, country, country_name, provider, levels: [{level, name, name_plural}], parts:
                               [{id, name, n_level1, area_km2}], hexagons: hexagons() over every part}
    POST /api/start/hexagons   {study, level0}: hexagons() over those parts
    POST /api/start/new        with {study, level0, label, h3, folder}: the study built from the boundaries read (the
                               launcher's new_study: their files copied into the study's build/sources/)

hexagons(), for each resolution offered (3 to 7, the default's range, then each finer one while its expected count is
under the cell cap): `cells`, counted exactly as the frame builder makes them (the H3 cells whose centre lies in the
union of the chosen level-0 parts: anora.frame.grid.cells_in_outline over the outline anora.frame.build uses) while the
expected count is at most EXACT_MAX, else that expected count (the area over H3's mean cell area at the resolution;
`counted` false); and `map_bytes`, an estimate, never a measurement, of what the map fetches to draw them (GET
/api/grid, compact JSON): per hexagon its 15-character id (18 bytes with its quotes and comma), each level's unit id
under level 0 at the mean length of that level's ids (plus 3), and its nearest-assigned flag (2). The time a browser
takes to draw them is not measured here. Only the latest boundaries read are held; a newer read, a finished build or
the launcher's end lets them go, removing the folder they were fetched into when it is the launcher's own.
"""
from __future__ import annotations

import copy
import secrets
import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import h3
import shapely
from fastapi import Body, HTTPException

from anora import fetch, resume
from anora import project as proj
from anora.analysis.jobs import Handle, Stopped
from anora.frame.grid import (
    DEFAULT_CELL_CAP,
    MAX_DEFAULT_RES,
    MIN_DEFAULT_RES,
    cells_in_outline,
    expected_cells,
)
from anora.frame.model import BoundarySet
from anora.frame.projection import repaired

EXACT_MAX = 250_000          # counted exactly up to this many expected hexagons; estimated above
BYTES_ID, BYTES_FLAG, BYTES_QUOTES = 18, 2, 3       # GET /api/grid's compact JSON, per hexagon
GONE = "These boundaries are no longer held here (read again, or the start screen restarted); read them again."


@dataclass
class Staged:
    """Boundaries read for a New study not yet built."""

    bs: BoundarySet
    local: dict | None           # the [local] table for anora.toml (own files), else None
    provider: str
    country: str
    cache: Path | None           # where a provider's files were fetched; copied into the study by the build
    ours: bool                   # whether `cache` is the launcher's own folder, removed when let go


_lock = threading.Lock()
_held: dict[str, Staged] = {}


def _let_go(st: Staged) -> None:
    """Remove the folder the boundaries were fetched into, when it is the launcher's own."""
    if st.ours and st.cache is not None:
        shutil.rmtree(st.cache, ignore_errors=True)
        if st.cache.parent.parent == resume.settings_jobs():   # files/ of a finished job's checkpoint folder
            shutil.rmtree(st.cache.parent, ignore_errors=True)


def hold(st: Staged) -> str:
    """Keep these boundaries (and let any held before go); their token."""
    token = secrets.token_hex(8)
    with _lock:
        old = list(_held.values())
        _held.clear()
        _held[token] = st
    for o in old:
        _let_go(o)
    return token


def held(token) -> Staged:
    """The boundaries a token names; ValueError with GONE when they are not held."""
    with _lock:
        st = _held.get(str(token or ""))
    if st is None:
        raise ValueError(GONE)
    return st


def release(token=None) -> None:
    """Let the boundaries a token names go (every one when None)."""
    with _lock:
        gone = list(_held.values()) if token is None else [x for x in [_held.get(str(token))] if x is not None]
        for k in [k for k, v in _held.items() if v in gone]:
            del _held[k]
    for st in gone:
        _let_go(st)


def outline(bs: BoundarySet):
    """The study area's outline as anora.frame.build makes it: the union of its level-0 rows, repaired."""
    return shapely.union_all(repaired(bs.levels[0].units.geometry.values))


def offered(area_km2: float, cap: int = DEFAULT_CELL_CAP) -> list[int]:
    """The resolutions offered: MIN_DEFAULT_RES to MAX_DEFAULT_RES, then each finer one while under the cap."""
    out = list(range(MIN_DEFAULT_RES, MAX_DEFAULT_RES + 1))
    r = MAX_DEFAULT_RES + 1
    while r <= 15 and expected_cells(area_km2, r) < cap:
        out.append(r)
        r += 1
    return out


def bytes_per_hexagon(bs: BoundarySet) -> int:
    """What GET /api/grid sends per hexagon (see the module's docstring), from the mean length of each level's ids."""
    per = BYTES_ID + BYTES_FLAG
    for lv in bs.levels[1:]:
        ids = lv.units["unit_id"].astype("str")
        per += round(float(ids.str.len().mean()) if len(ids) else 0.0) + BYTES_QUOTES
    return per


def choose(bs: BoundarySet, level0) -> BoundarySet:
    """The boundaries of the chosen level-0 parts (anora.project.filter_study_area); ValueError in one sentence."""
    ids = [str(x) for x in (level0 or [])]
    if not ids:
        raise ValueError("Tick at least one part: a study needs one level-0 row or more.")
    try:
        return proj.filter_study_area(bs, ids)
    except proj.ProjectError as e:
        raise ValueError(str(e)[:1].upper() + str(e)[1:] + ".") from None


def hexagons(bs: BoundarySet, level0, cap: int = DEFAULT_CELL_CAP) -> dict:
    """For the chosen level-0 parts: {area_km2, default (the resolution the frame takes when none is chosen), cap,
    bytes_per_hexagon, exact_max, rows: [{res, cells, counted, mean_cell_km2, map_bytes}]} (the module's docstring)."""
    from anora.frame.grid import default_resolution
    study = choose(bs, level0)
    _, area = proj.outline_crs_and_area(study)
    shape = outline(study)
    per = bytes_per_hexagon(study)
    rows = []
    for r in offered(area, cap):
        want = expected_cells(area, r)
        counted = want <= EXACT_MAX
        n = len(cells_in_outline(shape, r)) if counted else round(want)
        rows.append({"res": r, "cells": n, "counted": counted, "mean_cell_km2": h3.average_hexagon_area(r, unit="km^2"),
                     "map_bytes": n * per})
    return {"area_km2": area, "default": default_resolution(area, cap), "cap": cap, "bytes_per_hexagon": per,
            "exact_max": EXACT_MAX, "rows": rows}


def read_job(h: Handle, spec: dict) -> dict:
    """Step 1's job: the boundaries fetched (a download shows its bytes and stops mid-file when cancelled) into the
    launcher's own folder or $ANORA_CACHE_DIR, read, and held; their level-0 parts and the hexagons over all of them.
    Cancelled or failed, the launcher's folder is removed. With a checkpoint (anora.resume; PLAN_1_0 RESUME) the
    launcher's folder is files/ in the checkpoint's, kept when a limit or the server stops the job, so Resume finds the
    files fetched (reused by their .sha256) and a partial one (continued by Range); the parts and the hexagons are read
    again, which is quick."""
    from anora.server import launcher
    cache, ours, cp = None, False, h.checkpoint
    token = fetch.on_chunk.set(lambda name, done, total: h.progress("fetch", f"Fetching {name}", done, total))
    try:
        h.progress("fetch", "Asking for the boundaries")
        provider, local = launcher._provider(spec)
        if local is None:
            cache = proj.cache_dir_from_env()
            if cache is None and cp is not None:
                cache, ours = cp.folder / "files", True
                cache.mkdir(parents=True, exist_ok=True)
            elif cache is None:
                cache, ours = Path(tempfile.mkdtemp(prefix="anora-new-study-")), True
            bs = provider.fetch(spec["country"], cache)
        else:
            bs = provider.fetch(spec["country"], None)
        if cp is not None:
            cp.done("fetch")
        h.progress("parts", f"Reading the level-0 parts of {bs.country_name}")
        parts = proj.level0_rows(bs)
        h.progress("hexagons", "Counting the hexagons")
        hexes = hexagons(bs, [p["id"] for p in parts])
        h.check()
    except BaseException as e:
        if ours and not resumable(e):
            shutil.rmtree(cache, ignore_errors=True)
        raise
    finally:
        fetch.on_chunk.reset(token)
    if cp is not None:
        cp.handed_on = ours                 # the files stay, held, once checkpoint.json goes (resume.Checkpoint.finish)
    study = hold(Staged(bs=bs, local=local, provider=provider.name, country=spec["country"], cache=cache, ours=ours))
    return {"study": study, "country": bs.country, "country_name": bs.country_name, "provider": provider.name,
            "levels": [{"level": lv.level, "name": lv.name, "name_plural": lv.name_plural} for lv in bs.levels],
            "parts": parts, "hexagons": hexes}


def resumable(e: BaseException) -> bool:
    """A job stopped by the server or Stop, or by a limit: what it fetched is kept for Resume."""
    return isinstance(e, Stopped) or resume.limit_of(e) is not None


def chosen(body: dict) -> dict:
    """The build's part of POST /api/start/new for boundaries already read: {staged, token, level0, label}; ValueError
    in one sentence for boundaries no longer held or no part ticked."""
    st = held(body.get("study"))
    level0 = body.get("level0")
    level0 = [str(p["id"]) for p in proj.level0_rows(st.bs)] if level0 is None else [str(x) for x in level0]
    choose(st.bs, level0)
    return {"staged": st, "token": str(body["study"]), "level0": level0, "label": str(body.get("label") or "").strip()}


def into(st: Staged, sources_dir: Path) -> BoundarySet:
    """A copy of the boundaries read, their files copied into the study's build/sources/ (own files stay where they
    are, as `anora new` leaves them)."""
    bs = copy.copy(st.bs)
    bs.sources = [copy.copy(s) for s in st.bs.sources]
    Path(sources_dir).mkdir(parents=True, exist_ok=True)
    if st.cache is not None:
        proj.copy_sources(bs, st.cache, sources_dir, st.provider, st.country)
    return bs


def add_routes(app, jobs, checked) -> None:
    """POST /api/start/parts and /api/start/hexagons on the launcher's app; `checked` turns a ValueError into its 422."""
    from anora.server import launcher

    @app.post("/api/start/parts")
    def parts(body: Annotated[dict | None, Body()] = None):
        """A job reading the boundaries, for New study's steps 2 and 3."""
        spec = checked(launcher.study_spec, body, False)
        return {"job": launcher.submit_checkpointed(jobs, "new-study-parts", read_job, spec)}

    @app.post("/api/start/hexagons")
    def hexes(body: Annotated[dict | None, Body()] = None):
        """The hexagons over the chosen level-0 parts, at each resolution offered."""
        b = body or {}
        st = checked(held, b.get("study"))
        if not isinstance(b.get("level0"), list):
            raise HTTPException(422, "Name the parts ticked, as a list of level-0 ids.")
        return checked(hexagons, st.bs, b["level0"])
