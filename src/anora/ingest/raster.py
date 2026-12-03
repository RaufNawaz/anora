"""Rasters (GeoTIFF): zonal statistics for every unit of every level and every hexagon (Phase 2,
slice 5).

The statistic is the mean or the sum of one band over the unit, each cell weighted by the share of
its area inside the unit (partial-pixel weighting, as exactextract does):

    sum  = sum over cells of f * x          mean = sum of f * x / sum of f
    with a weights raster w (population):   mean = sum of f * w * x / sum of f * w

f is computed exactly, in the raster's own CRS: the units are reprojected to the raster, never the
raster to the units, and the raster is never resampled. f is the share of the cell's square inside
the unit's polygon, found by integrating along the polygon's boundary (Green's theorem; see
`coverage`), which gives the same numbers as intersecting every cell with the polygon (shapely; the
tests compare the two to 1e-9) at a small fraction of the cost: India's frame (6 + 41 + 676 + 2,347
units and 12,285 hexagons) on a 118 MB float32 raster took 12.7 s end to end, against more than
two minutes for the hexagons alone intersected cell by cell. f is the share of the cell's area in the
raster's coordinates (degrees for a longitude/latitude raster: within one cell the difference from
the share of its true area is negligible).

Cells that are nodata (the raster's nodata value, or NaN) are left out of the sums and the means;
a unit with no cell holding data has no value. A weights raster must be on exactly the same grid
(CRS, transform, size): it is never resampled either.

Checks (FAIL writes no layer): the raster has a CRS; it covers the study area (the uncovered share
of the study area's area is reported; FAIL above UNCOVERED_FAIL_SHARE); negative values in the
cells touching the study area FAIL unless the codebook says negatives are valid
(`negatives_valid`); negative weights FAIL. Reported: nodata cells touching the study area, and
units without data.

The codebook records the raster's resolution and the method ("zonal mean of a 15-arc-second
raster ...") with modelled = false: the values are measured by the raster, summarised per unit.
"""
from __future__ import annotations

import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely

from anora import project as proj
from anora.frame.checks import FAIL, PASS, WARN, _n, _row, any_failed
from anora.frame.projection import repaired
from anora.ingest import recipe as rc
from anora.ingest.layers import Targets, finish, projected, read_targets
from anora.ingest.table import (
    FormatError,
    IngestError,
    check_key,
    detect_kind,
    register_source,
    safe_filename,
)

STATS = ("mean", "sum")
# Floating noise when a raster's edge is the study area's own edge, reprojected; anything above is
# a part of the study area the raster does not cover.
UNCOVERED_FAIL_SHARE = 1e-9
# Cells read at once (2**26 float64 cells: 512 MB, twice that with weights); a larger window is read in bands of
# rows, each band's sums added (every statistic here is a sum over cells, so the bands add up exactly).
MAX_CELLS = 2**26


def value_column(key: str, stat: str) -> str:
    """The layer's column for dataset `key`: "<key>_<stat>", with "-" made "_"."""
    return f"{key.replace('-', '_')}_{stat}"


def _open(path: Path, name: str):
    """rasterio.open, with a read failure turned into a FormatError naming the file."""
    import rasterio
    try:
        return rasterio.open(path)
    except rasterio.errors.RasterioIOError as e:
        raise FormatError(f"{name} could not be read as a GeoTIFF: {e}") from None


def describe_raster(path, name: str | None = None) -> dict:
    """What a preview shows: size, bands, type, CRS, cell size, bounds, nodata."""
    name = name or Path(path).name
    with _open(Path(path), name) as src:
        t = src.transform
        return {"width": src.width, "height": src.height, "bands": src.count, "dtype": src.dtypes[0],
                "crs": src.crs.to_string() if src.crs else None, "cell": [abs(t.a), abs(t.e)],
                "bounds": list(src.bounds), "nodata": src.nodata, "resolution": _resolution(src)}


def _resolution(src) -> str:
    """The cell size as the codebook words it: "15-arc-second" for degrees, "100 m" otherwise."""
    a, e = abs(src.transform.a), abs(src.transform.e)
    if src.crs is not None and src.crs.is_geographic:
        sa, se = a * 3600, e * 3600
        return f"{sa:.4g}-arc-second" if math.isclose(sa, se, rel_tol=1e-6) else f"{sa:.4g} by {se:.4g} arc-second"
    unit = (src.crs.linear_units if src.crs is not None else "") or "unit"
    unit = "m" if unit in ("metre", "meter") else unit
    return f"{a:.6g} {unit}" if math.isclose(a, e, rel_tol=1e-6) else f"{a:.6g} by {e:.6g} {unit}"


def _same_grid(a, b) -> str | None:
    """Why raster b is not on raster a's grid (CRS, transform, size), or None when it is."""
    if a.crs != b.crs:
        return f"CRS {b.crs} is not {a.crs}"
    if a.transform != b.transform or (a.width, a.height) != (b.width, b.height):
        return (f"its grid ({b.width} x {b.height} cells, transform {tuple(b.transform)[:6]}) is not the raster's "
                f"({a.width} x {a.height}, {tuple(a.transform)[:6]})")
    return None


def add_raster(project: proj.Project, path, *, key: str, stat: str = "mean", band: int = 1, weights=None,
               negatives_valid: bool = False, filename: str | None = None,
               weights_filename: str | None = None) -> rc.ImportResult:
    """Pin the raster as dataset `key` (and `weights`, a raster on the same grid, as its second
    file), compute `stat` of `band` for every unit and hexagon, and write the recipe, the checks
    and, when nothing FAILs, the layer. Raises IngestError for a bad argument or an unreadable
    file; nothing is written then."""
    check_key(key)
    if key in rc.RESERVED_KEYS:
        raise IngestError(f"dataset key {key!r} is reserved; choose another with --name")
    if stat not in STATS:
        raise IngestError(f"the raster statistic must be one of {', '.join(STATS)}, not {stat!r}")
    if weights is not None and stat != "mean":
        raise IngestError("a weights raster weights a mean; with --raster-stat sum there is nothing to weight")
    name = safe_filename(filename or Path(path).name)
    if detect_kind(name)[0] != "raster":
        raise IngestError(f"{name} is not a GeoTIFF (.tif, .tiff)")
    with _open(Path(path), name) as src:
        if not 1 <= int(band) <= src.count:
            raise IngestError(f"{name} has {_n(src.count, 'band')}; there is no band {band}")
        res = _resolution(src)
        crs = src.crs.to_string() if src.crs else "no CRS"
        if not src.transform.is_rectilinear:
            raise IngestError(f"{name} is rotated or sheared (its transform is {tuple(src.transform)[:6]}); "
                              f"only north-up rasters are read")
        wname = None
        if weights is not None:
            wname = safe_filename(weights_filename or Path(weights).name)
            with _open(Path(weights), wname) as w:
                why = _same_grid(src, w)
            if why:
                raise IngestError(f"the weights raster {wname}: {why}; it must be on the raster's grid (Anora "
                                  f"never resamples a raster)")
    targets = read_targets(project)            # the frame exists, before anything is written
    src_row = register_source(project, key, path, name)
    options = {"band": int(band), "stat": stat, "negatives_valid": bool(negatives_valid),
               "weights_file": "", "weights_sha256": ""}
    if weights is not None:
        w_row = register_source(project, key, weights, wname, role="weights")
        options.update(weights_file=wname, weights_sha256=w_row.sha256)
    r = rc.Recipe(key=key, file=name, sha256=src_row.sha256, format="geotiff", rows=0, level=None, key_column="",
                  by="", kind="raster", options=options)
    method = (f"zonal {stat} of a {res} raster ({crs}), band {band}, each cell weighted by the share of its area "
              f"inside the unit (exact cell-polygon intersection)"
              + (f", and by the cell's value in {wname} (on the same grid)" if wname else ""))
    old = {c["name"]: c for c in rc.read_recipe(project, key).columns} if rc.recipe_path(project, key).is_file() else {}
    col = value_column(key, stat)
    r.columns = [rc.codebook_entry(col, {**old.get(col, {}), "modelled": False, "method": method})]
    rc.write_recipe(project, r)
    return compute(project, r, targets)


def replay(project: proj.Project, r: rc.Recipe) -> rc.ImportResult:
    """Rebuild the dataset after checking its pinned files still match the recipe's SHA-256."""
    rc.pinned(project, rc.source_path(project, r), r.sha256, f"dataset {r.key}")
    if r.options.get("weights_file"):
        rc.pinned(project, rc.role_path(project, r, "weights"), r.options["weights_sha256"], f"dataset {r.key} (weights)")
    return compute(project, r, read_targets(project))


# --------------------------------------------------------------------------- partial-pixel weighting

def _polygon_parts(geoms: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(single polygons, the index of the geometry each came from): multipolygons and the
    collections make_valid can return are taken apart; lines and points carry no area."""
    parts, idx = shapely.get_parts(geoms, return_index=True)
    parts2, idx2 = shapely.get_parts(parts, return_index=True)     # a collection can hold a multipolygon
    keep = shapely.get_type_id(parts2) == 3
    return parts2[keep], idx[idx2[keep]]


def _split(lo_a, hi_a, a0, a1, b0, b1):
    """Cut each segment (a0, b0) -> (a1, b1) where coordinate a crosses an integer: one piece per
    unit interval [k, k + 1] of a it passes (k from floor(min a), at least one piece). Returns
    (segment index, k, a and b at the piece's start and end, in the segment's direction)."""
    k0 = np.floor(lo_a).astype(np.int64)
    n = np.maximum(np.ceil(hi_a).astype(np.int64) - k0, 1)
    # Vectorised ragged expansion: segment i repeated n[i] times, k running k0[i], k0[i] + 1, ...
    seg = np.repeat(np.arange(len(a0)), n)
    k = k0[seg] + (np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n))
    a0s, a1s, b0s, b1s = a0[seg], a1[seg], b0[seg], b1[seg]
    up = a1s >= a0s
    s = np.where(up, np.maximum(a0s, k), np.minimum(a0s, k + 1))
    e = np.where(up, np.minimum(a1s, k + 1), np.maximum(a1s, k))
    da = a1s - a0s
    with np.errstate(invalid="ignore", divide="ignore"):
        bs = np.where(da != 0, b0s + (b1s - b0s) * (s - a0s) / da, b0s)
        be = np.where(da != 0, b0s + (b1s - b0s) * (e - a0s) / da, b1s)
    return seg, k, s, e, bs, be


def coverage(geoms_px: np.ndarray):
    """The exact share of every cell each polygon covers, polygons given in pixel coordinates
    (cell (row r, column c) is the unit square [c, c + 1] x [r, r + 1]).

    By Green's theorem, a polygon's area inside the strip of row r and column c is the sum over its
    boundary of the integral of clamp(u - c, 0, 1) dv, u the column and v the row coordinate. So
    the boundary is cut at every row and column line; each piece inside cell (r, k) adds
    (mean u - k) * dv to that cell and dv to every cell left of it in the row. Summed right to left,
    this gives each cell the boundary crosses its share, and between two such cells a run of cells
    wholly inside (share 1) or outside (0): the arithmetic exactextract does, in numpy.

    Returns (cells: polygon, row, column, share) for the cells a boundary crosses, and (runs:
    polygon, row, first column, end column, share) for the cells between them."""
    polys, owner = _polygon_parts(np.asarray(geoms_px, dtype=object))
    polys = shapely.orient_polygons(polys)                       # exterior anticlockwise, holes clockwise
    rings, ring_poly = shapely.get_rings(polys, return_index=True)
    xy, ring_of = shapely.get_coordinates(rings, return_index=True)
    same = ring_of[1:] == ring_of[:-1]                           # consecutive vertices of one ring: an edge
    u0, v0, u1, v1 = xy[:-1, 0][same], xy[:-1, 1][same], xy[1:, 0][same], xy[1:, 1][same]
    edge_poly = owner[ring_poly[ring_of[:-1][same]]]
    flat = v0 != v1                                              # a horizontal edge adds nothing
    u0, v0, u1, v1, edge_poly = u0[flat], v0[flat], u1[flat], v1[flat], edge_poly[flat]
    seg, row, vs, ve, us, ue = _split(np.minimum(v0, v1), np.maximum(v0, v1), v0, v1, u0, u1)
    keep = vs != ve
    seg, row, vs, ve, us, ue = seg[keep], row[keep], vs[keep], ve[keep], us[keep], ue[keep]
    sub, col, us2, ue2, vs2, ve2 = _split(np.minimum(us, ue), np.maximum(us, ue), us, ue, vs, ve)
    poly, row = edge_poly[seg][sub], row[sub]
    dv = ve2 - vs2
    part = ((us2 + ue2) / 2 - col) * dv
    order = np.lexsort((col, row, poly))
    poly, row, col, dv, part = poly[order], row[order], col[order], dv[order], part[order]
    new = np.r_[True, (poly[1:] != poly[:-1]) | (row[1:] != row[:-1]) | (col[1:] != col[:-1])]
    g = np.cumsum(new) - 1
    starts = np.flatnonzero(new)
    poly, row, col = poly[starts], row[starts], col[starts]
    dv = np.bincount(g, weights=dv)
    part = np.bincount(g, weights=part)
    # dv summed over the cells right of each cell, within its polygon and row
    line_new = np.r_[True, (poly[1:] != poly[:-1]) | (row[1:] != row[:-1])]
    line = np.cumsum(line_new) - 1
    rev = np.cumsum(dv[::-1])[::-1]                              # dv from here to the very end
    line_end = np.r_[np.flatnonzero(line_new)[1:], len(dv)]      # first index after each line
    after_line = np.r_[rev, 0.0][line_end[line]]
    right = rev - after_line - dv                                # strictly right of the cell, same line
    share = part + right
    nxt = np.r_[col[1:], 0]
    same_line = np.r_[line[1:] == line[:-1], False]
    gap = same_line & (nxt > col + 1) & (right != 0)
    runs = (poly[gap], row[gap], col[gap] + 1, nxt[gap], right[gap])
    return (poly, row, col, share), runs


def _to_pixels(geoms: np.ndarray, t) -> np.ndarray:
    """Geometry moved from the grid's CRS into pixel coordinates (column, row) by the inverse affine `t`."""
    inv = ~t
    return shapely.transform(np.asarray(geoms, dtype=object),
                             lambda xy: np.column_stack([inv.a * xy[:, 0] + inv.b * xy[:, 1] + inv.c,
                                                         inv.d * xy[:, 0] + inv.e * xy[:, 1] + inv.f]))


def zonal(geoms: np.ndarray, values: np.ndarray, valid: np.ndarray, t, weights: np.ndarray | None = None,
          negatives: bool = False) -> dict[str, np.ndarray]:
    """Per polygon (geoms, in the grid's CRS; t the grid's transform): fx = sum of f*x and f = sum
    of f over the cells with data, and with weights fwx and fw; `touched` = sum of f over every cell
    of the grid (with data or not); with `negatives`, neg (and wneg) = sum of f over the cells below
    0. Polygons may overlap; parts outside the grid count nothing."""
    return zonal_sets([geoms], values, valid, t, weights, negatives=(0,) if negatives else ())[0]


def _cells(geoms: np.ndarray, t, shape: tuple[int, int]):
    """coverage() of the polygons moved into the grid's pixels and clipped to it (`shape`: rows,
    columns), cells outside it dropped; None when no polygon has any area inside it."""
    h, w_ = shape
    px = _to_pixels(geoms, t)
    frame = shapely.box(0, 0, w_, h)
    shapely.prepare(frame)
    outside = ~shapely.contains_properly(frame, px)
    px[outside] = shapely.intersection(px[outside], frame)
    if not (shapely.area(px) > 0).any():                       # a band only their bounding boxes reach
        return None
    (cp, cr, cc, cs), runs = coverage(px)
    inside = (cr >= 0) & (cr < h) & (cc >= 0) & (cc < w_)
    return (cp[inside], cr[inside], cc[inside], cs[inside]), runs


def _terms(values: np.ndarray, valid: np.ndarray, weights: np.ndarray | None = None, negatives: bool = False):
    """(name, cells, their row prefix sums) for each sum zonal() makes, one prefix at a time (each is
    as large as the grid)."""
    x = np.where(valid, values, 0.0)
    terms = {"f": valid.astype(float), "fx": x}
    if weights is not None:
        wv = np.where(valid, weights, 0.0)
        terms.update(fw=wv, fwx=wv * x)
    if negatives:
        terms["neg"] = (valid & (values < 0)).astype(float)
        if weights is not None:
            terms["wneg"] = (valid & (weights < 0)).astype(float)
    for name, a in terms.items():
        # Row prefix sums: a run of whole cells [c0, c1) adds prefix[c1] - prefix[c0] in O(1).
        prefix = np.zeros((a.shape[0], a.shape[1] + 1))
        np.cumsum(a, axis=1, out=prefix[:, 1:])
        yield name, a, prefix


def zonal_sets(sets: list[np.ndarray], values: np.ndarray, valid: np.ndarray, t, weights: np.ndarray | None = None,
               negatives=(), terms=None) -> list[dict[str, np.ndarray]]:
    """zonal() of each array of polygons in `sets` (neg and wneg for those whose index is in
    `negatives`), each term's cells and prefix sums made once for all of them, not once per set.
    `terms`: [(name, cells, prefix sums)] from _terms, kept by a caller that sums them again; only
    those are summed."""
    outs = [{k: np.zeros(len(g)) for k in ("fx", "f", "touched", "neg", "wneg", "fwx", "fw")} for g in sets]
    if values.size == 0:
        return outs
    covs = [_cells(g, t, values.shape) if len(g) else None for g in sets]
    if all(c is None for c in covs):
        return outs
    for out, cov in zip(outs, covs, strict=True):
        if cov is not None:
            (cp, _, _, cs), (rp, _, c0, c1, rs) = cov
            n = len(out["f"])
            out["touched"] += np.bincount(cp, weights=cs, minlength=n) + np.bincount(rp, weights=rs * (c1 - c0), minlength=n)
    for name, a, prefix in _terms(values, valid, weights, bool(negatives)) if terms is None else terms:
        for k, (out, cov) in enumerate(zip(outs, covs, strict=True)):
            if cov is None or (name in ("neg", "wneg") and k not in negatives):
                continue
            (cp, cr, cc, cs), (rp, rr, c0, c1, rs) = cov
            n = len(out[name])
            out[name] += np.bincount(cp, weights=cs * a[cr, cc], minlength=n)
            out[name] += np.bincount(rp, weights=rs * (prefix[rr, c1] - prefix[rr, c0]), minlength=n)
    return outs


# --------------------------------------------------------------------------- the import

def _window(src, bounds):
    """The window of `src` covering `bounds` with one cell to spare, or None when they do not meet."""
    from rasterio.windows import Window
    inv = ~src.transform
    (ca, ra), (cb, rb) = inv @ (bounds[0], bounds[3]), inv @ (bounds[2], bounds[1])
    c0, c1 = max(0, math.floor(min(ca, cb)) - 1), min(src.width, math.ceil(max(ca, cb)) + 1)
    r0, r1 = max(0, math.floor(min(ra, rb)) - 1), min(src.height, math.ceil(max(ra, rb)) + 1)
    return Window(c0, r0, c1 - c0, r1 - r0) if c0 < c1 and r0 < r1 else None


def _read(src, band: int, win):
    """(the band's cells in the window as float64, True where a cell holds data: not NaN, not nodata)."""
    a = src.read(band, window=win).astype(np.float64)
    valid = ~np.isnan(a)
    if src.nodata is not None and not (isinstance(src.nodata, float) and math.isnan(src.nodata)):
        valid &= a != src.nodata
    return a, valid


def _zonal_bands(src, wsrc, band: int, win, sets: list[np.ndarray]) -> list[dict[str, np.ndarray]]:
    """zonal() of every target set over the window, read MAX_CELLS at a time in bands of rows; a polygon is
    computed only in the bands its bounds reach. One band (the usual case) is exactly one zonal_sets() call."""
    from rasterio.windows import Window
    from rasterio.windows import bounds as win_bounds
    stats = [{k: np.zeros(len(g)) for k in ("fx", "f", "touched", "neg", "wneg", "fwx", "fw")} for g in sets]
    boxes = [shapely.bounds(g) if len(g) else np.zeros((0, 4)) for g in sets]
    rows = max(1, MAX_CELLS // max(1, int(win.width)))
    for r0 in range(0, int(win.height), rows):
        sub = Window(win.col_off, win.row_off + r0, win.width, min(rows, int(win.height) - r0))
        x, valid = _read(src, band, sub)
        weights = None
        if wsrc is not None:
            weights, wvalid = _read(wsrc, 1, sub)
            valid &= wvalid
        xa, ya, xb, yb = win_bounds(sub, src.transform)
        left, right, bottom, top = min(xa, xb), max(xa, xb), min(ya, yb), max(ya, yb)
        reach = {}
        for k, bx in enumerate(boxes):
            idx = np.flatnonzero((bx[:, 0] <= right) & (bx[:, 2] >= left) & (bx[:, 1] <= top) & (bx[:, 3] >= bottom))
            if len(idx):
                reach[k] = idx
        zs = zonal_sets([sets[k][idx] for k, idx in reach.items()], x, valid, src.window_transform(sub), weights,
                        negatives=[i for i, k in enumerate(reach) if k == 0])
        for (k, idx), z in zip(reach.items(), zs, strict=True):
            for key, a in z.items():
                stats[k][key][idx] += a
    return stats


def compute(project: proj.Project, r: rc.Recipe, targets: Targets) -> rc.ImportResult:
    """Run the checks and, when none FAILs, the zonal statistic of every target set; writes the
    checks and the layer through `finish`."""
    import rasterio
    o = r.options
    band = int(o["band"])
    path = rc.source_path(project, r)
    with rasterio.open(path) as src:
        checks = [_row("raster_read", f"{r.file}: {src.width:,} x {src.height:,} cells, band {band} of {src.count}, "
                       f"{src.dtypes[band - 1]}, cell {_resolution(src)}", f"SHA-256 {r.sha256}", PASS)]
        checks.append(_row("crs", f"CRS {src.crs.to_string()}" if src.crs else "the raster has no CRS",
                           "a raster without a CRS cannot be placed", PASS if src.crs else FAIL))
        if src.crs is None:
            return finish(project, r, checks, [])
        sets = targets.in_crs(src.crs)
        # The uncovered share, in the frame's equal-area projection.
        b = src.bounds
        extent = shapely.segmentize(shapely.box(b.left, b.bottom, b.right, b.top),
                                    max(b.right - b.left, b.top - b.bottom) / 256)
        extent_m = gpd.GeoSeries([extent], crs=src.crs).to_crs(targets.crs).iloc[0]
        level0_m = repaired(projected(targets.sets[0].geoms, 4326, targets.crs))
        uncovered = shapely.area(shapely.difference(level0_m, extent_m)).sum() / shapely.area(level0_m).sum()
        checks.append(_row("extent", f"{uncovered:.4%} of the study area's area lies outside the raster's extent",
                           f"FAIL above {UNCOVERED_FAIL_SHARE:g} of the study area (the raster must cover it)",
                           FAIL if uncovered > UNCOVERED_FAIL_SHARE else PASS))
        # hexagons along the edge reach beyond the study area: the window holds every target
        win = _window(src, shapely.total_bounds(np.concatenate(sets)))
        if win is None or any_failed(checks):
            return finish(project, r, checks, [])
        t = src.window_transform(win)
        nodata = "not stated, so only NaN cells" if src.nodata is None else repr(src.nodata)
        wsrc = None
        if o.get("weights_file"):
            wsrc = rasterio.open(rc.role_path(project, r, "weights"))
            why = _same_grid(src, wsrc)
            if why:
                wsrc.close()
                checks.append(_row("weights_grid", f"the weights raster {o['weights_file']}: {why}",
                                   "the same grid (never resampled)", FAIL))
                return finish(project, r, checks, [])
        try:
            stats = _zonal_bands(src, wsrc, band, win, sets)
        finally:
            if wsrc is not None:
                wsrc.close()
        weighted = wsrc is not None
    # Cells touching the study area: those any level-0 unit covers in part.
    zero = stats[0]
    n_cells = float(zero["touched"].sum())
    n_data = float(zero["f"].sum())
    nodata_share = 1 - n_data / n_cells if n_cells else 1.0
    checks.append(_row("nodata", f"{nodata_share:.4%} of the study area's cells (by area share) are nodata"
                       + f" (nodata value {nodata}); left out of every sum and mean",
                       "nodata cells carry no value", WARN if nodata_share > 0 else PASS))
    neg = float(zero["neg"].sum())
    allowed = bool(o.get("negatives_valid"))
    checks.append(_row("negatives", f"{neg:,.6g} of the study area's cells (a cell counted by its share inside) "
                       "below 0",
                       "negative values are valid (the codebook says so)" if allowed
                       else "FAIL on any: give --negatives-valid when they are valid values",
                       FAIL if neg and not allowed else WARN if neg else PASS))
    if weighted:
        wneg = float(zero["wneg"].sum())
        checks.append(_row("weights", f"{wneg:,.6g} of the study area's cells below 0 in {o['weights_file']}",
                           "weights are populations or areas: never negative", FAIL if wneg else PASS))
    out = []
    col = r.column_names[0]
    cell_area = abs(t.a * t.e)
    for ts, g, s in zip(targets.sets, sets, stats, strict=True):
        # a hexagon along the edge can reach past the raster even when the study area does not
        partial = int((s["touched"] < shapely.area(g) / cell_area * (1 - 1e-9)).sum())
        num, den = (s["fwx"], s["fw"]) if weighted else (s["fx"], s["f"])
        with np.errstate(invalid="ignore", divide="ignore"):
            v = num / den if o["stat"] == "mean" else np.where(s["f"] > 0, s["fx"], np.nan)
        v = np.where(den > 0, v, np.nan)
        empty = int(np.isnan(v).sum())
        checks.append(_row(f"no_data_{ts.name}", f"{ts.label}: {_n(empty, 'unit')} of {len(ts.ids):,} without a cell "
                           "holding data" + f"; {_n(partial, 'unit')} partly outside the raster's extent",
                           "a unit without data has no value; one partly outside has the value of the part inside",
                           WARN if empty or partial else PASS))
        out.append((ts, {col: v}))
    return finish(project, r, checks, out)
