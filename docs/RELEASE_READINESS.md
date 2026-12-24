# Release readiness: testing and verification, 22-24 December 2026

The testing phase before publishing: everything in the app was run end to end, on a fresh machine, as a
researcher would; what broke was fixed and each fix has a test. Written so it can be copied into the
tracker (Linear) as it stands: one heading per issue.

## What was run

| Check | Result |
|---|---|
| `ruff check src tests` | 2 findings, fixed; clean |
| Full test suite (`pytest -n auto`, Linux, Python 3.12) | 1,946 passed, 46 skipped (no Stata, R, pdflatex or network here); 0 failed. The first full run since the workbench merge of 11 December |
| `npm ci && npm run build` (tsc and Vite) | clean |
| A project from local files: `anora new --provider local`, `frame build`, `data add` | works; 7 frame checks pass |
| `web/scripts/verify.cjs` (the map: levels, hexagons, cards, find, keyboard, 2 sizes x 2 themes) on that project | 1 failure (below), fixed; all pass |
| New `web/scripts/verify_workflow.cjs` (a whole study in the browser, desktop and phone) | 2 app bugs found (below), fixed; all pass |
| The workbench (Code view, formula box, AI panel, Settings), never opened in a browser before | opens, runs and keeps a variable; no console error |
| `anora run ID --lang python` | agrees with the log to 4e-15 |
| `anora export --zip`, then `anora verify` on the package | "Nothing failed"; every test re-run within 1e-6 |
| Bad input: missing file, UTF-16, semicolons, wrong key column, duplicate rows, no project | each refused in words, exit 2 (or 1 for a failed check); one message improved (below) |
| The wheel installed alone into a fresh venv (`pip install "anora-workbench[all]"`) | before: no map (the server only looked in a git checkout). Fixed: the wheel carries it |
| CI on GitHub (lint, tests on Linux, Windows and macOS, the map built, the wheel, the browser checks) | three platform findings (below), fixed; all jobs green |
| A security review of the server against a blinded project | three findings fixed, one open (Audit, below) |
| R installed (Ubuntu's `r-base-core`, `r-cran-sandwich`, `r-cran-lmtest`): `pytest -m rlang` | all 21 passed, the 15 recorded Pakistan tests among them; CI now installs R too |
| Full suite at the end, 24 December (R installed) | 1,996 passed, 27 skipped (Stata, pdflatex, network, India-sized); 0 failed |

## Issues found and fixed

### 1. Two datasets with a column of the same name broke every analysis (high)
`anora data add` accepted a second dataset holding `pop` when one already did; from then on every analysis
route answered 500 ("the column pop is in two layers") and the Code view silently listed no levels, so
New file was disabled with no reason given. Two sources that both carry population is the common case.
**Fix:** a `variable_names` check in every import FAILs with the clashing names and how to avoid them;
nothing is written. `/api/code/state` now says why it lists no levels, and the Code view shows it.
Tests: `test_cli_data.py::test_a_variable_name_held_by_another_dataset_fails_the_import`.

### 2. Code view: New file defaulted to hexagons (medium)
A new code file worked on the hexagon table (18,712 rows) unless changed. **Fix:** the finest
administrative level is the default.

### 3. Page scrolled sideways at 320 px / 400% zoom (medium, accessibility: WCAG 1.4.10 reflow)
The data picker's select spilled 38 px past the window. **Fix:** the picker keeps a 150 px floor so the
map tools wrap below it. `verify.cjs` now passes.

### 4. `--level district` refused (low, usability)
`anora data add` and `anora crosswalk add` took only a level's number. **Fix:** a number, a name or a
plural (`2`, `district`, `Districts`); an unknown one lists the project's levels.

### 5. Open licences recorded as "not redistributable" (low, correctness of the package's README)
`anora new --provider local --licence CC0` gave a project "not redistributable", and the replication
package said "the boundaries' licence does not allow redistribution: CC0". **Fix:** CC0, CC BY, CC BY-SA,
ODbL, ODC-By and PDDL (as OCHA's open licences) are redistributable; `--redistributable` says so for any other.

### 6. Codes matched by name gave a wall of "unmatched" (low, usability)
`--by` defaults to name; a file keyed by codes failed with every key unmatched and no hint. **Fix:** when
most unmatched keys are the level's unit codes, a line says to add the file again with `--by code`
(nothing is matched by guess).

### 7. Semicolon- or tab-separated CSV gave a confusing error (low)
**Fix:** refused saying it is separated by semicolons (or tabs) and how to save it from Excel.

### 8b. A fresh install could not run its own Python replication code (high, found by the new CI)
The generated Python scripts import statsmodels, which only the dev extra installed; on a fresh
`pip install "anora-workbench[all]"`, `anora run --lang python` and `anora verify` failed with a traceback.
**Fix:** a `replicate` extra (statsmodels, pandas) in `[all]`; a missing module is now reported as what to
install (`pip install X`, or `pipx inject anora-workbench X`).

### 8c. Blinded data readable by another spelling on macOS (high, security; found by the new CI)
Blinding hides the per-unit values of a blinded outcome from the Code view and the AI's tools. The check used
the path "as the file system spells it" through `Path.resolve()`, which gives the stored spelling on Windows
but not on macOS: APFS ignores case yet returns the case asked for, so `Analyses/units/x-1.json` passed.
**Fix:** `workbench.files.on_disk` takes each part's spelling from its folder's listing. The existing test
`test_another_spelling_of_a_hidden_file_is_refused_too` caught it on the macOS runner.

### 8d. A mixed Poisson model's standard errors moved between runs (medium, numerical)
`fit_mepoisson`'s standard errors came from a central-difference Hessian with step 1e-4; in a badly scaled
fit the log likelihood's rounding, amplified by 1/h², moved one standard error by up to 4e-4 between machines
and even between runs (Stata parity test flaky on Linux, Windows and macOS). **Fix:** the Hessian for the
standard errors takes step 1e-3; every Stata case now agrees to its tolerance (the badly scaled one to 6e-6,
was 4e-4). Measured per case before the change.

### 8e. A test asked for more precision than an argmin has (test only)
`test_robust_gm_sac_with_an_island_region_and_its_dummy` compared a bounded search's argmin to 1e-8 absolute;
a minimum's position is fixed only to about sqrt(eps). macOS landed 1.3e-8 away. Tolerance 5e-8, with the reason.

### 8. Credit line read "local files , not for redistribution" (cosmetic)
A stray space when a source has no version. Fixed.

## Publishing pipeline (new)

- The wheel carries the built map (`hatch_build.py`); the server serves it when installed.
- One version, in `src/anora/__init__.py`; `anora --version`.
- PyPI name `anora-workbench` (`anora` is taken by an unrelated package); an `[all]` extra for researchers.
- CI and release workflows, and how to release: [RELEASING.md](RELEASING.md).
- `tools/ci/testland.py`: a made-up country from local files, for CI and for trying Anora offline.

## Efficiency: what was measured

- **Start-up**: `anora` takes 0.43 s to import, nearly all of it geopandas loaded by the frame modules.
  Left as is: a lazy import would save a fraction of a second per command and spread imports through
  the code.
- **The map's first load**: 2.9 MB of JavaScript, almost all MapLibre, deck.gl, React and h3. Anora's
  own code is small, and the code editor (Monaco) already loads only when the Code view opens. Not split.
- **Tests on many units**. Before: a test with fixed effects for districts took 12 to 17 s on 20,000
  hexagons and its full checks 70 s; on 160,000 hexagons the test took 101 s. Each fixed effect was a
  dummy column, so the design was 20,000 × 838 and every QR, placebo draw, Conley sum and refit worked
  on it. (An attempt to vectorise Conley's loop gained nothing and was reverted.)
- **Done: fixed effects absorbed by demeaning** (`stats/absorb.py`, Frisch-Waugh-Lovell, as Stata's
  `areg` and `reghdfe` do). It is used for an OLS wider than 200 columns, the point where the fit already
  leaves the viewer's order of additions. Below that the dummy fit is kept, so every recorded result is
  reproduced digit for digit. The generated Stata, R and Python code is unchanged: it still writes
  `i.district`, and the estimates it reproduces are the same.

  | 20,000 hexagons, 700 districts | dummies | absorbed |
  |---|---|---|
  | a test | 8.6 s | 1.1 s |
  | a test with all its checks | 56.8 s | 3.4 s |
  | 160,000 hexagons, a test | 101 s | 35 s |

  The 35 s left at 160,000 hexagons is the placebo's noise (31 s; `robust._gauss` draws with `math` to
  keep the viewer's digits) and Conley's pairs (16 s), neither tied to fixed effects.

  **Verified.** Every recorded Pakistan test with fixed effects was forced through the absorbed path and
  judged against the viewer's recorded results by the parity suite's own rules
  (`tests/parity/test_absorb.py`): estimates to 1e-9, placebo and permutation counts exactly. That covers
  coefficients, classical, robust, clustered and Conley errors, the placebo, Moran's I, leverage, Cook's
  distance, every refit, Wald and R². On a made-up country wide enough to absorb, the absorbed and dummy
  fits agree to 7e-12 with clustered, classical and robust errors (`tests/unit/test_fe_absorbed.py`), and
  the generated Python and R reproduce an absorbed test's logged estimates. R was installed here and
  every R parity test passed, the 15 recorded Pakistan tests and the absorbed one; CI now runs them too.
  Stata could not be run here. It is not needed for this check, since the generated code is unchanged and
  the estimates it is compared with agree with the dummy fit's to 1e-11, but `pytest -m stata` should
  still be run before a release.

  What differs, by design: `kappa` is the condition number of the demeaned regressors (the "close to
  collinear" note), and a refit returns no coefficients for the dummies, which nothing reads.

- **Fixed: three errors in the fragility check, inherited from the viewer** (found by comparing the
  absorbed and dummy fits). They affected every Pakistan test with province or district fixed effects,
  OLS and Poisson:
  1. A unit alone in its fixed-effect group (Islamabad, alone in its province) is fitted exactly by its
     own dummy: dropping it changes nothing, so its Cook's distance is 0. Rounding gave it 5.1 or
     infinity, so the card named Islamabad "the most influential" unit. Such a unit now gets D = 0, and
     the card names the most influential unit whose removal does change the fit.
  2. Of several units at leverage 1, rounding chose which to name; now the first.
  3. Dropping the province that holds the base group made the remaining dummies sum to the intercept,
     so the card showed no fit for that province. The lowest group left is now the base, and it fits.

  The recorded viewer results are not edited: they are the viewer's output, checksummed. At these three
  points the parity tests now check Anora against a direct fit written independently of its fitting
  code (least squares for OLS, Newton's method for Poisson), and they hold everything else to the
  recording as before (`tests/parity/recording.py`). Tests logged before this change keep their old
  fragility rows until they are run again.

## Audit

A security review of the server and the code paths behind it, made against a blinded project. Each
finding was reproduced before it was fixed, and each fix has a test that fails without it.

- **9a. Blinding bypassed by a UTF-16 body (high, fixed).** The blinding check read a posted test as
  UTF-8 and let through a body it could not read; the route's JSON parser reads UTF-16, so a test on the
  blinded outcome ran and was logged. While blinded, a body the check cannot read is now refused.
- **9b. The replication package ignored blinding (high, fixed).** `POST /api/export` and `anora export`
  wrote the blinded outcome's values and each test's code with its data. Both now refuse until the plan
  is sealed.
- **9c. Unit ids could become code in the generated R and Stata (medium, fixed).** An id holding a quote
  and a line break, from a boundary file, could end the string it is written in. The frame build now
  refuses ids with a quote, backslash, comma, `$`, `` ` `` or control character, and the generators
  refuse them in frames built before. Python was safe (it writes ids with `repr`).
- **9d. A code run can show blinded values when its file never names the variable (medium, open, for a
  person to decide).** A run's output is withheld when the file names a blinded variable; a script
  that reaches the layer some other way (a glob over `build/layers/`) prints it. A user's own code can read
  anything on the disk, so this cannot be closed by a better name check; the choice is to withhold every
  run's output while an outcome is blinded (the Code view then shows no output before the seal), or to keep
  the check and say plainly that blinding binds the page and the generated code, not code the user writes.
- **Sound**: the host and origin guards (DNS rebinding, cross-site writes), path handling in the
  workbench (`..`, absolute paths, symlinks, other spellings of a name), uploads, export names, zip
  extraction in `anora verify`, and every subprocess (argument lists, never a shell).
- **Low**: the AI's import tools take any path on the computer once that session grant is given; a
  shapefile zip is opened without a size cap (only the user can upload one).

- **Dead code**: vulture finds only route functions, which FastAPI calls by decorator.
  `stata_request` and `stata_data_csv` in `codegen/data.py` are used only by the parity tests (the
  viewer's old protocol) and are kept for them.
- **Comments**: 1,800 of 1,823 functions and classes have a docstring; the rest are short inner
  helpers (a log-likelihood `ll`, a family `fam`). A guide to the code for a new reader is in
  [ARCHITECTURE.md](ARCHITECTURE.md), and how to work on it in [CONTRIBUTING.md](../CONTRIBUTING.md).

## Open, for a person to decide

- **Code runs while blinded** (9d above): withhold all output, or document the limit.
- **Licence**: the repository has none; choose one before a public release.
- **Stata parity** was not run here (R parity was, and passed); run `pytest -m stata` on the
  laptop before tagging.
- **Real boundaries** (OCHA, GADM) were not downloaded here (the network allows neither host); the
  network tests (`ANORA_NETWORK=1`) and the Pakistan-based browser checks should be run once before tagging.
- The Explore charts of 2-3 December, listed in ROADMAP as never opened in a browser, opened without a
  console error here, but their numbers were not checked against a reference in the browser.
