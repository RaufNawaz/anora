# Setting Anora up on a machine

*1 December 2026. Written for the move to the Windows laptop. Commands are for PowerShell; the
macOS equivalents are noted where they differ. **Nothing in this file has been run on Windows
yet**: the first run there is the test of it. Record what breaks in
`docs/findings/windows_first_run.md`.*

## What git carries and what it does not

| In the repository | Not in the repository: rebuilt or reinstalled per machine |
|---|---|
| All code, tests, docs, the recorded Pakistan goldens | `.venv/` (Python packages) |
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
| Node.js | 26.4.0 | building the front end; the browser checks |
| Stata | optional | running generated `.do` files in tests |
| R with `lmtest`, `sandwich` | optional | running generated R in tests. `lmtest` is missing on the Mac, so 15 R tests skip there |

## Steps

```powershell
# 1. The code
git clone https://github.com/RaufNawaz/anora.git
cd anora

# 2. Python: a virtual environment with every extra
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -e ".[geo,server,dev]"

# 3. The front end
cd web
npm ci
npm run build
cd ..

# 4. The tests (no network needed)
.venv\Scripts\python -m pytest -q
.venv\Scripts\ruff check src tests

# 5. Two real projects (downloads: Pakistan from OCHA/HDX, India from GADM, about 60 MB)
.venv\Scripts\anora new projects/pak-ocha --country PAK
.venv\Scripts\anora frame build --project projects/pak-ocha
.venv\Scripts\anora new projects/ind-gadm --country IND --study-area-label "India (incl. disputed territories)"
.venv\Scripts\anora frame build --project projects/ind-gadm

# 6. Open the map
.venv\Scripts\anora open --project projects/ind-gadm
```

On macOS: `python3.12 -m venv .venv`, and `.venv/bin/…` in place of `.venv\Scripts\…`.

Expected from step 4 on the Mac, 1 December 2026: the unit tests give 226 passed, 4 skipped; the
parity tests gave 723 passed, 15 skipped (R without `lmtest`) when last run in full. Expected
from step 5: Pakistan 1 / 7 / 160 / 577 units and 22,977 hexagons, 7 checks pass; India
6 / 41 / 676 / 2,347 units and 12,285 hexagons, 7 checks pass.

## Stata and R

Anora looks for each program in this order: the environment variable, known install folders,
then `PATH` (`src/anora/external.py`). If the tests skip Stata or R when they are installed, set:

```powershell
setx ANORA_STATA "C:\Program Files\StataNow19\StataMP-64.exe"
setx ANORA_RSCRIPT "C:\Program Files\R\R-4.x.x\bin\Rscript.exe"
```

(The Stata path is the one the Shrines documents record for the Windows machine; check it. The R
path is a pattern, not a measured value.) In R: `install.packages(c("lmtest", "sandwich"))`.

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

`tools/perf/*.cjs` measure load and switch times the same way. Their Chromium flag
`--use-angle=metal` is for macOS; on Windows drop it or use `--use-angle=d3d11`.

## Things to watch on the first Windows run

- **Line endings.** `.gitattributes` forces LF. If `git status` shows every file modified after
  cloning, run `git config core.autocrlf false` and re-clone.
- **Console encoding.** Output contains "km²" and "°"; on a console that cannot print them they
  appear as `\xb2` and `\xb0` instead of raising an error. Windows Terminal with UTF-8 shows them.
- **Long paths and OneDrive.** Clone to a short local path such as `C:\code\anora`, not inside
  OneDrive or Google Drive: synced folders were slow and broke git on the Mac.
- **Geo packages.** `geopandas`, `pyproj` and `shapely` install from wheels on Windows with
  Python 3.12; no separate GDAL install should be needed. Not yet confirmed there.
- **Graphics.** If the map pans slowly, open `chrome://gpu` and check that WebGL is hardware
  accelerated. Under software rendering, panning hexagons took about 1.3 s per frame on the Mac's
  test browser (`docs/COUNCIL_2026-11-30.md`).
- **Nothing has been measured on Windows.** Every timing in `docs/` is from an Apple M4.

## Working with Claude Code on the new machine

Claude's memory and this session's history live on the Mac and do not move. The repository is the
record: start a new session in the cloned folder and point it at `PLAN.md`, `docs/BUILD_GUIDE.md`,
this file, and the latest `docs/COUNCIL_*.md` for what is in progress.
