# Anora — the plan for 0.1 alpha, with 0.2–0.5 and 1.0 in outline (26 December 2026)

*Builds VISION_1_0.md (the blue-sky vision of 26 December 2026, revised the same day after review, to land as
`docs/VISION_1_0.md`, new), with the production draft and the shipping audit of the same day. The vision is a draft:
none of its twenty-one decisions is ruled, and every "Call:" in it and here stands until Rauf rules. Decision numbers
here are the vision's. This plan executes the alpha (the green floor, 4–29 January 2027, and 0.1, 1–26 February
2027) task by task, and gives 0.2 to 1.0 in outline. Every path below was checked against the tree at commit
953658c on 26 December 2026; a path marked (new) does not exist yet. Sizes: S days, M 1–3 weeks, L 1–2 months, XL a
quarter or more; judgement, not measurement. "Rauf:" marks his decisions; "Call:" marks a choice made for him that
he has not confirmed. To land as `docs/PLAN_1_0.md` (new).*

## What this plan covers

| Milestone | Dates | Audience | Tag | Gate (in full under "Alpha exit gate", outline for the rest) |
|---|---|---|---|---|
| Green floor | Mon 4 – Fri 29 Jan 2027 | Rauf | none | CI green 7 consecutive days; browser checks 3 of 3 on both engines; the suite passes on the lock on both machines; the path fix and the log's lock file merged |
| 0.1 alpha | Mon 1 – Fri 26 Feb 2027 (the vision: by Sun 28 Feb) | Rauf and the collaborator | `v0.1.0` | The collaborator installs alone from one page and reads the sample's result within 10 minutes; a parity receipt; each of the two carries a study to a package on one branch only; no open bug that loses or rewrites project data |
| 0.2–0.3 | Mar – May 2027 | the same; beyond them only if decision 1 allows | `v0.2.0`, `v0.3.0` | Every view checked on both engines |
| 0.4 | Jun – Aug 2027 | the same; referees from here (door C) | `v0.4.0` | A CI test merges two branches of the sample with every old hash still verifying |
| 0.5 beta | tag Thu 30 Sep 2027; in use Oct 2027 – Jan 2028; judged Mon 31 Jan 2028 | a lab and a course (decision 1) | `v0.5.0` | At least 10 people on at least 5 machines finish course task 1 in under 30 minutes each with no terminal |
| 1.0 | rc1 Tue 15 Feb 2028; release April 2028 (Call; range Jan – Jul 2028) | strangers | `v1.0.0` | The stranger test |

Rauf, 26 November 2026 (PLAN.md §6, decision 2): "Rauf and one collaborator first. Installers, onboarding and
outside-user polish come later." Nothing in the alpha goes beyond that audience. What serves other people (launcher,
start screen, New study, Sheet, voice, door B, the lab and the course) waits on the vision's decision 1, asked before
0.2. The vision's alpha date is Sunday 28 February; the tag is planned for Friday 26 February. The date moves for a
gate, never for a feature.

## Measured on 26 December 2026 (the baseline)

Measured in the Linux sandbox on the tree at 953658c, with the session's venv (Python 3.13.18, numpy 2.5.5, scipy
1.18.1). Nothing was measured on macOS or Windows.

| What | Result | Command |
|---|---|---|
| Lint | 2 findings with ruff 0.17.8 (`src/anora/ai/tools.py:86` I001; `tests/unit/test_workbench_blinding.py:93` RUF059). `pyproject.toml` pins `ruff>=0.6`, so a newer ruff brings new rules | `ruff check src tests --no-cache` |
| Types | clean, 1.2 s | `npx tsc --noEmit -p tsconfig.json` in `web/` |
| Map classes | "classes match mapclassify" | `npm run check:classes` in `web/` |
| Goldens guard | 3 passed | `pytest tests/unit/test_guard.py -q` |
| Pakistan specifications | 24 in `tools/goldens/specs.cjs`: 18 estimates and 6 refusals (`refuse_*`), one file each under `tests/parity/pakistan/golden/specs/` beside `index.json`. The non-hexagon ones run in the fast test set (only hexagon goldens carry `slow`) | `ls tests/parity/pakistan/golden/specs` |
| Tests collected | 1,992; 1,907 without the `slow`, `stata`, `rlang` and `network` marks (85 deselected). The fast set is most of the suite, so a push job will take most of the 11 min 34 s the full suite took on the laptop (not measured on a hosted runner) | `pytest --collect-only -q -m "not slow and not stata and not rlang and not network"` |
| Lock files | No Python lockfile. Two npm lockfiles are tracked: `web/package-lock.json`, `tools/goldens/package-lock.json` | `git ls-files` |
| npm audit | 13 findings (4 moderate, 9 high), all in runtime dependencies (`--omit=dev` gives the same 13) | `npm audit --omit=dev` in `web/` |
| A lock | a trial `uv lock` on a copy of `pyproject.toml` resolved 51 packages in 0.66 s; `uv.lock` 279 KB; it chose numpy 2.5.5, scipy 1.18.1, pandas 3.1.2 | `uv lock`, then `uv export --format requirements-txt --no-hashes --extra geo --extra server --no-emit-project` (120 lines) |
| The map in the wheel | a trial wheel with `"web/dist" = "anora/web"` under `[tool.hatch.build.targets.wheel.force-include]`: 6.3 MB, 334 files, 169 of them under `anora/web/`; built in 0.98 s | `uv build --wheel` |
| Door A install | `uv tool install "anora[geo,server] @ <wheel>" --constraints constraints.txt`: 2.8 s on a warm cache, 700 MB installed. The installed server still looks for `lib/python3.13/web/dist` (`DEFAULT_WEB_DIST`, `src/anora/server/app.py:149`), which does not exist, while `anora/web/index.html` does | as stated |
| `uv tool install` and the lock | `uv tool install` does not read `uv.lock`; without a constraints file it resolves the newest numpy and scipy on the day of install. uv 0.11.32 offers `--system-certs` (`UV_SYSTEM_CERTS`) to trust the OS certificate store (read from `uv help tool install`; not tried behind a proxy) | — |
| WebKit | not installed in the sandbox (`/opt/pw-browsers` holds Chromium 1243 only); Playwright 1.63.0 here, 1.61.1 pinned in `tools/goldens/package.json` | `require('playwright').webkit.launch()` |
| Browser checks | 10 scripts, `web/scripts/verify*.cjs`; every one calls `chromium.launch` directly; none has run on WebKit. 9 of the 10 need a throwaway copy of a Pakistan (OCHA) project and import Pakistani district names from `web/scripts/fixtures/` (e.g. `pak_districts_test_values.csv`; `verify_conjecture.cjs:98` names unit `PK107`). Only `verify.cjs` runs on any project | read |
| R packages | When Anora runs R itself, it already asks R which packages are missing and refuses before running (`r_missing`, `src/anora/codegen/runlocal.py:196`, used by `run_r` at 260 and by `src/anora/export/verify.py:206`); nothing is installed. The generated script still carries `install.packages` for sandwich and lmtest (`src/anora/codegen/r.py:32`), which runs when a person runs it | read |
| Front end and the API path | absolute `/api/...` strings 127 times in 8 files, 97 of them in `web/src/api.ts` | `grep -o "['\"\`]/api/" web/src` |
| Focus rules | 4 bare `:focus` selectors, all in `web/src/app.css` (lines 571, 845–847); 17 `:focus-visible`, 2 `:focus-within` | `grep -o ":focus[a-z-]*" web/src/*.css` |
| Monaco | `ts.worker-*.js` is 6.96 MB of the 20 MB `web/dist` | `ls -l web/dist/assets` |

The vision's green floor runs browser checks under SwiftShader in CI on a synthetic project until the sample
exists, then on the sample. The seeded demo is the audit's live project; no script in the tree builds it. Today only `verify.cjs` can run on another project: the other
nine are bound to Pakistan, whose OCHA files CI would have to fetch from HDX on every run. Making them
project-neutral is task F5, the largest unplanned item this plan adds. As the vision now says, the floor's CI runs the
non-hexagon Pakistan goldens in the private repository (in the fast set); the hexagon ones, marked `slow`, run with
the full suite, on Rauf's machines before each tag and nightly from 0.5; the synthetic goldens are recorded on the
sample, which does not exist before A4, and join when A14 or 0.5 records them.

## Rules for every task

- One task, one branch, one worktree, as on 11 December (docs/PLAN_WORKBENCH_CONTRACT.md). Never push `main`; Rauf or
  the collaborator merges after CI is green.
- Never edit an existing file under `tests/parity/`, a golden, a tolerance, `src/anora/stats/run.py` or the code
  generators in `src/anora/codegen/` (every file there but `runlocal.py`), except in task K1, which is a parity change
  by Rauf's ruling and says so in its commit message. `runlocal.py` runs generated code and is touched by F10 and A13
  under Rauf's review as code owner (F3). A14 adds files under `tests/parity/synthetic/` (new) and changes none under
  `tests/parity/pakistan/`.
- No new statistic, logged or on demand (the vision's freeze). No log line changes shape; new facts are appended as
  events through `append_event` (`src/anora/analysis/log.py:234`), as `code-run`, `plan-sealed` and the round events
  are. The alpha adds two: `rerun` (F10) and "opened by" (A12), both in the vision's format-change table.
- Test first. The check named in the task passes before the task is done; a browser task names its script.
- Shared files (`src/anora/cli.py`, `src/anora/server/app.py`, `src/anora/api.py`, `web/src/App.tsx`,
  `web/src/api.ts`, `pyproject.toml`, `docs/API.md`, `docs/ROADMAP.md`): the fewest lines at the natural place,
  nothing reformatted, because three lanes touch them in the same weeks.
- Every task that changes where something lives adds its line to `docs/ROADMAP.md` ("Where things live").
- Commits in the repository's style; Python tests run as `uv run pytest tests/unit/<file> -q`, never the whole suite
  in a task (the whole suite is F6 and the nightly).

## Who does what

| Track | Who | Holds |
|---|---|---|
| R | Rauf | Decisions; both machines (the Mac, the Windows laptop: docs/SETUP.md); the Stata licence; every merge that touches the goldens guard; F6, K1, A14, G1, G4 |
| C | the collaborator | F7 (learning the code by opening every view), A7 (their Stata and R paths), G2 (the install session, alone), G4 (their study), reviews |
| B1–B4 | AI-assisted builds, one worktree each, started and reviewed by R or C | The rest, by lane (below) |

## The alpha, task by task

Each task: size; track; files; what it delivers; how it is checked; what it depends on; what can run beside it;
what Rauf must decide first.

### F. The green floor (4–29 January)

**F1. Lock the environment.** S. R with B1. Files: `pyproject.toml`, `uv.lock` (new; the first Python lockfile),
`docs/SETUP.md`. Delivers: uv installed on both machines (it replaces the plain venv of SPEC_PHASE_0_1 section 2 and
PLAN.md's `pipx install anora`); `uv.lock` committed (universal: macOS, Windows, Linux); `requires-python =
">=3.12"` kept; pandas and statsmodels stay in `[dev]` until A1. Before committing, Rauf runs `pip freeze` in the
laptop's `.venv` and compares numpy, scipy and pandas with the lock; if the goldens pass on the laptop's versions
and fail on the lock's, the lock is pinned to the laptop's, never the tolerances loosened. SETUP.md step 3 becomes
`uv sync --locked --extra geo --extra server --extra dev`. Check: `uv lock --check` in CI (F2); F6. Depends:
nothing. Beside: F2, F4, F9, F10–F13. Rauf before: none (Call: lock to what passes parity on both machines).

**F2. CI on Linux.** M. B1. Files: `.github/workflows/ci.yml` (new), `tools/ci/make_ci_project.py` (new),
`tools/browser/package.json` (new: Playwright 1.61.1, matching `tools/goldens/package.json`, and
`@axe-core/playwright`). Delivers: three jobs on every push and pull request and once a day on `main` (`cron: "17 3
* * *"`): python (lock check, ruff, fast tests with the non-hexagon Pakistan goldens, guard), web (`npm ci`,
typecheck, classes, build), browser (a Testland-sized project from `tests/synthetic_project.py`, 36 districts in 3
provinces, until A4 lands; `anora open`; `verify.cjs` under SwiftShader). Commands under "Quality gates". The job
times go into `docs/findings/green_floor_2027-01.md` (new) with the monthly minutes they imply. Check: green on a
push; a planted ruff error turns it red. Depends: F1 for the lock step (the job runs `uv sync` without `--locked`
until F1 merges). Beside: F4, F9–F13. Rauf before: Actions minutes on the private repository (price not checked).

**F3. Enforce the goldens guard.** S. R. Files: `.github/CODEOWNERS` (new), `tools/ci/parity_change.sh` (new), the
repository's branch settings. Delivers: CODEOWNERS naming Rauf for `tests/parity/`, `tests/goldens.py`,
`src/anora/stats/run.py`, `src/anora/codegen/`; a CI step that fails when a change touches any `GOLDEN.sha256` under
`tests/parity/` (`tests/parity/pakistan/GOLDEN.sha256` today, the synthetic one from A14) or
`tests/parity/TOLERANCES.json` and no commit message on the branch has a line starting `parity change:`; branch
protection on `main` requiring the three jobs and a code owner's review. Check: a throwaway branch that edits
`TOLERANCES.json` goes red and cannot merge without Rauf. Depends: F2. Beside: anything. Rauf before: protected
branches on a private repository need a paid GitHub plan (not checked); without one, the CI step still turns a parity
change red but cannot stop the merge.

**F4. One switch for the browser engine.** S. B2. Files: `web/scripts/launch.cjs` (new), the 10
`web/scripts/verify*.cjs` (each `chromium.launch(...)` line), `tools/perf/measure.cjs`. Delivers:
`VERIFY_ENGINE=chromium|webkit` (default chromium); `tools/perf/gpu_args.cjs` applied only to Chromium; the engine and
renderer printed first, as `verify.cjs` does today. Check: `verify.cjs` against a local project at
http://127.0.0.1:8750/ passes on Chromium as before; the WebKit run's result is written to
`docs/findings/webkit_2027-01.md` (new), whatever it is. Depends: nothing. Beside: F1–F3, F9–F13.

**F5. Project-neutral browser checks.** M. B2. Files: `web/scripts/fixtures/pak-ocha.json` (new),
`web/scripts/fixtures/sample.json` (new), the nine write-type scripts (`verify_conjecture.cjs`, `verify_data.cjs`,
`verify_explore.cjs`, `verify_extras.cjs`, `verify_maps.cjs`, `verify_paper_lines_crosswalk.cjs`, `verify_plan.cjs`,
`verify_review.cjs`, `verify_rounds.cjs`), the CSVs and `test_lines.geojson` in `web/scripts/fixtures/`. Delivers:
each script reads `VERIFY_FIXTURE` (a JSON naming the project's level keys, the dataset files, the misspelt and the
unknown key, the unit ids it confirms); the Pakistan fixture holds exactly what the scripts hard-code today; the
sample fixture holds the sample's names (A4). Check: on the laptop, every script passes on a Pakistan copy with the
same number of assertions as before (counted with `grep -c "ok(" ` before and after); in CI, each passes on the CI
project. Depends: F4; the sample fixture on A4a (the synthetic project until then). Beside: A-lane engine tasks.

**F6. The full suite on the lock, on both machines.** M (mostly waiting and fixing). R. Files: whatever the failures
touch; `docs/findings/green_floor_2027-01.md`. Delivers: `uv sync --locked --extra geo --extra server --extra dev`
then `uv run pytest -q` on the Mac and on the Windows laptop on a charger, with Stata and R present, times and counts
recorded (the last recorded full pass predates 2 December). Check: passes, or every failure is an issue marked
"blocks alpha" or "known limit" (then listed in `docs/ROADMAP.md`). Timebox: five working days of fixes; past that,
Rauf rules what moves. Depends: F1. Beside: everything but K1.

**F7. Open every unopened view by script.** M. C with B3. Files: `web/scripts/verify_workbench.cjs` (new),
`web/scripts/verify_explore.cjs`, `tools/ci/fake_ai.py` (new). Delivers: a check that opens the four views the
vision counts as exercised by no check script (the Code view, `web/src/Code.tsx`: open, edit, save, run Python, keep
a variable; Browse, `web/src/Browse.tsx`: sort, filter, a blinded column withheld; the formula box,
`web/src/Formula.tsx`, with the notes preview, `web/src/Notes.tsx`; and the AI panel, `web/src/Ai.tsx`, against
`fake_ai.py`, a stub on 127.0.0.1 answering in one provider's format through the `base_url` setting
(`src/anora/ai/settings.py`), so no key and no outside host); also the Settings section (`web/src/Settings.tsx`,
`?safe`) and Explore's charts of 2–3 December (rates, map classes, clusters' profile). Check: 3 of 3 on Chromium in
CI; WebKit results recorded. Depends: F4, F5. Beside: A-lane engine tasks.

**F8. The hover wait becomes an event wait.** S. B2. Files: `web/scripts/verify.cjs:1118`, `web/src/MapView.tsx`
(a hover counter on the `__anoraMapDebug` hook, if the hook has none). Delivers: the 8 s `waitForFunction` that failed
1 Pakistan run in 3 under SwiftShader waits for the map's hover event instead. Check: 3 of 3 on the Pakistan copy
under `VERIFY_SOFTWARE_GL=1` on the laptop and 3 of 3 in CI. Depends: F4. Beside: anything.

**F9. Triage npm audit.** S. B1. Files: `web/package.json`, `web/package-lock.json`,
`docs/findings/npm_audit_2027-01.md` (new), `tools/ci/audit_compare.cjs` (new). Delivers: each of the 13 findings
upgraded away or recorded as unreachable, with the import path that shows it (the audit names deck.gl's glTF and mesh
loaders). The weekly job fails when the high count rises above the recorded number (npm audit has no ignore list).
Check: the weekly job green. Depends: nothing. Beside: anything. Rauf before: none, unless the fix is a deck.gl major
upgrade, which re-runs every map check.

**F10. Runs record versions, not paths; each rerun is chained.** S. B3. Files: `src/anora/analysis/jobs.py`
(`program`, line 258; `run_local`, 264), `src/anora/codegen/runlocal.py`, `src/anora/export/package.py` (line 229),
`tests/unit/test_export.py`, `tests/unit/test_log_chain.py`. Delivers: `program` becomes `{"name": "Stata",
"version": "19.5", "edition": "MP"}` (or R's, Python's), never a path; the home folder in `log_tail` written as `~`;
each local run appends `{"event": "rerun", "of", "lang", "version", "ok", "worst"}` through `append_event`; the
package writer strips the `program` path from run files older projects already hold. Check: a test that no string in
a package's `results/runs/*.json` starts with the home folder, `sys.prefix` or the temp folder; `anora log verify`
passes after a rerun; `read_log`'s view unchanged. Depends: nothing. Beside: F11, A5–A8.

**F11. A lock file around the log.** S. B3. Files: `src/anora/analysis/log.py` (`_WRITE`, line 53, and the comment
above it), `src/anora/ai/record.py` (line 12). Delivers: every append holds `build/log.lock` (`fcntl.flock` on
macOS and Linux, `msvcrt.locking` on Windows) as well as the thread lock; `build/` is already in the project's
`.gitignore` (`GITIGNORE_TEXT`, `src/anora/project.py:61`). Check: a test starting two processes that append 200
tests each: 400 lines, unique ids, the chain verifies; run on the laptop as well as CI. Depends: nothing. Beside: F10.

**F12. Status documents.** S. R. Files: `PLAN.md` (line 7, "planning only. Nothing is built."), `README.md` (line 6,
status of 2 December), `docs/ROADMAP.md` ("Known limits"). Check: Rauf reads them. Depends: F6, F7 (the known limits
they find). Beside: anything. Refreshed on 28 December (6598717) and 29 December 2026; Rauf's reading is still
to come.

**F13. Lint clean on the lock.** S. B1. Files: `src/anora/ai/tools.py:86`, `tests/unit/test_workbench_blinding.py:93`.
Check: `uv run ruff check src tests`. Depends: F1 (the locked ruff). Beside: anything.

**F14. An accessibility baseline.** S. B2. Files: `web/scripts/verify_a11y.cjs` (new),
`web/scripts/fixtures/axe_baseline.json` (new). Delivers: axe on each rail section at 1440 x 900 and 390 x 844, light
and dark, the violations counted by impact and written to the baseline once. Check: in CI, fails when serious plus
critical exceed the baseline. Depends: F2, F4. Beside: anything.

**F15. A hosts check over every request Anora makes or permits.** S. B2. Files: `web/scripts/verify_hosts.cjs` (new),
`tools/ci/record_proxy.py` (new). Delivers: the ledger's scope as the vision sets it, checked before the ledger
exists: requests the page makes (Playwright's `request` event, so tiles the browser fetches count) and requests the
server makes (the server started with `HTTP_PROXY` and `HTTPS_PROXY` pointing at `record_proxy.py`, a stub on
127.0.0.1 that records each attempt and refuses it; `requests` reads those variables). With no AI grant, loading the
page, running a test and exporting a package reach no host but 127.0.0.1 and `tiles.openfreemap.org` (the one known
routine leak, until the bundled basemap in 0.3 removes it from the list). Check: in CI. Depends: F4. Beside: anything.

### A. The alpha (plumbing from 18 January behind CI, A4a from 12 January; screens from 1 February)

The vision's 0.1 list: door A; version, changelog, tags; `anora demo` with the finished sample; port fallback;
one-sentence network errors; Stata and R detection; log file; initials; the BH-count reason; `:focus-visible`. Its
format-change table adds the "opened by" event in P1, and its downgrade rule needs read-only open of a newer format
in every shipped build. A1–A12 and A15 build these. A13 and A14 are the revision's additions that fit the alpha:
asking before Anora's own R runs install anything, and a first try at the synthetic goldens.

Call: tasks that add no screen (A1, A2, A4–A8, A12, A13, A15) start in week 3, behind a green CI, so the floor's
month is not idle for the build lanes; the one exception is A4a, the sample's country, which starts on Tuesday 12
January because F5's sample fixture and CI's move to `anora demo` wait on it; tasks that change a screen (A9's
prompt, A10, A11) start on 1 February, after the floor gate.

**A1. Door A: the map inside the wheel.** S. B4. Files: `pyproject.toml` (the `force-include` above; pandas and
statsmodels into the runtime set, because generated Python and `/api/tools` need them), `src/anora/server/app.py`
(`DEFAULT_WEB_DIST`, line 149: the package's `anora/web/` first, the checkout's `web/dist` second; the not-built page,
line 154, reworded for an installed user), `web/vite.config.ts` and `web/src/Code.tsx` (Monaco's editor worker only;
the 6.96 MB `ts.worker` goes), `tests/unit/test_server.py`. Delivers: a wheel that serves the map. Check: a CI job
builds the wheel, installs it into a fresh venv with the constraints file, runs `anora demo` (A4) and `anora open`,
and `curl -sf http://127.0.0.1:8750/` returns the page with `<div id="root">`; the wheel's size is printed and
recorded. Depends: F1. Beside: A2, A4–A8.

**A2. Version, changelog, tags.** S. B4. Files: `pyproject.toml`, `src/anora/__init__.py`, `web/package.json` (all
0.0.1 today), `src/anora/cli.py` (`--version`), `CHANGELOG.md` (new), `tests/unit/test_version.py` (new), a
generated `src/anora/_build.py` (new; written by the release job, absent in a checkout). Delivers: SemVer, 0.x while
formats may change; `anora --version` prints the version, the commit and the first 12 hex of `uv.lock`'s SHA-256
("from a checkout" when `_build.py` is absent). Check: the test asserts the three version strings agree;
`anora --version` exits 0. Depends: F1. Beside: A1.

**A3. The install note and the release job.** S. R with B4. Files: `docs/INSTALL.md` (new, one page),
`.github/workflows/release.yml` (new). Delivers: on a `v*` tag, the job builds `web/dist`, the wheel, the constraints
file (`uv export ... --no-emit-project`), and `SHA256SUMS`, and attaches them to a draft release in the private
repository. The note: install uv (one PowerShell line on Windows, one shell line on macOS, no admin rights); then
`uv tool install --python 3.12 "anora[geo,server] @ ./anora-0.1.0-py3-none-any.whl" --constraints
anora-0.1.0-constraints.txt`; behind a proxy that inspects TLS, the same with `--system-certs` (untested; the OS
proxy and trust store for Anora's own fetches come in 0.3); then `anora demo ~/anora-sample` and `anora open --project
~/anora-sample`; what to do when Stata or R, or R's sandwich and lmtest, are not found; where the log file is (A8).
Check: G2. Depends: A1, A2, A4, A8, A13.

**A4. The sample, `anora demo FOLDER`.** M. B4. Files: `src/anora/sample/__init__.py` (new),
`src/anora/sample/country.py` (new), `src/anora/sample/study.py` (new), `src/anora/cli.py` (`demo`),
`src/anora/author.py` (an author fixed for one block of work, so every line the sample writes carries `by:
"sample"`), `tests/unit/test_sample.py` (new). Three steps, each checked before the next:
- *A4a, the country.* Call (the vision's): a made-up country of 4 provinces and 48 districts, Voronoi cells of
  seeded points clipped to a drawn coastline (shapely's `voronoi_diagram`), built through `--provider local`
  (`src/anora/frame/providers/local.py`); about 1,200 hexagons; `redistributable = true`, licence CC0; every name
  and column labelled "made up for the sample". Datasets: a district CSV with one misspelt name and one parent spelt
  differently from the frame, an .xlsx, a points file of lat/lon; the CSV's inexact keys ship undecided and the
  tests read the .xlsx, whose 48 keys match exactly (the vision's decision 21). A fixed seed. Rauf sees a screenshot
  of the map before A4b.
- *A4b, the finished study.* Through `anora.api`: a sealed plan; six tests, one hidden and one without a p; a table;
  a package whose chain verifies. The log says it is generated: its header line carries "generated by anora demo; no
  person did these steps", and every line carries `by: "sample"` and the time `anora demo` ran. A rerun in a language
  the machine lacks reads "not run here". The data are planted so that the vision's lesson holds: clinics associated
  with welfare at districts; 4 province clusters, so a clustered test takes G − 1 = 3 df and the wild cluster
  bootstrap has 16 sign patterns; a residual Moran's I near p 0.03. The sample's numbers in the vision are
  illustrative; A4b's are the ones that count.
- *A4c, the three tests a newcomer tries print p.* Welfare on clinics at districts, robust; the same with province
  fixed effects, clustered by province (48 − 2 − 3 = 43 residual df, so the headline's rule of 10 prints p, while
  every t-based p, clustered and Conley, rests on t(3); the placebo p is a simulation rank); and one Poisson count.
  Each prints a p-value.
Check: `test_sample.py` asserts the counts (4, 48, 1,000–1,400 hexagons), that two builds give identical frame and
dataset files (log hashes differ by timestamp, as they must), that the CSV's inexact keys are undecided, that every log line has `by == "sample"` and the header
carries the sentence, that the build makes no socket (network disabled in the test), the three p-values, and that
`anora verify` passes on the package with Python. Build time: target 5 s on the reference machines, measured; CI
asserts under 15 s. Depends: nothing for A4a; F2 for CI. Beside: everything. Rauf before: decision 21 before A4b; he
sees A4a's map before the study is written into it.

**A5. Port fallback; the ready line after the bind.** S. B3. Files: `src/anora/server/app.py` (`serve`, lines
978–990: the line is printed before `uvicorn.run` binds), `src/anora/cli.py` (`cmd_open`), `tests/unit/test_server.py`.
Delivers: the server binds a socket on 127.0.0.1 first (the asked port, else the next free one up to 8799), hands it
to `uvicorn.Server(...).run(sockets=[sock])`, then prints the ready line and opens the browser. Check: a test holds
8750 and `serve` prints 8751; two `anora open` at once on the laptop. Depends: nothing. Beside: A6–A8.

**A6. Network errors in one sentence.** S. B3. Files: `src/anora/fetch.py` (`FetchError`, the messages at lines
146–173), `src/anora/cli.py` (where `new` prints them), `tests/unit/test_fetch.py`. Delivers: "Anora could not reach
data.humdata.org: no network, or a proxy blocks it." on one line; the urllib3 text on a "Details:" line only with
`--verbose` (Call). The three attempts per host (`MAX_RETRIES = 2`) stay. Check: a test with a refused connection
asserts the first line. Depends: nothing. Beside: A5, A7, A8.

**A7. Stata 16–19 and R by version.** S. C with B3. Files: `src/anora/external.py` (`STATA_MAC`, `STATA_WINDOWS` at
lines 25–26, today only `StataNow19/StataMP-64.exe` on Windows; `find_stata`, 58; `find_rscript`, 88, whose `sorted`
puts R-4.10.0 before R-4.9.0), `tests/unit/test_external.py` (new). Delivers: `/Applications/Stata/` and
`/Applications/StataNow/`, MP then SE then BE; `C:\Program Files\Stata16`–`Stata19` and `StataNow*`; R folders sorted
by version; `ANORA_STATA` still the only place looked when set. Check: tests on fake folder trees; the collaborator's
real paths. Depends: the collaborator's Stata and R install paths. Beside: A5, A6, A8.

**A8. A log file.** S. B3. Files: `src/anora/applog.py` (new), `src/anora/server/app.py`, `src/anora/cli.py`,
`tests/unit/test_applog.py` (new). Delivers: `<settings folder>/logs/anora.log` (the folder of
`src/anora/ai/settings.py` `folder()`: `%APPDATA%\anora`, `~/Library/Application Support/anora`), 5 files of 1 MB,
warnings and errors and the versions at start; paths inside a project written relative to it; no data value.
Check: a test that a failing route writes its error and no value of the dataset it read. Depends: nothing.
Beside: A5–A7.

**A9. Initials in new ids.** S–M. B4. Files: `src/anora/author.py`, `src/anora/userconf.py` (new; `user.json` in the
settings folder), `src/anora/analysis/log.py` (where ids are made, line 380), `src/anora/cli.py` (`anora config
initials RN`), `src/anora/server/app.py` (`GET`/`PUT /api/user`), `web/src/Settings.tsx`, `web/src/Conjecture.tsx` (a
one-field prompt before the first test is logged, if none is set), `tests/synthetic_project.py` (`tid`),
`tests/unit/test_author.py` (new). Delivers: Call: the id prefix and `by` part: `by` stays the long slug
("rauf-nawaz"), the id takes the initials ("rn-4"); if the log holds `rn-` ids under another `by`, the prefix grows
("rna-4"); logged ids never change; the sample's lines keep `by: "sample"` (A4). Check: unit tests (no initials:
today's ids exactly; a clash; an old log); `verify_conjecture.cjs` with the prompt. Depends: A4 (the shared change to
`author.py`); F5 for the browser check. Beside: A10, A11. Rauf before: decision 4.

**A10. Counts that explain themselves.** S. B2. Files: `web/src/ResultCard.tsx` (lines 157, 364), `web/src/Log.tsx`
(line 96). Delivers: "a test without a p joins no BH family" beside "0 distinct hypotheses". Check:
`verify_conjecture.cjs` runs a province-level test on the sample (4 units, p withheld) and reads the sentence.
Depends: F5, A4. Beside: A9, A11.

**A11. Focus rings for the keyboard only.** S. B2. Files: `web/src/app.css` (the 4 bare `:focus` selectors, lines 571
and 845–847) and every rule in `web/src/*.css` that draws a ring on focus (`rail.css`, `conjecture.css`, `data.css`,
`ai.css`, `settings.css`; 17 `:focus-visible` rules exist). Delivers: a sheet title focused on open (`web/src/Rail.tsx`,
line 103) draws no ring after a click and draws one after Tab; every control's ring on `:focus-visible` only. Check:
`verify.cjs` reads the heading's computed `outline-style` after a mouse open (none) and the focused control's after
Tab (at least 2 px); F14's baseline not worse. Depends: F14. Beside: A9, A10.

**A12. The "opened by" event.** S. B1. Files: `src/anora/analysis/log.py` (`append_event`, line 234, and the append
path it shares with `run_and_log`), `src/anora/_build.py` (from A2), `tests/unit/test_log_chain.py`. Delivers: the
vision's format-change row for P1: the first line a build appends to a log whose last "opened by" event names another
version (or none) is preceded by one appended event `{"event": "opened-by", "version", "commit", "lock"}` (Call: the
event name); opening, reading or verifying a project writes nothing. Check: tests that `anora open` and a read leave
the log byte-identical; the first append by a new version writes the event then the line, the second append none;
`anora log verify` and the package's `verify_log.py` pass; `read_log`'s view unchanged. Depends: A2. Beside: A9–A11,
A13.

**A13. Anora's own R runs install nothing unasked.** S. B3. Files: `src/anora/codegen/runlocal.py` (`run_r`, line
260: the refusal's wording only), `src/anora/export/verify.py` (`run_script`, line 206: the same),
`tests/unit/test_r_packages.py` (new). Delivers: the alpha half of the vision's ledger paragraph. The generated
script's `install.packages` line stays (`src/anora/codegen/r.py:32`; generated code must equal the viewer's text,
`tests/parity/test_codegen_text.py`). Both paths where Anora runs R already refuse when sandwich or lmtest is missing;
A13 holds that with tests and makes the refusal say what to do: "R is missing sandwich, lmtest. Anora installs
nothing. To install them yourself, run in R: install.packages(c("sandwich", "lmtest"))". The button that installs
them after a yes, listed in the ledger, comes with the ledger in 0.3. Check: with a fake `Rscript` that reports both
missing and records its arguments, `run_local` and `anora verify` refuse, the generated script is never started, and
no `install.packages` call reaches R; `GET /api/tools` lists the two as missing (`src/anora/server/app.py`, lines
766–777). Depends: nothing. Beside: A5–A8, A12.

**A14. The synthetic goldens, a first try.** S (timebox 3 days). R with B4. Files: `tools/goldens/make_goldens.cjs`
(reads `PAGE`, `OUT` and `SPECS` from the environment, defaults unchanged), `tools/goldens/specs_sample.cjs` (new),
`tests/parity/synthetic/` (new), `docs/findings/synthetic_goldens_2027-02.md` (new). Delivers: an answer to whether
the vision's route works. The goldens are recorded from the Shrines viewer page
(`tests/parity/pakistan/source/viewer_index.html`), which embeds Pakistan's data and is built around four levels
(province, district, tehsil, hex) and constants such as `LAHORE` and `FE_AT`; the sample has three levels. A14 tries
a private copy of the page with the sample's tables embedded in the encoding
`tests/parity/pakistan/source/check_conjecture_reference.py` reads. If `runSpec` runs on it, the sample's
specifications (the 24 without the tehsil ones) are recorded under `tests/parity/synthetic/golden/` (new) with their own
`GOLDEN.sha256`, guarded by F3, run in the push job, with Stata and R reruns on the laptop. If not, the finding says
why and Rauf rules on the route before 0.5 (decision 9). Check (**Rauf, 27 Dec 2026: compare the text**): `make_goldens.cjs` with its defaults and `OUT` set
to a temporary folder reproduces every file listed in `tests/parity/pakistan/GOLDEN.sha256` as decompressed JSON within
the existing tolerances, leaving out `specs/index.json`'s `seconds` column and the K1-spliced `frag.top` and `frag.lev`
leaves (byte for byte cannot pass: the timing column, the spliced rows and gzip's recorded operating system); nothing under
`tests/parity/pakistan/` changes. Depends: A4b. Beside: anything. Rauf before: none.

**A15. Read-only open of a newer format.** S. B3. Files: `src/anora/project.py` (`load`, line 344; line 361 raises
`ProjectError` on any `format_version` but 1), `src/anora/server/app.py` (`WriteGuard`, line 408), `src/anora/cli.py`,
`tests/unit/test_project.py`. Delivers: the vision's downgrade rule in every shipped build: a project whose
`format_version` is above the build's opens read-only, every write route and CLI write refusing with one sentence
naming the version needed; a value that is not a whole number above 0 is still refused. Check: a test project with
`format_version = 2` opens, `GET /api/project` answers, a write is refused with the sentence, and every file is
byte-identical afterwards. Depends: nothing. Beside: A5–A8, A12.

### K. Tasks that exist only if Rauf rules

**K1. Fragility at leverage 1** (decision 17). S plus a parity change. R. Files: `src/anora/stats/robust.py`
(`fragility`), the four goldens the vision names (`ols_district_fe_province`, `ols_tehsil_fe_province_cl_district`,
`ols_tehsil_fe_district`, `poisson_district_fe_province`, each a `.json.gz` under
`tests/parity/pakistan/golden/specs/`), `GOLDEN.sha256` regenerated with `python tests/unit/test_guard.py --write`,
`tests/unit/test_fragility_generic.py`, and a `PARITY.md` entry naming the ruling (with G1's receipt). Commit line
`parity change: fragility skips units at leverage 1 (decision 17)`. Check: the guard red before `--write`, green
after; Stata and R parity re-run on the laptop. Before 0.1, while few logs exist; the vision's one golden change
before 1.0. If not ruled: unchanged, listed in ROADMAP.

**K2. GADM unit names in exports** (decision 16). M. B3. Files: `src/anora/export/package.py`, `src/anora/paper/`
(`tables.py`, `numbers.py`, `methods.py`), `src/anora/frame/model.py` (`redistributable`, line 60),
`tests/unit/test_export.py`, `tests/unit/test_paper.py`. Delivers (Call): where boundaries may not travel, exports
carry unit ids and the README says how to restore names after fetching GADM. If not ruled: alpha packages stay
between the two people, and the install note says so.

Merging two logs (decision 6) is not an alpha task. The vision builds the merge driver in 0.4, so the alpha gate is
one branch only; the work is listed under 0.4.

### G. The gate

**G1. Parity receipt for 0.1.** S. R. Files: `tools/release/parity_receipt.py` (new), `PARITY.md` (committed; the
receipt adds a row). Delivers: on the laptop, `uv run pytest -q tests/parity tests/unit` on the lock, slow
tests included, with Stata and R present, then a receipt: the SHA-256 of `GOLDEN.sha256` and `TOLERANCES.json`, each
parity file's result, numpy and scipy versions and their BLAS (`numpy.show_config()`), the Stata and R versions, and
for each row whether a stranger can reproduce it (synthetic goldens yes, if A14 recorded them; `tests/unit`
fixtures where licences allow, unmeasured; Pakistan goldens no). The "largest difference this build produced" column
waits for 1.0 (it needs a recording hook in `tests/goldens.py`, which must leave the guarded tolerance literals
untouched). Check: the receipt and its PARITY.md row exist for `v0.1.0`.
29 December 2026: the column no longer waits for 1.0; `tools/release/largest_diff.py` records it without touching
`tests/goldens.py`, and release.yml attaches the receipt on every v* tag (8144fcb). The `v0.1.0` receipt and row are
still to be made.

**G2. The install session.** S. C alone, R absent. Files: `docs/findings/alpha_install_2027-02.md` (new). The
collaborator installs from `docs/INSTALL.md` on their own machine, opens the sample, reads its result card, runs a
test, exports a package; each step timed; every point where they stopped is written down. Check: under 10 minutes
from the note to the sample's result card, nobody helping.

**G3. Budgets recorded.** S. R. Files: `tools/perf/ready.py` (new: starts `anora open`, polls `/api/project`, prints
seconds), `docs/findings/green_floor_2027-01.md`. The numbers under "Performance budgets" on both machines.

**G4. Each carries a study to a package, on one branch.** S. R and C. Rauf takes one of his studies, the collaborator
one of theirs or the sample, each on one branch of its own project, from data in to an exported package that `anora
verify` passes with every language installed; no merge (the merge driver arrives in 0.4). Also: no open bug that loses
or rewrites project data.

### Lanes: what runs beside what

```
Lane CI     (B1, then B2)  F2 ─ F9 ─ F13 .............. A12
Lane checks (B2)           F4 ─ F8 ─ F5 ─ F14 ─ F15 ... A10 ─ A11
Lane engine (B3)           F10 ─ F11 ─ A5 ─ A6 ─ A7 ─ A8 ─ A13 ─ A15 ─ K2?
Lane sample (B4)           ...... A4a ─ A4b ─ A4c ─ A1 ─ A2 ─ A9 ─ A3
R                          F1 ─ F3 ─ F6 ─ F12 ─ decisions ─ K1? ─ A14 (with B4) ─ G1 ─ G3 ─ G4
C                          dev checkout ─ F7 ─ A7 paths ─ reviews ─ G2 (alone) ─ G4
```

The lanes share files only at `src/anora/cli.py`, `src/anora/server/app.py`, `src/anora/analysis/log.py`,
`src/anora/author.py`, `web/src/App.tsx` and `pyproject.toml`; merge order within a week is engine, sample, CI,
checks. Judgement: the alpha is about 12 person-weeks of work; two people part time with AI-assisted builds fill the
eight weeks with little slack. **Cut line, checked on Friday 12 February**: if behind, cut in this order: K2 (the
fallback holds), A14 (to 0.5, where decision 9 needs it), A9's browser prompt (the CLI command stays). Never cut:
F1–F15, A1–A8, A10–A13, A15, G1–G4.

## The first two weeks, 4–15 January 2027

| Day | R | C | Builds |
|---|---|---|---|
| Mon 4 | Sends the decision sheet (decisions 4, 16, 17, 18, 21 and 1; Actions spend; paid plan); F1: `uv lock`, `pip freeze` on the laptop, compare | Developer checkout from docs/SETUP.md, timed (the baseline for G2) | B1: F2 python and web jobs on a branch. B2: F4 |
| Tue 5 | F6 on the Windows laptop on a charger, with Stata and R; counts and time recorded | Reads docs/VISION.md, the vision, the spec and this plan; picks up F7 | B1: F2 runs; job times recorded. B3: F10, test first |
| Wed 6 | F6 on the Mac; failures sorted into "blocks alpha" and "known limit" | F7: Code view and Browse | B2: F8. B3: F11 |
| Thu 7 | Merges F1 | F7: formula box, notes, Settings | B1: F2 browser job with `verify.cjs` on the synthetic project under SwiftShader. B2: WebKit run of `verify.cjs`, results to `docs/findings/webkit_2027-01.md` |
| Fri 8 | Reviews and merges F2, F4, F10; then F3 on F2's jobs; sends the collaborator's GitHub login, OS, proxy, admin rights and Stata/R paths into A7 | F7: `tools/ci/fake_ai.py` and the AI panel | B1: F9. B3: F11 test on two processes |
| *Week 1 check* | CI runs on every push; `uv.lock` on `main`; the suite's result on both machines written down | | |
| Mon 11 | F6 fixes (timebox day 1 of 5) | F7 run locally on the synthetic project | B2: F5, the fixture format and `verify_data.cjs`, `verify_explore.cjs` |
| Tue 12 | F6 fixes | Reviews F11 | B1: F13 (after F1). B2: F5, `verify_conjecture.cjs`, `verify_extras.cjs`. B4: A4a starts (engine only) |
| Wed 13 | F6 fixes; first rulings back | WebKit failures triaged with B2 | B2: F5, `verify_maps.cjs`, `verify_plan.cjs`. B4: A4a |
| Thu 14 | F6 fixes; F12 drafts | Reviews F5 so far | B2: F5, `verify_review.cjs`, `verify_rounds.cjs`, `verify_paper_lines_crosswalk.cjs`. B4: A4a screenshot to Rauf |
| Fri 15 | Rulings due on 4 and 21; merges F5's first scripts (`verify_data.cjs`, `verify_explore.cjs`), F8, F9, F11, F13 | | B2: F14, F15 |
| *Week 2 check* | CI green on python, web and the browser job (`verify.cjs` and `verify_explore.cjs` on Chromium and WebKit; `verify_workbench.cjs` joins in week 3, after F5); the suite passes on both machines or every failure has an issue | | |

## Weeks 3 to 8

| Week | What | Check at its end |
|---|---|---|
| 3 (18–22 Jan) | F5 finished and merged on the synthetic project (its sample fixture in week 4); F7 on CI, 3 runs (after F5's merge); WebKit fixes; A4b; A5, A6; A1, A2 begin. CI must be green from Friday 22 January for the 7-day count | All 10 scripts green on Chromium in CI; WebKit failures each fixed or an issue with a date |
| 4 (25–29 Jan) | A4c; F5's sample fixture; CI moves from the synthetic project to `anora demo`; A7, A8, A13, A15; F12. Rulings due on 16 and 17. **Floor gate, Fri 29 Jan** | The floor gate (below) |
| 5 (1–5 Feb) | A1, A2 finished; A12 after A2; A9, A10, A11 start; K1 if ruled; A14 begins after A4b | The wheel serves the map in CI |
| 6 (8–12 Feb) | A14's finding; A3 drafted; K2 if ruled. **Cut line, Fri 12 Feb** | Every A task merged or cut by the rule |
| 7 (15–19 Feb) | Fixes only from Monday 15 February; G1, G3; `v0.1.0-rc1` tagged on Wednesday 17 February | rc1 installs in CI from the release job's assets |
| 8 (22–26 Feb) | G2 (the collaborator alone), G4; fixes; rulings due on 1 and 18; **`v0.1.0` tagged Friday 26 February** if the gate holds | The alpha gate (below) |

## Quality gates

### Every push and pull request (Linux, hosted runner, private repository)

```
# python job
uv sync --locked --extra geo --extra server --extra dev
uv run ruff check src tests
uv run pytest -q -m "not slow and not stata and not rlang and not network"   # includes the non-hexagon Pakistan goldens
uv run pytest -q tests/unit/test_guard.py
bash tools/ci/parity_change.sh origin/main        # F3: a GOLDEN.sha256 or TOLERANCES.json change needs "parity change:"

# web job
npm ci --prefix web
npm run --prefix web typecheck
npm run --prefix web check:classes
npm run --prefix web build

# browser job (needs the web job's dist)
npm ci --prefix tools/browser
npx --prefix tools/browser playwright install --with-deps chromium webkit
uv run anora demo /tmp/ci/sample                  # until A4: uv run python tools/ci/make_ci_project.py /tmp/ci/sample
uv run python tools/ci/record_proxy.py 8790 /tmp/ci/hosts.txt &
HTTP_PROXY=http://127.0.0.1:8790 HTTPS_PROXY=http://127.0.0.1:8790 \
  uv run anora open --project /tmp/ci/sample --port 8750 --no-browser &
until curl -sf --noproxy 127.0.0.1 http://127.0.0.1:8750/api/project >/dev/null; do sleep 0.5; done
export NODE_PATH=tools/browser/node_modules VERIFY_SOFTWARE_GL=1 VERIFY_FIXTURE=web/scripts/fixtures/sample.json
for e in chromium webkit; do
  VERIFY_ENGINE=$e node web/scripts/verify.cjs http://127.0.0.1:8750/ shots/$e ci-$e
  VERIFY_ENGINE=$e node web/scripts/verify_explore.cjs http://127.0.0.1:8750/ shots/$e
  VERIFY_ENGINE=$e node web/scripts/verify_workbench.cjs http://127.0.0.1:8750/ shots/$e
done
node web/scripts/verify_a11y.cjs http://127.0.0.1:8750/ shots/a11y   # fails above axe_baseline.json
node web/scripts/verify_hosts.cjs http://127.0.0.1:8750/ shots/hosts /tmp/ci/hosts.txt
                                                  # fails on any host but 127.0.0.1, tiles.openfreemap.org
```

The write-type scripts each get a fresh copy (`cp -r /tmp/ci/sample /tmp/ci/<script>`) and their own port, as their
headers require; `verify_plan.cjs` needs a copy never sealed before. The floor gate asks 3 of 3 on both engines, as
the vision does; if WebKit failures remain on 29 January, the gate is not met and the alpha date moves, unless Rauf
amends the gate (the plan-local row under "What Rauf must decide").

### Daily on `main` (Linux) and before each tag

- Every `verify*.cjs` three times on each engine (`for i in 1 2 3`), on fresh copies: "3 of 3".
- The release wheel installed into a fresh venv with the constraints file; `anora demo`; `anora open`; the page served
  (A1's check).
- From 0.5, nightly on macOS arm64 and Windows x64 as well: the whole suite with R and the web build with its checks
  (`.github/workflows/nightly.yml`, job `full`; no Stata on hosted runners).
- Weekly: `npm audit --prefix web --omit=dev --json | node tools/ci/audit_compare.cjs
  docs/findings/npm_audit_2027-01.md`; `uvx pip-audit -r constraints.txt`.

### On Rauf's machines, before each tag

- The full suite: `uv run pytest -q` on the Mac and on the Windows laptop, with Stata and R; counts and time into
  `docs/findings/`.
- The Pakistan browser runs on the real GPU: `VERIFY_FIXTURE=web/scripts/fixtures/pak-ocha.json` for each script on a
  throwaway copy of the laptop's `projects/pak-ocha` (a local, untracked project).
- G1's parity receipt.

### The goldens guard

`tests/unit/test_guard.py` on every push; CODEOWNERS and branch protection (F3) so only Rauf merges a change to
`tests/parity/`, `tests/goldens.py`, `src/anora/stats/run.py` or `src/anora/codegen/`; `tools/ci/parity_change.sh`
red without a `parity change:` line. Regenerating is `python tests/unit/test_guard.py --write`, by Rauf only, named
in the commit. A lock update that moves a golden is a parity change and is reviewed as one. Before 1.0 one golden
change is planned, K1, if Rauf rules. From 0.5 the Pakistan goldens run on a private mirror's CI and on Rauf's
machine, and the public repository's CI runs the synthetic goldens (decision 9).

### Performance budgets (recorded at the alpha; they fail the nightly from P5, October 2027, on a self-hosted GPU machine)

| Budget | Machine, project | Measured today | Budget | Command |
|---|---|---|---|---|
| Server ready (`anora open` to first answer) | Linux, warm disk, Testland | 1.47 s | 3 s | `uv run python tools/perf/ready.py <project>` (G3) |
| First idle map | Rauf's Windows laptop, D3D11 GPU, India | 1.59 s | 2 s | `GPU=1 node tools/perf/measure.cjs http://127.0.0.1:8750/ 1440 900 light` |
| Click to selection | same, India | 64 ms | 100 ms | the same |
| Pan p90, res 5 | same, India | 17 ms | 20 ms | the same |
| First idle map; click, software WebGL | same laptop, SwiftShader, India: 3,951 ms; 762 ms; the sample not measured | — | Call: 5 s; 1 s on the sample, with the fallback (0.3) | `VERIFY_SOFTWARE_GL=1` with the same script |
| Sample built offline | reference machines, the sample | not measured | 5 s (CI: 15 s) | `time anora demo /tmp/s`; `Measure-Command { anora demo $env:TEMP\s }` |
| Fresh machine to first map | clean VMs, the sample | not measured | 10 min | from 0.5, the clean-VM script |
| Wheel | Linux, trial | 6.3 MB, `ts.worker` included | 10 MB (Call) | `uv build --wheel; ls -l dist` |
| Installed (door A) | Linux | 700 MB | recorded only | `du -sh` of the uv tool folder |
| Installer (door B) | Linux site-packages gzipped: 228 MB | not measured | 300 MB | from the 0.3 spike |
| Note to the sample's result card | the collaborator's machine | not measured | 10 min | G2 |

Server ready, G3 (28 December 2026): `tools/perf/ready.py`, 10 runs each, in the Linux sandbox (a sandbox number, not
one of Rauf's machines; 4 CPUs, other work running): Testland median 1.80 s, maximum 1.99 s; the sample median 1.75 s,
maximum 1.95 s (docs/findings/green_floor_2027-01.md). Rauf's Mac and Windows laptop: not measured.

Hosted runners are too noisy for timing budgets; only the sample's CI bound fails a push.
`tools/perf/budgets.py --ci --demo` in `ci.yml`'s browser job is that bound (sandbox numbers: docs/findings/green_floor_2027-01.md).

### Accessibility

F14's axe baseline on every push (serious plus critical may not rise); A11's keyboard check in `verify.cjs`; the
existing focus and 44 px target checks in `verify.cjs` stay. 0.4's design gate: no serious or critical finding, light
and dark, phone and desktop; a manual VoiceOver and NVDA pass on the plate and the matching review; Browse one key
away; Windows High Contrast (`forced-colors`) on the clean VM; motion instant under `prefers-reduced-motion`; the token
pairs' contrast measured (`--div-3` at 1.15:1, decided: ROADMAP open decision 1). WCAG 2.1 AA on the app's controls
by 1.0, with the screen-reader and High Contrast passes repeated in P5.

## Alpha exit gate

The floor gate, Friday 29 January 2027 (the vision's):
1. CI (python, web, browser) green on every push and every daily run on `main` from 22 to 29 January.
2. Every browser check script (the 10 of today and F7's `verify_workbench.cjs`) 3 of 3 on Chromium and on WebKit in
   CI.
3. The full suite passes on the lock on the Mac and the Windows laptop, or each failure is ruled a known limit.
4. The lock file (F1) and the path fix (F10) merged, and the log's lock file (F11).

The alpha gate, Friday 26 February 2027 (the vision's, by 28 February):
1. The collaborator installs from `docs/INSTALL.md` alone and reads the sample's result within 10 minutes (G2, times
   in `docs/findings/alpha_install_2027-02.md`): today's result card, since the plate is 0.3 work.
2. A parity receipt for `v0.1.0` (G1).
3. Rauf and the collaborator each carry a study to a package on one branch only (G4); the merge driver arrives in 0.4.
4. No open bug that loses or rewrites project data.
5. The floor gate still holds on the tag.

On 4, 29 December 2026: the data-loss fixes are merged with their tests (3b09324, 2d7a6d3, 3ee3c36, 0ea8e7d, e928ba7,
9de353b, 179a756, eb86a42); `docs/ROADMAP.md`'s known limits list what they leave, so 4 stays open.

## Risk register

| # | Risk | Early sign | Likelihood | Effect | Handling | Owner |
|---|---|---|---|---|---|---|
| 1 | The full suite fails widely on the lock (two rounds of work unverified, 52 commits on 11 December) | F6 on 5–6 Jan | likely | January goes to fixes | Five-day timebox; failures sorted; Rauf rules the rest; features wait, the floor does not | R |
| 2 | The lock's newer numpy or scipy moves a golden at 1e-9 | F6, parity tests | possible | Parity break | Pin to the laptop's versions; never loosen; a lock update is a parity change | R |
| 3 | Making nine browser checks project-neutral takes longer than M | F5 at the end of week 2 | possible | The floor gate cannot count every script in CI | Proposed amendment, for Rauf to rule (plan-local row under "What Rauf must decide"): the scripts not yet neutral run 3 of 3 on the laptop's Pakistan copy on both engines, written down, until F5 is done. Without his ruling the gate is not met and the date moves | B2, R |
| 4 | WebKit fails in ways that need real fixes (WebGL2 under deck.gl 9, Monaco workers, downloads) | F4's first run | likely | The floor gate (both engines) is not met on 29 Jan | Each failure fixed or an issue; the gate holds and the date moves, unless Rauf amends it; decision 8 (Tauri) waits for the count | R, B2 |
| 5 | Hosted CI minutes on a private repository cost more than expected; the push job takes about 10 min | F2's job times | possible | Slower merges, a bill | Record minutes in week 1; `pytest-xdist` measured (whether the tests are parallel-safe is not known); macOS and Windows only nightly from 0.5 | R |
| 6 | Branch protection needs a paid plan on a private repository | F3 | likely | The guard is a red mark, not a stop | Rauf decides the spend; until then, the commit-line check and his review | R |
| 7 | `uv tool install` ignores `uv.lock`, so an installed alpha floats away from parity | A1's CI check | certain without handling | Wrong numbers at 1e-9 | Ship the constraints file with every wheel; the install note uses it; G1 records the versions installed | B4 |
| 8 | The lock file on the log (F11) is left behind after a crash, or misbehaves on a synced folder | F11's tests on Windows | possible | A project refuses writes | OS advisory locks released with the process, never a file-exists lock; the folder in `build/`; OneDrive already warned against in SETUP.md | B3 |
| 9 | Initials (A9) break the tests that build ids from `author()` | A9's first run of the touched tests | likely | Test churn | Default unchanged when no initials are set; `tid` in `tests/synthetic_project.py` follows the prefix | B4 |
| 10 | The sample's planted patterns do not give the three p-values, or the build exceeds 5 s | A4c | possible | The demo still says "No p-value" | A4c's test is written first; the generator changes, never the rule of 10 residual df | B4 |
| 11 | Rulings arrive late (4, 16, 17, 21; then 1 and 18 before 0.2) | no answer by 15 Jan | possible | K tasks and A9 slip; 0.2's outside-user work and parent mapping wait | Each task has its fallback (table below); the alpha ships without the unruled parts; without decision 1, 0.2–0.5 serve the two and the beta moves a year | R |
| 12 | The collaborator's machine differs from both of Rauf's (OS, a TLS-inspecting proxy, no admin rights) | 8 Jan answer | unknown | G2 fails for a reason CI never sees | A7 uses their paths; the note gives `--system-certs`; Rauf dry-runs the note on a fresh user account on each of his machines before G2, so C's session stays a first try. Call: if the collaborator is behind such a proxy, 0.3's OS-proxy and trust-store item (S) moves into the alpha | C |
| 13 | A deck.gl upgrade for npm audit regresses the map | F9 | possible | Map checks red | Record unreachable findings instead of upgrading; any upgrade re-runs every map check | B1 |
| 14 | One reviewer for four lanes | PRs open more than 3 days | likely | Lanes stall | C reviews engine and checks lanes; R reviews CI, sample and anything touching the guard | R, C |
| 15 | The alpha needs about 12 person-weeks in 8 weeks | cut-line check, 12 Feb | likely | A tasks left over | The cut order above; the date moves for a gate, never for a feature | R |
| 16 | The viewer page that records goldens takes only Pakistan's shape (four levels, `LAHORE`, `FE_AT`), so the synthetic goldens cannot be recorded the same way | A14's finding, 12 Feb | possible | The public repository at 0.5 has no goldens a stranger can run | Rauf rules on the route before 0.5 (decision 9); until then PARITY.md marks the Pakistan rows "not reproducible by a stranger"; never a golden recorded from Anora's own output | R |
| 17 | Door B's per-user NSIS installer, the sidecar `python.exe` under Defender and SmartScreen, notarisation or Tauri's webview data paths behave differently from what is known (none was tested here) | the 0.3 spike | possible | The beta tag slips past 30 Sep 2027 | The spike runs in 0.3 on a non-admin account on the Windows laptop; the vision's slip rule: if 0.5 is not tagged by 31 Oct 2027, the course runs on door A and the dates move | R, B4 |
| 18 | The Tauri, WebKit and signing unknowns (L each, up to about 6 months together, the vision's estimate) sit on the beta's critical path | 0.3 and 0.4 progress | likely | 1.0 lands July 2028, not April | The 0.5 tag moves first; what is not done at rc1 moves to 1.1 | R |
| 19 | The leverage-1 ruling (K1) moves four goldens after logs exist that cite fragility | ruling after 29 Jan | possible | Old logs show the old figure | Rule before 0.1; if later, the four goldens are re-recorded once with a PARITY.md entry, and the change is listed in the CHANGELOG | R |

## What Rauf must decide, and when

Numbered as in the vision's "Decisions for Rauf"; rows marked — are this plan's own.

| # | Decision | Before | Due | Call | If not ruled |
|---|---|---|---|---|---|
| — | Actions minutes on the private repository (**Rauf, 26 Dec 2026: yes, run CI**) | F2 | Mon 4 Jan 2027 | Yes; record the use in week 1 | CI on a public mirror is not possible (the Pakistan fixtures) |
| — | A paid plan for protected branches | F3 | Fri 8 Jan | Yes | The guard turns red but cannot stop a merge |
| — | The collaborator's GitHub login, OS, proxy, admin rights, Stata and R paths | A7, F3, G2 | Fri 8 Jan | — | A7 ships on Rauf's paths only |
| 4 | Initials in new ids (**Rauf, 26 Dec 2026: initials, asked once**) | A9 | Fri 15 Jan | Yes, asked once, before the first test is logged; logged ids never change | Ids stay the git slug; the sample's lines use "sample" |
| 21 | What the sample may hold that no person saw (**Rauf, 26 Dec 2026: generated, marked `by: "sample"`, verdicts undecided**) | A4b | Fri 15 Jan | Match verdicts undecided; plan, tests and table generated, `by: "sample"`, ids "sample-N" | A4b writes no tests; the alpha gate reads a test the collaborator runs on the sample |
| 16 | GADM unit names in exports (**Rauf, 26 Dec 2026: ids where boundaries cannot travel; names stay on screen; OCHA projects unchanged**) | K2; any alpha package leaving the two | Fri 29 Jan | Decide before 0.1; unit ids where boundaries may not travel | Alpha packages stay between Rauf and the collaborator |
| 17 | Fragility at leverage 1 (and, by 1.0, the cell cap and the five ROADMAP items of 3 December) (**Rauf, 26 Dec 2026: leverage 1 fixed before 0.1**) | K1 | Fri 29 Jan (leverage 1); rc1, Tue 15 Feb 2028 (the rest) | Leverage 1 before 0.1, as the one golden change before 1.0 | Unchanged, listed in ROADMAP |
| — | Amending the floor gate if WebKit failures remain | the floor gate | Fri 29 Jan | No: the gate holds (both engines) and the date moves | The gate holds |
| — | Amending the floor gate to count laptop runs of the scripts F5 has not made neutral (risk 3) | the floor gate | Fri 29 Jan | Yes: 3 of 3 on both engines on the laptop's Pakistan copy, written down, until F5 is done | The gate is not met and the date moves |
| 1 | The audience for 2027 (**Rauf, 26 Dec 2026: widen in stages; the launcher, start screen and New study start in 0.2**) | any 0.2 task for people beyond the two (launcher, start screen, New study, Sheet, voice, door B, lab, course) | Fri 26 Feb | One collaborator through the alpha, a lab and a course in the beta, strangers at 1.0 | 0.2–0.5 serve the two; P4–P6 move a year |
| 18 | Parent mapping against PLAN_PHASE_2_3 decision 8 (**Rauf, 26 Dec 2026: one keystroke per parent value**) | 0.2's data-in work | Fri 26 Feb | One keystroke per parent value, every row it turns exact listed before Enter; fuzzy names still one each | PLAN_PHASE_2_3 decision 8 applies as written: each mapped row its own Enter |
| 2 | The p rule for on-demand checks at few df (**Rauf, 26 Dec 2026: withhold below 10 df, "show anyway"**) | the registry and plate | Mon 1 Mar | Withhold below 10 residual degrees of freedom of the fit the check rests on (n − k, or G − 1 when clustered), with "show anyway"; the headline rule stays | The plate prints checks' p as today |
| 3 | Next-check thresholds (**Rauf, 26 Dec 2026: as called**) | the plate | Mon 1 Mar | Fewer than 30 clusters; variance above twice the mean; no logged re-run | The plate ships without Next checks |
| 5 | Removing data (**Rauf, 26 Dec 2026: discard or retire**) | discard and retire | Mon 1 Mar | Discard an unused import, with Undo; retire, never delete, a dataset a test used | The import stays; the rail's dot stays |
| 11 | Basemap default (**Rauf, 26 Dec 2026: bundled offline basemap**) | the 0.3 basemap and ledger | Mon 1 Mar | Bundled Natural Earth; OpenFreeMap opt-in, in the ledger and the CSP | OpenFreeMap stays, disclosed in the ledger |
| 20 | The order of "Read with care" (**Rauf, 26 Dec 2026: severity order**) | the plate | Mon 1 Mar | Few df or few clusters; one unit decides the sign; residual spatial autocorrelation; units dropped; modelled data; then today's order; three show, "and N more"; "Exploratory" always shows | Today's order, three shown, "and N more" |
| 6 | Merging logs (**Rauf, 26 Dec 2026: as called**) | 0.4's merge | Tue 1 Jun 2027 | A merge line with two parents; the driver refuses rewritten prefixes and double seals | One branch per project through 0.4; the 0.4 gate is not met |
| 12 | Identity and layout (**Rauf, 26 Dec 2026: Sheet with flat edges; all four layout changes**): Sheet, the seven-cell mark, Source Serif 4; four changes to SPEC_NAVIGATION as approved: the one-line header (title and facts to the rail's head, theme to Settings), the column snap (Code keeps 60% and its whole-width button), the phone as a reader, and the launcher's `/p/<id>/` base path (if 1) | 0.4's design work; the 0.2 launcher | Tue 1 Jun (the base path: before the 0.2 launcher) | Sheet and the mark, chosen from three screenshots of one result; Source Serif 4; the one-line header, the snap and the reader phone; the base path if 1 | Modern tokens and today's marks stay; the rail, header and addresses as SPEC_NAVIGATION approved them |
| 19 | How data travels to a co-author (**Rauf, 26 Dec 2026: as called**) | 0.4's bundle | Tue 1 Jun | A hand-carried bundle checked against sources.tsv SHA-256s | Each co-author fetches or receives data by their own means; no check |
| 8 | Tauri with python-build-standalone, a per-user Windows installer, paying for signing (**Rauf, 27 Dec 2026: build it, released on GitHub; unsigned until signing is decided**) | door B past the 0.3 spike; the notarisation dry run | Thu 1 Jul | Yes to all three before the beta | Door A carries the beta, with an install session |
| 9 | Licence, public repository and goldens (**Rauf, 27 Dec 2026: private now; open source on GitHub later, and perhaps a paid edition after that; the licence is chosen when it opens, so until then the copyright stays whole: no outside contribution without a signed agreement, and no dependency whose licence would forbid either route**) | the 0.5 licence task | Wed 1 Sep | Apache-2.0 from a clean-tree public repository; Pakistan goldens on a private mirror and Rauf's machine; public CI on synthetic goldens | No one outside the lab may receive the app, so the course cannot run and the beta gate is not met |
| 7 | Whether opening a check is recorded (**Rauf, 27 Dec 2026: as called**) | P5, during the beta | Fri 1 Oct | Yes, in P5, during the beta | No `check-viewed` event |
| 10 | First catalog sources, and geoBoundaries as a third boundary provider (changes PLAN.md decision 8) | P5's sources; 1.1's New study | Fri 1 Oct | WorldPop and a second keyless source from VISION.md phase 12's list, named once its host, licence and need for a key are checked; ACLED and EOG, VIIRS annual with it, wait on keys; geoBoundaries only as a provider a project is built on, never a catalog layer | No catalog in 1.0; no geoBoundaries |
| 15 | Update checks (**Rauf, 27 Dec 2026: as called**) | the updater | Mon 31 Jan 2028 | Never unasked; asked once, off by default | Manual "Check for updates" only |
| 13, 14 | Panels and the logged spec; a third-party anchor host | nothing before 1.0 | — | Cross-sectional 1.0; no anchor host before 1.0 | — |

Rulings of 26 December 2026 that fall outside the numbered decisions (Rauf, in the chat): the one golden change
before 1.0 also fixes `frag.lev`'s tie at leverage 1 (K1b); PARITY.md is a committed file, the running record of
every parity change, to which each release receipt adds a row; the release job also runs on v* tags and makes a
draft; CI gains a nightly run on main. Later the same day: the 0.4 settings row is built as written, all three parts (settings in a file,
a per-launch token, the AI key in the OS keychain), replacing SPEC_SETTINGS Call 1 and SPEC_WORKBENCH Call 10; the
course tab and the forking-paths lab are the next lane (decision 1 as ruled); `CITATION.cff` stays with Rauf as
its one author and no licence line until decision 9. On 27 December: reruns compare with the log by the relative test or an absolute
floor of 1e-12, whichever passes (a constant near zero, 3.5e-16 against -2.9e-16, refused a correct hand-in; parity
tolerances unchanged); the forking-paths lab gains about 20 made-up candidate regressors drawn independently of its
null outcome, so chance hits come at their expected rate, with no seed picked to force one; old `anora open` addresses
carry their view to the project picked on the start screen (SPEC_LAUNCHER). Also on 27 December: the launch token reaches the page
through a one-time link the browser swaps for a cookie only it holds, so another user of the same computer cannot
write to an open project; the map's drawn column is kept per project in `build/`, not in the browser. Later on 27 December: the synthetic goldens are merged, provisional until re-recorded on the Mac
(PARITY.md); A14's check compares the text; the desktop app opens `mailto:` links in the mail program as well as
web links in the browser; its installers are built on v* tags as well as by hand; the AppImage ships beside the
`.deb` although over the 300 MB budget (about 334 MB), named as the larger download wherever the installers are
listed. A14's check keeps the input tables (`tables/*.json.gz`) exact and is run on the Mac with Playwright
1.61.1 (a re-recording here moved three `pf_per_1000km2` values by 2.7e-14 relative); the Conley comment in the generated
code stays the viewer's, and a note beside the code (the Code tab, the package README) says where `cent_lat` and
`cent_lon` are. 28 December: WebKit runs in the nightly browser job only (`VERIFY_ENGINES: chromium webkit` in
`nightly.yml`); every pull request's browser job stays on Chromium until the nightly WebKit run is green, then WebKit
joins it. The checks that cannot run on WebKit as written (a clipboard-write permission WebKit lacks, the phone run's
Chromium-only touch drag) are made to work there first.

## 0.2 to 0.5, in outline (March – September 2027)

Each release keeps the alpha's gates and adds its own checks. The order follows the vision's build order P2–P4.
Items marked "(if 1)" wait on decision 1.

### 0.2–0.3 (March – May 2027; P2). Gate: every view checked on both engines

29 December 2026: `web/scripts/views.json` maps every view to the check that opens it, held to the tree by
`tests/unit/test_view_inventory.py` (ddf319c); those checks pass on Chromium in CI and have not run on WebKit, so the
gate is open.

| Release | Work | Size | Main files | Checked by | Needs |
|---|---|---|---|---|---|
| 0.2 | The check registry: one declaration per check generating route, CLI entry, API method, blinding entry, card part, methods-reference row and palette words; the palette finds every check | M + S | `src/anora/analysis/registry.py` (new), `src/anora/analysis/more.py`, `src/anora/server/analysis_more.py`, `src/anora/server/plan_routes.py`, `src/anora/api.py`, `src/anora/cli.py`, `web/src/api.ts`, `web/src/ResultExtras.tsx`, `web/src/Palette.tsx`, `docs/API.md` | A test that every `*_of` in `more.py` is registered and blinded; the palette finds "moran" | — |
| 0.3 | The plate: layer 1 (hypothesis, estimate, the ladder with its first cell named by the logged SE, e.g. "clustered" ("clustered by province (4)" is line A's), the BH line, "Read with care" in decision 20's order with "and N more", the six-line receipt); layer 2, Next checks by the fixed table (on-demand checks only; a new logged test sits apart under "New test", "counts in BH"; no MAUP row while ROADMAP #13 is open); layer 3, "All checks", disabled with reasons; the p rule for checks | M | `web/src/ResultCard.tsx`, `web/src/ResultExtras.tsx`, `web/src/Plate.tsx` (new) | `web/scripts/verify_plate.cjs` (new): parts A–E inside 900 px at 1440 x 900; no golden moves | 2, 3, 20 |
| 0.2 | One drop zone on the map and in Data: .csv, .xlsx, .dta, lat/lon points with the DHS displacement choice, rasters, polygons, lines, each to its importer in `src/anora/ingest/` | M | `web/src/Data.tsx`, `src/anora/server/ingest_routes.py` | `verify_data.cjs` extended: an .xlsx and a .tif accepted | — |
| 0.2 | Separators and encodings: the preview names what it found; semicolon, tab, decimal comma, Latin-1, Windows-1252 and UTF-16 as named choices recorded in the recipe; a file that fits none refused with a reason | S | `src/anora/ingest/table.py`, `src/anora/ingest/recipe.py`, `tests/unit/test_ingest_table.py` | A test per choice; a rebuild from the recipe gives the same layer | — |
| 0.3 | Parent mapping (if 18): one keystroke per parent value, every row it turns exact listed before Enter, recorded with `by`; fuzzy names still one each | S | `src/anora/ingest/match.py`, `web/src/Data.tsx`, `tests/unit/test_ingest_match.py` | On the demo's names (Westprovinz, Østprovins): three mappings make four exact; West Uppr still asks; North Hills stays unmatched | 18 |
| 0.2 | Discard and retire: an import no logged test used (hidden tests included) is discarded with one button, its files moved to `build/discarded/<date>/`, with Undo; a dataset a test used is refused for discard (409, the tests named) and can be retired: hidden from pickers, kept in the recipes | M | `src/anora/project.py`, `src/anora/ingest/recipe.py`, `src/anora/graph.py`, `src/anora/server/app.py` (`DELETE /api/datasets/{key}` beside the dataset routes at lines 518–587), `src/anora/api.py`, `src/anora/cli.py` (`anora data discard KEY`), `web/src/Data.tsx`, `docs/API.md`, `tests/unit/test_server_data.py`, `tests/unit/test_cli_data.py` | The tests; `verify_data.cjs` imports, discards, undoes, and the rail's dot clears | 5 |
| 0.3 | The codebook edited in the app; dataset health (keys, modelled flags, checks, stale tests) | S + S | `web/src/Data.tsx`, `src/anora/server/ingest_routes.py` | `verify_data.cjs` | — |
| 0.2 | The map follows the open column and refits: Explore at a level draws that level and the variable; a result draws its outcome, with a residuals toggle; "Following: sample-3 / welfare" with a pin; refit to the space left; selection an outline | M | `web/src/App.tsx`, `web/src/MapView.tsx` (`fitBounds`, line 448), `web/src/Rail.tsx`, `web/src/Explore.tsx`, `web/src/ResultCard.tsx`, `web/scripts/verify_follow.cjs` (new) | `verify_follow.cjs` on the sample: drawn level and layer after Explore and after a run; with Data open, every unit's box inside the visible map (`__anoraMapDebug`) | — |
| 0.3 | Bundled Natural Earth basemap as default; OpenFreeMap opt-in with its sentence; the plain map designed (graticule, coast, "Basemap: none", no pill) | M | `web/src/basemap.ts`, `web/src/MapView.tsx` | `verify_maps.cjs` offline: no pill; the footer line | 11 |
| 0.3 | The network ledger and the CSP: every request Anora makes or permits (host, time, bytes, the action), no project content; every served page carries a Content-Security-Policy (`connect-src` and `img-src` `'self'` plus opted-in hosts); Stata and R reruns listed as "may use the network"; before Anora runs R without sandwich or lmtest it asks, and an install after a yes is a ledger line; `verify_hosts.cjs` tightened to 127.0.0.1 only | M | `src/anora/ledger.py` (new), `src/anora/fetch.py`, `src/anora/server/app.py`, `src/anora/codegen/runlocal.py`, `web/src/Settings.tsx`, `web/scripts/verify_hosts.cjs` | The privacy test in CI: with the bundled basemap and no grant, opening the sample, running a test and exporting contact no host but 127.0.0.1, with R's packages present and absent; a fetch to another host from the page is blocked by the CSP | 11 |
| 0.3 | The OS proxy settings, PAC included, and the OS trust store for Anora's own requests (for example `truststore`, a new dependency; a PAC library to be chosen) | S | `src/anora/fetch.py`, `pyproject.toml` | A fetch through a local proxy with its own CA in the OS store, on the Windows laptop, written to `docs/findings/` | — |
| 0.3 | Software WebGL: when the renderer reports a software device, hexagons start off and units draw as outlines, with one line saying why; Browse stays the text alternative; a troubleshooting entry | S | `web/src/MapView.tsx`, `web/src/mapDebug.ts` | Under `VERIFY_SOFTWARE_GL=1` the line shows; frame times on the laptop under SwiftShader recorded against the budget row | — |
| 0.3 | The door B spike: a Tauri 2 shell with python-build-standalone 3.12 and the locked environment as a sidecar serving the sample; an unsigned `.dmg` and a per-user NSIS `.exe` (Call: `installMode` currentUser) | M | `desktop/` (new) | The `.exe` installed and run on a non-admin account on the Windows laptop; size and start time written to `docs/findings/` | — (8 before signing) |
| 0.2 (if 1) | The launcher, start screen and New study; fetch and frame build as cancellable jobs with progress; the front end's 127 absolute `/api/` strings in 8 files through one base path, and Vite a `base` (the `/p/<id>/` base path changes SPEC_NAVIGATION's addresses: decision 12) | M + S–M | `src/anora/server/launcher.py` (new), `web/src/Start.tsx` (new), `web/src/api.ts`, `web/vite.config.ts`, `src/anora/analysis/jobs.py` | `web/scripts/verify_start.cjs` (new); a fetch cancelled mid-file leaves no folder | 1, 12 |

### 0.4 (June – August 2027; P3). Gate: a CI test merges two branches of the sample with every old hash still verifying

| Work | Size | Main files | Checked by | Needs |
|---|---|---|---|---|
| Table composer and `paper/labels.toml` (new, in each project); one Export and one Copy, each with an aria-label; only outputs the ticked tests allow; figures at true size with their log id in the metadata | M | `src/anora/paper/tables.py`, `web/src/Paper.tsx`, `web/src/FigureSheet.tsx` | A table into Overleaf with no hand edit | — |
| The paper anchors its log: the methods paragraph's last sentence, `\anoraLogHash`, `\anoraLogLines`, `\anoraVersion`; the chain badge with "Commit and record" and a `mailto:` link; each anchor an appended `anchored` event; `CITATION.cff` (new) | S–M | `src/anora/paper/numbers.py`, `src/anora/paper/methods.py`, `src/anora/analysis/log.py` | The event appended; the v2 checker verifies it | — |
| Door C and Ready to submit: a stdlib `verify_package.py` written into every package; Ready to submit builds the package, runs it and `anora verify` in a clean folder in every language installed, and writes the deterministic referee's report; the package README says what to do on a SHA-256 mismatch | M | `src/anora/export/package.py`, `src/anora/export/verify.py` | Every package the sample builds verifies in a clean folder with any Python 3 | — |
| Merging logs: a merge line with two parents; the git merge driver refuses a rewritten prefix or two plan seals and records aliases; `format_version` 1 to 2 at the first merge, a build that knows only 1 opens read-only; merged packages carry the v3 checker (`src/anora/analysis/verify_log.py` takes only a v2 header today, line 62) | M | `src/anora/analysis/merge.py` (new), `src/anora/analysis/verify_log.py`, `src/anora/analysis/log.py`, `src/anora/cli.py` (`anora log merge-driver`), `src/anora/project.py` (`GITATTRIBUTES_TEXT`, line 64, gains `analyses/log.jsonl merge=anora-log`), `tests/unit/test_log_merge.py` (new) | The 0.4 gate in CI | 6 |
| Review after a pull: verdicts by person, new and hidden tests, every adjusted p the merge moved; R first for an R-using co-author | M | `src/anora/analysis/review.py`, `src/anora/server/review_routes.py` | A three-person merge on the sample shows each moved p | 6 |
| The data bundle: `anora bundle` and `anora bundle add`, checked against sources.tsv; boundary files never enter | S | `src/anora/bundle.py` (new), `src/anora/cli.py` | A changed byte refused; a GADM file refused | 19 |
| Backups and a broken chain: the Study home's backup line; `anora log repair` moves only a torn last line to `analyses/log.torn-<date>.jsonl`; a troubleshooting page | S | `src/anora/analysis/log.py`, `src/anora/cli.py` | A test with a torn line; nothing chained is rewritten | — |
| The course tab, tasks under Test and Hand in under Paper in the rail as approved, Hand in verifying first, Grade by refitting; the forking-paths lab (all if 1); the task sheet tells students first that the lecturer sees every try | M + S–M | `src/anora/course.py`, `docs/TEACHING.md` | 30 zips graded by refitting | 1 |
| Sheet, the seven-cell mark (one mark in place of today's two), Source Serif 4, voice, the 120 tokens behind "Advanced" (if 1); the design gate under "Accessibility" | M | `web/src/tokens.css`, `web/src/main.tsx`, `web/src/figure.ts`, `web/src/Settings.tsx`, `web/src/Mark.tsx` (new), `web/index.html` | No export contains `--accent`; axe zero serious; the VoiceOver, NVDA and High Contrast passes | 1, 12 |
| Settings in a file, out of `localStorage` (a Call replacing SPEC_SETTINGS Call 1); a per-launch token in place of `X-Anora: 1`; the AI key in the OS keychain (a Call replacing SPEC_WORKBENCH Call 10) | M | `web/src/settingsStore.ts`, `web/src/Rail.tsx`, `web/src/Data.tsx`, `src/anora/server/app.py` (`WriteGuard`), `web/src/api.ts`, `src/anora/ai/settings.py` | A write without the token refused; settings survive a port change | — |
| Notarisation dry run of the sidecar | S–M | `desktop/` | Apple's notary service accepts it | 8 |

### 0.5 beta (September 2027; P4; tag Thu 30 Sep 2027)

| Work | Size | Main files | Checked by | Needs |
|---|---|---|---|---|
| Door B: Tauri 2 with the sidecar; a `.dmg` (arm64, x64) and a per-user NSIS `.exe` for Windows (Call: `installMode` currentUser; a WiX `.msi` installs per machine and needs admin by default, as far as known, not checked); save dialogs for the 17 download and clipboard sites; signing | L | `desktop/`, `web/src/Export.tsx`, `web/src/FigureSheet.tsx`, `web/src/Paper.tsx` | The clean-VM script on fresh macOS and Windows: install, sample, test, export, `anora verify`. The Windows VM also: a non-admin account, `C:\Users\Müller`, a project in a OneDrive-synced Documents folder, a path over 260 characters, Defender and SmartScreen on the installer and the sidecar `python.exe`, a fetch through the proxy, Stata detection | 8 |
| State and uninstall: "Remove Anora's settings" in About, offered by the Windows uninstaller; uninstall never touches a project folder; webview data paths confirmed | S | `desktop/`, `web/src/Settings.tsx` | On the clean VM, a project folder is byte-identical after uninstall | 8 |
| Goldens in two places: the Pakistan goldens on a private mirror's CI and Rauf's machine; the public repository's CI on the synthetic goldens (A14, or recorded by the route decision 9 picks); PARITY.md's "a stranger can reproduce" column on every tag | S–M | `tests/parity/synthetic/` (new), `.github/workflows/ci.yml`, `tools/release/parity_receipt.py` | Public CI green with no file from `tests/parity/pakistan/`; the private mirror green | 9 |
| Licence, a clean-tree public repository, `THIRD_PARTY_NOTICES` and an SBOM in each installer | M | `LICENSE` (new), `THIRD_PARTY_NOTICES` (new) | No restricted file in the public tree or its history | 9 |
| The nightly matrix (macOS arm64 and Windows x64, full suite with R); the manual v1 (MkDocs, shipped in the app); "Save a problem report", redacted (home folder `~`, project `<project>`, no dataset, variable, unit or file names) and shown in full before saving | M + M | `.github/workflows/nightly.yml` (new), `manual/` (new), `src/anora/report.py` (new) | Nightly green 14 days before the tag; a test that the report holds no name from the sample | — |

**Beta gate (tag 30 September 2027, judged 31 January 2028).** At least 10 people on at least 5 machines (both
systems; one without admin rights, one on software WebGL, one behind a proxy) finish course task 1 in under 30
minutes each with no terminal; a three-person lab merges two logs with the chain intact; the privacy and clean-VM
tests pass on the tag; every report triaged in its stated time. **Slip rule** (the vision's): the course is the gate,
not the date. If 0.5 is not tagged by 31 October 2027, the autumn course runs on door A with an install session and
does not count; the beta is judged on a January–March 2028 course; rc1 moves to May 2028, 1.0 to July 2028, 1.1 to
January 2029 and 1.2 to August 2029. What is not done at rc1 moves to 1.1.

## The beta in use and 1.0, in outline (October 2027 – April 2028)

| Phase | Work | Size | Checked by | Needs |
|---|---|---|---|---|
| Beta in use (P5, Oct 2027 – Jan 2028) | Fixes from the lab and the course; two catalog sources (`catalog/*.toml`, new) through `src/anora/fetch.py`, with the weekly canary over every pinned URL, New study's boundary sources included; OCHA and geoBoundaries asked for archived URLs; the methods reference generated from the registry and fixtures, replacing the README's estimator paragraph; format fixtures saved by each release under `tests/formats/` (new); budgets failing the nightly on a self-hosted GPU machine; the screen-reader and High Contrast passes repeated; the `check-viewed` event if decision 7 says yes | L | Every 1.x opens every earlier 1.x project in CI; axe zero serious and critical | 7, 10 |
| 1.0 (P6, rc1 Tue 15 Feb 2028; release April 2028, Call) | The updater (manual check; automatic opt-in, in the ledger); the support statement and public tracker; a parity receipt with the largest-difference column on every tag; the stranger test; the AI's Preview exit test, if the AI is to leave Preview (undecided) | M | Eight weeks from rc1 with no open bug that gives a wrong number, loses data or blocks install | 15, 17 |

**1.0 gate.** Budgets met; a fresh machine to the sample's first result under 10 minutes online from the download page
and 3 offline from opening an installer already on the machine, and to
one's own OCHA country with a matched dataset under 30; a table into Overleaf with no hand edit; every artefact signed
and rebuilt from its tag; and the stranger test: someone who has never seen Anora, on a clean machine running the
other system, verifies a real study's package with the referee kit alone, Python and R matched to 1e-6 (Stata if the
volunteer has it), nobody helping, the session filed in `docs/findings/`. Call (the vision's): a study whose every
source a stranger can fetch; Rauf's Pakistan data include sources with no open licence stated (128 PBS indicators)
or their own terms of use (46 DHS), so with it the volunteer first obtains access under each source's terms. Code freeze is rc1; what is not done
moves to 1.1.

29 December 2026, toward P6 and the 1.0 gate, neither run on a tag yet: the parity receipt's largest-difference column
(8144fcb), and the wheel rebuilt from its commit and compared with the one release.yml publishes (3ad3f94; signing
and the desktop installers not covered).

**After 1.0** (the vision's build order). 1.1, August 2028 (January 2029 if 1.0 slips): geoBoundaries in New study
(if decision 10), per-project PMTiles, two more catalog sources, pinned notes. 1.2, January 2029 (August 2029 if 1.0 slips):
absorbed fixed effects held bit for bit to the dummy path on every golden, and the cell cap applied. 1.x–2.0: panel
data layers and the on-demand checks of decision 13. Each gets its own plan, in this form, before it starts.

## Not done here, not measured

- Nothing in this plan was run on macOS or Windows. The install time (2.8 s) and size (700 MB) are Linux, on a warm
  package cache, with Python 3.13; the alpha's note asks for 3.12, which the goldens were checked under.
- The fast test set's time on a hosted runner; whether the suite runs in parallel safely; Actions prices; whether
  protected branches need a paid plan on this account; WebKit's behaviour; the sample's build time; Windows locking
  on synced folders; uv's `--system-certs` behind a real proxy; Tauri's NSIS per-user mode; whether the viewer page
  takes the sample's data (A14).
- The seeded demo is the audit's live project, which no script builds, so CI uses `tests/synthetic_project.py` until
  the sample, as the vision's floor now says.
- A13 and A14 are not in the vision's 0.1 list. A13 is the alpha half of the ledger paragraph (Move 5), placed here
  because G1, G2 and G4 run R on two machines; A14 tries the route decision 9 depends on, early enough to rule on it.
- The beta and 1.0 tables are outlines: each item gets its own plan, in this form, before it starts.
