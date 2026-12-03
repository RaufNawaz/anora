"""What the imports without a matching step (points, rasters, other polygons) share: the frame's
targets, intersection areas, and the one layer each writes.

Targets: every unit of every level (units.parquet) and every hexagon (grid.parquet), geometry in
EPSG:4326 as the frame stores it, invalid polygons repaired for measuring (as the frame builder
does; the stored geometry is never altered). Areas are measured in the frame's equal-area
projection (frame.json's crs).

The layer (build/layers/<key>.parquet) has one row per id: every unit at every level, then every
hexagon. A unit id that two levels share (a city that is both a district and a tehsil) is written
once, so the layer joins at every level holding it (anora.analysis.context reads a layer without a
[match] level that way); when the two levels' values differ the import FAILs ("one_value_per_id").
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from anora import project as proj
from anora.frame.checks import FAIL, PASS, WARN, _listed, _n, _row, any_failed, write_checks
from anora.frame.io import FILES, META_FILE
from anora.ingest.recipe import ImportResult, Recipe, checks_path, layer_path

HEX = "hex"
# Two levels' values for one shared id agree when within this relative difference: the same
# polygon measured twice sums the same cells in another order.
SAME_VALUE_RTOL = 1e-9
# Before longitude/latitude geometry is projected, its edges get a vertex every this many degrees:
# an edge is straight in degrees, and projecting only its two ends would bend it (two shapes that
# share an edge drawn with different vertices would then overlap or leave a gap).
DENSIFY_DEG = 0.01


def projected(geoms: np.ndarray, crs_from, crs_to) -> np.ndarray:
    """Geometry moved from one CRS to another, densified first when it is in degrees."""
    from pyproj import CRS
    src, dst = CRS.from_user_input(crs_from), CRS.from_user_input(crs_to)
    if src == dst:
        return np.asarray(geoms, dtype=object)
    if src.is_geographic:
        geoms = shapely.segmentize(np.asarray(geoms, dtype=object), DENSIFY_DEG)
    return gpd.GeoSeries(geoms, crs=src).to_crs(dst).to_numpy()


def repair(geoms: np.ndarray) -> np.ndarray:
    """A copy with invalid geometries passed through make_valid; the input is returned when all are valid."""
    bad = ~shapely.is_valid(geoms)
    if bad.any():
        geoms = geoms.copy()
        geoms[bad] = shapely.make_valid(geoms[bad])
    return geoms


@dataclass
class TargetSet:
    """One level's units, or the hexagons: what a dataset's values are placed on."""

    name: int | str              # a level number, or HEX
    label: str                   # "district (level 2)", "hexagons (H3 resolution 5)"
    ids: np.ndarray              # str
    geoms: np.ndarray            # shapely, EPSG:4326, repaired


@dataclass
class Targets:
    """Every target set of the frame (levels coarsest first, then HEX), with projected copies cached."""

    crs: str                     # the frame's equal-area projection
    h3_res: int
    sets: list[TargetSet]
    _projected: dict = field(default_factory=dict)
    _outlines: dict = field(default_factory=dict)

    def in_crs(self, crs) -> list[np.ndarray]:
        """Every set's geometry in `crs` (computed once per crs)."""
        from pyproj import CRS
        key = str(crs)
        if key not in self._projected:
            moved = CRS.from_user_input(crs) != CRS.from_user_input(4326)
            self._projected[key] = [repair(projected(s.geoms, 4326, crs)) if moved else s.geoms for s in self.sets]
        return self._projected[key]

    def outline_in(self, crs):
        """The study area (the union of level 0) in `crs`. Slow on a detailed country (7 s for
        India), so only what needs the one shape asks for it."""
        key = str(crs)
        if key not in self._outlines:
            self._outlines[key] = repair(np.array([shapely.union_all(self.in_crs(crs)[0])], dtype=object))[0]
        return self._outlines[key]


def read_targets(project: proj.Project) -> Targets:
    """The built frame's units and hexagons as Targets; ProjectError when no frame is built."""
    fd = project.frame_dir
    if not (fd / FILES["units"]).is_file():
        raise proj.ProjectError(f"no frame has been built in {fd}; run `anora frame build` first")
    meta = json.loads((fd / META_FILE).read_text(encoding="utf-8"))
    units = gpd.read_parquet(fd / FILES["units"], columns=["unit_id", "level", "geometry"])
    grid = gpd.read_parquet(fd / FILES["grid"], columns=["h3_id", "geometry"])
    sets = []
    for level in sorted(int(v) for v in units["level"].unique()):
        u = units[units["level"] == level]
        name = project.level_names.get(level, f"level {level}")
        sets.append(TargetSet(level, f"{name} (level {level})", u["unit_id"].astype(str).to_numpy(),
                              repair(np.asarray(u.geometry.values, dtype=object))))
    sets.append(TargetSet(HEX, f"hexagons (H3 resolution {int(meta['h3_res'])})", grid["h3_id"].astype(str).to_numpy(),
                          np.asarray(grid.geometry.values, dtype=object)))
    return Targets(crs=meta["crs"], h3_res=int(meta["h3_res"]), sets=sets)


def intersection_pieces(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(i, j, a[i] & b[j]) for every pair whose intersection has a positive area. A pair where
    b[j] wholly holds a[i] takes a[i] itself without an overlay (most pairs, and the costly ones:
    a small shape inside a large, detailed unit)."""
    if len(a) == 0 or len(b) == 0:
        return np.zeros(0, int), np.zeros(0, int), np.zeros(0, dtype=object)
    tree = shapely.STRtree(b)
    ia, ib = tree.query(a, predicate="intersects")
    shapely.prepare(b)   # speeds up the many contains_properly tests against the same b
    inside = shapely.contains_properly(b[ib], a[ia])
    geoms = a[ia].copy()
    rest = ~inside
    geoms[rest] = shapely.intersection(a[ia[rest]], b[ib[rest]])
    keep = shapely.area(geoms) > 0
    return ia[keep], ib[keep], geoms[keep]


def intersection_areas(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(i, j, area) for every pair a[i], b[j] whose intersection has a positive area (see
    intersection_pieces)."""
    ia, ib, geoms = intersection_pieces(a, b)
    return ia, ib, shapely.area(geoms)


def _same(a: float, b: float) -> bool:
    """Equal within SAME_VALUE_RTOL; two NaNs count as the same (both levels gave no value)."""
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    return abs(a - b) <= SAME_VALUE_RTOL * max(abs(a), abs(b))


def finish(project: proj.Project, r: Recipe, checks: list[dict],
           values: list[tuple[TargetSet, dict[str, np.ndarray]]]) -> ImportResult:
    """Write the layer (one row per id, every set; see the module's docstring) unless a check
    FAILs, and the checks. `values`: per target set, {column: one value per id}."""
    rows: dict[str, dict[str, float]] = {}
    where: dict[str, str] = {}
    clash = []
    for ts, cols in values:
        for i, uid in enumerate(ts.ids):
            v = {c: float(a[i]) for c, a in cols.items()}
            if uid not in rows:
                rows[uid], where[uid] = v, ts.label
            elif not all(_same(v[c], rows[uid][c]) for c in v):
                clash.append(f"{uid} ({where[uid]} and {ts.label})")
    checks.append(_row("one_value_per_id", f"{_n(len(clash), 'id')} with two different values"
                       + (f": {_listed(clash)}" if clash else ""),
                       "an id two levels share is written once, so both levels must give it one value",
                       FAIL if clash else PASS, "; ".join(clash)))
    lp = layer_path(project, r.key)
    if any_failed(checks):
        lp.unlink(missing_ok=True)
        layer = None
    else:
        names = r.column_names
        out = pd.DataFrame({"unit_id": pd.Series(list(rows), dtype=object),
                            **{c: np.array([rows[u][c] for u in rows], dtype=float) for c in names}})
        lp.parent.mkdir(parents=True, exist_ok=True)
        tmp = lp.with_name(lp.name + ".part")   # write then rename: a reader never sees half a layer
        out.to_parquet(tmp, index=False)
        os.replace(tmp, lp)
        layer = lp
    write_checks(checks, checks_path(project, r.key))
    return ImportResult(recipe=r, rows=[], checks=checks, layer=layer)


def counted_row(name: str, ts: TargetSet, got: float, expected: float, what: str) -> dict:
    """How much of `expected` (points, or area) the set's targets received: units with gaps
    between them, or hexagons (cells whose centre is in the study area) along its edge, can miss
    some. A warn, never a FAIL: the missing part is reported, not spread."""
    lost = expected - got
    ok = abs(lost) <= 1e-9 * max(1.0, abs(expected))
    return _row(f"{name}_{ts.name}", f"{ts.label}: {got:,.6g} of {expected:,.6g} {what} fall in a unit"
                + ("" if ok else f"; {lost:,.6g} in none"),
                "the units of a level, or the hexagons, may not cover the whole study area", PASS if ok else WARN)
