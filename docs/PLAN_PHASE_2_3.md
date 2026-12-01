# Anora — plan for datasets, conjectures and local Stata/R runs (1 December 2026)

*Rauf, 1 December 2026: "build this as an app that can take in any countries files load them and
then work on connecting stata and R and then running conjectures ... a tool that people can load
their datasets onto, connect their tools and then work with." This is PLAN.md's Phases 2 and 3,
planned against the code as it is. Estimates are judgement, not measurements.*

## Where things stand

**Works end to end (CLI, server, browser).** Boundaries for any country: `anora new --provider
ocha|gadm|local`, then `frame build`, `rebuild`, `status`, `open`. The local provider is complete
(GeoPackage, shapefile, GeoJSON; per-level `path:id:name[:parent]`; hashed into sources.tsv;
reprojection noted; a file without a CRS refused) but reachable only from the CLI. The server is
read-only (GET only) and serves one project. The map shows levels, hexagons, cards, checks and
sources; no data layers.

**In the engine only, parity-tested on Pakistan.** `stats/` (run_spec, valid_spec, bh, design,
OLS/Poisson, HC1/classical/cluster, fragility, placebo, curve), `spatial/` (Conley, Moran),
`codegen/` (Stata, R, Python), `external.py` (find and run Stata, Rscript). The parsing of Stata/R
output and `entry_of` live in the parity tests. **No code builds a statistics Context from a
project; the only Context is `pk_context()` from the goldens.** That is the central missing piece.

**Still Pakistan-specific** (BUILD_GUIDE section 5 plus): `ctx.lahore` and `group_of`
(`context.py`, `robust.py`); Poisson allowed only for keys starting `n_` (`run.py`); `"province"`
in `curve.py`; the "Shrines and Welfare viewer" header and group names used as Stata identifiers
(codegen); `cos(30°)` in Conley's buckets and Moran's k-nearest distance.

**Conley fault (to fix before any country beyond about 38° latitude).** `spatial/conley.py`
buckets longitude with `cos(30°)`: a bucket is 1.1 × cutoff × cos(lat) / cos(30°) wide, narrower
than the cutoff where cos(lat) < 0.787, so pairs within the cutoff are silently left out there.
Pakistan and India lie below 38° N, so their results are unaffected.

**Missing.** All of Phase 2 (readers, matching, recipes, codebook, layers); the conjecture UI;
any write path from the app. DuckDB (in PLAN.md) is neither installed nor used.

## Slices, each usable on its own

| # | Slice | Hours |
|---|---|---|
| 1 | Load a table (CSV, `.dta`), match it to units (exact by code or name; fuzzy suggestions confirmed one by one; verdicts saved in `matches/<key>.tsv`), recipe and checks, a choropleth with a legend and a "no data" hatch | ~38 |
| 2 | `project_context(project)`; the generalisations behind optional Context fields (Pakistan path unchanged); a conjecture form, a result card, the analysis log with Benjamini–Hochberg, the generated Stata/R/Python | ~40 |
| 3 | Run the generated Stata, R or Python on this machine from the card, as a background job, and compare to 1e-6 | ~14 |
| 4 | Points from latitude and longitude, counted into units and hexagons | ~12 |
| 5 | Rasters (needs rasterio) | ~20 |
| 6 | Excel, `.rds` | ~4 |

Every slice: the whole suite passes (stata, rlang and slow included), ruff exits 0, a browser
check for the new flow; no tolerance or golden changes; new screens in new files.

Slice 1 adds the first write endpoints: each requires the server's own Origin and an `X-Anora`
header, a size limit, and a base-name-only filename. Slice 2's parity test builds Pakistan with
the local provider from the golden polygons and tables and must reproduce `runSpec` for every
district and tehsil specification (fragility's Lahore row aside).

## Decisions (asked in the chat, 1 December 2026)

1. Project store: Parquet layers plus text files (recipes, matches, log), no DuckDB. Recommended.
2. Formats: CSV and `.dta` first (no new dependency), then Excel (openpyxl), rasters (rasterio,
   brings GDAL), `.rds` last. Recommended.
3. Fragility in place of Lahore: drop the level-up unit holding the largest share of x1, skipped
   with a reason for negative or transformed x1; a unit named in `anora.toml` overrides.
   Recommended.
4. Projects created from the CLI for now; a start screen with "new project" (OCHA, GADM) later.
   Recommended.
5. Stata/R/Python runs: a button on the result card, background, one at a time, 300 s limit; also
   `anora run`. Recommended.
6. Identifiers in generated code: `[levels] keys` in anora.toml, defaulting to short slugs; the
   header says Anora for projects (goldens keep the old text). Recommended.
7. Uploaded datasets copied into `build/sources/` (gitignored), pinned in sources.tsv, never
   committed. Recommended.
8. Fuzzy matches: no bulk accept; one keystroke per row. Recommended.

## Risks

Parity drift in `context.py`, `robust.py`, `run.py` and codegen (run the whole suite every slice).
Matching is the product: same names under different parents, transliteration, splits and merges;
two rows on one unit is a FAIL, never summed. Hexagon-level runs take minutes. Write endpoints
open the local server to cross-site POSTs. Generated code carries the data inline, so sharing a
script shares the data. pandas and statsmodels are only indirect or dev dependencies today.
