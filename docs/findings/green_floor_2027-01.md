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

## Not measured

The hosted runner's time per job and the monthly minutes: no run on GitHub yet. The daily run on `main` (`cron:
"17 3 * * *"` in the plan) is not in `ci.yml`: this lane's workflows trigger only on pull requests, pushes to
`main` and a manual run, and a schedule needs Rauf's word (Actions minutes on the private repository). Rauf ruled
on 26 December 2026 that CI gains a nightly run on main: `.github/workflows/nightly.yml` runs F2's three jobs at
03:17 UTC, the python one on the whole suite but Stata, R and network (the 41 slow hexagon goldens included: 41
passed in 60 s here; the whole suite was not run here), the web one as in `ci.yml`, and `verify.cjs` on the CI
project; its browser loop, run here, gave the same 280 ok and 13 FAIL as above in 3 min 56 s, so its browser job
is red, as the push job is, until F5 and F8.
