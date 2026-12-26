"""A dataset import, written down so it can be replayed, and its checks.

    recipes/<key>.toml          the source file (name, SHA-256, format, rows), how its keys are matched
                                (level, key column, by code or name, parent-name column) and each value
                                column with its codebook fields, empty when not given
    matches/<key>.tsv           source_key, source_parent, unit_id, unit_name, how, decided, by: one row
                                per distinct key (and parent) in the file; `how` is exact_code,
                                exact_name, confirmed, rejected, unmatched or ambiguous; `by` the author
                                (anora.author) who decided it ("" in a file written before it existed)
    matches/<key>.parents.json  a person's parent mappings (decision 18): [{source_parent, unit_id, rows,
                                decided, by}], each one keystroke: the file's parent value (as "West")
                                stands for that unit one level up for the source keys in `rows` (the
                                rows it turned exact, listed before it was made); absent when none
    checks/<key>.csv            the import's checks, in the frame checks' format
    build/layers/<key>.parquet  unit_id and the value columns, one row per matched unit; written only
                                when no check FAILs (and removed when one does)

`add_dataset` reads a file, pins it, matches it (replaying saved verdicts) and writes all four.

The other kinds (anora.ingest.points, .raster, .interpolate, .lines) have no matching step: their recipe
has `kind` in [source] and its options in a table named after the kind ([points], [raster],
[polygons], [lines]) in place of [match], no matches file, and a layer with a row for every unit of every
level and every hexagon (anora.ingest.layers). `replay` dispatches on the kind. A "bridged" table
(anora.ingest.crosswalk) is matched like a table, to the old units of a crosswalk, with a matches
file; its options are in [bridged].
`replay` re-imports from a recipe and its saved matches; a key the matches file does not list is a
FAIL ("new key"), so a rebuild never matches anything a person has not seen. `set_verdict` records a
person's confirmation or rejection of one row; `map_parent` maps one parent value for the rows it
turns exact (`parent_proposals` lists them first), and the mapping is replayed with the verdicts. A rejected row is the explicit exclusion: its values
are not used and it is listed in the checks. Two source rows landing on one unit is a FAIL; nothing is
ever summed or averaged.
"""
from __future__ import annotations

import csv
import json
import os
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from anora import fetch
from anora import project as proj
from anora.author import author
from anora.frame.checks import FAIL, PASS, _listed, _n, _row, any_failed, read_checks, write_checks
from anora.ingest import match as m
from anora.ingest.table import (
    DEFAULT_DIALECT,
    Dialect,
    IngestError,
    check_key,
    detect_format,
    dialect_of,
    key_strings,
    numeric_column,
    read_table,
    register_source,
    safe_filename,
    sheet_names,
)

MATCH_COLUMNS = ["source_key", "source_parent", "unit_id", "unit_name", "how", "decided", "by"]
TEXT_FIELDS = ("label", "unit", "direction", "year", "caveat")
# Written only once stated (as rate is), so a recipe written before they existed reads back unchanged:
# modelled (true: the value is estimated, not measured on the unit) and method (how it was made).
OPTIONAL_FIELDS = ("rate", "modelled", "method")
# "code": a variable kept from a run of a code file (anora.workbench.variables), rebuilt by running the file again.
KINDS = ("table", "points", "raster", "polygons", "bridged", "lines", "code")
CODEBOOK_FIELDS = ("label", "unit", "direction", "count", "population", "year", "native_level", "caveat")
RESERVED_KEYS = ("frame",)          # checks/frame.csv belongs to the frame

RECIPE_HEADER = (
    "# Anora dataset recipe: how this dataset is read and matched to the frame. Tracked in git;\n"
    "# `anora rebuild` replays it with the verdicts in matches/<key>.tsv. Codebook fields per column:\n"
    "# label, unit (of measure), direction, year, caveat (text, empty when not stated); count,\n"
    "# population, rate (true or false; rate: a rate or share, whose total means nothing) and\n"
    "# native_level (the level the value was really measured at) are left out until stated.\n"
    "# Nothing here is filled in by Anora.\n"
)


def _now() -> str:
    """The current UTC time, to the second, ISO 8601 (the `decided` stamp of a verdict)."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


# --------------------------------------------------------------------------- the recipe

@dataclass
class Recipe:
    """recipes/<key>.toml in memory. level, key_column, by and parent_column are a table's [match];
    the other kinds keep theirs in `options`, and level is None."""

    key: str
    file: str
    sha256: str
    format: str
    rows: int
    level: int | None
    key_column: str
    by: str
    parent_column: str = ""
    columns: list[dict] = field(default_factory=list)
    kind: str = "table"
    sheet: str = ""                     # an Excel sheet's name ("" for other formats)
    options: dict = field(default_factory=dict)     # the kind's own table ([points], [raster], [polygons])
    # A CSV's encoding, separator and decimal mark (anora.ingest.table.Dialect); written only when not the default.
    dialect: Dialect = DEFAULT_DIALECT

    @property
    def column_names(self) -> list[str]:
        """The value columns' names, in the recipe's order."""
        return [c["name"] for c in self.columns]

    def to_toml(self) -> dict:
        """The recipe as the dict proj.toml_dumps writes; None values are left out of the file."""
        source = {"file": self.file, "sha256": self.sha256, "format": self.format, "rows": self.rows,
                  "sheet": self.sheet or None, "kind": None if self.kind == "table" else self.kind,
                  **self.dialect.recipe_fields()}
        how = ({"match": {"level": self.level, "key_column": self.key_column, "by": self.by,
                          "parent_column": self.parent_column}} if self.kind == "table" else {self.kind: self.options})
        return {"source": source, **how,
                "columns": [{"name": c["name"], **{k: c.get(k) for k in CODEBOOK_FIELDS},
                             **{k: c.get(k) for k in OPTIONAL_FIELDS}} for c in self.columns]}


def codebook_entry(name: str, given: dict | None = None) -> dict:
    """A column's codebook: the given fields, text fields "" and the others None when not given."""
    given = given or {}
    out = {"name": name}
    for k in CODEBOOK_FIELDS:
        v = given.get(k)
        out[k] = ("" if v is None else str(v)) if k in TEXT_FIELDS else v
    for k in ("count", "population"):
        if out[k] is not None and not isinstance(out[k], bool):
            raise IngestError(f"column {name!r}: {k} must be true or false, not {out[k]!r}")
    # rate, modelled and method are keys only once stated, so a recipe written before they existed
    # reads back unchanged.
    for k in ("rate", "modelled"):
        if given.get(k) is not None:
            if not isinstance(given[k], bool):
                raise IngestError(f"column {name!r}: {k} must be true or false, not {given[k]!r}")
            out[k] = given[k]
    if given.get("method") is not None:
        out["method"] = str(given["method"])
    if out["native_level"] is not None and (isinstance(out["native_level"], bool)
                                            or not isinstance(out["native_level"], int)):
        raise IngestError(f"column {name!r}: native_level must be a level number, not {out['native_level']!r}")
    return out


def recipe_path(project: proj.Project, key: str) -> Path:
    """recipes/<key>.toml (tracked)."""
    return project.recipes_dir / f"{key}.toml"


def matches_path(project: proj.Project, key: str) -> Path:
    """matches/<key>.tsv (tracked)."""
    return project.matches_dir / f"{key}.tsv"


def parents_path(project: proj.Project, key: str) -> Path:
    """matches/<key>.parents.json (tracked): the dataset's parent mappings, beside its verdicts."""
    return project.matches_dir / f"{key}.parents.json"


def checks_path(project: proj.Project, key: str) -> Path:
    """checks/<key>.csv, beside the frame's checks/frame.csv."""
    return project.checks_path.parent / f"{key}.csv"


def layer_path(project: proj.Project, key: str) -> Path:
    """build/layers/<key>.parquet (rebuilt, never tracked)."""
    return project.layers_dir / f"{key}.parquet"


def source_path(project: proj.Project, recipe: Recipe) -> Path:
    """The dataset's pinned file: build/sources/datasets/<key>/<file>."""
    return project.datasets_dir / recipe.key / recipe.file


def role_path(project: proj.Project, recipe: Recipe, role: str) -> Path:
    """A dataset's second file (polygons, weights), as register_source(role=...) keeps it."""
    return project.datasets_dir / recipe.key / role / recipe.options[f"{role}_file"]


def pinned(project: proj.Project, path: Path, sha256: str, what: str) -> Path:
    """`path`, checked to be present with the recorded SHA-256 (IngestError otherwise)."""
    if not path.is_file():
        raise IngestError(f"{what}: {project.relative(path)} is missing; add the file again with "
                          f"`anora data add` (its SHA-256 must be {sha256})")
    digest = fetch.sha256_file(path)
    if digest != sha256:
        raise IngestError(f"{what}: {project.relative(path)} has SHA-256 {digest}, the recipe records "
                          f"{sha256}; the recipe is pinned to the recorded file")
    return path


def write_recipe(project: proj.Project, r: Recipe) -> Path:
    """Write recipes/<key>.toml, with RECIPE_HEADER explaining it to whoever opens it."""
    return proj.write_text(recipe_path(project, r.key), RECIPE_HEADER + "\n" + proj.toml_dumps(r.to_toml()))


def read_recipe(project: proj.Project, key: str) -> Recipe:
    """recipes/<key>.toml as a Recipe; IngestError naming the file when missing or malformed."""
    path = recipe_path(project, check_key(key))
    if not path.is_file():
        have = list_keys(project)
        raise IngestError(f"no dataset {key!r} in this project (no {project.relative(path)}); "
                          + (f"the datasets are {', '.join(have)}" if have else "there are no datasets yet"))
    try:
        with path.open("rb") as f:
            d = tomllib.load(f)
        s = d["source"]
        kind = str(s.get("kind", "table"))
        if kind not in KINDS:
            raise ValueError(f"kind {kind!r} is not one of {', '.join(KINDS)}")
        common = {"key": key, "file": safe_filename(s["file"]), "sha256": str(s["sha256"]),
                  "format": str(s["format"]), "rows": int(s.get("rows", 0)), "sheet": str(s.get("sheet", "")),
                  "kind": kind, "columns": [codebook_entry(str(c["name"]), c) for c in d.get("columns", [])],
                  "dialect": dialect_of(s.get("encoding"), s.get("delimiter"), s.get("decimal"))}
        if kind != "table":
            o = dict(d[kind])
            return Recipe(level=None, key_column=str(o.get("key_column", "")), by=str(o.get("by", "")),
                          parent_column=str(o.get("parent_column", "")), options=o, **common)
        mt = d["match"]
        return Recipe(level=int(mt["level"]), key_column=str(mt["key_column"]), by=str(mt["by"]),
                      parent_column=str(mt.get("parent_column", "")), **common)
    except (tomllib.TOMLDecodeError, KeyError, TypeError, ValueError) as e:
        raise IngestError(f"{path} is not a valid recipe: {e!r}") from e


def list_keys(project: proj.Project) -> list[str]:
    """Every dataset key in the project (one per recipes/<key>.toml), sorted."""
    return sorted(p.stem for p in project.recipes_dir.glob("*.toml")) if project.recipes_dir.is_dir() else []


# --------------------------------------------------------------------------- matches/<key>.tsv

def read_matches(project: proj.Project, key: str) -> dict[tuple[str, str], dict]:
    """matches/<key>.tsv keyed by (source_key, source_parent); {} when there is no file yet."""
    path = matches_path(project, key)
    if not path.is_file():
        return {}
    with path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    # A file written before `by` existed has every column but it: read as by "".
    if not rows or rows[0] not in (MATCH_COLUMNS, MATCH_COLUMNS[:-1]):
        raise IngestError(f"{path}: the header must be {MATCH_COLUMNS}; it is {rows[0] if rows else []}")
    head = rows[0]
    out = {}
    for i, r in enumerate(rows[1:], start=2):
        if len(r) != len(head) or r[4] not in m.HOW:   # r[4]: the `how` column of MATCH_COLUMNS
            raise IngestError(f"{path} line {i}: expected {len(head)} fields with `how` one of "
                              f"{', '.join(m.HOW)}")
        d = {"by": "", **dict(zip(head, r, strict=True))}
        out[(d["source_key"], d["source_parent"])] = d
    return out


def write_matches(project: proj.Project, key: str, rows: list[dict]) -> Path:
    """Write matches/<key>.tsv sorted by key and parent, so a re-run gives the same bytes (clean diffs)."""
    path = matches_path(project, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(MATCH_COLUMNS)
        for r in sorted(rows, key=lambda r: (r["source_key"], r["source_parent"])):
            w.writerow([r.get(c, "") for c in MATCH_COLUMNS])
    return path


# --------------------------------------------------------------------------- importing

@dataclass
class ImportResult:
    """What an import or replay produced: its match rows, its checks and the layer it wrote (if any)."""

    recipe: Recipe
    rows: list[dict]                 # one per distinct (key, parent): match_one's dict
    checks: list[dict]
    layer: Path | None               # written when no check FAILed
    left_out: list[str] = field(default_factory=list)   # columns with no number, not imported
    dropped: list[dict] = field(default_factory=list)   # saved verdicts whose key left the file

    @property
    def failed(self) -> bool:
        """True when any check FAILed (no layer was written)."""
        return any_failed(self.checks)

    @property
    def unresolved(self) -> list[dict]:
        """The match rows a person still has to confirm or reject (unmatched or ambiguous)."""
        return [r for r in self.rows if r["how"] in ("unmatched", "ambiguous")]


def _pairs(df: pd.DataFrame, r: Recipe) -> list[tuple[str, str] | None]:
    """Each row's (key, parent) as text; None for a row with a blank key."""
    keys = key_strings(df[r.key_column])
    parents = key_strings(df[r.parent_column]) if r.parent_column else [""] * len(keys)
    return [None if k is None else (k, p or "") for k, p in zip(keys, parents, strict=True)]


def _key_text(row: dict) -> str:
    """A match row's key as the checks name it: "'Lahore' (Punjab)" when it has a parent."""
    return repr(row["source_key"]) + (f" ({row['source_parent']})" if row["source_parent"] else "")


def _import(project: proj.Project, r: Recipe, df: pd.DataFrame, saved: dict, *, strict: bool,
            left_out: list[str], lu: m.LevelUnits | None = None, where: str = "", place=None) -> ImportResult:
    """Match and write the layer. `lu`, `where` (what the keys are matched to, for the checks) and
    `place` (old-unit values -> the layer, adding its checks; None when it cannot) are a bridged
    import's: the keys are matched to a crosswalk's old units, then moved onto the frame's."""
    level_name = project.level_names.get(r.level, f"level {r.level}")
    where = where or f"{level_name} (level {r.level})"
    lu = lu or m.read_level_units(project, r.level)
    if place is not None:
        level_name = "old unit"
    pairs = _pairs(df, r)
    present = [p for p in pairs if p is not None]
    mapped = mapped_pairs(project, r.key) if place is None else {}
    rows = m.match_keys(lu, present, r.by, saved, mapped)
    checks = [_row("rows_read", f"{_n(len(df), 'row')} read from {r.file}", f"SHA-256 {r.sha256}", PASS)]

    blank = [i + 1 for i, p in enumerate(pairs) if p is None]
    checks.append(_row("keys", f"{_n(len(blank), 'row')} without a key in {r.key_column!r}"
                       + (f": rows {_listed([str(i) for i in blank])}" if blank else ""),
                       "every row has a key (rows numbered from 1, the header not counted)",
                       FAIL if blank else PASS, " ".join(map(str, blank))))

    values, bad = {}, []
    for c in r.column_names:
        values[c], cells = numeric_column(df[c], r.dialect.decimal)
        bad += [f"{c!r} row {i} {t!r}" for i, t in cells]
    checks.append(_row("values", f"{_n(len(bad), 'cell')} not a number" + (f": {_listed(bad)}" if bad else "")
                       + (f"; left out, no number in them: {', '.join(left_out)}" if left_out else ""),
                       f"columns {', '.join(r.column_names)}; empty, NA and . are missing values",
                       FAIL if bad else PASS, "; ".join(bad)))

    how = Counter(x["how"] for x in rows)
    via = sum(1 for x in rows if x.get("parent_map") and x["how"] == "exact_name")
    checks.append(_row("matched_exact", f"{_n(how['exact_code'] + how['exact_name'], 'key')} matched exactly "
                       f"({how['exact_code']:,} by code, {how['exact_name']:,} by name"
                       + (f"; {via:,} by name under a parent mapped by a person" if via else "") + ")",
                       f"{_n(len(rows), 'distinct key')}; by {r.by}, {where}", PASS))
    checks.append(_row("confirmed", f"{_n(how['confirmed'], 'key')} confirmed by a person",
                       "each confirmed one by one; saved in " + project.relative(matches_path(project, r.key)), PASS))
    rejected = [_key_text(x) for x in rows if x["how"] == "rejected"]
    checks.append(_row("excluded", f"{_n(len(rejected), 'key')} rejected by a person and left out"
                       + (f": {_listed(rejected)}" if rejected else ""), "rejected keys are not used", PASS,
                       "; ".join(rejected)))
    for name, kind, ref in (("unmatched", "unmatched", "confirm a unit or reject each key"),
                            ("ambiguous", "ambiguous", ("a name several units carry: confirm one, or give a "
                                                        "parent-name column"))):
        bad_rows = [_key_text(x) for x in rows if x["how"] == kind]
        checks.append(_row(name, f"{_n(len(bad_rows), 'key')} {kind}" + (f": {_listed(bad_rows)}" if bad_rows else ""),
                           ref, FAIL if bad_rows else PASS, "; ".join(bad_rows)))
    if strict:
        new = [_key_text({"source_key": k, "source_parent": p}) for k, p in dict.fromkeys(present)
               if (k, p) not in saved]
        checks.append(_row("new_keys", f"{_n(len(new), 'key')} not in the saved matches"
                           + (f": {_listed(new)}" if new else ""),
                           "a rebuild only uses keys a person has seen; `anora data add` matches new ones",
                           FAIL if new else PASS, "; ".join(new)))
        # A key no person has seen is not placed, even if it would match exactly.
        rows = [x if (x["source_key"], x["source_parent"]) in saved else {**x, "how": "unmatched", "unit_id": ""}
                for x in rows]

    unit_of = {(x["source_key"], x["source_parent"]): x["unit_id"] for x in rows if x["how"] in m.MATCHED}
    on_unit: dict[str, list[int]] = {}
    for i, p in enumerate(pairs):
        if p is not None and p in unit_of:
            on_unit.setdefault(unit_of[p], []).append(i)
    twice = {u: idx for u, idx in on_unit.items() if len(idx) > 1}
    twice_text = [f"{lu.names.get(u, '')} ({u}): rows {', '.join(str(i + 1) for i in idx)}" for u, idx in twice.items()]
    checks.append(_row("one_row_per_unit", f"{_n(len(twice), 'unit')} with two or more source rows"
                       + (f": {_listed(twice_text)}" if twice else ""),
                       "rows on one unit are never summed", FAIL if twice else PASS, "; ".join(twice_text)))
    checks.append(_row("coverage", f"{len(on_unit):,} of {_n(len(lu.names), level_name)} have a row",
                       "units without a row have no value (shown as no data)", PASS))

    lp = layer_path(project, r.key)
    out = None
    if not any_failed(checks):
        order = sorted(on_unit, key=lambda u: on_unit[u][0])   # units in the order of their row in the file
        idx = [on_unit[u][0] for u in order]
        out = pd.DataFrame({"unit_id": pd.Series(order, dtype=object),
                            **{c: values[c].iloc[idx].to_numpy() for c in r.column_names}})
        if place is not None:
            out = place(out, checks)
    if out is None or any_failed(checks):
        lp.unlink(missing_ok=True)
        layer = None
    else:
        lp.parent.mkdir(parents=True, exist_ok=True)
        tmp = lp.with_name(lp.name + ".part")
        out.to_parquet(tmp, index=False)
        os.replace(tmp, lp)
        layer = lp
    write_checks(checks, checks_path(project, r.key))
    return ImportResult(recipe=r, rows=rows, checks=checks, layer=layer, left_out=left_out)


def _has_number(series: pd.Series, decimal: str = ".") -> bool:
    """True when at least one cell of the column reads as a number."""
    v, _ = numeric_column(series, decimal)
    return bool(v.notna().any())


def reading(project: proj.Project, key: str, path, fmt: str, encoding=None, delimiter=None, decimal=None) -> Dialect:
    """The dialect to read a CSV in: the one asked for; when none is asked and the file is the one dataset `key`'s
    recipe pins (a review, a re-add), the recipe's; otherwise the default. Any other format: the default, and
    IngestError when a reading is asked for (it would be ignored)."""
    if fmt != "csv":
        if any(v not in (None, "") for v in (encoding, delimiter, decimal)):
            raise IngestError(f"{Path(path).name} is {fmt}, not a CSV: an encoding, separator or decimal mark is read "
                              f"only for a CSV")
        return DEFAULT_DIALECT
    if encoding is None and delimiter is None and decimal is None and recipe_path(project, key).is_file():
        old = read_recipe(project, key)
        if old.format == "csv" and old.sha256 == fetch.sha256_file(path):
            return old.dialect
    return dialect_of(encoding, delimiter, decimal)


def add_dataset(project: proj.Project, path, *, key: str, level: int, key_column: str, by: str,
                parent_column: str = "", columns: list | None = None, filename: str | None = None,
                sheet: str | None = None, encoding: str | None = None, delimiter: str | None = None,
                decimal: str | None = None) -> ImportResult:
    """Read `path`, pin it as dataset `key`, match it at `level` (replaying the saved verdicts) and
    write the recipe, matches, checks and, when nothing FAILs, the layer. `sheet`: an Excel sheet
    (None: the first). `encoding`, `delimiter`, `decimal`: a CSV's reading (`reading`; recorded in the
    recipe when not the default).

    `columns`: names, or dicts {"name": ..., codebook fields}; None takes every column other than the
    key and parent columns that holds at least one number (the others are reported as left out).
    Raises IngestError for a bad argument or an unreadable file; nothing is written then.
    """
    check_key(key)
    if key in RESERVED_KEYS:
        raise IngestError(f"dataset key {key!r} is reserved; choose another with --name")
    if by not in ("code", "name"):
        raise IngestError(f"by must be 'code' or 'name', not {by!r}")
    name = safe_filename(filename or Path(path).name)
    fmt = detect_format(name)
    dialect = reading(project, key, path, fmt, encoding, delimiter, decimal)
    df = read_table(path, fmt, name, sheet, dialect)
    have = [str(c) for c in df.columns]
    for what, col in (("key", key_column), ("parent", parent_column)):
        if col and col not in have:
            raise IngestError(f"{name} has no {what} column {col!r}; its columns are {', '.join(have)}")
    given = [c if isinstance(c, dict) else {"name": str(c)} for c in (columns or [])]
    missing = [c["name"] for c in given if c["name"] not in have]
    if missing:
        raise IngestError(f"{name} has no column {', '.join(map(repr, missing))}; its columns are {', '.join(have)}")
    left_out: list[str] = []
    if not given:
        rest = [c for c in have if c not in (key_column, parent_column)]
        given = [{"name": c} for c in rest if _has_number(df[c], dialect.decimal)]
        left_out = [c for c in rest if c not in {g["name"] for g in given}]
    if not given:
        raise IngestError(f"{name}: no column other than the key holds a number; name the value columns with --columns")
    if any(c["name"] in (key_column, parent_column) for c in given):
        raise IngestError("a value column cannot also be the key or parent column")
    old = {c["name"]: c for c in read_recipe(project, key).columns} if recipe_path(project, key).is_file() else {}
    cols = [codebook_entry(c["name"], {**old.get(c["name"], {}), **{k: v for k, v in c.items() if v is not None}})
            for c in given]
    m.read_level_units(project, int(level))          # the level exists, before anything is written
    src = register_source(project, key, path, name)
    r = Recipe(key=key, file=name, sha256=src.sha256, format=fmt, rows=len(df), level=int(level),
               key_column=key_column, by=by, parent_column=parent_column or "", columns=cols,
               sheet=(sheet or sheet_names(path, name)[0]) if fmt == "xlsx" else "", dialect=dialect)
    write_recipe(project, r)
    saved = read_matches(project, key)
    res = _import(project, r, df, saved, strict=False, left_out=left_out)
    return save_matches(project, res, saved)


def save_matches(project: proj.Project, res: ImportResult, saved: dict) -> ImportResult:
    """Write an add's match rows to matches/<key>.tsv, keeping a verdict's date and author while it
    stands, and list the saved verdicts whose key left the file in res.dropped."""
    now, who = _now(), author(project.folder)
    for x in res.rows:
        prev = saved.get((x["source_key"], x["source_parent"]))
        same = prev is not None and prev["how"] == x["how"] and prev["unit_id"] == x["unit_id"]
        decided = x["how"] in m.MATCHED or x["how"] == "rejected"
        x["decided"] = prev["decided"] if same else (now if decided else "")
        x["by"] = prev["by"] if same else (who if decided else "")
    write_matches(project, res.recipe.key, res.rows)
    seen = {(x["source_key"], x["source_parent"]) for x in res.rows}
    res.dropped = [v for k, v in saved.items() if k not in seen and v["how"] in m.VERDICTS]
    return res


def replay(project: proj.Project, key: str) -> ImportResult:
    """Re-import dataset `key` from its recipe and saved matches (see the module's docstring).
    Raises IngestError when the pinned file is missing or its SHA-256 differs from the recipe's."""
    r = read_recipe(project, key)
    if r.kind == "code":
        raise IngestError(f"dataset {key} is made by {r.options.get('path')}; `anora rebuild` runs that file again")
    if r.kind != "table":
        import importlib
        module = {"points": "points", "raster": "raster", "polygons": "interpolate", "bridged": "crosswalk",
                  "lines": "lines"}[r.kind]
        return importlib.import_module(f"anora.ingest.{module}").replay(project, r)
    path = pinned(project, source_path(project, r), r.sha256, f"dataset {key}")
    df = read_table(path, r.format, r.file, r.sheet or None, r.dialect)
    return _import(project, r, df, read_matches(project, key), strict=True, left_out=[])


def set_verdict(project: proj.Project, key: str, source_key: str, unit_id: str | None,
                parent: str | None = None) -> tuple[dict, int]:
    """Record a person's verdict on one source row in matches/<key>.tsv: confirmed as `unit_id`, or
    rejected when `unit_id` is None. Returns (the row, how many rows are still unresolved)."""
    r = read_recipe(project, key)
    saved = read_matches(project, key)
    hits = [k for k in saved if k[0] == source_key and (parent is None or k[1] == parent)]
    if not hits:
        raise IngestError(f"dataset {key}: no source key {source_key!r}"
                          + (f" with parent {parent!r}" if parent is not None else "")
                          + f" in {project.relative(matches_path(project, key))}; `anora data add` lists the keys")
    if len(hits) > 1:
        raise IngestError(f"dataset {key}: {source_key!r} appears under {len(hits)} parents "
                          f"({', '.join(repr(p) for _, p in hits)}); name one with --parent")
    row = dict(saved[hits[0]])
    if unit_id is None:
        row.update(how="rejected", unit_id="", unit_name="")
    elif r.kind == "bridged":
        from anora.ingest.crosswalk import old_units
        lu = old_units(project, r.options["crosswalk"])
        if unit_id not in lu.names:
            raise IngestError(f"no old unit {unit_id!r} in crosswalk {r.options['crosswalk']}")
        row.update(how="confirmed", unit_id=unit_id, unit_name=lu.names[unit_id])
    else:
        lu = m.read_level_units(project, r.level)
        if unit_id not in lu.names:
            raise IngestError(f"no unit {unit_id!r} at level {r.level} ({project.level_names.get(r.level, '')})")
        row.update(how="confirmed", unit_id=unit_id, unit_name=lu.names[unit_id])
    row["decided"], row["by"] = _now(), author(project.folder)
    saved[hits[0]] = row
    write_matches(project, key, list(saved.values()))
    return row, sum(1 for v in saved.values() if v["how"] in ("unmatched", "ambiguous"))


# --------------------------------------------------------------------------- parent mappings (decision 18)

def read_parent_maps(project: proj.Project, key: str) -> list[dict]:
    """matches/<key>.parents.json: the parent mappings, sorted by parent value and date; [] when none."""
    path = parents_path(project, key)
    if not path.is_file():
        return []
    try:
        maps = json.loads(path.read_text(encoding="utf-8"))
        return [{"source_parent": str(v["source_parent"]), "unit_id": str(v["unit_id"]),
                 "rows": [str(x) for x in v["rows"]], "decided": str(v.get("decided", "")),
                 "by": str(v.get("by", ""))} for v in maps]
    except (ValueError, KeyError, TypeError) as e:
        raise IngestError(f"{path} is not a valid parent-mapping file: {e!r}") from e


def write_parent_maps(project: proj.Project, key: str, maps: list[dict]) -> Path | None:
    """Write matches/<key>.parents.json sorted (clean diffs); remove it when no mapping is left."""
    path = parents_path(project, key)
    if not maps:
        path.unlink(missing_ok=True)
        return None
    maps = sorted(maps, key=lambda v: (v["source_parent"], v["decided"], v["rows"]))
    return proj.write_text(path, json.dumps(maps, ensure_ascii=False, indent=2) + "\n")


def mapped_pairs(project: proj.Project, key: str) -> dict[tuple[str, str], str]:
    """(source_key, source_parent) -> the unit a person mapped that parent value to, for each row a
    mapping listed: a row the mapping did not list (a key new to the file) is not decided by it."""
    return {(k, v["source_parent"]): v["unit_id"] for v in read_parent_maps(project, key) for k in v["rows"]}


def _mappable(project: proj.Project, key: str) -> tuple[Recipe, m.LevelUnits]:
    """The recipe and level units of a table matched by name with a parent column; IngestError otherwise."""
    r = read_recipe(project, key)
    if r.kind != "table" or r.by != "name" or not r.parent_column or not r.level:
        raise IngestError(f"dataset {key}: only a table matched by name with a parent-name column, below "
                          "level 0, has parent values to map")
    return r, m.read_level_units(project, r.level)


def parent_proposals(project: proj.Project, key: str) -> list[dict]:
    """Each parent value of the file that names no unit one level up and still has keys to decide:
    {source_parent, rows (its keys to decide), mapped (the unit it is mapped to, or ""), choices}. A
    choice is a unit one level up under which at least one of those keys is an exact name, with the
    keys a mapping to it would turn exact ("turns_exact"), most first. Nothing is recorded or guessed:
    a person maps one value with `map_parent`; an empty `choices` has no unit to map it to."""
    try:
        _, lu = _mappable(project, key)
    except IngestError:
        return []
    saved = read_matches(project, key)
    mapped = {v["source_parent"]: v["unit_id"] for v in read_parent_maps(project, key)}
    waiting: dict[str, list[str]] = {}
    for (k, p), v in sorted(saved.items()):
        if p and v["how"] in ("unmatched", "ambiguous") and not m.known_parent(lu, p):
            waiting.setdefault(p, []).append(k)
    out = []
    for p, keys in waiting.items():
        pids = {lu.parent_ids.get(u, "") for k in keys for u in lu.by_name.get(m.normalise(k), [])} - {""}
        if p in mapped:
            pids &= {mapped[p]}
        choices = []
        for pid in sorted(pids):
            turns = [k for k in keys if m.match_one(lu, k, p, "name", None, pid)["how"] == "exact_name"]
            if turns:
                choices.append({"unit_id": pid, "name": lu.parent_units.get(pid, ""), "turns_exact": turns})
        choices.sort(key=lambda c: -len(c["turns_exact"]))
        out.append({"source_parent": p, "rows": keys, "mapped": mapped.get(p, ""), "choices": choices})
    return out


def map_parent(project: proj.Project, key: str, source_parent: str, unit_id: str) -> tuple[dict, list[dict], int]:
    """Record a person's mapping of the file's parent value `source_parent` to `unit_id` (one level
    up), one verdict with its author and the rows it turned exact (those `parent_proposals` listed),
    and save those rows in matches/<key>.tsv. Returns (the verdict, the rows, how many keys are still
    unresolved). IngestError when the value names a unit already, the unit is not one, it is mapped to
    another unit, or the mapping turns no key exact."""
    r, lu = _mappable(project, key)
    up = project.level_names.get(r.level - 1, f"level {r.level - 1}")
    if unit_id not in lu.parent_units:
        raise IngestError(f"no unit {unit_id!r} at level {r.level - 1} ({up})")
    if m.known_parent(lu, source_parent):
        raise IngestError(f"{source_parent!r} is already a {up} in the frame; there is nothing to map")
    maps = read_parent_maps(project, key)
    other = {v["unit_id"] for v in maps if v["source_parent"] == source_parent} - {unit_id}
    if other:
        raise IngestError(f"{source_parent!r} is mapped to {lu.parent_units.get(min(other), min(other))} "
                          f"({min(other)}); undo that mapping first")
    saved = read_matches(project, key)
    turned = [x for (k, p), v in sorted(saved.items()) if p == source_parent and v["how"] in ("unmatched", "ambiguous")
              for x in [m.match_one(lu, k, p, "name", None, unit_id)] if x["how"] == "exact_name"]
    if not turned:
        raise IngestError(f"mapping {source_parent!r} to {lu.parent_units[unit_id]} turns no key exact; "
                          "decide its keys one by one")
    now, who = _now(), author(project.folder)
    verdict = {"source_parent": source_parent, "unit_id": unit_id, "rows": [x["source_key"] for x in turned],
               "decided": now, "by": who}
    write_parent_maps(project, key, [*maps, verdict])        # first: a rebuild then replays it either way
    for x in turned:
        x.update(decided=now, by=who)
        saved[(x["source_key"], x["source_parent"])] = {c: x.get(c, "") for c in MATCH_COLUMNS}
    write_matches(project, key, list(saved.values()))
    return verdict, turned, sum(1 for v in saved.values() if v["how"] in ("unmatched", "ambiguous"))


def unmap_parent(project: proj.Project, key: str, source_parent: str) -> list[dict]:
    """Undo every mapping of `source_parent`: the rows they decided (still matched by name, not since
    confirmed or rejected one by one) are to decide again. Returns those rows as matched now, with
    their suggestions."""
    _, lu = _mappable(project, key)
    maps = read_parent_maps(project, key)
    gone = {k for v in maps if v["source_parent"] == source_parent for k in v["rows"]}
    if not gone:
        raise IngestError(f"dataset {key}: no mapping of the parent value {source_parent!r}")
    write_parent_maps(project, key, [v for v in maps if v["source_parent"] != source_parent])
    saved = read_matches(project, key)
    back = []
    for k in sorted(gone):
        v = saved.get((k, source_parent))
        if v is not None and v["how"] == "exact_name":
            v.update(how="unmatched", unit_id="", unit_name="", decided="", by="")
            back.append(m.match_one(lu, k, source_parent, "name"))
    write_matches(project, key, list(saved.values()))
    return back


# --------------------------------------------------------------------------- the codebook edited (PLAN_1_0 0.3)

EDITABLE = (*CODEBOOK_FIELDS, *OPTIONAL_FIELDS)
FLAGS = ("count", "population", "rate", "modelled")


def edit_codebook(project: proj.Project, key: str, column: str, changes: dict) -> tuple[dict, bool]:
    """Change the codebook fields `changes` of `column` in recipes/<key>.toml: (the entry, whether it changed).
    None clears a field (text to "", rate, modelled and method left out). Nothing is written when nothing changes,
    and an edit back restores the recipe's bytes. The recipe is the record: the data id of a logged test that read
    the dataset names its bytes, so the test shows as run on data changed since (never rewritten). Refused
    (IngestError, nothing written): an unknown column or field, a value of the wrong type, a direction Anora does not
    read, a level the project does not have, modelled without a method, and the flags an importer sets (modelled and
    method for every kind but a table; count for points)."""
    from anora.analysis.context import _GOOD
    r = read_recipe(project, key)
    at = next((i for i, c in enumerate(r.columns) if c["name"] == column), None)
    if at is None:
        raise IngestError(f"no column {column!r} in dataset {key}; its columns are {', '.join(r.column_names)}")
    given = dict(r.columns[at])
    for k, v in changes.items():
        if k not in EDITABLE:
            raise IngestError(f"{k} is not a codebook field; the fields are {', '.join(EDITABLE)}")
        set_by = (r.kind != "table" and k in ("modelled", "method")) or (r.kind == "points" and k == "count")
        if set_by and v != given.get(k):
            raise IngestError(f"column {column!r}: {k} is set by the {r.kind} import (its method says how it was "
                              f"made); add the file again to change it")
        if k in FLAGS and v is not None and not isinstance(v, bool):
            raise IngestError(f"column {column!r}: {k} must be true or false, not {v!r}")
        if k == "direction" and v and str(v).strip().lower() not in _GOOD:
            raise IngestError(f"column {column!r}: direction must be higher is better, lower is better or empty, "
                              f"not {v!r}")
        if k == "native_level" and v is not None:
            if isinstance(v, bool) or not isinstance(v, int):
                raise IngestError(f"column {column!r}: native_level must be a level number, not {v!r}")
            if v not in project.level_names:
                raise IngestError(f"column {column!r}: no level {v} in this project; the levels are "
                                  + ", ".join(f"{n} ({name})" for n, name in sorted(project.level_names.items())))
        if (k in TEXT_FIELDS or k == "method") and v is not None and not isinstance(v, str):
            raise IngestError(f"column {column!r}: {k} must be text, not {v!r}")
        if v is None and k in OPTIONAL_FIELDS:
            given.pop(k, None)
        else:
            given[k] = ("" if v is None else v.strip()) if k in TEXT_FIELDS or k == "method" else v
    if given.get("modelled") is True and not str(given.get("method") or "").strip():
        raise IngestError(f"column {column!r}: modelled = true must say how it was made: give the method")
    entry = codebook_entry(column, given)
    if entry == r.columns[at]:
        return entry, False
    r.columns[at] = entry
    write_recipe(project, r)
    return entry, True


def describe(project: proj.Project, key: str) -> dict:
    """A recipe, its match counts, its checks (None before the first import), whether its layer
    exists and its row of recipes/retired.tsv (anora.ingest.remove; None): what `anora data list` and GET
    /api/datasets show."""
    from anora.ingest.remove import retired
    r = read_recipe(project, key)
    saved = read_matches(project, key)
    cp = checks_path(project, key)
    checks = read_checks(cp) if cp.is_file() else None
    t = r.to_toml()
    how = t["match"] if r.kind == "table" else {"level": None, "options": r.options}
    return {**t["source"], "kind": r.kind, "key": key, **how, "columns": r.columns,
            "matches": dict(Counter(v["how"] for v in saved.values())),
            "unresolved": sum(1 for v in saved.values() if v["how"] in ("unmatched", "ambiguous")),
            "checks": checks, "failed": any_failed(checks) if checks else None,
            "layer": layer_path(project, key).is_file(), "retired": retired(project).get(key)}
