# Working on Anora

For a developer new to this repository. It says where things live, how to run and test them, and
which rules a change must keep. Paths are relative to the repository root. Commands are for
PowerShell on Windows; on macOS use `.venv/bin/...` for `.venv\Scripts\...`.

## The 60-second picture

Anora is a local research app for spatial social science. A researcher picks a country, Anora
builds a *frame* (its administrative units at every level, an H3 hexagon grid, the crosswalk
between them, the neighbours), datasets are matched onto the frame, and tests ("conjectures")
are run on a map. Every test is logged in a hash-chained log, and Anora writes Stata, R and
Python code that reproduces each estimate.

Everything happens in one **project folder**. Three entry points read and write the same files,
and a project can move between them at any step:

| Entry point | Code | Start it |
|---|---|---|
| Command line | `src/anora/cli.py` (`anora = "anora.cli:main"` in pyproject.toml) | `anora --help` |
| Python API | `src/anora/api.py` (`anora.open(folder)` returns a `Project`) | docs/API.md |
| Server + web app | `src/anora/server/` (FastAPI) serving `web/dist` (React + TypeScript) | `anora open` |

None of the three computes a number of its own. Each calls the same library functions.

## The project folder

`src/anora/project.py` documents the core of it. In short:

| Path | What it is | Git |
|---|---|---|
| `anora.toml` | country, boundary source, CRS, H3 resolution, level names, `[code] language` | tracked |
| `sources.tsv` | every source file with URL, licence and SHA-256 | tracked |
| `recipes/<key>.toml` | how each dataset was imported, replayable (`anora.ingest.recipe`) | tracked |
| `matches/<key>.tsv` | each source key and how it was matched to a unit | tracked |
| `checks/frame.csv`, `checks/<key>.csv` | the frame's checks and each import's checks | tracked |
| `crosswalks/<key>.toml` | an older boundary set bridged onto the frame | tracked |
| `analyses/log.jsonl` | the analysis log (hash chain) | tracked |
| `analyses/plan.toml` | the pre-registration plan | tracked |
| `analyses/units/`, `runs/`, `curves/`, `ai.jsonl` | per-test values, local code runs, curves, the AI's record | tracked |
| `code/` | the researcher's own scripts: `main_<unit>.<ext>`, `conjectures/`, `notes/`, `paper/` | tracked |
| `build/` | everything rebuilt: `frame/`, `layers/`, `sources/` (downloads, uploads), `code/`, `paper/`, `exports/`, `graph.json` | ignored |

The project's `.gitignore` is `build/`. `anora rebuild` redoes what changed (`src/anora/graph.py`).
Replication packages from the app go to `build/exports/<timestamp>/`.

## Source map

Python, `src/anora/`. Each package's `__init__.py` has a docstring with its own map; read it first.

| Path | Owns |
|---|---|
| `cli.py` | every `anora` command |
| `api.py` | the Python API (`Project`), refusing what the app refuses |
| `project.py` | the project folder: anora.toml, sources.tsv, `atomic_write`, `write_text`, the `WRITE` lock |
| `author.py` | who is working (from git config), used in log ids `<author>-<n>` |
| `external.py` | finding Stata, Rscript and TeX (`ANORA_STATA`, `ANORA_RSCRIPT`, then install folders, then PATH) |
| `fetch.py` | downloads with SHA-256 sidecars |
| `graph.py` | the build graph behind `anora rebuild` |
| `course.py` | teaching packs (docs/TEACHING.md) |
| `frame/` | boundary providers (gadm, ocha, local) -> `build.py` -> `io.py`; checks; map geometry |
| `ingest/` | datasets onto the frame: tables, matching, recipes, points, rasters, polygons, lines, crosswalks |
| `catalog/` | public tables known to link to a project's units (`datasets.toml`) |
| `stats/` | the estimators. Viewer ports plus numpy/scipy models (see the invariants) |
| `spatial/` | geometry, neighbour weights, Moran, Conley, LISA, LM tests, spatial models |
| `analysis/` | the project's `Context`, the log, jobs, plans, rounds, explore, flags and other project-level work |
| `analysis/more/` | every on-demand check of a logged test (`*_of(ctx, e, ...)`), split by family |
| `codegen/` | the generated Stata, R, Python and PySAL code, and `runlocal.py` that runs it here |
| `paper/` | tables, coefficient plots, appendix, methods, `numbers.tex`, the LaTeX manuscript |
| `export/` | the replication package (`package.py`) and referee mode (`verify.py`) |
| `workbench/` | the Code view: `code/` files, their tables, runs, and the variables kept from them |
| `formula/` | the formula box: parse, evaluate, emit Stata/R/Python, LaTeX |
| `ai/` | the optional AI: settings, providers, tools (each one `Project` method), grants, record |
| `server/` | `app.py` (middleware, frame routes, conjectures), `common.py`, one `*_routes.py` per area |

Web, `web/src/`. Each file starts with a comment saying what it does.

| Area | Files |
|---|---|
| Shell | `main.tsx`, `App.tsx`, `Rail.tsx`, `sections.ts` (the one list of sections and tabs), `hash.ts` (the address), `Header.tsx`, `StatusLine.tsx`, `Palette.tsx`, `paletteItems.tsx`, `FindBox.tsx`, `Toasts.tsx`, `Tooltip.tsx` |
| Map | `MapView.tsx` (MapLibre + deck.gl), `basemap.ts`, `Maps.tsx`, `classes.ts`, `geo.ts`, `useFrameData.ts`, `useMapPlacement.ts`, `useUnitCard.ts`, `mapDebug.ts` |
| Data | `Data.tsx`, `Browse.tsx`, `Lines.tsx`, `Crosswalk.tsx` |
| Conjectures | `Conjecture.tsx`, `Explore.tsx`, `Plan.tsx`, `ResultCard.tsx`, `results/*.tsx` (each check's Part), `Curve.tsx`, `Log.tsx`, `Rounds.tsx`, `Paper.tsx`, `Figures.tsx`, `FigureSheet.tsx`, `figure.ts`, `figureSource.ts`, `Export.tsx` |
| Code | `Code.tsx` (Monaco), `stataLang.ts`, `Formula.tsx`, `Notes.tsx`, `noteHtml.ts` |
| AI and settings | `Ai.tsx`, `Settings.tsx`, `settingsStore.ts`, `theme.ts` |
| Shared | `Panels.tsx` (sheets, `useRequest`), `format.ts`, `sheet.ts`, `types.ts` |
| Server calls | `api.ts` (`request`, `get`, `send`, `pollJob`), `aiApi.ts`, `codeApi.ts`, `browseApi.ts`, `formulaApi.ts` |
| CSS | `tokens.css` (the design tokens), `app.css`, then one file per area |

`web/scripts/` holds the browser checks (`verify*.cjs`) and two node checks. `tools/goldens/`
records the viewer's reference outputs. `tools/perf/` measures load times.

## A request through the server

`server/app.py`'s `create_app` adds the middleware. They run in this order:

1. **HostGuard** (`app.py`): refuses a Host header other than 127.0.0.1 or localhost (DNS rebinding).
2. **WriteGuard** (`app.py`): any request other than GET or HEAD needs `X-Anora: 1`, this server's
   own Origin when one is sent, no chunked body (411) and at most 200 MB (413); otherwise 403.
3. **CacheControl** (`app.py`): `Cache-Control: immutable` on `/assets/`, `no-cache` on the rest.
   The ETags are set by the routes (`common.tagged_response`).
4. **Blind** (`server/plan_routes.py`): while the plan blinds outcomes, refuses (403) requests that
   would show them. It is appended inside the guards, not added with `add_middleware`.
5. The routers: `app.py`'s own routes, then each `add_*_routes` in `create_app`.

Routes share `server/common.py`: `need_project`, `cached_context`, `logged_test`, `upload_path`,
and `answering` with `status_of`, which turn a domain error into a status.

**Long jobs.** Work that takes seconds or more (a test, a local Stata run, a plan's tests, a code
file) is not done in the request. The route calls `Jobs.submit` (`analysis/jobs.py`), which runs it
on that queue's one worker thread, and returns `{job}`. The page polls `GET /api/jobs/{id}`
(`pollJob` in `web/src/api.ts`) until the state is `done` or `failed`. The statistics `Context` is
built once per project and rebuilt when its inputs change (`jobs.ContextCache`); each request gets
a copy.

## The analysis flow

A test is a *spec* (a dict: unit, model, se, y, x, c, fe, ...). From the form to the log:

1. `stats/run.py: valid_spec` refuses what the viewer refuses, with its message.
2. `stats/design.py: cj_data` builds the sample and the columns `[constant, x, c, FE dummies]`.
3. `stats/models.py: fit_ols` or `fit_poisson` fits it.
4. `stats/run.py: run_spec` adds Conley, Moran, fragility, the placebo and the headline p.
5. `analysis/log.py: run_and_log` appends the entry, with its data id, to `analyses/log.jsonl`.

The server's `POST /api/conjectures` and `Project.test` both end in `run_and_log`. An on-demand
check (`analysis/more/`) refits a logged test through `cj_data` and is never logged. New
statistics go there, not into `run_spec`. `analysis/more/__init__.py` lists the places a new
check must reach (its `*_of` function in a family module and its import in `__init__.py`, route,
blinding list, API method, CLI, `api.ts`, a Part, docs/API.md).

## Set up, run, build, test

First-time setup is docs/SETUP.md. The short form:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[geo,server,dev]"
cd web; npm ci; npm run build; cd ..
.venv\Scripts\anora open --project projects/pak-ocha      # needs a built project: docs/SETUP.md step 5
```

`anora open` serves `web/dist` on 127.0.0.1:8750. For front-end work, run the server with
`--no-browser` and `npm run dev` in `web/`; Vite forwards `/api` to port 8750.

Tests:

```powershell
.venv\Scripts\ruff check src tests
.venv\Scripts\python -m pytest tests/unit -q          # the unit tests
.venv\Scripts\python -m pytest tests/parity -q        # against the viewer's recorded goldens
.venv\Scripts\python -m pytest -m "not slow" -q       # leaves out the hexagon-level goldens
cd web; npm run typecheck; npm run check:classes; npm run check:notes
```

Stata runs in the tests when `external.find_stata` finds it. Set `ANORA_STATA` to a path that is
not a file (`$env:ANORA_STATA = "off"`) to turn it off; the Stata tests then skip. `ANORA_RSCRIPT`
turns R off the same way. With both off, tests/unit plus tests/parity take about 11 minutes on
the Windows laptop. The front end needs Node 22 or newer (docs/SETUP.md). These skip, each
with its reason printed (`addopts = "-ra"`):

- Stata or Rscript not found, or an R package missing (`lmtest`, `sandwich`): the `stata` and
  `rlang` tests in `tests/parity/test_codegen_run.py` and several in `tests/unit`.
- `ANORA_NETWORK=1` not set: tests that download real boundaries (`test_providers.py`).
- `ANORA_SCALE=1` not set: the India-sized run (`test_scale.py`, minutes).
- No TeX (`latexmk`, `pdflatex` or `tectonic`): the manuscript compile; one test needs `pdflatex`
  itself (`test_paper.py`).
- No symbolic links allowed: two path tests (`test_project.py`, `test_workbench_files.py`).

The browser checks need a running server and Playwright (docs/SETUP.md, "The browser checks").

## Invariants

A change must keep each of these. Each says why, and where it is enforced.

**Viewer ports are compared bit for bit.** `stats/` linalg, models, design, run, robust, corr,
curve, dist, rng, context, jsmath, jsnum; `spatial/` geometry, conley and `moran.moran_of`;
`codegen/` stata and r (character for character). They reproduce the old viewer's JavaScript
(`tests/parity/pakistan/source/viewer_index.html`). Sums run left to right (`linalg._seqsum`),
small products are loops, random numbers come from `rng.mulberry32`. Do not replace these with
`np.sum`, `@` or numpy's generators: the last bits move and parity fails. Enforced by
`tests/parity`; `tests/unit/test_guard.py` fails if a golden file (`GOLDEN.sha256`) or a tolerance
(`TOLERANCES.json`) changes. Regenerating them is a decision named in the commit message.
The other estimators are checked against Stata, R or Python goldens in `tests/unit` to a tolerance
and may be rewritten while those pass.

**The log is a hash chain, and each test names its data.** Each line of `analyses/log.jsonl` is
canonical JSON with `prev` and `hash`; lines are appended, never rewritten (`analysis/log.py`,
checked by `analysis/verify_log.py`, `anora log verify`, `tests/unit/test_log_chain.py`). A test's
`dataIdFull` is `data_id_full`: a SHA-256 over the whole recipe file of each layer it read, line
endings normalised. Editing a recipe changes the data id, so the test is reported as stale. Do not
rewrite the log or change how the id is hashed; old logs would stop verifying.

**Blinding.** While `analyses/plan.toml` has `blind = true` and is not sealed, the planned outcomes
are not shown anywhere. `prereg.spec_keys` is the one reader of the variables a spec uses. The
`Blind` middleware (`server/plan_routes.py`, its `GUARDED` paths) refuses requests with 403;
`api.Project._blind` and `_blind_spec` do the same for scripts; `export/package.py` refuses a
package and `paper/manuscript.py` and `server/paper_routes.py` refuse the PDF. A new route that
returns values must be covered. Tests: `test_prereg.py`, `test_workbench_blinding.py`.

**Project files are written atomically under one lock.** Files that are read, changed and written
back (sources.tsv, recipes, matches, `build/graph.json`, `build/code/made.json`) are written with
`project.atomic_write` or `project.write_text` while holding `project.WRITE`. A reader sees the old
file or the new one, never half. The log has its own lock (`analysis/log.py`). New code uses
`project.write_text`; a few per-run outputs under `analyses/` still call `Path.write_text`.

**Variable keys are unique in the project.** A column key may come from one layer only:
`analysis/context.py: _join` refuses to build the `Context` when two layers hold the same key.
Recipes named `code-*` are kept for variables made by code (`ingest/recipe.py`), and
`workbench/variables.keep` refuses a name that differs from another only in case.

**Errors map to statuses in one place.** `server/common.py: status_of` and `answering`: 403
blinding, 404 nothing there, 409 a state that refuses it, 422 a malformed request, 400 any other
refusal of a well-formed one. Every error body is `{"detail": why}`. docs/API.md, "Errors", is the
contract scripts rely on; change both together.

**Heavy web code loads lazily.** `ConjectureSheet` and `CodeSheet` (`App.tsx`), deck.gl
(`MapView.tsx`), Monaco (through `Code.tsx`, also `CssEditor` in `Settings.tsx`) and `FormulaBox`
(`Data.tsx`) are separate chunks, so the map's first paint does not wait for them. Do not import
them statically from the shell. Only review enforces this; read the chunk list `npm run build` prints.

**Results are never worded causally.** `tests/unit/test_conjecture_wording.py` searches the
conjecture screens (including `web/src/results/*.tsx`) and endpoints for causal words.

## Conventions

- Commit messages: `type(scope): one descriptive sentence` saying what changed and why, e.g.
  `fix(web): ...`, `refactor(stats): ...`, `test(blinding): ...`, `docs: ...`. Look at `git log`.
- A test goes in the same commit as the change, beside its neighbours in `tests/unit` (or
  `tests/parity` for a viewer port). A new estimator brings a reference golden (`tests/unit/*.json`).
- Comments say why, not what. Each module and web file opens with a short note on what it does.
- Every file is UTF-8 with LF (`.gitattributes`), paths through `pathlib`, nothing assumed about
  where programs live: the code runs on Windows and macOS.
- Write plainly in messages the app shows: say what happened and what to do.

## Which docs are current

docs/README.md sorts every file in `docs/`. Current reference: this file, README.md, docs/SETUP.md,
docs/API.md, docs/TEACHING.md, docs/ROADMAP.md (where each area lives) and the package docstrings.
Designs that were built (`SPEC_*`, `docs/superpowers/specs/`) say why things are as they are, but
the code may have moved on. `PLAN*.md`, `COUNCIL_*.md`, `BUILD_GUIDE*.md` and `docs/findings/` are
records of how the work was done: leave them as they are, except to fix a reference that would
mislead.
