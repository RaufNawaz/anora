# Parity changes

Every change to a recorded reference output (`tests/parity/pakistan/golden/`, guarded by
`tests/parity/pakistan/GOLDEN.sha256`, and `tests/parity/synthetic/golden/`, guarded by its own `GOLDEN.sha256`) or to a parity tolerance (`tests/parity/TOLERANCES.json`), newest first,
each with the ruling that allowed it. Parity with Stata and R is never loosened; a tolerance has never changed.
The vision allows one golden change before 1.0, this first entry (docs/VISION_1_0.md, "Freeze until 1.0").

This file is committed: it is the running record of every parity change, and each release's parity receipt
(docs/PLAN_1_0.md, G1) adds a row to the table below (Rauf's ruling of 26 December 2026, which settled the question
this file left open for him). The row sums the receipt up; the receipt keeps the detail: every golden and fixture,
its tolerance and result, and whether a stranger can reproduce it. The largest-difference column fills from the first
tag: `tools/release/parity_receipt.py` runs the parity tests with `tools/release/largest_diff.py`, a pytest plugin
that records each file's largest passing difference, and release.yml's parity-receipt job does so on every v* tag
(PLAN_1_0 P6). It fills only on a tagged release run; no tag has been made, so it is empty.

## Release receipts

| Tag | Date | SHA-256 of `GOLDEN.sha256` | SHA-256 of `TOLERANCES.json` | Parity files | numpy, scipy, BLAS | Stata, R | A stranger can reproduce | Largest difference | Receipt |
|---|---|---|---|---|---|---|---|---|---|

No release has been receipted yet; `v0.1.0`'s receipt (G1) is the first row.

## 27 December 2026: the synthetic goldens added, provisional (A14; decision 9)

**What.** A second set of recorded reference outputs, `tests/parity/synthetic/golden/` (36 files) guarded by
`tests/parity/synthetic/GOLDEN.sha256` (SHA-256 begins `e0c37f072a88e965`), recorded by `tools/goldens/make_goldens.cjs` from the
viewer page's own JavaScript (`runSpec`) on the sample's tables (`tools/goldens/sample_page.py`, two generated
loading changes, no statistics changed), never from Anora's output. `tests/parity/test_synthetic.py` compares
Anora with them under the existing rules. Nothing under `tests/parity/pakistan/` and nothing in `TOLERANCES.json`
changed. They hold no GADM data (`tools/release/public_tree.py check`: 0 restricted files), so a public tree can
carry them.

**Ruling.** Rauf, 27 December 2026, as code owner: merged, marked **provisional**. They were recorded on Linux
(Playwright 1.63, Chromium 1243), not on the Mac's pinned Playwright 1.61.1. They stay provisional until re-recorded
on the Mac and compared with `tools/goldens/compare_goldens.py`; keeping either recording then is its own entry
here. `primitives.json` would then equal Pakistan's byte for byte and is left out of the synthetic set at that point.

**Differences found** (strict expected failures, findings, not reasons to edit a golden; Rauf: left as findings for
now): `refuse_fe_district_at_hex` (the viewer refuses district fixed effects at hexagons, Anora allows them), and
`ols_district_knn` read as the app reads a project (longitude scaled by the project's mean latitude, the viewer's by
cos 30 degrees: 5 of 48 districts get other neighbours; Moran's I 0.3283 against 0.3276). Detail:
`docs/findings/synthetic_goldens_2026-12.md`.

**Before the guard.** The commit that added them, 3f0564a, has no line starting `parity change:`; it predates
`tools/ci/parity_change.sh` (F3), so it is recorded here rather than rewritten.

**Checks run** (Linux sandbox, 27 December 2026): `tests/parity -q` 881 passed, 29 skipped (no Stata), 2 xfailed;
`test_synthetic.py` with `test_guard.py` 116 passed, 14 skipped, 2 xfailed. The 14 Stata runs are Rauf's (Windows).

## 26 December 2026: fragility gives no Cook's D at leverage 1, and breaks a tie at leverage 1 by unit id (decision 17)

**Status: not finished, not to be merged yet.** The check of K1 and K1b is the guard red before `--write` and
green after (done, below) and the Stata and R parity re-run on Rauf's laptop (not done: neither is on the machine
that made this change). The task is done when that re-run passes and its receipt is attached.

**Ruling.** Rauf, 26 December 2026, in the chat, on decision 17 of docs/VISION_1_0.md: "Fix before 0.1". A unit at
leverage 1 - 1e-9 or above is given no Cook's D, as Stata's `cooksd`; the most influential unit is the largest D
among the rest. Task K1 of docs/PLAN_1_0.md. Rauf's second ruling that day (K1b): the largest-leverage row's tie
among units at leverage 1 is fixed in the same parity change, still the one golden change before 1.0, by a stated
rule: among units at leverage 1 - 1e-9 or above, the first by unit id; otherwise the largest leverage, as before.

**Why.** A unit alone in its fixed effect's group (Islamabad, alone in its province) is fitted exactly: its
residual is rounding (about 1e-15) and so is 1 - h, so the viewer's D was rounding divided by rounding (about 5),
or Infinity where h rounded to 1 or above. The fragility check then refitted without Islamabad and called it the
most influential unit (docs/VISION.md, the open item of 2 December). Units at leverage 1 are all fitted exactly;
which of them has the largest h is rounding, so the largest-leverage row named whichever rounding put highest.

**Code.** `src/anora/stats/robust.py`, `fragility`: `LEV1 = 1 - 1e-9`; a unit with h at or above it gets no D
(it cannot be the most influential unit). Its leverage is still computed and reported. Among units with h at or
above `LEV1` the largest-leverage row (`lev`) names the first by unit id (string order), with that unit's own h;
when no unit is there it is the largest h, as before. Tests:
`tests/unit/test_fragility_generic.py::test_no_cooks_d_at_leverage_one` and
`::test_largest_leverage_tie_at_one_first_by_unit_id`.

**Goldens changed: four files, in each `frag.top`, and in one also `frag.lev`** (at `runSpec.frag` and
`entry.frag`, the same object twice). Proved against base 158bac5's files by parsing each file before and after
and listing the leaves that differ (all under `frag.top` or `frag.lev`: 28, 32, 324 and 26 leaves), and by
comparing the JSON text with every `frag.lev` and `frag.top` value cut out: identical, byte for byte. No other
golden changed (the guard's manifest differs in these four lines only). `frag.lev` changed only where units were
tied at leverage 1: in all 24 specifications the viewer has a unit at leverage 1 - 1e-9 or above in four, and
more than one only in `ols_tehsil_fe_district` (Barkhan PK20201, h 0.9999999999996413; Bhag PK21801; Sherani
PK22701; Islamabad PK40101, 1.0000000000000022; Mastuj PK50801, 1.0000000000000018).

| Specification | `frag.top` before | `frag.top` after |
|---|---|---|
| `ols_district_fe_province` | Islamabad, D = 5.120236973371532 | Chitral Upper, D = 0.08030087743802349 |
| `ols_tehsil_fe_province_cl_district` | Islamabad, D = Infinity | Faisalabad City, D = 0.038436932433897966 |
| `ols_tehsil_fe_district` | Islamabad, D = Infinity | Hyderabad, D = 0.05222534817075995 |
| `poisson_district_fe_province` | Islamabad, D = Infinity | Lahore, D = 2.660864841659426 |

Each `top.fit` (the refit without that unit: n, b, p) changed with it.

| Specification | `frag.lev` before | `frag.lev` after |
|---|---|---|
| `ols_tehsil_fe_district` | Islamabad, h = 1.0000000000000022 | Barkhan, h = 0.9999999999996413 |

In the other three the one unit at leverage 1 (Islamabad) was and is the row; its recorded `frag.lev` is kept.

**How the new rows were recorded.** By the reference implementation, not by Anora: `tools/goldens/k1_leverage1.cjs`
opens a temporary copy of `tests/parity/pakistan/source/viewer_index.html` with two lines of its `fragility()`
changed to the rulings (the source file is not edited): `h < 1 - 1e-9 ? ... : -Infinity` in place of
`h < 1 ? ... : Infinity`, and
`if (h >= 1 - 1e-9 && hmax >= 1 - 1e-9 ? d.fs[d.idx[i]].id < d.fs[d.idx[ih]].id : h > hmax)` in place of
`if (h > hmax)`. It calls the page's `runSpec` for the four specifications and writes its `frag.top` in place of
the recorded one, and its `frag.lev` only where it names another unit than the unchanged page does; elsewhere the
recorded `frag.lev` is kept (in `poisson_district_fe_province` this Chromium gives Islamabad's h as
1.0000000000000013 against the recorded 1.0000000000000009, a last-bit move no ruling covers). Everything else in
each file is kept as recorded on 26 November 2026; running the script again gives the same files. A whole
re-recording was not used: in this sandbox's Chromium (Playwright 1.63.0, the goldens were recorded with 1.61.1)
other rows move in the last bit (for example `cjData.X` of `log1p`, 1.0986122886681096 against
1.0986122886681098), which these rulings do not cover. A whole re-recording of the four specifications by the
page with K1's line changed, in the same Chromium, gives the same `frag.top` as the spliced files and differs from
the unchanged page's only under `frag.top`; the unchanged and changed pages agree exactly on `ols_district_hc1` (a
control without a unit at leverage 1). Anora's Python reproduces the new rows within the parity rules (estimates
to relative 1e-9, p-values to 1e-6).

**Guard.** `tests/unit/test_guard.py` red before `--write` ("golden files changed" naming exactly the four; for
K1b, exactly `ols_tehsil_fe_district`), green after; `TOLERANCES.json` unchanged.

**Checks run** (Linux sandbox, 26 December 2026): `tests/parity/test_robust.py -k fragility` (18, hexagons
included), `tests/parity/test_run.py`, `test_end_to_end.py`, `test_codegen_text.py` (not slow: 110), the slow
`test_run.py` and `test_project_context.py` cases for the hexagon fixed-effect specification and `run_spec`, the
`test_project_context.py` cases of the four specifications, and `test_codegen_run.py` for them (Python; Stata and R
not on this machine). For K1b, the same day: `test_robust.py -k fragility` (18 passed, hexagons included;
`ols_tehsil_fe_district` red with the old rule), `test_run.py`, `test_end_to_end.py` and `test_codegen_text.py`
not slow (110 passed), their cases and `test_project_context.py`'s and `test_codegen_run.py`'s for the four
specifications (27 passed, 8 skipped for Stata and R), `tests/unit/test_guard.py` and
`tests/unit/test_fragility_generic.py`.

**Before the guard.** K1's commit 80d4019 has `parity change:` only after its `fix(stats): ` prefix, not at the
start of a line; K1b's 614d87a has the line. Both predate `tools/ci/parity_change.sh` (F3); history is not rewritten.

**Not affected.** The generated Stata, R and Python code computes no fragility (`src/anora/codegen/` has no Cook's
D), so `stataCode`, `rCode` and `stataRequest` in these goldens are unchanged and the Stata and R parity runs
compare the same estimates as before; they still want a re-run on Rauf's laptop for G1's receipt. The viewer
(`source/viewer_index.html`, a byte-for-byte copy) still gives the old rows: from this change Anora and the viewer
differ, by these rulings, on these four specifications' `frag.top` and on `ols_tehsil_fe_district`'s `frag.lev`.

**The tie, before K1b.** Until Rauf's second ruling the largest-leverage row picked among units tied at leverage
1 by rounding: in `ols_tehsil_fe_district` it named Islamabad because its h rounds to 1.0000000000000022. It is
fixed in this same entry (above), so this remains the one golden change before 1.0.
