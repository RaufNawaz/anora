# Synthetic parity goldens (the sample)

Reference outputs recorded from the Shrines viewer's own JavaScript (`runSpec` and the functions around it) on the
sample's tables, for the parity test `tests/parity/test_synthetic.py`. docs/PLAN_1_0.md A14; what was found:
`docs/findings/synthetic_goldens_2026-12.md`. **First try, on the lane branch for Rauf's review as code owner (F3)
before any merge.**

## How they were made (27 December 2026, Linux sandbox)

1. `python tools/goldens/sample_page.py build/goldens/sample_page.html`: builds the sample (`anora demo`, seed
   20270112, no network) in a temporary folder and writes a copy of `tests/parity/pakistan/source/viewer_index.html`
   (read, never edited) with the sample's tables embedded in place of Pakistan's and two lines of its code changed
   (`CHANGES` in that script: a district's province is the first 4 characters of its id, not 3; the exposure list
   is the sample's `population`). The page is not committed: it carries the viewer's code.
2. `PAGE=build/goldens/sample_page.html OUT=tests/parity/synthetic/golden SPECS=tools/goldens/specs_sample.cjs
   CURVE=ols_district_two_x node tools/goldens/make_goldens.cjs`: the 20 specifications of
   `tools/goldens/specs_sample.cjs` (which of the Pakistan 24 are left out, and why, is at its head), with
   Playwright 1.63.0 and its Chromium (build 1243). The Pakistan goldens were recorded with Playwright 1.61.1 on a
   Mac; that Chromium could not be downloaded here.
3. `python tests/parity/test_synthetic.py --write`: `GOLDEN.sha256`, every file under `golden/` (sha256sum's format,
   text files hashed with LF endings, as `tests/unit/test_guard.py` hashes the Pakistan ones).

No file here was recorded from Anora's output, and none was edited by hand. A difference between Anora and these
files is a finding, never a reason to edit a file or a tolerance; changing them is a parity change (PARITY.md).

## What they hold

The same files as `tests/parity/pakistan/golden/` (docs/BUILD_GUIDE.md section 2): `meta.json`, `tables/`,
`geometry/`, `primitives.json` (independent of the data; this Chromium's, apart from Pakistan's in the last bits),
`specs/` (20 files and `index.json`, whose `seconds` column is the recording's timing), `bh.json`, `curve.json`. The
tehsil files are empty: the sample has three levels. The data are the sample's, made up and released under CC0 1.0 (src/anora/sample); they
hold no Pakistan or GADM data (`tools/release/public_tree.py check` finds no restricted file here, and the parity
test runs its path, hash and marker rules on every file).

## Checking a re-recording

`tools/goldens/compare_goldens.py MANIFEST OUT` says, file by file, how a folder `make_goldens.cjs` wrote differs from
the recorded one (byte for byte, the same JSON text in other bytes, last bits, or the leaves). For the Pakistan
goldens, A14's check as Rauf ruled it on 27 December 2026 (PARITY.md) is its `--rule a14`: every file of
`tests/parity/pakistan/GOLDEN.sha256` as decompressed JSON within the existing tolerances, each leaf judged by the
rule of the parity test that reads it (`test_run._judge` in `specs/`; elsewhere `test_dist`'s, `test_curve`'s,
`test_models`' and the others' tolerances where they compare with one, and the same value where they compare with
`==` or read it as data; none written in the tool), leaving out `specs/index.json`'s `seconds` column and the
`frag.top` and `frag.lev` leaves of the four files K1 spliced; it exits 1 on any other difference. Run in the Linux
sandbox on 27 December 2026:

    OUT=/tmp/pk node tools/goldens/make_goldens.cjs
    python tools/goldens/compare_goldens.py tests/parity/pakistan/GOLDEN.sha256 /tmp/pk --rule a14
    compare goldens, rule a14: 17 same, 16 within tolerance, 5 left out by the rule, 2 differs        (exit 1)

The two that differ are `tables/district.json.gz` and `tables/tehsil.json.gz`: three values of the
`pf_per_1000km2` column in their last bits (largest relative 2.7e-14). These tables are the data the parity tests
start from, which no test holds to a tolerance, so the check does not pass here; whether it passes on the Mac with
Playwright 1.61.1, or those leaves are ruled on, is Rauf's call. In a copy of the recorded goldens, one estimate
moved by 2e-9 relative and a p by 2e-6 give "1 differs" and exit 1
(`docs/findings/synthetic_goldens_2026-12.md`, step 1). The rule is refused on this folder's manifest: its left-out
leaves name Pakistan's K1-spliced files, and these goldens were never spliced, so a fragility row here that differs
must be seen.

## Not yet

- Stata reruns of the 14 estimated specifications' generated code, and R reruns on Rauf's laptop:
  `pytest tests/parity/test_synthetic.py -m "stata or rlang"` (the generated Python and R, R 4.3.3, passed in the
  sandbox; Stata is not there).
- A re-recording on the Mac with the pinned Playwright, compared with `tools/goldens/compare_goldens.py
  tests/parity/synthetic/GOLDEN.sha256 OUT`. Its `primitives.json` would be byte for byte Pakistan's (it does not
  depend on the data), a copy of a restricted file by `public_tree.py`'s hash rule, and `test_no_restricted_data`
  turns red on it: keep the Mac's other files and leave `primitives.json` out (a parity change).
- F3's CI step and CODEOWNERS entry, which the plan has cover this `GOLDEN.sha256` too.
