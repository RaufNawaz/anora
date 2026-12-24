# How Anora is built: a guide for a developer new to the code

*24 December 2026.* Read this first, then the docstring at the top of whichever module you are changing:
every module opens with what it does, what it reads and writes, and the decisions behind it.
The design documents (`PLAN.md`, `docs/SPEC_*.md`, `docs/PLAN_*.md`) say *why*; this file says *where*.

## The shape of it

```
 browser (web/src, React + MapLibre + deck.gl)
      │  fetch, JSON; every write carries the header X-Anora: 1
      ▼
 src/anora/server   FastAPI on 127.0.0.1 only: app.py + one *_routes.py per feature
      │
      ├─ analysis/   tests on the project's data: the Context, the hash-chained log, jobs, plans, rounds
      │     └─ stats/, spatial/   the estimators (OLS, Poisson, ~35 more; Moran's I, Conley, spatial models)
      ├─ ingest/     datasets matched onto the frame: tables, points, rasters, polygons, lines, crosswalks
      ├─ frame/      boundaries + H3 hexagons + checks: the "frame" every dataset is joined to
      ├─ codegen/    the Stata, R and Python code that reproduces a logged test
      ├─ paper/      tables, appendix, methods text, numbers.tex, from the log only
      ├─ export/     the replication package and `anora verify` (referee mode)
      ├─ workbench/  the project's own code/ folder: files, runs, variables kept from a run
      ├─ formula/    the formula box: parse, evaluate, emit as Stata/R/Python, LaTeX
      └─ ai/         the optional AI panel: providers over httpx, tools behind per-call grants
 src/anora/cli.py   the `anora` command: the same functions as the server, from a terminal
 src/anora/api.py   the Python API (`anora.open`, `anora.new`): the same functions again
 src/anora/project.py  the project folder on disk: anora.toml, sources.tsv, where everything lives
```

The CLI, the server and the Python API are three doors into the same functions; none of them holds
logic of its own beyond parsing input and wording output. A fix belongs in the shared function.

## Rules the code keeps (PLAN.md section 2)

1. **Nothing is invented.** A missing value stays missing; an unmatched key is listed, never guessed.
2. **Every source is pinned**: URL, licence, SHA-256 (`fetch.py`, `sources.tsv`).
3. **Every import has hard checks** that stop it (`frame/checks.py`, each importer's `checks/<key>.csv`).
4. **Results are never worded causally**; the browser checks search the result card for causal words.
5. **The numbers are tested against Stata and R** (`tests/parity`, `tests/unit/*.json` reference values).
6. **Blinding holds on every path**: a variable a sealed plan blinds is refused by every route, file read,
   code run and AI tool (`analysis/prereg.py`, `server/plan_routes.py`, `workbench/files.py`).

## A project on disk (`project.py`'s docstring has the full list)

| Path | Written by | Tracked in git |
|---|---|---|
| `anora.toml` | `project.create`; `[code]` by `workbench.set_language` | yes |
| `sources.tsv` | `project.write_sources` | yes |
| `recipes/<key>.toml`, `matches/<key>.tsv`, `checks/<key>.csv` | `ingest/recipe.py` (and the other importers) | yes |
| `crosswalks/<key>.*` | `ingest/crosswalk.py` | yes |
| `analyses/log.jsonl` | `analysis/log.py`: append-only, each line hashing the one before | yes |
| `analyses/plan.toml`, `analyses/units/<id>.json`, `analyses/runs/` | `analysis/prereg.py`, `log.py`, `jobs.py` | yes |
| `code/` | the researcher, through `workbench/` | yes |
| `build/frame/` | `frame/io.write_frame`, `frame/display.py` | no (rebuilt) |
| `build/layers/<key>.parquet` | each importer, only when no check FAILs | no |
| `build/sources/` | downloads and copies of each input file | no |

`build/` can always be rebuilt from what is tracked: `anora rebuild` (`graph.py`) does it step by step.

## The life of one test

1. The Test section (`web/src/Conjecture.tsx`) sends `POST /api/conjectures` with the spec (`api.ts`).
2. `server/app.py` (`add_analysis_routes`) validates it and queues it on a `Jobs` queue
   (`analysis/jobs.py`), one at a time; the page polls `GET /api/jobs/{id}` (`api.ts`, `pollJob`).
3. The job takes the analysis **Context** from `ContextCache.get()`: every layer joined to every unit
   level (`analysis/context.py`, `project_context`). It is rebuilt only when a file it reads changed
   (names, sizes and times of the frame, layers and recipes), and each caller gets its own copy.
4. `analysis/log.run_and_log` checks the spec (`stats/run.valid_spec`), runs it
   (`stats/run.run_spec`: the design from `stats/design.cj_data`, the fit from `stats/models`, then
   Moran's I, Conley standard errors, the placebo and fragility checks from `spatial/` and `stats/robust.py`),
   and appends the entry to the log under a lock, with its per-unit values in `analyses/units/`.
5. The page shows the card (`ResultCard.tsx`, `ResultExtras.tsx`); the code for it comes from `codegen/`
   on request, and `anora run ID --lang python` runs that code and compares it with the log to 1e-6.

`stats/run.py` and much of `stats/` began as a line-by-line port of an earlier browser viewer. That is
why some functions keep the viewer's order of operations, its random numbers (`stats/rng.py`,
`robust._gauss` uses `math`, not numpy, to keep its digits) and comments citing its line numbers. The
parity tests hold them to it, so a faster rewrite must keep their output within `tests/parity/TOLERANCES.json`.

One deliberate exception: an OLS with fixed effects wider than 200 columns is fitted by demeaning
(`stats/absorb.py`) rather than with dummy columns. `cj_data(..., absorb=True)` leaves the dummies out,
and the fit, Conley, Moran, placebo and fragility code each take the absorbed form. Its docstring gives
the algebra, and `tests/parity/test_absorb.py` holds it to the recorded results.

## The server

- `create_app(path)` (`server/app.py`) builds one FastAPI app per project. Three middlewares wrap it:
  **HostGuard** (only `127.0.0.1` / `localhost` in the Host header, against DNS rebinding),
  **WriteGuard** (POST, PUT and DELETE need `X-Anora: 1` and a local Origin, against cross-site
  requests from other pages in the same browser; bodies are capped) and cache headers.
- Each feature adds its routes with an `add_<feature>_routes(app, ...)` function in its own module. The
  endpoint list is in the docstring at the top of `app.py` and of each routes module.
- The built front end is served at `/`: from the installed package (`anora/web`, put there by
  `hatch_build.py`) or, in a checkout, from `web/dist` once built.

## The front end (`web/src`)

- `main.tsx` mounts `App.tsx`, the shell: header, the level tabs, the find box, the map and the **rail**.
- The rail's sections are one list, `SECTIONS` in `App.tsx`: Data, Explore, Plan, Test, Code, Paper;
  AI and Settings at its foot. Each opens a panel docked beside the map (`Rail.tsx`, `rail.css`).
- `api.ts` is the only place that calls the server (types mirror the server's answers); feature
  clients sit beside it (`codeApi.ts`, `aiApi.ts`, `browseApi.ts`, `formulaApi.ts`).
- `MapView.tsx` draws the boundaries with MapLibre and the hexagons with deck.gl's H3 layer; its
  docstring gives the layer order. `mapDebug.ts` exposes test hooks the browser checks read.
- The Monaco editor (Code view, the CSS box in Settings) and the formula box are loaded on demand.
- Styling: design tokens in `tokens.css`; class names meant for a person's own CSS are listed at the top of
  `rail.css`, `app.css` and `settings.css`.

## Tests

| Where | What | Run |
|---|---|---|
| `tests/unit` | each module, on small made-up projects (`tests/synthetic_project.py`) and reference values from Stata, R and PySAL (`tests/unit/*.json`) | `python -m pytest -q -n auto tests/unit` |
| `tests/parity` | against the earlier viewer's recorded outputs on Pakistan (`tests/parity/pakistan/golden`, never edited); generated code run in Stata and R when installed. Where the viewer was wrong (three points of its fragility check), `recording.py` checks Anora against a direct fit instead | `python -m pytest -q tests/parity` |
| `web/scripts/verify*.cjs` | the app in Chromium (Playwright) against a running server: `verify.cjs` the map, `verify_workflow.cjs` a whole study; the others need a Pakistan project | see each script's header |
| CI | all of the above that need no Stata or download, on Linux, Windows and macOS; R on Linux | `.github/workflows/ci.yml` |

Markers: `slow`, `stata`, `rlang`, `network` (only with `ANORA_NETWORK=1`). Tests that need Stata or R
skip, saying so, when the program is not found (`external.py` says where it looks).

## Where to start for common changes

| You want to | Start at |
|---|---|
| add an estimator or a check of a test | `stats/` (the fit), `server/analysis_more.py` (its route), `ResultExtras.tsx` (its panel) |
| add a kind of dataset | `ingest/` (a module like `points.py`, sharing `layers.finish`), `cli.cmd_data_add`, `server/ingest_routes.py` |
| change what a test's code looks like | `codegen/stata.py`, `r.py`, `python.py`; `tests/parity/test_codegen_*` |
| add a section to the rail | `SECTIONS` in `App.tsx` and its panel in App's `panels` |
| add a paper output | `paper/` (a module with `build` and `render`), `server/paper_routes.py`, `Paper.tsx` |
| change how the app is packaged or released | `pyproject.toml`, `hatch_build.py`, `.github/workflows/`, `docs/RELEASING.md` |
