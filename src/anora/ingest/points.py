"""Points from latitude and longitude (a CSV, Excel or .dta table), counted into every unit of every
level and every hexagon (Phase 2, slice 4).

Counting. A point is counted in the unit of each level that holds it (a spatial join with
units.parquet in the frame's equal-area projection; a point on an edge two units share goes to
the first of them in the frame's order, so it is counted once) and in its hexagon
(h3.latlng_to_cell at the frame's resolution, counted when that cell is one of the frame's).
Every unit and hexagon gets a count, 0 when no point falls in it. The count is the column
n_<key>, a count (count = true, so it can be a Poisson outcome). Optionally one value column is
summed or averaged per unit (<column>_sum, <column>_mean); points without a value are left out
of it, and say so in the checks.

DHS displacement (`displacement="dhs"`). The Demographic and Health Surveys publish each cluster's
position moved in a random direction by a random distance: up to 2 km for urban clusters, up to
5 km for rural ones, and up to 10 km for 1% of rural clusters (every 100th), so the true position
is somewhere within that distance of the published one. Source: Burgert, C. R., Colston, J., Roy,
T. and Zachary, B. (2013), "Geographic displacement procedure and georeferenced data release
policy for the Demographic and Health Surveys", DHS Spatial Analysis Reports No. 7, ICF
International, https://dhsprogram.com/pubs/pdf/SAR7/SAR7.pdf (the PDF refused automated reading
on 2 December 2026; the distances were confirmed from DHS's user forum and secondary sources
citing it). Each point is spread over a disc of that radius around its published position, cut to
the study area (the true position is inside it), and each unit or hexagon receives the share of
the disc's area inside it. A rural point's disc is 5 km with weight 0.99 and 10 km with weight
0.01, since which rural points went further is not published. The shares of one point sum to 1
where the units cover the study area. The counts are then expected counts, not whole numbers,
and are recorded as modelled (modelled = true, with the method). DHS also keeps a displaced point
inside its survey region; the frame's levels need not be those regions, so only the study area is
used. The urban/rural column must hold U, R, urban or rural (DHS's URBAN_RURA holds U or R).

Coordinates are personal data in many surveys. They stay in the pinned file under build/sources
(never tracked, never sent anywhere); the layer holds counts only, and the recipe records
contains_coordinates = true so an export can leave the file out.

Checks (FAIL writes no layer): coordinates that are not numbers or are missing, latitudes outside
-90..90 and longitudes outside -180..180 (by row); points outside the study area, by row (FAIL
when more than `max_outside`, default 0); an urban/rural cell that is neither; value cells that
are not numbers. Warnings: exact duplicate rows; points (or disc area) that no unit of a level, or
no hexagon, receives.
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import shapely

from anora import project as proj
from anora.frame.checks import FAIL, PASS, WARN, _listed, _n, _row, _rows, any_failed
from anora.ingest import recipe as rc
from anora.ingest.layers import HEX, Targets, counted_row, finish, intersection_areas, read_targets
from anora.ingest.table import (
    IngestError,
    check_key,
    detect_format,
    numeric_column,
    read_table,
    register_source,
    safe_filename,
    sheet_names,
)

DISPLACEMENTS = ("none", "dhs")
STATS = ("sum", "mean")
URBAN_RURAL = {"u": "urban", "urban": "urban", "r": "rural", "rural": "rural"}
# (radius in km, weight) per kind of cluster: see the module's docstring.
DHS_DISCS = {"urban": ((2.0, 1.0),), "rural": ((5.0, 0.99), (10.0, 0.01))}
QUAD_SEGS = 32          # segments per quarter circle of a disc (its area is 0.9984 of the circle's)


def count_column(key: str) -> str:
    """The layer's count column for dataset `key`: "n_<key>", with "-" made "_"."""
    return "n_" + key.replace("-", "_")


def _method(r: rc.Recipe, res: int) -> str:
    """The codebook's `method` sentence for the count (and the value column, which reuses it)."""
    o = r.options
    where = f"the points of {r.file} (latitude {o['lat_column']!r}, longitude {o['lon_column']!r})"
    if o["displacement"] == "dhs":
        return (f"expected count of {where}: each point spread over a disc around its published (DHS-displaced) "
                f"position by area share, 2 km for urban, 5 km for rural (weight 0.99) and 10 km (weight 0.01), "
                f"cut to the study area; urban/rural from {o['urban_column']!r}; DHS displacement as in Burgert et "
                f"al. (2013), DHS Spatial Analysis Reports 7")
    return (f"count of {where} in the unit (a point on a shared edge goes to the first unit in the frame's "
            f"order); hexagons: the H3 cell (resolution {res}) holding the point")


def add_points(project: proj.Project, path, *, key: str, lat: str, lon: str, filename: str | None = None,
               sheet: str | None = None, urban_column: str = "", displacement: str = "none",
               max_outside: int = 0, value_column: str = "", value_stat: str = "sum", encoding: str | None = None,
               delimiter: str | None = None, decimal: str | None = None) -> rc.ImportResult:
    """Read the points in `path`, pin the file as dataset `key`, count them into every unit and
    hexagon and write the recipe, the checks and, when nothing FAILs, the layer. `encoding`,
    `delimiter`, `decimal`: a CSV's reading (recipe.reading). Raises IngestError for a bad argument
    or an unreadable file; nothing is written then."""
    check_key(key)
    if key in rc.RESERVED_KEYS:
        raise IngestError(f"dataset key {key!r} is reserved; choose another with --name")
    if displacement not in DISPLACEMENTS:
        raise IngestError(f"displacement must be one of {', '.join(DISPLACEMENTS)}, not {displacement!r}")
    if displacement == "dhs" and not urban_column:
        raise IngestError("DHS displacement needs the urban/rural column (--urban-col)")
    if value_stat not in STATS:
        raise IngestError(f"the value statistic must be one of {', '.join(STATS)}, not {value_stat!r}")
    if int(max_outside) < 0:
        raise IngestError(f"max_outside must be 0 or more, not {max_outside}")
    name = safe_filename(filename or Path(path).name)
    fmt = detect_format(name)
    dialect = rc.reading(project, key, path, fmt, encoding, delimiter, decimal)
    df = read_table(path, fmt, name, sheet, dialect)
    have = [str(c) for c in df.columns]
    for what, col in (("latitude", lat), ("longitude", lon), ("urban/rural", urban_column), ("value", value_column)):
        if col and col not in have:
            raise IngestError(f"{name} has no {what} column {col!r}; its columns are {', '.join(have)}")
    targets = read_targets(project)           # the frame exists, before anything is written
    src = register_source(project, key, path, name)
    old = {c["name"]: c for c in rc.read_recipe(project, key).columns} if rc.recipe_path(project, key).is_file() else {}
    r = rc.Recipe(key=key, file=name, sha256=src.sha256, format=fmt, rows=len(df), level=None, key_column="", by="",
                  kind="points", sheet=(sheet or sheet_names(path, name)[0]) if fmt == "xlsx" else "",
                  options={"lat_column": lat, "lon_column": lon, "urban_column": urban_column or "",
                           "displacement": displacement, "max_outside": int(max_outside),
                           "value_column": value_column or "", "value_stat": value_stat if value_column else "",
                           "contains_coordinates": True}, dialect=dialect)
    method = _method(r, targets.h3_res)
    modelled = displacement != "none"
    cols = [{"name": count_column(key), "count": True, "modelled": modelled, "method": method}]
    if value_column:
        cols.append({"name": f"{value_column}_{value_stat}", "modelled": modelled,
                     "method": f"{value_stat} of {value_column!r} over the points, weighted as the count: " + method})
    r.columns = [rc.codebook_entry(c["name"], {**old.get(c["name"], {}), **c}) for c in cols]
    rc.write_recipe(project, r)
    return compute(project, r, df, targets)


def replay(project: proj.Project, r: rc.Recipe) -> rc.ImportResult:
    """Rebuild the dataset from its recipe and pinned file (IngestError when missing or changed)."""
    path = rc.pinned(project, rc.source_path(project, r), r.sha256, f"dataset {r.key}")
    return compute(project, r, read_table(path, r.format, r.file, r.sheet or None, r.dialect), read_targets(project))


def disc_shares(points_m: np.ndarray, kinds: list[str], outline_m, sets_m: list[np.ndarray]
                ) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """For DHS-displaced points (in a metre projection): per target set, (point, target, share),
    the share of the point's discs' area (cut to `outline_m`) inside the target, weighted as
    DHS_DISCS. One pair can appear twice (a rural point's two discs); the shares add up."""
    owner, radius, weight = [], [], []
    for i, k in enumerate(kinds):
        for km, w in DHS_DISCS[k]:
            owner.append(i)
            radius.append(km * 1000.0)
            weight.append(w)
    owner, weight = np.array(owner, dtype=int), np.array(weight)
    discs = shapely.buffer(points_m[owner], np.array(radius), quad_segs=QUAD_SEGS)
    shapely.prepare(outline_m)
    cut = ~shapely.contains_properly(outline_m, discs)
    discs[cut] = shapely.intersection(discs[cut], outline_m)
    norm = shapely.area(discs)   # each disc's area after the cut, so its shares sum to its weight
    out = []
    for geoms in sets_m:
        ia, it, area = intersection_areas(discs, geoms)
        out.append((owner[ia], it, weight[ia] * area / norm[ia]))
    return out


def _first_holder(points_m: np.ndarray, geoms: np.ndarray) -> np.ndarray:
    """Each point's unit (index into geoms), the first in order when it lies on a shared edge; -1
    for a point in none."""
    out = np.full(len(points_m), -1)
    if len(points_m) and len(geoms):
        ip, ig = shapely.STRtree(geoms).query(points_m, predicate="intersects")
        order = np.lexsort((ig, ip))   # by point, then by unit index, so the first per point is kept
        ip, ig = ip[order], ig[order]
        first = np.r_[True, ip[1:] != ip[:-1]] if len(ip) else np.zeros(0, bool)
        out[ip[first]] = ig[first]
    return out


def compute(project: proj.Project, r: rc.Recipe, df: pd.DataFrame, targets: Targets) -> rc.ImportResult:
    """Run the checks and, when none FAILs, count the points (and sum or average the value column)
    into every target set; writes the checks and the layer through `finish`."""
    o = r.options
    checks = [_row("rows_read", f"{_n(len(df), 'row')} read from {r.file}" + (f", sheet {r.sheet!r}" if r.sheet else ""),
                   f"SHA-256 {r.sha256}", PASS)]
    lat, bad_lat = numeric_column(df[o["lat_column"]], r.dialect.decimal)
    lon, bad_lon = numeric_column(df[o["lon_column"]], r.dialect.decimal)
    lat, lon = lat.to_numpy(), lon.to_numpy()
    notnum = [f"{o['lat_column']!r} row {i} {t!r}" for i, t in bad_lat] + \
             [f"{o['lon_column']!r} row {i} {t!r}" for i, t in bad_lon]
    bad_rows = {i - 1 for i, _ in bad_lat} | {i - 1 for i, _ in bad_lon}
    blank = [i for i in range(len(df)) if i not in bad_rows and (np.isnan(lat[i]) or np.isnan(lon[i]))]
    checks.append(_row("coordinates", f"{_n(len(notnum), 'coordinate')} not a number"
                       + (f": {_listed(notnum)}" if notnum else "")
                       + f"; {_n(len(blank), 'row')} without a coordinate" + (f": rows {_rows(blank)}" if blank else ""),
                       "every row has a latitude and a longitude that are numbers (rows numbered from 1, the header "
                       "not counted)", FAIL if notnum or blank else PASS, "; ".join(notnum)))
    valid = ~np.isnan(lat) & ~np.isnan(lon)
    off = np.flatnonzero(valid & ((np.abs(lat) > 90) | (np.abs(lon) > 180)))
    checks.append(_row("range", f"{_n(len(off), 'row')} with a latitude outside -90..90 or a longitude outside "
                       "-180..180" + (f": rows {_rows(off)}" if len(off) else ""),
                       "latitude and longitude in degrees (a swapped pair or projected metres fail here)",
                       FAIL if len(off) else PASS, " ".join(str(i + 1) for i in off)))
    ok = np.flatnonzero(valid & (np.abs(lat) <= 90) & (np.abs(lon) <= 180))
    sets_m = targets.in_crs(targets.crs)
    pts_m = gpd.GeoSeries(shapely.points(lon[ok], lat[ok]), crs=4326).to_crs(targets.crs).to_numpy()
    inside = _first_holder(pts_m, sets_m[0]) >= 0           # in a level-0 unit: in the study area
    outside = ok[~inside]
    limit = int(o.get("max_outside", 0))
    checks.append(_row("outside", f"{_n(len(outside), 'point')} outside the study area"
                       + (f": rows {_rows(outside)}" if len(outside) else ""),
                       f"FAIL above {limit:,} (the limit given); points outside are not counted",
                       FAIL if len(outside) > limit else WARN if len(outside) else PASS,
                       " ".join(str(i + 1) for i in outside)))
    dup = df.duplicated(keep=False).to_numpy()
    groups = {}
    for i in np.flatnonzero(dup):
        groups.setdefault(tuple(map(str, df.iloc[i].tolist())), []).append(i + 1)
    dup_text = ["rows " + ", ".join(map(str, g)) for g in groups.values()]
    checks.append(_row("duplicates", f"{_n(len(groups), 'set')} of identical rows" + (f": {_listed(dup_text)}" if groups else ""),
                       "identical rows are each counted; a repeated point may be an entry error",
                       WARN if groups else PASS, "; ".join(dup_text)))
    use = ok[inside]
    kinds: list[str] = []
    if o["displacement"] == "dhs":
        cells = df[o["urban_column"]].reset_index(drop=True)
        kinds_all = [URBAN_RURAL.get(str(v).strip().lower()) if v is not None else None for v in cells]
        badu = [f"row {i + 1} {cells[i]!r}" for i in range(len(df)) if kinds_all[i] is None]
        checks.append(_row("urban_rural", f"{_n(len(badu), 'cell')} neither urban nor rural in {o['urban_column']!r}"
                           + (f": {_listed(badu)}" if badu else ""), "U, R, urban or rural (any case)",
                           FAIL if badu else PASS, "; ".join(badu)))
        kinds = [kinds_all[i] for i in use]
    v = None
    if o["value_column"]:
        values, bad = numeric_column(df[o["value_column"]], r.dialect.decimal)
        badv = [f"row {i} {t!r}" for i, t in bad]
        v = values.to_numpy()[use]
        nmiss = int(np.isnan(v).sum())          # cells not a number FAIL above, so these are blanks
        checks.append(_row("values", f"{_n(len(badv), 'cell')} of {o['value_column']!r} not a number"
                           + (f": {_listed(badv)}" if badv else "") + f"; {_n(nmiss, 'point')} without a value",
                           f"empty, NA and . are missing; a point without a value is left out of the {o['value_stat']}",
                           FAIL if badv else WARN if nmiss else PASS, "; ".join(badv)))
    checks.append(_row("coordinates_private", "the file holds point coordinates, often personal data: they stay in "
                       f"{project.relative(rc.source_path(project, r))} (not tracked, never sent); the layer holds counts",
                       "contains_coordinates = true in the recipe, so an export can leave the file out", PASS))
    if any_failed(checks):
        return finish(project, r, checks, [])

    cname = count_column(r.key)
    vname = f"{o['value_column']}_{o['value_stat']}" if o["value_column"] else None
    out = []
    if o["displacement"] == "dhs":
        shares = disc_shares(pts_m[inside], kinds, targets.outline_in(targets.crs), sets_m)
    for k, ts in enumerate(targets.sets):
        n = len(ts.ids)
        if o["displacement"] == "dhs":
            ip, it, w = shares[k]
        elif ts.name == HEX:
            # Hexagons by H3's own point-in-cell rule, not the projected polygons, so it matches h3 tools.
            index = {c: j for j, c in enumerate(ts.ids)}
            holder = np.array([index.get(h3.latlng_to_cell(float(lat[i]), float(lon[i]), targets.h3_res), -1)
                               for i in use], dtype=int)
            ip, it = np.flatnonzero(holder >= 0), holder[holder >= 0]
            w = np.ones(len(ip))
        else:
            holder = _first_holder(pts_m[inside], sets_m[k])
            ip, it = np.flatnonzero(holder >= 0), holder[holder >= 0]
            w = np.ones(len(ip))
        counts = np.bincount(it, weights=w, minlength=n)
        checks.append(counted_row("counted", ts, float(counts.sum()), float(len(use)), "points"))
        cols = {cname: counts}
        if vname:
            has = ~np.isnan(v[ip])
            total = np.bincount(it[has], weights=(w * np.nan_to_num(v[ip]))[has], minlength=n)
            if o["value_stat"] == "sum":
                cols[vname] = total
            else:
                wsum = np.bincount(it[has], weights=w[has], minlength=n)
                with np.errstate(invalid="ignore", divide="ignore"):
                    cols[vname] = np.where(wsum > 0, total / np.where(wsum > 0, wsum, 1), np.nan)
        out.append((ts, cols))
    return finish(project, r, checks, out)
