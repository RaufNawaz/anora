"""Lines (roads, rivers, rail, borders) measured on every unit of every level and every hexagon
(Phase 4, "Lines and distances").

The lines come from a GeoPackage, a GeoJSON or a zipped shapefile (LineString or MultiLineString),
optionally only the features whose attribute is one of some values (`filter`, "highway=primary,trunk",
recorded in the recipe). The measures, any of:

    density      <key>_km            km of line inside the unit
                 <key>_km_per_km2    that length per km² of the unit's area
    distance     <key>_dist_km       km from the unit's representative point (the frame's cx_m, cy_m;
                                     a hexagon: its H3 cell centre) to the nearest line
    buffer:B     <key>_within_<B>km  share of the unit within B km of a line: by area, or by population
                                     (`population`, DATASET.COLUMN of a raster or a layer)

Where it is measured. Everything is measured in the frame's equal-area projection (frame.json's crs);
lines in degrees get a vertex every 0.01° first (as the frame's own polygons do), so a long segment
follows its path. The projection keeps areas exactly; lengths and straight-line distances are off by
its scale, which for the frame's Lambert azimuthal equal-area projection lies between cos(c/2) and
1/cos(c/2) at angular distance c from its centre (India, out to about 17° from 23° N 80° E: up to
about 1.1%; the `length_scale` check reports the largest at the units' points and hexagon centres
of each project). Distances are straight lines in the projection, not geodesics: at country scale
the difference is that same scale error, far below the error in where a road or river is drawn.
Distances are to any line of the file (after the filter), inside the study area or not: a road just
across the border is the nearest road.

Lengths. A line wholly inside a unit counts in full; one crossing its edge is cut. A line on a
shared boundary (a river along a border; a borders layer) counts half to each side, so it is
counted once; on the study area's outer edge, half is inside it.

Buffers. Each line's B km buffer (round ends and joins, QUAD_SEGS segments per quarter circle, so
a round end has 0.998 of a circle's area) is unioned with the others, then cut into square tiles of
TILE_M (so no single union holds the whole country), and each tile's piece intersected with every
unit: the share is the pieces' area over the unit's. With a population, each piece is weighted by
the people in it: a raster dataset's cells, each by the share of its area inside the piece (the
exact partial-pixel weighting of anora.ingest.raster.zonal), or a layer's population per unit of
one level, spread evenly over each unit's area. Population-weighted shares are modelled
(modelled = true): a gridded population is itself a modelled surface, and within a cell (or a unit)
people are taken as spread evenly. Lengths, distances and area shares are measured (modelled =
false).

Checks (FAIL writes no layer): the file has a CRS; every feature is a line; some line is left after
the filter; conservation (with density, the measure that has lengths): the km summed over the units
of each level equals the km of line inside the study area (and over the hexagons, the km inside the
hexagons) within CONSERVE_RTOL; with a
population raster, no negative cells, and with a population layer, every unit of its level has a
value. Reported: the features the filter keeps, lines wholly outside the study area (by row) and the
km outside it, empty or zero-length features (by row), the projection's length scale.
"""
from __future__ import annotations

import math
from pathlib import Path

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import shapely

from anora import project as proj
from anora.frame.checks import FAIL, PASS, WARN, _listed, _n, _row, any_failed
from anora.frame.io import FILES
from anora.frame.projection import repaired
from anora.ingest import raster
from anora.ingest import recipe as rc
from anora.ingest.layers import (
    HEX,
    Targets,
    finish,
    intersection_areas,
    intersection_pieces,
    projected,
    read_targets,
)
from anora.ingest.table import (
    FormatError,
    IngestError,
    check_key,
    detect_kind,
    key_strings,
    register_source,
    safe_filename,
)

DEFAULT_MEASURES = ("density", "distance")
CONSERVE_RTOL = 1e-6
TILE_M = 20_000.0       # the side of the tiles the buffers' union is cut into, in metres (India: 224 s against 262 s at 50 km)
QUAD_SEGS = 16
SMALL = 1_000           # most vertices a unit's piece has when lines and buffers are cut by it
LINE_TYPES = (1, 5)     # shapely type ids of LineString and MultiLineString


# --------------------------------------------------------------------------- arguments

def parse_filter(text: str) -> tuple[str, list[str]]:
    """"highway=primary,trunk" -> ("highway", ["primary", "trunk"]); "" -> ("", [])."""
    text = (text or "").strip()
    if not text:
        return "", []
    col, eq, values = text.partition("=")
    vals = [v.strip() for v in values.split(",") if v.strip()]
    if not eq or not col.strip() or not vals:
        raise IngestError(f"filter {text!r}: write COLUMN=VALUE[,VALUE...], e.g. highway=primary,trunk")
    return col.strip(), vals


def parse_measures(items) -> list[str]:
    """The measures, checked and written one way: density, distance, buffer:B (B in km, > 0)."""
    out = []
    for m in [str(x).strip().lower() for x in (items or DEFAULT_MEASURES) if str(x).strip()]:
        if m.startswith("buffer:"):
            try:
                b = float(m.split(":", 1)[1])
            except ValueError:
                b = math.nan
            if not (math.isfinite(b) and b > 0):
                raise IngestError(f"measure {m!r}: the buffer is a distance in km above 0, e.g. buffer:2")
            m = f"buffer:{b:g}"
        elif m not in DEFAULT_MEASURES:
            raise IngestError(f"measure {m!r} is not one of density, distance, buffer:B (B in km)")
        if m not in out:
            out.append(m)
    if not out:
        raise IngestError("name at least one measure: density, distance, buffer:B")
    return out


def _buffers(measures: list[str]) -> list[float]:
    """The buffer distances (km) among the parsed measures."""
    return [float(m.split(":", 1)[1]) for m in measures if m.startswith("buffer:")]


def column_names(key: str, measures: list[str]) -> dict[str, list[str]]:
    """{measure: the layer columns it writes} (the module docstring's names); "-" in the key and
    "." in a buffer distance become "_" and "p", so every name is a valid identifier."""
    k = key.replace("-", "_")
    out = {}
    for m in measures:
        if m == "density":
            out[m] = [f"{k}_km", f"{k}_km_per_km2"]
        elif m == "distance":
            out[m] = [f"{k}_dist_km"]
        else:
            out[m] = [f"{k}_within_{m.split(':', 1)[1].replace('.', 'p')}km"]
    return out


def read_lines(path, name: str | None = None, layer: str | None = None) -> gpd.GeoDataFrame:
    """A line file as GDAL (pyogrio) reads it; FormatError naming the file when it cannot."""
    name = name or Path(path).name
    try:
        return gpd.read_file(path, layer=layer or None)
    except Exception as e:     # noqa: BLE001 - GDAL's errors have no common class; the file is the user's
        raise FormatError(f"{name} could not be read as lines{f' (layer {layer!r})' if layer else ''}: {e}") from None


def _population(project: proj.Project, spec: str) -> tuple[rc.Recipe, str]:
    """The dataset and column `spec` (DATASET.COLUMN) names."""
    ds, _, col = (spec or "").partition(".")
    if not ds or not col:
        raise IngestError(f"population {spec!r}: name it as DATASET.COLUMN (a raster dataset, or a dataset's layer)")
    pr = rc.read_recipe(project, ds)
    if col not in pr.column_names:
        raise IngestError(f"population {spec!r}: dataset {ds} has no column {col!r}; it has {', '.join(pr.column_names)}")
    return pr, col


# --------------------------------------------------------------------------- the import

def _method(r: rc.Recipe, measure: str, name: str, population: str) -> str:
    """The codebook's `method` sentence for column `name` of `measure`."""
    o = r.options
    what = f"the lines of {r.file}" + (f" with {o['filter_column']} in {{{', '.join(o['filter_values'])}}}"
                                       if o["filter_column"] else "")
    where = ("in the frame's equal-area projection (lines in degrees given a vertex every 0.01° first; a line on a "
             "shared boundary counts half to each side)")
    if name.endswith("_km_per_km2"):
        return f"km of {what} inside the unit per km² of the unit's area, both {where}"
    if measure == "density":
        return f"km of {what} inside the unit, {where}"
    if measure == "distance":
        return (f"straight-line distance in km, in the frame's equal-area projection, from the unit's representative "
                f"point (hexagons: the H3 cell centre) to the nearest of {what}, inside the study area or not")
    b = measure.split(":", 1)[1]
    head = (f"share of the unit's {'population' if population else 'area'} within {b} km of {what}: the lines' {b} km "
            f"buffers (round ends, {QUAD_SEGS} segments per quarter circle) unioned and intersected with the unit, "
            f"areas in the frame's equal-area projection")
    if not population:
        return head
    return head + (f"; each part weighted by the population in {population}, each raster cell by the share of its "
                   f"area inside (a layer: each unit's population spread evenly over its area). Modelled: a "
                   f"gridded population is a modelled surface, and people are taken as spread evenly within each "
                   f"cell or unit")


def add_lines(project: proj.Project, path, *, key: str, measures=None, filter: str = "", population: str = "",
              layer: str | None = None, filename: str | None = None) -> rc.ImportResult:
    """Pin the line file as dataset `key`, measure it on every unit and hexagon and write the
    recipe, the checks and, when nothing FAILs, the layer. Raises IngestError for a bad argument or
    an unreadable file; nothing is written then."""
    check_key(key)
    if key in rc.RESERVED_KEYS:
        raise IngestError(f"dataset key {key!r} is reserved; choose another with --name")
    measures = parse_measures(measures)
    fcol, fvals = parse_filter(filter)
    if population and not _buffers(measures):
        raise IngestError("a population weights the share within a buffer: add buffer:B (km) to the measures")
    name = safe_filename(filename or Path(path).name)
    kind, fmt = detect_kind(name)
    if kind != "polygons":
        raise IngestError(f"{name} is not a line file (.gpkg, .geojson, or a .zip holding a shapefile)")
    gdf = read_lines(path, name, layer)
    have = [str(c) for c in gdf.columns if c != "geometry"]
    if fcol and fcol not in have:
        raise IngestError(f"{name} has no column {fcol!r} to filter on; its columns are {', '.join(have)}")
    pop_sha = _population(project, population)[0].sha256 if population else ""
    targets = read_targets(project)              # the frame exists, before anything is written
    src = register_source(project, key, path, name)
    r = rc.Recipe(key=key, file=name, sha256=src.sha256, format=fmt, rows=len(gdf), level=None, key_column="", by="",
                  kind="lines", options={"layer": layer or "", "filter_column": fcol, "filter_values": fvals,
                                         "measures": measures, "population": population or "",
                                         "population_sha256": pop_sha})
    old = {c["name"]: c for c in rc.read_recipe(project, key).columns} if rc.recipe_path(project, key).is_file() else {}
    cols = []
    for m, names in column_names(key, measures).items():
        for n in names:
            pop = population if m.startswith("buffer:") else ""
            unit = ("km/km²" if n.endswith("_km_per_km2") else "km" if m in DEFAULT_MEASURES else "share")
            given = {"unit": unit, "modelled": bool(pop), "method": _method(r, m, n, pop)}
            if unit != "km":
                given["rate"] = True
            cols.append(rc.codebook_entry(n, {**old.get(n, {}), **given}))
    r.columns = cols
    rc.write_recipe(project, r)
    return compute(project, r, gdf, targets)


def replay(project: proj.Project, r: rc.Recipe) -> rc.ImportResult:
    """Rebuild the dataset from its recipe and pinned file (IngestError when missing or changed)."""
    path = rc.pinned(project, rc.source_path(project, r), r.sha256, f"dataset {r.key}")
    return compute(project, r, read_lines(path, r.file, r.options.get("layer") or None), read_targets(project))


# --------------------------------------------------------------------------- measuring

def _boundaries(g: np.ndarray) -> np.ndarray:
    """Each polygon's boundary; a repaired unit that is a collection (polygon and a stray line) gets
    its polygons' boundary."""
    b = shapely.boundary(g)
    bad = np.flatnonzero(shapely.is_missing(b))
    if len(bad):
        parts, owner = raster._polygon_parts(g[bad])
        b[bad] = shapely.boundary(shapely.multipolygons(parts, indices=owner))
    return b


def _small(geoms: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(polygons of at most SMALL vertices, the index of the geometry each is part of): a large unit
    halved again and again across its longer side. An overlay costs the whole of a polygon however
    little of it a line touches (India's outline has about a million vertices), so lines and buffers
    are cut by the small pieces; a line along a cut counts half to each piece, all to the unit."""
    pieces, owner = raster._polygon_parts(np.asarray(geoms, dtype=object))
    done, done_owner = [], []
    while len(pieces):
        ok = shapely.get_num_coordinates(pieces) <= SMALL
        done.append(pieces[ok])
        done_owner.append(owner[ok])
        big, owner = pieces[~ok], owner[~ok]
        x0, y0, x1, y1 = shapely.bounds(big).T
        wide = x1 - x0 >= y1 - y0
        mx, my = np.where(wide, (x0 + x1) / 2, x1), np.where(wide, y1, (y0 + y1) / 2)
        halves = np.concatenate([shapely.intersection(big, shapely.box(x0, y0, mx, my)),
                                 shapely.intersection(big, shapely.box(np.where(wide, mx, x0),
                                                                        np.where(wide, y0, my), x1, y1))])
        pieces, idx = raster._polygon_parts(halves)
        owner = np.concatenate([owner, owner])[idx]
    return np.concatenate(done), np.concatenate(done_owner)


def _lengths(lines: np.ndarray, polys: np.ndarray, bounds: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(line, polygon, metres of the line inside the polygon) for every pair that meet. Each line
    part is cut on its own (an overlay of several would merge two lines drawn on the same path); a
    stretch along the polygon's boundary counts half."""
    ip, il = shapely.STRtree(lines).query(polys, predicate="intersects")
    shapely.prepare(polys)
    inside = shapely.contains_properly(polys[ip], lines[il])
    out = shapely.length(lines[il])
    cut = ~inside
    a, p = lines[il[cut]], ip[cut]
    # Length inside minus half the length on the edge: what lies on a shared edge is split between the sides.
    out[cut] = shapely.length(shapely.intersection(a, polys[p])) - 0.5 * shapely.length(shapely.intersection(a, bounds[p]))
    return il, ip, out


def _buffer_tiles(lines: np.ndarray, metres: float, bounds) -> np.ndarray:
    """The union of the lines' buffers, cut into square tiles over `bounds` (pieces whose areas add
    up to the union's)."""
    x0, y0, x1, y1 = bounds
    nx, ny = max(1, math.ceil((x1 - x0) / TILE_M)), max(1, math.ceil((y1 - y0) / TILE_M))
    xs, ys = x0 + TILE_M * np.arange(nx + 1), y0 + TILE_M * np.arange(ny + 1)
    gx, gy = (a.ravel() for a in np.meshgrid(np.arange(nx), np.arange(ny)))
    tiles = shapely.box(xs[gx], ys[gy], xs[gx + 1], ys[gy + 1])
    it, il = shapely.STRtree(lines).query(tiles, predicate="dwithin", distance=metres)
    # Group the lines near each tile, buffer each group as one MultiLineString, and clip it to the tile.
    order = np.argsort(it, kind="stable")
    it, il = it[order], il[order]
    used, group = np.unique(it, return_inverse=True)
    if not len(used):
        return np.zeros(0, dtype=object)
    multi = shapely.multilinestrings(lines[il], indices=group)
    pieces = shapely.intersection(shapely.buffer(multi, metres, quad_segs=QUAD_SEGS), tiles[used])
    return pieces[shapely.area(pieces) > 0]


def _points(project: proj.Project, targets: Targets) -> list[np.ndarray]:
    """Per target set, its points in the frame's projection: the units' representative points as
    the frame stores them, the hexagons' H3 cell centres."""
    units = pd.read_parquet(project.frame_dir / FILES["units"], columns=["level", "cx_m", "cy_m"])
    out = []
    for ts in targets.sets:
        if ts.name == HEX:
            ll = np.array([h3.cell_to_latlng(c) for c in ts.ids]).reshape(-1, 2)   # (lat, lng) rows
            out.append(gpd.GeoSeries(shapely.points(ll[:, 1], ll[:, 0]), crs=4326).to_crs(targets.crs).to_numpy())
        else:
            u = units[units["level"] == ts.name]
            out.append(shapely.points(u["cx_m"].to_numpy(float), u["cy_m"].to_numpy(float)))
    return out


def _scale_error(points_m: list[np.ndarray], crs: str) -> float:
    """The largest departure from 1 of the projection's scale in any direction at the points."""
    from pyproj import Proj
    ll = gpd.GeoSeries(np.concatenate(points_m), crs=crs).to_crs(4326)
    f = Proj(crs).get_factors(ll.x.to_numpy(), ll.y.to_numpy())
    return float(max(np.max(f.tissot_semimajor) - 1, 1 - np.min(f.tissot_semiminor)))


def _rows(idx) -> str:
    """0-based feature indices as the 1-based row numbers a person reads, listed."""
    return _listed([str(i + 1) for i in idx])


def compute(project: proj.Project, r: rc.Recipe, gdf: gpd.GeoDataFrame, targets: Targets) -> rc.ImportResult:
    """Run the checks and, when none FAILs, measure every requested measure on every target set;
    writes the checks and the layer through `finish`."""
    o = r.options
    measures = list(o["measures"])
    checks = [_row("rows_read", f"{_n(len(gdf), 'feature')} read from {r.file}"
                   + (f", layer {o['layer']!r}" if o.get("layer") else ""), f"SHA-256 {r.sha256}", PASS)]
    checks.append(_row("crs", f"CRS {gdf.crs.to_string()}" if gdf.crs is not None else f"{r.file} has no CRS",
                       "lines without a CRS cannot be placed", PASS if gdf.crs is not None else FAIL))
    geoms = np.asarray(gdf.geometry.values, dtype=object)
    empty = shapely.is_missing(geoms) | shapely.is_empty(geoms)
    notline = np.flatnonzero(~empty & ~np.isin(shapely.get_type_id(geoms), LINE_TYPES))
    kinds = sorted({str(geoms[i].geom_type) for i in notline})
    checks.append(_row("geometry", f"{_n(len(notline), 'feature')} not a line" + (f" ({', '.join(kinds)}): rows "
                       f"{_rows(notline)}" if len(notline) else ""), "LineString or MultiLineString",
                       FAIL if len(notline) else PASS, " ".join(str(i + 1) for i in notline)))
    if any_failed(checks):
        return finish(project, r, checks, [])
    keep = np.ones(len(gdf), bool)
    if o["filter_column"]:
        if o["filter_column"] not in gdf.columns:
            raise IngestError(f"{r.file} has no column {o['filter_column']!r} to filter on")
        keep = np.isin(np.array(key_strings(gdf[o["filter_column"]]), dtype=object), list(o["filter_values"]))
        checks.append(_row("filter", f"{_n(int(keep.sum()), 'feature')} of {len(gdf):,} with {o['filter_column']} in "
                           f"{{{', '.join(o['filter_values'])}}}", "the filter recorded in the recipe", PASS))
    length = np.where(empty, 0.0, shapely.length(geoms))
    # What is left out: whole features only (a degenerate part of a longer line is dropped, the rest measured).
    bad = np.flatnonzero(keep & (empty | (length == 0)))
    checks.append(_row("empty", f"{_n(len(bad), 'feature')} empty or zero-length"
                       + (f": rows {_rows(bad)}" if len(bad) else ""), "they hold no length and are left out",
                       WARN if len(bad) else PASS, " ".join(str(i + 1) for i in bad)))
    use = np.flatnonzero(keep & ~empty & (length > 0))
    checks.append(_row("lines", f"{_n(len(use), 'feature')} measured", "FAIL when no line is left to measure",
                       PASS if len(use) else FAIL))
    population = o.get("population") or ""
    if population:
        pr = _population(project, population)[0]
        if pr.sha256 != o.get("population_sha256"):
            raise IngestError(f"population {population}: dataset {pr.key}'s file is now SHA-256 {pr.sha256}, the "
                              f"recipe records {o.get('population_sha256')}; add the lines again to use it")
    if any_failed(checks):
        return finish(project, r, checks, [])

    parts, owner = shapely.get_parts(geoms[use], return_index=True)
    pos = shapely.length(parts) > 0                            # segmentize (in projected) fails on a 1-point part
    parts, owner = parts[pos], owner[pos]
    lines = projected(parts, gdf.crs, targets.crs)
    nonzero = shapely.length(lines) > 0                        # a zero-length part of a longer feature
    lines, owner = lines[nonzero], owner[nonzero]
    sets_m = targets.in_crs(targets.crs)
    outline = _small(np.array([targets.outline_in(targets.crs)], dtype=object))[0]
    il, _, inside = _lengths(lines, outline, _boundaries(outline))
    clipped = np.bincount(il, weights=inside, minlength=len(lines))
    total_km, in_km = float(shapely.length(lines).sum()) / 1000, float(clipped.sum()) / 1000
    per_feature = np.bincount(owner, weights=clipped, minlength=len(use))
    out_rows = use[per_feature <= 0]
    checks.append(_row("outside", f"{_n(len(out_rows), 'feature')} wholly outside the study area"
                       + (f": rows {_rows(out_rows)}" if len(out_rows) else "")
                       + f"; {total_km - in_km:,.6g} of {total_km:,.6g} km outside it",
                       "outside lines count only for distances and buffers", WARN if len(out_rows) else PASS,
                       " ".join(str(i + 1) for i in out_rows)))
    points = _points(project, targets)
    err = _scale_error(points, targets.crs)
    checks.append(_row("length_scale", f"the projection's scale in any direction is within {err:.3%} of true at the "
                       "units' points and hexagon centres", f"lengths and distances are measured in {targets.crs}; "
                       "it keeps areas, not lengths", PASS))

    names = column_names(r.key, measures)
    buffers = _buffers(measures)
    weigh = _weigher(project, population, targets, sets_m, checks) if population and buffers else None
    if any_failed(checks):
        return finish(project, r, checks, [])
    bbox = shapely.total_bounds(np.concatenate(sets_m))
    tiles = {b: _buffer_tiles(lines, b * 1000, bbox) for b in buffers}
    tree = shapely.STRtree(lines)
    out = []
    for k, (ts, g) in enumerate(zip(targets.sets, sets_m, strict=True)):
        n = len(ts.ids)
        area = shapely.area(g)
        small, unit = _small(g)
        cols = {}
        if "density" in measures:
            _, ip, metres = _lengths(lines, small, _boundaries(small))
            km = np.bincount(unit[ip], weights=metres, minlength=n) / 1000
            if ts.name == HEX:
                # The hexagons' union from H3's own cell outlines, then projected: a union of the
                # projected cells is the same shape and took 12 s at 86,000 hexagons.
                union = shapely.geometry.shape(h3.h3shape_to_geo(h3.cells_to_h3shape(list(ts.ids))))
                cover = _small(repaired(projected(np.array([union], dtype=object), 4326, targets.crs)))[0]
                ref = float(_lengths(lines, cover, _boundaries(cover))[2].sum()) / 1000
                where = "inside the hexagons"
            else:
                ref, where = in_km, "inside the study area"
            ok = abs(km.sum() - ref) <= CONSERVE_RTOL * max(ref, 1e-12)
            checks.append(_row(f"conservation_{ts.name}", f"{ts.label}: {km.sum():,.9g} km summed over the units; "
                               f"{ref:,.9g} km {where}", f"equal within {CONSERVE_RTOL:g} (relative)",
                               PASS if ok else FAIL))
            cols[names["density"][0]] = km
            cols[names["density"][1]] = km / (area / 1e6)
        if "distance" in measures:
            (ipt, _), d = tree.query_nearest(points[k], return_distance=True, all_matches=False)
            dist = np.full(n, np.nan)
            dist[ipt] = d / 1000
            cols[names["distance"][0]] = dist
        for b in buffers:
            _, ip, pieces = intersection_pieces(tiles[b], small)
            it = unit[ip]
            if weigh is None:
                share = np.bincount(it, weights=shapely.area(pieces), minlength=n) / area
            else:
                within, whole = weigh(k, pieces, it)
                with np.errstate(invalid="ignore", divide="ignore"):
                    share = np.where(whole > 0, within / whole, np.nan)
            cols[names[f"buffer:{b:g}"][0]] = share
        out.append((ts, cols))
    return finish(project, r, checks, out)


def _weigher(project: proj.Project, spec: str, targets: Targets, sets_m: list[np.ndarray], checks: list[dict]):
    """weigh(set index, pieces, their unit) -> (people in the pieces, people in the unit) per unit of
    the set, from the population `spec` names; adds its checks."""
    pr, col = _population(project, spec)
    if pr.kind == "raster":
        import rasterio
        path = rc.pinned(project, rc.source_path(project, pr), pr.sha256, f"dataset {pr.key} (population)")
        with rasterio.open(path) as src:
            if src.crs is None:
                checks.append(_row("population", f"the population raster {pr.file} has no CRS",
                                   "a raster without a CRS cannot be placed", FAIL))
                return None
            crs = src.crs
            sets_r = [projected(g, targets.crs, crs) for g in sets_m]
            win = raster._window(src, shapely.total_bounds(np.concatenate(sets_r)))
            if win is None:
                checks.append(_row("population", f"the population raster {pr.file} does not reach the study area",
                                   "it must cover it", FAIL))
                return None
            t = src.window_transform(win)
            x, valid = raster._read(src, int(pr.options.get("band", 1)), win)
        whole = raster.zonal_sets(sets_r, x, valid, t, negatives=(0,))
        fx = [term for term in raster._terms(x, valid) if term[0] == "fx"]   # once, not once per weigh()
        neg = float(whole[0]["neg"].sum())
        checks.append(_row("population", f"population from {pr.file} (dataset {pr.key}, SHA-256 {pr.sha256[:12]}...); "
                           f"{neg:,.6g} of the study area's cells below 0", "people are never negative",
                           FAIL if neg else PASS))

        def weigh(k, pieces, it):
            """Raster people in the pieces, summed per unit, and in each whole unit of set k."""
            n = len(sets_m[k])
            people = raster.zonal_sets([projected(pieces, targets.crs, crs)], x, valid, t, terms=fx)[0]["fx"]
            return np.bincount(it, weights=people, minlength=n), whole[k]["fx"]
        return weigh

    lp = rc.layer_path(project, pr.key)
    if not lp.is_file():
        raise IngestError(f"population {spec}: dataset {pr.key} has no layer ({project.relative(lp)}); import or "
                          f"replay it first")
    df = pd.read_parquet(lp, columns=["unit_id", col])
    have = pd.Series(pd.to_numeric(df[col], errors="coerce").to_numpy(float), index=df["unit_id"].astype(str))
    # The level the population is given at: the one whose units most have a value (the finest on a tie).
    levels = [k for k, ts in enumerate(targets.sets) if ts.name != HEX]
    share = {k: float(have.reindex(targets.sets[k].ids).notna().mean()) for k in levels}
    j = max(levels, key=lambda k: (share[k], targets.sets[k].name))
    level = targets.sets[j]
    people = have.reindex(level.ids).to_numpy(float)
    missing = [str(u) for u, v in zip(level.ids, people, strict=True) if math.isnan(v)]
    checks.append(_row("population", f"population from {spec} for the {level.label} units; {_n(len(missing), 'unit')} "
                       "without a value" + (f": {_listed(missing)}" if missing else ""),
                       "each unit's people spread evenly over its area; every unit needs a value",
                       FAIL if missing else PASS, "; ".join(missing)))
    density = people / shapely.area(sets_m[j])

    def weigh(k, pieces, it):
        """People in the pieces and in each unit of set k, from level j's density (people per m²)."""
        n = len(sets_m[k])
        ia, ij, a = intersection_areas(pieces, sets_m[j])
        ib, ij2, a2 = intersection_areas(sets_m[k], sets_m[j])
        return (np.bincount(it[ia], weights=density[ij] * a, minlength=n),
                np.bincount(ib, weights=density[ij2] * a2, minlength=n))
    return weigh
