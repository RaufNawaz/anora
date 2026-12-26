"""Boundary-year crosswalks: how the units of an older (or newer) set of boundaries became the
frame's units, and a table keyed to the old units bridged onto the frame through it (ROADMAP item 10;
the approach of SHRUG's and IPUMS GEOLEV's area crosswalks and LTDB's "bridging").

    crosswalks/<key>.toml          the old polygons (file, SHA-256), the id and name columns, the
                                   frame level compared with, the sliver tolerance
    crosswalks/<key>.tsv           one row per piece: old_id, old_name, unit_id, unit_name, level,
                                   share_of_old, share_of_new, kind (tracked text)
    crosswalks/<key>.checks.csv    the build's checks: counts by kind, slivers, coverage
    build/sources/datasets/<key>/crosswalk/<file>   the pinned polygons ("dataset:<key>:crosswalk")

A piece is the intersection of an old unit and a frame unit, measured in the frame's equal-area
projection: share_of_old is its share of the old unit's area, share_of_new of the frame unit's.
A piece below the tolerance (0.1% by default) of both units' area is a sliver (digitising noise
along a shared edge): listed with kind "sliver", never used as a weight. Each old unit's kind, from
its other pieces (SAME = 99.9%):

    unchanged   one piece, at least SAME of the old unit and of the frame unit
    renamed     unchanged, but the old name (normalised) is not the frame unit's name
    split       several pieces, each frame unit at least SAME inside the old unit, which they cover
    merged      one piece holding at least SAME of the old unit, in a frame unit made of whole old units
    redrawn     anything else (a boundary moved)
    no-match    no piece: the old unit lies outside the frame (unit_id empty)
    new         a frame unit no old unit covers (old_id empty)

Bridging (`add_bridged`): the table's keys are matched to the old units with the matching of
anora.ingest.match (exact codes or names; anything else confirmed one by one, saved in
matches/<key>.tsv), then each value is moved onto the frame's units of the crosswalk's level:

    extensive, area weights        x_j = sum_i v_i * share_of_old_ij
    extensive, population weights  x_j = sum_i v_i * p_ij / sum_k p_ik,   p_ij = P_j * share_of_new_ij
    intensive                      x_j = sum_i v_i * q_ij / sum_i q_ij,   q_ij = share_of_new_ij (area)
                                                                          or p_ij (population)

P_j is a frame unit's population from a dataset's layer, spread evenly over its area, so a mean
weighted by population equals the area-weighted one inside each frame unit. A frame unit that an
old unit without a value covers (not in the table, rejected, a missing cell) has no value. Every
bridged column is modelled (modelled = true, the method in the codebook).
"""
from __future__ import annotations

import csv
import tomllib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import shapely

from anora import project as proj
from anora.frame.checks import FAIL, PASS, WARN, _listed, _n, _row, any_failed, read_checks, write_checks
from anora.frame.projection import repaired
from anora.ingest import match as m
from anora.ingest import recipe as rc
from anora.ingest.interpolate import OVERLAP_NOISE, overlaps, polygon_checks, read_polygons
from anora.ingest.layers import HEX, intersection_areas, projected, read_targets
from anora.ingest.table import (
    IngestError,
    check_key,
    dataset_key,
    detect_format,
    detect_kind,
    read_table,
    register_source,
    safe_filename,
    sheet_names,
)

SLIVER_TOLERANCE = 0.001   # a share of a unit's area (0.1%), the default stored in each crosswalk's TOML
SAME = 0.999               # a share at or above this counts as "all of it" when classifying kinds
KINDS = ("unchanged", "renamed", "split", "merged", "redrawn", "no-match", "new", "sliver")
COLUMNS = ["old_id", "old_name", "unit_id", "unit_name", "level", "share_of_old", "share_of_new", "kind"]
ROLE = "crosswalk"
HEADER = ("# Anora crosswalk: the old polygons and how they were compared with the frame. Tracked in git;\n"
          "# `anora rebuild` rebuilds crosswalks/<key>.tsv from it.\n")


def crosswalks_dir(project: proj.Project) -> Path:
    """The project's tracked crosswalks/ folder."""
    return project.folder / "crosswalks"


def _path(project: proj.Project, key: str, suffix: str) -> Path:
    """crosswalks/<key><suffix>; the key is validated first, so it cannot escape the folder."""
    return crosswalks_dir(project) / f"{check_key(key)}{suffix}"


def list_crosswalks(project: proj.Project) -> list[str]:
    """The keys of every crosswalk in the project (one per crosswalks/<key>.toml), sorted."""
    d = crosswalks_dir(project)
    return sorted(p.stem for p in d.glob("*.toml")) if d.is_dir() else []


@dataclass
class Crosswalk:
    """One crosswalk as built or read back: its TOML metadata, its rows (COLUMNS) and its checks."""

    key: str
    meta: dict                      # crosswalks/<key>.toml's [source]
    rows: list[dict] = field(default_factory=list)      # empty when a check FAILed
    checks: list[dict] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        """True when any of its checks FAILed (its rows are then empty)."""
        return any_failed(self.checks)

    @property
    def kind_of(self) -> dict[str, str]:
        """Each old unit's kind."""
        return {r["old_id"]: r["kind"] for r in self.rows if r["old_id"] and r["kind"] != "sliver"}

    @property
    def counts(self) -> dict[str, int]:
        """Old units by kind; "new": frame units no old unit covers; "sliver": pieces."""
        c = Counter(self.kind_of.values())
        c.update(r["kind"] for r in self.rows if r["kind"] in ("new", "sliver"))
        return {k: c[k] for k in KINDS if c[k]}


# --------------------------------------------------------------------------- building

def build_crosswalk(project: proj.Project, old_polygons_path, id_col: str, name_col: str | None = None,
                    level: int | None = None, *, key: str | None = None, tolerance: float = SLIVER_TOLERANCE,
                    filename: str | None = None) -> Crosswalk:
    """Pin the old polygons as crosswalk `key` (default: from the file name), compare them with the
    frame's units at `level` (default: the level whose unit count is closest to theirs) and write
    the crosswalk's files. Raises IngestError for a bad argument or an unreadable file."""
    name = safe_filename(filename or Path(old_polygons_path).name)
    kind, fmt = detect_kind(name)
    if kind != "polygons":
        raise IngestError(f"{name} is not a polygon file (.gpkg, .geojson, or a .zip holding a shapefile)")
    key = check_key(key or dataset_key(name))
    if not 0 <= float(tolerance) < 0.5:
        raise IngestError(f"the sliver tolerance is a share of a unit's area, at least 0 and below 0.5, not {tolerance!r}")
    gdf = read_polygons(old_polygons_path, name)
    have = [str(c) for c in gdf.columns if c != "geometry"]
    miss = [c for c in (id_col, name_col) if c and c not in have]
    if miss:
        raise IngestError(f"{name} has no column {', '.join(map(repr, miss))}; its columns are {', '.join(have)}")
    targets = read_targets(project)
    sizes = {s.name: len(s.ids) for s in targets.sets if s.name != HEX}
    if level is None:
        level = min(sizes, key=lambda lv: (abs(sizes[lv] - len(gdf)), -lv))     # ties: the finer level
    elif int(level) not in sizes:
        raise IngestError(f"the frame has no level {level}; its levels are {', '.join(map(str, sizes))}")
    sha = register_source(project, key, old_polygons_path, name, role=ROLE).sha256
    meta = {"file": name, "sha256": sha, "format": fmt, "id_column": id_col, "name_column": name_col or "",
            "level": int(level), "sliver_tolerance": float(tolerance)}
    proj.write_text(_path(project, key, ".toml"), HEADER + "\n" + proj.toml_dumps({"source": meta}))
    return _compute(project, key, meta, gdf, targets)


def _meta(project: proj.Project, key: str) -> dict:
    """crosswalks/<key>.toml's [source] table, typed; IngestError when missing or malformed."""
    path = _path(project, key, ".toml")
    if not path.is_file():
        have = list_crosswalks(project)
        raise IngestError(f"no crosswalk {key!r} in this project (no {project.relative(path)}); "
                          + (f"the crosswalks are {', '.join(have)}" if have else "there are no crosswalks yet"))
    try:
        s = tomllib.loads(path.read_text(encoding="utf-8"))["source"]
        return {"file": safe_filename(s["file"]), "sha256": str(s["sha256"]), "format": str(s["format"]),
                "id_column": str(s["id_column"]), "name_column": str(s.get("name_column", "")),
                "level": int(s["level"]), "sliver_tolerance": float(s["sliver_tolerance"])}
    except (tomllib.TOMLDecodeError, KeyError, TypeError, ValueError) as e:
        raise IngestError(f"{path} is not a valid crosswalk: {e!r}") from e


def source_file(project: proj.Project, key: str, meta: dict) -> Path:
    """Where the crosswalk's old polygons are pinned under build/sources/datasets/."""
    return project.datasets_dir / key / ROLE / meta["file"]


def replay_crosswalk(project: proj.Project, key: str) -> Crosswalk:
    """Rebuild crosswalks/<key>.tsv from its pinned polygons (IngestError when missing or changed)."""
    meta = _meta(project, key)
    path = rc.pinned(project, source_file(project, key, meta), meta["sha256"], f"crosswalk {key}")
    return _compute(project, key, meta, read_polygons(path, meta["file"]), read_targets(project))


def _compute(project: proj.Project, key: str, meta: dict, gdf, targets) -> Crosswalk:
    """Intersect the old polygons with the frame's units at meta["level"], classify each old unit
    (the module docstring's kinds), and write <key>.tsv and <key>.checks.csv. On a FAILed check
    the .tsv is removed and the Crosswalk comes back with no rows."""
    tol, level = meta["sliver_tolerance"], meta["level"]
    xw = Crosswalk(key, meta)
    xw.checks = [_row("rows_read", f"{_n(len(gdf), 'polygon')} read from {meta['file']}", f"SHA-256 {meta['sha256']}", PASS)]
    more, ids, geoms = polygon_checks(gdf, meta["id_column"], meta["file"], "a crosswalk needs polygons")
    xw.checks += more
    if not xw.failed:
        g = repaired(projected(geoms, gdf.crs, targets.crs))
        old_area = shapely.area(g)
        over = overlaps(ids, g, old_area)
        xw.checks.append(_row("overlaps", f"{_n(len(over), 'pair')} of old polygons overlapping" + (f": {_listed(over)}" if over else ""),
                              "an overlap would give its area to two old units", FAIL if over else PASS, "; ".join(over)))
    tsv = _path(project, key, ".tsv")
    if xw.failed:
        tsv.unlink(missing_ok=True)
        write_checks(xw.checks, _path(project, key, ".checks.csv"))
        return xw
    nc = meta["name_column"]
    names = ["" if v is None or pd.isna(v) else str(v).strip()
             for v in (gdf[nc] if nc else [None] * len(gdf))]
    k = next(n for n, s in enumerate(targets.sets) if s.name == level)
    ts, new = targets.sets[k], targets.in_crs(targets.crs)[k]
    new_area = shapely.area(new)
    unit_names = m.read_level_units(project, level).names
    i, j, a = intersection_areas(g, new)
    so, sn = a / old_area[i], a / new_area[j]
    # Two shapes sharing an edge, projected, can overlap by floating noise: not a piece at all.
    real = (so > OVERLAP_NOISE) | (sn > OVERLAP_NOISE)
    i, j, a, so, sn = i[real], j[real], a[real], so[real], sn[real]
    sliver = (so < tol) & (sn < tol)
    # pieces[old index] = [(frame index, share_of_old, share_of_new)]; into[frame index] = [share_of_old].
    pieces, into = defaultdict(list), defaultdict(list)
    for x, y, s_old, s_new, sl in zip(i, j, so, sn, sliver, strict=True):
        if not sl:
            pieces[x].append((y, s_old, s_new))
            into[y].append(s_old)
    kind = {}
    for x in range(len(ids)):
        p = pieces[x]
        if not p:
            kind[x] = "no-match"
        elif len(p) == 1 and p[0][1] >= SAME and p[0][2] >= SAME:
            same_name = not names[x] or m.normalise(names[x]) == m.normalise(unit_names.get(ts.ids[p[0][0]], ""))
            kind[x] = "unchanged" if same_name else "renamed"
        elif len(p) > 1 and all(s_new >= SAME for _, _, s_new in p) and sum(s for _, s, _ in p) >= SAME:
            kind[x] = "split"
        elif len(p) == 1 and p[0][1] >= SAME and all(s >= SAME for s in into[p[0][0]]):
            kind[x] = "merged"
        else:
            kind[x] = "redrawn"

    def row(x, y, s_old, s_new, kd):
        """One .tsv row for old unit x and frame unit y (either None for a no-match or new row)."""
        return {"old_id": ids[x] if x is not None else "", "old_name": names[x] if x is not None else "",
                "unit_id": ts.ids[y] if y is not None else "", "unit_name": unit_names.get(ts.ids[y], "") if y is not None else "",
                "level": level, "kind": kd,      # rounded as crosswalks/<key>.tsv holds them
                "share_of_old": None if s_old is None else float(f"{s_old:.12g}"),
                "share_of_new": None if s_new is None else float(f"{s_new:.12g}")}

    rows = [row(x, y, s_old, s_new, "sliver" if sl else kind[x])
            for x, y, s_old, s_new, sl in zip(i, j, so, sn, sliver, strict=True)]
    rows += [row(x, None, None, None, "no-match") for x in range(len(ids)) if kind[x] == "no-match"]
    rows += [row(None, y, None, None, "new") for y in range(len(ts.ids)) if not into[y]]
    xw.rows = sorted(rows, key=lambda r: (r["old_id"] == "", r["old_id"], r["kind"] == "sliver", r["unit_id"]))

    inside = float(a.sum())
    level_name = project.level_names.get(level, f"level {level}")
    ok = inside >= (1 - 1e-9) * old_area.sum() and inside >= (1 - 1e-9) * new_area.sum()
    xw.checks.append(_row("coverage", f"{inside / old_area.sum():.4%} of the old polygons' area lies in a {level_name}; "
                          f"they cover {inside / new_area.sum():.4%} of the {level_name} units' area",
                          f"compared with the frame's {_n(len(ts.ids), level_name)} (level {level})", PASS if ok else WARN))
    c = xw.counts
    listed = {kd: sorted(o for o, kk in xw.kind_of.items() if kk == kd) for kd in ("no-match", "redrawn")}
    xw.checks.append(_row("kinds", f"{_n(len(ids), 'old unit')}: " + ", ".join(f"{c[kd]:,} {kd}" for kd in KINDS[:6] if c.get(kd))
                          + f"; {_n(c.get('new', 0), 'new ' + level_name)}",
                          f"unchanged: one piece, at least {SAME:.1%} of both units; see anora.ingest.crosswalk",
                          PASS, "; ".join(f"{kd}: {_listed(v)}" for kd, v in listed.items() if v)))
    sl = [f"{r['old_id']} in {r['unit_id']} ({r['share_of_old']:.4%} of it)" for r in xw.rows if r["kind"] == "sliver"]
    xw.checks.append(_row("slivers", f"{_n(len(sl), 'piece')} below {tol:.2%} of both units' area" + (f": {_listed(sl)}" if sl else ""),
                          "slivers are reported, not used as weights", PASS, "; ".join(sl)))
    _write_rows(tsv, xw.rows)
    write_checks(xw.checks, _path(project, key, ".checks.csv"))
    return xw


def _write_rows(path: Path, rows: list[dict]) -> None:
    """Write rows as the tracked TSV: LF endings, floats to 12 significant digits so diffs stay stable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(COLUMNS)
        for r in rows:
            w.writerow(["" if r[c] is None else f"{r[c]:.12g}" if isinstance(r[c], float) else r[c] for c in COLUMNS])


def read_crosswalk(project: proj.Project, key: str) -> Crosswalk:
    """The crosswalk as its files hold it (no recomputation); rows empty when there is no .tsv."""
    meta = _meta(project, key)
    xw = Crosswalk(key, meta)
    cp, tsv = _path(project, key, ".checks.csv"), _path(project, key, ".tsv")
    xw.checks = read_checks(cp) if cp.is_file() else []
    if tsv.is_file():
        with tsv.open("r", encoding="utf-8", newline="") as f:
            got = list(csv.reader(f, delimiter="\t"))
        if not got or got[0] != COLUMNS:
            raise IngestError(f"{tsv}: the header must be {COLUMNS}")
        for n, r in enumerate(got[1:], start=2):
            d = dict(zip(COLUMNS, r, strict=False))
            if len(r) != len(COLUMNS) or d["kind"] not in KINDS:
                raise IngestError(f"{tsv} line {n}: expected {len(COLUMNS)} fields with `kind` one of {', '.join(KINDS)}")
            for s in ("share_of_old", "share_of_new"):
                d[s] = float(d[s]) if d[s] else None
            d["level"] = int(d["level"])
            xw.rows.append(d)
    return xw


def describe(project: proj.Project, key: str, rows: bool = False) -> dict:
    """What `anora crosswalk show` and GET /api/crosswalks show."""
    xw = read_crosswalk(project, key)
    lv = xw.meta["level"]
    return {"key": key, **xw.meta, "level_name": project.level_names.get(lv, f"level {lv}"), "counts": xw.counts,
            "checks": xw.checks, "failed": xw.failed if xw.checks else None, "built": bool(xw.rows),
            **({"rows": xw.rows} if rows else {})}


def old_units(project: proj.Project, key: str, xw: Crosswalk | None = None) -> m.LevelUnits:
    """A crosswalk's old units, indexed for matching (their names, if it has a name column)."""
    xw = xw or read_crosswalk(project, key)
    if not xw.rows:
        raise IngestError(f"crosswalk {key} has no rows: it was not built or a check FAILed (anora crosswalk show {key})")
    olds = dict.fromkeys((r["old_id"], r["old_name"]) for r in xw.rows if r["old_id"])
    df = pd.DataFrame({"unit_id": [o for o, _ in olds], "level": 0, "name": [n or None for _, n in olds],
                       "name_alt": None, "parent_id": None}).astype(object)
    df["level"] = 0
    return m.level_units(df, 0)


# --------------------------------------------------------------------------- bridging

def _weights(text: str) -> str:
    """The weights option checked: "area" (the default) or "population:COLUMN"."""
    text = str(text or "area").strip()
    if text != "area" and not (text.startswith("population:") and text[len("population:"):].strip()):
        raise IngestError(f"weights must be 'area' or 'population:COLUMN' (a population column of a dataset's "
                          f"layer, or 'population:DATASET.COLUMN'), not {text!r}")
    return text


def _population(project: proj.Project, spec: str, unit_ids: list[str]) -> tuple[str, np.ndarray]:
    """("dataset.column", the column's value for each unit)."""
    import pyarrow.parquet as pq
    want = spec.split(":", 1)[1].strip()
    keys = [k for k in rc.list_keys(project) if rc.layer_path(project, k).is_file()]
    if "." in want and want.split(".", 1)[0] in keys:
        found = [tuple(want.split(".", 1))]
    else:
        found = [(k, want) for k in keys if want in pq.read_schema(rc.layer_path(project, k)).names]
    found = [(k, c) for k, c in found if c in pq.read_schema(rc.layer_path(project, k)).names and c != "unit_id"]
    if len(found) != 1:
        raise IngestError(f"population column {want!r}: " + (
            "no dataset's layer has it" if not found else
            f"{len(found)} layers have it ({', '.join(k for k, _ in found)}); name one as population:DATASET.COLUMN"))
    k, c = found[0]
    df = pd.read_parquet(rc.layer_path(project, k), columns=["unit_id", c])
    return f"{k}.{c}", pd.to_numeric(df.set_index(df["unit_id"].astype(str))[c], errors="coerce").reindex(unit_ids).to_numpy(float)


def _method(o: dict, meta: dict, level_name: str, extensive: bool, population: str) -> str:
    """The codebook's `method` sentence for one bridged column."""
    head = (f"bridged from the old units of crosswalk {o['crosswalk']} ({meta['file']}) onto the {level_name} units: ")
    pop = o["weights"] != "area"
    if extensive:
        how = ("each old unit's value split by the population of its pieces (" + population
               + ", each unit's spread evenly over its area)") if pop else "each old unit's value split by the share of its area in each unit"
    else:
        how = "mean of the old units' values weighted by the " + ("population" if pop else "area") + " of their pieces in the unit"
    return (head + how + f"; pieces below {meta['sliver_tolerance']:.2%} of both units' area (slivers) left out "
            + ("(extensive)" if extensive else "(intensive)"))


def add_bridged(project: proj.Project, path, *, key: str, crosswalk: str, key_column: str, by: str = "name",
                extensive=(), intensive=(), weights: str = "area", filename: str | None = None,
                sheet: str | None = None, encoding: str | None = None, delimiter: str | None = None,
                decimal: str | None = None) -> rc.ImportResult:
    """Pin the table as dataset `key`, match its `key_column` to the old units of `crosswalk`
    (replaying saved verdicts), and bridge its `extensive` and `intensive` columns onto the
    frame's units. `encoding`, `delimiter`, `decimal`: a CSV's reading (recipe.reading). Raises
    IngestError for a bad argument or an unreadable file."""
    check_key(key)
    if key in rc.RESERVED_KEYS:
        raise IngestError(f"dataset key {key!r} is reserved; choose another with --name")
    if by not in ("code", "name"):
        raise IngestError(f"by must be 'code' or 'name', not {by!r}")
    extensive, intensive = [str(c) for c in extensive], [str(c) for c in intensive]
    if not extensive and not intensive:
        raise IngestError("name the value columns: each is extensive (a total, split between units) or intensive "
                          "(a rate or mean, averaged)")
    both = sorted(set(extensive) & set(intensive))
    if both:
        raise IngestError(f"{', '.join(map(repr, both))} cannot be both extensive and intensive")
    weights = _weights(weights)
    xw = read_crosswalk(project, crosswalk)
    old_units(project, crosswalk, xw)
    if by == "name" and not xw.meta["name_column"]:
        raise IngestError(f"crosswalk {crosswalk} has no names (it was built without --name): match by code")
    name = safe_filename(filename or Path(path).name)
    fmt = detect_format(name)
    dialect = rc.reading(project, key, path, fmt, encoding, delimiter, decimal)
    df = read_table(path, fmt, name, sheet, dialect)
    have = [str(c) for c in df.columns]
    miss = [c for c in [key_column, *extensive, *intensive] if c not in have]
    if miss:
        raise IngestError(f"{name} has no column {', '.join(map(repr, miss))}; its columns are {', '.join(have)}")
    if key_column in extensive + intensive:
        raise IngestError("a value column cannot also be the key column")
    level = xw.meta["level"]
    # The population column exists, before anything is written.
    population = _population(project, weights, [])[0] if weights != "area" else ""
    src = register_source(project, key, path, name)
    r = rc.Recipe(key=key, file=name, sha256=src.sha256, format=fmt, rows=len(df), level=None, key_column=key_column,
                  by=by, kind="bridged", sheet=(sheet or sheet_names(path, name)[0]) if fmt == "xlsx" else "",
                  options={"crosswalk": crosswalk, "crosswalk_sha256": xw.meta["sha256"], "level": level,
                           "key_column": key_column, "by": by, "extensive": extensive, "intensive": intensive,
                           "weights": weights}, dialect=dialect)
    old = {c["name"]: c for c in rc.read_recipe(project, key).columns} if rc.recipe_path(project, key).is_file() else {}
    lname = project.level_names.get(level, f"level {level}")
    r.columns = [rc.codebook_entry(c, {**old.get(c, {}), "modelled": True,
                                                 "method": _method(r.options, xw.meta, lname, c in extensive, population)})
                 for c in extensive + intensive]
    rc.write_recipe(project, r)
    saved = rc.read_matches(project, key)
    return rc.save_matches(project, _import(project, r, df, saved, strict=False), saved)


def replay(project: proj.Project, r: rc.Recipe) -> rc.ImportResult:
    """Rebuild a bridged dataset from its recipe and pinned file, with its saved match verdicts."""
    path = rc.pinned(project, rc.source_path(project, r), r.sha256, f"dataset {r.key}")
    df = read_table(path, r.format, r.file, r.sheet or None, r.dialect)
    return _import(project, r, df, rc.read_matches(project, r.key), strict=True)


def _import(project: proj.Project, r: rc.Recipe, df: pd.DataFrame, saved: dict, *, strict: bool) -> rc.ImportResult:
    """recipe._import with the crosswalk's old units as the match target and `_bridge` as the
    placing step; refuses a crosswalk rebuilt from a different file since the recipe was written."""
    o = r.options
    xw = read_crosswalk(project, o["crosswalk"])
    if xw.meta["sha256"] != o["crosswalk_sha256"]:
        raise IngestError(f"dataset {r.key}: crosswalk {o['crosswalk']} is now built from another file (SHA-256 "
                          f"{xw.meta['sha256']}, the recipe records {o['crosswalk_sha256']}); add the dataset again")
    return rc._import(project, r, df, saved, strict=strict, left_out=[], lu=old_units(project, o["crosswalk"], xw),
                      where=f"the old units of crosswalk {o['crosswalk']} ({xw.meta['file']})",
                      place=lambda out, checks: _bridge(project, r, xw, out, checks))


def _bridge(project: proj.Project, r: rc.Recipe, xw: Crosswalk, old: pd.DataFrame, checks: list[dict]) -> pd.DataFrame | None:
    """The old units' values (old: unit_id = old id, one column per value) on the frame's units."""
    o, level = r.options, xw.meta["level"]
    level_name = project.level_names.get(level, f"level {level}")
    unit_ids = list(m.read_level_units(project, level).names)
    pos = {u: n for n, u in enumerate(unit_ids)}
    unknown = sorted({x["unit_id"] for x in xw.rows if x["unit_id"] and x["unit_id"] not in pos})
    checks.append(_row("crosswalk_current", f"{_n(len(unknown), 'unit')} of crosswalk {xw.key} not in the frame"
                       + (f": {_listed(unknown)}" if unknown else ""),
                       f"the crosswalk was built on this frame's {level_name} units (anora rebuild rebuilds it)",
                       FAIL if unknown else PASS))
    if unknown:
        return None
    kind_of = xw.kind_of
    in_table = [str(u) for u in old["unit_id"]]
    kinds = Counter(kind_of[u] for u in in_table)
    nowhere = [u for u in in_table if kind_of[u] == "no-match"]
    checks.append(_row("kinds", f"the table's {_n(len(in_table), 'old unit')}: "
                       + ", ".join(f"{kinds[k]:,} {k}" for k in KINDS if kinds[k]),
                       f"as crosswalk {xw.key} classifies them (anora crosswalk show {xw.key})", PASS))
    sl = [f"{x['old_id']} in {x['unit_id']} ({x['share_of_old']:.4%} of it)" for x in xw.rows
          if x["kind"] == "sliver" and x["old_id"] in set(in_table)]
    checks.append(_row("slivers", f"{_n(len(sl), 'sliver')} of the table's old units dropped" + (f": {_listed(sl)}" if sl else ""),
                       f"pieces below {xw.meta['sliver_tolerance']:.2%} of both units' area are not used as weights",
                       PASS, "; ".join(sl)))
    # Parallel arrays over the pieces used as weights: uj frame index, so/sn shares, owner old id.
    used = [x for x in xw.rows if x["old_id"] and x["unit_id"] and x["kind"] != "sliver"]
    uj = np.array([pos[x["unit_id"]] for x in used], dtype=int)
    so = np.array([x["share_of_old"] for x in used], dtype=float)
    sn = np.array([x["share_of_new"] for x in used], dtype=float)
    owner = [x["old_id"] for x in used]
    n = len(unit_ids)
    if o["weights"] == "area":
        w_ext, q = so, sn
    else:
        label, pop = _population(project, o["weights"], unit_ids)
        q = pop[uj] * sn
        nopop = sorted({unit_ids[u] for u in uj[np.isnan(q)]})
        checks.append(_row("population", f"{_n(len(nopop), level_name + ' unit')} an old unit covers without a population"
                           + (f" in {label}" if not nopop else f" in {label}: {_listed(nopop)}"),
                           "population weights need every covered unit's population", FAIL if nopop else PASS))
        if nopop:
            return None
        tot = pd.Series(q).groupby(owner).sum()
        with np.errstate(invalid="ignore", divide="ignore"):
            w_ext = q / tot.reindex(owner).to_numpy()        # an old unit with no population: NaN, lands nowhere
    vals = old.set_index(old["unit_id"].astype(str))
    out = {"unit_id": pd.Series(unit_ids, dtype=object)}
    landed, valued = [], []
    for c in r.column_names:
        v = vals[c].reindex(owner).to_numpy(float)
        if c in o["extensive"]:
            bad = np.isnan(v) | np.isnan(w_ext)
            x = np.bincount(uj, weights=np.where(bad, 0.0, v * w_ext), minlength=n)
        else:
            bad = np.isnan(v)
            with np.errstate(invalid="ignore", divide="ignore"):
                x = np.bincount(uj, weights=np.where(bad, 0.0, v * q), minlength=n) / np.bincount(uj, weights=q, minlength=n)
        # A unit fed by any old unit without a value gets no value, rather than a partial sum.
        spoiled = np.bincount(uj[bad], minlength=n) > 0
        out[c] = np.where((np.bincount(uj, minlength=n) > 0) & ~spoiled, x, np.nan)
        valued.append(f"{c}: {int(np.isfinite(out[c]).sum()):,}")
        if c in o["extensive"]:
            total = float(np.nansum(vals[c].to_numpy(float)))
            landed.append((c, float(np.nansum(out[c])) / total if total else 1.0))
    ok = all(abs(s - 1) <= 1e-9 for _, s in landed)
    checks.append(_row("landed", "; ".join(f"{c}: {s:.4%} of the table's total lands on a {level_name}" for c, s in landed)
                       + (f"; {_n(len(nowhere), 'old unit')} on no {level_name}: {_listed(nowhere)}" if nowhere else "")
                       if landed else "no extensive column",
                       "what lies outside the frame, in slivers, or on a unit another old unit without a value "
                       "covers, lands nowhere", PASS if ok else WARN))
    checks.append(_row("received", f"{level_name} units with a value, of {n:,}: " + ", ".join(valued),
                       "a unit an old unit without a value covers has no value", PASS))
    return pd.DataFrame(out)
