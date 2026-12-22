"""The workbench (docs/SPEC_WORKBENCH.md, section 7 B; the shapes in docs/PLAN_WORKBENCH_CONTRACT.md): the project's
code/ folder as a researcher's own Stata, R or Python, run here, with the variables it makes kept as datasets.

    code/main_<unit><ext>              one main file per unit level: the study's replication script
    code/conjectures/<test id><ext>    each logged test's generated code, loading the table (anora.workbench.conjecture)
    code/notes/*.md                    notes
    build/code/<file's stem>.csv       the table a file works on, written before each run (anora.workbench.table)
    build/code/runs/<run id>.json|.csv each run's result and the table it saved back (anora.workbench.run)
    recipes/code-<name>.toml           a variable kept from a run: kind = "code" (anora.workbench.variables)

The language is anora.toml's `[code] language`, one per project. Modules: files (what the editor lists, reads and
writes), table, conjecture, run, variables.
"""
from __future__ import annotations

import re
from pathlib import Path

from anora import project as proj

LANGS = ("stata", "r", "python")
EXT = {"stata": ".do", "r": ".R", "python": ".py"}
COMMENT = {"stata": "*", "r": "#", "python": "#"}


class WorkbenchError(proj.ProjectError):
    """A request the workbench refuses (HTTP 400)."""


class NotFound(WorkbenchError):
    """No such file (404)."""


class Conflict(WorkbenchError):
    """The file changed on disk, already exists, or a variable exists with other values (409)."""


class Blinded(WorkbenchError):
    """It would show a variable the plan blinds (403)."""


def language(project_dir) -> str | None:
    """anora.toml's [code] language, None until it is chosen."""
    return proj.load(project_dir).code_language or None


def need_language(project_dir) -> str:
    """The project's language, or WorkbenchError saying to choose one first."""
    lang = language(project_dir)
    if lang not in LANGS:
        raise WorkbenchError("choose the project's code language first (Stata, R or Python): "
                             + ("it is not set" if lang is None else f"{lang!r} is not one of them"))
    return lang


def available() -> list[str]:
    """The languages whose program is on this machine (anora.external); Python always is."""
    from anora.external import find_rscript, find_stata
    found = {"stata": find_stata() is not None, "r": find_rscript() is not None, "python": True}
    return [x for x in LANGS if found[x]]


def set_language(project_dir, lang: str) -> None:
    """Write [code] language = lang into anora.toml, editing only that line (Project.save would drop fields it does
    not hold, such as [levels] keys), then write the conjecture file of every logged test that has none."""
    if lang not in LANGS:
        raise WorkbenchError(f"language {lang!r}: one of {', '.join(LANGS)}")
    path = Path(project_dir) / proj.TOML_NAME
    lines = path.read_text(encoding="utf-8").rstrip("\n").split("\n")
    line = f'language = "{lang}"'
    at = next((i for i, x in enumerate(lines) if x.strip() == "[code]"), None)
    if at is None:
        lines += ["", "[code]", line]
    else:
        end = next((i for i in range(at + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
        hit = next((i for i in range(at + 1, end) if re.match(r"\s*language\s*=", lines[i])), None)
        if hit is None:
            lines.insert(at + 1, line)
        else:
            lines[hit] = line
    proj.write_text(path, "\n".join(lines) + "\n")
    proj.load(project_dir)                  # still a valid anora.toml
    from anora.workbench import conjecture
    conjecture.write_missing(project_dir)


def main_path(unit: str, lang: str) -> str:
    """code/main_<unit><ext>, the level's main file."""
    return f"code/main_{unit}{EXT[lang]}"


def state(project_dir) -> dict:
    """GET /api/code/state: the language, the languages found here, its extension and each unit level with its main
    file (no levels before the frame is built)."""
    from anora.analysis.jobs import ContextCache
    root = Path(project_dir)
    lang = language(root)
    problem = None
    try:
        ctx, _ = ContextCache(root).get()
    except (OSError, ValueError) as e:
        ctx = None
        problem = f"the project's data could not be read: {e}" if (root / "build" / "frame").is_dir() else None
    units = []
    for u in ctx.units if ctx is not None else []:
        main = main_path(u, lang) if lang in LANGS else None
        units.append({"key": u, "name": ctx.unit1.get(u, u), "plural": ctx.unitn.get(u, u), "main": main,
                      "main_exists": main is not None and (root / main).is_file()})
    return {"language": lang, "available": available(), "ext": EXT.get(lang), "units": units, "problem": problem}
