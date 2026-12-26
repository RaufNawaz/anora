# Parity changes

Every change to a recorded reference output (`tests/parity/pakistan/golden/`, guarded by
`tests/parity/pakistan/GOLDEN.sha256`) or to a parity tolerance (`tests/parity/TOLERANCES.json`), newest first,
each with the ruling that allowed it. Parity with Stata and R is never loosened; a tolerance has never changed.
The vision allows one golden change before 1.0, this first entry (docs/VISION_1_0.md, "Freeze until 1.0").

Open for Rauf: docs/PLAN_1_0.md G1 makes `PARITY.md` the release's receipt, attached to each tag and not committed;
this committed file of golden changes was written for K1 before that was settled. Either this entry moves into
G1's receipt, or G1 and the vision say the file is committed and the receipt adds to it.

## 26 December 2026: fragility gives no Cook's D at leverage 1 (decision 17)

**Status: not finished, not to be merged yet.** K1's check is the guard red before `--write` and green after (done,
below) and the Stata and R parity re-run on Rauf's laptop (not done: neither is on the machine that made this
change). The task is done when that re-run passes and its receipt is attached.

**Ruling.** Rauf, 26 December 2026, in the chat, on decision 17 of docs/VISION_1_0.md: "Fix before 0.1". A unit at
leverage 1 - 1e-9 or above is given no Cook's D, as Stata's `cooksd`; the most influential unit is the largest D
among the rest. Task K1 of docs/PLAN_1_0.md.

**Why.** A unit alone in its fixed effect's group (Islamabad, alone in its province) is fitted exactly: its
residual is rounding (about 1e-15) and so is 1 - h, so the viewer's D was rounding divided by rounding (about 5),
or Infinity where h rounded to 1 or above. The fragility check then refitted without Islamabad and called it the
most influential unit (docs/VISION.md, the open item of 2 December).

**Code.** `src/anora/stats/robust.py`, `fragility`: `LEV1 = 1 - 1e-9`; a unit with h at or above it gets no D
(it cannot be the most influential unit). Its leverage is still computed and reported. Test:
`tests/unit/test_fragility_generic.py::test_no_cooks_d_at_leverage_one`.

**Goldens changed: four files, and in each only `frag.top`** (at `runSpec.frag.top` and `entry.frag.top`, the
same object twice). Proved by parsing each file before and after and listing the leaves that differ (8 a file,
all under those two keys), and by comparing the JSON text with both `top` values cut out: identical, byte for
byte. No other golden changed (the guard's manifest differs in these four lines only); `frag.lev` did not change.

| Specification | `frag.top` before | `frag.top` after |
|---|---|---|
| `ols_district_fe_province` | Islamabad, D = 5.120236973371532 | Chitral Upper, D = 0.08030087743802349 |
| `ols_tehsil_fe_province_cl_district` | Islamabad, D = Infinity | Faisalabad City, D = 0.038436932433897966 |
| `ols_tehsil_fe_district` | Islamabad, D = Infinity | Hyderabad, D = 0.05222534817075995 |
| `poisson_district_fe_province` | Islamabad, D = Infinity | Lahore, D = 2.660864841659426 |

Each `top.fit` (the refit without that unit: n, b, p) changed with it.

**How the new rows were recorded.** By the reference implementation, not by Anora: `tools/goldens/k1_leverage1.cjs`
opens a temporary copy of `tests/parity/pakistan/source/viewer_index.html` with the one line of its `fragility()`
changed to the ruling (`h < 1 - 1e-9 ? ... : -Infinity` in place of `h < 1 ? ... : Infinity`; the source file is
not edited), calls the page's `runSpec` for the four specifications and writes its `frag.top` in place of the
recorded one. Everything else in each file is kept as recorded on 26 November 2026. A whole re-recording was not
used: in this sandbox's Chromium (Playwright 1.63.0, the goldens were recorded with 1.61.1) other rows move in the
last bit (for example `cjData.X` of `log1p`, 1.0986122886681096 against 1.0986122886681098), which this ruling does
not cover. A whole re-recording of the four specifications by the changed page, in the same Chromium, gives the
same `frag.top` as the spliced files and differs from the unchanged page's only under `frag.top`; the unchanged
and changed pages agree exactly on `ols_district_hc1` (a control without a unit at leverage 1). Anora's Python
reproduces the new rows within the parity rules (estimates to relative 1e-9, p-values to 1e-6).

**Guard.** `tests/unit/test_guard.py` red before `--write` ("golden files changed" naming exactly the four), green
after; `TOLERANCES.json` unchanged.

**Checks run** (Linux sandbox, 26 December 2026): `tests/parity/test_robust.py -k fragility` (18, hexagons
included), `tests/parity/test_run.py`, `test_end_to_end.py`, `test_codegen_text.py` (not slow: 110), the slow
`test_run.py` and `test_project_context.py` cases for the hexagon fixed-effect specification and `run_spec`, the
`test_project_context.py` cases of the four specifications, and `test_codegen_run.py` for them (Python; Stata and R
not on this machine).

**Not affected.** The generated Stata, R and Python code computes no fragility (`src/anora/codegen/` has no Cook's
D), so `stataCode`, `rCode` and `stataRequest` in these goldens are unchanged and the Stata and R parity runs
compare the same estimates as before; they still want a re-run on Rauf's laptop for G1's receipt. The viewer
(`source/viewer_index.html`, a byte-for-byte copy) still gives the old rows: from this change Anora and the viewer
differ, by this ruling, on these four specifications' `frag.top`.

**Left open.** The largest-leverage row (`frag.lev`) still picks among units tied at leverage 1 by rounding: in
`ols_tehsil_fe_district` five tehsils are at leverage 1 (Barkhan, Bhag, Sherani, Islamabad, Mastuj), and the row
names Islamabad because its h rounds to 1.0000000000000022. The ruling did not cover it; changing the tie rule
would be a second golden change.
