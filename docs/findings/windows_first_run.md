# First run on the Windows laptop (1 December 2026)

*The first time anything in this repository ran on Windows. Every number below was measured on
this machine on 1 December 2026; anything not measured says so.*

## The machine

| | |
|---|---|
| OS | Windows 11 Home 10.0.26200 |
| GPU | Intel Arc 140T (16 GB), driver 32.0.101.8132; Direct3D 12.2 |
| Shell | PowerShell 7.7.0, console output encoding UTF-8 |
| Git | 2.55.0.windows.5, `core.autocrlf=true` (global) |
| Python | 3.12.10 (`py -3.12`); the Mac has 3.12.13 |
| Node.js | **20.20.2**; the Mac has 26.4.0 |
| Stata | StataNow 19 at `C:\Program Files\StataNow19\StataMP-64.exe` (the path SETUP.md gives: confirmed) |
| R | 4.6.1 at `C:\Program Files\R\R-4.6.1\bin\Rscript.exe`, not on `PATH`; `lmtest`, `sandwich`, `fixest`, `jsonlite` all installed |
| Chrome | 158.0.8127.37 (installed); Playwright's Chromium 1228 for the scripts |
| Clone | `C:\Users\g16\Desktop\anora` (not OneDrive; worked, see below) |

## Step by step

### 1. The clone

`git status` was clean after the clone even with `core.autocrlf=true`: `.gitattributes`
(`* text=auto eol=lf`) wins. `git ls-files --eol`: 132 files LF in index and working tree, 35
fixtures `-text`, one fixture CRLF on purpose (`tests/parity/pakistan/source/atlas_codebook.csv`,
`-text`, byte for byte as copied). **No workaround needed**; the `core.autocrlf false` advice in
SETUP.md was not needed here.

### 2. Python

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip        -> exit 0 (pip 25.0.1 -> 26.3)
.venv\Scripts\python -m pip install -e ".[geo,server,dev]" -> exit 0
```

Every package installed from a wheel; **no GDAL or compiler was needed** (geopandas 1.2.0,
pyogrio 0.13.0, pyproj 3.8.0, shapely 2.2.0, h3 4.5.1, numpy 2.5.5, pandas 3.1.2, scipy 1.18.1,
statsmodels 0.15.0, fastapi 0.165.0, uvicorn 0.55.0, pytest 9.2.0, ruff 0.17.6). This answers
SETUP.md's "not yet confirmed there".

### 3. The front end

```
cd web; npm ci          -> exit 0, with a warning
npm run build           -> exit 0 (tsc, then vite 8.4.0: 3,890 modules, built in 1.24 s)
```

`npm ci` warned:

```
npm warn EBADENGINE Unsupported engine {
npm warn EBADENGINE   package: '@mapbox/jsonlint-lines-primitives@2.0.3',
npm warn EBADENGINE   required: { node: '>= 22' },
npm warn EBADENGINE   current: { node: 'v20.20.2', npm: '10.8.2' }
```

and `11 vulnerabilities (3 moderate, 8 high)` from `npm audit` (not investigated, nothing
changed). The build works on Node 20.20.2, but a dependency declares Node 22 or newer: SETUP.md
now says so.

### 4. Tests and lint

```
.venv\Scripts\python -m pytest -q     -> exit 0: 964 passed, 4 skipped, 2 warnings in 694.33 s (11 min 34 s)
.venv\Scripts\ruff check src tests    -> exit 0: All checks passed!
```

The four skips need `ANORA_NETWORK=1` (`tests/unit/test_providers.py` 661, 670, 677, 685). On
the Mac the same suite gives 949 passed and 19 skipped: here R has `lmtest`, so the 15 R parity
tests that skip on the Mac **ran and passed**, and Stata (found at its known place, no
variable set) ran too. The two warnings are a Starlette deprecation (`httpx` in the test client)
and pyogrio writing a fixture without a CRS, on purpose (`test_local_refuses[no_crs]`). The
11 min 34 s overlapped the India build and the first browser check, so it is not a clean timing.

### 5. The two projects

```
.venv\Scripts\anora new projects/pak-ocha --country PAK                  -> exit 0
.venv\Scripts\anora frame build --project projects/pak-ocha              -> exit 0, 16.4 s
.venv\Scripts\anora new projects/ind-gadm --country IND --study-area-label "India (incl. disputed territories)"  -> exit 0
.venv\Scripts\anora frame build --project projects/ind-gadm              -> exit 0, 5 min 34 s
```

| | Expected (SETUP.md) | Measured here |
|---|---|---|
| Pakistan, OCHA COD-AB 2026-08-14 | 1 / 7 / 160 / 577 units, 22,977 hexagons, 7 checks pass | 1 / 7 / 160 / 577, 22,977 hexagons, 7 pass |
| India, GADM 4.1 | 6 / 41 / 676 / 2,347 units, 12,285 hexagons, 7 checks pass | 6 / 41 / 676 / 2,347, 12,285 hexagons, 7 pass |

Downloads: OCHA `pak_admin_boundaries.gdb.zip` (sha256 `bd5ca6d478e9…`), GADM
`gadm41_IND.gpkg` 51,994,624 bytes (sha256 `da586d57875c…`). HDX has no `cod-ab-ind`, so India
fell back to GADM as designed. The label was recorded as given; the app listed the six level-0
rows (IND, Z01, Z04, Z05, Z07, Z09) by their ids, all named "India" in the file, and said
nothing about what they are. India's slowest check was coverage, 194.9 s, run while pytest was
also running. "km²" and "°" printed correctly in PowerShell 7 with a UTF-8 console.

### 6. The map

`anora open --project projects/ind-gadm` served on port 8750 and Chrome opened the map: India
drawn at the state level, the header reads "India (incl. disputed territories)", "Study area:
all 6 parts of the boundary file", "7 checks: all pass", no console warnings or errors.

**Fault found:** with its output redirected (to a file or a pipe), `anora open` printed nothing,
so the port could not be read from it. The ready line was a plain `print`, block-buffered when
stdout is not a terminal; the CLI's own `say()` flushes. Fixed: `print(..., flush=True)` in
`src/anora/server/app.py`. Not Windows-specific.

### 7. Graphics: chrome://gpu and the hexagon timings

`chrome://gpu` in the installed Chrome 158.0.8127.37 (opened by Playwright's MCP browser, a
fresh profile, real GPU):

```
WebGL: Hardware accelerated          WebGPU: Hardware accelerated
GPU0  VENDOR=0x8086, DEVICE=0x7d51 [Intel(R) Arc(TM) 140T GPU (16GB)] DRIVER_VERSION=32.0.101.8132 *ACTIVE*
GL_RENDERER  ANGLE (Intel, Intel(R) Arc(TM) 140T GPU (16GB) (0x00007D51) Direct3D11 vs_5_0 ps_5_0, D3D11-32.0.101.8132)
```

`node tools/perf/gpu.cjs` (Playwright's Chromium 1228, headless), exit 0 after the fix below:

```
[] => ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)
["--use-angle=d3d11","--enable-gpu","--ignore-gpu-blocklist","--enable-unsafe-swiftshader=false"] => ANGLE (Intel, ... Direct3D11 ...)
["--use-gl=angle","--use-angle=d3d11","--enable-gpu","--ignore-gpu-blocklist"] => ANGLE (Intel, ... Direct3D11 ...)
```

So **this machine has hardware WebGL**, and the headless browser used by `verify.cjs` (no
flags) draws with SwiftShader, as on the Mac.

Measured with `tools/perf/measure.cjs` (1400 × 900, light) and the new `tools/perf/tap.cjs`
(phone 390 × 844 with touch; desktop 1400 × 900), against the running servers:

| | Real GPU (`GPU=1`, D3D11) | SwiftShader (no flags) |
|---|---|---|
| India, pan drag on hexagons, per frame | median 17, p90 17, max 17 ms (50 frames) | median 1,500, p90 1,567, max 2,850 ms (96 frames) |
| India, hover sweep on hexagons | median 17, max 17 ms per frame | not reached: the script's own 240 s limit ended it (exit 3) |
| Pakistan, hover at the map's middle (zoom 8), before and after a theme switch | 17 to 39 ms (6 readings) | 7,810 to 8,446 ms (12 readings) |
| India, phone: taps to select a hexagon | 3 taps zoom in, the 4th selects 51 ms after the tap | the 4th selects 6,576 ms after the tap; each zoom tap 5 to 10 s to idle |
| Pakistan, phone: the same | 4th selects after 49 ms | 4th selects after 10,214 ms |
| Desktop click on a hexagon, India / Pakistan | 64 / 60 ms | 762 / 404 ms |
| India, first frame idle on load | 1,590 ms | 3,951 ms |

Other numbers from the real-GPU run worth carrying to the front-end council: the first switch
to India's level 0 had one 1,419 ms long task; opening the hexagons, one 200 ms long task. The
script's last step ("unit card visible after 20018 ms") is not a measurement: its selector
waited out its 20 s limit, so the click did not open a card the way the script expects. Not
investigated.

### 8. Browser checks (`verify.cjs`)

```
cd tools\goldens; npm ci                 -> exit 0 (2 packages, 0 vulnerabilities)
npx playwright install chromium          -> exit 0 (Chromium 1228 already present)
$env:NODE_PATH = "$PWD\tools\goldens\node_modules"; $env:VERIFY_CONTEXT_LIMIT_MS = "480000"
node web\scripts\verify.cjs http://127.0.0.1:8761/ <shots> pak
node web\scripts\verify.cjs http://127.0.0.1:8750/ <shots> ind
```

| Run | Project | Exit | Result | Time | Conditions |
|---|---|---|---|---|---|
| 1 | Pakistan | 1 | 305 ok, 1 FAIL: phone-light "the grow button steps half,full,peek, want full,peek,half" | 12 min 31 s | pytest running alongside |
| 2 | Pakistan | 1 | 316 ok, 3 FAIL: the grow button (phone-light and phone-dark); desktop-dark "after a theme switch no hexagon answers the pointer at the middle of the map" | 12 min 25 s | nothing else running |
| 3 | India | 0 | 323 ok, all passed | 7 min 47 s | after the fix below |
| 3 | Pakistan | 0 | 319 ok, all passed | 11 min 19 s | after the fix below; council 3 seats driving the real-GPU browser alongside |

**The grow button: a fault in the check, not the app.** Probe (Playwright, phone context):
after the check's emulated drag on the sheet's handle, the next tap delivered `pointerdown`,
`pointerup` and `touchend` but **no `click`**, so the sheet did not move. Counts: with no drag
before it, 6 of 6 taps clicked; after the drag, 2 of 4 clicked with a 400 ms wait and 0 of 6
with a 2 s wait; after the same drag on the plain header (no handlers, no pointer capture) 1 of
6; taps on a level tab and on the find box after a drag lost their click too (2 of 6). When the
finger rests 150 ms before lifting, 12 of 12 taps clicked. The drag ended in motion, Chromium
started a fling, and the next tap anywhere only stopped it. The sheet comes to rest by the
release position, never the speed (`Panels.tsx` `nearestSnap`), so `touchDrag` in
`verify.cjs` now rests before lifting; no assertion changed. Whether a real phone swallows a tap
right after a fast flick of the handle (it carries `touch-action: none`) was not tested.

**The hexagon hover after a theme switch: software WebGL at the check's limit.** Probe, Pakistan,
1400 × 900, zoom 8, dark: the hover at the map's middle named the hexagon after 7,810 to
8,446 ms under SwiftShader, before the switch as much as after it (12 readings), and after 17 to
39 ms on the real GPU (6 readings). The check allows 8 s (`verify.cjs`, "given up to 8 s"), so
under SwiftShader it passes or fails by chance: it failed in 1 of 3 Pakistan runs and passed in
India's. The limit was not changed. Rauf decided (1 December 2026, in the chat): no
instanced-hexagon fallback; the app names software WebGL at the hexagons instead, and
`verify.cjs` runs on the real GPU where there is one (`VERIFY_SOFTWARE_GL=1` for SwiftShader).

## Faults fixed in the code

| Fault | Fix |
|---|---|
| `anora open` printed no ready line when its output was redirected | `flush=True` (`server/app.py`) |
| `tools/perf/*.cjs` hard-coded `--use-angle=metal` (six places), which does not exist on Windows | one list of flags, `tools/perf/gpu_args.cjs`: Metal on macOS, Direct3D 11 on Windows |
| `tools/perf/gpu.cjs` always exited 3: its 60 s kill timer was never cleared | cleared at the end |
| `verify.cjs` `touchDrag` lifted the finger in motion; Chromium flung, and the next tap lost its click | the finger rests 150 ms before lifting |
| No perf script timed a hexagon tap | `tools/perf/tap.cjs` (phone taps to a selection; desktop click) |

The Playwright MCP browser writes into `.playwright-mcp/` in the working folder: now in
`.gitignore`.

## Corrections to SETUP.md

- Node.js: 22 or newer, with the `EBADENGINE` warning seen on 20.20.2.
- The measured Windows results for steps 4 and 5.
- Stata and R were found without `ANORA_STATA` or `ANORA_RSCRIPT`; the Stata path is confirmed.
- The perf scripts pick their GPU flags by platform; headless Chromium is SwiftShader on both.
- Line endings, geo wheels: confirmed on this machine. The header no longer says nothing has run
  on Windows. `docs/BUILD_GUIDE.md` likewise.

## Not measured, or left as it is

- `find_rscript` picks the "newest" R by sorting folder names as text, so `R-4.10.0` would sort
  before `R-4.9.0`. With one R installed it finds the right one; not changed.
- `npm audit`'s 11 findings in `web/` were not looked at.
