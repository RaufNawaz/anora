# The green floor: CI's commands, timed (PLAN_1_0 F2)

*First entries 26 December 2026, in the Linux sandbox (Python 3.12.3 for the locked environment, Node 22.24.0,
Playwright 1.63.0 with its Chromium 1243, because Playwright 1.61.1's Chromium could not be downloaded there:
`cdn.playwright.dev` is blocked). These are not hosted-runner times: the first runs of
`.github/workflows/ci.yml` on GitHub replace them, with the monthly minutes they imply. F6 adds the full suite on
both machines; G3 the performance budgets.*

## Each command of `ci.yml`, run here

| Job | Command | Result | Time |
|---|---|---|---|
| python | `uv lock --check` | the lock matches `pyproject.toml` | under 0.1 s |
| python | `uv sync --locked --python 3.12 --extra geo --extra server --extra dev` | 51 packages, from a warm cache | 3.2 s |
| python | `uv run --locked ruff check src tests` | 2 findings before F13 (`src/anora/ai/tools.py:86` I001, `tests/unit/test_workbench_blinding.py:93` RUF059), so the job is red until F13 | 0.1 s |
| python | `uv run --locked pytest -q -m "not slow and not stata and not rlang and not network"` | not run in full here (the fast set is 1,907 of 1,992 tests; the baseline's full suite took 11 min 34 s on the laptop). The selection checked on `tests/parity/test_run.py`, `tests/parity/test_codegen_run.py`, `tests/unit/test_ci_project.py`: 80 passed, 35 deselected | 35.8 s for those three |
| python | `uv run --locked pytest -q tests/unit/test_guard.py` | 3 passed | 0.05 s |
| web | `npm ci --prefix web` | in a copy of `web/package.json` and its lock | 8.1 s |
| web | `npm run --prefix web typecheck` | clean | 2.9 s |
| web | `npm run --prefix web check:classes` | "classes match mapclassify" | 0.3 s |
| web | `npm run --prefix web build` | built | 5.7 s |
| browser | `npm ci --prefix tools/browser` | Playwright 1.61.1, @axe-core/playwright 4.14.1, h3-js 4.5.0 (`verify.cjs` requires it, and the job installs no `web/node_modules`) | 0.9 s |
| browser | `npx --prefix tools/browser playwright install --with-deps chromium` | not possible here (download host blocked) | — |
| browser | `uv run --locked python tools/ci/make_ci_project.py /tmp/ci/sample` | Testland: 1 / 3 / 36 units, 1,094 hexagons, 7 frame checks pass, 4 datasets matched 36 of 36 | 1.0 s |
| browser | `anora open ... --no-browser`, then `curl` on `/api/project` | answered | under 4 s |
| browser | `VERIFY_SOFTWARE_GL=1 node web/scripts/verify.cjs http://127.0.0.1:8771/ shots ci` | **280 ok, 13 FAIL** (below), exit 1 | 4 min 1 s |

`.github/workflows/ci.yml` parses (PyYAML) and `actionlint` 1.7.7 reports nothing.

The first `verify.cjs` run found `h3-js` through the checkout's `web/node_modules`, which the browser job does not
have; there it stopped at `Cannot find module 'h3-js'` before any check. With h3-js in `tools/browser`, rerun as CI
resolves modules (a copy holding only `web/scripts`, `tools/perf` and `tools/browser`, `NODE_PATH` set to
`tools/browser/node_modules`, Playwright 1.61.1 pointed at the sandbox's Chromium 1243 because its own cannot be
downloaded here): the same 280 ok and the same 13 failures.

## verify.cjs on the CI project: the 13 failures

Run once, under SwiftShader, on the project `make_ci_project.py` builds. Each failure is one of three kinds, and
none is in the CI files; each belongs to a task in the checks lane:

1. **The hexagon hover (8 failures, desktop light and dark).** "the hover at the middle of hexagon 8521ae77fffffff
   names null", then the four checks that follow from it (the card's title, how it was assigned, its containing
   units, the ring when zoomed out). This is the 8 s `waitForFunction` at `web/scripts/verify.cjs:1118` that F8
   replaces with an event wait; it failed 1 Pakistan run in 3 under SwiftShader in the baseline, and both desktop
   contexts here.
2. **"no crowded place found at the opening view to test a tap" (2, phone light and dark).** Testland's 36
   one-degree squares have no crowded place at the opening view; the check assumes Pakistan's 160 districts. F5
   (project-neutral checks) owns it.
3. **"at 320 x 200" (1, desktop light).** `{"stage":300,"sh":3259,"ch":200,"sw":358,"cw":320,"overflowY":"auto"}`:
   the page scrolls and the map keeps 300 px, but the page is 358 px wide in a 320 px window (`sw > cw`), so it
   scrolls sideways. Not project-specific as far as read; not run on a Pakistan copy here.

Until F5 and F8 land, the browser job is red on every run.

## The 13 failures, diagnosed (26 December 2026, later)

None was F8's wait (already an event wait, `__anoraMapDebug.hexHovers`) or a flaky renderer; Testland
(`web/scripts/fixtures/make_testland.py`) gave the same failures but the 320 px one, so the checks lane's "all passed"
there was not reproduced in this sandbox. Each, and what was done:

1. **The hexagon hover (10, desktop light and dark).** The first hexagon the grid scan meets is pointed at in its
   middle. After the find step has fitted the map to one of Testland's 36 districts, hexagons are 110 px wide and the
   one met at the top-left grid point had its middle above the canvas, on the toolbar: the pointer reached no hexagon,
   so no hover event, no card, no ring. A check assumption (Pakistan's hexagons are a few pixels wide), not an app bug:
   `verify.cjs` now takes the first hexagon whose middle is on the map canvas (`document.elementFromPoint` at it is
   the canvas, so neither off the map nor under a notice). Every check after it is unchanged.
2. **"no crowded place found at the opening view to test a tap" (2, phone).** Right by the app's own rule: at the
   opening view every Testland district is over 48 px on a phone, so a tap there selects. The check now looks at the
   opening view and, finding none there, one zoom step out at a time (at most 3); Testland has one a step out (zoom
   5.26 to 4.26) and the tap is tested as before (zoom +2, nothing selected).
3. **"at 320 x 200" (1, desktop light, the CI project only).** A real layout bug: with a dataset imported the toolbar
   shows the Data picker, which below 720 px shared the find box's row and shrank below its label and select (the
   select stuck out to 358 px). `web/src/data.css` gives the picker a 160 px least width, so it wraps to the next row
   beside the map buttons, as its comment intended. The same check proves it: red with the old CSS on the CI project
   (Testland, which has no dataset, never showed the picker), green with the new.

CI's project is now Testland itself: `tools/ci/make_ci_project.py` builds it with `make_testland.build` (named
districts, nothing imported) and `tests/unit/test_ci_project.py` holds `fixtures/testland.json` to it (every key of
its CSVs but the two made to miss is a district there), so the CI project and the checks' fixture cannot disagree
again. `tools/ci/browser_checks.sh` runs every check that runs on it, each on a fresh copy with its own server
(`verify.cjs` with the fixture's datasets imported, so the Data picker is on the page it measures); `ci.yml` runs it
once and `nightly.yml` three times. Running every script there found two more, both real:

4. **verify_workbench.cjs, "sorted by test_value" (1 run in 1).** Browse set `aria-sort="ascending"` when the header
   was clicked, before the sorted rows arrived from the server, so a screen reader (and the check, which waits on it)
   was told the table was sorted while the old rows were shown. `web/src/Browse.tsx` now says the order of the rows on
   screen.
5. **verify_explore.cjs, a console error after the reload (1 run in 1; a race, so not every run).** With a blinded
   plan saved, a page restored with a compare-two map of `test_outcome` asked the server for that column, was refused
   (403, written to the console twice) and offered "Try again", which could never work. The map now reads the plan's
   blinded variables (App's `readPlanMark`, now also after each Plan action) before it asks for any column, asks for
   none the server would refuse (`blindedColumn` in `web/src/Data.tsx`, the rule of `server/plan_routes.py`), says
   "test_outcome is a planned outcome, blinded until the plan is sealed" with nothing to try again, and draws no values
   read before the plan blinded them.

Not run by `browser_checks.sh`: `verify_p_rule.cjs` and `verify_parent_map.cjs`, which need the five-district demo
project of the unit tests (its `nt_survey` dataset and test `claude-1`), for which no builder is committed. (Since
PLAN_1_0 LEFT-4 they and `verify_remove.cjs` run on Testland and are in `CHECKS`: each logs its own test and adds
its own dataset, the parent mapping's from `fixtures/testland/parent_survey.csv`.)
`verify_conjecture.cjs`'s R step is a skip with its reason where `/api/tools` finds no Rscript (as the Python tests
skip R), and still a failure where R is found but cannot run it; CI's runners install no R, so CI skips it.

Here, under `VERIFY_SOFTWARE_GL=1` (Playwright 1.63.0's Chromium, as above), `browser_checks.sh` on the CI project
passed 3 runs of 3, every one of its 13 scripts "all passed" each time (`verify.cjs` 301 ok, 0 FAIL in each;
`verify_conjecture.cjs` "all passed (4 skipped)", R absent): 26 min 23 s for the three, about 9 min a run, of which
`verify.cjs` takes 3.5 min. Not yet run on GitHub.

## The wheel's size against its budget (A1, A2, decision 9; 27 December 2026)

Built here as `.github/workflows/wheel.yml` builds it (`tools/release/write_build.py`, `tools/release/licences.py
notices wheel`, then `tools/check_wheel.sh`, which runs `uv build --wheel`; uv 0.11.32, Node 22.24.0, Linux) at
e034a4a: `anora-0.1.0.dev0-py3-none-any.whl` is **6,678,475 bytes (6.68 MB) against the 10 MB budget** (the plan's
performance budgets, a Call), 413 files, 19.8 MB unpacked. Compressed, the map (`anora/web`, 173 files) is 4.84 MB,
the manual (`anora/manual`, 38 files) 0.89 MB and the rest 0.89 MB, of which the third-party notices take 53,394
bytes (303,166 unpacked), the SBOM 8,395 (125,160) and `_build.py` 187. Without the notices and SBOM it was
6,616,320 bytes. check_wheel.sh passed on it: `anora 0.1.0-dev (commit e034a4a465a0, lock 3035f64390c2)`, the
sample's log beginning with an "opened-by" event carrying that commit and lock whole, and the map and the manual
served from the installed wheel. Not yet measured on a hosted runner: wheel.yml has not run on GitHub.

## The CI project becomes `anora demo`'s sample (F5's sample fixture, 27 December 2026)

`ci.yml`'s and `nightly.yml`'s browser jobs now run `uv run --locked anora demo /tmp/ci/sample` and every check with
`VERIFY_FIXTURE=web/scripts/fixtures/sample.json`. The fixture's files (`web/scripts/fixtures/sample/`) are
Testland's, row for row and value for value, under the sample's names (`fixtures/make_sample.py`;
`tests/unit/test_sample_fixture.py` holds them to it and to the sample). The sample is not bare: it holds three
datasets of its own (one, `district_survey`, with two keys to decide), a sealed plan, six tests (`sample-5`
hidden) and a paper. Five scripts assumed a project with none of these and were made neutral, each with the same
number of `ok(` lines as before (counted with `grep -c "ok("` at c1d18d7 and after):

| Script | What the sample showed | Change |
|---|---|---|
| `verify_conjecture.cjs` (28) | "hidden, still counted" was there before Hide (`sample-5`) | waits for the server's hidden count to rise by one and fall back; Show is pressed on the hidden test's own row |
| `verify_extras.cjs` (24) | the uncounted "Exploratory: logged after the plan was sealed" line among Read with care's flags | the server's flags are compared without that line (`verify_care.cjs` checks it) |
| `verify_maps.cjs` (32) | the page opens at provinces, whose columns compare two then offers; the composite takes in the sample's welfare; the figure's compare two took other columns | opens at the fixture's level; unticks every composite part but test_a and test_b; picks both for the figure |
| `verify_paper.cjs` (22) | the sample's tests are ticked for its own paper | unticks every test but its two |
| `verify_remove.cjs` (17) | the rail's dot stays after the discard for `district_survey` | GET /api/datasets after the discard must no longer count the discarded dataset toward the keys to decide, and must count exactly the project's own that did before (`district_survey` on the sample, none on Testland); then the dot must stay while one is left, else clear (review, 28 December: the dot alone no longer tested the discard on the sample) |

Four scripts truly need a project with no plan, and keep Testland (`tools/ci/make_ci_project.py`, given to
`browser_checks.sh` as `NO_PLAN_BASE`, with `fixtures/testland.json`): `verify_plan.cjs`, `verify_explore.cjs` and
`verify_care.cjs` draft and seal a plan, and `verify_workbench.cjs` writes one for its blinding step; on the sample
each stops at "this project already has a plan" (or PUT /api/plan's 409), and a sealed plan cannot be undone or
removed from a copy without breaking its log. Run here (Chromium 1243, SwiftShader): every script "all passed" on
the sample, those four on Testland, and the five changed scripts on Testland as well. One full run here (17 min 16 s) was red
on `verify_plate.cjs` alone: GET /api/jobs/... answered 500 when `prereg.state` read a line of
`analyses/log.jsonl` part-written (`JSONDecodeError` in `log._raw`), a race between the job's read and a write
that does not depend on the project; run again on its own, it passed twice. It is an issue for the log's reader, not
a reason to keep Testland. A second full run (16 min 17 s, with other work loading the machine) was red on
`verify_data.cjs` alone: ArrowUp in the match review read the focus at once and found the row below; run again on its
own it passed twice, and the step now waits up to 5 s for the focus to move (same `ok(` count, 49), passing after.
`browser_checks.sh` exits 2 when `NO_PLAN_BASE` names a folder it cannot enter (before, a mistyped path became an
empty value and the four ran on the sample's plan, red as if the product were), and with no `NO_PLAN_BASE` and a BASE
that has a plan it skips the four, naming them on stderr and in the summary (`tests/unit/test_ci_project.py`).

## The scheduled gates (PLAN_1_0 "Daily on main" and "Weekly", 27 December 2026)

`nightly.yml` gains a second schedule, `41 4 * * 1` (Mondays), and two jobs. `wheel`, daily with the others: A1's
`tools/check_wheel.sh` (the wheel with the map and the manual inside, installed as a uv tool into a fresh folder with
the constraints file, `anora demo`, `anora open`, the page and `/manual/` served); here it passed (a 6,615,992-byte
wheel, 173 files of the map and 38 of the manual). `audit`, on the Monday schedule only (the daily jobs skip it; a run
by hand runs all): `npm audit --omit=dev` against `docs/findings/npm_audit_2027-01.md` (here: critical 0, high 9,
moderate 4, each as recorded, "within the record") and `uvx pip-audit -r constraints.txt --no-deps --disable-pip` on
the constraints the release ships (`uv export --locked --format requirements-txt --no-hashes --extra geo --extra
server --no-emit-project`, release.yml's step; every line is pinned, so pip-audit asks PyPI's advisory data about
each pin without installing anything): here, 62 pinned packages, "No known vulnerabilities found". The daily runs of every
check three times on each engine are the browser job's (WebKit: docs/findings/webkit_2027-01.md). Neither schedule
has run on GitHub.

## Server ready (PLAN_1_0 G3, 28 December 2026)

`tools/perf/ready.py <project> --runs 10` starts `anora open --no-browser` on a free port, polls GET `/api/project`
every 50 ms until it answers 200, prints the seconds from the start to that answer, and stops the server (its whole
process group) after each run. Run in the Linux sandbox, a sandbox number and not one of Rauf's machines (4 CPUs,
load average about 1 from other work, Python 3.12.3, the tree at 7c23fc9, warm disk):

| Project | Runs | Median | Maximum | Budget |
|---|---|---|---|---|
| Testland (`tools/ci/make_ci_project.py`) | 10 | 1.80 s | 1.99 s | 3 s |
| the sample (`anora demo`) | 10 | 1.75 s | 1.95 s | 3 s |

The plan's 1.47 s (Testland, 26 December, its baseline's sandbox) was measured before this script existed, so the two
are not read as a trend. Rauf's Mac and Windows laptop: not measured (`uv run python tools/perf/ready.py <project>` on
each).

## Not measured

The hosted runner's time per job and the monthly minutes: no run on GitHub yet. The daily run on `main` (`cron:
"17 3 * * *"` in the plan) is not in `ci.yml`: this lane's workflows trigger only on pull requests, pushes to
`main` and a manual run, and a schedule needs Rauf's word (Actions minutes on the private repository). Rauf ruled
on 26 December 2026 that CI gains a nightly run on main: `.github/workflows/nightly.yml` runs F2's three jobs at
03:17 UTC, the python one on the whole suite but Stata, R and network (the 41 slow hexagon goldens included: 41
passed in 60 s here; the whole suite was not run here), the web one as in `ci.yml`, and `verify.cjs` on the CI
project; its browser loop, run here, gave the same 280 ok and 13 FAIL as above in 3 min 56 s, so its browser job
is red, as the push job is, until F5 and F8.

For the merge with `claude/confident-carson-64fvcl` after d821920: `verify_care.cjs` (fixture imported, seals a plan)
joins `CHECKS` in `tools/ci/browser_checks.sh` and its fixture-import case; `verify_initials.cjs` (`anora demo` and a
throwaway settings folder) and `verify_remove.cjs` (the demo project's `nt_survey` and `claude-1`) join its "Not here"
list; the runner is run again on the merged tree before the ROADMAP line that it runs every check is trusted.

## The goldens guard (F3, 27 December 2026)

In the tree: `.github/CODEOWNERS` names Rauf (@raufnawaz) for `tests/parity/`, `tests/goldens.py`,
`src/anora/stats/run.py` and `src/anora/codegen/`; `tools/ci/parity_change.sh BASE` is red (exit 1) when
`BASE...HEAD` touches a `GOLDEN.sha256` under `tests/parity/`, a file under `tests/parity/*/golden/` or
`tests/parity/TOLERANCES.json` and no commit in `BASE..HEAD` has a message line starting `parity change:`;
`ci.yml`'s python job runs it after the guard test, with the checkout's whole history, against the pull request's
base branch, the push's previous `main` (`github.event.before`) or, run by hand, `origin/main`. A base that is not a
commit there (a force push to `main`) is exit 2, red. A push run checks only its own `before..sha`, so each push
run has its own concurrency group (its sha): in the shared group GitHub cancelled a run still waiting when a newer
one queued, and the cancelled push's commits would never be checked. `tests/unit/test_parity_change.py` builds a
throwaway repository and branch for each case (the plan's "a throwaway branch goes red", done locally), and one case
checks that `ci.yml` gives each push run its own group: 14 passed.
`actionlint` reports nothing on `ci.yml`; the workflow has not run on GitHub (it cannot run in this sandbox).

On this branch against `origin/main` it is green, naming the four Pakistan goldens, both manifests and the 36
synthetic files, because K1b's commit (614d87a) has the line. The check reads the whole branch, so that one line
also covers the synthetic goldens of 3f0564a, which has none (K1's 80d4019 has it only after its `fix(stats): `
prefix): from 614d87a to HEAD it is red. A check per commit, or per guarded file, would be stricter; that is Rauf's
call. PARITY.md's two entries say these commits predate the guard; history is not rewritten.

Left to Rauf, in the repository's settings, not in the tree: branch protection on `main` requiring the python, web
and browser jobs and a code owner's review. On a private repository protected branches may need a paid GitHub plan
(not checked here; the plan's risk 6); without it the step turns a parity change red and GitHub requests Rauf's
review, but neither stops a merge. Whether `.github/CODEOWNERS`, `tools/ci/parity_change.sh` and `ci.yml` are
themselves owned (a branch could otherwise drop the step) is his decision too.
