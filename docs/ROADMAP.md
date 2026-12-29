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
- Writing a project's files (PLAN_1_0's alpha gate, no bug that loses project data): `atomic`, `write_text` and
  `write_bytes` in `src/anora/project.py` write a temporary `.<name>.<hex>.anora-tmp` beside the file, fsync it and
  `os.replace` it in, so a crash or a full disk leaves the old file; a file a person keeps is written through them.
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
  Since decision 12's layout (Rauf, 26 December 2026): the header is one 44 px line whose start is the rail's head
  (`RailHead` in `Rail.tsx`: the mark over the rail, the study's title and facts beside it; the wordmark
  is on the start screen only, by Rauf's ruling); the theme is in Settings and the palette; a panel snaps to 420 or 720 px (`SNAP_WIDTHS`, Code at 60vw with no edge); on a phone the bar is the reader's
  (`READER` in `App.tsx`: result, log, map, Review, Settings) and any other view shows `.rail-elsewhere`'s sentence.
- The map follows the open column (PLAN_1_0 0.2): `web/src/Follow.tsx` (what Explore or the result shown asks the map
  to draw; `FollowLine`, "Following: <id> / <variable>" with its pin and residuals toggle, in the header's `.actions`),
  applied by `App.tsx`; the refit to the space left is `MapHandle.refit` in `MapView.tsx`; `web/scripts/verify_follow.cjs`.
- Software WebGL (PLAN_1_0 0.3): `hexagonsOff` and the `.software-line` in `App.tsx` (the hexagons off, its Browse and
  "Turn hexagons on"), `MapView`'s `outlines`, Settings' Hexagons (`hexagons` in `settingsStore.ts`); the entry in
  docs/INSTALL.md; `web/scripts/verify_software_gl.cjs`. Half its check is open: the frame times on Rauf's laptop under
  SwiftShader with the fallback (`tools/perf/measure.cjs`, `VERIFY_SOFTWARE_GL=1`), for PLAN_1_0's budget row, are not measured.
- Settings (docs/SPEC_SETTINGS.md): `web/src/settingsStore.ts` keeps them in the browser (`anora.settings`, versioned)
  and applies them as data- attributes and `--accent` on the root plus the user's CSS in `<style id="anora-user-css">`;
  `settings.css` turns the attributes into tokens; `Settings.tsx` is the rail's Settings section; the script in
  `web/index.html` applies the same before the first paint; `?safe` in the address applies neither.
- The settings file (PLAN_1_0 0.4; SPEC_SETTINGS Call 6, replacing Call 1): `<settings folder>/settings.json` through
  `anora.userconf` (`PAGE_CHOICES`, `check_settings`, `set_page_settings`) and GET and PUT `/api/settings`
  (`server/user_routes.py`, on a project's server and the launcher's); `settingsStore.ts` reads it after the first
  paint (the browser's `anora.settings` is that paint's copy, `anora.settings.unsent` the changes the file has not
  taken) and moves an older browser's settings into it once, under the file's fields; the panels' widths (`Rail.tsx`)
  and the map's classes (`Data.tsx`) are settings now. `tests/unit/test_settings_file.py`,
  `web/scripts/verify_settings_file.cjs` (a port change, the launcher, `?safe`, a refused change). The column drawn
  on the map is the project's (SPEC_SETTINGS Call 7, Rauf, 27 December): `build/view.json` through GET and PUT
  `/api/view` (`server/view_routes.py`), read by `useDataLayer` in `Data.tsx`, which moves the browser's old
  `anora.layer` once; `tests/unit/test_view_route.py`, the last step of `verify_settings_file.cjs`.
- The launch's session (Rauf's ruling of 27 December, replacing PLAN_1_0 0.4 LAUNCH-TOKEN's token in the page):
  `src/anora/server/token.py` (`Session`: a secret and one-time codes, made at each start, `anora open`'s in `serve`,
  `anora start`'s in `serve_launcher` and taken by the project it mounts); the address opened and printed is a one-time
  link (`?once=<code>`), which `WriteGuard` answers with the cookie `anora_<port>` (HttpOnly, SameSite=Strict, Path=/)
  and a 303 to the same view; a change needs the cookie and `X-Anora: 1` (`WRITE_TOKEN` in `web/src/api.ts`); Enter in
  the server's terminal prints a new link; `vite.config.ts` forwards the link under `npm run dev`; the checks get the
  cookie from the printed link (`web/scripts/token.cjs`, `launch.cjs`, `tools/ci/browser_checks.sh`); the unit tests'
  servers take every request as holding it (`tests/conftest.py`), `tests/unit/test_launch_token.py` the real check.
  docs/SPEC_LAUNCHER.md says what it does not keep out (the link briefly in `ps`; other ports of 127.0.0.1 are sent
  the cookie).
- The AI's key (PLAN_1_0 0.4 KEYCHAIN; SPEC_WORKBENCH Call 17, replacing Call 10): in the OS keychain through `keyring`
  (the `ai` extra, brought by `server`; service `anora`, account `ai-key`), in `src/anora/ai/settings.py` (`keychain`,
  `_moved` for a key an older Anora left in `ai.json`); `ai.json` holds it only where no backend exists; the AI panel
  (`web/src/Ai.tsx`) names the place. `tests/unit/test_ai_keychain.py` on an in-memory backend (`tests/conftest.py`
  gives every other test "no keychain"). Open: the real macOS Keychain, Windows Credential Manager and a Linux
  desktop's Secret Service are untested (headless sandbox); to be tried on Rauf's Mac and the Windows laptop.
- The identity, "Sheet" (decision 12): `web/src/tokens.css` (paper, ink, pencil blue, the ochre seal, light and dark,
  each pair's contrast written there; flat edges), `web/src/fonts.css` (Source Serif 4 and Geist Mono, latin, from
  the pinned `@fontsource-variable` packages), `web/src/Mark.tsx` (the seven-cell mark; `web/index.html`'s favicon is
  its 16 px form), `.seal` and `.seal-soft` in `app.css` on what is recorded; `web/scripts/sheet.check.ts`
  (`npm run check:sheet`, CI's web job) holds them to it. PLAN_1_0's 0.4 Sheet row stays open, though its automated
  checks pass (`web/scripts/verify_exports.cjs` makes every export kind, light and dark: the map's figure as PNG, SVG
  and PDF, every Paper output in each format, the log and the replication package, and finds no `--accent`, `var(--`
  or colour of the person's CSS in any; axe finds no serious or critical rule in
  `web/scripts/fixtures/axe_baseline.json` since the palette button's name holds its visible "Ctrl K", nor in the
  forced colours of `web/scripts/verify_forced_colors.cjs`, Chromium's High Contrast): the VoiceOver and NVDA passes,
  High Contrast on Windows itself and WebKit not run. Also left: the serif in exported figures (`figure.ts` sets Helvetica, the PDF's
  standard font, so a PDF needs no embedded face) and in the methods paragraph (previewed as its Markdown or TeX
  source); the 32 px headline number (no view shows one yet); the log's hash sealed once anchored; `.tag-accent`'s
  status tags still in the blue.
- The table composer (PLAN_1_0 0.4): `src/anora/paper/labels.py` reads and writes each project's `paper/labels.toml`
  (row labels, term order, control and constant rows left out; read by `paper/tables.py` only), served by
  `GET`/`PUT /api/paper/labels` in `server/paper_routes.py`; `web/src/Composer.tsx` (with `paperApi.ts`) is its view
  in `Paper.tsx`, where each output has one Export menu and one Copy and the outputs the ticked tests do not allow
  are listed under "Not offered"; figures name the log in their metadata (`figure.ts`'s `withText`, SVG `<metadata>`,
  PDF Subject; `coefplot.py`'s `<metadata>`), and `FigureSheet.tsx` previews a figure at its true size;
  `web/scripts/verify_paper.cjs` checks them in `tools/ci/browser_checks.sh`. pdflatex compiles the composed table
  in CI (`test_the_composed_table_compiles`); the row's check stays open until a composed table goes into Overleaf
  by hand. `web/src/order.ts` merges a table's row order into the project-wide one (`npm run check:order`).
  The replication package carries the file byte for byte as `paper/labels.toml` (`export/package.py`, its manifest).
- The paper anchors its log (PLAN_1_0 0.4): `src/anora/analysis/anchor.py` ("Commit and record": a git commit of
  `analyses/log.jsonl` alone, refused in one sentence outside git; the mailto: link; each an appended `anchored`
  event, which `nextchecks.place` gives the plate's Anchor line), served by `GET`/`POST /api/paper/anchor` in
  `server/paper_routes.py`; `web/src/ChainBadge.tsx` is the chain badge in the header's `.actions`; the methods
  paragraph's last sentence (`paper/methods.py`'s `anchor_sentence`) and numbers.tex's `\anoraLogHash`,
  `\anoraLogLines` and `\anoraVersion` (`paper/numbers.py`'s `log_macros`) name the log; `CITATION.cff` cites Anora.
- Every git command Anora runs in a project's folder (anchor, the backup line, review, the merge driver's install, the
  author's name) goes through `src/anora/gitrun.py`: no monitor, hook, filter or signing program of the folder's own
  runs, and a read takes no lock (`tests/unit/test_gitrun.py` fails on a `["git", ...]` anywhere else).
- `uv.lock`: every Python package's version, for macOS, Windows and Linux (`uv sync --locked` installs it; after a
  change to `pyproject.toml`, `uv lock` and commit both; docs/SETUP.md step 2).
- CI: `.github/workflows/ci.yml` (python, web and browser jobs; docs/PLAN_1_0.md "Quality gates");
  the browser job's project is `anora demo`'s sample, and `tools/ci/make_ci_project.py` builds Testland offline (through
  `web/scripts/fixtures/make_testland.py`) for the four checks that write a plan of their own (`NO_PLAN_BASE`);
  `tools/ci/browser_checks.sh` runs every browser check, each on a fresh copy with its own server;
  `web/scripts/views.json` maps every view and rail item to the check and selector that open it, the rest exempt with a
  reason, held to the tree by `tests/unit/test_view_inventory.py` (the 0.2-0.3 gate's "every view checked");
  `tools/browser/` holds its Playwright.
  The goldens guard (F3): `.github/CODEOWNERS` (Rauf for the goldens, tolerances, `stats/run.py`, `codegen/`) and
  `tools/ci/parity_change.sh BASE` (red without a `parity change:` line; `ci.yml`'s python job).
  `tools/ci/audit_compare.cjs` holds `npm audit` to the triage in docs/findings/npm_audit_2027-01.md (lower its
  `audit-baseline` line when a finding is fixed). `.github/workflows/nightly.yml`, nightly on `main` only: F2's
  python job on the whole suite but Stata, R and network, its web job, and every browser check script that runs on
  the CI project (`tools/ci/browser_checks.sh`, three times); its `full` job (PLAN_1_0 0.5's matrix), macOS arm64 and Windows
  x64: the whole suite with R (sandwich, lmtest; no Stata on hosted runners) and the web build with its checks.
  Its `wheel` job runs A1's `tools/check_wheel.sh` daily, and its `audit` job, weekly (Mondays), `npm audit` against
  the record and `uvx pip-audit` on the constraints exported from `uv.lock`.
  Its `canary` job, on that weekly run: `tools/ci/canary.py` asks for every pinned URL and checks its SHA-256 and size
  (PLAN_1_0 P5; a new pinned download joins its `collect()`, which `tests/unit/test_canary.py` holds to its sources).
  `audit-baseline` line when a finding is fixed).
- Removing data (decision 5): `src/anora/ingest/remove.py` (what holds a dataset, discard to `build/discarded/<date>/<key>/`
  with its Undo, the retired list `recipes/retired.tsv`, kept out of the recipe so data ids stay), its routes at the
  end of `server/ingest_routes.py`, `anora data discard|retire|restore`, the card's part in `web/src/Remove.tsx`
  (each picker leaves out `retired`), checked by `web/scripts/verify_remove.cjs`.
  the CI project (`tools/ci/browser_checks.sh`, three times).
- The version: `__version__` in `src/anora/__init__.py` (the wheel takes it; `web/package.json` repeats it;
  CHANGELOG.md heads with it); `src/anora/buildinfo.py` adds the commit and lock from the release job's `_build.py`.
  `tools/release/write_build.py` writes that gitignored `src/anora/_build.py` (HEAD's 40 hex, uv.lock's SHA-256) in
  `release.yml` and `wheel.yml` before the build; `tools/check_wheel.sh` holds the installed `anora --version` to them.
- `tools/release/rebuild_check.py [COMMIT] [--against WHEEL]`: the wheel built twice from one commit in fresh worktrees
  with release.yml's steps, compared by SHA-256, every zip difference listed (PLAN_1_0 P6, the 1.0 gate's "rebuilt from
  its tag"); `release.yml` runs it against the wheel it publishes, with `SOURCE_DATE_EPOCH` the commit's time for the
  whole job; `tests/unit/test_rebuild_check.py`; what differed: docs/findings/rebuild_2026-12.md.
- `src/anora/server/port.py`: the server's port (`bind_port`: 127.0.0.1, the asked port or the next free one up to
  8799, listening before `serve` prints its ready line).
- `tools/perf/ready.py <project>`: the "Server ready" budget (PLAN_1_0 G3): `anora open` on a free port, no browser,
  timed to the first 200 from `/api/project`, each run's server stopped; numbers in docs/findings/green_floor_2027-01.md.
- `tools/perf/budgets.py`: the plan's machine-independent budgets as data (sample built, 15 s CI or 5 s reference;
  wheel 10 MB; server ready 3 s), each measured against its own, exit 1 when one is over; `ci.yml`'s demo step and
  `wheel.yml` run it. The GPU rows are left out (no self-hosted job).
- `src/anora/applog.py`: Anora's own log file, `<settings folder>/logs/anora.log` (five of 1 MB; the versions at
  start, warnings, and each failing route's type and frames, never its message), started by `serve`.
- The browser checks: `web/scripts/verify*.cjs`, each started through `web/scripts/launch.cjs` (`VERIFY_ENGINE=chromium|webkit`,
  default chromium; the GPU flags of `tools/perf/gpu_args.cjs` on Chromium only; engine and renderer printed first).
  The write-type scripts read the project's names from `VERIFY_FIXTURE` (`web/scripts/fixture.cjs`: Pakistan's
  `fixtures/pak-ocha.json` by default, `fixtures/testland.json` for the offline project `fixtures/make_testland.py` builds,
  `fixtures/sample.json` for `anora demo`'s sample, whose files in `fixtures/sample/` `fixtures/make_sample.py` writes
  from Testland's under the sample's names). The sample is CI's project, so the write-type checks run on it in CI
  (`verify_p_rule`, `verify_parent_map` and `verify_remove` too, on the fixture's few units, its parents file and its
  values file), but for `verify_plan`, `verify_explore`, `verify_care` and `verify_workbench`, which write a plan of
  their own and run on Testland.
  `verify_workbench.cjs` opens the Code view, the formula box, a note, Browse, Settings and the AI panel, the AI against
  `tools/ci/fake_ai.py` (a stub on 127.0.0.1 in the OpenAI format, reached through the AI's address setting).
  `verify_a11y.cjs` runs axe-core (from `tools/browser`, F2, through `NODE_PATH`) on each rail section and fails on a
  serious or critical rule a page's `fixtures/axe_baseline.json` lacks, or one naming more elements (recorded on the
  project `tools/ci/make_ci_project.py` builds).
  `verify_forced_colors.cjs` opens the same views in forced colours (High Contrast as Chromium emulates it, light and
  dark) and fails on a serious or critical axe rule, a control with no boundary that shows, a pressed or current item
  that looks as its siblings do, a Tab stop with no ring, or text in a transparent colour.
  `verify_hosts.cjs` lists every host the page and the server reach (the server through `tools/ci/record_proxy.py`,
  which records and refuses; a canary, an AI at hosts-canary.invalid asked for its models, must reach it) and fails on
  any but 127.0.0.1; it is also the ledger's privacy test (below).
- `src/anora/analysis/more.py`: every on-demand check of a logged test (`*_of(ctx, e, ...)`); each is declared once in
  `src/anora/analysis/registry.py` (PLAN_1_0 0.2), which makes its route (`check_route` in `server/analysis_more.py`),
  blinding entry (`PER_TEST` in `server/plan_routes.py`; the map's copy of its layer rule is `blindedColumn` in
  `web/src/Data.tsx`, used by `useDataLayer` and `useMulti`), Project method (`_check_method` at the end of `api.py`),
  `anora check` entry (`cli.py` `CHECKS`), "All checks" row and palette command (`GET /api/analyses/checks`, read by
  `web/src/checks.tsx`) and its row in the generated `docs/CHECKS.md`; its fetch in `web/src/api.ts`, its Part in
  `web/src/ResultExtras.tsx` (keyed in `ResultCard.tsx`'s `parts`) and its `docs/API.md` row stay by hand;
  `tests/unit/test_registry.py` fails until each is there.
- The methods reference, `docs/CHECKS.md` (README's estimator paragraph points there): each check's `reference` and
  `proved_by` (the tests that compare it with Stata, R, PySAL or statsmodels, or "none yet") in `registry.py`, and
  `ESTIMATORS` there for what every logged test reports; `tests/unit/test_registry.py` collects every proving test.
- The comparisons with statsmodels, scipy, esda and spreg of what only the viewer's goldens, or nothing, backed (the
  added-variable plot, the residual correlogram, Moran's I of the residuals, the joint Wald test, fragility, the rank
  correlations, Benjamini-Hochberg): `tests/unit/test_reference_checks.py`; esda's and spreg's numbers in
  `tests/unit/esda_moran_resid.json`, made outside the project's environment by the script in the test's docstring.
- "Read with care"'s order (PLAN_1_0 decision 20): `care_order` in `src/anora/analysis/flags.py` (`CARE_ORDER`), applied
  at display in `analysis/jobs.py` `entry_view` (the page, the package's `results/log.json`) and `api.py` `flags`;
  `flags()` and the log are unchanged; `ReadWithCare` in `web/src/ResultExtras.tsx` shows three, "and N more" and
  "Exploratory"; `web/scripts/verify_care.cjs`.
- The result plate (PLAN_1_0 0.3): `web/src/Plate.tsx` (parts A to E, the closing line, the receipt; `AllChecks`, the
  checks by question) and `plate.css`, placed by `web/src/ResultCard.tsx` (whose `checks` list says which check applies
  to which test and why not); Next checks by the fixed table in `src/anora/analysis/nextchecks.py` (`RULES`, decision
  3's thresholds), served with the receipt's log line and rerun events at `GET /api/analyses/{id}/plate`
  (`server/analysis_more.py`); `web/scripts/verify_plate.cjs`.
- The voice (PLAN_1_0 0.4): a form's one sentence and its "Why" in `web/src/Why.tsx` (`Lead`); what would make a refused
  test possible in `web/src/refusal.ts`, held to `valid_spec`'s messages by `web/scripts/voice.check.ts` (`check:voice`).
  Settings' CSS box and its tokens sit under "Advanced: your CSS" (`web/src/Settings.tsx`); exports ignore user CSS
  through `withoutUserCss` in `web/src/settingsStore.ts` (the figure's colours; MapView's PNG copy repaints under it).
  `web/scripts/verify_exports.cjs` (in `tools/ci/browser_checks.sh`) makes every export kind and fails on `--accent`,
  `var(--` or the colour a person's CSS gave the tokens.
  Browse one key away: "b" in `App.tsx`'s page keys (`onKey`) and the palette's `do:browse`, opening `DataStart.browse`.
- The sample (`anora demo FOLDER`): `src/anora/sample/country.py` draws the made-up country (4 provinces, 48
  districts, seed `SEED`) and its three datasets into the project's `made_up/`; `src/anora/sample/__init__.py` builds the
  project from them through the local provider and imports the datasets under `anora.author.fixed("sample")`; the
  generated study is `src/anora/sample/study.py` (the log begun by `anora.analysis.log.begin` with its "note", the
  sealed plan, six tests, `paper/table_1.*`, `package/`, the project's README.md).
- The launcher (`anora start`, PLAN_1_0 0.2, decision 1; docs/SPEC_LAUNCHER.md): `src/anora/server/launcher.py` (the
  start screen's `/api/start` routes, the sample, New study and frame-build jobs, the chosen project's app mounted
  under `/p/<id>/` in the launcher's process by `ProjectMount`, one at a time), `web/src/Start.tsx` and `start.css` (drawn by `main.tsx` for the launcher's marked page);
  recent projects in `recent.json` beside user.json (`anora.userconf`), a card's course kind from `anora.course.kind`; cancellable jobs through `Jobs.submit(...,
  handle=True)` in `analysis/jobs.py`, a download's progress and mid-file stop through `anora.fetch.on_chunk`, the
  frame build's steps through `cli.build_project(p, step)`; `tests/unit/test_launcher.py`, `web/scripts/verify_start.cjs`.
  New study's steps 2 and 3 (the level-0 parts and the label; each resolution's hexagons and map data before choosing):
  `src/anora/server/study_steps.py` (`POST /api/start/parts` and `/api/start/hexagons`, the boundaries read held until
  the build; `project.copy_sources` copies their files in), `tests/unit/test_study_steps.py`.
  Verify a package (Anora's `verify_package.py` on a package's folder or .zip): `src/anora/server/package_check.py`
  (`POST /api/start/verify`), `tests/unit/test_package_check.py`.
  Checkpoints and Resume (PLAN_1_0 RESUME; docs/SPEC_LAUNCHER.md): `src/anora/resume.py` (the checkpoint, its Calls),
  waiting, Stop and Resume in `analysis/jobs.py`, partial downloads in `fetch.py`, a project's tests and runs in
  `server/resume_routes.py`; checkpoints under the settings folder's `jobs/` and a project's `build/jobs/`;
  `web/src/Unfinished.tsx`, `resumeApi.ts`; `tests/unit/test_resume_*.py` against `tools/ci/standin.py`,
  `web/scripts/verify_resume.cjs`.
  The base path (decision 12): every API address in the front end through `apiUrl` in `web/src/api.ts`, guarded by
  `web/scripts/api.check.ts` (`npm run check:api`, CI's web job); Vite's `base: "./"` in `web/vite.config.ts`.
- Initials in new ids (decision 4): `src/anora/userconf.py` keeps them in user.json in the settings folder;
  `anora.author.prefix` picks a new id's prefix (`analysis/log.py` `_next_id`); `anora config initials`,
  `server/user_routes.py` (GET/PUT /api/user), `web/src/Initials.tsx` (Settings, and the form's prompt) write them.
  `web/scripts/verify_initials.cjs` checks the prompt on the sample (`anora demo`); A9's named check,
  `verify_conjecture.cjs` with the prompt (VERIFY_INITIALS), passes on Testland now that F5 is done: both run in
  `tools/ci/browser_checks.sh`, each with a throwaway settings folder (PLAN_1_0 LEFT-5).
- The wheel (door A): `hatch_build.py` puts the built `web/dist` into a release wheel as `anora/web` (an editable
  install goes without it); `src/anora/server/app.py` serves `anora/web` first (`PACKAGE_WEB_DIST`), then a checkout's
  `web/dist`; `tools/check_wheel.sh` (run by `.github/workflows/wheel.yml`) builds the wheel, installs it with the
  constraints file, runs `anora demo` and `anora open` and fetches the page. Monaco's TypeScript service is aliased to
  `web/src/monacoNoTs.ts` in `web/vite.config.ts`, so its 6.96 MB worker is not built.
  Before serving, check_wheel.sh reruns the sample's first test, exports and verifies its package as a zip, and must
  fail a copy with one estimate changed by `tools/release/change_estimate.py` (A3, the 1.0 gate's first result).
- A release: `.github/workflows/release.yml` (on a pushed `v*` tag, or by hand) builds the wheel, the
  constraints file from `uv.lock` and `SHA256SUMS`, checks them with `tools/check_wheel.sh` and, run on a tag,
  attaches them to a draft release; `docs/INSTALL.md` is the one page a person follows with those three files. Both
  are A3 but for its check, G2, which has not been run.
- Door B, the spike (PLAN_1_0 0.3): `desktop/` (a Tauri 2 shell, `src-tauri/src/main.rs`, running
  `sidecar/anora_sidecar.py` with python-build-standalone; `scripts/build.sh` for the bundles); what it measured and
  what failed is `docs/findings/door_b_spike.md`. The Linux half and the build tooling, not the task done: its check
  (the `.exe` on the Windows laptop, non-admin) and the `.dmg` are Rauf's.
- Door B made usable (PLAN_1_0 0.5, DOORB-05): the webview's rules in `desktop/src-tauri/src/rules.rs` (what it may
  show, what the system opens: `http`, `https` and `mailto` (Rauf, 27 December 2026); where a download waits),
  the manual's way back to the app in `manual/theme/main.html`, wired in `main.rs` (save dialogs, new windows, single instance);
  `desktop/scripts/drive.py` checks them; the findings in `docs/findings/door_b_spike.md` (its 0.5 section). Remove
  Anora's settings: `src/anora/userstate.py` (what Anora wrote in its settings folder, and the AI key), `POST
  /api/settings/remove` in `server/user_routes.py`, the button in Settings' About (`web/src/Settings.tsx`), the Windows
  uninstaller's box (`desktop/src-tauri/windows/hooks.nsh`, `English.nsh`; the sidecar's `--remove-settings`).
  The installers' build by hand: `.github/workflows/desktop.yml` (Linux, Windows, macOS arm64 and x64, unsigned);
  what the sidecar leaves out to fit 300 MB is in `desktop/scripts/build_sidecar.sh`.
- Parent mapping (decision 18): `src/anora/ingest/recipe.py` (`parent_proposals`, `map_parent`, `unmap_parent`;
  each mapping one verdict with `by` and its rows in `matches/<key>.parents.json`, replayed by `_import`), the
  `mapped` argument of `match.py`'s `match_one`, the `/api/datasets/{key}/parents` routes in
  `server/ingest_routes.py`, `web/src/ParentMap.tsx` in the match review; `web/scripts/verify_parent_map.cjs`.
- The one drop zone (PLAN_1_0 0.2): `web/src/DropZone.tsx` (`FileDrop` in Data's Add data, `MapDrop` mounted in the
  map's stage by App, the extensions read and the refusal of others); the data sheet sends each upload to its step:
  a table to matching or, as points, `PointsFields`, a raster to `RasterStep`, polygons to `PolygonsStep` (or Boundary
  years) in `web/src/AddSteps.tsx`, lines to `Lines.tsx`; all through `POST /api/datasets/{key}/add`
  (`server/ingest_routes.py`). `verify_data.cjs` drops `web/scripts/fixtures/testland/`'s workbook, GeoTIFF and points
  (`make_dropzone.py` writes the first two).
- The upload limit (PLAN_1_0 0.1 Alpha gate, P5 (1)): `MAX_BODY_BYTES` and `WriteGuard` in `server/app.py`, whose 413
  for `POST /api/datasets` is `too_large` in `server/ingest_routes.py`; the page's copy, `MAX_UPLOAD_BYTES` in
  `web/src/api.ts` (pinned by `tests/unit/test_server_data.py`), checked before sending by `tooLarge` in `DropZone.tsx`.
- A CSV's reading (PLAN_1_0 0.2, separators and encodings): `Dialect`, `dialect_of`, `decode` and `sniff` in
  `src/anora/ingest/table.py` (UTF-8, UTF-16 with its mark, Windows-1252, Latin-1; commas, semicolons, tabs; a decimal
  point or comma, applied by `numeric_column(..., decimal)`); the recipe's `[source]` records `encoding`, `delimiter`
  and `decimal` only when not the default (`Recipe.dialect`, `recipe.reading`), so older recipes are unchanged; the
  preview's `dialect` (`server/ingest_routes.py`) and its "Read as" choices in `web/src/Data.tsx` (`ReadAgain` in
  `DropZone.tsx` when the reading proposed does not fit); tables, points, bridged tables and `--polygons` values
  tables take it, as `anora data add --encoding --delimiter --decimal` (refused for the other kinds).
- The codebook edited in the app and dataset health (PLAN_1_0 0.3): `edit_codebook` in `src/anora/ingest/recipe.py`
  writes one column's fields to `recipes/<key>.toml`, the record (a logged test that read the dataset is then stale by
  its data id; the log is never rewritten); `src/anora/ingest/health.py` counts each dataset's keys, checks, modelled
  columns and stale tests; `GET /api/datasets/health` and `PUT /api/datasets/{key}/codebook` in
  `server/ingest_routes.py`; `web/src/Health.tsx` and `web/src/Codebook.tsx` on each card of Data's list.
- The p rule for checks (decision 2): `withhold_p` in `src/anora/analysis/more.py` (with `RANK_P`, the checks whose p is
  a rank), applied once in `server/analysis_more.py`'s `refit` and in `paper/checks.py`'s table; `web/src/PRule.tsx`
  (the note, "Show anyway", `heldAt`) in each Part of `ResultExtras.tsx`; `web/scripts/verify_p_rule.cjs`. The Python
  API wraps each check with it at the end of `src/anora/api.py` (`P_RULE`, `show_p=True`; `anora check --show-p`), and
  `more.curve` withholds a clustered specification's p below 10 on G − 1 (`_few_clusters`, `show_p`); the page's curve
  has no note or "Show anyway" for it yet.
- New statistics go only into these on-demand checks, never into the logged run (`stats/run.py`), so the log and
  its parity with Stata and R stay fixed.
- `PARITY.md`: every change to a golden or a tolerance, with its ruling (committed; each release's parity receipt,
  G1, adds a row); `tools/goldens/k1_leverage1.cjs` re-records the leverage-1 rows (decision 17).
  `tools/release/parity_receipt.py --tag vX` runs `pytest tests/parity tests/unit` with a JUnit report (or reads one,
  `--junit`), writes the receipt to `build/` and prints the row; it never edits PARITY.md; `tests/unit/test_parity_receipt.py`.
  Its largest-difference column (PLAN_1_0 P6): `tools/release/largest_diff.py`, a pytest plugin (`-p largest_diff`), wraps
  `goldens.close` and `runlocal.compare` without changing a result and records each file's largest passing difference;
  release.yml's parity-receipt job attaches the receipt, its JSON and that record to the draft release on a v* tag.
- Re-recording the goldens (PLAN_1_0 A14): `tools/goldens/make_goldens.cjs` takes `PAGE`, `OUT`, `SPECS` and `CURVE`
  from the environment (unset: the Pakistan goldens); `tools/goldens/compare_goldens.py MANIFEST OUT` says how each
  re-recorded file differs (bytes, JSON text, leaves); `tests/unit/test_goldens_tools.py`.
  `tools/goldens/sample_page.py OUT.html` writes the viewer's page with the sample's tables in place of Pakistan's
  and two lines of its code changed (`CHANGES`), into `build/goldens/`, never committed; `tests/unit/test_sample_page.py`.
  `tools/goldens/specs_sample.cjs`: the sample's 20 specifications (which of `specs.cjs` are left out, and why, at its head).
  The synthetic goldens: `tests/parity/synthetic/` (`golden/`, `GOLDEN.sha256`, README.md: how they were made), held to
  Anora's engine on the sample by `tests/parity/test_synthetic.py` with test_run's rules (no tolerance of its own).
  What the first try found and what is left: docs/findings/synthetic_goldens_2026-12.md.
- `src/anora/analysis/unit_names.py`: units named by id where the boundaries may not be redistributed (decision 16):
  `run_and_log` runs such a test on `ids_context`, the Log view (`GET /api/analyses`) names them again (`on_screen`).
- The basemap (decision 11): Natural Earth 1:50m in `web/public/basemap/` (pinned in its `SOURCE.md`, rebuilt by
  `tools/basemap/build_basemap.py`, credited in `THIRD_PARTY_NOTICES.md`), drawn by `bundledParts` in `web/src/basemap.ts`;
  OpenFreeMap only when chosen in Settings (`basemapSource`); `verify.cjs` fails on any request to a host but 127.0.0.1.
  The plain map ("None", or the bundled files missing) is `plainParts`; its "Basemap: none" goes in the attribution strip
  (`basemapLine` in `web/src/MapView.tsx`), checked by `verify_maps.cjs ... offline`.
- The network ledger and the Content-Security-Policy (PLAN_1_0 0.3, decision 11): `src/anora/ledger.py` (the lines,
  in `logs/ledger.jsonl` of the settings folder, outside every project; the opt-ins in `network.json` there; `csp()`),
  written by `fetch.py`, `ai/providers.py` (no prompt), `codegen/runlocal.py` (Stata and R reruns as "may use the
  network"; `r_install`, only sandwich and lmtest, after a yes in `web/src/ResultCard.tsx`), `workbench/run.py` and
  `export/verify.py` (their Stata and R runs, "may" too); the policy middleware and
  `/api/ledger`, `/api/network`, `/api/tools/r/install` in `src/anora/server/ledger_routes.py` (the first two pass a
  read-only project's write guard, `SETTINGS_WRITES` in `server/app.py`); the page's side
  (the basemap choice told to the server when the person changes it, one reload when it widens, a loading page
  following the server's grant; hosts its policy allows counted; refusals reported) in
  `web/src/ledger.ts`; Settings' Network group in `web/src/Network.tsx`. Checked by `tests/unit/test_ledger.py`,
  `verify_hosts.cjs` (127.0.0.1 only; a fetch to example.org refused; R's packages absent, installed after a yes and
  present, with CI's stand-in R `tools/ci/fake_rscript.py`) and `verify_maps.cjs ... offline` (the policy on and off
  with the choice). The start screen (`server/launcher.py`) carries the same policy through the same middleware
  (`test_launcher.py`, `verify_start.cjs`).
- The updater (PLAN_1_0 P6, decision 15): `src/anora/updates.py` (the feed from pyproject's `[project.urls]` Repository, `ANORA_UPDATE_FEED`, PEP 440 order, `updates.json` in the settings folder, one ledger line a check), its routes in `src/anora/server/update_routes.py`, Settings' About part and the status line's question in `web/src/Updates.tsx`; `tests/unit/test_updates.py`, `verify_updates.cjs`.
- The OS proxy settings, PAC included, and the OS trust store (PLAN_1_0 0.3): `src/anora/netsettings.py`
  (`proxy_for`, `ssl_context`, `session`; truststore and pypac, chosen in `docs/findings/proxy_and_trust_store.md`),
  used by `fetch.py` and `ai/providers.py`; on Linux by `tests/unit/test_netsettings.py`. Not done until the plan's
  check runs: on the Windows laptop (the CA in the Windows store only, "Use a proxy server", then "Use setup script")
  and on the Mac, its result in that findings file; the Windows store, the Keychain and the OS proxy and PAC reads
  are not yet run anywhere.
- Door C and Ready to submit (PLAN_1_0 0.4): `src/anora/export/verify_package.py` (standard library only), copied
  into every package by `export/package.py` (the README's "If a SHA-256 does not match"); Ready to submit in
  `src/anora/export/submit.py` (build, verify_package.py and `anora verify` on the zip in clean folders, the referee's
  view `build/exports/<name>.referee.md` by fixed rules), served as `POST /api/export/submit` in
  `server/export_routes.py`, its button `web/src/Submit.tsx` (mounted at the foot of Paper). Checked by
  `tests/unit/test_verify_package.py` and `tests/unit/test_submit.py`.
- Merging logs (PLAN_1_0 MERGE, decision 6): `src/anora/analysis/merge.py` (`merge_texts`: ours, then theirs' new
  lines unchanged, then one merge line with two parents, BH family sizes and id aliases; the refusals; `driver`, run by
  git as `anora log merge-driver %O %A %B %P`; `install`, the .gitattributes line and `merge.anora-log` in .git/config,
  only when asked: `anora log merge-driver --install`); aliases read by `read_lines` in `analysis/log.py`; the v3
  checker in `analysis/verify_log.py` (packages carry it); `format_version` 2 (`project.FORMAT_VERSION`, new projects
  `NEW_FORMAT` 1, written by `install` once a merge is done, as git's merge commit cannot carry the driver's change,
  and read from a merged log by `project._merged`); `along` in `analysis/log.py` carries a state along each line's
  own ancestry, so `prereg.labels`, `nextchecks.place` and `rounds.state` never put a merged branch's test under the
  other side's seal or round; `tests/unit/test_log_merge.py` holds the 0.4 gate (two git branches of the sample
  merged). Open: a test id logged on both branches still stops git on `analyses/units/<id>.json` (add/add), resolved
  by hand as `docs/TROUBLESHOOTING.md` says.
- Format fixtures (PLAN_1_0 P5): `tests/formats/<version>/` (the sample at format 1, a merged copy at format 2,
  `fixtures.json`), written once per release by `tools/release/save_format_fixture.py <version>` and kept for every
  1.x; `tests/unit/test_formats.py` opens, verifies and reruns each with the current build; release.yml fails a tag
  whose fixtures are not committed. The Calls: docs/SPEC_PHASE_0_1.md section 3, "Format fixtures".
- Review after a pull (PLAN_1_0 REVIEW-AFTER-PULL): `after_pull` and `moved_p` in `src/anora/analysis/review.py`
  (per person, new and hidden tests, each adjusted p moved; a merged log compared by line hash). R first for an
  R-using co-author: `code_langs` there (nothing records a language, so the reader's own reruns and code runs in the
  log decide), `GET /api/user`'s `langs` ordering `ResultCard.tsx`'s code tabs and runs (`test_review.py`,
  `verify_conjecture.cjs`).
- Opening a check is recorded (decision 7, CHECKVIEW): `src/anora/analysis/checkview.py` (`Viewed`: a `check-viewed`
  event per result per launch and project, `for_launch`, written by `check_route` in `server/analysis_more.py` when
  `recordable`, i.e. the request would pass the write guard); counted in Review
  (`after_pull`), named by the package README and the appendix; `test_check_viewed.py`, `verify_check_viewed.cjs`.
- The data bundle (PLAN_1_0 BUNDLE, decision 19): `src/anora/bundle.py` (`make`: the dataset files sources.tsv
  records under build/sources/datasets/ in a zip with `anora-bundle.json`, written outside the repository; `add`: each
  file checked against the receiving project's sources.tsv SHA-256, all or nothing; `_boundary`: the project's
  boundary files, a file with their SHA-256, a GADM file and a dataset's own polygons never enter); `anora bundle`,
  `anora bundle add`; `tests/unit/test_bundle.py`.
- The problem report (PLAN_1_0 0.5, "Save a problem report"): `src/anora/report.py` (`build`, `Redactor`: the home
  folder `~`, the project folder `<project>`, each name the project holds a typed placeholder), `anora report`,
  `POST /api/report` in `src/anora/server/report_routes.py` (a read-only project's write guard passes it,
  `READ_POSTS`), Settings > About in `web/src/Report.tsx`; `tests/unit/test_report.py` and `verify_report.cjs`.
- The manual (PLAN_1_0 0.5 MANUAL): `manual/docs/*.md` and `manual/mkdocs.yml` (theme changes for the page's CSP in
  `manual/theme/`); `uv run --only-group docs mkdocs build --strict -f manual/mkdocs.yml` writes `manual/site`, which
  `hatch_build.py` puts in the wheel as `anora/manual`; served at `/manual/` by `src/anora/server/manual.py` (`anora
  open`, `anora start`, `/p/<id>/manual/`); linked from Settings > About (`Report.tsx`) and the palette ("The manual");
  `tests/unit/test_manual.py`, `verify_report.cjs`, `tools/check_wheel.sh`.
- A broken chain (PLAN_1_0 LOG-REPAIR): `repair` in `src/anora/analysis/log.py` (`anora log repair`: a torn last line
  moved to `analyses/log.torn-<date>.jsonl`, the lines before it kept byte for byte; `RepairRefused` otherwise);
  `docs/TROUBLESHOOTING.md`, the page for each case (torn, edited, conflict markers, merge refusals, the bundle's);
  `tests/unit/test_log_repair.py`. The Study home's backup line: `backup` in `src/anora/analysis/anchor.py` (when git
  last committed the folder, or that it is not under version control, pointing at the troubleshooting page), served
  as `GET /api/backup` in `server/paper_routes.py`, shown on the Study home (`BackupLine` in `web/src/StudyHome.tsx`);
  `test_paper_anchor.py`, `verify_data.cjs`.
- The Study home (docs/VISION_1_0.md; SPEC_NAVIGATION section 10): `web/src/StudyHome.tsx`, Data's Home tab (`home`
  in `Data.tsx`'s `DATA_TABS` and App's `SECTIONS`), where Data opens once a dataset exists: the frame (GET
  /api/project, /api/checks), each dataset's health line (`healthItems` in `Health.tsx`), the log's count and latest
  tests with a link to it, the stale tests, `ChainBadge.tsx` and the backup line; no route of its own. Checked by
  `web/scripts/verify_data.cjs` (`studyHome`).
- The course in the rail (PLAN_1_0 0.4 COURSE-RAIL, decision 1): `src/anora/course.py` (`SEES`, the sentence the
  sheet starts with; `sheet`, `student`, `pack`: a student's project with `course_sheet.toml`; `hand_in`: the zip under
  `build/handin/`, verified first; `grade_folder` and `table`), `anora course pack` and `anora course handin`, the routes
  in `src/anora/server/course_routes.py`, `web/src/Course.tsx` and `courseApi.ts` (Tasks under Test and Hand in under
  Paper in a student's project, Course under Paper in any other; the sentence beside Hide in `Log.tsx`);
  SPEC_NAVIGATION section 9. Checked by `tests/unit/test_course_rail.py`, `tests/unit/test_course_grade30.py` (30 zips
  made from the sample, graded by refitting), `web/scripts/verify_course.cjs` (a student's tabs) and
  `web/scripts/verify_course_lecturer.cjs` (the lecturer's Course, on zips `tools/ci/course_zips.py` hands in).
- The forking-paths lab (PLAN_1_0 0.4 FORKING-LAB): the planted null in `src/anora/sample/country.py` (`make_lab`,
  `write_lab_file`: `made_up/data/lab_civic.csv`, its own stream of the seed, written by `anora course lab` only);
  `lab`, `tries`, `class_curve` (the curve's own `quick_fit` and `more._curve_of`) and `debrief` in
  `src/anora/course.py`, `anora course lab` and `anora course debrief`, `POST /api/course/debrief`, the debrief in
  `web/src/Course.tsx` (the class's curve drawn by `Curve.tsx`'s `CurveResult`); `tests/unit/test_course_lab.py` and
  `web/scripts/verify_course_lecturer.cjs` (the debrief). The lab's 20 made-up candidate regressors (PLAN_1_0
  LAB-NOISE): `LAB_CANDIDATES` and `make_lab_candidates` in `country.py`, a stream of its own per column, in the same file.
- Third-party licences (decision 9, LICPREP): `tools/release/licences.py` (`inventory` reads every lockfile, the wheels'
  bundled libraries and python-build-standalone's PYTHON.json into `tools/release/licences.json`, committed; `notices
  wheel|desktop` writes `THIRD_PARTY_NOTICES.txt` and `sbom.cdx.json` into `build/licences/<target>/`, not committed);
  `release.yml` and `wheel.yml` run `notices wheel` before the build, `hatch_build.py` puts both files in the wheel as
  `anora/THIRD_PARTY_NOTICES.txt` and `anora/sbom.cdx.json`, and `tools/check_wheel.sh` refuses a wheel without them;
  `THIRD_PARTY_NOTICES.md` stays the hand-written part (data, the manual's theme); `tests/unit/test_licences.py`, which
  also runs `check` in CI: a lockfile entry or version not in the inventory, or a strong-copyleft or unknown component not in
  `tools/release/licence_allowlist.toml` with a reason, is red. The reading: docs/findings/licences.md. The future
  public repository's tree: `tools/release/public_tree.py` (`build OUT`: one commit through `git archive`, no history,
  `tests/parity/pakistan/` and boundary or project data left out; `check DIR`: by path, content markers and the bytes
  of every restricted file); it never runs `git init` or pushes; `tests/unit/test_public_tree.py`. `CONTRIBUTING.md`:
  no outside contribution without a signed agreement.
- Third-party notices in each desktop installer (PLAN_1_0 0.5, the licence task): `desktop/scripts/build_sidecar.sh`
  runs `notices desktop` on the staged sidecar's site-packages into `build/licences/desktop/`;
  `desktop/src-tauri/tauri.conf.json` bundles both files beside `sidecar/`; `desktop/scripts/check_notices.sh` looks
  into each installer (desktop.yml, before the upload); the sidecar names its resource folder in `ANORA_NOTICES`;
  `src/anora/server/manual.py` serves this copy's files at `manual/THIRD_PARTY_NOTICES.txt` and
  `manual/sbom.cdx.json`; `web/src/Notices.tsx` shows them in Settings, About; `tests/unit/test_desktop_notices.py`,
  `tests/unit/test_manual.py`, `web/scripts/verify_report.cjs`.
- The suite without the Pakistan goldens (PLAN_1_0 0.5, goldens in two places): `tests/conftest.py` (`PAKISTAN`,
  `pakistan_modules`, `test_run_rules`) leaves out the parity modules that import `goldens` or `pk` in a tree with
  the `PUBLIC_TREE` file public_tree.py build writes (elsewhere a missing `tests/parity/pakistan/` is an error) and
  gives test_synthetic test_run's rules from test_run.py itself; ci.yml's
  `public-tree` job runs the fast tests in the public tree; `tests/unit/test_public_tree_suite.py`.
- The support statement and the tracker's issue forms (PLAN_1_0 P6, drafts; the terms are Rauf's, the tracker opens
  with decision 9): `docs/SUPPORT.md` (its `support-status` line says DRAFT or FINAL) and `.github/ISSUE_TEMPLATE/`
  (`bug_report.yml`, `wrong_number.yml`, `feature_request.yml`, `config.yml`); `tests/unit/test_support_docs.py`.

## Open decisions for Rauf (3 December 2026, when the build loop stopped)

1. Light-mode `--div-3` neutral (#e7e2d8, 1.15:1 against land): darken to #d9d1c3? It also changes the residual map.
2. k-medoids ties: about 45 of 17,000 integer-data cases pick other medoids than R's pam (summation order); full
   parity would cost about 8x the time.
3. Distance bands: sphere (now) or the WGS84 ellipsoid as spdep (about 0.3% apart at the edge); keep the cap of 100
   neighbours a unit on average, or let the user set the band.
4. Gi*: a unit with no neighbour is left out; spdep gives Gi* of it alone.
5. Box and percentile map ties: mapclassify's rule (now) or GeoDa's.

Known limits (29 December 2026): CI has run green on GitHub on pull request #1 (newest green: head 2ae8dc4, run
52481079768): the 32 checks of `tools/ci/browser_checks.sh` pass there on Chromium under SwiftShader, on the sample
and, for the four that write a plan, on Testland (docs/findings/green_floor_2027-01.md); `web/scripts/views.json`
maps every view and rail item to the check that opens it, held to the tree by `tests/unit/test_view_inventory.py`.
The Explore charts of 2-3 December are read by `verify_explore.cjs` on Testland only. Still to be made: a CI run on
`main` (it gets one when the pull request merges), the nightly (never run), the runs on WebKit (never run) and on
the Pakistan copy, so PLAN_1_0 F4, F5, F7, F8, F14, F15, A10 and the 0.2-0.3 gate (every view on both engines)
stay open until they are. The last recorded full pass of the test suite predates 2 December (CI runs the fast set;
only the touched test files otherwise), and F6's runs on Rauf's machines (the Mac and the Windows laptop, with Stata
and R) have no results yet.
Data loss (the alpha gate's "no open bug that loses or rewrites project data"): fixed and tested on 29 December, a
project's files written whole or not at all through `project.atomic` (3b09324, 2d7a6d3, 3ee3c36); `base_sha256`
guards, 409 on a changed file, on the plan (0ea8e7d), the paper's labels (e928ba7) and the Code view's saves
(9de353b); keeping a variable under the lock its renames and other keeps take (179a756, eb86a42). Left: the locks
are in-process, so a writer in another process (the CLI, a second server on the folder) is not held by them; the
Code view's delete takes no base; the atomic writes have not run on Windows or macOS, nor the conflict paths on
WebKit.
Not yet run on GitHub (release.yml runs on a v* tag, and none has been made): `tools/release/rebuild_check.py`, the
wheel rebuilt from its commit compared byte for byte (docs/findings/rebuild_2026-12.md; signing and the desktop
installers left out), and the parity receipt's largest-difference column (`tools/release/parity_receipt.py` with
`tools/release/largest_diff.py`).
The upload limit stays at 200 MB (`server/app.py` says why: the upload's preview reads the whole file into memory):
a larger file is refused before it is sent, with its size and the command that adds it from disk; the desktop app
has no `anora` command, so there the file must be made smaller.
Not built: a variable kept from a file holding a formula-box line does not yet record the formula and its
LaTeX in its codebook entry (spec 7 C); the inserted line would need to carry the formula, e.g. as a comment.
On the CI project (`tools/ci/make_ci_project.py`, 26 December 2026), `verify.cjs` under SwiftShader gave 280 ok and
13 FAIL; each is resolved (docs/findings/green_floor_2027-01.md): the hexagon chosen had its middle off the map, the
crowded tap is found zoomed out, and the Data picker stuck out of a 320 px page (fixed in `data.css`). npm audit's 13 findings are recorded as unreachable
(docs/findings/npm_audit_2027-01.md).
