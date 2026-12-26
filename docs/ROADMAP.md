# Anora — what to build next (2 December 2026)

*From two pieces of research done on 2 December 2026 at Rauf's request ("research what features
people would want and then add them"): what applied researchers ask of comparable tools (web
sources below), and what the old Shrines viewer did that Anora does not yet. Ranked by evidence
and value. Status as of the date above; statuses rechecked against the code on 2 December 2026, late.*

| # | Feature | Evidence | Status |
|---|---|---|---|
| 1 | Unit matching reviewed one by one, unmatched listed, never dropped | TCI (tci.cornell.edu/?p=2398), IDinsight (idinsight.org/?p=2218), Statalist spmap threads | **built** (slice 1) |
| 2 | Replication package: AEA/REStud README, sources with licence and SHA-256, codebook, data, Stata/R/Python per analysis, the log | AEA Data Editor guidance; REStud README template; Social Science Data Editors' GIS guidance; Anselin on GeoDa's lack of scripting | **built** (`anora export`, checked by `anora verify`) |
| 3 | Specification curve, same test at every unit, residual map and residuals vs fitted, plain-language warning flags, correlations, log export and re-run | PLAN.md Phase 3; old viewer `curveUI`, `maup`, `residMap`, verdict flags | **built** |
| 4 | Conley SEs at several user-visible cutoffs; Moran's I on residuals; spatial-noise placebo | fixest `vcov_conley` docs; Kelly (CEPR) on persistence; Conley and Kelly (2024) | **built** |
| 5 | Map export (SVG/PNG with legend and source line); links that carry the layer and mode; copy link | old viewer `mapSVG`, `viewHash`; geoplot (Jann) | **built** (Figure sheet: PNG, SVG, PDF) |
| 6 | Compare two (bivariate) and composite map modes; search over indicators; rank in the card | old viewer modes; PLAN.md Phase 3 | **built** (bivariate LISA, composites, search) |
| 7 | Points from latitude/longitude, with DHS displacement buffers (2 km urban, 5 km rural) | arxiv.org/pdf/1702.08349; IPA data security protocol (GPS is PII) | **built** (`ingest/points.py`) |
| 8 | Area-weighted interpolation between other boundaries, the units and the hexagons (flagged as modelled) | PySAL tobler; R areal | **built** (`ingest/interpolate.py`) |
| 9 | Raster zonal statistics with partial-pixel weighting (night lights, population) | exactextractr; AidData GeoQuery; World Bank night-lights notes | **built** (zonal mean or sum; `anora data add FILE.tif`) |
| 10 | Boundary years and lineage: bridge data across census years (district splits) | SHRUG (Novosad); IPUMS GEOLEV; NBER w32206; LTDB | large; to plan |
| 11 | Excel import | — | **built** (`ingest/table.py`, openpyxl) |
| 12 | Spatial RD (distance to a border, segment fixed effects, an rdrobust hand-off) | Keele and Titiunik; Cattaneo, Titiunik and Yu (2026) | later |
| 13 | Re-run at several H3 resolutions (MAUP) | h3geo.org aggregation notes | open decision (Rauf) |

What researchers do not want (same sources): black boxes and clicking until a result looks good;
silent inference defaults (e.g. an automatic Conley cutoff); naive permutation placebos on
spatial data; cloud upload of sensitive data; dependence on remote servers or proprietary
licences for replication; bundling boundary files whose licence forbids redistribution.

## Where things live (for a maintainer picking this up)

- `src/anora/stats/`: the estimators (OLS, Poisson, IV, logit/probit, ordered logit/probit, multinomial logit
  (`mlogit.py`), conditional logit (`clogit.py`), Firth's logit, Tobit, Huber, gamma GLM (`gamma.py`), beta regression
  (`betareg.py`), negative
  binomial, zero-inflated and hurdle counts, Box-Cox, mixed models, splines, CR2, multiplicity), each checked against
  statsmodels, Stata or R in `tests/unit` and `tests/parity` (never edit the goldens there). `mle.py` holds the pieces
  the likelihood models share: `fit_ml` (BFGS, then Newton on the gradient's central differences) and
  `score_sandwich` (the inverse information, robust or clustered covariance, and the one check for a proper maximum,
  on the Hessian scaled to a unit diagonal), `full_rank` (collinearity judged on unit-length columns) and
  `unit_scale` (fit columns in large or small units rescaled, then map b and V back) — a new likelihood model should
  use these rather than its own copies. `classify.py`: the fit of a 0/1 model (ROC area, classification, Hosmer-Lemeshow).
- `src/anora/spatial/`: neighbours, Moran's I, LM tests, the spatial lag, error, Durbin and SAC models (GM and ML),
  local statistics (LISA, Gi* and Gi, local Geary, join counts, LOSH, Lee's L), SKATER regions (`skater.py`).
- `src/anora/analysis/explore.py` and its siblings: the Explore views, descriptive, no p-values, each with a route in
  `server/explore_routes.py` whose variables `server/plan_routes.py` blinds: `bygroup.py` (a variable within each
  group), `inequality.py` (Gini, Theil, CV, the Theil split), `segregation.py` (dissimilarity, isolation, exposure,
  Theil's H of two counts), `scale.py` (Cronbach's alpha and principal components of several variables), `decompose.py` (the Oaxaca-Blinder split of a gap between two sets of units), `rates.py` (a count's rate per population, smoothed by Empirical Bayes), `cluster.py` (Ward's clusters of the
  units on several variables, SKATER's contiguous regions via `src/anora/spatial/skater.py`, k-medoids (PAM, as R's
  pam) or k-means started from Ward's (as Stata's cluster kmeans, start(group())), each with the pseudo-F, silhouette
  widths and a profile chart of each cluster's means in SDs, drawn on the map in the categorical `--cat-*` palette;
  parity fixtures `stata_ward.json`, `stata_kmeans.json`, `r_pam.json`, `r_silhouette.json`, `spdep_skater.json`).
- `src/anora/analysis/browse.py`: the data browser (`Project.rows`, `GET /api/explore/rows`, `web/src/Browse.tsx` in the
  Data sheet): a page of the joined table at a level, sorted and filtered by the server; it withholds blinded columns itself.
- The workbench (docs/SPEC_WORKBENCH.md; docs/PLAN_WORKBENCH_CONTRACT.md fixes the shapes its parts share):
  `src/anora/workbench/` the code files (`files.py`: tree, read, write under code/ only; `table.py`: the table a file
  loads; `conjecture.py`: a logged test's file and add to main; `run.py`: run_file, the code-run event, the table read
  back, the AI providers' keys kept out of the child's environment; `variables.py`: keep, and blinding of code-made
  variables), routes in `server/code_routes.py`, the Code view in `web/src/Code.tsx` (Monaco, loaded lazily) with
  `codeApi.ts` and `stataLang.ts`; `anora rebuild` re-runs kept files. `src/anora/formula/` the formula language (parse,
  evaluate with Stata's missing rules, emit in Stata, R and Python, LaTeX), `server/formula_routes.py`,
  `web/src/Formula.tsx` (the box, in the Code view and the Data sheet) and `Notes.tsx`/`noteHtml.ts` (a note's preview).
  `src/anora/ai/` the optional AI (settings and key outside the project, providers, tools as Project methods, grants,
  the record in analyses/ai.jsonl, the loop), `server/ai_routes.py`, `web/src/Ai.tsx`. The appendix's disclosure
  sentence counts code runs and the tests an AI ran (`paper/appendix.py`).
- The navigation (docs/SPEC_NAVIGATION.md, docs/PLAN_NAVIGATION.md): `web/src/Rail.tsx` and `rail.css` are the left
  rail (Data, Explore, Plan, Test, Code, Paper; AI at its foot; a bar along the bottom on a phone) and the section
  panel docked between it and the map; the list of sections is `SECTIONS` in `App.tsx` (a new section is one entry
  there and its sheet in `panels`); its sizes and colours are the `--rail-*` and `--panel-*` tokens, and its class
  names, kept stable for a user's CSS, are listed at the top of `rail.css`. The address's `view=` is the open tab.
- Settings (docs/SPEC_SETTINGS.md): `web/src/settingsStore.ts` keeps them in the browser (`anora.settings`, versioned)
  and applies them as data- attributes and `--accent` on the root plus the user's CSS in `<style id="anora-user-css">`;
  `settings.css` turns the attributes into tokens; `Settings.tsx` is the rail's Settings section; the script in
  `web/index.html` applies the same before the first paint; `?safe` in the address applies neither.
- The browser checks: `web/scripts/verify*.cjs`, each started through `web/scripts/launch.cjs` (`VERIFY_ENGINE=chromium|webkit`,
  default chromium; the GPU flags of `tools/perf/gpu_args.cjs` on Chromium only; engine and renderer printed first).
  The write-type scripts read the project's names from `VERIFY_FIXTURE` (`web/scripts/fixture.cjs`: Pakistan's
  `fixtures/pak-ocha.json` by default, `fixtures/testland.json` for the offline project `fixtures/make_testland.py` builds).
  Testland has the CI project's districts, provinces and level names (`tools/ci/make_ci_project.py`, F2) but named
  districts and none of its four datasets, so the write-type checks do not yet run on CI's project; F5's
  `fixtures/sample.json` waits on A4's sample, and one builder for both is to be agreed with the CI lane.
  `verify_workbench.cjs` opens the Code view, the formula box, a note, Browse, Settings and the AI panel, the AI against
  `tools/ci/fake_ai.py` (a stub on 127.0.0.1 in the OpenAI format, reached through the AI's address setting).
  `verify_a11y.cjs` runs axe-core (from `tools/browser`, F2, through `NODE_PATH`) on each rail section and fails on a
  serious or critical rule a page's `fixtures/axe_baseline.json` lacks, or one naming more elements (recorded on the
  project `tools/ci/make_ci_project.py` builds).
  `verify_hosts.cjs` lists every host the page and the server reach (the server through `tools/ci/record_proxy.py`,
  which records and refuses; a canary, an AI at hosts-canary.invalid asked for its models, must reach it) and fails on
  any but 127.0.0.1 and tiles.openfreemap.org.
- `src/anora/analysis/more.py`: every on-demand check of a logged test (`*_of(ctx, e, ...)`); each is wired through
  `server/analysis_more.py` (route), `server/plan_routes.py` (outcome blinding), `api.py` (Project method), `cli.py`
  (`anora check`), `web/src/api.ts` and a Part in `web/src/ResultExtras.tsx`, and listed in `docs/API.md`.
- New statistics go only into these on-demand checks, never into the logged run (`stats/run.py`), so the log and
  its parity with Stata and R stay fixed.

## Open decisions for Rauf (3 December 2026, when the build loop stopped)

1. Light-mode `--div-3` neutral (#e7e2d8, 1.15:1 against land): darken to #d9d1c3? It also changes the residual map.
2. k-medoids ties: about 45 of 17,000 integer-data cases pick other medoids than R's pam (summation order); full
   parity would cost about 8x the time.
3. Distance bands: sphere (now) or the WGS84 ellipsoid as spdep (about 0.3% apart at the edge); keep the cap of 100
   neighbours a unit on average, or let the user set the band.
4. Gi*: a unit with no neighbour is left out; spdep gives Gi* of it alone.
5. Box and percentile map ties: mapclassify's rule (now) or GeoDa's.

Known limits: the Explore charts added on 2-3 December (rates, map classes, clusters' profile) are read in a browser by
`verify_explore.cjs` (PLAN_1_0 F7) on Testland only; the full test suite was last run before them (only the touched
test files since). The browser checks of PLAN_1_0 F4, F5, F7, F8, F14, F15 and A10 have run on Chromium on Testland
in the sandbox only: their named runs in CI, on WebKit and on the Pakistan copy are still to be made, so those tasks
stay open until they are.
The Browse table (11 December 2026) was checked by `tsc` and its own tests only; it has not been opened in a browser.
The workbench (11 December 2026: the Browse table, the Code view, the formula box and notes preview, the AI panel) was
merged from five parallel builds and checked by `tsc`, the build and the touched test files only: none of it has been
opened in a browser, and the full test suite has not been run since. Rauf postponed both until the laptop is on a
charger. Not built: a variable kept from a file holding a formula-box line does not yet record the formula and its
LaTeX in its codebook entry (spec 7 C); the inserted line would need to carry the formula, e.g. as a comment.
