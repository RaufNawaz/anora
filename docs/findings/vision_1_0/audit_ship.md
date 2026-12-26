# Shipping Anora to people who are not Rauf (audit, 26 December 2026)

*From a developer checkout to a product other researchers install and trust. Measured here, on 26 December 2026, on the Linux sandbox: a wheel built from a copy of the
repository with `uv build`, installed with `[geo,server]` into a fresh Python 3.12.3 venv, then used on Testland.
Nothing was measured on macOS or Windows. Sizes: S days, M 1-3 weeks, L 1-2 months, XL a quarter or more.*

## Findings in brief

1. **No path exists today for someone without Python, Node and git.** The only install is SETUP.md's developer
   checkout. The wheel `anora-0.0.1-py3-none-any.whl` (built here: 165 files, 1.8 MB) holds no front end:
   `server/app.py` looks for `web/dist` three folders above itself (`DEFAULT_WEB_DIST`), so a pip-installed Anora
   serves the page "The map is not built yet", which tells the user to run `npm` in "the repository's `web` folder"
   (verified on the installed wheel at port 8799).
2. **No CI, no licence, no changelog, no lockfile, no version scheme.** There is no `.github/`, no `LICENSE`, no
   `CHANGELOG`, no `uv.lock` or requirements file (pyproject gives lower bounds only: `numpy>=2.0`). The version is
   `0.0.1` in pyproject.toml, web/package.json and `anora/__init__.py`; `anora --version` does not exist (argparse
   error). `__version__` is already written into exports and the conjecture log export, so a real scheme has a place
   to land.
3. **The parity fixtures cannot be published.** tests/parity/pakistan/README.md: the viewer and goldens embed data
   under 16 licence labels, 21 indicators non-commercial; "before the repository is made public, these files must be
   removed from the git history, not only deleted". They are in the history (one commit). Any public repository,
   public CI or open-source licence waits on this.
4. **Telemetry and crash reporting: none, correctly.** No analytics or crash host anywhere in `src/` or `web/src/`.
   The outbound hosts are: data.humdata.org and geodata.ucdavis.edu (`anora new`), tiles.openfreemap.org (the
   basemap, fetched on every page load), api.anthropic.com / api.openai.com (only with a grant). There is also no
   log file, so a stranger's problem cannot be diagnosed after the fact.
5. **The basemap is the one routine leak.** OpenFreeMap tile requests name the area on screen to a third party on
   every session, with no setting to turn it off (SPEC_SETTINGS has no basemap option). Under "data never leaves the
   machine" the study area is arguably data; a 1.0 needs an offline basemap and a disclosed, optional online one.
6. **A frozen (PyInstaller) build would break local Python runs.** `sys.executable` runs generated Python and user
   code in five places (`codegen/runlocal.py:239`, `analysis/jobs.py:260`, `workbench/run.py:105`,
   `export/verify.py:179`, the exported `run_all`); frozen, it is the app, not Python. Generated Python needs
   statsmodels, which is only in `[dev]`. The desktop app must ship a real interpreter (python-build-standalone).
7. **The runtime is large.** `[geo,server]` installed: 682 MB, 8,780 files, 297 native libraries; 228 MB as a
   gzipped tar (Linux, measured). Two copies of GDAL (pyogrio.libs 83 MB, rasterio.libs 29 MB) and three of PROJ.
   pyarrow alone is 186 MB. Expect an installer of roughly 200-300 MB per platform (estimate, not measured).
8. **First run is fast once installed.** Testland offline: `anora new --provider local` 0.6 s, `anora frame build`
   1.1 s, `anora open` to the first API answer 1.47 s (Linux, warm disk). With network: Pakistan frame 16.4 s,
   India 5 min 34 s plus a 52 MB GADM download (Windows laptop, 1 December, with pytest running alongside).

## 1. The install and first-run story today

| # | Step (SETUP.md) | Time | Expertise | Notes |
|---|---|---|---|---|
| 0 | Get access to the private repo `RaufNawaz/anora` | minutes, needs Rauf | GitHub account | Strangers cannot clone at all |
| 1 | Install Git, Python 3.12, Node 22+ (optional Stata, R with `lmtest`, `sandwich`; `fixest`, `jsonlite` on the laptop) | 15-45 min | Knows PATH, `py -3.12` launcher, admin rights | Node 20 builds with an `EBADENGINE` warning |
| 2 | `git clone` (14 MB history, 40 MB tree) to a short path, not OneDrive | 1 min | Git | `.gitattributes` handles line endings (confirmed on Windows) |
| 3 | `python -m venv`, `pip install -e ".[geo,server,dev]"` | 1-5 min (network) | venvs, extras syntax | All wheels on Windows 3.12, no GDAL needed (confirmed). The `[geo,server]` resolve took 3.2 s here on the sandbox's mirror: not representative |
| 4 | `cd web; npm ci; npm run build` | 1-3 min; build 1.24 s | Node | `npm audit`: 11 findings on 1 Dec, 13 (4 moderate, 9 high) here on 26 Dec, in deck.gl's glTF/mesh loaders; not investigated |
| 5 | `pytest -q` (optional) | 11 min 34 s on the laptop | pytest | 964 passed, 4 skipped (network) |
| 6 | `anora new projects/x --country ISO3` | seconds to minutes | CLI, ISO3 codes | Needs HDX's API and then OCHA's file or GADM's 52 MB. Offline it exits 2 in 2.6 s with raw urllib3 text ("ProxyError('Unable to connect to proxy'...)"), retried 3 times per host, and leaves no folder (measured). README says `new` builds the frame; it prints "Next: anora frame build" (measured) |
| 7 | `anora frame build` | 1.1 s Testland, 16.4 s PAK, 5 min 34 s IND | — | India's coverage check 195 s |
| 8 | `anora open` | 1.5 s to ready | — | Fixed port 8750. A second `anora open` on a taken port prints "Anora: serving ... at http://127.0.0.1:8799/" and then uvicorn's `[Errno 98] ... address already in use` (measured): the ready line is printed before the bind |

Without network: the only first project is `--provider local` with the user's own boundary files and five flags
(`--level PATH:ID:NAME[:PARENT]` per level, `--level-names`, `--add-country-level`, `--country-name`), or OCHA/GADM
files placed by hand where `fetch.py` expects them, or a shared `ANORA_CACHE_DIR`. There is no sample project: Testland
exists only as test code (`tests/synthetic_project.py`) and in this session's scratchpad.

Without Python: nothing runs. Without Node: no map, even with Python. Without Stata or R: the app works; local runs
of those languages report the program missing. Stata is found only at `/Applications/StataNow/StataMP.app/...`, `C:/Program Files/StataNow19/StataMP-64.exe` or `stata-mp`/`StataMP-64` on PATH (`external.py`), so
Stata 17 or 18, SE or BE, or `/Applications/Stata/` all need `ANORA_STATA`. `find_rscript` sorts R folders as text
(`R-4.10.0` before `R-4.9.0`; noted, unfixed).

Getting updates: `git pull`, `pip install -e` again if dependencies changed, `npm ci && npm run build` again. Nothing
tells the user a build is stale except `index.html` being `no-cache`.

Judgement: someone fluent in Python and git reaches a map in 20-40 minutes plus downloads; a Stata-only researcher on
a managed Windows laptop without admin rights most likely does not.

## 2. Gaps to a 1.0 a stranger can install on macOS and Windows

### 2.1 Packaging

| Option | What the user does | Fits the constraints? | Size |
|---|---|---|---|
| A. Wheel with the built front end inside, installed by `uv tool install` | Install uv (one line in PowerShell or Terminal), then `uv tool install <wheel or index URL>`; uv fetches a python-build-standalone 3.12 itself, no admin rights | Yes; generated Python needs statsmodels moved from `[dev]` to a runtime extra | S-M |
| B. Tauri 2 shell + python-build-standalone + a locked environment as a sidecar | Download, open, drag to Applications / run the installer | Yes; real interpreter, so `sys.executable` stays valid if the sidecar is that interpreter | L |
| C. Tauri + PyInstaller one-folder server | Same as B | No, not without rewriting the five `sys.executable` sites to point at a second, unfrozen Python | L, then rework |
| D. pixi / conda-forge environment | Install pixi, `pixi run anora` | Works, but adds a second package ecosystem; wheels already install without GDAL on both systems | M |

Call: A for the alpha and beta command-line path, B for the desktop 1.0. Work common to both, needed first:

- Put `web/dist` inside the package (a hatch build hook or `force-include` into `anora/web/`), and look there before
  the checkout path. Rewrite the not-built page for an installed user. S.
- Move pandas and statsmodels (needed by generated Python and by `/api/tools`) into the runtime set; keep pytest and
  ruff in `[dev]`. S.
- `uv.lock` committed; releases built only from it; `uv export` for pip users. Parity at `rel=1e-9` depends on numpy,
  scipy and their BLAS/LAPACK builds, so the locked set is the set the goldens were checked under. S.
- A port that falls back when 8750 is taken, the ready line printed after the bind, and `anora open` with no project
  opening a start page. S-M.

Tauri-specific work (B), none of it started:

- **Two web engines.** Tauri uses the system webview: WebView2 (Chromium) on Windows, WKWebView (WebKit) on macOS.
  All 13 browser check scripts (4,337 lines) run on Chromium only. WebGL2 under deck.gl 9, Monaco's workers (the
  `ts.worker` alone is 6.7 MB of the 20 MB `dist`, and Anora needs only the editor worker), MapLibre's worker and the
  17 places that use downloads, blobs or the clipboard have not been tried in WebKit. M, with unknowns.
- **Downloads and links.** Figure export (PNG/SVG/PDF), code downloads and the replication zip use browser downloads,
  which a webview does not save without a handler; "Copy link" copies `http://127.0.0.1:8750/...`, meaningless outside
  the app. A save dialog through Tauri and an `anora://` link scheme. M.
- **Settings live in `localStorage`**, keyed by origin (`settingsStore.ts`, `Rail.tsx` panel widths, `Data.tsx` shown
  layer and class method). A random port per launch, or the move to a Tauri origin, wipes them. Move them to the user's
  settings folder through the server (the folder `ai/settings.py` already uses). S-M.
- **A per-launch secret.** The write guard's `X-Anora: 1` is a constant; the docstring's reasoning ("an absent Origin is a program on this machine, which could write to the project folder anyway") does not hold for another OS user on a shared lab or course machine, who can read and write any open project through the port. A random token handed by the shell to the page. S-M.
- **Process lifecycle.** The sidecar must die with the window, along with Stata and R children (`_kill_tree` exists);
  a start screen (new, open, recent, sample) with the `anora new` form; the boundary listing and study-area choice
  that today are CLI output. M-L.
- Apple Silicon and Intel builds (or universal), Windows x64; Windows on ARM wheel availability for rasterio and
  pyogrio not checked.

### 2.2 Signing and notarisation

- macOS: Apple Developer Program (US$99 a year), Developer ID certificate, hardened runtime, each of the ~300 native
  libraries in the bundled Python signed, `xcrun notarytool` and stapling, in CI. Unsigned, since macOS 15 the user
  must go to System Settings, Privacy and Security, Open Anyway: fine for one collaborator, not for a class. M.
- Windows: Authenticode. Since 2023 OV and EV certificates are issued on hardware tokens or cloud HSMs; Microsoft's
  cloud signing service is cheaper, but its eligibility for an individual outside the US and Canada was not checked.
  A new certificate still meets SmartScreen warnings until it builds reputation. S-M, plus money.
- The Tauri updater signs its manifests with its own key pair (separate from the OS certificates); that key's backup is
  part of the release process.

### 2.3 Updates

Today: `git pull` and rebuild. For 1.0: Tauri's updater plugin on signed GitHub Release manifests, a "Check for
updates" button, the automatic check **off by default** (Call: a check reveals an IP address and version to a server;
asked once on first run). The command-line path: `uv tool upgrade anora`. Releases carry a project-format promise: `anora.toml` and `frame.json` have
`format_version = 1` and refuse any other value (`project.py:361`, `frame/io.py:67`), and the log has a v1-to-v2
converter; 1.x must open every earlier 1.x project, tested on fixture projects saved from each release. The source
catalog (VISION phase 12) updates only with releases, as VISION says.

### 2.4 Sample projects and a first project

- `anora demo FOLDER` and a start-screen "Open the sample", from Testland as it is built in the tests, no network,
  under 5 s. S.
- A real-country sample needs boundaries that may be redistributed (`redistributable` is already in `anora.toml`) and
  openly licensed data. OCHA COD-AB licences vary by country; which countries are CC BY was not checked. The Pakistan
  fixtures may not be used. GADM may never be. M, mostly licence reading.
- Offline first project: the `--provider local` form in the start screen (pick files, pick id and name columns per
  level), and a documented "download pack" for a country (the OCHA or GADM file plus its SHA-256, placed by hand), so a
  course can hand out files on a USB stick. M.
- Network errors in one sentence ("Anora could not reach data.humdata.org: no network, or a proxy blocks it. To work
  offline ..."), with the raw text behind a details line. S.

### 2.5 Offline basemap

Today OpenFreeMap, fetched on every load, falls back to a plain background after 1 s (the sandbox shows the fallback).
Proposed: a setting "Basemap: none / bundled / OpenFreeMap (online)". Bundled: Natural Earth (public domain) land,
water and coast at small scales, a few MB, always offline. Optional per project: a Protomaps PMTiles extract cut to the
study area once (ODbL attribution), stored in `build/`, served by the local server; size per country not measured.
The online choice states that tile requests show the area on screen to the tile host. VISION phase 11. M (bundled), L
(PMTiles per project).

### 2.6 Documentation

`docs/` is a build record and a developer setup; there is no user manual. A 1.0 needs: install per system; the first
project with and without network; the six sections; a methods reference (each estimator, the program it is checked
against, the tolerance: all already in `tests/`); boundary licences and GADM; "what leaves this machine" (the four host
groups, when and why); troubleshooting (Stata path, software WebGL, OneDrive). Bundled in the app for offline reading
and published as a static site (tool: Call). M for v1.

### 2.7 Licence and notices

- Code licence: Rauf's decision (permissive, copyleft, or source-available); nothing can be distributed outside the
  pair without one.
- Third-party notices for the bundle: Python wheels carry GDAL, PROJ, GEOS, Arrow and their own bundled libraries; npm
  carries deck.gl, MapLibre, Monaco, KaTeX, Geist (OFL). Generated per release (pip-licenses, license-checker or a
  CycloneDX SBOM). Licences of individual native libraries were not checked. S-M.
- Design assets made with Gemini: their copyright status is unresearched (design/gemini/README.md).
- Parity fixtures (finding 3) and the R/Stata reference fixtures in `tests/unit/*.json` (Columbus, Darfur, and others):
  each one's data licence to be listed before a public repository. Two routes: rewrite history with `git filter-repo`
  (every commit hash changes; `anora review --git REF` refs held by the collaborator stop resolving), or keep this
  repository private and publish a new public one from a clean tree, with the Pakistan goldens in a private repository
  that only Rauf's CI job reads. Call: the second, it changes nothing the collaborator holds.

### 2.8 Smaller gaps a stranger would hit

- The AI key is a plaintext JSON at mode 0600 (`ai/settings.py`), not the macOS Keychain or Windows Credential
  Manager. S-M (the `keyring` package).
- No log file: the server logs warnings to the console; the desktop app has none. A log in the settings folder and a
  "Save a problem report" that writes versions, the platform, the GPU renderer and the last log lines (no project data)
  for the user to send themselves. S-M.
- Stata detection widened to Stata 16-19, MP/SE/BE, `/Applications/Stata/` and `C:\Program Files\Stata*\`; R folders
  sorted by version. S.

## 3. Quality gates a 1.0 needs

| Gate | How | Where and when | Exists today |
|---|---|---|---|
| Lint, types, build | ruff; `tsc`; `vite build`; `npm run check:classes` | every push, Linux | Local only |
| Fast tests | `pytest -m "not slow"` | every push, Linux | Local only |
| Goldens and tolerances guard | `tests/unit/test_guard.py` (GOLDEN.sha256, TOLERANCES.json) plus branch protection and a CODEOWNERS entry so only Rauf can merge a change to either; the commit must say it is a parity change | every push | Test exists; no enforcement |
| Full matrix | macOS (arm64) and Windows, full suite with slow tests, R installed with the packages SETUP.md names | nightly and on each release tag | Run by hand on two machines |
| Stata parity | Cannot run on hosted runners (licence). A release "parity receipt": Rauf's machine runs the `stata` and `rlang` marks on the locked environment and records program versions and the result in the release notes | each release | Manual, unrecorded per release |
| Browser checks | `verify*.cjs` on a Testland-sized project in CI (SwiftShader is fast enough at 216 hexagons), on Chromium and on Playwright's WebKit (the macOS webview's engine); the full Pakistan/India runs (7-12 min each on the laptop's GPU) nightly on a self-hosted machine with a GPU | push (small) and nightly (large) | Manual. Under SwiftShader the 8 s hover check passed or failed by chance (1 of 3 Pakistan runs failed) |
| Performance budgets | Assert what has been measured: real GPU pan p90 under 20 ms (17 ms measured on India), click to selection under 100 ms (64 ms), first idle under 2 s (1.59 s); server ready under 3 s (1.47 s here); the `scale.py` fit time. Only on fixed self-hosted hardware: hosted runners are too noisy | nightly, self-hosted | Scripts in `tools/perf/` print numbers; none fails |
| Accessibility | `@axe-core/playwright` inside the browser checks, each section, light and dark, phone and desktop; a keyboard-only walk through new test, run, export; contrast of every token pair (open decision 1: `--div-3` at 1.15:1). Target WCAG 2.1 AA for the app's controls; the map's alternative is the Browse table | push (small project) | 388 `aria-`/`role` attributes; no automated check |
| Privacy | A Playwright run with the bundled basemap asserting every request goes to 127.0.0.1; a unit test that `anora open` with no AI grant opens no socket other than its own | push | None |
| Supply chain | `pip-audit` on the lock, `npm audit --omit=dev`, an SBOM per release | weekly and per release | None |
| Clean-machine install | A script on fresh macOS and Windows VMs: install, open the sample, run a test, export, `anora verify` the package | each beta and release | None |

CI cost: the repository is private, where hosted macOS minutes are billed at a multiple of Linux minutes. The full
suite took 11 min 34 s on the laptop with other work running; on hosted runners it was not measured. Running the full
macOS job nightly rather than per push keeps it inside a small monthly allowance (current GitHub pricing not checked).

## 4. Risks

| Risk | What happens | Size to handle |
|---|---|---|
| Fixture licences and repository history | No public repo, public CI or open licence until resolved | M |
| WebKit differences under Tauri on macOS | Map, editor or export fail only on Macs; found late if checks stay Chromium-only | M-L, unknown until tried |
| Signing a bundled Python on macOS | Notarisation rejects unsigned or non-hardened libraries; first pass is slow | M |
| Windows certificate cost, eligibility, SmartScreen | Students see "Windows protected your PC" | S-M plus money |
| Unpinned dependencies | A new numpy, scipy or pandas moves a golden at 1e-9; the fix is to lock, never to loosen | S to lock, ongoing |
| Installer size (~200-300 MB) | Slow downloads in low-bandwidth settings, which is where many of these countries' researchers work | M to trim (one GDAL, Monaco workers); accept for 1.0 |
| Software WebGL on lab machines, VMs, remote desktops | 1.5 s a frame panning India; 8 s hovers | Decided: no fallback, the app names it; docs say so |
| Upstream hosts change | HDX's API (its firewall already rejected a custom User-Agent), GADM's host, OpenFreeMap: `anora new` breaks for everyone until a release | S per incident; the download pack is the offline remedy |
| Shared machines | Another OS user reads and writes an open project through the port | S-M (per-launch token) |
| Support load on one developer | Stata 17, R without packages, OneDrive, proxies | Ongoing |

## 5. Recommended release train

**0.1 alpha: the collaborator (M, 2-3 weeks).** A SemVer scheme (0.x while formats may change), `CHANGELOG.md`,
`anora --version`, release tags. The front end inside the wheel; pandas and statsmodels in the runtime set;
`uv.lock`; install by `uv tool install` from a release wheel; `anora demo`; port fallback and the ready line after the
bind; one-sentence network errors; wider Stata detection. Linux CI: lint, types, build, fast tests, the guard with
branch protection.
*Gate:* the collaborator installs on their own machine from a one-page install note alone, without help, and their
times are recorded in `docs/findings/`; the full suite passes on the lock on both of Rauf's machines; a parity
receipt with Stata and R versions; no open bug that loses or rewrites project data.

**0.5 beta: a lab or a course, 5-30 people (L, 1-2 months after alpha).** The Tauri app with the bundled Python
sidecar, a start screen (new with the `anora new` form, open, recent, sample), settings moved out of `localStorage`, a
per-launch token, save dialogs and `anora://` links; the bundled Natural Earth basemap with OpenFreeMap as an opt-in;
signed and notarised on macOS, signed on Windows or the SmartScreen step documented; the user manual v1 and "what
leaves this machine"; nightly macOS and Windows full matrix, WebKit browser checks, axe, the clean-VM install script;
the log file and problem report; the code licence chosen and notices generated; the public/private repository route
done.
*Gate:* at least 10 people on at least 5 machines (both systems, one without admin rights, one on software WebGL)
install and finish the course's first task in under 30 minutes each, none using a terminal; every report triaged;
the parity receipt for the beta build.

**1.0: strangers (L after the beta).** The updater (manual check, automatic check opt-in), the project-format promise
tested against fixture projects from every earlier release, the methods reference complete, the per-project offline
basemap, performance budgets enforced on reference hardware, AA on the app's controls, an SBOM, a review of every
write route against the guard, a public issue tracker and a support statement (what is answered, by whom, how fast).
*Gate:* four weeks of beta with no open bug that gives a wrong number, loses data or blocks install; budgets met on
both reference machines; fresh machine to first map under 10 minutes with network and under 3 minutes for the sample
offline; every artefact signed and rebuilt from its tag in CI.

Decisions this needs from Rauf: the code licence; public repository or not, and by which route; paying for the Apple
and Windows signing; whether an update check may ever run without being asked; the basemap default (bundled, none or
online); whether Tauri (VISION phase 14 names it) is confirmed.

Calls made here, unconfirmed: uv tool install for alpha and beta; python-build-standalone over PyInstaller; a new public
repository over rewriting history; the update check off by default; Natural Earth as the bundled basemap.

## 6. Not verified

Anything on macOS or Windows today (timings there are from 1 December 2026); WKWebView behaviour; installer sizes
(228 MB is gzipped Linux site-packages); download time at home (3.2 s was the sandbox's mirror); notarisation of this
dependency set; Windows signing eligibility and prices; GitHub Actions pricing; Windows on ARM wheels; which OCHA
countries are openly licensed; PMTiles sizes; native-library and `tests/unit` fixture licences; whether the PyPI name
`anora` is free; the npm findings' reachability; the suite's time on hosted runners.
