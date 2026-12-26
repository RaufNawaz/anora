# The engine: capability, maturity, gaps (audit, 26 December 2026)

*Read from the code at commit 953658c (11 December 2026, 75 commits). Line counts are `wc -l`. Nothing was run but
`pytest --collect-only` (1,992 tests collected in 6.5 s) and `anora status` on the demo project. Stata and R are not
installed in this sandbox, so no parity test that needs them was run here.*

## 0. Size of the thing

| Part | Files | Lines |
|---|---|---|
| Engine, `src/anora/**/*.py` | 161 | 34,104 |
| of which `server/` (15 route modules, 136 routes) | 15 | 3,179 |
| Front end, `web/src/*.ts(x)` | — | 17,747 |
| Tests, `tests/**/*.py` | 123 test files | 19,363 |
| Pakistan goldens, `tests/parity/pakistan/golden/` | 40 files (25 recorded specs, 4 tables, BH, curve, 7 geometry) | 7.7 MB |
| Reference fixtures from Stata, R, PySAL, `tests/unit/*.json` | 58 | — |
| Browser checks, `web/scripts/verify*.cjs` | 10 | — |

The largest files: `analysis/more.py` 2,365; `cli.py` 1,647; `api.py` 1,008; `server/app.py` 989; `export/package.py`
786; `project.py` 770; `analysis/prereg.py` 637; `server/analysis_more.py` 614. Front end: `ResultExtras.tsx` 2,748,
`App.tsx` 1,759, `Explore.tsx` 1,454, `MapView.tsx` 1,374, `Data.tsx` 1,151, `api.ts` 986.

`pyproject.toml` says version 0.0.1, pins only lower bounds (`numpy>=2.0`, `geopandas>=1.0`, ...), and there is no
lockfile and no `.github/` (no CI). DuckDB, named in PLAN.md section 3 as the project store, is not used: the store is
Parquet under `build/` plus tracked TOML/TSV/CSV/JSONL.

## 1. Capability inventory by stage of a study

Maturity key: **A** solid and parity-tested (against the Pakistan goldens or a recorded Stata/R/PySAL fixture);
**B** built and unit-tested, but the browser flow is unchecked (ROADMAP "Known limits"); **C** partial; **D** missing.

### Frame (`frame/`, `project.py`)

| Capability | Where | Maturity |
|---|---|---|
| Boundaries from OCHA COD-AB (HDX record kept), GADM 4.1 (never redistributed), local files | `frame/providers/ocha.py` 255, `gadm.py` 210, `local.py` 204 | A (OCHA Pakistan is the parity source); GADM/OCHA fetch tests are `network`-marked |
| Study area: choose level-0 rows, nothing dropped by default | `project.py` 661-716 | A |
| H3 grid, equal-area LAEA per country, crosswalk, neighbours | `frame/grid.py` 101, `projection.py` 104, `neighbours.py` 76 | A (125,120 cells in 6 s, `tools/perf/frame_scale.py`) |
| Seven frame checks (nesting, gaps/overlaps, ids, areas) | `frame/checks.py` 576 | A |
| Display geometry simplified per level, ETag'd | `frame/display.py` 195 | A |
| Project creation | `anora new` + `anora frame build` (CLI only) | C: no route creates or builds a project; `create_app` needs a built frame to start |

### Data in (`ingest/`, `fetch.py`, `graph.py`)

| Capability | Where | Maturity |
|---|---|---|
| Tables (CSV, .xlsx, .dta) matched by code or name, every non-exact key confirmed or rejected by a person, verdicts with `by` | `ingest/table.py` 303, `match.py` 180, `recipe.py` 522 | A for the engine; match screen browser-checked (`verify_data.cjs`) |
| Points, counted per unit and hexagon, DHS displacement discs (2/5/10 km) as expected counts flagged modelled | `ingest/points.py` 280 | A/B |
| Raster zonal mean/sum, partial pixels, population weights, read in row bands (`MAX_CELLS = 2**26`) | `ingest/raster.py` 465 | A/B |
| Area-weighted interpolation from other polygons (extensive/intensive), flagged modelled | `ingest/interpolate.py` 271 | B |
| Lines: length density, distance to nearest, share within a buffer, population within it | `ingest/lines.py` 517 | B (browser-checked in `verify_paper_lines_crosswalk.cjs`) |
| Crosswalks between boundary vintages (unchanged/renamed/split/merged/redrawn/new), bridged tables | `ingest/crosswalk.py` 512, `web/src/Crosswalk.tsx` 446 | B |
| Pinned downloads (stream, SHA-256 sidecar, hand-placed file accepted, no silent change) | `fetch.py` 256 | A (used for boundaries only) |
| Build graph: content-addressed steps, `anora rebuild --plan` names stale steps and the logged tests whose data changed | `graph.py` 226 | A (CLI); no UI |
| Data browser (sorted, filtered page; blinded columns withheld server-side) | `analysis/browse.py` 65, `Browse.tsx` | B (never opened in a browser per ROADMAP) |
| Starter source catalog | — | D (section 2) |
| Microdata (many rows per unit) | — | D: two rows on one unit is a FAIL by design (`recipe.py` docstring) |
| Time (a layer by period) | — | D: a layer is one row per unit (`ingest/layers.py`) |

### Explore (`analysis/explore.py` 583 and siblings; `server/explore_routes.py` 183)

Distributions, scatters, correlations (`stats/corr.py`), by-group, inequality (Gini/Theil/CV, Theil split), segregation
(dissimilarity, isolation, exposure, Theil's H), scales (Cronbach's alpha, PCA), Oaxaca-Blinder, EB-smoothed rates,
clusters (Ward, SKATER, PAM, k-means; pseudo-F, silhouettes), local statistics (LISA, Gi*/Gi, local Geary, join counts,
LOSH, Lee's L; `spatial/lisa.py` 371), Moran scatter, correlogram, binned scatter (Cattaneo et al. 2024). Each is
checked against a fixture (`stata_ward.json`, `r_pam.json`, `spdep_skater.json`, `esda_*.json`, `stata_oaxaca.json`,
`spdep_rates.json`, ...): engine **A**. Front end **B** for the charts added 2-3 December (rates, map classes, cluster
profiles; ROADMAP). Outcome blinding is enforced server-side (`server/plan_routes.py` 292 wraps every explore route).

### Plan (`analysis/prereg.py` 637, `paper/prereg_report.py` 145)

`analyses/plan.toml` drafted, sealed into the log's chain, amended with a reason, run as a batch, reported (planned vs
run, deviations, BH within the plan and across all), exported for OSF or JSON, nothing uploaded. **A/B** (browser-checked
by `verify_plan.cjs`).

### Test: the logged run (`stats/run.py` 456, `stats/models.py` 175, `stats/robust.py` 486, `spatial/conley.py` 98)

A literal port of the Shrines viewer's `runSpec` (viewer lines 4196-4314), JavaScript semantics included (`_UNDEFINED`,
UTF-16 slicing, mulberry32 RNG in `stats/rng.py`). What a logged test can be (`valid_spec`, `run.py` 400-456): OLS or
Poisson; HC1, classical, robust, or clustered at one level; **one** fixed-effect level; exposure; Conley SEs at the
viewer's cutoffs; Moran's I on residuals; spatial-noise placebo; fragility (drop largest unit, each top region, most
influential); BH across the whole log, hidden tests included; spec curve; every-unit (MAUP across levels).
Maturity **A**: 25 recorded Pakistan specs at rel 1e-9 (`tests/parity/TOLERANCES.json` guards the tolerances),
generated code run in Stata/R/Python to rel 1e-6 (`tests/parity/test_codegen_run.py`, needs the programs).

### Checks: on demand, never logged (`analysis/more.py` 2,365, 37 `*_of` functions)

`units lm lag correlogram residual_lisa dominance gwr quantile regimes mixed predictive diagnostics dispersion boxcox
sensitivity avplot dfbeta wildboot permutation predictions hurdle logit tobit jackknife huber gamma ppml zip negbin iv
weighted interaction spline joint lincom equivalence compare`. Behind them, 40 estimator modules in `stats/` and
`spatial/` (IV, logit/probit/cloglog/Firth, ordered, mlogit, clogit, Tobit, Huber, gamma, beta, negbin, ZIP/ZINB,
hurdle, PPML, Box-Cox, mixed, splines, CR2, wild cluster bootstrap, jackknife, quantile regression, GWR, Oster,
Cinelli-Hazlett; spatial lag/error/Durbin/SDEM/SAC by GM and ML with impacts, `spatial/lag.py` 500, `spatial/ml.py`
243; LM tests). Each has a fixture (`fixest_iv.json`, `stata_mixed.json`, `spreg_*.json`, `spatialreg_*.json`,
`wildboottest_ref.json`, `darfur_sensemakr.json`, ...): engine **A**. But: no check emits Stata/R/Python code (the
one exception: `codegen/spreg.py` 107 writes a PySAL script for the spatial refit), no check enters the log, BH or the
replication package. Front end **B** (`ResultExtras.tsx`, browser-checked in part by `verify_extras.cjs`).

### Paper (`paper/`, 14 modules, 1,640 lines)

Regression tables (tex booktabs, md, csv, hand-written .docx in `paper/docx.py`), coefficient plot, summary stats,
quantile tables, spatial diagnostics table, checks table, "what was tried" appendix with the disclosure sentence (counts
code runs and AI-run tests), methods paragraph from recorded choices only ("not recorded" where absent), `numbers.tex`
macros keyed to log ids, figure export PNG/SVG/PDF with legend, scale, source and licence line (`web/src/figure.ts`
442). **A/B**.

### Replication and review (`export/`, `analysis/review.py`, `analysis/rounds.py`, `analysis/verify_log.py`)

| Capability | Where | Maturity |
|---|---|---|
| Package: AEA/REStud README, MANIFEST.sha256, units, layers, codebook, recipes, verdicts, per-test code in three languages with data inline, `run_all`, log byte-for-byte, stdlib-only `verify_log.py`, paper files | `export/package.py` 786 | A |
| Referee mode: `anora verify package.zip`: manifest, README sections, chain, sealed plan, scripts re-run and compared at 1e-6 | `export/verify.py` 321 | A (CLI only, no UI) |
| Hash-chained log v2, author-namespaced ids, hiding as an appended event, `anora log verify --anchor` | `analysis/log.py` 389, `verify_log.py` 107 | A |
| Co-author review sheet since a commit or a hash; detects a rewritten prefix | `analysis/review.py` 180 | A/B |
| Referee rounds: requests, answers, BH per round, response table | `analysis/rounds.py` 151 | A/B |
| Merging two co-authors' logs | — | D (open decision since 2 December) |
| Code for the whole chain (frame to layers) in Stata/R | — | D: the package ships built layers as CSV; only the estimation is regenerated |

### Teaching (`course.py` 277)

`anora course new / task / grade`: tasks from a logged test, grading from students' packages (manifest, chain, refit
on course data). **B**, CLI only, no UI.

### Code (`codegen/` 1,134 lines; `workbench/` 1,115; `formula/` 594)

Deterministic generators for Stata, R, Python (`codegen/stata.py` 99, `r.py` 96, `python.py` 229, `jsnum.py` 167
reproduces JavaScript's number formatting so output is byte-stable), run locally and compared (`runlocal.py` 273).
Workbench: code files under `code/`, run in a child process with AI keys stripped, "keep" a code-made variable,
conjecture files, `anora rebuild` re-runs kept files; formula language with Stata missing-value rules, emitted to
Stata/R/Python/LaTeX (`formula_parity` tests). Generators **A**; workbench and formula box **B** (merged from five
parallel builds on 11 December, never opened in a browser per ROADMAP).

### AI (`ai/` 869 lines; `server/ai_routes.py` 140; `web/src/Ai.tsx` 227)

Off by default; own key kept in the user's settings folder, never the project; nine grant kinds (structure, summaries,
results, rows per dataset, read code, edit code (diff each time), run code (each time), run a test (session max), add
data (session max)), scopes once/session/always (`ai/grants.py` 97); 23 tools that are Project methods (`ai/tools.py`
214); every exchange recorded in `analyses/ai.jsonl`; the loop in `ai/loop.py` 223. Engine **B** (unit tests with fake
providers); UI never exercised against a real provider.

### Scripting

`anora.open(dir)` with 82 methods (`api.py` 1,008), every write through the CLI's or server's own function. **A**.

## 2. What a real study in 2027 needs that is missing or thin

| Need | What exists now | Gap | Size |
|---|---|---|---|
| **Starter catalog** (WorldPop, VIIRS, RWI, OSM, DHS surfaces, UCDP, PM2.5) | No catalog, no source names anywhere in `src/`. The importers it needs exist: raster zonal (WorldPop, VIIRS, PM2.5, DHS surfaces), points (UCDP GED, RWI tile centroids), lines (OSM roads from a Geofabrik extract). `fetch.py` pins downloads but `anora data add` takes only a local file. | A shipped `catalog/*.toml` (URL template, years, licence and gate, expected size, SHA-256 per pinned file), a `--from-catalog` path through `fetch.py`, per-source checks the PLAN's risk section asks for (negative sea pixels, duplicated RWI tiles), clipping large global rasters to the study area before zonal stats (VIIRS annual composites and global PM2.5 grids are multi-GB). Keyed sources (ACLED, EOG) wait on Rauf. Licence terms for each to be verified when pinned. | L (first three sources M) |
| **Panels and time** | None. A layer is one row per unit; `Context` tables hold one value per unit; the spec has no period. A bridge exists: several years imported as separate columns, and a long difference built with the formula box, then tested cross-sectionally. Crosswalks already bridge boundary vintages. | A (unit, period) layer format, period-aware Context, panel views, a period field in the spec and log, new goldens. Touches the logged core. | XL |
| **Difference-in-differences, event studies** | Nothing. One FE level per test (`valid_spec`). | Needs panels first; then two-way FE (absorbed), staggered-adoption estimators (Callaway-Sant'Anna, Sun-Abraham, de Chaisemartin-D'Haultfoeuille) as on-demand checks held to R `did`/`fixest` and Stata `csdid`/`eventstudyinteract`; neutral labels per the causal-wording rule. | XL after panels; L for TWFE alone |
| **Spatial RD** | Distance to a line (`ingest/lines.py`), regimes (`stats/regimes.py` 78, spreg-checked), Conley SEs. No side-of-border assignment, no segment FE, no local polynomial or bandwidth selection. | A border tool (signed distance, segment ids), local linear fits with MSE-optimal bandwidth held to `rdrobust` (R/Stata), an rdrobust hand-off in the generated code; as an on-demand check. | L |
| **Survey microdata** | Points with DHS displacement and one summed/averaged value column; WLS as a check (`weighted_of`). No strata/PSU design, no individual-level rows. | Either a microdata layer aggregated by a recorded, design-weighted recipe (means with linearised SEs, cell counts and suppression), or individual-level models with unit-level spatial covariates (the mixed model exists). DHS rows are personal data: stays local, aggregated before export. | L (aggregation) to XL (individual-level logged tests) |
| **Absorbing fixed effects at scale** | Dense dummies; LAPACK above 200 columns; Huber already demeans by group (`stats/huber.py`). India at full size: 600,000 x 700 design, 3.4 GB (VISION). | Alternating projections (fixest/reghdfe's method) held equal to the dummy path on every golden, multi-way FE, singleton dropping reported (reghdfe's rule). Logged path change: must keep bit-for-bit goldens. | L |
| **Vector tiles** | Whole GeoJSON per level (India taluks 3.4 MB, served uncompressed); hexagons sent as cell ids and drawn by deck.gl (125,120 cells pan at 60 fps on a GPU, 2 s a frame without one). | PMTiles per level, values by feature-state, a pinned offline basemap (the sandbox shows why: today the basemap is a remote host). Needed for admin-3+ countries and for the no-network promise. | L |
| **Project creation from the UI** | CLI only. The server starts on one built project and reads the frame once (`FrameIndex` in `create_app`). | A start screen served by a project-less launcher: recent projects, new project form (country, provider, level-0 rows, resolution), fetch and frame build as jobs with progress, switch project without restarting. | M |
| **Merging co-authors' logs** | `anora review` reports divergence; author-namespaced ids prevent id clashes; nothing merges. | Rauf's decision (merge line with two parents vs re-chaining), then a `git merge` driver for `analyses/log.jsonl`, `verify_log` following both parents, a BH-change note in the review sheet. | M after the decision |
| **Logged models beyond OLS/Poisson** | 37 checks fit almost every model a paper reports, but none is logged, counted in BH, or regenerated as code. | Promoting a model (logit, IV, negbin, spatial lag) to the logged run: spec field, three generators, parity goldens in Stata/R/Python. Per model M; the first one sets the pattern. | M each |
| **Full-chain code** (PLAN Phase 4) | Package ships built layers; scripts regenerate estimates only. | Generated Stata/R scripts for zonal stats and matching are not realistic; a Python rebuild script driving `anora rebuild` from pinned sources is. | M |

## 3. Architecture risks for a 1.0

1. **One process, one project, frame frozen at start.** `create_app` (`server/app.py` 795) loads the project and reads
   the frame once into `FrameIndex`; a frame rebuild or a second project means restarting `anora open`. Fine for a
   CLI user, wrong for a desktop app with a start screen.
2. **The job model is five in-memory single-worker queues** (`analysis/jobs.py` 54-113: `tests`, `runs`,
   `analysis-more`, `code`, `plan`). Jobs are lost when the server stops, cannot be cancelled, report no progress, and
   the job dict is never pruned. Imports (raster, lines, points: `server/ingest_routes.py`) and the 37 on-demand
   checks run synchronously in request threads, so a GWR, wild bootstrap or country-scale zonal run holds a request
   open with no way to stop it.
3. **Concurrent writers.** The log is guarded by a thread `RLock` (`analysis/log.py`, `_WRITE`); its own comment says
   two processes (the server and a notebook using `anora.open`) appending at once could fork the chain. `api.py`
   invites exactly that. A lock file is S.
4. **State lives in five places**: tracked project files; `build/` (rebuildable); the user's settings folder (AI key,
   `ai_grants.json` keyed by folder path, so moving a project loses its grants); browser `localStorage`
   (`anora.settings`, per browser profile); server memory (jobs, session grants, caches). No undo besides git.
5. **Wiring cost per check.** The comment at the top of `analysis/more.py` lists eight places each new check must touch
   (more.py, `server/analysis_more.py`, `plan_routes.py` blinding list, `api.py`, `cli.py` CHECKS, `web/src/api.ts`,
   a Part in `ResultExtras.tsx`, `docs/API.md`). Missing step 3 leaks blinded data. With 37 checks this is why
   `more.py` is 2,365 lines and `ResultExtras.tsx` 2,748. A registry (one declaration generating route, CLI entry,
   API method, blinding entry and docs row) is M and removes the leak class.
6. **`cli.py` 1,647 lines** holds every command body plus the parser (1357-1647) and is also the implementation
   behind `api.py` (`_cli` parses argv in-process). Splitting commands into modules is S-M; making `api.py` call
   functions rather than argv is M.
7. **The logged core is a port of a JavaScript page.** `stats/run.py` keeps JS truthiness, `undefined`, UTF-16
   slicing; codegen depends on `jsnum.py`. That is what makes the Pakistan goldens bit-for-bit, and it also freezes the
   spec's shape (one FE, one cluster, OLS/Poisson). Every extension of the logged run must keep 25 goldens exact.
8. **Untested release surface.** No CI, no lockfile, lower-bound pins only, so a new numpy or LAPACK can move a
   golden; macOS and Windows are constraints but no test matrix runs on them. The full suite (1,992 tests, over 10
   minutes) was last run before the 11 December merges; the workbench, Browse, formula box and AI panel have not been
   opened in a browser.
9. **Dense designs and whole GeoJSON** cap the country size (sections 2 and VISION's 340 MB at the 60,000-cell cap).
10. **GADM names in exports** (`results/log.jsonl`, `paper/`): open decision; the chain makes it hard to redact later.
11. **Ten browser-check scripts** (`web/scripts/verify*.cjs`) run by hand; none for Code, AI, Browse, Settings.

## 4. Strongest technical assets, and how a product could show them

| Asset | Evidence | Make it visible |
|---|---|---|
| **Hash-chained, append-only log** | `analysis/log.py`, `verify_log.py` (stdlib only, shipped in every package), hiding as an event, `--anchor` | A chain badge in the header: lines, last hash, "anchored in commit abc123 / not anchored" (the `NOT_ANCHORED` sentence already exists); one-click "anchor" copies the hash into a commit or e-mail; the log tab shows hidden tests struck through, never gone; the review sheet as the co-author's landing page after a pull. |
| **Parity with Stata and R** | 25 Pakistan specs at 1e-9; 58 fixtures from Stata, R, PySAL, fixest, spatialreg, sandwich; `TOLERANCES.json` guard | A line under each result and check: "Checked against Stata `ivregress 2sls` on fixture X, rel 1e-6" (the facts are in each module's docstring); a generated "Methods and their references" page listing every estimator, its reference implementation and tolerance; CI publishing the parity run per release and per OS. |
| **Deterministic code that runs elsewhere** | `codegen/`, `anora run` saves `analyses/runs/<id>_<lang>.json` | Per test, three chips: Stata / R / Python, each "matches to 1e-6 on this machine, 26 Dec" or "not run"; the code tab shows the estimates comment block. Extending code to checks is the obvious next step. |
| **Referee mode** | `export/verify.py`, `MANIFEST.sha256`, AEA README sections | A "Verify a package" screen: drop a zip, see each AEA check pass/fail and each script's diff; a sample package for Testland so a referee can try it in two minutes. Also run it on export so the researcher sees the referee's report before sending. |
| **Nothing invented, by construction** | Match verdicts with `by`, a new key in a rebuild is a FAIL, two rows on one unit is a FAIL, modelled values flagged | A data health panel per dataset: matched/confirmed/rejected/unmatched counts, modelled flags, checks; surfaced in the export README already. |
| **Build graph** | `graph.py`, `anora rebuild --plan` | A "stale" indicator naming the tests whose data changed since they ran (the engine already computes it). |
| **Pre-registration and blinding** | `prereg.py`, server-side blinding of every route | Seal as a visible event with its hash; planned vs exploratory labels on every result (already in `/api/analyses` as `plan_status`). |
| **BH across everything tried** | `stats/run.py bh`, appendix sentence | The count of tests tried, hidden included, beside every p-value. |
