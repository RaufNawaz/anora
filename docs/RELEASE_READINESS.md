# Release readiness: testing and verification, 22 December 2026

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

### 8. Credit line read "local files , not for redistribution" (cosmetic)
A stray space when a source has no version. Fixed.

## Publishing pipeline (new)

- The wheel carries the built map (`hatch_build.py`); the server serves it when installed.
- One version, in `src/anora/__init__.py`; `anora --version`.
- PyPI name `anora-workbench` (`anora` is taken by an unrelated package); an `[all]` extra for researchers.
- CI and release workflows, and how to release: [RELEASING.md](RELEASING.md).
- `tools/ci/testland.py`: a made-up country from local files, for CI and for trying Anora offline.

## Open, for a person to decide

- **One standard error drifts on Windows (found by the new CI).** `test_mixed.py::test_mepoisson_matches_stata[bigsd-laplace]`
  passes on Linux and fails on GitHub's Windows runner: the constant's standard error is 0.45391 there against
  Stata's 0.45410 (0.043%; the test allows 0.01%). The case is the badly scaled one (variables on 1e4 and 1e-3)
  that the test notes Stata itself barely converges on. Cause: `fit_mepoisson` takes the standard errors from a
  central-difference Hessian with step 1e-4 (`_grad_hess`), which multiplies the log likelihood's rounding,
  different per platform, by about 1e8. A Richardson-extrapolated or analytic Hessian would remove it. It is
  flaky rather than constant: the next Windows run passed. The test was left as it is (not loosened or
  skipped), so a Windows CI run can fail on it until this is decided.
- **Licence**: the repository has none; choose one before a public release.
- **Stata and R parity** were not run here (neither is installed); run `pytest tests/parity` on the
  laptop before tagging.
- **Real boundaries** (OCHA, GADM) were not downloaded here (the network allows neither host); the
  network tests (`ANORA_NETWORK=1`) and the Pakistan-based browser checks should be run once before tagging.
- The Explore charts of 2-3 December, listed in ROADMAP as never opened in a browser, opened without a
  console error here, but their numbers were not checked against a reference in the browser.
