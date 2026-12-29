# Anora — technical design for Phase 0 and Phase 1

*Draft 1, 26 November 2026. For review by Rauf and his collaborator before any code is written.
`PLAN.md` says what Anora is and why; this says how the first two phases are built.*

**What this rests on.** Read in the Shrines repository: `docs/GIS_FOUNDATION.md` lines 1–690,
`pipeline/gis/build_foundation.py`, `layering.py`, `viewer/build_viewer.py`, `rebuild.sh`, the
headers of `atlas/build_atlas.py`, `viewer/tests/check_conjecture_reference.py` and
`viewer/stata_service/stata_service.py`, and the atlas catalog, codebook and check files.
**Not read:** the estimator code itself (JavaScript inside the 7,811-line
`viewer/template.html`), the Stata/R code templates, and the browser tests. Sections 6 and 7
describe that code from its documentation; the effort to port it is therefore an estimate.

**Marked "to measure":** anything about GADM's or OCHA's files, or India's unit counts. None of it was
downloaded for this draft, so no number is given.

---

## 1. Scope

**Phase 0 — extraction.** A Python package holding the reusable parts of the Shrines GIS
pipeline with no Pakistan or shrine names in it, and a test suite showing it reproduces the
Shrines viewer's numbers. No user interface.

**Phase 1 — bring up any country.** From a country code to a checked frame (boundaries at every
level, a hexagon grid, keys, neighbours) and a blank map of it in the browser.

**Out of scope for both:** loading datasets (Phase 2), choropleths and "Test a conjecture" in
the interface (Phase 3), exporting whole-project code (Phase 4). The Shrines repository is read
from and never written to.

## 2. Repository layout

```
anora/
  PLAN.md
  docs/                     designs, decisions, findings
  pyproject.toml            one Python package, Python 3.12
  src/anora/
    frame/                  boundaries -> units, grid, crosswalk, neighbours, checks
      providers/            gadm.py, ocha.py, local.py   (one module per source)
    ingest/                 points, rasters, tables -> keyed tables      (from layering.py)
    stats/                  estimators                                    (from template.html)
    codegen/                Stata, R, Python scripts from a test spec
    project.py              the project folder: read, write, manifest
    checks.py               the check() pattern: pass / warn / FAIL, non-zero exit
    cli.py                  the `anora` command
    server/                 FastAPI app (Phase 1)
  web/                      front end, TypeScript + React + MapLibre (Phase 1)
  tests/
    parity/                 Pakistan fixtures and the comparisons against them
    unit/
  projects/                 gitignored: local projects while developing
```

Tooling: a plain virtual environment on Python 3.12 (`python3.12 -m venv .venv`; there is no `uv`
on Rauf's machine), `ruff` for lint, `pytest`. The task-by-task instructions for Phase 0 are in
`docs/BUILD_GUIDE.md`. The front
end uses Vite, as the Shrines site does.

## 3. A project on disk

A project is a folder, so two people can share it through git.

```
<project>/
  anora.toml                country, level names, H3 resolution, CRS, boundary source and version
  sources.tsv               every downloaded file: key, URL, publisher, licence, fetched, SHA-256
  catalog.tsv               one row per indicator (Phase 2; schema of indicator_catalog.tsv)
  recipes/                  one file per import, replayable (Phase 2)
  analyses/                 test specs and results (Phase 3)
  checks/                   one CSV per builder: check, measured, reference, result
  build/                    GITIGNORED, rebuilt from the above
    sources/                the downloads themselves
    frame/units.parquet     every admin unit at every level, with geometry (GeoParquet)
    frame/grid.parquet      hexagons
    frame/crosswalk.parquet hexagon -> unit at every level
    frame/neighbours.parquet
    layers/*.parquet        indicator tables keyed by unit id (Phase 2)
```

**Changed from `PLAN.md`:** the plan said one `project.duckdb` file. With two people committing,
a single binary store cannot be merged or diffed. So the tracked part of a project is text
(TOML, TSV, recipes), and everything built from it is Parquet under `build/`, which DuckDB
queries in place. The Shrines pipeline's rule that all builders write one GeoPackage, and must
never run two at once, goes away.

**What is committed and what is not.** Tracked: configuration, registries, recipes, checks,
specs. Not tracked: downloads and anything built from them. A collaborator runs
`anora rebuild` and gets the same `build/`, verified by the hashes in `sources.tsv`.

**Format fixtures (docs/PLAN_1_0.md P5).** Every 1.x opens every earlier 1.x project, and CI shows it: each
release saves its projects under `tests/formats/<version>/` with `tools/release/save_format_fixture.py <version>`,
and `tests/unit/test_formats.py` (in the fast suite, the public tree's too) opens each with the current build. The
Calls:

- What is saved: `sample/`, the sample `anora demo` writes (format 1), and `merged/`, the sample after two git
  branches each logged a test and git merged them through the log's merge driver, then `anora log merge-driver
  --install` raised it to format 2; and `fixtures.json`, each project's format, the test to rerun, its files and
  bytes. Only what a project tracks: `build/`, `package/` and `.git/` are left out. The datasets' downloads in
  `build/sources/` are put back by the test from the sample's own `made_up/` files, matched by the SHA-256 in
  `sources.tsv`.
- What the test asks of each, on a temporary copy: it loads writable with the format `fixtures.json` names, its
  log reads and its chain verifies (`anora log verify`), and after `anora rebuild` one logged test reruns in Python
  and agrees as `anora run` judges it (relative 1e-6). A copy whose `anora.toml` says one format above the build's
  opens read-only (PLAN_1_0 A15): read, not refused, and no file rewritten.
- Size: 0.1.0-dev's two projects are 75 files and 357,353 bytes (sample 171,936, merged 185,417); a release's
  fixtures stay well under 2 MB.
- What is in them: the sample's made-up country and data only (CC0 1.0); nothing from Pakistan, GADM or any real
  place, so `tools/release/public_tree.py` keeps them.
- How long: every 1.x release's fixtures are kept, forever; the tool refuses a folder that exists, so a fixture is
  never saved again. A tag whose fixtures are not committed fails the release job (`save_format_fixture.py --check`
  writes them there and says to commit them); the test also fails on a folder named for a version newer than the
  build.

## 4. The frame

### 4.1 Data model

The Shrines foundation hard-codes three levels and their column names (`province_code`,
`district_code`, `tehsil_code`). Anora stores levels as data.

`units` — one row per admin unit at any level:

| Column | Meaning |
|---|---|
| `unit_id` | the boundary source's own stable code (GADM's GID; a P-code for OCHA) |
| `level` | 0 = country, 1, 2, 3 … |
| `name`, `name_alt` | as the source gives them |
| `parent_id` | the unit one level up; null at level 0 |
| `area_km2` | in the equal-area projection |
| `cx_m`, `cy_m` | a representative point in the equal-area projection, metres |
| `geometry` | EPSG:4326 |

`grid` — one row per H3 cell: `h3_id`, `h3_parent`, `area_km2`, `cx_m`, `cy_m`, `geometry`.

`crosswalk` — one row per cell: `h3_id`, then `unit_id_l1 … unit_id_ln`, and
`assigned_by_nearest` (1 when the cell's centre fell outside every polygon and it took the
nearest, as `build_foundation.py` does for border and coastal cells).

`neighbours` — `level`, `unit_id`, `neighbour_id`, `kind` (`contiguity` or `knn`). Contiguity
counts shared boundary points **including holes**: without them, enclosed units (Faisalabad
City, Multan City) had no neighbours in the Shrines viewer. Hexagons use the H3 ring and are not
stored.

Level names ("province / district / tehsil", "state / district / sub-district") live in
`anora.toml`, taken from the source where it gives them and editable.

### 4.2 Projection

`build_foundation.py` uses a Lambert azimuthal equal-area projection centred by hand on Pakistan
(`+lat_0=30 +lon_0=69`). Anora derives the same projection for any country from the centroid of
its outline, rounded to whole degrees, and writes the string into `anora.toml` so it never
changes between builds. Distances and areas are always computed there, never in degrees.

To settle with a test, not by assumption: whether one azimuthal projection is accurate enough
across a country the width of India, Russia or the United States, or whether very large
countries need a different choice. The frame check in 4.5 measures the distortion and reports it.

### 4.3 Hexagon grid

Pakistan uses H3 resolution 6 (about 36 km² a cell; 22,982 cells), with resolution 5 as the
parent for robustness across scales. Anora keeps "grid resolution, one coarser parent" and
makes the resolution a project setting. The default is the finest resolution that keeps the
cell count under a cap; the cap is set once the front end's limits are measured on India
(section 9).

### 4.4 Boundary providers

One interface, `fetch(country) -> units at every level, with licence and version`. Three
implementations in Phase 1 (Rauf, 26 November 2026: "have GADM and OCHA"):

- **`gadm`.** Every country.
- **`ocha`**: the OCHA Common Operational Datasets (COD-AB), fetched from the Humanitarian Data
  Exchange. Official boundaries with P-codes, and what the Shrines atlas is built on. It exists
  only for the countries OCHA covers, and each country's dataset carries its own licence and
  release date; both are read from the dataset's record and written to `sources.tsv`. Which
  countries it covers, India among them, is to measure. Where a country has no COD-AB, `anora
  new --provider ocha` stops and says so; it does not fall back to GADM silently.
- **`local`**: any GeoPackage, shapefile or GeoJSON set the user supplies, with a small mapping
  of which column is the code, the name and the parent.

**Which one by default** (Rauf, 26 November 2026: "use OCHA if it is the better one"): with no
`--provider`, `anora new` takes OCHA where the country has a COD-AB and GADM where it does not,
and prints which it took and why. OCHA is preferred because its boundaries are the official
ones with stable P-codes; that is a general judgement, not a measurement for each country, so
the listing of both sources' levels and unit counts below is always shown, and `--provider gadm`
overrides. An explicit `--provider ocha` for a country without one still stops.

A project uses one provider, named in `anora.toml`. The two sources draw different units with
different codes, so they are never mixed within a project, and a layer keyed to one cannot be
read by a project built on the other. When both exist for a country, `anora new` lists each
one's levels and unit counts so the choice is made on what they contain.

**Consequences of choosing GADM, which the design has to carry:**

1. **Licence.** GADM's terms allow academic and other non-commercial use and do not allow
   redistribution or commercial use without permission. So GADM geometry is downloaded on each
   user's machine, kept under the gitignored `build/`, **never committed**, and **left out of
   any exported or shared project**; an export carries the unit ids and tells the reader which
   GADM version to fetch. The exact wording of the current licence is to be read and quoted in
   `sources.tsv` when the provider is written.
2. **Pakistan will not be tested on GADM.** The Shrines atlas is built on OCHA boundaries (577
   tehsils, 160 districts, 7 provinces, via `pkmapr`). GADM's Pakistan units are a different
   set, so no atlas value could be compared. The parity project uses the exact OCHA files the
   atlas was built from (`pkmapr` 1.4.0's copy), through the `local` provider, because OCHA's
   current release may have changed since. The `ocha` provider is then run for Pakistan and
   compared with those files, unit by unit, and every difference reported. GADM is first
   exercised on India.
3. **Disputed territory.** Measured 26 November 2026 (`docs/findings/boundary_sources.md`):
   GADM's India file has six country-level rows, `IND` and five Z-coded rows, one holding
   "Jammu and Kashmir"; its Pakistan file has two, the second holding Azad Kashmir and
   Gilgit-Baltistan. The two GADM files do not overlap. **Decided by Rauf the same day:** every
   row is kept as the file has it, and each project records which country-level rows are its
   study area (`[study_area]` in `anora.toml`, with a note); the frame is built from those rows
   and their descendants. The default is all rows. Anora describes the rows only by the
   source's own ids and names and takes no position on what they mean.
4. **Version pinning.** The GADM version is recorded in `anora.toml`; a project never moves to a
   newer version silently, since unit codes can change between versions.

### 4.5 Frame checks

Each exits non-zero on failure and writes a row to `checks/frame.csv`:

- every unit below level 0 has exactly one parent, and lies inside it (area outside the parent
  below a tolerance);
- the units of each level cover the country outline: gaps and overlaps below a tolerance, both
  reported in km²;
- unit ids are unique within a level; no empty or invalid geometry;
- every grid cell maps to exactly one unit per level; the count assigned by nearest is reported;
- every unit has at least one contiguity neighbour, or is listed as an island;
- the sum of unit areas at each level equals the outline's area within a tolerance;
- the projection's worst scale distortion over the country, reported (a warning, not a failure).

## 5. Phase 0: what is extracted, from where

| Anora module | Source in the Shrines repo | What changes |
|---|---|---|
| `frame/` | `build_foundation.py` | Levels become data (4.1); projection derived (4.2); the shrine exposure columns (`n_mus`, `built_pre1857`, distance bands to shrines) are removed and return in Phase 2 as an ordinary point layer |
| `ingest/points.py` | `layering.attach_points` | "Nearest shrine" becomes "nearest feature of any point layer"; the DHS displacement note stays as a documented option for distance bands |
| `ingest/raster.py` | `layering.raster_to_grid` | Unchanged in substance; the `all_touched` rule for coarse rasters kept |
| `ingest/aggregate.py` | `layering.aggregate` | Works on any level through the crosswalk |
| `checks.py` | the `check()` function repeated in each builder | One shared implementation |
| `stats/` | `viewer/template.html` (JavaScript) | Ported to Python; section 6 |
| `codegen/stata.py`, `r.py` | `template.html` and `stata_service.py` | Templates moved; Pakistan group names (`province`, `district`) become the project's level names |
| `codegen/python.py` | — | New; section 7 |

Not extracted: the 20 source-specific builders, the shrine leads, the research findings drawer,
and the local Stata service's HTTP layer (in Anora the engine is already local Python, so it
runs Stata directly; the closed-schema rule that no request text becomes Stata code is kept).

## 6. Statistics

**One implementation, in Python with NumPy, following the viewer's formulas exactly** as
documented in `GIS_FOUNDATION.md` ("Estimators", "Revised after review"):

- OLS by Householder QR on column-scaled X, with the collinearity refusal and instability flag;
  classical, HC1, clustered and Conley (Bartlett kernel) covariances;
- Poisson by IRLS with an optional exposure offset; robust and clustered covariances;
- fixed effects as dummies with the lowest group as base; the separation rule for Poisson;
- Pearson and Spearman with permutation p-values;
- Moran's I of residuals: Cliff–Ord moments for OLS, permutation for Poisson;
- the spatial-noise placebo, the headline p (the largest of robust, Conley and placebo), the
  fragility refits, Benjamini–Hochberg across the log, and the specification curve.

Why not simply call statsmodels: the viewer's small-sample factors, df conventions and seeded
permutations were each chosen to match Stata and R and verified to about 1e-7. A library call
would have to be bent to match them one by one. Instead statsmodels, linearmodels and PySAL are
used **in the tests** as a third, independent check.

The seeded generator (mulberry32, seed 20261030) is ported, so every permutation p-value is
identical to the viewer's, not merely close.

Generic replacements for Pakistan-specific behaviour:

| Viewer | Anora |
|---|---|
| Fragility refit "without Lahore district" | without the unit holding the largest share of the explanatory variable |
| "without each province" | without each level-1 unit |
| Fixed effects / clusters by province or district | by any level above the unit of analysis |
| Exposure `pop2023` or `pop_kontur_2023` | a population column named in the project |
| Caveat sentences about the curated archive | caveats attached to a layer in the catalog, shown whenever that layer is used |

## 7. Code generation

A test is a spec (unit level, outcome, regressors with transforms and expected signs, controls,
model, standard errors, fixed effects, seed). From one spec, three generators each write a
script that carries its own data and ends with Anora's estimates as comments, as the viewer's
Stata and R code does now.

- **Stata and R:** the existing templates. The Stata name rule (cut and number names over 32
  characters) is kept.
- **Python (new):** a script using pandas and statsmodels, with the small-sample factors written
  out where statsmodels' defaults differ from Stata's, so the script's numbers equal the other
  two.

Rule: **an estimator is offered only when all three scripts reproduce Anora's numbers.** A
feature that one language cannot match is held back or labelled as unavailable there.

## 8. Parity tests (the definition of "Phase 0 is done")

Fixtures, in `tests/parity/pakistan/` (its `README.md` gives each file's origin, hash and the
Shrines commit, `c62afe95`):

1. the viewer's embedded data, to be unpacked to one table per unit (district 160, tehsil 577,
   province 7, hexagons). **Copied 26 November 2026** as `source/viewer_index.html`, with the
   catalog, codebook and native-support tables;
2. the viewer's exported log of the six reference tests (`cj_results.json`). **Not copied: it is
   not a file in the Shrines repository.** Produced 26 November 2026 by running the Shrines
   browser test against the copied page (41 checks passed) and kept as `source/cj_results.json`;
   the independent reference reports MATCH against it. A further 24 specifications are recorded
   in `golden/` by `tools/goldens/make_goldens.cjs`;
3. `check_conjecture_reference.py`, the independent oracle. **Copied.**

Tests:

- **Estimates.** Anora's `stats/` on fixture 1 reproduces fixture 2: coefficients and standard
  errors to 1e-10 relative, permutation p-values and every n exactly, analytic p-values to 1e-6
  (the viewer's own are limited by jStat to about 1e-7).
- **Frame.** Built from the OCHA boundary files with the `local` provider, the frame has the
  foundation's counts (577 / 160 / 7 units; 22,982 cells at resolution 6) and the same
  cell-to-tehsil assignment for every cell.
- **Generated code.** For the nine specifications `check_stata_r.py` covers, Stata, R and Python
  scripts each reproduce Anora's coefficients and standard errors to 1e-6.
- **Wording.** The result text never contains "effect", "impact", "leads to" or "drives", as
  the browser test enforces today.

Two things to settle before the fixtures are copied:

- **Licences of the fixture data.** Rauf, 26 November 2026: copy it. The fixture README counts
  the licences: 21 of 338 indicators are non-commercial and most of the rest are government or
  agency publications with no open licence stated. The repository is private, so the copy is
  not a publication; before it is ever made public the files must be removed from the git
  history, not only deleted.
- **Stata and R on each machine.** The generated-code tests need both installed. They are
  marked so that a machine without Stata skips them and says so, never passes silently.

## 9. Phase 1: command line, server, front end

```
anora new <folder> --country IND [--provider gadm|ocha|local] [--h3 6]
anora frame build            fetch, build units / grid / crosswalk / neighbours
anora frame check            run 4.5; non-zero exit on any FAIL
anora rebuild                everything, in dependency order, stopping at the first failure
anora open                   start the server and open the browser
```

**Server (FastAPI, 127.0.0.1 only):** `GET /project` (config, levels, counts, checks),
`GET /units/{level}` (attributes), vector tiles for each level and for the grid,
`GET /unit/{id}` (the card: hierarchy, area, children, neighbours).

**Front end:** the frame as outlines at a chosen level or as hexagons; hover and click with the
card the Shrines viewer shows (hierarchy, area, the units inside); a panel listing every frame
check with its measured value; the address holds level, centre and zoom, as the viewer's view
link does. No data layers yet.

**India as the scale test.** To measure and write down, not assume: units per level in GADM,
cells at resolutions 5, 6 and 7, frame build time, tile build time, and whether hover stays
responsive. The H3 cell cap (4.3) and the choice between pre-built and on-the-fly tiles are set
from those numbers.

## 10. Done means

**Phase 0:** `pytest` passes the four parity tests in section 8 on a machine with Stata and R,
and on a machine without them every skipped test is named in the output.

**Phase 1:** `anora new` then `anora rebuild` produces a frame for India from GADM with every
hard check passing; the `ocha` provider builds Pakistan's frame and its differences from the
atlas's boundary files are written down; `anora open` shows either; the Pakistan parity project still passes; a second
person, starting from a clone and this document, can do the same.

## 11. Questions (asked in the chat, 26 November 2026)

1. **Do both of you have Stata and R installed?** Rauf, 26 November 2026: **yes, both.** So the
   generated-code tests run on both machines. The skip-and-say-so marking in section 8 stays,
   for any other machine. Rauf's machine has the versions the Shrines checks ran on
   (StataNow 19.5, R 4.6.1). The collaborator's versions are still to record.
2. **Who is the collaborator on GitHub?** Open: Rauf will send the username when he has it. The
   repository is private and has no collaborator until then.
