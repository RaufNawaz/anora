# Anora — plan (draft 1, 26 November 2026)

A standalone application that does for any country what `pipeline/gis/` and its viewer do for
Pakistan in the Shrines repository: bring up the country's boundaries, load datasets onto them,
analyse them on a map, and get the code for every step.

Status (29 December 2026): **built, pre-alpha, not released.** Phases 1 to 9 of `docs/VISION.md` are
built (README.md lists what), with the workbench, the left rail and Settings added on 11 December. CI
(`.github/workflows/ci.yml`) has run green on GitHub on pull request #1 (newest green: head 2ae8dc4, run
52481079768); its browser job runs the 32 checks of `tools/ci/browser_checks.sh`, which pass there on Chromium,
and `web/scripts/views.json` names the check that opens each view. The data-loss fixes of 29 December (files
written whole, `base_sha256` on plan, labels and Code view saves, keeps under a lock) are merged with their tests;
`docs/ROADMAP.md`'s known limits say what they leave. Not yet true: no CI run on `main` (it gets one when the pull
request merges); the nightly (`nightly.yml`) and WebKit have never run; the last recorded full pass of the test
suite predates 2 December (CI runs the fast set), and F6 (the full suite with Stata and R on the Mac and the Windows
laptop) has no results. The plan from here to a usable 1.0 is
`docs/VISION_1_0.md` and `docs/PLAN_1_0.md`; this document is the plan of 26 November, kept as the record
of its decisions. The technical design for the first two phases is
`docs/SPEC_PHASE_0_1.md`; where it and this plan differ (the project store, section 3), it is
current. The eleven decisions at the end were answered by Rauf
in the chat on 26 November 2026; where an answer changed the plan, the section says so.

Source read for this plan: `Shrines Project/docs/GIS_FOUNDATION.md` (lines 1–690),
`pipeline/gis/` (tree, `layering.py`, `build_viewer.py`, `rebuild.sh`, the atlas catalog and
native-support tables). Not read: the 7,811-line `viewer/template.html` itself, the `research/`
folder, the welfare and outcome builders line by line.

---

## 1. What exists today, and what carries over

| Piece in the Shrines repo | What it does | In Anora |
|---|---|---|
| `build_foundation.py` | Admin boundaries (OCHA via `pkmapr`) + H3 r6 grid + key crosswalk → one GeoPackage | **Generalise**: the "frame" builder for any country |
| `layering.py` | `attach_points`, `raster_to_grid`, `aggregate`, `morans_i` | **Carry over** as the ingest core; remove the shrine-specific parts |
| `welfare/`, `outcomes/` builders (≈20 scripts) | One hand-written builder per source, each with hard checks | **Do not port.** Replace with generic importers plus a recipe format; keep them as reference cases |
| `sources*.tsv`, `fetched_extended.tsv` | Every source with URL, licence, SHA-256 | **Carry over** as the source registry |
| `atlas/indicator_catalog.tsv`, `native_support.tsv`, codebooks | Label, theme, direction, year, the level a value was really measured at | **Carry over** as the indicator catalog schema |
| `viewer/template.html` | Single-file Leaflet page: choropleth at four units, one measure / compare two / composite, cards, view links, SVG/PNG export, data download | **Rewrite** as a real front end; the behaviour is the specification |
| "Test a conjecture" | Pre-stated sign, OLS/Poisson, HC1/cluster/Conley SEs, fixed effects, Moran's I, spatial-noise placebo, fragility, spec curve, BH across the log | **Carry over** the estimators and their reference tests |
| Stata/R code under each result; `stata_service.py` | Self-contained replication code; local Stata run compared with the page to 1e-6 | **Carry over**, add Python; this is half of "writes the code for you" |
| `tests/` (parity with Stata and R, independent reference implementation) | Proof the numbers are right | **Carry over**; the tests are the most valuable asset |

What is Pakistan-specific and must become configuration: the admin level names (province /
district / tehsil), the `PK…` code hierarchy, the equal-area projection (`PK_LAEA`), the
shrine archive as the built-in point layer, the fragility refit "without Lahore", population
exposure column names, and every caveat sentence about the archive.

## 2. What the product is

**One sentence:** a local-first research workbench where a project is a country, a frame is its
boundaries plus a hexagon grid, every dataset is joined to that frame through keys, and every
map, table and regression can be exported as code that reproduces it.

Principles taken from the Shrines project, kept as rules:

1. **Nothing is invented.** A missing value stays missing; a failed match is reported, not guessed.
2. **Every source is pinned**: URL, licence, fetch date, SHA-256.
3. **Every importer has hard checks** that stop the build (totals against a published figure,
   row counts, no negative travel times).
4. **Native support is recorded**: the app knows a "district" value that was really measured at
   division level, and says so on results.
5. **Results are never worded causally**, and the caveats sit under the result.
6. **The app's numbers are tested against Stata and R**, not trusted.

## 3. Architecture (recommended)

Local application: a Python engine with a browser front end, started with one command and later
wrapped as a desktop app.

- **Engine (Python 3.12):** geopandas, h3, rasterio/rasterstats, DuckDB (with its spatial
  extension) as the project store, FastAPI to serve the front end. Python is required because
  raster zonal statistics, GeoPackage/shapefile reading and the Stata bridge cannot run in a page.
- **Project on disk:** a folder with `project.duckdb` (frame, layers, catalog), `sources/`
  (pinned downloads), `recipes/` (one file per import, replayable), `analyses/` (specs and
  results), `code/` (generated scripts). A folder so that it can be put in git.
- **Front end (TypeScript + React + MapLibre GL + deck.gl for hexagons):** replaces Leaflet and
  the single canvas; vector tiles let it draw countries with far more units than Pakistan's 577
  tehsils and 23,000 hexagons.
- **Statistics:** one implementation, in Python (statsmodels / linearmodels / PySAL where they
  match, the viewer's own formulas where they don't), held to the existing reference tests. The
  browser no longer estimates anything; that removes the "tab frozen for 4.5 minutes" limits.
- **Code generation:** from the stored spec, templates for Stata, R and Python, each ending with
  the app's estimates as comments, as now.
- **Packaging:** `pipx install anora` then `anora open <project>` first; a Tauri desktop wrapper
  only once the tool is stable.

The alternative, a browser-only app (DuckDB-WASM, no install), is simpler to share but cannot do
rasters at country scale or talk to Stata, so it would drop two things the current pipeline does.

## 4. Features, in build order

**Phase 0 — extraction (in the Shrines repo's terms, nothing new).**
Lift `layering.py`, the estimators and the reference tests into a package with no shrine or
Pakistan names. Pakistan becomes the first project and the regression test: Anora must reproduce
the committed atlas and the logged conjecture results.

**Phase 1 — bring up any country.**
- Choose a country → fetch boundaries at every available admin level from OCHA COD-AB where the
  country has it, otherwise GADM (non-commercial licence, no redistribution), or load your own shapefile /
  GeoPackage / GeoJSON.
- Build the frame: H3 grid at a chosen resolution, an equal-area projection derived for the
  country, the unit hierarchy and key crosswalk, neighbour graphs.
- Checks: boundaries nest, no gaps or overlaps above a tolerance, areas sum to the country's.
- A blank map of the frame, hover and click cards.

**Phase 2 — load datasets.**
- **Tables** (CSV, Excel, Stata `.dta`, R `.rds`) keyed by unit name or code: a matching screen
  showing exact / fuzzy / unmatched, where every fuzzy match is confirmed by a person and the
  verdicts are saved (the `census_crosswalk` pattern).
- **Points** (lat/lon): counted into units, distance bands, nearest-feature measures.
- **Rasters** (GeoTIFF, NetCDF): zonal statistics, optionally population-weighted.
- **Polygons** on other boundaries: area- or population-weighted interpolation, flagged as
  modelled.
- **A starter catalog of global sources** that work for any country out of the box: WorldPop or
  Kontur population, VIIRS night lights, Meta Relative Wealth Index, travel time to cities,
  OSM roads and facilities, DHS modelled surfaces, UCDP conflict events, PM2.5. Each is one
  already-written importer from the Pakistan build.
- Every import writes a recipe, a codebook row and its checks; "rebuild project" replays all
  recipes in dependency order (the generic `rebuild.sh`).

**Phase 3 — the map and the analysis.**
- The viewer's modes: one measure, compare two (bivariate), composite; search over indicators;
  view links; SVG/PNG export; data download with codebook and loaders.
- "Test a conjecture" as it is, with the Pakistan-specific fragility checks replaced by generic
  ones (drop the largest unit, drop each top-level region, drop the most influential unit).
- The analysis log, Benjamini–Hochberg across it, spec curve, residual map.
- Run in Stata / R on this computer and compare.

**Phase 4 — it writes the code.**
**Decided 26 November 2026: deterministic export only.** Revised 11 December 2026 (docs/SPEC_WORKBENCH.md):
**AI is optional and off by default. The researcher connects their own key. Nothing is sent to a provider without a grant from the researcher for that kind of access. Anora works fully with no AI.** The code itself stays deterministic.
- **Deterministic code** (exists today for tests): extend to the whole chain, so a project
  exports a folder of scripts that rebuilds frame → layers → analysis table → estimates without
  Anora installed.
- **Stata, R and Python are all first-class**: each generated script is run in its own program
  by the test suite and compared with Anora's estimates, as `check_stata_r.py` does today for
  Stata and R. Python is new and needs the same parity tests.

**Later.** Panels over time; difference-in-differences and event-study designs; spatial
regression discontinuity at borders; survey microdata with weights; sharing a read-only project
as a single HTML file (what the current viewer is).

## 5. Risks

- **Boundaries are the hard part in every country**: names differ between sources, units split
  and merge between censuses. The matching screen and saved verdicts are the product, not a
  detail.
- **Scale**: India at admin 3, or H3 r7 over a large country, is hundreds of thousands of units.
  Vector tiles and DuckDB are chosen for that; it must be tested early.
- **Generic importers will be worse than the 20 hand-written ones** at catching source-specific
  defects (the negative sea pixels, the duplicated RWI tiles). The recipe format must allow
  custom checks.
- **Three code generators must stay in step.** Stata, R and Python output for every estimator
  is three times the parity testing; an estimator is not added until all three agree.

## 6. Decisions (asked and answered in the chat, 26 November 2026)

| # | Question | Rauf's answer |
|---|---|---|
| 1 | Form | **Local app with a Python engine** and a browser front end. Rust was asked about and set aside for the engine (the geospatial and statistics libraries are Python); it remains an option only as a Tauri desktop wrapper later. |
| 2 | Audience | **Rauf and one collaborator first.** Installers, onboarding and outside-user polish come later. |
| 3 | "Write the code" | **Deterministic export only.** AI optional and off by default, with the researcher's own key and grants (11 December 2026). |
| 4 | Languages | **Stata, R and Python**, all first-class. |
| 5 | Where it lives | **A plain local folder** (`~/code/anora`), cloned from the private GitHub repository `RaufNawaz/anora`. Not Google Drive. |
| 6 | Name | **Anora.** |
| 7 | Relation to the Shrines repository | **Copy out; leave Shrines alone.** Anora reads from it and never writes to it. |
| 8 | Boundary sources | **GADM and OCHA COD-AB, both built in** (first answer GADM; then "have GADM and OCHA"). OCHA is the default where a country has it ("use OCHA if it is the better one"); GADM everywhere else. A project uses one, never a mix. GADM's licence does not allow redistribution, so its geometry is fetched on each machine, never committed and never included in a shared project. Pakistan's parity test uses the exact OCHA files the Shrines atlas was built from. |
| 9 | Second country | **India**, as the scale test. |
| 10 | Next step | **A detailed design before any code**: `docs/SPEC_PHASE_0_1.md`. |
| 11 | Disputed or separately coded areas in a boundary file (GADM's India file has six country-level rows, one holding "Jammu and Kashmir") | **Keep every row as the file has it, and let each project choose which country-level rows are its study area**, recorded in the project file with a note. Nothing is dropped, merged or renamed by default, and Anora takes no position on what the rows mean. (Rauf, 26 November 2026: "yes follow your recommendation".) |
