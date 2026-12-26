"""The formula box (a project only; anora.formula, docs/SPEC_WORKBENCH.md project C):

    POST /api/formula/check     {"text", "unit"} -> {"ok", "name", "uses", "latex", "code": {"stata", "r", "python"},
                                "error": {"message", "at"} or null}. A formula that cannot be read, names a
                                variable not at the unit or of a retired dataset (anora.ingest.remove), or makes
                                a name a run would not keep
                                (anora.workbench.variables.name_problem), is ok false with the message and its
                                character position.
                                Names only, so it answers while blinding is on.
    POST /api/formula/preview   {"text", "unit"} -> {"n", "missing", "min", "mean", "max", "bins"} of its values over
                                the unit's units (bins as /api/explore's histogram). 422 for a formula check refuses;
                                403 while it names a blinded outcome.

Both 422 for an unknown unit or a body without text and unit, 404 serving a frame folder. POST, though nothing is
written, so the write guard's X-Anora header and Origin check stand between a formula and the data.
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException

from anora.analysis import jobs as jb
from anora.analysis import prereg as pr
from anora.analysis.explore import summary
from anora.formula import FormulaError, emit, evaluate, parse, to_latex
from anora.formula.emit import LANGUAGES
from anora.formula.parse import walk
from anora.ingest.remove import retired
from anora.ingest.table import IngestError
from anora.server.analysis_more import cached_context
from anora.workbench.variables import name_problem


def add_formula_routes(app: FastAPI, project_dir) -> None:
    """Register the endpoints above. project_dir: the project's folder, or None for a bare frame."""
    cache = jb.ContextCache(project_dir) if project_dir is not None else None

    def read(body: Any):
        """(the formula or the FormulaError, the unit's UnitTable) for a request body."""
        if cache is None:
            raise HTTPException(404, detail="the formula box belongs to a project; this server is serving a frame folder")
        if not isinstance(body, dict) or not isinstance(body.get("text"), str) or not isinstance(body.get("unit"), str):
            raise HTTPException(422, detail='the body is {"text": "name = expression", "unit": a unit level}')
        ctx = cached_context(cache)[0]
        table = ctx.tables.get(body["unit"])
        if table is None:
            raise HTTPException(422, detail=f"no unit level {body['unit']!r}; the levels are {', '.join(ctx.tables)}")
        try:
            f = parse(body["text"])
            gone = next((n for n in walk(f.tree) if n.op == "var" and n.value not in table.columns), None)
            if gone is not None:
                raise FormulaError(f"no variable {gone.value!r} at this level", gone.at)
            try:
                off = set(retired(project_dir))     # hidden from every picker (decision 5); its old tests still re-run
            except IngestError as e:                # recipes/retired.tsv cannot be read: named, not a 500
                raise HTTPException(400, detail=str(e)) from None
            old = next((n for n in walk(f.tree) if n.op == "var" and (v := ctx.variables.get(n.value)) is not None
                        and v.layer in off), None)
            if old is not None:
                raise FormulaError(f"{old.value} is in dataset {ctx.variables[old.value].layer}, which is retired: "
                                   "un-retire it in Data to use it", old.at)
        except FormulaError as e:
            return e, table
        return f, table

    @app.post("/api/formula/check")
    def check(body: Annotated[Any, Body()] = None):
        """The formula read, typeset and written in the three languages, or where it goes wrong."""
        f, _ = read(body)
        if not isinstance(f, FormulaError) and (why := name_problem(f.name)):     # as a run would refuse it
            f = FormulaError(f"{f.name}: {why}", 0)
        if isinstance(f, FormulaError):
            return {"ok": False, "name": None, "uses": [], "latex": None, "code": None,
                    "error": {"message": str(f), "at": f.at}}
        return {"ok": True, "name": f.name, "uses": f.uses, "latex": to_latex(f),
                "code": {lang: emit(f, lang) for lang in LANGUAGES}, "error": None}

    @app.post("/api/formula/preview")
    def preview(body: Annotated[Any, Body()] = None):
        """Units with a value and without, the minimum, mean and maximum and a histogram of the formula's values."""
        f, table = read(body)
        if isinstance(f, FormulaError):
            raise HTTPException(422, detail=str(f))
        hit = sorted(set(f.uses) & set(pr.state(project_dir)["blinded"]))
        if hit:
            raise HTTPException(403, detail=f"outcome blinding is on until the plan is sealed: {', '.join(hit)} is a "
                                            "planned outcome (the plan's blind = true; `anora plan seal` lifts it)")
        s = summary(evaluate(f, table))
        return {k: s.get(k) for k in ("n", "missing", "min", "mean", "max", "bins")}
