"""A project's replication package: one folder that reproduces every logged estimate without Anora.

    <out>/
      MANIFEST.sha256                 every other file's SHA-256 (`sha256sum -c MANIFEST.sha256`; anora.export.verify)
      verify_package.py               checks the package with any Python 3 and nothing installed: the manifest, the
                                      log's chain, the Python scripts where pandas is (anora.export.verify_package)
      README.md                       the AEA / REStud template's sections: data availability per
                                      source, computational requirements, programs, results
      data/units_level_<n>.csv        unit_id, name, parent_id, area_km2 of every unit at level n
                                      (unit_id, parent_id only when the boundaries may not be redistributed)
      data/boundaries.gpkg            one layer per level, EPSG:4326, and data/project_crs.prj (the
                                      project's CRS as WKT): only when the boundaries may be redistributed
      data/layers/<key>.csv           each imported dataset's layer: unit_id and its value columns
      data/codebook.csv               one row per value column, from the recipes
      data/matches/<key>.tsv          each dataset's match verdicts; data/recipes/<key>.toml its recipe
      code/stata|r|python/            test_<id>.do|.R|.py for every logged test that can be regenerated
                                      (the generators of anora.codegen: data inline, Anora's estimates at
                                      the end) and run_all.do|.R|.py, which runs them in log order
      results/log.csv|.md|.json       the analysis log with each hypothesis' Benjamini-Hochberg p
      results/log.jsonl               analyses/log.jsonl copied byte for byte (the hash chain), and
      results/verify_log.py           its checker (anora.analysis.verify_log; Python standard library only)
      results/runs/<id>_<lang>.json   the runs made on the exporting machine (analyses/runs), if any
      paper/                          the "what was tried" appendix (.md, .tex, .docx), the methods
                                      paragraph (.md, .tex), numbers.tex and numbers.csv (anora.paper),
                                      and plan_report.md/.tex when the project has a plan
      paper/rounds_report.md|.tex     the response table of the referee rounds, when there are any
      paper/labels.toml               the project's paper/labels.toml byte for byte (the table composer's row
                                      labels, term order and rows left out), when it has one
      results/plan.toml               analyses/plan.toml byte for byte, and results/plan_report.md, the
                                      deviations report (anora.analysis.prereg), when there is a plan

Nothing under build/sources/ is copied: a raw file is described (URL, SHA-256, licence) and, when its
licence forbids redistribution, the README says how to fetch it and verify it (a file with no URL, such
as local boundaries, is said to have an origin not recorded, supplied by the project's user). Nothing is
filled in: a field the project does not record is left blank in the files and named "not recorded"
in the README. Text files are UTF-8 with LF line endings.
"""
from __future__ import annotations

import csv
import importlib.metadata
import io
import json
import math
import platform
import re
import shutil
import subprocess
import tempfile
import tomllib
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

import pandas as pd

from anora import __version__, paper
from anora import project as proj
from anora.analysis import jobs as jb
from anora.analysis import prereg, rounds, verify_log
from anora.analysis.context import _id
from anora.analysis.log import LOG, _plain, read_log
from anora.codegen.python import python_code
from anora.codegen.r import r_code
from anora.codegen.stata import stata_code
from anora.export import verify
from anora.export import verify_package as vp
from anora.external import find_rscript, find_stata, run_stata
from anora.paper import labels, rounds_report
from anora.stats.run import bh
from anora.workbench.table import csv_rel

PARTS = ("data", "code", "results")
CODE = {"stata": ("do", stata_code), "r": ("R", r_code), "python": ("py", python_code)}
LANG_NAME = {"stata": "Stata", "r": "R", "python": "Python"}
UNIT_COLUMNS = ["unit_id", "name", "parent_id", "area_km2"]
# A licence that forbids redistribution covers the source's data, not only its geometry: only the
# ids needed to join the layers and to cluster by a parent go out (Rauf, 2 December 2026).
UNIT_ID_COLUMNS = ["unit_id", "parent_id"]


def unit_columns(p) -> list[str]:
    """The columns of data/units_level_<n>.csv: names and areas only when the boundaries may be shared."""
    return UNIT_COLUMNS if p.redistributable else UNIT_ID_COLUMNS
CODEBOOK_FIELDS = ("label", "unit", "direction", "count", "rate", "population", "year", "native_level", "caveat")
CODEBOOK_COLUMNS = ["dataset", "level", "column", "variable", *CODEBOOK_FIELDS, "source_file", "sha256"]
LOG_COLUMNS = ["id", "ts", "hidden", "in_package", "statement", "unit", "model", "se_type", "fe", "exposure", "y",
               "term", "role", "key", "tf", "sign", "b", "se", "p", "p_headline", "bh_adjusted_p", "n", "r2",
               "data_id", "error"]
PY_PACKAGES = ("numpy", "scipy", "h3", "pandas", "geopandas", "shapely", "pyproj", "pyarrow", "statsmodels")
R_PACKAGES = ("sandwich", "lmtest")
NR = "not recorded"


class ExportError(proj.ProjectError):
    """The package cannot be written: no frame, an unreadable project, a folder already in use."""


# ---- what goes in ----------------------------------------------------------------------------------

@dataclass
class Plan:
    """Everything an export reads, gathered once by `plan`, so manifest and build_package agree."""

    p: proj.Project
    include: tuple[str, ...]
    sources: list | None                      # sources.tsv rows; None when there is no sources.tsv
    recipes: dict[str, dict]                  # recipes/<key>.toml as read
    layers: dict[str, Path]                   # build/layers/<key>.parquet
    log: list[dict]
    entries: list[tuple[dict, str | None]]    # each log entry and why its code is left out (None: in)
    ctx: object = None
    codebook: dict = field(default_factory=dict)

    @property
    def datasets(self) -> list[str]:
        """The keys of the datasets that have a layer (those whose values go out), sorted."""
        return sorted(self.layers)

    def dataset_source(self, key: str):
        """The dataset's row in sources.tsv, or None."""
        return next((s for s in self.sources or [] if s.key == proj.DATASET_SOURCE_PREFIX + key), None)


def plan(project_dir, include=PARTS) -> Plan:
    """Read what the package of `include` would hold, and decide for each logged test whether its code
    goes in (and if not, why). ExportError for an unknown part, no frame or unreadable data."""
    p = proj.load(project_dir)
    include = tuple(include)
    unknown = [x for x in include if x not in PARTS]
    if unknown:
        raise ExportError(f"unknown part(s) {', '.join(unknown)}; the parts are {', '.join(PARTS)}")
    if not (p.frame_dir / "frame.json").is_file():
        raise ExportError(f"no frame has been built in {p.frame_dir}; run `anora frame build` first")
    sources = proj.read_sources(p) if p.sources_path.is_file() else None
    recipes = {}
    for r in sorted(p.recipes_dir.glob("*.toml")) if p.recipes_dir.is_dir() else []:
        try:
            recipes[r.stem] = tomllib.loads(r.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise ExportError(f"{r} is not valid TOML: {e}") from e
    layers = {x.stem: x for x in sorted(p.layers_dir.glob("*.parquet"))} if p.layers_dir.is_dir() else {}
    log = read_log(p.folder)
    out = Plan(p, include, sources, recipes, layers, log, [])
    if log:
        try:
            out.ctx, out.codebook = jb.ContextCache(p.folder).get()
        except (ValueError, OSError) as e:
            raise ExportError(f"the project's data could not be read: {e}") from e
    for e in log:
        why = None
        if e.get("error"):
            why = f"it did not run ({e['error']}), so it has no code"
        elif e["spec"].get("places"):
            why = "the places filter is not supported by the code generators"
        elif jb.current_data_id(p.folder, out.ctx, e["spec"]) != e.get("dataId"):
            why = "the data changed since it ran, so regenerated code would not match its estimates; run it again"
        out.entries.append((e, why))
    return out


def _source_reason(pl: Plan, s) -> str:
    """Why a sources.tsv file is not copied into the package, as the manifest words it."""
    if proj.is_dataset_source(s):
        key = s.key[len(proj.DATASET_SOURCE_PREFIX):]
        # The licence as sources.tsv records it; a raw file is never copied, whatever its licence says.
        why = (f"Anora does not copy a dataset's raw file (its licence, {s.licence}, is in sources.tsv)" if s.licence
               else "its licence is not recorded, so it is not redistributed")
        return (f"{why}; the values matched to units are in data/layers/{key}.csv and the README gives the file's "
                "SHA-256") if key in pl.layers else f"{why}, and the dataset has no layer"
    url = "its URL" if s.url else f"its SHA-256 (its URL is {NR})"
    if not pl.p.redistributable:
        return ("the licence does not allow redistribution; the README says how to fetch it and gives its SHA-256"
                if s.url else f"the licence does not allow redistribution; the README gives {url}")
    return ("the raw file is not copied; the unit tables and geometry built from it are in data/, the README gives "
            + (f"{url} and SHA-256" if s.url else url))


def manifest(project_dir, include=PARTS, _plan: Plan | None = None) -> dict:
    """What build_package would write ({path, what}) and what it leaves out ({what, why})."""
    pl = _plan or plan(project_dir, include)
    p, inc, exc = pl.p, [], []

    def add(path, what):
        """List one file the package will hold."""
        inc.append({"path": path, "what": what})

    add("README.md", "data availability per source, computational requirements, programs, results")
    add("MANIFEST.sha256", "every other file's SHA-256, to check that nothing changed (sha256sum -c, anora verify)")
    add("verify_package.py", "checks this package with any Python 3 and nothing installed: every file, the log's "
                             "chain, and the Python scripts where pandas, numpy and statsmodels are installed")
    if "data" in pl.include:
        for lv in sorted(p.level_names):
            add(f"data/units_level_{lv}.csv", f"every {p.level_names[lv]}: {', '.join(unit_columns(p))}")
        if not p.redistributable:
            exc.append({"what": "unit names and areas (data/units_level_<n>.csv carries ids only)",
                        "why": f"they come from boundaries whose licence does not allow redistribution: {p.licence or NR}"})
        if p.redistributable:
            add("data/boundaries.gpkg", "the boundaries at every level, EPSG:4326")
            add("data/project_crs.prj", f"the project's CRS as WKT ({p.crs})")
        else:
            exc.append({"what": "boundary geometry (data/boundaries.gpkg)",
                        "why": f"the boundaries' licence does not allow redistribution: {p.licence or NR}"})
        for k in pl.datasets:
            add(f"data/layers/{k}.csv", f"dataset {k}: unit_id and its value columns")
            if (p.matches_dir / f"{k}.tsv").is_file():
                add(f"data/matches/{k}.tsv", f"dataset {k}: how each source key was matched")
            if k in pl.recipes:
                add(f"data/recipes/{k}.toml", f"dataset {k}: how the file was read and matched")
        for k in sorted(set(pl.recipes) - set(pl.layers)):
            exc.append({"what": f"dataset {k}", "why": "it has no layer: not imported yet, or one of its checks FAILed"})
        if pl.datasets:
            add("data/codebook.csv", "one row per value column: " + ", ".join(CODEBOOK_COLUMNS))
    for s in pl.sources or []:
        exc.append({"what": f"source file {s.key} ({Path(s.path).name})", "why": _source_reason(pl, s)})
    for e, why in pl.entries:
        if why:
            exc.append({"what": f"code for test #{e['id']}", "why": why})
        elif "code" in pl.include:
            for lang, (ext, _) in CODE.items():
                add(f"code/{lang}/test_{e['id']}.{ext}", f"test #{e['id']} in {LANG_NAME[lang]}")
    if "code" in pl.include and any(why is None for _, why in pl.entries):
        for lang, (ext, _) in CODE.items():
            add(f"code/{lang}/run_all.{ext}", f"runs every {LANG_NAME[lang]} script in log order")
    if "code" in pl.include:
        rels, mains = _workbench(p)
        for r in rels:
            add("workbench/" + r[len("code/"):], f"the project's code file {r}" + (
                ": a main file, which makes the variables kept from code and re-runs the edited analyses" if r in mains
                else ""))
        for m in mains:
            add(csv_rel(m), f"the table workbench/{m[len('code/'):]} loads, from the package's top folder")
    if "results" in pl.include and pl.log:
        for ext in ("csv", "md", "json"):
            add(f"results/log.{ext}", "the analysis log with Benjamini-Hochberg-adjusted p")
        add("results/log.jsonl", "the analysis log as Anora wrote it, byte for byte (its hash chain)")
        add("results/verify_log.py", "checks results/log.jsonl's hash chain (Python standard library only)")
        for f in _runs(p):
            add(f"results/runs/{f.name}", "a run of the generated code on the exporting machine")
        for name, what in paper.FILES.items():
            add(f"paper/{name}", what)
        if (p.folder / prereg.PLAN).is_file():
            for name, what in paper.PLAN_FILES.items():
                add(f"paper/{name}", what)
        if (p.folder / labels.PATH).is_file():
            add("paper/labels.toml", "the table composer's row labels, term order and rows left out, as the project "
                                     "keeps it, byte for byte (anora.paper.labels)")
    if "results" in pl.include and rounds.state(p.folder)["rounds"]:
        add("paper/rounds_report.md", "the referee rounds: each request, the tests that answer it, BH within the round "
                                      "and across all tests (anora.analysis.rounds)")
        add("paper/rounds_report.tex", "the same response table in LaTeX")
    if "results" in pl.include and (p.folder / prereg.PLAN).is_file():
        add("results/plan.toml", "the pre-registration plan as Anora keeps it, byte for byte")
        add("results/plan_report.md", "the plan beside what was run: deviations, Benjamini-Hochberg within the "
                                      "planned family and across all tests")
    for part in PARTS:
        if part not in pl.include:
            exc.append({"what": f"{part}/", "why": "not asked for in this export"})
    return {"project": {"country": p.country, "country_name": p.country_name, "provider": p.provider,
                        "redistributable": p.redistributable},
            "included": inc, "excluded": exc}


def _workbench(p: proj.Project) -> tuple[list[str], list[str]]:
    """The files under code/ the editor lists, and the main files among them (anora.workbench), which go out as
    workbench/ with each main file's table at build/code/ (the path it loads)."""
    from anora.workbench import files as wf
    from anora.workbench.conjecture import main_files
    rels = [e["path"] for e in wf.tree(p.folder) if e["kind"] == "file" and e["path"].startswith("code/")]
    return rels, main_files(p.folder) if p.code_language else []


def _write_workbench(pl: Plan, out: Path) -> None:
    """Copy code/ into workbench/ byte for byte and write each main file's table at build/code/, unit names blanked
    as data/ blanks them when the boundaries may not be redistributed."""
    from anora.workbench import files as wf
    from anora.workbench import table
    rels, mains = _workbench(pl.p)
    for r in rels:
        dest = out / "workbench" / r[len("code/"):]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pl.p.folder / r, dest)
    ctx = pl.ctx or (jb.ContextCache(pl.p.folder).get()[0] if mains else None)
    for m in mains:
        unit = wf.read(pl.p.folder, m)["unit"]
        if unit is not None:
            table.write(pl.p.folder, ctx, m, unit, dest=out / csv_rel(m), names=pl.p.redistributable)


def _runs(p: proj.Project) -> list[Path]:
    """The recorded runs of generated code (analyses/runs/*.json), sorted."""
    d = p.folder / jb.RUNS
    return sorted(d.glob("*.json")) if d.is_dir() else []


def _agrees(run: dict) -> str:
    """A recorded run's "agrees" cell: yes or no, naming the numbers near zero that agreed by the floor only."""
    if not run.get("ok"):
        return "no"
    return f"yes ({jb.runlocal.floor_note(run['floor'])})" if run.get("floor") else "yes"


# ---- writing -----------------------------------------------------------------------------------------

def _text(path: Path, text: str) -> None:
    """Write a text file (UTF-8, LF), ending it with exactly one newline when it has none."""
    proj.write_text(path, text if text.endswith("\n") else text + "\n")


def _cell(v) -> str:
    """A CSV cell: "" for missing or NaN, true/false for a bool (as R and Stata read them)."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _csv(path: Path, header: list[str], rows) -> None:
    """Write a CSV (UTF-8, LF line endings) with each cell through `_cell`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows([_cell(v) for v in r] for r in rows)


def _write_data(pl: Plan, out: Path) -> None:
    """Write data/: unit tables (and geometry when redistributable), layers as CSV, the codebook, and
    each dataset's recipe and matches (unit names blanked when the boundaries may not be shared)."""
    import geopandas as gpd
    import pyproj

    p, data = pl.p, out / "data"
    if p.redistributable:
        units = gpd.read_parquet(p.frame_dir / "units.parquet")
    else:   # no geometry goes out: skip reading it (most of the file)
        units = pd.read_parquet(p.frame_dir / "units.parquet", columns=["unit_id", "parent_id", "level"])
    units["unit_id"] = [_id(x) or "" for x in units["unit_id"]]
    units["parent_id"] = [_id(x) or "" for x in units["parent_id"]]
    if "area_km2" not in units:
        units["area_km2"] = None
    for lv in sorted(p.level_names):
        sub = units[units["level"] == lv]
        cols = unit_columns(p)
        _csv(data / f"units_level_{lv}.csv", cols, sub[cols].itertuples(index=False))
        if p.redistributable:
            sub[[*UNIT_COLUMNS, "geometry"]].to_crs(4326).to_file(data / "boundaries.gpkg", layer=f"level_{lv}",
                                                                 driver="GPKG")
    if p.redistributable:
        _text(data / "project_crs.prj", pyproj.CRS.from_user_input(p.crs).to_wkt())
    rows = []
    for k in pl.datasets:
        df = pd.read_parquet(pl.layers[k])
        (data / "layers").mkdir(parents=True, exist_ok=True)
        with (data / "layers" / f"{k}.csv").open("w", encoding="utf-8", newline="") as f:
            df.to_csv(f, index=False, lineterminator="\n")
        r = pl.recipes.get(k, {})
        cols = {str(c.get("name")): c for c in r.get("columns", []) if isinstance(c, dict)}
        src = r.get("source") or {}
        for c in df.columns:
            if c == "unit_id":
                continue
            cb = cols.get(str(c), {})
            # The variable a layer column is known by in the analysis: a lone "value" column takes the dataset's key.
            rows.append([k, (r.get("match") or {}).get("level"), c, k if c == "value" else c,
                         *(cb.get(f) for f in CODEBOOK_FIELDS), src.get("file"), src.get("sha256")])
        for kind, path in (("matches", p.matches_dir / f"{k}.tsv"), ("recipes", p.recipes_dir / f"{k}.toml")):
            if path.is_file():
                text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
                _text(data / kind / path.name, text if kind == "recipes" or p.redistributable else _no_names(text))
    if rows:
        _csv(data / "codebook.csv", CODEBOOK_COLUMNS, rows)


def _by_id(pl: Plan) -> list[str]:
    """The README's lines on units named by id, where the boundaries may not be redistributed (decision 16)."""
    if pl.p.redistributable:
        return []
    from anora.analysis import unit_names
    how = " (GADM: `GID_<n>` to `NAME_<n>` at level n, `GID_0` to `COUNTRY` at level 0)" if pl.p.provider == "gadm" else ""
    old = unit_names.named(pl.ctx, pl.log) if pl.ctx is not None else []
    out = [("- Units are named by their unit_id, the boundary provider's own code, wherever the results name one "
            "(results/, paper/): the names come from the boundary file, whose licence does not allow "
            "redistribution. To put the names back, download the boundary file (above) and join unit_id to its "
            f"name column{how}.")]
    if old:
        out.append(f"- Logged before Anora named units by id, these tests keep the unit names they were logged with "
                   f"(the log cannot be changed): {', '.join(map(str, old))}.")
    return out


def _no_names(tsv: str) -> str:
    """A matches TSV with unit_name blanked: the names come from boundaries that may not be redistributed."""
    rows = list(csv.reader(io.StringIO(tsv), delimiter="\t"))
    if not rows or "unit_name" not in rows[0]:
        return tsv
    j = rows[0].index("unit_name")
    out = io.StringIO()
    csv.writer(out, delimiter="\t", lineterminator="\n").writerows(
        [rows[0], *([*r[:j], "", *r[j + 1:]] if len(r) > j else r for r in rows[1:])])
    return out.getvalue()


def _write_code(pl: Plan, out: Path) -> list:
    """Write code/<lang>/test_<id> for every test whose code goes in, and a run_all per language.
    Returns the ids written, in log order."""
    ids = []
    for e, why in pl.entries:
        if why:
            continue
        ctx = jb.copy_context(pl.ctx)       # a composite writes into the Context
        for lang, (ext, gen) in CODE.items():
            _text(out / "code" / lang / f"test_{e['id']}.{ext}", gen(ctx, e))
        ids.append(e["id"])
    if not ids:
        return ids
    names = {lang: [f"test_{i}.{ext}" for i in ids] for lang, (ext, _) in CODE.items()}
    _text(out / "code" / "stata" / "run_all.do", "\n".join([
        "* Runs every test's do-file in this folder, in the order of the analysis log.",
        "* Run it from this folder (cd code/stata); the output goes to run_all_output.log.",
        "capture log close", "log using run_all_output.log, replace text",
        *(f"do {n}" for n in names["stata"]), "log close"]))
    _text(out / "code" / "r" / "run_all.R", "\n".join([
        "# Runs every test's R script in this folder, in the order of the analysis log.",
        "# Run it from this folder: Rscript run_all.R",
        f"for (f in c({', '.join(json.dumps(n) for n in names['r'])})) {{",
        '  cat("\\n==== ", f, "\\n", sep = "")',
        "  source(f, print.eval = TRUE)", "}"]))
    _text(out / "code" / "python" / "run_all.py", "\n".join([
        '"""Runs every test\'s Python script in this folder with this Python, in the order of the analysis log."""',
        "import subprocess", "import sys", "from pathlib import Path", "",
        "HERE = Path(__file__).resolve().parent",
        f"for name in {names['python']!r}:",
        '    print(f"==== {name}", flush=True)',
        "    subprocess.run([sys.executable, str(HERE / name)], check=True, cwd=HERE)"]))
    return ids


def _views(pl: Plan) -> tuple[dict, list[dict]]:
    """(the BH family of the whole log, each entry as the app shows it plus in_package and left_out_because)."""
    b = bh(pl.log)
    why = {e["id"]: w for e, w in pl.entries}
    views = []
    for e in pl.log:
        v = jb.entry_view(pl.p.folder, pl.ctx, pl.codebook, e, b["adjusted"])
        v["in_package"] = why[e["id"]] is None
        v["left_out_because"] = why[e["id"]]
        views.append(v)
    return b, views


def _write_results(pl: Plan, out: Path, b: dict, views: list[dict]) -> None:
    """Write results/: the log as JSON, CSV (one row per term, LOG_COLUMNS) and Markdown, the raw
    log.jsonl with its checker, and any recorded runs."""
    res = out / "results"
    body = {"m": b["m"], "runs": b["runs"], "hidden": b["hidden"], "n": len(views), "entries": views}
    _text(res / "log.json", json.dumps(_plain(body), ensure_ascii=False, indent=1))
    rows = []
    for v in views:
        s = v["spec"]
        head = [v["id"], v["ts"], bool(v.get("cleared")), v["in_package"], v.get("statement"), s["unit"], s["model"],
                s["se"], s.get("fe"), s.get("exposure"), s["y"]["key"]]
        tail = [v.get("n"), v.get("r2"), v.get("dataId"), v.get("error")]
        if v.get("error"):
            rows.append([*head, *[None] * 10, *tail])   # the 10 per-term columns, term .. bh_adjusted_p
            continue
        se, pk = ("seC", "pC") if s["se"] == "classical" else ("seR", "pR")
        for t, nm, adj in zip(v["terms"], v["names"], v["bh"], strict=True):
            rows.append([*head, nm, t["role"], t["key"], t["tf"], t.get("sign"), t["b"], t[se], t.get(pk),
                         t.get("pH"), adj, *tail])
    _csv(res / "log.csv", LOG_COLUMNS, rows)
    md = [f"# The analysis log ({len(views)} tests)", "",
          (f"Benjamini-Hochberg across {b['m']} hypotheses (every explanatory variable in the log, hidden tests "
          "included, each counted once at its first run's headline p)."), "",
          "| test | statement | unit | model | term | b | se | p | headline p | BH p | N | code |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        d = dict(zip(LOG_COLUMNS, r, strict=True))
        code = "yes" if d["in_package"] else "no"
        if d["error"]:
            md.append(f"| {d['id']} | {_md(d['statement'])} | {d['unit']} | {d['model']} | error: {_md(d['error'])} "
                      f"|  |  |  |  |  |  | {code} |")
            continue
        md.append(f"| {d['id']} | {_md(d['statement'])} | {d['unit']} | {d['model']} | {_md(d['term'])} | "
                  + " | ".join(_num(d[k]) for k in ("b", "se", "p", "p_headline", "bh_adjusted_p"))
                  + f" | {_cell(d['n'])} | {code} |")
    _text(res / "log.md", "\n".join(md))
    shutil.copyfile(pl.p.folder / LOG, res / "log.jsonl")         # verbatim: any change breaks the chain
    _text(res / "verify_log.py", Path(verify_log.__file__).read_text(encoding="utf-8"))
    for f in _runs(pl.p):           # a run names its program's version, not its path (PLAN_1_0 F10)
        run = jb.without_paths(json.loads(f.read_text(encoding="utf-8")))
        _text(res / "runs" / f.name, json.dumps(run, ensure_ascii=False, indent=1))


def _md(v) -> str:
    """A Markdown table cell: "|" escaped, newlines made spaces."""
    return _cell(v).replace("|", "\\|").replace("\n", " ")


def _num(v) -> str:
    """A number for the Markdown tables, floats to 6 significant digits (the CSV holds them in full)."""
    return "" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.6g}" if isinstance(v, float) else str(v)


# ---- software on the exporting machine --------------------------------------------------------------

def _pkg(name: str) -> str:
    """The installed version of a Python package, or "not installed"."""
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "not installed"


@cache   # starting Stata or R takes seconds; ask once per process
def stata_version() -> dict | None:
    """{path, version} of the Stata anora.external finds (version None if it could not be read)."""
    exe = find_stata()
    if exe is None:
        return None
    version = None
    with tempfile.TemporaryDirectory(prefix="anora-version-", ignore_cleanup_errors=True) as tmp:
        do = Path(tmp) / "version.do"
        do.write_text('display "ANORA_STATA " c(stata_version)\n', encoding="utf-8", newline="\n")
        try:
            m = re.search(r"^ANORA_STATA (\S+)", run_stata(do, 120, exe).read_text(encoding="utf-8", errors="replace"),
                          re.MULTILINE)
            version = m.group(1) if m else None
        except (OSError, TimeoutError, RuntimeError):
            pass
    return {"path": str(exe), "version": version}


@cache
def r_version() -> dict | None:
    """{path, version, packages: {name: version or "not installed"}} of the Rscript anora.external finds."""
    exe = find_rscript()
    if exe is None:
        return None
    vec = ", ".join(f'"{x}"' for x in R_PACKAGES)
    expr = (f'cat("ANORA_R", R.version.string, "\\n"); for (p in c({vec})) cat("ANORA_PKG", p, '
            'tryCatch(as.character(packageVersion(p)), error = function(e) "not installed"), "\\n")')
    try:
        out = subprocess.run([str(exe), "-e", expr], capture_output=True, timeout=120, encoding="utf-8",
                             errors="replace", check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    m = re.search(r"^ANORA_R (.+?)\s*$", out, re.MULTILINE)
    pk = {a: b for a, b in re.findall(r"^ANORA_PKG (\S+) (.+?)\s*$", out, re.MULTILINE)}
    return {"path": str(exe), "version": m.group(1) if m else None, "packages": pk}


# ---- the README -------------------------------------------------------------------------------------

def _readme(pl: Plan, out: Path, man: dict, b: dict | None, views: list[dict], code_ids: list) -> str:
    """README.md, in the AEA / REStud template's order; written after every other file so it can count
    them. Every unrecorded field is printed as "not recorded" and listed in its last section."""
    p = pl.p
    missing: list[str] = []

    def v(x, where: str) -> str:
        """A recorded field as text, or "not recorded" (noting `where` for the closing list)."""
        if x is None or str(x).strip() == "":
            missing.append(where)
            return NR
        return str(x)

    n_files = sum(1 for f in out.rglob("*") if f.is_file())
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    now = datetime.now(UTC).replace(microsecond=0).isoformat()
    name = p.country_name or p.country
    has_data = "data" in pl.include
    L = [f"# Replication package: {name} ({p.country})", "",
         (f"Exported {now} by Anora {__version__} from the project in the folder `{p.folder.name}`. Anora wrote "
         "every file from what the project records; a field it does not record is shown as "
         f"\"{NR}\" and listed at the end."), "",
         "## Overview", "",
         (f"The project's frame is {name}'s administrative boundaries from {p.provider} (version "
         f"{v(p.provider_version, 'boundaries: version')}) at {len(p.level_names)} levels "
         f"({', '.join(p.level_names[k] for k in sorted(p.level_names))}) with an H3 grid at resolution "
         f"{p.h3_res}. {len(pl.datasets)} dataset(s) were matched to its units, and the analysis log holds "
         f"{len(pl.log)} test(s); the code for {len(code_ids)} of them is in code/, in Stata, R and Python."), "",
         ("Each script carries its own analysis table inline (every unit's id, its groups and the columns the test "
         "reads), fits the model, prints the estimates, and ends with Anora's own estimates as comments, so running "
         "it shows whether it reproduces them. The scripts need neither Anora nor any file of this package."), "",
         "## Data availability and provenance statements", "",
         "### Statement about rights", "",
         ("- [ ] I certify that the author(s) of the manuscript have legitimate access to and permission to use the "
         "data used in this manuscript."),
         ("- [ ] I certify that the author(s) of the manuscript have documented permission to redistribute/publish "
         "the data contained within this replication package."), "",
         ("Anora records the boundaries' licence, and a dataset's when sources.tsv holds one (it is shown below; "
         "where none is held it is \"not recorded\"). Each generated script carries the values of the columns its "
         "test reads, so sharing a script shares those values."), "",
         "### Summary of availability", ""]
    pre = proj.DATASET_SOURCE_PREFIX
    bounds = [s for s in pl.sources or [] if not proj.is_dataset_source(s)]
    dkeys = sorted(set(pl.layers) | {s.key[len(pre):] for s in pl.sources or [] if proj.is_dataset_source(s)})
    if pl.sources is None:
        L.append(f"- The project has no sources.tsv: the source files are {NR}.")
        missing.append("sources.tsv")
    for s in bounds:
        L.append(f"- Boundaries {s.key}: the raw file is **not included**; " + (
            "the unit tables and boundary geometry built from it are included (data/)." if p.redistributable
            else "only the unit ids and their parents' ids are included; names, areas and geometry are not (rebuild them from the source file, whose SHA-256 is given here)."))
    made = {k: (pl.recipes.get(k) or {}).get("code") or {} for k in dkeys
            if ((pl.recipes.get(k) or {}).get("source") or {}).get("kind") == "code"}
    for k in dkeys:
        if k in made:               # a variable kept from code: its program is in the package, not a source file
            L.append(f"- Dataset {k}: made by the code file workbench/{made[k].get('path', '')[len('code/'):]}"
                     + (f"; its values are in data/layers/{k}.csv." if k in pl.layers and has_data else "."))
            continue
        L.append(f"- Dataset {k}: the original file is **not included**; " + (
            f"the values matched to units are included (data/layers/{k}.csv)." if k in pl.layers and has_data
            else "nothing of it is included."))
    L += ["", "### Details on each data source", ""]

    def table(title: str, where: str, rows: list[tuple[str, object]]) -> None:
        """Append a two-column field/value table for one source."""
        nonlocal L
        L += [f"#### {title}", "", "| field | value |", "|---|---|"]
        L += [f"| {a} | {_md(v(x, f'{where}: {a}'))} |" for a, x in rows] + [""]

    def check(fname, sha) -> str:
        """How to check a downloaded file against its recorded SHA-256, on Windows and on macOS/Linux."""
        if not sha:
            return f"Its SHA-256 is {NR}."
        return (f"Check the file's SHA-256 is `{sha}`: `certutil -hashfile {fname} SHA256` (Windows) or "
                f"`shasum -a 256 {fname}` (macOS, Linux), or `python verify_package.py --source {fname}`, which "
                "prints both hashes. A different hash is a different file (see \"If a SHA-256 does not match\").")

    for s in bounds:
        fname = Path(s.path).name
        table(f"Boundaries: {s.key}", s.key, [
            ("file", fname), ("URL", s.url), ("publisher", s.publisher), ("version", p.provider_version),
            ("download date", s.fetched), ("SHA-256", s.sha256), ("licence", s.licence),
            ("licence URL", s.licence_url), ("note", s.note)])
        # No URL (local files): said as the dataset branch says it, never "download it from not recorded".
        origin = f"its origin is {NR}; it was supplied by the project's user"
        if not p.redistributable:
            L += ["**Not included**: the licence does not allow redistribution. To obtain it: "
                  + (f"download {s.url} (publisher {s.publisher or NR}) and" if s.url else f"{origin};")
                  + f" save it as `{fname}`. " + check(fname, s.sha256), ""]
        else:
            L += ["The raw file is not copied; " + (f"download it from {s.url}." if s.url else f"{origin}.") + " "
                  + check(fname, s.sha256), ""]
    for k in dkeys:
        if k in made:
            src = (pl.recipes.get(k) or {}).get("source") or {}
            L += [f"#### Dataset: {k}", "", (f"Made by `workbench/{made[k].get('path', '')[len('code/'):]}` at the "
                  f"{made[k].get('unit')} level (the file's SHA-256 when the variable was kept: {src.get('sha256')})."),
                  ""]
            continue
        s, r = pl.dataset_source(k), pl.recipes.get(k, {})
        src, mt = r.get("source") or {}, r.get("match") or {}
        lv = mt.get("level")
        fname = Path(s.path).name if s else src.get("file")
        sha = s.sha256 if s else src.get("sha256")
        table(f"Dataset: {k}", f"dataset {k}", [
            ("file", fname), ("URL", s and s.url), ("publisher", s and s.publisher), ("version", None),
            ("download date", s and s.fetched), ("SHA-256", sha), ("licence", s and s.licence),
            ("licence URL", s and s.licence_url), ("note", s and s.note), ("level", lv),
            ("level name", p.level_names.get(lv) if isinstance(lv, int) else None), ("matched by", mt.get("by")),
            ("key column", mt.get("key_column"))])
        parts = [f"The original file is **not included**: Anora does not copy a dataset's raw file (its licence: "
                 f"{s.licence})." if s and s.licence else f"The original file is **not included** (its licence is {NR})."]
        if k in pl.layers and has_data:
            parts.append(f"The values matched to units are in `data/layers/{k}.csv`"
                         + (f", the verdicts in `data/matches/{k}.tsv`." if (p.matches_dir / f"{k}.tsv").is_file()
                            else "."))
        parts.append("To obtain the original: " + (f"download it from {s.url}." if s and s.url else
                                                    f"its origin is {NR}; it was supplied by the project's user."))
        L += [" ".join(parts) + " " + check(fname, sha), ""]
    level_list = ", ".join(f"{k} {p.level_names[k]}" for k in sorted(p.level_names))
    sa = p.study_area()
    L += ["### Boundaries and coordinate reference system", "",
          (f"- Provider: {p.provider}, version {v(p.provider_version, 'boundaries: version')}; licence: "
          f"{v(p.licence, 'boundaries: licence')}; redistribution allowed: {'yes' if p.redistributable else 'no'}."),
          f"- Levels: {level_list}.",
          *_by_id(pl),
          f"- Study area: level-0 rows {', '.join(r['id'] for r in sa['level0_included']) or 'all'} included"
          + (f"; {', '.join(r['id'] for r in sa['level0_excluded'])} excluded" if sa["level0_excluded"] else "")
          + (f" ({sa['note']})" if sa["note"] else "") + ".",
          "- Geometry is stored in EPSG:4326 (WGS 84 longitude/latitude). Areas (area_km2) and the frame's "
          f"geometry checks use the project's equal-area projection: `{p.crs}`"
          + (" (as WKT in data/project_crs.prj)." if p.redistributable and has_data else "."),
          f"- The hexagons are H3 cells at resolution {p.h3_res}; a cell belongs to the unit holding its centre.",
          ("- The geographic processing (reading the boundaries, the unit hierarchy, areas, the grid, matching) was "
          f"done by Anora {__version__}.")]
    L += [f"- Note: {n}" for n in p.notes] + [""]
    L += ["## Dataset list", "", "| file | what it holds |", "|---|---|"]
    L += [f"| {x['path']} | {_md(x['what'])} |" for x in man["included"] if x["path"].startswith("data/")]
    L += ["", "Left out:", ""] + [f"- {x['what']}: {x['why']}" for x in man["excluded"]] + [""]

    sw = {"python": platform.python_version(), "platform": platform.platform()}
    st, rv = stata_version(), r_version()
    L += ["## Computational requirements", "", "### Software requirements", "",
          "What each program needs:", "",
          "- Stata: only built-in commands (input, encode, generate, regress, poisson).",
          f"- R: the CRAN packages {' and '.join(R_PACKAGES)} (each script installs them on first use).",
          "- Python: pandas, numpy and statsmodels.", "",
          "Found on the exporting machine when the package was written:", "",
          f"- Anora {__version__}; Python {sw['python']} on {sw['platform']}; "
          + ", ".join(f"{n} {_pkg(n)}" for n in PY_PACKAGES) + ".",
          f"- Stata: {(st['path'] + ', version ' + (st['version'] or NR)) if st else 'not found'}.",
          "- R: " + ((f"{rv['path']}, {rv['version'] or NR}; "
                      + ", ".join(f"{n} {rv['packages'].get(n, NR)}" for n in R_PACKAGES)) if rv else "not found")
          + ".", "",
          "### Controlled randomness", "",
          ("The generated scripts draw no random numbers. Anora's placebo and permutation results in the log used "
          "the seed in each test's specification (`spec.seed` in results/log.json); they are not reproduced by "
          "the scripts."), "",
          "### Memory, runtime and storage requirements", ""]
    runs = [json.loads(f.read_text(encoding="utf-8")) for f in _runs(p)]
    if runs:
        L += ["Runs of the generated code recorded on the exporting machine:", "",
              f"| test | program | ran | seconds | agrees ({jb.runlocal.RULE}) |", "|---|---|---|---|---|"]
        L += [f"| {r.get('id')} | {LANG_NAME.get(r.get('lang'), r.get('lang'))} | {r.get('ran', NR)} | "
              f"{_cell(r.get('seconds')) or NR} | {_agrees(r)} |" for r in runs]
    else:
        L.append(f"Run time: {NR} (no test was run in Stata, R or Python on the exporting machine).")
        missing.append("run time")
    L += ["", f"Storage: besides this README the package holds {n_files} files, {size:,} bytes.", ""]

    L += ["## Description of programs", "", "| program | what it does |", "|---|---|"]
    for i in code_ids:
        e = next(x for x in pl.log if x["id"] == i)
        what = f"test #{i}: \"{_md(e.get('statement'))}\"; prints N and each named term's b and se"
        L += [f"| code/{lang}/test_{i}.{ext} | {what} |" for lang, (ext, _) in CODE.items()]
    if code_ids:
        L += ["| code/stata/run_all.do | every do-file above, in log order; output in run_all_output.log |",
              "| code/r/run_all.R | every R script above, in log order |",
              "| code/python/run_all.py | every Python script above, in log order |"]
    mains = [x["path"] for x in man["included"] if x["path"].startswith("workbench/") and "a main file" in x["what"]]
    L += [f"| {m} | a main file: the script that makes the variables kept from code and re-runs the edited analyses, "
          f"in its one language; run it from the package's top folder (it loads build/code/{Path(m).stem}.csv) |"
          for m in mains]
    if any(x["path"].startswith("workbench/") for x in man["included"]):
        L.append("| workbench/ | the project's own code folder as the researcher wrote it (code/ in the project) |")
    L += _conley_note(pl, code_ids)
    L += ["", "Licence for the code: " + NR + ".", ""]
    missing.append("licence for the code")
    L += ["## Instructions to replicators", "",
          ("Start with `python verify_package.py` (any Python 3, nothing to install): it checks every file against "
           "MANIFEST.sha256 and the log's hash chain, and reruns the Python scripts where pandas, numpy and "
           "statsmodels are installed. `--anchor HASH` checks the log against a hash recorded elsewhere, "
           "`--source FILE` a raw source file downloaded again against the SHA-256 pinned above."), "",
          "1. Stata: `cd code/stata`, then `do run_all.do`.",
          "2. R: `cd code/r`, then `Rscript run_all.R`.",
          "3. Python: `pip install pandas numpy statsmodels`, then `python code/python/run_all.py`.",
          ("4. Compare each script's printed estimates with the comment block at its end (Anora's estimates); "
          "Anora's own comparison is to a relative 1e-6 or, for a value near zero, an absolute 1e-12.")]
    if "results" in pl.include and pl.log:
        L.append("5. `python results/verify_log.py` recomputes the hash chain of results/log.jsonl, the log as "
                 "Anora wrote it; `--anchor HASH` checks it against a hash recorded elsewhere (a commit, a "
                 "registry), without which an intact chain proves nothing." + _viewed(pl))
    L.append(f"{6 if 'results' in pl.include and pl.log else 5}. `sha256sum -c MANIFEST.sha256` (macOS: `shasum -a 256 -c "
             "MANIFEST.sha256`) checks that no file changed since the export. `anora verify <this folder or its .zip>` "
             "does that, the chain, the plan and every script in every language installed, and writes a report.")
    L += ["", "### If a SHA-256 does not match", "", vp.MISMATCH, "", vp.SOURCE_MISMATCH, ""]
    L += ["## List of tables and results", ""]
    if views:
        L += [(f"The analysis log: {len(views)} test(s), {b['m']} hypotheses in the Benjamini-Hochberg family "
              f"({b['hidden']} hidden test(s) counted). Every number is in results/log.csv; results/log.md is the "
              "same table to read."), "",
              "| test | statement | outcome | explanatory term | b | BH p | program |", "|---|---|---|---|---|---|---|"]
        for x in views:
            prog = f"code/*/test_{x['id']}.*" if x["in_package"] else f"not included: {x['left_out_because']}"
            if x.get("error"):
                L.append(f"| {x['id']} | {_md(x.get('statement'))} | {_md(x['y_name'])} | error: {_md(x['error'])} "
                         f"|  |  | {_md(prog)} |")
                continue
            for t, nm, adj in zip(x["terms"], x["names"], x["bh"], strict=True):
                if t["role"] == "x":
                    L.append(f"| {x['id']} | {_md(x.get('statement'))} | {_md(x['y_name'])} | {_md(nm)} | "
                             f"{_num(t['b'])} | {_num(adj)} | {_md(prog)} |")
    else:
        L.append("The analysis log is empty.")
    L += ["", "## References", "",
          "The data sources are cited above by publisher and URL; Anora records no other references.", "",
          "## Not recorded", "",
          "Fields the project does not record (left blank in the data files):", ""]
    L += [f"- {x}" for x in dict.fromkeys(missing)]
    for k in pl.datasets:
        cols = {str(c.get("name")): c for c in pl.recipes.get(k, {}).get("columns", []) if isinstance(c, dict)}
        for c, cb in cols.items():
            blank = [f for f in CODEBOOK_FIELDS if cb.get(f) is None or str(cb.get(f)).strip() == ""]
            if blank:
                L.append(f"- codebook, dataset {k}, column {c}: {', '.join(blank)}")
        if k not in pl.recipes:
            L.append(f"- codebook, dataset {k}: no recipe, so every field")
    return "\n".join(L) + "\n"


def _conley_note(pl: Plan, code_ids: list) -> list[str]:
    """The README's sentence beside the code on where the Conley centroids are, when a test whose code is packaged
    has Conley SEs: the scripts' comment (the viewer's, held by the goldens) names cent_lat and cent_lon, which are
    in the level's unit data CSV (anora.analysis.more.unit_csv), not in the scripts or the package (PLAN_1_0
    CONLEYNOTE)."""
    es = [e for e in pl.log if e["id"] in code_ids and e.get("cuts")]
    if not es:
        return []
    hexes = " (at hexagons, its `lat` and `lon` columns)" if any(e.get("unit") == "hex" for e in es) else ""
    return ["", ("Conley standard errors: the comment on them in the Stata and R scripts names the centroid columns "
                 "`cent_lat` and `cent_lon`, which the scripts' own data does not carry. They are in the unit data CSV "
                 f"of the test's level{hexes}, which is not included in this package; in Anora, \"Download the data "
                 "(CSV)\" under \"The result in full\" on the test's card writes it (`anora_test_<id>_<level>.csv`).")]


def _viewed(pl: Plan) -> str:
    """The README's words on the log's check-viewed lines (decision 7; anora.analysis.checkview), when it has any."""
    from anora.analysis.checkview import KIND
    from anora.analysis.log import events
    k = len(events(pl.p.folder, KIND))
    return (f" Besides tests and their events, the log holds {k} `{KIND}` line{'' if k == 1 else 's'}: an on-demand "
            "check opened in Anora (its name, the test, its parameters and the SHA-256 of its result), recorded and "
            "never a test or in the Benjamini-Hochberg family." if k else "")


# ---- the package ------------------------------------------------------------------------------------

def build_package(project_dir, out_dir, *, include=PARTS, make_zip: bool = False, _plan: Plan | None = None) -> Path:
    """Write the replication package of the project in project_dir into out_dir (new or empty) and,
    with make_zip, out_dir + ".zip" beside it holding the folder. Returns out_dir.

    include: which of "data", "code", "results" to write (the README always). Raises ExportError
    when there is no built frame, the project's data cannot be read, or out_dir is not empty."""
    pl = _plan or plan(project_dir, include)
    out = Path(out_dir)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ExportError(f"{out} exists and is not an empty folder; nothing was written")
    out.mkdir(parents=True, exist_ok=True)
    man = manifest(pl.p.folder, _plan=pl)
    if "data" in pl.include:
        _write_data(pl, out)
    code_ids = _write_code(pl, out) if "code" in pl.include else []
    if "code" in pl.include:
        _write_workbench(pl, out)
    b, views = _views(pl) if pl.log else (None, [])
    if "results" in pl.include and pl.log:
        _write_results(pl, out, b, views)
        paper.write_all(paper.load(pl.p.folder, pl.ctx, pl.codebook), out / "paper")
        if (pl.p.folder / labels.PATH).is_file():
            shutil.copyfile(pl.p.folder / labels.PATH, out / "paper" / "labels.toml")
    if "results" in pl.include and (pl.p.folder / prereg.PLAN).is_file():
        (out / "results").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pl.p.folder / prereg.PLAN, out / "results" / "plan.toml")
        _text(out / "results" / "plan_report.md", paper.prereg_report.render(pl.p.folder, "md"))
    if "results" in pl.include and rounds.state(pl.p.folder)["rounds"]:
        for fmt in ("md", "tex"):
            _text(out / "paper" / f"rounds_report.{fmt}", rounds_report.render(pl.p.folder, fmt))
    _text(out / "verify_package.py", Path(vp.__file__).read_text(encoding="utf-8"))
    _text(out / "README.md", _readme(pl, out, man, b, views, code_ids))
    verify.write_manifest(out)                 # last: every other file's SHA-256
    if make_zip:
        zp = out.with_name(out.name + ".zip")
        tmp = zp.with_name(zp.name + ".part")   # written then renamed: no half-written .zip is left behind
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(out.rglob("*")):
                if f.is_file():
                    z.write(f, (Path(out.name) / f.relative_to(out)).as_posix())
        tmp.replace(zp)
    return out
