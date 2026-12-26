# Setting Anora up on a machine

*1 December 2026. Written for the move to the Windows laptop. Commands are for PowerShell; the
macOS equivalents are noted where they differ. First run on the Windows laptop: 1 December 2026,
recorded with exact commands and output in `docs/findings/windows_first_run.md`.*

## What git carries and what it does not

| In the repository | Not in the repository: rebuilt or reinstalled per machine |
|---|---|
| All code, tests, docs, the recorded Pakistan goldens, `uv.lock` (every Python package's version) | `.venv/` (Python packages, made by `uv sync` from `uv.lock`) |
| `web/` sources | `web/node_modules/`, `web/dist/` (the built front end) |
| `tools/goldens/` scripts | `tools/goldens/node_modules/` and its Chromium |
| | `projects/` (built country projects) and `build/cache/` (downloads) |

Projects are rebuilt from their sources by two commands (below); nothing needs copying from the
Mac. GADM's geometry may not be redistributed, so it is downloaded on each machine, never shared.

## Needed first

| Program | Version on the Mac | Used for |
|---|---|---|
| Git | any recent | |
| Python | 3.12 (3.12.13) | the engine. `requires-python >= 3.12` |
| uv | 0.11 or newer | the Python environment from `uv.lock` (step 2); it can fetch Python 3.12 itself |
| Node.js | 26.4.0 | building the front end; the browser checks. **22 or newer**: a dependency of the map (`@mapbox/jsonlint-lines-primitives`) declares `node >= 22`. On the Windows laptop 20.20.2 built the map with an `EBADENGINE` warning |
| Stata | optional | running generated `.do` files in tests |
| R with `lmtest`, `sandwich` | optional | running generated R in tests. `lmtest` is missing on the Mac, so 15 R tests skip there |

## Steps

```powershell
# 1. The code
git clone https://github.com/RaufNawaz/anora.git
cd anora

# 2. Python: uv (https://docs.astral.sh/uv/), then the locked environment with every extra.
#    uv.lock pins every package for macOS, Windows and Linux; --locked refuses a lock that no
#    longer matches pyproject.toml. After changing pyproject.toml: uv lock, and commit uv.lock.
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv sync --locked --python 3.12 --extra geo --extra server --extra dev

# 3. The front end
cd web
npm ci
npm run build
cd ..

# 4. The tests (no network needed)
uv run pytest -q
uv run ruff check src tests

# 5. Two real projects (downloads: Pakistan from OCHA/HDX, India from GADM, about 60 MB)
.venv\Scripts\anora new projects/pak-ocha --country PAK
.venv\Scripts\anora frame build --project projects/pak-ocha
.venv\Scripts\anora new projects/ind-gadm --country IND --study-area-label "India (incl. disputed territories)"
.venv\Scripts\anora frame build --project projects/ind-gadm

# 6. Open the map
.venv\Scripts\anora open --project projects/ind-gadm
```

On macOS: uv installs with `curl -LsSf https://astral.sh/uv/install.sh | sh`, and `.venv/bin/…` replaces
`.venv\Scripts\…` (or put `uv run` before the command, on either system). `uv sync` makes `.venv/` itself.

Expected from step 4 on the Mac, 1 December 2026: the unit tests give 226 passed, 4 skipped; the
parity tests gave 723 passed, 15 skipped (R without `lmtest`) when last run in full. Expected
from step 5: Pakistan 1 / 7 / 160 / 577 units and 22,977 hexagons, 7 checks pass; India
6 / 41 / 676 / 2,347 units and 12,285 hexagons, 7 checks pass.

Measured on the Windows laptop, 1 December 2026 (`docs/findings/windows_first_run.md`): step 4
gave 964 passed, 4 skipped (the four that need `ANORA_NETWORK=1`) in 11 min 34 s; R there has
`lmtest`, so the 15 R tests that skip on the Mac ran and passed, and Stata ran. Step 5 gave the
same unit and hexagon counts as the Mac, 7 checks passing for each project.

## Stata and R

Anora looks for each program in this order: the environment variable, known install folders,
then `PATH` (`src/anora/external.py`). If the tests skip Stata or R when they are installed, set:

```powershell
setx ANORA_STATA "C:\Program Files\StataNow19\StataMP-64.exe"
setx ANORA_RSCRIPT "C:\Program Files\R\R-4.x.x\bin\Rscript.exe"
```

On the Windows laptop neither variable was needed: Stata is at
`C:\Program Files\StataNow19\StataMP-64.exe`, a known place, and Rscript (4.6.1, not on `PATH`)
is found under `C:\Program Files\R\R-*\bin\`. The R path above is a pattern. In R:
`install.packages(c("lmtest", "sandwich"))`.

## The browser checks (optional, for front-end work)

```powershell
cd tools\goldens
npm ci
npx playwright install chromium
cd ..\..
# with `anora open --project projects/pak-ocha --port 8761 --no-browser` running in another window:
$env:NODE_PATH = "$PWD\tools\goldens\node_modules"
node web\scripts\verify.cjs http://127.0.0.1:8761/ $env:TEMP\anora-shots pak
```

`tools/perf/*.cjs` measure load and switch times the same way. Those that use the real GPU take
their Chromium flags from `tools/perf/gpu_args.cjs`: ANGLE on Metal on macOS, on Direct3D 11 on
Windows. Without those flags Playwright's headless Chromium draws with SwiftShader (software) on
both machines. `verify.cjs` uses the same flags (the real GPU) and prints the renderer first;
`$env:VERIFY_SOFTWARE_GL = "1"` runs it on SwiftShader.

## Things to watch on the first Windows run

- **Line endings.** `.gitattributes` forces LF. If `git status` shows every file modified after
  cloning, run `git config core.autocrlf false` and re-clone. (On the laptop, with
  `core.autocrlf=true`, the clone was clean: `.gitattributes` wins.)
- **Console encoding.** Output contains "km²" and "°"; on a console that cannot print them they
  appear as `\xb2` and `\xb0` instead of raising an error. Windows Terminal with UTF-8 shows them.
- **Long paths and OneDrive.** Clone to a short local path such as `C:\code\anora`, not inside
  OneDrive or Google Drive: synced folders were slow and broke git on the Mac.
- **Geo packages.** `geopandas`, `pyproj` and `shapely` install from wheels on Windows with
  Python 3.12; no separate GDAL install is needed (confirmed on the laptop, 1 December 2026).
- **Graphics.** If the map pans slowly, open `chrome://gpu` and check that WebGL is hardware
  accelerated. Under software rendering, panning hexagons took about 1.3 s per frame on the Mac's
  test browser (`docs/COUNCIL_2026-11-30.md`).
- **Timings.** Every timing in `docs/` before 1 December 2026 is from an Apple M4; the laptop's
  are in `docs/findings/windows_first_run.md`.

## Working with Claude Code on the new machine

Claude's memory and this session's history live on the Mac and do not move. The repository is the
record: start a new session in the cloned folder and point it at `PLAN.md`, `docs/BUILD_GUIDE.md`,
this file, and the latest `docs/COUNCIL_*.md` for what is in progress.
