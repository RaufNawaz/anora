"""Display geometry: each level's polygons simplified for the map, written at build time.

`anora frame build` writes `build/frame/display/level_<n>.geojson` with `write_display`; the server
serves that file when it is present and not older than units.parquet, and otherwise computes the
same bytes with `level_geojson` on first request. This module imports no web framework, so the
command line can use it without FastAPI installed.

Simplification. A level's polygons are simplified in the frame's own equal-area projection
(metres) with

    tolerance = clamp(SIMPLIFY_FRACTION * sqrt(median unit area), SIMPLIFY_MIN_M, SIMPLIFY_MAX_M)

so a level of small units keeps more detail than a level of large ones. If the encoded GeoJSON is
still larger than GEOMETRY_BUDGET_BYTES, the tolerance is doubled and the level simplified again
from the original, at most SIMPLIFY_MAX_DOUBLINGS times. The method is shapely's
`coverage_simplify` (GEOS coverage simplification, Visvalingam-Whyatt), which simplifies each
shared edge once so neighbours keep sharing it; if it raises (polygons that are not a valid
coverage), `simplify(preserve_topology=True)` is used for that level instead.

Slivers. Before simplifying, the parts of a MultiPolygon whose area in the projection is below
(SLIVER_FACTOR * tolerance)^2 are dropped, always keeping each unit's largest part, so islets and
delta slivers do not clot into blobs at country zoom and no unit disappears. This is display
geometry only: the frame (units.parquet) keeps every part, and every area and check is measured
on it. The number of parts dropped is reported.

The FeatureCollection carries an "anora" member: level, tolerance_m, parts_dropped, method,
coordinate_decimals, doublings. Coordinates are rounded to 5 decimals (about 1 m). The encoding
is compact UTF-8 JSON.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import mapping

from .model import Frame

SIMPLIFY_FRACTION = 0.004          # of the side of a square with the level's median unit area
SIMPLIFY_MIN_M = 20.0
SIMPLIFY_MAX_M = 5_000.0
GEOMETRY_BUDGET_BYTES = 4_000_000  # uncompressed GeoJSON per level
SIMPLIFY_MAX_DOUBLINGS = 6
COORD_DECIMALS = 5
SLIVER_FACTOR = 4.0                # a part smaller than (4 * tolerance)^2 is dropped from display

DISPLAY_DIR = "display"


def display_path(frame_dir, level: int) -> Path:
    """Where the display geometry of one level is written: <frame>/display/level_<n>.geojson."""
    return Path(frame_dir) / DISPLAY_DIR / f"level_{int(level)}.geojson"


def _s(v) -> str | None:
    """A string, or None for a missing value (pandas keeps missing strings as NaN)."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return str(v)


def json_bytes(obj) -> bytes:
    """Compact UTF-8 JSON; NaN raises rather than writing the non-standard `NaN` token."""
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def polygonal(g):
    """A valid Polygon or MultiPolygon for g (make_valid can return a GeometryCollection)."""
    if g is None or g.is_empty:
        return g
    if not g.is_valid:
        g = shapely.make_valid(g)
    if g.geom_type in ("Polygon", "MultiPolygon"):
        return g
    polys = [p for p in shapely.get_parts(g) if p.geom_type in ("Polygon", "MultiPolygon")]
    return shapely.union_all(polys) if polys else shapely.Polygon()


def simplify_tolerance(areas_km2) -> float:
    """The starting tolerance in metres for a level whose units have these areas (km²)."""
    a = np.asarray([x for x in areas_km2 if x is not None and math.isfinite(x) and x > 0], dtype=float)
    if not len(a):
        return SIMPLIFY_MIN_M
    side_m = math.sqrt(float(np.median(a)) * 1e6)
    return float(min(max(SIMPLIFY_FRACTION * side_m, SIMPLIFY_MIN_M), SIMPLIFY_MAX_M))


def drop_slivers(geoms_proj: np.ndarray, min_area_m2: float) -> tuple[np.ndarray, int]:
    """Each MultiPolygon without its parts smaller than `min_area_m2` (projected metres), keeping
    its largest part whatever its size. Polygons are returned as they are. Returns the new array
    and the number of parts dropped."""
    out = np.asarray(geoms_proj, dtype=object).copy()
    dropped = 0
    for i, g in enumerate(out):
        if g is None or g.is_empty or g.geom_type != "MultiPolygon":
            continue
        parts = shapely.get_parts(g)
        areas = shapely.area(parts)
        keep = areas >= min_area_m2
        keep[int(np.argmax(areas))] = True
        n = int((~keep).sum())
        if n:
            dropped += n
            kept = parts[keep]
            out[i] = kept[0] if len(kept) == 1 else shapely.MultiPolygon(list(kept))
    return out, dropped


def _simplify(geoms_proj: np.ndarray, tol: float) -> tuple[np.ndarray, str]:
    """The level simplified at `tol` metres and the method used (see the module docstring)."""
    try:
        out = shapely.coverage_simplify(geoms_proj, tol)
        method = "shapely.coverage_simplify"
    except Exception:  # noqa: BLE001 - GEOS raises several types for an invalid coverage
        out = shapely.simplify(geoms_proj, tol, preserve_topology=True)
        method = "shapely.simplify(preserve_topology=True)"
    out = np.asarray(out, dtype=object)
    lost = shapely.is_empty(out) | shapely.is_missing(out)
    if lost.any():                      # never drop a unit: keep it unsimplified
        out[lost] = geoms_proj[lost]
    return out, method


def level_geojson(frame: Frame, level: int) -> bytes:
    """The GeoJSON FeatureCollection for one level, encoded (see the module docstring)."""
    return level_display(frame, level)[0]


def level_display(frame: Frame, level: int) -> tuple[bytes, dict]:
    """`level_geojson`'s bytes and the "anora" member they carry."""
    lv = frame.units[frame.units["level"] == level]
    src = np.asarray([polygonal(g) for g in lv.geometry.values], dtype=object)
    proj = np.asarray(gpd.GeoSeries(src, crs=4326).to_crs(frame.crs).values, dtype=object)
    tol = simplify_tolerance(lv["area_km2"].tolist())
    ids = [_s(v) for v in lv["unit_id"]]
    names = [_s(v) for v in lv["name"]]
    parents = [_s(v) for v in lv["parent_id"]]
    body, info = b"", {}
    for attempt in range(SIMPLIFY_MAX_DOUBLINGS + 1):
        kept, dropped = drop_slivers(proj, (SLIVER_FACTOR * tol) ** 2)
        simple, method = _simplify(kept, tol)
        back = np.asarray(gpd.GeoSeries(simple, crs=frame.crs).to_crs(4326).values, dtype=object)
        back = shapely.transform(back, lambda c: np.round(c, COORD_DECIMALS))
        features = [{"type": "Feature",
                     "properties": {"unit_id": i, "name": n, "parent_id": p},
                     "geometry": mapping(g)}
                    for i, n, p, g in zip(ids, names, parents, back)]
        info = {"level": level, "tolerance_m": round(tol, 1), "parts_dropped": dropped,
                "method": method, "coordinate_decimals": COORD_DECIMALS, "doublings": attempt}
        body = json_bytes({"type": "FeatureCollection", "anora": info, "features": features})
        if len(body) <= GEOMETRY_BUDGET_BYTES:
            break
        tol *= 2
    return body, info


def write_display(frame: Frame, frame_dir) -> list[tuple[Path, dict]]:
    """Write every level's display geometry into <frame_dir>/display/, replacing what was there.
    Each file holds exactly the bytes `level_geojson` returns (compact UTF-8 JSON, no newline
    translation). Returns (path, the file's "anora" member) per level, coarsest first."""
    out_dir = Path(frame_dir) / DISPLAY_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("level_*.geojson"):
        old.unlink()
    written = []
    for level in sorted(int(v) for v in frame.units["level"].unique()):
        path = display_path(frame_dir, level)
        body, info = level_display(frame, level)
        # Write then rename, so the server never serves a half-written file.
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(body)
        tmp.replace(path)
        written.append((path, info))
    return written


def fresh_display(frame_dir, level: int, units_file: Path) -> Path | None:
    """The display file of `level` when it exists and is not older than `units_file`; else None."""
    path = display_path(frame_dir, level)
    try:
        if path.stat().st_mtime >= Path(units_file).stat().st_mtime:
            return path
    except OSError:
        return None
    return None
