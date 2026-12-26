# Anora — the blue-sky vision (2 December 2026)

*Rauf, 2 December 2026: "plan a blue sky vision and then work on implementing that". Drawn from
three drafts written that evening (the researcher's day; platform and engine; trust,
collaboration and publication), each reading the code as it stood after commit 4a144f4. Sizes:
S days, M 1–3 weeks, L 1–2 months, XL a quarter or more; they are judgement, not measurement.*

## In one paragraph

Anora becomes the place where a spatial research question is answered in a way an outsider can
check. A researcher starts a study from a form, pulls pinned sources from a catalog, assembles
them on any country's units and hexagons, explores with the outcome blinded, seals a plan of
conjectures, runs it as a batch whose every try is counted, and leaves with the paper's tables,
maps and numbers, a methods paragraph built from what was recorded, and a replication package a
referee can re-run and verify — all on her own machine, with nothing invented and no result
worded causally. Underneath, the recipes become a build graph with content-addressed outputs that
runs at country scale.

## Fixed constraints (Rauf's decisions; the vision designs within them)

Local-first: data never leaves the machine unless the researcher exports it or grants it to an AI.
AI is optional and off by default. The researcher connects their own key. Nothing is sent to a
provider without a grant from the researcher for that kind of access. Anora works fully with no AI.
(11 December 2026; this replaces "no AI model or assistant" of 26 November.) Deterministic code only:
the AI calls the app's tools, it never computes a result. Results never worded causally.
Nothing invented. GADM geometry and data never redistributed. macOS and Windows. Parity with the
recorded goldens and with Stata and R is never loosened.

## A day in 2029 (the researcher's view)

1. **New study** from a start screen: a typed question (outcome, exposure, unit, period).
2. **Sources** from a catalog shipped with the app: licence, years, resolution, SHA-256; fetched
   and pinned, with each source's own checks.
3. **Lines and distances**: road density, distance to the nearest road, population within 2 km.
4. **Time**: layers by year; boundary vintages bridged by the crosswalks; panel views.
5. **Exploration with the outcome blinded** until the plan is sealed: scatter, distributions,
   compare-two maps.
6. **Seal the plan**: conjectures with signs, chosen Conley cutoffs, BH families; hashed,
   timestamped; exported for OSF/EGAP by the researcher, never uploaded by Anora.
7. **Run the plan as a batch**; anything else is labelled exploratory.
8. **Robustness lattice**: H3 resolution and admin level (MAUP), boundary vintage, the Conley
   ladder, displacement re-draws, the spatial-noise band.
9. **Paper outputs**: LaTeX/Word/Markdown/CSV tables, map figures with legend, scale and source line,
   `numbers.tex` so every number in the text traces to a log id.
10. **Co-author** pulls the project from git; a review sheet shows their new verdicts and tests.
11. **Referee rounds**: requested re-runs in their own family; a response table.
12. **Replication**: `anora verify package.zip` rebuilds and diffs every logged estimate.

## Three things in today's code that the vision changes first

- Hiding a test rewrites `analyses/log.jsonl` in place (`log.set_hidden`): a tamper-evident log
  needs hiding to be an appended line.
- Test ids are the highest id plus one: two co-authors on two branches both make test 42.
- Match verdicts record when, not who (`matches/<key>.tsv` `decided`).

## Build order

| Phase | What | Size | Needs from Rauf |
|---|---|---|---|
| **1 Trust foundation** | Log v2: hash chain (`prev`, `hash`), author-namespaced ids, hiding as an appended line, full data id, a converter for existing logs, `anora verify-log`; `by` on match verdicts | M | — |
| **2 Paper outputs** | "What was tried" appendix with the disclosure sentence; a methods paragraph from recorded choices only ("not recorded" where absent); regression tables in LaTeX (booktabs) and Markdown; `numbers.tex` macros keyed to log ids | M | Rauf, 2 Dec: Word tables as a hand-written .docx (no new dependency) |
| **3 Maps for papers** | Figure export (PNG at 300 dpi with legend, scale bar, projection, source and licence line); compare-two (bivariate) and composite modes; links that keep the layer; copy link | M–L | Rauf, 2 Dec: vector (SVG/PDF) or PNG export allowed |
| **4 Lines and distances** | Road/river layers: length density, distance to nearest, population within a buffer, checked against totals | M | — |
| **5 Crosswalk screens** | Build a crosswalk, see unchanged/split/merged/redrawn, bridge a table | M | — |
| **6 Pre-registration** | `analyses/plan.toml` sealed into the chain; deviations report; BH for planned and for all; optional outcome blinding | L | — |
| **7 Referee mode** | `anora verify` on a package: hashes, fetch of non-redistributable sources, run_all in Stata/R/Python, compare to 1e-6, the chain; a report on the AEA checks | L | — |
| **8 Scripting API** | `anora.open(dir)`, `add_*`, `test(spec)` writing the same recipes and log | S–M | — |
| **9 Build graph** | Recipes declare inputs; content-addressed outputs; `anora rebuild --plan`; jobs as graph nodes | L | — |
| **10 Scale** | Block-wise raster reads, absorbed fixed effects held equal to the dummy path, parallel grid build, a synthetic India-sized test suite | XL | DuckDB as a read layer |
| **11 Vector tiles** | PMTiles per level, values by feature-state, a pinned offline basemap | L | Tile tooling |
| **12 Source catalog** | Pinned recipes for WorldPop, VIIRS, RWI, travel time, OSM, DHS surfaces, UCDP, PM2.5 with licence gates | L | Which sources first; ACLED/EOG need keys |
| **13 Panels** | Layers by (unit, period); two-way FE and event studies once Stata, R and Python agree | XL | — |
| **14 Distribution** | Lockfiles; `export --verify` in a clean environment; a Tauri desktop app with a start screen | L | Tauri; code signing |
| **15 Teaching packs** | A course folder with tasks; graded by verify mode | L | — |
| **CI** | macOS + Windows test matrix, a guard that fails if goldens or tolerances change | M | GitHub Actions minutes on the private repo |

Phases 1–5 and 8 need no new dependency or decision and are built first (from the night of 2–3
December 2026). The rest wait for the decisions in the last column.

**Status, 2 December 2026.** Built: 1 (log v2), 2 (paper outputs), 3 (maps for papers), 4 (lines and
distances), 5 (crosswalk screens), 6 (pre-registration: `anora plan`, the Plan view, outcome blinding,
the deviations report, OSF export), 7 (referee mode: `anora verify` on a package folder or zip, with
`MANIFEST.sha256`; Stata, R and Python re-runs compared to 1e-6), 8 (scripting API), 9 (build graph:
`build/graph.json`, `anora rebuild --plan`; a dataset or crosswalk is recorded when it is added, from
the command line or the app; rebuild names the logged tests whose data changed since they ran), 15 (teaching packs: `anora course new / task / grade`, graded from
students' packages: the manifest and chain checked, each answering test fitted again on the course data). Of 10 (scale):
rasters are read in bands of rows (`raster.MAX_CELLS`), so a raster larger than memory imports. A test with hundreds of
fixed effects is fast: above 200 columns least squares is LAPACK's (the viewer's exact code below, so every
golden is bit-for-bit), and the placebo partials the other regressors out once. `tools/perf/scale.py`: 5,000
hexagons, 578 district dummies, a test with every check 53 s (the fit alone took 65 s before). Not done:
absorbing fixed effects (the design is still n x k: at India's size, 600,000 x 700, 3.4 GB; at the default
60,000-cell cap, 340 MB). The grid needs no parallel build (`tools/perf/frame_scale.py`: 125,120 cells in 6 s).
`ANORA_SCALE=1` runs an India-sized end-to-end test (tests/unit/test_scale.py). From "A day in 2029": 5 (the Explore view: distributions and scatters,
the outcome blinded; since 2026-12-02 also local Moran's I clusters, Gi* (and, since 2026-12-03, Gi) hot spots, the Moran scatterplot and a binned
scatter adjusted as Cattaneo et al. 2024 show), 10 (`anora review`), 11 (referee rounds). After an OLS test, LM tests
for a spatial lag or error (checked against spreg on Columbus) say which spatial model to try; estimating one (lag,
error, Durbin, with impacts) is not built: it is a new model in the log, a decision. VIF, Breusch-Pagan (Koenker), Jarque-Bera and RESET (as Stata's estat; checked against statsmodels) are on request too, outside the logged result, as are the omitted-variable sensitivity of Cinelli and Hazlett 2020 (checked against sensemakr on its Darfur example) and the average prediction across one explanatory variable (margins, at(); checked against statsmodels and a numeric delta method). The rest wait for the decisions above.

## Tensions, named

- A vector map exports geometry: Rauf ruled (2 December 2026) that vector or PNG export is allowed.
- Event studies and spatial RD invite causal claims: labels stay neutral, caveats under results.
- A catalog inside the app means a new release to update it (no Anora server).
- A hash chain proves nothing until its last hash is anchored outside the machine (a commit, a
  registry, a timestamp); the app must say so.
- Merging two co-authors' logs changes BH-adjusted p-values after the fact; the report says so.
- Open (for Rauf, 2 December 2026): two co-authors appending tests on two branches cannot be merged by git
  without breaking the hash chain (both branches' first new lines point at the same parent). Either a merge
  line with two parents (the chain becomes a graph, and verify_log follows both) or re-chaining one side
  (its lines get new hashes, so any hash recorded from that branch no longer matches). `anora review`
  already reports the divergence; nothing merges logs yet.
- Open (for Rauf, 2 December 2026): the fragility check's "most influential unit" can name a unit that has
  leverage one: a unit alone in its fixed effect's group (Islamabad, alone in its province) is fitted
  exactly, so its Cook's D is rounding divided by rounding (residual about 1e-27). The viewer reports it
  anyway: in 4 of the Pakistan goldens (ols_district_fe_province, ols_tehsil_fe_province_cl_district,
  ols_tehsil_fe_district, poisson_district_fe_province) "top" is Islamabad with D about 5, and the
  largest-leverage row picks among tied units by rounding. Stata's `cooksd` gives such a unit no value.
  Fixing it (no D at leverage 1 - 1e-9) changes those four goldens' `frag.top` and `frag.lev` rows, so it
  waits for a decision; Anora reproduces the viewer until then. Ruled 26 December 2026 ("Fix before 0.1"): no D
  at leverage 1 - 1e-9 or above; the four goldens' `frag.top` re-recorded (PARITY.md); `frag.lev`'s tie still open.
  Open (for Rauf): the freeze allows one golden change before 1.0, this one, so the tie is fixed in the same
  re-record or, unless a second exemption is ruled, stays as it is until after 1.0.
- Open (for Rauf, 2 December 2026): the default cell cap (60,000, `grid.DEFAULT_CELL_CAP`, provisional until the
  front end was measured on India). Measured on an India-sized synthetic country (`tools/perf/measure.cjs`, real
  GPU, 1400 x 900): at the default, resolution 5, 17,877 cells; at resolution 6, 125,120 cells. Both pan and hover
  at 60 frames a second; 125,120 cells cost one 2.2 s pause the first time the hexagons are shown (0.7 s at
  17,877). Without a GPU (software rendering) 17,877 cells already pan at about 2 s a frame. Raising the cap to
  about 130,000 would give India resolution 6; the analysis then runs on 7 times the units (a test with district
  fixed effects at 80,000 hexagons: about a minute without the heavy checks).
- Open (for Rauf, 2 December 2026): unit names from a boundary source that may not be redistributed (GADM)
  still reach an export in three places: `results/log.jsonl` (fragility rows name the dropped units; the
  file is byte for byte, its hash chain), `results/log.json`, and `paper/` ("leaving out Province 2"). The
  verdicts (`data/matches/*.tsv`) now leave `unit_name` blank. Either names in results are facts a paper
  states anyway, or the README says so, or results name units by id when the boundaries may not travel.
  Ruled 26 December 2026 ("Ids where boundaries can't travel"): such a project's tests are run with units named
  by id (`analysis/unit_names.py`), so the log, `results/` and `paper/` carry ids, the README says how to put the
  names back, and the Log view still shows the names; OCHA projects unchanged; tests logged before keep their names.
