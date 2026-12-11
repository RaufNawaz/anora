"""The table a code file works on: one row per unit of the file's level, written to build/code/<file's stem>.csv
before each run, and the lines at the top of the file that load it.

Columns: id, name, one per group (each coarser level, every level for hexagons; ids as text), then the variables:
every imported variable at the level, then the variables made by code in the order they were first kept, except

- a code-made variable numbered at or above the lowest number among the file's own (or the file's own at all), so a
  file never finds its own variable already made (Stata's `gen` would fail), can build on those made before it,
  and no two files can each need the other;
- a name the file made on its last run (anora.workbench.variables.made);
- a variable the plan blinds (anora.analysis.prereg.state, code-made ones whose owning file names one included).

Values are written as the generated code carries them inline (anora.codegen.data), so a conjecture file that loads
the table fits the logged estimates. The load lines sit between the comment lines `anora: table <unit>` and
`anora: end table`, which Anora owns and rewrites: Stata reads with asdouble (or values lose digits) and keeps id,
name and the groups as text; R and Python name the table `d`, as the generated code does.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path, PurePosixPath

from anora.workbench import COMMENT, WorkbenchError

CODE_BUILD = PurePosixPath("build") / "code"


def csv_rel(rel: str) -> str:
    """build/code/<stem>.csv, the table of the file rel (the path its load lines name, relative to the project)."""
    # shortcut: two files with one stem in different folders share a table path; each run rewrites it first, and
    # runs are queued one at a time, so this only matters for the export of two main files (whose stems differ).
    return (CODE_BUILD / (PurePosixPath(rel).stem + ".csv")).as_posix()


def groups(ctx, unit: str) -> list[str]:
    """The group columns of a unit's table, as the generated code orders them (anora.codegen.data.test_data)."""
    from anora.codegen.data import _js_sort_key, group_ok
    return sorted((g for g in ctx.groups if group_ok(ctx, g, unit)), key=_js_sort_key)[::-1]


def block(project_dir, rel: str, unit: str, lang: str, ctx=None) -> str:
    """The load lines of the file rel at unit, in lang, between the two marker comments."""
    if ctx is None:
        from anora.analysis.jobs import ContextCache
        ctx, _ = ContextCache(project_dir).get()
    if unit not in ctx.tables:
        raise WorkbenchError(f"no unit level {unit!r}; the levels are {', '.join(ctx.units)}")
    g, path, c = groups(ctx, unit), csv_rel(rel), COMMENT[lang]
    text = [f'{x} = "character"' for x in ["id", "name", *g]]
    load = {
        "stata": [(f'import delimited using "{path}", clear asdouble varnames(1) case(preserve) encoding("utf-8") '
                  f"stringcols({' '.join(str(i) for i in range(1, len(g) + 3))})")],
        "r": [f'd <- read.csv("{path}", colClasses = c({", ".join(text)}), encoding = "UTF-8")'],
        "python": ["import numpy as np", "import pandas as pd",
                   (f'd = pd.read_csv("{path}", dtype={{{", ".join(f"{x!r}: str" for x in ["id", "name", *g])}}}, '
                   'keep_default_na=False, na_values=[""], float_precision="round_trip", encoding="utf-8")')],
    }[lang]
    return "\n".join([f"{c} anora: table {unit}", (f"{c} The {ctx.unitn.get(unit, unit)} table, written by Anora "
                      "before each run; these lines are Anora's and are rewritten."), *load, f"{c} anora: end table"])


def _span(lines: list[str]) -> tuple[int, int] | None:
    """The first and last line index of the table lines, or None when the file has none."""
    start = next((i for i, x in enumerate(lines) if "anora: table " in x), None)
    end = None if start is None else next((i for i in range(start, len(lines)) if "anora: end table" in lines[i]), None)
    return None if end is None else (start, end)


def with_block(text: str, new: str) -> str:
    """text with its table lines replaced by new (or new put first when it has none)."""
    lines = text.split("\n")
    s = _span(lines)
    return new + "\n" + text if s is None else "\n".join([*lines[:s[0]], new, *lines[s[1] + 1:]])


def without_block(text: str) -> str:
    """text without its table lines (the body that add-to-main appends)."""
    lines = text.split("\n")
    s = _span(lines)
    return text if s is None else "\n".join([*lines[:s[0]], *lines[s[1] + 1:]]).lstrip("\n")


def columns(project_dir, ctx, rel: str, unit: str) -> list[str]:
    """The variables of the file rel's table at unit, in order (see the module's docstring)."""
    from anora.analysis import prereg as pr
    from anora.workbench import variables as wv
    t = ctx.tables[unit]
    code = wv.code_variables(project_dir)
    blinded = set(pr.state(project_dir)["blinded"])
    made = set(wv.made(project_dir).get(rel, []))
    below = min((r.options["number"] for r in code.values() if r.options.get("path") == rel), default=math.inf)
    imported = sorted(k for k in t.columns if k not in code and k != "composite" and k not in blinded)
    later = sorted((r.options["number"], k) for k, r in code.items()
                   if k in t.columns and k not in blinded and k not in made and r.options.get("path") != rel
                   and r.options["number"] < below)
    return imported + [k for _, k in later]


def write(project_dir, ctx, rel: str, unit: str, dest: Path | None = None, names: bool = True) -> dict:
    """Write the file rel's table at unit to build/code/<stem>.csv (or dest), unit names blanked when names is
    False. Returns {path, unit, ids, groups, columns}."""
    from anora.codegen.data import _num
    if unit not in ctx.tables:
        raise WorkbenchError(f"{rel}: no unit level {unit!r}; the levels are {', '.join(ctx.units)}")
    t, g = ctx.tables[unit], groups(ctx, unit)
    cols = columns(project_dir, ctx, rel, unit)
    gid = [ctx.group_of(x, unit) for x in g]
    out = Path(dest) if dest is not None else Path(project_dir) / csv_rel(rel)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "name", *g, *cols])
        for i, uid in enumerate(t.ids):
            w.writerow([uid, t.names[i] if names else "", *((x[i] or "") for x in gid),
                        *((_num(t.columns[k][i]) or "") for k in cols)])
    return {"path": out, "unit": unit, "ids": [str(x) for x in t.ids], "groups": g, "columns": cols}
