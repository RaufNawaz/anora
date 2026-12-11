"""What the AI may ask Anora to do: one registry, each tool one method of anora.api.Project (or, for code, of
anora.workbench), so the AI can do what the scripting API can and is refused where it is refused, blinding
included. Each tool belongs to one of the nine kinds of access in anora.ai.grants.

No tool confirms or rejects a match, seals or amends a plan, hides a test, deletes a dataset or exports: those stay
a person's acts. Variables a run makes are kept by the researcher, as in the Code view.

What a tool sends back is JSON text cut to LIMIT characters, so one call cannot send a whole dataset unasked.
"""
from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

LIMIT = 20_000          # characters of JSON a tool sends back; the rest is cut, and the cut is said
ROWS = 500              # units the rows tool sends a call, at most
S, I = {"type": "string"}, {"type": "integer"}
STRS = {"type": "array", "items": S}
UNIT = {"type": "string", "description": "the unit level's key (see levels); the finest that is not hexagons if left out"}
VAR = {"type": "string", "description": "a variable's key (see variables)"}
TEST = {"type": "string", "description": "a logged test's id, such as rauf-3"}
LOG_FIELDS = ("id", "statement", "unit", "n", "error", "cleared", "terms", "by", "via", "ts")


@dataclass(frozen=True)
class Tool:
    """One tool: its name and kind, what the model is told, its parameters (JSON schema properties), the required
    ones, and run(project, args, via). dataset/path: the argument naming the dataset (kind 4) or the code file
    (kinds 6 and 7) the grant prompt shows."""
    name: str
    kind: int
    description: str
    run: Callable[..., Any]
    params: dict = field(default_factory=dict)
    required: tuple = ()
    dataset: str | None = None
    path: str | None = None

    def schema(self) -> dict:
        """The tool as the providers take it: {name, description, input_schema}."""
        return {"name": self.name, "description": self.description,
                "input_schema": {"type": "object", "properties": self.params, "required": list(self.required),
                                 "additionalProperties": False}}


def _level(v):
    """A level as Project.layer takes it: "hex" or a number."""
    return "hex" if str(v) == "hex" else int(v)


def _layer(p, a, via):
    """One column of one dataset at a page of the units of a level: {unit id: value}, None where there is none;
    total: how many units the level has."""
    s = p.layer(a["dataset"], a["column"], _level(a["level"]))
    off = max(a.get("offset") or 0, 0)
    page = s.iloc[off:off + min(max(a.get("limit") or ROWS, 1), ROWS)]
    vals = {str(k): (None if isinstance(v, float) and math.isnan(v) else v) for k, v in page.items()}
    return {"dataset": a["dataset"], "column": a["column"], "level": a["level"], "total": len(s), "offset": off,
            "values": vals}


def _files(p, a, via):
    """The project's files the editor lists."""
    from anora.workbench import files
    return files.tree(p.folder)


def _read(p, a, via):
    """A file as the editor reads it."""
    from anora.workbench import files
    return files.read(p.folder, a["path"])


def _write(p, a, via):
    """A file under code/ written, refused when it is no longer the version at base_sha256."""
    from anora.workbench import files
    return files.write(p.folder, a["path"], a["text"], a.get("base_sha256"))


def _run_file(p, a, via):
    """A code file run (logged), its result withheld as GET /api/code/runs/{id} withholds it while it shows a
    blinded variable."""
    from anora.workbench import Blinded
    from anora.workbench import run
    res = run.run_file(p.folder, a["path"], by=via)
    hit = run.blinded_in(p.folder, res)
    if hit:
        raise Blinded(f"outcome blinding is on until the plan is sealed: {res['path']} names {', '.join(hit)}, "
                      "which the plan keeps blinded; the run is logged, its result is not sent")
    return res


def _imported(res) -> dict:
    """An import's result as the AI sees it: its checks, and what a person must still decide."""
    return {"key": res.recipe.key, "checks": res.checks, "failed": res.failed, "layer": res.layer is not None,
            "unresolved": len(res.unresolved),
            "note": "Keys that did not match are for the researcher to confirm or reject in the Data sheet."
            if res.unresolved else None}


def _test(p, a, via):
    """Run and log one conjecture, its log entry trimmed to what the result says."""
    e = p.test(a["statement"], a["outcome"], a["x"], a["signs"], controls=a.get("controls") or (), unit=a.get("unit"),
               model=a.get("model", "ols"), via=via)
    return {k: e[k] for k in LOG_FIELDS if k in e}


TOOLS = {t.name: t for t in [
    # 1 Structure
    Tool("datasets", 1, "Every dataset: its key, kind, level, columns with labels, matches and checks.",
         lambda p, a, via: p.datasets()),
    Tool("variables", 1, "The variables a test can use: key, label, group, whether a count, units where it has values.",
         lambda p, a, via: p.variables()),
    Tool("levels", 1, "The frame's unit levels: {level number: name}.", lambda p, a, via: p.levels),
    Tool("checks", 1, "The frame's checks (check, measured, reference, result).", lambda p, a, via: p.checks()),
    # 2 Summaries (aggregates only: nothing here returns one value per unit)
    Tool("describe", 2, "n, missing, mean, sd, min, quartiles, max of each variable at a unit level, and missing patterns.",
         lambda p, a, via: p.describe(a["keys"], unit=a.get("unit")), {"keys": STRS, "unit": UNIT}, ("keys",)),
    Tool("correlations", 2, "Pearson's r (or Spearman's rho) of every pair of the variables, with each pair's count.",
         lambda p, a, via: p.correlations(a["keys"], unit=a.get("unit"), method=a.get("method", "pearson")),
         {"keys": STRS, "unit": UNIT, "method": {"type": "string", "enum": ["pearson", "spearman"]}}, ("keys",)),
    Tool("distribution", 2, "One variable's distribution at a unit level: n, missing, mean, sd, quartiles, histogram bins.",
         lambda p, a, via: p.explore(a["x"], unit=a.get("unit")), {"x": VAR, "unit": UNIT}, ("x",)),
    Tool("by_group", 2, "A variable summarised within each group (a coarser level's key): n, mean, sd, quartiles.",
         lambda p, a, via: p.by_group(a["x"], a["group"], unit=a.get("unit")),
         {"x": VAR, "group": S, "unit": UNIT}, ("x", "group")),
    Tool("inequality", 2, "Gini, Theil T and L, CV of a variable across units, optionally weighted and split by group.",
         lambda p, a, via: p.inequality(a["x"], weight=a.get("weight"), group=a.get("group"), unit=a.get("unit")),
         {"x": VAR, "weight": VAR, "group": S, "unit": UNIT}, ("x",)),
    Tool("correlogram", 2, "Moran's I of a variable by distance band (descriptive).",
         lambda p, a, via: p.correlogram(a["x"], unit=a.get("unit")), {"x": VAR, "unit": UNIT}, ("x",)),
    # 3 Results
    Tool("log", 3, "The logged tests: id, statement, unit, n, each term's estimate, whether hidden.",
         lambda p, a, via: [{k: e[k] for k in LOG_FIELDS if k in e} for e in p.log()]),
    Tool("bh", 3, "Benjamini-Hochberg adjusted p of every hypothesis in the log.", lambda p, a, via: p.bh()),
    Tool("diagnostics", 3, "VIF, Breusch-Pagan, Jarque-Bera and RESET of a logged OLS test.",
         lambda p, a, via: p.diagnostics(a["test"]), {"test": TEST}, ("test",)),
    Tool("lm_tests", 3, "The LM tests for a spatial lag or error process after a logged OLS test.",
         lambda p, a, via: p.lm(a["test"]), {"test": TEST}, ("test",)),
    # 4 Rows (granted per dataset)
    Tool("rows", 4, f"One column of one dataset at the units of a level, {ROWS} at most a call from offset: "
         "{unit id: value}, and total, how many units there are.", _layer,
         {"dataset": S, "column": S, "level": {"type": "string", "description": "a level number, or hex"},
          "offset": I, "limit": I}, ("dataset", "column", "level"), dataset="dataset"),
    # 5 Read code (anora.workbench.files: never build/ or the stored sources)
    Tool("list_files", 5, "The project's files that can be opened: path, kind, writable, size.",
         _files),
    Tool("read_file", 5, "A text file of the project (POSIX path relative to its folder): its text and SHA-256.",
         _read, {"path": S}, ("path",)),
    # 6 Edit code: each write is shown to the researcher as a diff to accept
    Tool("write_file", 6, "Write a file under code/ (the researcher sees the diff and accepts or refuses it). "
         "base_sha256: the file's SHA-256 when read (left out for a new file).",
         _write, {"path": S, "text": S, "base_sha256": S}, ("path", "text"), path="path"),
    # 7 Run code: asked for every run
    Tool("run_file", 7, "Run a code file in the project's language; returns the end of its output and the new "
         "variables it made (the researcher decides which to keep).",
         _run_file, {"path": S}, ("path",), path="path"),
    # 8 Run a test: logged, and counted in Benjamini-Hochberg
    Tool("run_test", 8, "Run a conjecture as a logged test (it is logged and counts in Benjamini-Hochberg). x: the "
         "explanatory variables' keys; signs: one of + - 0 per x; controls: keys.", _test,
         {"statement": S, "outcome": VAR, "x": STRS, "signs": S, "controls": STRS, "unit": UNIT,
          "model": {"type": "string", "enum": ["ols", "poisson"]}}, ("statement", "outcome", "x", "signs")),
    # 9 Add data from a file already on this computer
    Tool("add_table", 9, "Import a table (CSV, Excel) matched to units at a level by its key column (names or codes).",
         lambda p, a, via: _imported(p.add_table(a["path"], level=a["level"], key=a["key_column"],
                                                 by=a.get("by", "name"), name=a.get("name"))),
         {"path": S, "level": I, "key_column": S, "by": {"type": "string", "enum": ["name", "code"]}, "name": S},
         ("path", "level", "key_column")),
    Tool("add_points", 9, "Import points (CSV with latitude and longitude columns), counted into every unit.",
         lambda p, a, via: _imported(p.add_points(a["path"], lat=a["lat"], lon=a["lon"], name=a.get("name"))),
         {"path": S, "lat": S, "lon": S, "name": S}, ("path", "lat", "lon")),
    Tool("add_raster", 9, "Import a raster (GeoTIFF): its zonal statistic for every unit.",
         lambda p, a, via: _imported(p.add_raster(a["path"], stat=a.get("stat", "mean"), name=a.get("name"))),
         {"path": S, "stat": S, "name": S}, ("path",)),
]}


def problem(tool: Tool, args) -> str | None:
    """Why args do not fit tool's schema (the model wrote them), or None."""
    if not isinstance(args, dict):
        return "the arguments were not a JSON object"
    extra = sorted(set(args) - set(tool.params))
    missing = [k for k in tool.required if args.get(k) in (None, "")]
    if extra or missing:
        return f"{tool.name} takes {', '.join(tool.params) or 'no arguments'}" + (
            f"; {', '.join(missing)} missing" if missing else f"; not {', '.join(extra)}")
    for k, v in args.items():
        t = tool.params[k].get("type")
        ok = {"string": isinstance(v, str), "integer": isinstance(v, int) and not isinstance(v, bool),
              "array": isinstance(v, list) and all(isinstance(x, str) for x in v)}.get(t, True)
        if v is not None and not ok:
            return f"{k} must be {'a list of strings' if t == 'array' else 'an ' + t if t == 'integer' else 'a ' + t}"
        if v is not None and "enum" in tool.params[k] and v not in tool.params[k]["enum"]:
            return f"{k} must be one of {', '.join(tool.params[k]['enum'])}"
    return None


def cut(obj) -> str:
    """obj as JSON text, cut to LIMIT characters with a note saying so."""
    text = json.dumps(obj, default=str, ensure_ascii=False)
    if len(text) <= LIMIT:
        return text
    return text[:LIMIT] + f"\n[cut: {LIMIT:,} of {len(text):,} characters sent; ask for less]"


def call(tool: Tool, project, args: dict, via: str) -> tuple[str, bool]:
    """Run tool on project (an anora.api.Project) with args: (the JSON text sent back, whether it is an error)."""
    try:
        return cut(tool.run(project, args, via)), False
    except Exception as e:  # noqa: BLE001 - a refusal or any failure goes back to the model as an error, not a crash
        return f"{type(e).__name__}: {e}"[:LIMIT], True
