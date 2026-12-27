# The synthetic goldens, a first try (PLAN_1_0 A14)

*Can the Shrines viewer page, which recorded the Pakistan goldens, record goldens on the sample, so that the public
repository decision 9 opens later has goldens a stranger can run that hold no GADM or Pakistan data? Tried in the
Linux sandbox on 27 December 2026 on branch `lane/synthgold`. Every number below was measured there unless a line
says otherwise. Stata is not on this machine; R 4.3.3 is.*

**Answer: the route works on the sample, with two limits.** The viewer's own `runSpec` runs on the sample's tables
with two lines of its code changed, neither of them statistics (a unit's province read from its id, and the list of
exposure variables). Twenty specifications are recorded under `tests/parity/synthetic/golden/`, and Anora's engine
reproduces all fourteen estimated ones whole, under the existing rules, with two differences found (below). The
limits: the sample has one variable at hexagons and no tehsils, so these goldens test no hexagon estimate and no
fourth level; and a stranger can run the comparison only once the judging rules no longer import the Pakistan
goldens, and can re-record only with the viewer's code, which today lives beside Pakistan's data. **Status: on the
lane branch for Rauf's review as code owner (F3); Rauf rules on the route before 0.5 (decision 9, risk 16). The
finding is delivered; the task's named check (step 1), as Rauf revised it on 27 December 2026, does not pass here:
two table files differ in the last bits of one data column, which no parity test holds to a tolerance
(`compare_goldens.py --rule a14`, step 1). Rauf rules on it (item 4 below).**

## What was built

| Piece | What it does |
|---|---|
| `tools/goldens/make_goldens.cjs` | reads `PAGE`, `OUT`, `SPECS` and `CURVE` from the environment; unset, the Pakistan goldens as before |
| `tools/goldens/compare_goldens.py` | for every file a `GOLDEN.sha256` lists: byte for byte, the same JSON text in other bytes, last-bit differences only, or the leaves that differ |
| `tools/goldens/sample_page.py` | the viewer's page with the sample's tables embedded in place of Pakistan's, in the encoding `check_conjecture_reference.py` reads, and the two code changes; written to `build/goldens/`, never committed |
| `tools/goldens/specs_sample.cjs` | the sample's 20 specifications |
| `tests/parity/synthetic/` | `golden/` (36 files), `GOLDEN.sha256`, `README.md` (how they were made) |
| `tests/parity/test_synthetic.py` | Anora against the synthetic goldens, with test_run's rules; the generated Python, Stata and R run |
| `tests/unit/test_goldens_tools.py`, `tests/unit/test_sample_page.py` | the tools' own tests |

## Step 1: make_goldens.cjs with its defaults does not reproduce the Pakistan goldens byte for byte

The plan's check, the defaults with `OUT` in a temporary folder reproducing every file of
`tests/parity/pakistan/GOLDEN.sha256` byte for byte, fails, and three of its causes would fail it on any machine:

| Files (of 40) | How they differ | Why |
|---|---|---|
| 2 (`meta.json`, `bh.json`) | byte for byte | |
| 15 | the same JSON text in other gzip bytes | the recorded gzip header names macOS (OS byte 19), this Node writes Linux (3), and its zlib deflates the same text into other bytes; the manifest hashes the compressed bytes |
| 17 | last bits only, largest relative difference 2.1e-12 | this Chromium's arithmetic: Playwright 1.63.0 with Chromium build 1243 here; the goldens were recorded with the pinned 1.61.1 (build 1228), which cannot be downloaded here (`cdn.playwright.dev` is blocked) |
| `specs/index.json` | its `seconds` column | it is the recording's timing: no re-recording reproduces it |
| 4 (`ols_district_fe_province`, `ols_tehsil_fe_province_cl_district`, `ols_tehsil_fe_district`, `poisson_district_fe_province`) | `frag.top`, and in one `frag.lev`, only | K1 and K1b (PARITY.md): these rows were spliced in from a page with fragility's two lines changed by Rauf's rulings, so the unchanged page gives the old rows by design |
| `ols_hex_fe_province_cl_district` | last bits, but one Conley p-value of 5.2e-33 moves by 2.9e-11 relative | the same arithmetic, on a very small p |

Nothing under `tests/parity/pakistan/` changed. What the check can prove is that the recorder still records what it
recorded: on the same Mac with the pinned Playwright, the 15 gzip files should come back byte for byte, the 17 and
the hexagon file should too, and `index.json` and the four K1 files cannot. A manifest over the decompressed JSON text
would make the guard independent of the operating system and zlib; that is a parity change and Rauf's call, not made
here.

### The revised check (Rauf, 27 December 2026: compare the text): two table files differ

Rauf ruled the check revised (docs/PLAN_1_0.md A14; PARITY.md's 27 December entry): every file of
`tests/parity/pakistan/GOLDEN.sha256` compared as decompressed JSON within the existing tolerances, leaving out
`specs/index.json`'s `seconds` column and the K1-spliced `frag.top` and `frag.lev` leaves of the four files above.
`compare_goldens.py --rule a14` applies that rule, each leaf judged by the rule of the parity test that reads it. In
`specs/` that is `test_run._judge`, run from `tests/parity/test_run.py` itself (its judging functions only, so the
rule needs no Pakistan file to start). In the 15 other files a leaf a test compares with a tolerance is held to that
tolerance, read from the test's own file: `primitives.json`'s distribution values to `test_dist`'s `ABS`, its fits,
least squares, inverse, percentile ranks and Spearman outputs to the `assert_close` of `test_models`, `test_linalg`
and `test_corr` (`test_models`' `EXACT` keys exactly), `curve.json`'s `quickFit` to `test_curve`'s two tolerances,
`bh.json`'s `bh` to `test_bh`'s, the hexagon centroids to `test_centroid_hex`'s. Every other leaf must be the same,
as the test that reads it with `==` requires (`test_conley`'s `KM`, `test_rng`'s draws, `test_curve`'s
`curveSpecs`, `test_project_context`'s centroids of provinces, districts and tehsils, contiguity) or as the data the
tests start from (the tables, the polygons, every input). Nothing is judged unless the tolerances in `tests/parity`
are TOLERANCES.json's; no tolerance is written in the tool, and none was added. Each file is reported as the same,
within tolerance (the largest relative difference, then in `specs/` test_run's own record of the largest differences
and elsewhere the tests whose tolerances held them), left out by the rule (which leaves), or differs (each leaf,
with the reason); any file that differs or is missing makes it exit 1. (A first version judged every file by
`test_run._judge`, which is looser than `test_conley`, `test_rng` and `test_project_context` where they are exact
and stricter than `test_dist` and `test_curve` where they allow 1e-6; the review of A14 found it.) Run here on
27 December 2026:

    OUT=/tmp/pk node tools/goldens/make_goldens.cjs          # the defaults, Playwright 1.63.0, Chromium 1243
    python tools/goldens/compare_goldens.py tests/parity/pakistan/GOLDEN.sha256 /tmp/pk --rule a14

**Result: "compare goldens, rule a14: 17 same, 16 within tolerance, 5 left out by the rule, 2 differs", exit 1.** The
two that differ are `tables/district.json.gz` (`columns.pf_per_1000km2[22]`, 0.032259470634711865 recorded,
0.03225947063471182 now) and `tables/tehsil.json.gz` (`pf_per_1000km2[75]` and `[141]`, largest relative 2.7e-14):
the viewer's per-area column in its last bits, data the parity tests start from and no test holds to a tolerance, so
under the ruling they must be the same. Whether the Mac with Playwright 1.61.1 brings them back the same (item 3),
or Rauf rules on those leaves, is a parity decision (item 4), not a lane edit. In `curve.json`, `primitives.json` and
the hexagon geometry the numbers that moved are within `test_curve`'s, `test_dist`'s, `test_models`' and
`test_centroid_hex`'s tolerances (largest relative 6.7e-13, a `quickFit` p). In test_run's record, the largest
relative difference in an estimate is 1.3e-14 (`ols_district_cl_province`, `fit.Vr[0][1]`) and the largest absolute
difference in a distribution-derived value 2.1e-13 (`ols_tehsil_two_x`, a refit's p). The largest relative differences
among all moved numbers are the hexagon Conley p of 5.2e-33 (2.9e-11, a distribution value, judged to 1e-6) and one
residual of `poisson_district_fe_province` at rounding (`hidden.resid[35]`, -6.3e-16 recorded, 3.0e-15 now: inside the
estimate rule's absolute floor). Left out: `seconds` in 5 of the 24 rows of `index.json` (9 in an earlier run:
timing), and in the four K1 files `frag.top` (4 leaves at `runSpec.frag` and 4 at `entry.frag` in each) and `frag.lev`
(2 and 2 in `ols_tehsil_fe_district`, the K1b tie; 1 and 1 in `poisson_district_fe_province`, Islamabad's h in the
last bit, the move PARITY.md's 26 December entry names). Nothing under `tests/parity/pakistan/` changed.

It turns red: in a copy of that folder, `ols_district_hc1`'s `runSpec.terms[1].b` multiplied by 1 + 2e-9 and its `pR`
raised by 2e-6 turn that file red ("differs", exit 1), naming both leaves (`(relative 1e-9)` and `(1e-6)`); so do
`meta.json`'s `KM` times 1 + 1e-10, a `mulberry32` draw plus 1e-11 and a district centroid times 1 + 1e-10, while
a `quickFit` p plus 1e-8 and an `f_sf` p plus 1e-8 stay within tolerance. `tests/unit/test_goldens_tools.py` holds
the rule with small hand-made pairs (no Pakistan data, so it runs in a public tree), checks that each file's
tolerances are its tests' as TOLERANCES.json lists them, and, where the Pakistan goldens are present, holds them
green against themselves and red with one estimate moved by 2e-9 relative or `KM` by 1e-11.

## Step 2: the page on the sample, and each change

`sample_page.py` builds the sample (`anora demo`, seed 20270112, no network) and writes the viewer's page with:

- **Data (the embedded blob, no code):** provinces and districts as GeoJSON features with each unit's id, name and
  exact geometry from the frame's `units.parquet` (so the viewer's centroids and shared-vertex neighbours are of the
  polygons Anora reads), and every variable's value at that unit as Anora's project context reads the layers; the
  crosswalk's 1,152 hexagons with `n_clinics`; `indicators` with each variable's label, group, direction and units;
  `tehsil` an empty collection; the viewer's shrine, lead, place, city, check, coverage and research tables empty.
- **Two lines of code, each by exact text found once (`CHANGES` in the script):**
  1. `adminOf`: a district's province is its id's first **4** characters (`XSM101` is in `XSM1`); the viewer took
     the first 3 (Pakistan's p-codes, `PK617` in `PK6`). Read by fixed effects, clusters, the
     leave-one-province-out rows and the Stata request's group columns.
  2. `EXPO`: the exposures `validSpec` accepts are `['population']`, where the viewer listed `pop2023` and
     `pop_kontur_2023`.
- **The rest of the four-level shape needed nothing:** with no tehsils, `adminOf` falls back to districts for a
  hexagon's centre (point in polygon), and all 1,152 hexagons land in the district and province Anora's crosswalk
  gives them; `GROUPS` and `FE_AT` still name tehsils, which no specification uses; `LAHORE` (`PK617`) matches no
  unit, so fragility's Lahore row is null; the viewer's own extra variables (its archive's counts) have no units;
  the places-filter columns (`n_pf`, `pf_per_million`, `pf_per_1000km2`) are filled from the empty places table.
  `DATA_ID` is the page's hash of the sample's JSON (`07e8b5821a9599`).

The page loads with no page error. Its data hold no Pakistan or GADM marker: `public_tree.py check` on the data
written out finds 0 restricted files. On the page itself it finds one, by design: "a long base64 gzip run", the
encoding the task asked for. The page also carries the viewer's code (four Pakistan p-codes in its comments, far
fewer than the marker's 25); it is a build artefact and is not committed. Two runs, one from an `anora demo` folder
and one building the sample itself, write the same page byte for byte.

## Step 3: which specifications, and why

20 of the 24 (the head of `specs_sample.cjs` says the same):

- **Moved to districts** (the sample has no tehsils): `ols_tehsil_knn` → `ols_district_knn`, `ols_tehsil_two_x` →
  `ols_district_two_x` (the curve is recorded on it: 12 specifications), `ols_tehsil_fe_province_cl_district` →
  `ols_district_fe_province_cl_province`, `poisson_tehsil_cl_district` → `poisson_district_cl_province`.
- **No counterpart:** `ols_tehsil_fe_district` (district fixed effects need a level below districts); the three
  hexagon estimates (`ols_hex_h3`, `ols_hex_fe_province_cl_district`, `poisson_hex_exposure`), since the sample
  has one variable at hexagons and a regression needs two; `refuse_log1p_negative`, since no variable of the
  sample takes a value at or below -1.
- **Changed kind:** `ols_district_composite` is a refusal on the sample (`refuse_composite_one_direction`): a
  composite needs two indicators with a direction and only welfare has one.
- **Added:** `poisson_province_few_df`, the sample's own test at its 4 provinces.

Recorded: 14 estimated (12 at 48 districts; 2 at 4 provinces, where too few degrees of freedom withhold the headline
p), 1 refused by `cjData` (welfare is not at hexagons) and 5 by `validSpec`.

## Step 4: Anora against the synthetic goldens

`tests/parity/test_synthetic.py` builds the sample and reads it two ways: as `test_project_context` reads Pakistan
(the viewer's two choices: contiguity by a shared vertex, k-nearest distances with longitude scaled by cos 30
degrees) and as the app reads a project (`project_context_for`). Every number is judged by `test_run._judge`, the
rules TOLERANCES.json registers; the file writes no tolerance of its own, so TOLERANCES.json is unchanged.

| Compared | Result |
|---|---|
| the sample is the one recorded: ids, names, every value, each variable's units | equal |
| centroids and contiguity of provinces and districts | exactly equal; the frame's contiguity (any shared point) equals the viewer's on this sample |
| hexagon centres | within the last bits (h3-js against h3-py, at most 4.3e-14 degrees) |
| every hexagon's district and province | equal (1,152) |
| `validSpec` | 19 of 20 equal |
| `runSpec`, all keys, and the hidden residuals, fitted values and outcome, 15 specifications | equal under the rules (fragility's Lahore row excluded, as in test_project_context) |
| the same, read as the app reads the sample | 14 of 15 equal |
| hypothesis keys, Benjamini-Hochberg, the 12-row curve | equal under the rules |
| generated Stata and R code, the Stata request and its data's length | equal character for character, once the header names the viewer |
| the generated Python and R, run (test_codegen_run's way) | all 14 reproduce the viewer's coefficients and standard errors to relative 1e-6; largest 2.3e-7 (R, `poisson_district_cl_province`) |
| the generated Stata, run | skipped: no Stata here |

**Differences found** (each a finding; no golden or tolerance was edited for any of them):

1. **District fixed effects at hexagons.** The viewer refuses them (`FE_AT.district` is tehsils only: "fixed effects
   or clusters at a level the unit is not below"); Anora allows fixed effects at every level above the unit
   (test_project_context says the same for Pakistan). `test_valid_spec[refuse_fe_district_at_hex]`, a strict xfail.
2. **k-nearest neighbours as the app reads the sample.** The viewer scales longitude by cos 30 degrees, near
   Pakistan's latitude; a project scales by its own mean latitude (here about 33.5 degrees south), so the 6 nearest
   neighbours differ for 5 of the 48 districts and Moran's I is 0.3283 against the viewer's 0.3276. With the
   viewer's choice (`knn_mean_lat=False`) they agree. `test_run_spec_as_the_app_reads_the_sample[ols_district_knn]`,
   a strict xfail.
3. **Fragility's Lahore row** is null in the viewer (no unit is Lahore) and Anora gives its generic "drop" row
   instead; excluded, as for Pakistan.
4. **The generated code's first line** names its author ("from the Shrines and Welfare viewer", "from Anora"); the
   test gives Anora's context the viewer's header before comparing.
5. **Columns only the page has:** `n_pf`, `pf_per_million`, `pf_per_1000km2`, from the viewer's places filter, which
   Anora does not offer (`valid_spec` refuses one).

**Not exercised by these goldens:** hexagon estimates (H3 neighbours, the hexagon Conley cutoffs, hexagon fixed
effects and clusters), a fourth level, a composite, the log(1+x) refusal, and K1's leverage-1 rule (no unit in any
specification has leverage above 0.38). The Pakistan goldens cover all of these, privately.

## What a stranger can and cannot do with them

- **Run the comparison: not yet.** `test_synthetic.py` imports `test_run._judge` so that the rules stay those
  TOLERANCES.json guards, and `test_run.py` loads the Pakistan goldens when it is imported, so in a tree without
  `tests/parity/pakistan/` the test cannot start. The 0.5 row "Goldens in two places" has to move the rules out of
  `test_run.py` into a module that needs no Pakistan file; that moves tolerance literals between files, which changes
  TOLERANCES.json's keys, so it is a parity change for Rauf to rule.
- **Re-record them: no.** The recorder needs the viewer's code, and the only copy in the repository is
  `tests/parity/pakistan/source/viewer_index.html`, with Pakistan's data inside; `public_tree.py` leaves it out. A
  copy of the viewer's code without data (the Shrines repository's template, or this page with an empty blob)
  would have to be published, which is Rauf's decision (decision 9).
- **The goldens depend on the sample.** If `src/anora/sample` ever changes a value, a geometry or a variable the
  goldens read, `test_the_sample_is_the_one_recorded` fails, and the goldens must be recorded again (a parity
  change). The lab's additions (LAB-NOISE) did not touch what they read.
- **The recording machine shows in the bytes.** These were recorded on Linux with Chromium 1243; a re-recording on
  the Mac with the pinned Playwright gives other gzip bytes and may move the last bits (step 1).
- **`primitives.json` would collide.** It does not depend on the data (mulberry32, fixed matrices, jStat). Pakistan's,
  re-recorded here with the defaults, has the same SHA-256 as the synthetic one, so on the Mac that recorded
  Pakistan's the two files would be byte for byte equal: `public_tree.py check` calls that a copy of a restricted file.
  `test_no_restricted_data` applies the same hash rule and turns red on it. No synthetic test reads the file; if
  the Mac's recording is kept, it is left out (a parity change).

## What is left for Rauf, on his machines

1. Review `tests/parity/synthetic/` and `tests/parity/test_synthetic.py` as code owner (F3) before merge. The 36
   files under `golden/` were written by `make_goldens.cjs` from the page `sample_page.py` wrote (the steps are in
   the folder's README); none was edited by hand, and none comes from Anora's output.
2. On the Windows laptop with Stata and R: `uv run pytest tests/parity/test_synthetic.py -m "stata or rlang" -s`.
   The 14 Stata runs have never been made; the 14 R runs passed here on R 4.3.3 and should pass on the laptop's R.
3. On the Mac, with the pinned Playwright 1.61.1: `python tools/goldens/sample_page.py build/goldens/sample_page.html`,
   then `PAGE=build/goldens/sample_page.html OUT=/tmp/syn SPECS=tools/goldens/specs_sample.cjs
   CURVE=ols_district_two_x node tools/goldens/make_goldens.cjs`, then `python tools/goldens/compare_goldens.py
   tests/parity/synthetic/GOLDEN.sha256 /tmp/syn`; and the step 1 check with the defaults and `OUT=/tmp/pk`, then
   `python tools/goldens/compare_goldens.py tests/parity/pakistan/GOLDEN.sha256 /tmp/pk --rule a14`. Decide
   whether the synthetic goldens are kept as recorded here or replaced by the Mac's (either way a parity change).
4. Rule on the route (decision 9, risk 16): whether the synthetic goldens are the public repository's, whether a
   data-free copy of the viewer's code is published so they can be re-recorded, and whether the guard's manifests
   hash the decompressed text. Step 1's check is ruled (27 December 2026: compare the decompressed JSON text within
   the existing tolerances, leaving out `index.json`'s `seconds` column and the K1-spliced `frag.top` and `frag.lev`
   leaves); here two table files differ in the last bits of `pf_per_1000km2`, data no test holds to a tolerance
   (step 1). Rule on those leaves, or on the Mac's run (item 3).
5. When F3 lands, its CI step and CODEOWNERS entry cover `tests/parity/synthetic/GOLDEN.sha256`. Until then
   `test_synthetic.py::test_goldens_unchanged` holds the manifest, and the test runs in CI's python job (fast set,
   about 35 s with the sample's build and the 14 Python runs).
