"""Values on other polygons (their own boundaries and ids) moved onto every unit of every level and
every hexagon by area weights: areal interpolation (Phase 2; PLAN.md "Polygons on other
boundaries").

The polygons come from a GeoPackage, a GeoJSON or a zipped shapefile, with their values either in
the same file (its attribute table) or in a separate table (CSV, Excel, .dta) joined to them by
the id column, which both must hold. The user says for each value column how it moves:

    extensive (a total: people, tonnes)   unit value = sum over sources of v * area(s & unit) / area(s)
    intensive (a rate, a mean, a density) unit value = sum of v * area(s & unit) / sum of area(s & unit)

Areas are measured in the frame's equal-area projection. An extensive total is kept: what a source
polygon has outside the study area goes to no unit, and is reported. An intensive value is the
area-weighted mean over the part of the unit the sources cover. A unit no source touches, or one a
source without a value touches, has no value. Every interpolated column is modelled (modelled =
true, with the method in the codebook): it is estimated on the assumption that each value is spread
evenly over its polygon, not measured on the unit.

Checks (FAIL writes no layer): the polygons have a CRS; every id is present and unique; every
geometry is a polygon; value cells are numbers; no two source polygons overlap (an overlap would
count its area twice); every table row has a polygon. Reported: the share of the study area the
sources cover, the share of the sources' area outside it, polygons repaired, sources without a value.
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from anora import project as proj
from anora.frame.checks import FAIL, PASS, WARN, _listed, _n, _row, any_failed, overlapping_pairs
from anora.frame.projection import repaired
from anora.ingest import recipe as rc
from anora.ingest.layers import (
    Targets,
    counted_row,
    finish,
    intersection_areas,
    projected,
    read_targets,
)
from anora.ingest.table import (
    FormatError,
    IngestError,
    check_key,
    detect_kind,
    key_strings,
    numeric_column,
    read_table,
    register_source,
    safe_filename,
    sheet_names,
)

# Two polygons sharing an edge, densified and projected, can overlap by floating noise (about 1e-17
# of their area); a real overlap is many orders larger.
OVERLAP_NOISE = 1e-9


def read_polygons(path, name: str | None = None, layer: str | None = None) -> gpd.GeoDataFrame:
    """A GeoPackage, GeoJSON or zipped shapefile as read by GDAL (pyogrio). `layer`: a
    GeoPackage's layer, or a shapefile's name when the zip holds several."""
    name = name or Path(path).name
    try:
        return gpd.read_file(path, layer=layer or None)
    except Exception as e:     # noqa: BLE001 - GDAL's errors have no common class; the file is the user's
        raise FormatError(f"{name} could not be read as polygons{f' (layer {layer!r})' if layer else ''}: {e}") from None


def layers_of(path) -> list[str]:
    """The layer names GDAL lists in a polygon file; [] when it cannot read it (never raises)."""
    import pyogrio
    try:
        return [str(x[0]) for x in pyogrio.list_layers(path)]
    except Exception:          # noqa: BLE001 - see read_polygons
        return []


def overlaps(ids, g: np.ndarray, area: np.ndarray) -> list[str]:
    """"A and B share x km²" for every pair of polygons (projected, repaired) overlapping by more
    than noise, largest first."""
    ia, ib, a = overlapping_pairs(g)
    pairs = [(i, j, x) for i, j, x in zip(ia, ib, a, strict=True) if x > OVERLAP_NOISE * min(area[i], area[j])]
    return [f"{ids[i]} and {ids[j]} share {x / 1e6:,.6g} km²" for i, j, x in sorted(pairs, key=lambda p: -p[2])]


def polygon_checks(gdf: gpd.GeoDataFrame, idc: str, pfile: str, need: str) -> tuple[list[dict], list, np.ndarray]:
    """The crs, ids and geometry checks of a polygon file, with its ids (text) and geometry."""
    checks = []
    checks.append(_row("crs", f"CRS {gdf.crs.to_string()}" if gdf.crs is not None else f"{pfile} has no CRS",
                       "polygons without a CRS cannot be placed", PASS if gdf.crs is not None else FAIL))
    ids = key_strings(gdf[idc])
    blank = [i + 1 for i, x in enumerate(ids) if x is None]
    seen, dup = set(), []
    for x in ids:
        if x is not None and x in seen and x not in dup:
            dup.append(x)
        seen.add(x)
    checks.append(_row("ids", f"{_n(len(blank), 'polygon')} without an id" + (f": rows {_listed(list(map(str, blank)))}" if blank else "")
                       + f"; {_n(len(dup), 'id')} on two or more polygons" + (f": {_listed(dup)}" if dup else ""),
                       f"every polygon has its own id in {idc!r}", FAIL if blank or dup else PASS))
    geoms = np.asarray(gdf.geometry.values, dtype=object)
    kinds = shapely.get_type_id(geoms)   # 3 Polygon, 6 MultiPolygon
    notpoly = [str(ids[i]) for i in range(len(geoms)) if geoms[i] is None or kinds[i] not in (3, 6) or geoms[i].is_empty]
    invalid = ~shapely.is_valid(geoms) & np.isin(kinds, (3, 6))
    checks.append(_row("geometry", f"{_n(len(notpoly), 'feature')} not a polygon" + (f": {_listed(notpoly)}" if notpoly else "")
                       + f"; {_n(int(invalid.sum()), 'polygon')} invalid, repaired for measuring",
                       need, FAIL if notpoly else WARN if invalid.any() else PASS))
    return checks, ids, geoms


def _method(r: rc.Recipe, extensive: bool) -> str:
    """The codebook's `method` sentence for one interpolated column."""
    o = r.options
    src = o.get("polygons_file") or r.file
    head = f"areal interpolation from the polygons of {src} (id {o['id_column']!r}), in the frame's equal-area projection: "
    if extensive:
        return head + "each source's value split by the share of its area inside the unit (extensive)"
    return head + "area-weighted mean of the sources' values over the part of the unit they cover (intensive)"


def add_polygons(project: proj.Project, path, *, key: str, id_column: str, extensive=(), intensive=(),
                 polygons=None, layer: str | None = None, filename: str | None = None,
                 polygons_filename: str | None = None, sheet: str | None = None, encoding: str | None = None,
                 delimiter: str | None = None, decimal: str | None = None) -> rc.ImportResult:
    """Pin the file (and `polygons`, when the values are in a separate table) as dataset `key`,
    interpolate the `extensive` and `intensive` columns onto every unit and hexagon, and write the
    recipe, the checks and, when nothing FAILs, the layer. `encoding`, `delimiter`, `decimal`: the
    values table's reading, when it is a CSV (recipe.reading). Raises IngestError for a bad argument
    or an unreadable file; nothing is written then."""
    check_key(key)
    if key in rc.RESERVED_KEYS:
        raise IngestError(f"dataset key {key!r} is reserved; choose another with --name")
    extensive, intensive = [str(c) for c in extensive], [str(c) for c in intensive]
    if not extensive and not intensive:
        raise IngestError("name the value columns: each is extensive (a total, split by area) or intensive "
                          "(a rate or mean, averaged by area)")
    both = sorted(set(extensive) & set(intensive))
    if both:
        raise IngestError(f"{', '.join(map(repr, both))} cannot be both extensive and intensive")
    name = safe_filename(filename or Path(path).name)
    kind, fmt = detect_kind(name)
    pname = None
    if polygons is not None:
        pname = safe_filename(polygons_filename or Path(polygons).name)
        if detect_kind(pname)[0] != "polygons":
            raise IngestError(f"{pname} is not a polygon file (.gpkg, .geojson, or a .zip holding a shapefile)")
        if kind != "table":
            raise IngestError(f"with --polygons, {name} must be a table (CSV, Excel, .dta) holding the values")
    elif kind != "polygons":
        raise IngestError(f"{name}: give the polygons (--polygons FILE), or a polygon file holding the values")
    r = rc.Recipe(key=key, file=name, sha256="", format=fmt, rows=0, level=None, key_column="", by="",
                  kind="polygons", sheet=(sheet or sheet_names(path, name)[0]) if fmt == "xlsx" else "",
                  options={"id_column": id_column, "extensive": extensive, "intensive": intensive,
                           "layer": layer or "", "polygons_file": pname or "", "polygons_sha256": ""},
                  dialect=rc.reading(project, key, path, fmt, encoding, delimiter, decimal))
    gdf, table = _read(r, Path(path), Path(polygons) if polygons is not None else None)
    for what, df in (("polygons", gdf), ("table", table)):
        if df is None:
            continue
        have = [str(c) for c in df.columns if c != "geometry"]
        miss = [c for c in [id_column, *(extensive + intensive if what == "table" or table is None else [])]
                if c not in have]
        if miss:
            raise IngestError(f"the {what} ({pname if what == 'polygons' and pname else name}) have no column "
                              f"{', '.join(map(repr, miss))}; the columns are {', '.join(have)}")
    targets = read_targets(project)              # the frame exists, before anything is written
    r.sha256 = register_source(project, key, path, name).sha256
    if polygons is not None:
        r.options["polygons_sha256"] = register_source(project, key, polygons, pname, role="polygons").sha256
    r.rows = len(table if table is not None else gdf)
    old = {c["name"]: c for c in rc.read_recipe(project, key).columns} if rc.recipe_path(project, key).is_file() else {}
    r.columns = [rc.codebook_entry(c, {**old.get(c, {}), "modelled": True, "method": _method(r, c in extensive)})
                 for c in extensive + intensive]
    rc.write_recipe(project, r)
    return compute(project, r, gdf, table, targets)


def _read(r: rc.Recipe, path: Path, polygons: Path | None):
    """(polygons, value table or None): the table is None when the polygon file holds the values."""
    if polygons is None:
        return read_polygons(path, r.file, r.options.get("layer") or None), None
    return (read_polygons(polygons, r.options["polygons_file"], r.options.get("layer") or None),
            read_table(path, r.format, r.file, r.sheet or None, r.dialect))


def replay(project: proj.Project, r: rc.Recipe) -> rc.ImportResult:
    """Rebuild the dataset from its recipe and pinned files (IngestError when one is missing or changed)."""
    path = rc.pinned(project, rc.source_path(project, r), r.sha256, f"dataset {r.key}")
    poly = None
    if r.options.get("polygons_file"):
        poly = rc.pinned(project, rc.role_path(project, r, "polygons"), r.options["polygons_sha256"],
                         f"dataset {r.key} (polygons)")
    gdf, table = _read(r, path, poly)
    return compute(project, r, gdf, table, read_targets(project))


def compute(project: proj.Project, r: rc.Recipe, gdf: gpd.GeoDataFrame, table: pd.DataFrame | None,
            targets: Targets) -> rc.ImportResult:
    """Run the checks and, when none FAILs, interpolate every value column onto every target set
    (the module docstring's formulas); writes the checks and the layer through `finish`."""
    o = r.options
    idc, cols = o["id_column"], [*o["extensive"], *o["intensive"]]
    pfile = o.get("polygons_file") or r.file
    checks = [_row("rows_read", f"{_n(len(gdf), 'polygon')} read from {pfile}"
                   + (f", {_n(len(table), 'row')} from {r.file}" if table is not None else ""),
                   f"SHA-256 {r.sha256}" + (f"; polygons {o['polygons_sha256']}" if table is not None else ""), PASS)]
    more, ids, geoms = polygon_checks(gdf, idc, pfile, "areal interpolation needs polygons")
    checks += more
    # The values: from the polygons' own attributes, or the table joined by id.
    if table is None:
        source = gdf.drop(columns="geometry")
        row_of = np.arange(len(gdf))
    else:
        tids = key_strings(table[idc])
        where = {x: i for i, x in enumerate(tids) if x is not None}
        have = set(ids)                                    # built once: per row it made this quadratic
        nopoly = [x for x in tids if x is not None and x not in have]
        checks.append(_row("joined", f"{_n(len(nopoly), 'table row')} whose id has no polygon"
                           + (f": {_listed(nopoly)}" if nopoly else ""),
                           f"every row of {r.file} has a polygon in {pfile}", FAIL if nopoly else PASS))
        source = table
        row_of = np.array([where.get(x, -1) for x in ids])   # -1: a polygon with no table row
    vals, bad = {}, []
    for c in cols:
        v, cells = numeric_column(source[c], r.dialect.decimal)
        bad += [f"{c!r} row {i} {t!r}" for i, t in cells]
        v = v.to_numpy()
        vals[c] = np.where(row_of >= 0, v[np.maximum(row_of, 0)] if len(v) else np.nan, np.nan)
    nval = int(np.isnan(np.column_stack([vals[c] for c in cols])).any(axis=1).sum())
    checks.append(_row("values", f"{_n(len(bad), 'cell')} not a number" + (f": {_listed(bad)}" if bad else "")
                       + f"; {_n(nval, 'polygon')} without a value in some column",
                       "empty, NA and . are missing; a unit a source without a value touches has no value",
                       FAIL if bad else WARN if nval else PASS, "; ".join(bad)))
    if any_failed(checks):
        return finish(project, r, checks, [])

    g = repaired(projected(geoms, gdf.crs, targets.crs))
    src_area = shapely.area(g)
    over = overlaps(ids, g, src_area)
    checks.append(_row("overlaps", f"{_n(len(over), 'pair')} of source polygons overlapping" + (f": {_listed(over)}" if over else ""),
                       f"an overlap would count its area twice (above {OVERLAP_NOISE:g} of the smaller polygon: noise)", FAIL if over else PASS, "; ".join(over)))
    if over:
        return finish(project, r, checks, [])
    sets_m = targets.in_crs(targets.crs)
    _, _, inside = intersection_areas(sets_m[0], g)          # level-0 units do not overlap: no union needed
    covered = float(inside.sum()) / float(shapely.area(sets_m[0]).sum())
    outside = 1 - float(inside.sum()) / float(src_area.sum()) if src_area.sum() else 0.0
    checks.append(_row("coverage", f"the source polygons cover {covered:.4%} of the study area; {outside:.4%} of their "
                       "area lies outside it (that share of an extensive total goes to no unit)",
                       "full coverage, nothing outside", PASS if covered >= 1 - 1e-9 and outside <= 1e-9 else WARN))
    out = []
    for ts, tg in zip(targets.sets, sets_m, strict=True):
        n = len(ts.ids)
        si, ti, a = intersection_areas(g, tg)
        checks.append(counted_row("received", ts, float(a.sum()) / 1e6, float(inside.sum()) / 1e6,
                                  "km² of the sources' area inside the study area"))
        touched = np.bincount(ti, weights=a, minlength=n)   # m² of each target the sources cover
        res = {}
        for c in cols:
            v = vals[c][si]
            spoiled = np.bincount(ti[np.isnan(v)], minlength=n) > 0
            v = np.nan_to_num(v)
            if c in o["extensive"]:
                x = np.bincount(ti, weights=v * a / src_area[si], minlength=n)
            else:
                with np.errstate(invalid="ignore", divide="ignore"):
                    x = np.bincount(ti, weights=v * a, minlength=n) / touched
            res[c] = np.where((touched > 0) & ~spoiled, x, np.nan)
        out.append((ts, res))
    return finish(project, r, checks, out)
