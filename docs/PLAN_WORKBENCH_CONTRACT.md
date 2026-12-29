# Workbench: the contract between the parallel builds (11 December 2026)

Five builds run at once, each in its own git worktree, and are merged afterwards. This file fixes what
they share: who owns which files, and the names and shapes one build uses from another. The design is
`docs/SPEC_WORKBENCH.md`; where this file and the spec differ, this file is later and wins.

## Rules for every build

- Work only in your own worktree and commit there, on its branch. Never push, never touch `main`.
- New code goes into the new files your build owns. In a shared file (`src/anora/api.py`,
  `src/anora/server/app.py`, `src/anora/cli.py`, `web/src/App.tsx`, `web/src/api.ts`, `web/package.json`,
  `docs/API.md`, `docs/ROADMAP.md`) add the fewest lines at the natural place and reformat nothing: four
  other branches touch the same file.
- Front-end calls go in your own `web/src/<name>Api.ts`, not `api.ts`. `api.ts` does not export its `get`
  and `send`; write `export { get, send };` as the very last line of `api.ts` (every build adds that same
  line, so it merges).
- Never edit `tests/parity`, any golden, a tolerance, `src/anora/codegen/*` or `src/anora/stats/run.py`.
- Tests: run only your own test files, never the whole suite, never `-m slow`, and open no browser (the
  laptop is on battery; Rauf postponed full verification). In a worktree the installed `anora` points at
  the main folder, so run
  `PYTHONPATH=<your worktree>/src C:/Users/g16/Desktop/anora/.venv/Scripts/python -m pytest tests/unit/<file> -q`.
  The worktree has no `web/node_modules`: run `npm ci` in `web/` once, then `npm run typecheck` and
  `npm run check:classes`.
- Test-first; the fewest lines that stay fully functional; a docstring on every function and a comment
  where the code cannot show why, so a human can pick the work up (the house style: read a neighbouring
  file first and match it). `ruff check` clean on what you touch.
- Every write, run, key or provider route is POST, PUT or DELETE (the Origin guard `WriteGuard` covers
  only those), with a test that it is refused without the `X-Anora: 1` header or from another Origin.
- Every path from a request is resolved inside the project folder and refused outside it.
- A blinded variable's values never leave a function of yours.

## Who owns what

| Build | New files (owned) | Shared files it adds to |
|---|---|---|
| **A** browser | `src/anora/analysis/browse.py`, `tests/unit/test_browse.py` (written, failing), `web/src/Browse.tsx`, `web/src/browseApi.ts` | `api.py`, `server/explore_routes.py`, `web/src/Data.tsx`, `web/src/data.css`, `App.tsx`, `docs/API.md` |
| **B-core** workbench, Python | `src/anora/workbench/` (`files.py`, `table.py`, `conjecture.py`, `run.py`, `variables.py`), `src/anora/server/code_routes.py`, `tests/unit/test_workbench_*.py` | `api.py`, `app.py`, `cli.py`, `graph.py`, `project.py`, `analysis/log.py`, `export/package.py`, `paper/appendix.py`, `tests/unit/test_paper.py`, `docs/API.md` |
| **B-web** Code view | `web/src/Code.tsx`, `web/src/code.css`, `web/src/codeApi.ts`, `web/src/stataLang.ts` | `App.tsx`, `web/package.json` (`monaco-editor`) |
| **C** maths | `src/anora/formula/` (`parse.py`, `evaluate.py`, `emit.py`, `latex.py`), `src/anora/server/formula_routes.py`, `tests/unit/test_formula*.py`, `web/src/Formula.tsx`, `web/src/Notes.tsx`, `web/src/formula.css`, `web/src/formulaApi.ts` | `app.py`, `web/package.json` (`katex`, one Markdown renderer), `docs/API.md` |
| **D** AI | `src/anora/ai/` (`settings.py`, `providers.py`, `tools.py`, `grants.py`, `record.py`, `loop.py`), `src/anora/server/ai_routes.py`, `tests/unit/test_ai_*.py`, `web/src/Ai.tsx`, `web/src/ai.css`, `web/src/aiApi.ts` | `app.py`, `App.tsx`, `docs/VISION.md`, `PLAN.md`, `docs/API.md` |

Left to the merge, so nobody builds it twice: the formula box and the notes preview placed inside the
Code view; the AI's count in the appendix's disclosure sentence; the AI's file and run tools tested
against the real `anora.workbench`.

## B: what B-web, C and D may rely on

**Folders.** `code/main_<unit><ext>`, `code/conjectures/<test id><ext>`, `code/notes/*.md`. `<unit>` is a
unit key of the Context (`ctx.units`, "hex" included). `<ext>` is `.do`, `.R` or `.py`. The language is
`[code] language = "stata" | "r" | "python"` in `anora.toml`.

**The table inside a script.** Stata: the dataset in memory. R and Python: a data frame named `d` (as the
generated code names it; in Python a pandas DataFrame, with `import numpy as np` and `import pandas as
pd` in the load lines). Columns: `id`, `name`, one per group, one per variable, named by its key. The
load lines are the first lines of a file, between `anora: table <unit>` and `anora: end table` comment
lines that Anora owns and rewrites.

**Reading back (a correction to the spec).** Generated code drops rows (`d <- d[complete.cases(...), ]`),
so the table read back may hold fewer units than were handed in. The rule is: no unit that is not at the
level, and none twice, or nothing comes back; a unit the script dropped gets no value for a new
variable, and the result says how many.

**Python (used by D's tools and by the routes).**

```python
# anora.workbench.files
class WorkbenchError(anora.project.ProjectError): ...
def tree(project_dir) -> list[dict]                 # {"path", "kind": "file"|"dir", "writable": bool, "size": int}
def read(project_dir, rel: str) -> dict             # {"path", "text", "sha256", "writable", "unit": str | None}
def write(project_dir, rel: str, text: str, base_sha256: str | None) -> dict   # {"path", "sha256"}
# anora.workbench.run
def run_file(project_dir, rel: str, by: str | None = None) -> dict    # blocking; the Run result below
# anora.workbench.variables
def keep(project_dir, run: dict, picks: list[dict]) -> list[str]      # picks: {"name", "label", "replace": bool}
```

`path` and `rel` are POSIX paths relative to the project folder. `write` refuses anything not under
`code/`, and a `base_sha256` that is not the file's now (it changed on disk; None: there was no file), checked
again with the write under a lock.

**A Run result.**

```json
{"id": "…", "path": "code/conjectures/rauf-7.do", "unit": "district", "language": "stata",
 "state": "running" | "done" | "failed", "ok": true, "seconds": 1.2, "output": "the end of the program's output",
 "error": null, "units": 131, "dropped": 0,
 "new": [{"name": "lit_gap", "n": 129, "missing": 2, "min": -3.1, "mean": 0.4, "max": 5.0,
          "exists": false, "same": false, "owner": null}],
 "refused": [{"name": "population", "why": "an imported variable has this name"}]}
```

**HTTP.** All under `/api/code`; errors are `{"detail": "..."}`, 400 for a bad request, 404 for no such
file, 409 for a conflict, 422 for a write without `base_sha256` (`PUT /file`, and `POST /add-to-main` with
`write` true), 403 while blinded.

| Route | Body or query | Answer |
|---|---|---|
| `GET /state` | | `{"language": str or null, "available": ["python", ...], "ext": ".do", "units": [{"key", "name", "plural", "main": "code/main_district.do", "main_exists": bool}]}` |
| `PUT /language` | `{"language"}` | the state |
| `GET /tree` | | `{"entries": [...]}` as `files.tree` |
| `GET /file` | `?path=` | as `files.read` |
| `PUT /file` | `{"path", "text", "base_sha256"}` | `{"path", "sha256"}` |
| `POST /file` | `{"path", "unit"}` (a new file, its table lines written; `unit` null for a note) | 201, as `files.read` |
| `POST /rename` | `{"from", "to"}` | `{"path"}` |
| `DELETE /file` | `?path=` | 204 |
| `POST /run` | `{"path"}` | 202 `{"id"}` |
| `GET /runs/{id}` | | a Run result |
| `POST /keep` | `{"run": id, "picks": [{"name", "label", "replace"}]}` | `{"kept": [keys]}` |
| `POST /add-to-main` | `{"path", "write": bool, "base_sha256"}` | `{"main", "before", "after", "sha256"}`; with `write` false nothing is written |
| `POST /run-all` | | 202 `{"ids": [...]}`, each main file in turn |

When a test is logged, the server writes its conjecture file; `GET /api/analyses` entries are unchanged.

## C: what the merge relies on

```python
# anora.formula
class FormulaError(ValueError): ...                  # .at: the character position, or None
def parse(text: str) -> Formula                      # "name = expression"; .name, .uses (variable keys, in order)
def evaluate(f: Formula, table: UnitTable) -> list[float | None]
def emit(f: Formula, language: str) -> str           # one line: Stata `gen`, R `d$name <- ...`, Python `d["name"] = ...`
def to_latex(f: Formula) -> str
```

| Route | Body | Answer |
|---|---|---|
| `POST /api/formula/check` | `{"text", "unit"}` | `{"ok", "name", "uses", "latex", "code": {"stata", "r", "python"}, "error": {"message", "at"} or null}` |
| `POST /api/formula/preview` | `{"text", "unit"}` | `{"n", "missing", "min", "mean", "max", "bins"}`; 403 when the formula names a blinded variable |

```tsx
<FormulaBox unit={string} language={"stata" | "r" | "python"} onInsert={(line: string) => void} onClose={() => void} />
<NotesPreview text={string} />     // Markdown with $...$ and $$...$$ typeset by KaTeX
```

## D: what the merge relies on

Routes under `/api/ai`; the panel is `<AiPanel onClose={() => void} announce={(text: string) => void} />`,
opened from the app's command palette or header as the other sheets are. Tool kinds 5 to 7 call
`anora.workbench.files.read` / `write` and `anora.workbench.run.run_file` exactly as declared above,
imported inside the tool function (the module is not in D's worktree; D's tests for those kinds use a
stand-in module with those signatures). D does not copy the blinding checks that B-core adds to
`Project.layer`, `Project.test`, `Project.code` and `Project.run_local`; its all-tools blinding test is
expected to fail for those until the merge, and D's report names which.
