"""The seven frame checks of spec 4.5.

Each check takes a Frame and returns one row {"check", "measured", "reference", "result"}, with
result exactly "pass", "warn" or "FAIL". "measured" is a sentence with the numbers and, when
something is wrong, the ids of the offending units. `run_checks` runs all seven, `any_failed`
says whether any row is a FAIL (the caller then exits non-zero), and `write_checks` writes the
rows as `checks/frame.csv`.

All areas are measured in the frame's equal-area projection (Frame.crs), never in degrees.

The tolerances below are provisional: chosen so that a clean frame passes and a real defect (a
unit drawn in the wrong place, a missing unit, a misassigned parent) fails, and to be revisited
once India (GADM) and Pakistan (OCHA) have been built and their real slivers measured (task P3).
"""
from __future__ import annotations

import csv
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from .model import Frame
from .neighbours import islands as find_islands
from .projection import distortion

PASS, WARN, FAIL = "pass", "warn", "FAIL"
CHECK_COLUMNS = ["check", "measured", "reference", "result"]

# Parents: the area of a unit lying outside its parent, as a share of the unit's own area.
# Above the warn share the boundaries of the two levels disagree noticeably; above the fail share
# the unit is not really inside its parent (a misassigned parent or a misdrawn unit).
PARENT_OUTSIDE_WARN_SHARE = 0.001   # 0.1 % of the unit
PARENT_OUTSIDE_FAIL_SHARE = 0.05    # 5 % of the unit

# Coverage: the area of the country's outline that no unit of a level covers (gap), and the area
# covered by two units of a level at once (overlap, summed over pairs), each as a share of the
# country's area. 0.01 % of India is about 330 km2; 0.1 % is about 3,300 km2.
COVERAGE_WARN_SHARE = 0.0001        # 0.01 % of the country
COVERAGE_FAIL_SHARE = 0.001         # 0.1 % of the country

# Area sums: |sum of a level's unit areas - the outline's area| as a share of the outline's area.
AREA_SUM_WARN_SHARE = 0.0001        # 0.01 % of the country
AREA_SUM_FAIL_SHARE = 0.001         # 0.1 % of the country

# Distortion: the projection's worst linear scale error over the outline's bounding box (a short
# distance is stretched or shrunk by at most this fraction). Never a failure (spec 4.5); a warning
# above 2 %, which an azimuthal projection reaches about 23 degrees of arc from its centre.
DISTORTION_WARN = 0.02

# How many offenders a "measured" sentence names before saying "and N more".
MAX_LISTED = 10


def _row(check: str, measured: str, reference: str, result: str) -> dict:
    assert result in (PASS, WARN, FAIL)
    return {"check": check, "measured": measured, "reference": reference, "result": result}


def _listed(items: list[str]) -> str:
    shown = ", ".join(items[:MAX_LISTED])
    more = len(items) - MAX_LISTED
    return shown + (f" and {more} more" if more > 0 else "")


def _repaired(geoms: np.ndarray) -> np.ndarray:
    geoms = np.asarray(geoms, dtype=object)
    ok = shapely.is_valid(geoms) | shapely.is_missing(geoms)
    if not ok.all():
        geoms = geoms.copy()
        geoms[~ok] = shapely.make_valid(geoms[~ok])
    return geoms


def _projected(frame: Frame) -> gpd.GeoDataFrame:
    """Units with their geometry repaired (for measuring only) and in the frame's projection."""
    u = frame.units
    geoms = gpd.GeoSeries(_repaired(u.geometry.values), index=u.index, crs=u.crs or 4326)
    return gpd.GeoDataFrame(u.drop(columns="geometry"), geometry=geoms.to_crs(frame.crs))


def _levels(frame: Frame) -> list[int]:
    return sorted(int(v) for v in frame.units["level"].unique())


def _q(x) -> str:
    return f"'{x}'"


# 1. Parents ------------------------------------------------------------------------------------

def check_parents(frame: Frame) -> dict:
    """Every unit below level 0 has exactly one parent one level up, and lies inside it."""
    p = _projected(frame)
    problems: list[str] = []
    worst: list[tuple[float, str]] = []
    for level in _levels(frame):
        if level == 0:
            continue
        here = p[p["level"] == level]
        up = p[p["level"] == level - 1]
        up_counts = up["unit_id"].value_counts()
        for uid, pid in zip(here["unit_id"], here["parent_id"]):
            if pd.isna(pid):
                problems.append(f"{_q(uid)} (level {level}) has no parent_id")
            elif pid not in up_counts.index:
                problems.append(f"{_q(uid)} (level {level}) has parent_id {_q(pid)}, "
                                f"which is not a unit at level {level - 1}")
            elif up_counts[pid] > 1:
                problems.append(f"{_q(uid)} (level {level}) has parent_id {_q(pid)}, "
                                f"which is {up_counts[pid]} units at level {level - 1}")
        found = here[here["parent_id"].isin(up_counts.index)]
        if len(found):
            parent_geom = up.drop_duplicates("unit_id").set_index("unit_id").geometry
            pg = np.asarray(parent_geom.loc[found["parent_id"].to_numpy()].values, dtype=object)
            ug = np.asarray(found.geometry.values, dtype=object)
            outside = shapely.area(shapely.difference(ug, pg))
            area = shapely.area(ug)
            share = np.where(area > 0, outside / np.where(area > 0, area, 1.0), 0.0)
            for s, uid, pid in zip(share, found["unit_id"], found["parent_id"]):
                if s > PARENT_OUTSIDE_WARN_SHARE:
                    worst.append((float(s), f"{_q(uid)} {s:.2%} outside {_q(pid)}"))
    worst.sort(key=lambda t: -t[0])
    top = worst[0][0] if worst else 0.0
    parts = [f"{len(problems)} unit(s) without exactly one parent"
             + (f": {_listed(problems)}" if problems else "")]
    parts.append(f"{len(worst)} unit(s) more than {PARENT_OUTSIDE_WARN_SHARE:.1%} outside their parent"
                 + (f": {_listed([w[1] for w in worst])}" if worst else ""))
    reference = (f"0 units without exactly one parent; area outside the parent below "
                 f"{PARENT_OUTSIDE_WARN_SHARE:.1%} of the unit (warn) and {PARENT_OUTSIDE_FAIL_SHARE:.0%} (FAIL)")
    if problems or top > PARENT_OUTSIDE_FAIL_SHARE:
        result = FAIL
    elif top > PARENT_OUTSIDE_WARN_SHARE:
        result = WARN
    else:
        result = PASS
    return _row("parents", "; ".join(parts), reference, result)


# 2. Coverage -----------------------------------------------------------------------------------

def check_coverage(frame: Frame) -> dict:
    """The units of each level cover the country outline: gaps and overlaps, in km2."""
    p = _projected(frame)
    outline = shapely.union_all(np.asarray(p.loc[p["level"] == 0].geometry.values, dtype=object))
    country_km2 = outline.area / 1e6
    if not country_km2 > 0:
        return _row("coverage", "the level-0 outline has no area", "an outline with area", FAIL)
    sentences: list[str] = []
    worst_share = 0.0
    for level in _levels(frame):
        if level == 0:
            continue
        lv = p[p["level"] == level]
        ids = lv["unit_id"].astype(str).to_numpy(dtype=object)
        geoms = np.asarray(lv.geometry.values, dtype=object)
        tree = shapely.STRtree(geoms)
        # Overlaps: pairs whose interiors meet, and the area they share.
        a, b = tree.query(geoms, predicate="intersects")
        keep = a < b
        a, b = a[keep], b[keep]
        inner = shapely.relate_pattern(geoms[a], geoms[b], "T********")
        a, b = a[inner], b[inner]
        pair_km2 = shapely.area(shapely.intersection(geoms[a], geoms[b])) / 1e6
        overlap_km2 = float(pair_km2.sum())
        order = np.argsort(-pair_km2, kind="stable")
        overlaps = [f"{_q(ids[a[i]])} and {_q(ids[b[i]])} share {pair_km2[i]:,.1f} km2"
                    for i in order if pair_km2[i] > 0]
        # Gaps: the outline less the union of the level, with the units bordering each piece.
        gap = shapely.difference(outline, shapely.union_all(geoms))
        gap_km2 = float(gap.area / 1e6)
        pieces = [g for g in shapely.get_parts(gap) if g.area > 0]
        pieces.sort(key=lambda g: -g.area)
        gaps = []
        for g in pieces:
            near = tree.query(g, predicate="dwithin", distance=1.0)
            pt = gpd.GeoSeries([g.representative_point()], crs=frame.crs).to_crs(4326).iloc[0]
            gaps.append(f"{g.area / 1e6:,.1f} km2 at ({pt.x:.3f}, {pt.y:.3f}) bordering "
                        + (", ".join(_q(x) for x in sorted(set(ids[near]))) or "no unit"))
        g_share, o_share = gap_km2 / country_km2, overlap_km2 / country_km2
        worst_share = max(worst_share, g_share, o_share)
        s = (f"level {level}: gaps {gap_km2:,.1f} km2 ({g_share:.4%}), "
             f"overlaps {overlap_km2:,.1f} km2 ({o_share:.4%})")
        if g_share > COVERAGE_WARN_SHARE and gaps:
            s += f"; gaps: {_listed(gaps)}"
        if o_share > COVERAGE_WARN_SHARE and overlaps:
            s += f"; overlaps: {_listed(overlaps)}"
        sentences.append(s)
    reference = (f"gaps and overlaps each below {COVERAGE_WARN_SHARE:.2%} of the country's "
                 f"{country_km2:,.1f} km2 (warn) and {COVERAGE_FAIL_SHARE:.1%} (FAIL)")
    if worst_share > COVERAGE_FAIL_SHARE:
        result = FAIL
    elif worst_share > COVERAGE_WARN_SHARE:
        result = WARN
    else:
        result = PASS
    return _row("coverage", "; ".join(sentences) or "no level below 0", reference, result)


# 3. Ids and geometry ---------------------------------------------------------------------------

def check_ids_and_geometry(frame: Frame) -> dict:
    """Unit ids unique within a level and present; no empty, missing or invalid geometry."""
    u = frame.units
    fails: list[str] = []
    warns: list[str] = []
    missing_id = u["unit_id"].isna()
    if missing_id.any():
        fails.append(f"{int(missing_id.sum())} unit(s) with no unit_id")
    dup = u[~missing_id].groupby(["level", "unit_id"]).size()
    for (level, uid), n in dup[dup > 1].items():
        fails.append(f"{_q(uid)} appears {n} times at level {level}")
    across = u[~missing_id].drop_duplicates(["level", "unit_id"]).groupby("unit_id")["level"].nunique()
    for uid, n in across[across > 1].items():
        warns.append(f"{_q(uid)} is used at {n} levels")
    geoms = np.asarray(u.geometry.values, dtype=object)
    missing = shapely.is_missing(geoms)
    empty = ~missing & shapely.is_empty(geoms)
    types = shapely.get_type_id(geoms)
    wrong = ~missing & ~empty & ~np.isin(types, [3, 6])   # Polygon, MultiPolygon
    present = ~missing & ~empty
    invalid = np.zeros(len(geoms), dtype=bool)
    invalid[present] = ~shapely.is_valid(geoms[present])
    for i in np.flatnonzero(missing | empty):
        fails.append(f"{_q(u['unit_id'].iat[i])} (level {u['level'].iat[i]}) has no geometry")
    for i in np.flatnonzero(wrong):
        fails.append(f"{_q(u['unit_id'].iat[i])} (level {u['level'].iat[i]}) is a {geoms[i].geom_type}")
    for i in np.flatnonzero(invalid):
        fails.append(f"{_q(u['unit_id'].iat[i])} (level {u['level'].iat[i]}) is invalid: "
                     f"{shapely.is_valid_reason(geoms[i])}")
    measured = (f"{len(u):,} units; {len(fails)} problem(s)" + (f": {_listed(fails)}" if fails else "")
                + (f"; ids shared across levels: {_listed(warns)}" if warns else ""))
    reference = ("ids present and unique within each level; every geometry a non-empty valid "
                 "Polygon or MultiPolygon (FAIL); an id used at two levels (warn)")
    return _row("ids_and_geometry", measured, reference, FAIL if fails else WARN if warns else PASS)


# 4. Grid mapping -------------------------------------------------------------------------------

def check_grid_mapping(frame: Frame) -> dict:
    """Every grid cell maps to exactly one unit per level; the count assigned by nearest is reported."""
    g, cw, u = frame.grid, frame.crosswalk, frame.units
    fails: list[str] = []
    for name, ids in (("grid", g["h3_id"]), ("crosswalk", cw["h3_id"])):
        d = ids[ids.duplicated()]
        if len(d):
            fails.append(f"{len(d)} duplicated cell(s) in the {name}: {_listed([_q(x) for x in d.unique()])}")
    gs, cs = set(g["h3_id"]), set(cw["h3_id"])
    if gs - cs:
        fails.append(f"{len(gs - cs)} grid cell(s) missing from the crosswalk: {_listed(sorted(gs - cs))}")
    if cs - gs:
        fails.append(f"{len(cs - gs)} crosswalk cell(s) not in the grid: {_listed(sorted(cs - gs))}")
    levels = [lv for lv in _levels(frame) if lv > 0]
    for level in levels:
        col = f"unit_id_l{level}"
        if col not in cw.columns:
            fails.append(f"the crosswalk has no column {col}")
            continue
        na = cw[col].isna()
        if na.any():
            fails.append(f"{int(na.sum())} cell(s) with no unit at level {level}, e.g. "
                         f"{_listed([_q(x) for x in cw.loc[na, 'h3_id'].head(3)])}")
        known = set(u.loc[u["level"] == level, "unit_id"])
        unknown = sorted(set(cw.loc[~na, col]) - known)
        if unknown:
            fails.append(f"level {level} ids in the crosswalk that are not units at level {level}: "
                         f"{_listed([_q(x) for x in unknown])}")
        if level >= 2 and f"unit_id_l{level - 1}" in cw.columns:
            lv = u.loc[u["level"] == level, ["unit_id", "parent_id"]].drop_duplicates("unit_id")
            parent = pd.Series(lv["parent_id"].to_numpy(), index=lv["unit_id"].to_numpy())
            expect = cw[col].map(parent)
            bad = ~(expect.eq(cw[f"unit_id_l{level - 1}"]).fillna(False).astype(bool))
            bad &= ~na
            if bad.any():
                fails.append(f"{int(bad.sum())} cell(s) whose level-{level - 1} unit is not the parent "
                             f"of their level-{level} unit")
    nearest = int(cw["assigned_by_nearest"].sum()) if "assigned_by_nearest" in cw.columns else 0
    if "assigned_by_nearest" not in cw.columns:
        fails.append("the crosswalk has no column assigned_by_nearest")
    share = nearest / len(cw) if len(cw) else 0.0
    measured = (f"{len(g):,} cells; {nearest:,} ({share:.2%}) assigned by nearest; {len(fails)} problem(s)"
                + (f": {_listed(fails)}" if fails else ""))
    reference = "every grid cell in the crosswalk once, with a unit at every level that nests in the one above"
    return _row("grid_mapping", measured, reference, FAIL if fails else PASS)


# 5. Neighbours ---------------------------------------------------------------------------------

def check_neighbours(frame: Frame) -> dict:
    """Every unit has at least one contiguity neighbour or is listed as an island."""
    nb, u = frame.neighbours, frame.units
    fails: list[str] = []
    selfp = nb[nb["unit_id"] == nb["neighbour_id"]]
    if len(selfp):
        fails.append(f"{len(selfp)} self-pair(s): {_listed([_q(x) for x in selfp['unit_id']])}")
    d = nb[nb.duplicated(["level", "unit_id", "neighbour_id", "kind"])]
    if len(d):
        fails.append(f"{len(d)} duplicated row(s)")
    cont = nb[nb["kind"] == "contiguity"]
    pairs = set(zip(cont["level"], cont["unit_id"], cont["neighbour_id"]))
    one_way = sorted(f"{_q(a)}->{_q(b)}" for lev, a, b in pairs if (lev, b, a) not in pairs)
    if one_way:
        fails.append(f"{len(one_way)} pair(s) present in one direction only: {_listed(one_way)}")
    known = set(zip(u["level"], u["unit_id"]))
    stray = sorted({f"{_q(x)} (level {lev})" for lev, a, b in pairs for x in (a, b) if (lev, x) not in known})
    if stray:
        fails.append(f"ids not among the units at their level: {_listed(stray)}")
    kinds = set(nb["kind"]) - {"contiguity", "knn"}
    if kinds:
        fails.append(f"unknown kind(s): {sorted(kinds)}")
    isl = find_islands(u, cont)
    listed = [f"{_q(r.unit_id)} (level {r.level})" for r in isl.itertuples()]
    n_units = int((u["level"] > 0).sum())
    measured = (f"{len(cont):,} contiguity rows over {n_units:,} units below level 0; "
                f"{len(isl)} island(s)" + (f": {_listed(listed)}" if listed else "")
                + (f"; {len(fails)} problem(s): {_listed(fails)}" if fails else ""))
    reference = "symmetric pairs of known units, no self-pairs; a unit with no neighbour is listed as an island"
    return _row("neighbours", measured, reference, FAIL if fails else PASS)


# 6. Area sums ----------------------------------------------------------------------------------

def check_area_sums(frame: Frame) -> dict:
    """The sum of unit areas at each level equals the outline's area within a tolerance."""
    u = frame.units
    outline_km2 = float(u.loc[u["level"] == 0, "area_km2"].sum())
    if not outline_km2 > 0:
        return _row("area_sums", "the level-0 outline has no area", "an outline with area", FAIL)
    parts, worst = [], 0.0
    for level in _levels(frame):
        if level == 0:
            continue
        s = float(u.loc[u["level"] == level, "area_km2"].sum())
        share = abs(s - outline_km2) / outline_km2
        worst = max(worst, share)
        parts.append(f"level {level} ({frame.level_names.get(level, '?')}): {s:,.1f} km2, "
                     f"{s - outline_km2:+,.1f} km2 ({share:.4%})")
    reference = (f"each level's sum within {AREA_SUM_WARN_SHARE:.2%} (warn) and {AREA_SUM_FAIL_SHARE:.1%} "
                 f"(FAIL) of the outline's {outline_km2:,.1f} km2")
    result = FAIL if worst > AREA_SUM_FAIL_SHARE else WARN if worst > AREA_SUM_WARN_SHARE else PASS
    return _row("area_sums", "; ".join(parts) or "no level below 0", reference, result)


# 7. Distortion ---------------------------------------------------------------------------------

def check_distortion(frame: Frame) -> dict:
    """The projection's worst scale distortion over the country: reported, a warning at most."""
    u = frame.units
    outline = shapely.union_all(_repaired(u.loc[u["level"] == 0].geometry.values))
    d = distortion(outline, frame.crs)
    measured = (f"worst linear scale error {d['max_linear_scale_error']:.4%} at "
                f"({d['at_lon']:.2f}, {d['at_lat']:.2f}) over the bounding box; "
                f"areal scale error {d['max_areal_scale_error']:.2e}")
    reference = f"below {DISTORTION_WARN:.0%} (warn above; never a failure); {frame.crs}"
    result = WARN if d["max_linear_scale_error"] > DISTORTION_WARN else PASS
    return _row("distortion", measured, reference, result)


CHECKS = [check_parents, check_coverage, check_ids_and_geometry, check_grid_mapping,
          check_neighbours, check_area_sums, check_distortion]


def run_checks(frame: Frame) -> list[dict]:
    """All seven checks, in the order of spec 4.5."""
    return [c(frame) for c in CHECKS]


def any_failed(rows: list[dict]) -> bool:
    return any(r["result"] == FAIL for r in rows)


def write_checks(rows: list[dict], path) -> Path:
    """Write the rows as CSV (UTF-8, LF line endings) with columns check, measured, reference, result."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CHECK_COLUMNS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in CHECK_COLUMNS})
    return path
