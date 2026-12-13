# Anora — build guide for Phase 0

*26 November 2026. Written so that a person or a small model can do one task without knowing the
rest. `PLAN.md` says what Anora is; `docs/SPEC_PHASE_0_1.md` says how it is designed; this file
says exactly what to write, where the original is, and how to know it is right.*

## 0. The method: port, then compare with a recorded answer

Phase 0 is a port. The statistics already exist as JavaScript inside the Shrines research viewer,
verified against Stata and R. Anora rewrites them in Python **function by function** and checks
each one against the viewer's own output for the same input.

- **The original:** `tests/parity/pakistan/source/viewer_index.html`. Line numbers below refer to
  this file. It is hashed and never edited, so they do not move. Lines 8, 11, 14, 20, 25 and 1120
  are huge (inlined libraries and data): never print the whole file; read a line range.
- **The recorded answers ("goldens"):** `tests/parity/pakistan/golden/`, written by
  `tools/goldens/make_goldens.cjs`, which opens the viewer in a headless browser and calls its
  functions. Section 2 lists the files.
- **Parity first, generality second.** In Phase 0 a function must return what the viewer returns
  for Pakistan. Do not improve, simplify or generalise the algorithm, even where it looks odd.
  Pakistan-specific constants come from the `Context` (section 3), never from literals in the
  code, and that is the only generalisation allowed now.

### Rules for every task

1. Read the JavaScript in the stated line range before writing anything. Port it literally: same
   steps, same order, same constants.
2. Write only the files your task names. Do not edit another task's module, the goldens, the
   source folder, `tests/goldens.py`, `tests/parity/pk.py` or `src/anora/stats/context.py`. If
   one of those is wrong or missing something you need, stop and report it.
3. Return **the same keys the JavaScript returns**, as a Python `dict`, so a golden compares
   directly with `goldens.assert_close(got, want)`. Names of Python functions are the JavaScript
   names in snake_case (`fitOLS` → `fit_ols`, `cjData` → `cj_data`).
4. A matrix of regressors is a **list of columns**, each a `numpy.ndarray` of `float64` with one
   entry per unit, exactly as the JavaScript holds a list of `Float64Array`. Column 0 is the
   intercept.
5. **Never invent a number.** A missing value is `None`; an undefined result is `None` or an
   `{"error": ...}` dict, as the JavaScript returns it.
6. Never change a test's tolerance or expected value to make it pass. If a golden looks wrong,
   stop and report it.
7. Done means: `.venv/bin/python -m pytest tests/parity/test_<your module>.py -q` exits 0, and
   `.venv/bin/ruff check src tests` exits 0. Report the real exit codes.

### Tolerances

| Quantity | Must agree to |
|---|---|
| Coefficients, standard errors, fitted values, residuals, R², log-likelihood, Moran's I | relative 1e-9 |
| Counts (`n`, `k`, `nMiss`, `G`, `iter`), indices, ids, neighbour lists | exactly |
| Permutation p-values (correlations, Moran for Poisson, placebo) | exactly |
| p-values and critical values from distributions (t, normal, F, χ²) | absolute 1e-6 (the viewer's library, jStat, is itself only that accurate) |
| Text (messages, generated Stata and R code) | exactly, character for character |

### Traps when porting JavaScript to Python

- **Summation order.** `numpy.sum` and `numpy.dot` add in a different order from a JavaScript
  loop, so results differ in the last bits. That is inside 1e-9 for estimates. But a permutation
  p-value is a count of comparisons `|r*| >= |r|`, and a last-bit difference can flip one. Where
  exactness is required, write the loop in the JavaScript's order (plain Python floats, or
  NumPy element by element). Vectorise only where the test still passes.
- **32-bit integers.** `mulberry32` uses `|0`, `>>>` and `Math.imul`. Python integers do not
  overflow: mask with `& 0xFFFFFFFF` after every operation and reproduce `Math.imul` as
  `(a * b) & 0xFFFFFFFF` on unsigned values.
- **`!(x > 1e-10)`** is true when `x` is NaN. Keep the negated form; do not rewrite it as
  `x <= 1e-10`.
- **`ok(v)`** (line 1356) means "not null and not NaN". `0` is a value.
- **Sorting.** `[...].sort()` with no comparator sorts as strings. `sort((a, b) => a - b)` sorts
  numbers. JavaScript's sort is stable, as Python's is.
- **Numbers as text.** `String(x)` and template strings print the shortest form that round-trips:
  `1` not `1.0`, `1e-7` not `1e-07`, `1e+21` not `1e21`. `x.toPrecision(10)` keeps trailing
  zeros and switches to exponent form by its own rule. `x.toFixed(d)` and `x.toExponential(d)`
  round half away from zero on the decimal expansion. Each needs a small helper with its own
  tests; Python's `repr`, `%g` and `format` do not match in every case.
- **`Math.max(...[])`** is `-Infinity`; `Math.min(...[])` is `Infinity`.
- **Integer test.** `Number.isInteger(2.0)` is true.
- **Speed.** Hexagon tests have about 15,000 units and are marked `@pytest.mark.slow`. Get the
  district and tehsil goldens passing first with a literal port, then make the hexagon ones run
  in under five minutes each.

## 1. Setup

```bash
cd ~/code/anora
/opt/homebrew/bin/python3.12 -m venv .venv          # once
.venv/bin/pip install -e ".[dev]"                   # once
.venv/bin/python -m pytest -q                       # everything
.venv/bin/python -m pytest -q -m "not slow"         # without the hexagon goldens
.venv/bin/ruff check src tests
```

On Windows (PowerShell), the same with `py -3.12 -m venv .venv` and `.venv\Scripts\python.exe`
in place of `.venv/bin/python`.

There is no `uv` on this machine; use the virtual environment above. Stata is at
`/Applications/StataNow/StataMP.app/Contents/MacOS/stata-mp` (StataNow 19.5). R is `Rscript`
(4.6.1; `sandwich`, `fixest` and `jsonlite` installed; **`lmtest` is not installed**, and the
generated R code calls it).

Re-recording the goldens (only when `tools/goldens/specs.cjs` changes):

```bash
cd tools/goldens && npm install && npx playwright install chromium && cd ../..
node tools/goldens/make_goldens.cjs
```

### Two machines: macOS now, Windows later

Rauf, 26 November 2026: the project will also be worked on from his G16, a Windows laptop (the
machine the Shrines pipeline was rebuilt on in October 2026). Everything must run on both. The
rules below are that machine's lessons from `GIS_FOUNDATION.md`, turned into requirements:

- **Paths.** Build every path with `pathlib.Path`; never join with `/` in a string, never
  assume `~/code/anora`, `/tmp` or `/Applications`. Tests find files relative to their own
  location.
- **Text files.** Every `open()` and `read_text()`/`write_text()` names `encoding="utf-8"`.
  Every file written passes `newline=""` or `newline="\n"`: pandas and Python write CRLF on
  Windows otherwise, which changed 43 tracked CSVs in the Shrines repository. `.gitattributes`
  keeps the repository at LF and leaves the fixtures untouched byte for byte.
- **External programs are found, not assumed.** Stata, Rscript and Node are located by an
  environment variable first (`ANORA_STATA`, `ANORA_RSCRIPT`), then the known install places on
  each system (macOS: `/Applications/StataNow/StataMP.app/Contents/MacOS/stata-mp`; Windows:
  `C:\Program Files\StataNow19\StataMP-64.exe`), then `PATH`. A test that cannot find one
  skips and says which program it looked for.
- **Stata in batch mode differs by system**: `stata-mp -b do file.do` on macOS,
  `StataMP-64.exe /e do file.do` on Windows; both write `file.log` beside the working
  directory. On the Windows machine, Stata started from a sandboxed Git Bash hung with no log;
  start it as a direct subprocess, with a time limit that stops the process tree.
- **No shell scripts in the build.** Anything the project needs to run is a Python entry point
  or an `anora` command, not `bash`. The virtual environment's interpreter is
  `.venv/bin/python` on macOS and `.venv\Scripts\python.exe` on Windows.
- **Gzip output is not byte-identical across systems** (the header carries an OS code). Golden
  files are compared by content after decompression, never by hash, and are not re-recorded
  merely because a different machine would write different bytes.
- **Certificates.** Python on the Windows machine could not verify one data host that
  Windows' own `curl.exe` could. Downloaders report the failing host and accept a file placed
  by hand, verified by its SHA-256.

First run on the G16: 1 December 2026, the whole test suite passed (964 passed, 4 skipped,
Stata and R included); see `docs/findings/windows_first_run.md`.

## 2. The golden files

Load any of them with `goldens.load("<name>")` (`tests/goldens.py`); it turns the strings
`"NaN"`, `"Infinity"`, `"-Infinity"` back into floats.

| File | Contents |
|---|---|
| `meta.json` | constants (`MIN_DF`, `CUTS`, `KM`, `LAHORE`, `EXPO`, `GROUPS`, `FE_AT`, `PLACEBO_R`, `SC_MAX_C`), unit counts, and every variable with the units it exists at |
| `tables/<unit>.json.gz` | `ids`, `names`, `columns[key]` = one value per unit (`None` when missing). Units: `province` 7, `district` 160, `tehsil` 577, `hex` 19,197 |
| `geometry/<unit>.json.gz` | `contiguity` (neighbour indices per unit), `centroids` (`[lon, lat]`), `dist`, `prov` (the district and province id holding each unit) |
| `geometry/<unit>_polygons.json.gz` | the GeoJSON geometry of each unit (not for `hex`) |
| `primitives.json` | small fixed inputs with outputs: `mulberry32`, `shuffle`, `ranks`, `pctRanks`, `spearman`, `lsq`, `fitOLS`, `fitOLS_clustered`, `fitPoisson`, `fitPoisson_offset`, `invSmall`, the distribution functions on a grid, `stataName` |
| `specs/index.json` | the 24 recorded specifications: name, unit, model, whether refused, `n`, `k` |
| `specs/<name>.json.gz` | for one specification: `spec`, `validSpec` (a message, or `None` when valid), `cjData`, `fit`, `runSpec`, `hidden` (residuals, fitted, y), `neighbours`, `entry`, `stataCode`, `rCode`, `stataRequest`, `hypKeys` |
| `bh.json` | Benjamini–Hochberg across every recorded entry, in order |
| `curve.json` | the specification curve of `ols_tehsil_two_x`: the 48 specs and each one's `quickFit` |

The 24 specifications (`tools/goldens/specs.cjs`): 13 OLS (HC1, classical, clustered by province
and by district, fixed effects by province and by district, k-nearest-neighbour weights, two
explanatory variables, the few-degrees-of-freedom case at province level, two at hexagon level,
asinh transforms, a composite outcome), 5 Poisson (with and without exposure, fixed effects with
the separation rule, clustered, hexagon), and 6 refusals.

Also in `source/`: `cj_results.json`, the viewer's own exported log from its browser test (41
checks passed on 26 November 2026), and `check_conjecture_reference.py`, the Shrines project's
independent re-computation, which reports MATCH against that log.

## 3. The Context

`src/anora/stats/context.py` is written and must not be changed by a task. Where the JavaScript
reads a page-wide global, the Python takes `ctx: Context` as its first argument:

| JavaScript | Python |
|---|---|
| `feats(u)`, `fs[i].p[key]`, `fs[i].id`, `fs[i].name` | `ctx.tables[u]`, `.value(key, i)` or `.columns[key][i]`, `.ids[i]`, `.names[i]` |
| `cjHas(key, u)`, `cjLab(key)`, `CJV[key]` | `ctx.has(key, u)`, `ctx.label(key)`, `ctx.variables[key]` |
| `IND[key].good` | `ctx.variables[key].good` |
| `contiguity(u)`, `coordsOf(u)` | `ctx.geometry[u].contiguity`, `.centroids` |
| `adminOf(u).dist`, `.prov`, `groupOf(g, u)` | `ctx.geometry[u].dist`, `.prov`, `ctx.group_of(g, u)` |
| `UNITS`, `UNIT1[u]`, `UNITN[u]` | `ctx.units`, `ctx.unit1[u]`, `ctx.unitn[u]` |
| `GROUPS`, `FE_AT`, `EXPO`, `CUTS`, `cutsFor(u)` | `ctx.groups`, `ctx.fe_at`, `ctx.expo`, `ctx.cuts`, `ctx.cuts_for(u)` |
| `MIN_DF`, `PLACEBO_R`, `SC_MAX_C`, `LAHORE`, `KM` | `ctx.min_df`, `ctx.placebo_r`, `ctx.sc_max_c`, `ctx.lahore`, `ctx.km` |

In tests: `from pk import pk_context; ctx = pk_context()`.

**Not ported in Phase 0:** the "places filter" (`spec.places`, `ensurePlaces`, `PF_KEYS`). It
counts shrine records from several sources and is specific to the Shrines project. Every golden
has `places: null`. `valid_spec` returns `"the places filter is not supported"` when
`spec["places"]` is not `None`.

## 4. The tasks

Each task: the module to write, the JavaScript to port (line range in `viewer_index.html`), the
functions, the goldens that judge it, and what it may import. A task imports only modules of
tasks listed under "needs"; until those exist, its tests feed it the golden's recorded inputs,
so tasks can be done in parallel.

### A. Linear algebra, models, distributions, random numbers

| | |
|---|---|
| Files | `src/anora/stats/linalg.py`, `models.py`, `dist.py`, `rng.py`; `tests/parity/test_linalg.py`, `test_models.py`, `test_dist.py`, `test_rng.py` |
| Port | `linalg.py`: lines 3225–3364 (`qrFactor`, `upperInv`, `norm1`, `mm`, `lsq`, `sandwich`, `clusterSandwich`, `invSmall`). `models.py`: 3365–3511 (`fitOLS`, `logFact`, `fitPoisson`). `dist.py`: 3514–3522 (`pval`, `crit`) plus `chi2_sf(x, k)` and `f_sf(x, d1, d2)`, using `scipy.stats`; `df = math.inf` means the normal. `rng.py`: 3523–3540 (`mulberry32`, `shuffle`) |
| Goldens | `primitives.json` (every entry named above); and for every specification that was not refused, `specs/<name>` : call `fit_ols(X, y, n, cl)` or `fit_poisson(X, y, off, n, cl)` on the recorded `cjData.X`, `.y`, `.off`, `.cl`, `.n` and compare with `fit` |
| Needs | nothing |
| Notes | `fit["fitted"]`, `["resid"]` are arrays; `lsq` returns `{"error": "collinear", "col": j}` on failure, `fit_poisson` `{"error": "diverged"}`. `rng.mulberry32(seed)` returns a function of no arguments; `shuffle(p, rnd)` shuffles a list in place. The first 50 numbers and the shuffled list must match exactly |

### B. Correlations and the design matrix

| | |
|---|---|
| Files | `src/anora/stats/corr.py`, `design.py`; `tests/parity/test_corr.py`, `test_design.py` |
| Port | `corr.py`: 1397–1440 (`ranks`, `pctRanks`, `spearman`, `rankOf`), 3541–3598 (`corrPerm`). `design.py`: 1494–1506 (`compositeOf`), 3026–3051 (`ensureComposite`, `goodParts`), 3052–3061 (`termName`), 3083–3093 (`groupOk`, `clusterOf`, `codes`), 3019–3020 (`tfFn`), 3094–3223 (`cjData`), and `fmt` at 1357–1377 for the number inside one error message |
| Goldens | `primitives.json` (`ranks`, `pctRanks`, `spearman`); `specs/<name>`: `cj_data(ctx, spec, spec["unit"])` against `cjData` for every specification with `validSpec` of `None` (including the two whose `cjData` is `{"error": ...}`: the message must be equal); `corr_perm(y, X[1:1+nx+nc], spec["perms"], spec["seed"])` against `runSpec.corr` (drop the `key` and `tf` the caller adds) |
| Needs | `rng.py` from A for `corr_perm` (if A is not finished, write the test and mark it `xfail` with the reason; do not write your own generator) |
| Notes | `cj_data` returns the JavaScript's keys except `fs`; `idx`, `cl` as integer arrays; add `"ids"` is **not** part of it (the golden's `ids` is extra, for reading). `ensure_composite(ctx, parts, u)` writes the column `composite` into `ctx.tables[u].columns` and registers `ctx.variables["composite"]`, as the JavaScript mutates `f.p.composite` and `CJV.composite` |

### C. Geometry and Conley standard errors

| | |
|---|---|
| Files | `src/anora/spatial/geometry.py`, `conley.py`; `tests/parity/test_geometry.py`, `test_conley.py` |
| Port | `geometry.py`: 1280–1313 (`bboxOf`, `inRing`, `inPoly`, `inGeom`), 1338–1350 (`featAt`), 3599–3628 (`contiguity`), 3629–3658 (`centroidOf`), 3659–3680 (`adminOf`). `conley.py`: 3682–3759 (`KM`, `conley`) |
| Goldens | `geometry/<unit>.json.gz`: from `geometry/<unit>_polygons.json.gz` reproduce `contiguity` and `centroids` for province, district and tehsil, and `dist`/`prov` from the ids; for `hex`, from the ids in `tables/hex.json.gz` reproduce `contiguity` (`h3.grid_disk(cell, 1)`), `centroids` (`h3.cell_to_latlng`, returned as `[lon, lat]`) and `dist`/`prov` (the tehsil, else the district, containing the centre). `conley`: for each non-refused specification, `conley(fit.XtXi, cjData.X, score, C, n, ctx.cuts_for(u), fac)` must give the `seK` of every term in `runSpec.terms` (`seK[c] = sqrt(V_c[j][j])`, or `None` when the JavaScript returned `null` for that cutoff). `score`, `C` and `fac` are built as lines 4219–4223 build them |
| Needs | nothing (`h3` is a dependency) |
| Notes | functions take plain data, not a `Context`: `contiguity_polygons(geoms)`, `contiguity_hex(ids)`, `centroid_polygon(geom)`, `centroid_hex(id)`, `admin_of(unit, ids, ...)`. The viewer used h3-js 4.1.0; the Python `h3` 4.x gives the same cells. `featAt` returns the first unit whose polygon contains the point, in table order |

### D. Moran's I and neighbours

| | |
|---|---|
| Files | `src/anora/spatial/moran.py`; `tests/parity/test_moran.py` |
| Port | 3760–3925 (`neighbours`, `lagCols`, `moranOf`, and the helpers between them) |
| Goldens | `specs/<name>.neighbours` from `neighbours(ctx, spec, u, idx)`; `runSpec.moran` from `moran_of(ctx, spec, u, idx, e, X)` with `e = hidden.resid` and `X = {"cols": cjData.X, "XtXi": fit.XtXi}` for OLS, `None` for Poisson. For `ols_province_few_df`, `runSpec.moran` has `z` and `p` set to `None` by the caller (line 4300): compare the other keys |
| Needs | `rng.py`, `dist.py` from A |

### E. Fragility and the spatial-noise placebo

| | |
|---|---|
| Files | `src/anora/stats/robust.py`; `tests/parity/test_robust.py` |
| Port | 3926–4054 (`MIN_DF`, `refit`, `fragility`), 4052–4195 (`PLACEBO_R`, `placebo` and its helpers) |
| Goldens | `runSpec.frag` from `fragility(ctx, u, d, F, pois, cls)`; each `x` term's `placebo` in `runSpec.terms` from `placebo(ctx, spec, u, d, F, pois, cls)` (it returns one entry per explanatory variable). `d` is the recorded `cjData` (with arrays restored) and `F` the recorded `fit` |
| Needs | `linalg.py`, `models.py`, `rng.py`, `dist.py` from A; `conley.py` from C; `moran.py` from D if the JavaScript calls into it |
| Notes | the placebo's p-values are counts over seeded draws and must match exactly |

### F. Running a specification, validation, the log's multiple-testing adjustment, the curve

| | |
|---|---|
| Files | `src/anora/stats/run.py`, `curve.py`; `tests/parity/test_run.py`, `test_curve.py` |
| Port | `run.py`: 4196–4314 (`runSpec`), 4843–4897 (`validSpec`), 4450–4467 (`hypKey`, `headP`), 4470–4496 (`bh`). `curve.py`: 6027–6108 (`SC_TF`, `curveSpecs`, `sdOf`, `quickFit`) |
| Goldens | `valid_spec(ctx, spec)` against `validSpec` for all 24; `run_spec(ctx, spec, u, True)` against `runSpec` for all 24 (the whole dict); `hyp_key(e, t)` against `hypKeys` as exact strings; `bh(entries)` against `bh.json`; `curve_specs` and `quick_fit` against `curve.json` |
| Needs | A, B, C, D, E |
| Notes | `hyp_key` is `JSON.stringify` of a list: `json.dumps(x, separators=(",", ":"), ensure_ascii=False)`. `run_spec` also returns the hidden arrays under the key `"_"` (`idx`, `resid`, `fitted`, `y`). `bh(log)` returns `{"m", "runs", "hidden", "adjusted": {hyp_key: value}}` |

### G. Stata and R code

| | |
|---|---|
| Files | `src/anora/stats/jsnum.py` (first written as `codegen/jsnum.py`), `src/anora/codegen/data.py`, `stata.py`, `r.py`; `tests/parity/test_jsnum.py`, `test_codegen_text.py` |
| Port | `jsnum.py`: helpers reproducing JavaScript's `String(number)`, `toPrecision`, `toFixed`, `toExponential` (see the traps). `data.py`: 6356–6432 (`testData`, `stataName`, `viewerResult`; the viewer's `stataRequest` and `stataDataCsv`, its Stata service's request, were ported and later removed as unused). `stata.py`: 6434–6511 (`stataCode`). `r.py`: 6512–6593 (`rCode`) |
| Goldens | `stata_code(ctx, entry)` equals `stataCode` and `r_code(ctx, entry)` equals `rCode`, character for character, for every non-refused specification; `stata_name` against `primitives.json`. The goldens still hold `stataRequest`, which no test reads since `stata_request` was removed |
| Needs | nothing: it reads the recorded `entry`, which already holds the estimates |
| Notes | the first comment line of the generated code says "Shrines and Welfare viewer"; keep the text identical in Phase 0. Renaming it to Anora is a later, deliberate change |

### H. Python code generation, and running all three

| | |
|---|---|
| Files | `src/anora/codegen/python.py`; `tests/parity/test_codegen_run.py` |
| Write (new, no JavaScript original) | `python_code(ctx, entry) -> str`: a script that needs only `pandas`, `numpy` and `statsmodels`, carries its own data inline as the Stata and R code do, fits the model, prints each named term's coefficient and standard error to 17 significant figures (`name b se`), and ends with the same "viewer's estimates" comment block. Standard errors must equal Stata's: HC1; classical; clustered with Stata's small-sample factor (OLS: `G/(G-1) * (n-1)/(n-k)`; Poisson: `G/(G-1)`); Poisson robust is HC0 times `n/(n-1)`. Fixed effects as dummies with the lowest group as base. The Poisson separation rule drops the same units the viewer drops |
| Tests | for the non-refused, non-hexagon specifications: run the generated Python, Stata and R, parse the coefficients and standard errors each prints, and compare with `runSpec.terms` (`b`, and `seR` or `seC` by `spec.se`) to relative 1e-6. Stata and R tests are marked `stata` and `rlang` and **skip with a stated reason** when the program or a package is missing; they never pass silently |
| Needs | G |

## 5. After parity

Not part of Phase 0, and each is a deliberate change with its own goldens:

1. The generic fragility rule (drop the unit holding the largest share of the explanatory
   variable) in place of `ctx.lahore`.
2. Fixed effects and clusters at any level above the unit, in place of province and district.
3. Level names from the project in every message and in generated code.
4. Renaming the generated code's header from the Shrines viewer to Anora.
