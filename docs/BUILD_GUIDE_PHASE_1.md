# Anora — build guide for Phase 1: bring up any country

*26 November 2026. The design is `docs/SPEC_PHASE_0_1.md` sections 3, 4 and 9. This file breaks it
into tasks. The rules at the top of `docs/BUILD_GUIDE.md` apply here too, above all "Two machines"
(macOS and Windows: `pathlib`, `encoding="utf-8"`, `newline="\n"`, no shell scripts, nothing
assumed about where programs or folders are).*

Phase 1 is new code, not a port: there is no recorded answer to match. So each task states its
own checks, and three rules replace the goldens:

1. **Never invent a number or a fact about a data source.** Unit counts, licences, versions and
   file names are read from the files and written down. Where this guide says "to measure", the
   task measures and records.
2. **Hard checks fail loudly.** A frame that breaks a check in section 4.5 of the spec is not
   written as if it were fine; the command exits non-zero and names the check.
3. **Tests do not need the network.** Unit tests build small synthetic boundary files. Tests
   that download are marked `@pytest.mark.network` and are skipped unless `ANORA_NETWORK=1`.

## Measured on 26 November 2026

| Fact | Value | How |
|---|---|---|
| GADM 4.1 India | `https://geodata.ucdavis.edu/gadm/gadm4.1/gpkg/gadm41_IND.gpkg`, 51,994,624 bytes, last modified 18 July 2022 | HTTP HEAD |
| GADM 4.1 Pakistan | `…/gadm41_PAK.gpkg`, 7,692,288 bytes, last modified 18 July 2022 | HTTP HEAD |
| OCHA COD-AB Pakistan | HDX dataset `cod-ab-pak`, "Pakistan - Subnational Administrative Boundaries"; licence CC BY-IGO; source World Food Programme SDI; data dated 2022-09-09 to 2024-09-27; record updated 2026-08-14; resources: geodatabase, shapefile, GeoJSON (zip) and an XLSX | HDX API `package_show` |
| OCHA COD-AB India | **no dataset with the id `cod-ab-ind`** | HDX API `package_show` returned "Not found". Not checked: whether India has one under another id |

Not measured: the layers and unit counts inside any of these files, GADM's licence wording, how
either source draws Kashmir, and whether the OCHA Pakistan release equals the `pkmapr` 1.4.0
files the Shrines atlas was built on.

## The shared shapes

`src/anora/frame/model.py` is written and is not changed by a task: `SourceFile`,
`BoundaryLevel`, `BoundarySet`, `Provider`, `ProviderUnavailable`, `Frame`. Read it first.

## Tasks

### P1. Boundary providers

| | |
|---|---|
| Files | `src/anora/fetch.py`, `src/anora/frame/providers/gadm.py`, `ocha.py`, `local.py`, `__init__.py` (a `get_provider(name)` and `choose_provider(country)`); `tests/unit/test_fetch.py`, `test_providers.py`; `docs/findings/boundary_sources.md` |
| `fetch.py` | `download(url, dest, *, expected_sha256=None) -> SourceFile fields`: streams to a temporary file, hashes, moves into place, writes `<dest>.sha256`. Re-uses a file already at `dest` whose hash matches the sidecar. On a certificate or network failure it raises an error naming the host and saying the file may be placed at `dest` by hand. `requests` with a timeout; no silent retries beyond two |
| `gadm.py` | downloads `gadm41_<ISO3>.gpkg`; each layer `ADM_ADM_<n>` is level n; `unit_id` is `GID_<n>`, `name` is `NAME_<n>` (level 0: `COUNTRY`), `parent_id` is `GID_<n-1>`; level names from `ENGTYPE_<n>` (the most common value in the layer, lower-cased; plural by a small documented rule), `"country"` for level 0. `redistributable=False`. **To measure and record:** the real layer and column names (the ones above are from memory of GADM 4.1 and must be confirmed against the file), the licence text at gadm.org, units per level for India and Pakistan, and what the files contain for Kashmir |
| `ocha.py` | finds the HDX dataset `cod-ab-<iso3 lower>` through the CKAN API, picks the geodatabase or shapefile resource, reads each `adm<n>` layer; `unit_id` is the P-code column, `name` the English name column; licence and dates from the dataset record. `describe()` returns `available: False` with the API's answer when there is no dataset. **To measure and record:** layer and column names for Pakistan, units per level, and how they compare with 7 provinces / 160 districts / 577 tehsils in the Shrines atlas |
| `local.py` | builds a `BoundarySet` from files the user names, with a mapping per level: path, layer, id column, name column, parent-id column (or "derive the parent by containment") |
| `choose_provider` | with no provider named: OCHA when `describe()` says available, else GADM; returns the choice and a sentence saying why (spec 4.4). An explicit `ocha` for a country without one raises `ProviderUnavailable`; it never falls back silently |
| Every provider | validates before returning: columns exactly as `BoundaryLevel` says, ids unique within a level, every `parent_id` present one level up, geometry valid (repairs with `make_valid` are counted and reported in `notes`, never silent), CRS EPSG:4326 |
| Tests | synthetic two-level GeoPackage and shapefile written in a temp folder: `local` reads them; a fake GADM-shaped and OCHA-shaped file exercise the column mapping; `download` re-uses a cached file and refuses a hash mismatch (use a local `file://`-free approach: monkeypatch the HTTP call). Network tests (marked): India from GADM, Pakistan from OCHA and from GADM |
| Findings | `docs/findings/boundary_sources.md`: everything measured above, with the command or code that produced each number |

### P2. The frame builder and its checks

| | |
|---|---|
| Files | `src/anora/frame/projection.py`, `grid.py`, `neighbours.py`, `build.py`, `checks.py`, `io.py`; `tests/unit/test_frame.py` |
| `projection.py` | `laea_for(outline) -> str`: `+proj=laea +lat_0=<lat> +lon_0=<lon> +datum=WGS84 +units=m +no_defs`, centred on the outline's centroid rounded to whole degrees (Pakistan's hand-set string in the Shrines pipeline is `+lat_0=30 +lon_0=69`; say in the test what this function gives for it). `distortion(outline, crs) -> dict`: the worst linear scale error over the outline's bounding box |
| `grid.py` | port of `build_h3_grid` in the Shrines `pipeline/gis/build_foundation.py` (quoted in full in `docs/findings/shrines_build_foundation.py.txt`): cells whose centre falls inside the outline (`h3.geo_to_cells` per polygon), plus any extra cells passed in; `h3_parent`, `area_km2`, centroid in the frame's projection. `default_resolution(area_km2, cap)`: the finest resolution whose expected cell count is under `cap` |
| crosswalk | each cell's centre → the finest level's unit containing it; cells in none take the nearest unit (in the projection) with `assigned_by_nearest = 1`; coarser levels follow from `parent_id` |
| `neighbours.py` | contiguity at every level: two units are neighbours when their boundaries share at least one point (touch or overlap), found with a spatial index; holes count, so an enclosed unit has its encloser as a neighbour. Units with no neighbour are islands and are listed, not dropped |
| `build.py` | `build_frame(boundaries: BoundarySet, h3_res: int or None, cap: int) -> Frame`: one `units` table of all levels with `area_km2`, `cx_m`, `cy_m` (a representative point), then grid, crosswalk, neighbours |
| `checks.py` | the seven checks of spec 4.5, each returning `{"check", "measured", "reference", "result"}` with result `pass`, `warn` or `FAIL`; `run_checks(frame) -> list`; `any_failed(rows)` |
| `io.py` | `write_frame(frame, dir)` → `units.parquet`, `grid.parquet` (GeoParquet), `crosswalk.parquet`, `neighbours.parquet`, `frame.json` (country, provider, version, crs, resolutions, level names, counts); `read_frame(dir) -> Frame`; round-trip tested |
| Tests | a synthetic country: a 2×2 block of squares in two "provinces", one with a hole holding a fifth unit, one island. Assert: parents, areas (against the known square areas, within the projection's error), the enclosed unit's neighbour, the island listed, every cell mapped once, the round trip equal, each check passing; then break the input four ways (overlap, gap, orphan parent, duplicate id) and assert the right check FAILs |

### P3. Projects and the command line

| | |
|---|---|
| Files | `src/anora/project.py`, `src/anora/cli.py` (entry point `anora` in `pyproject.toml` is added by the reviewer, not the task), `tests/unit/test_project.py`, `test_cli.py`; `docs/findings/india_frame.md` |
| `project.py` | a project folder as spec section 3: `anora.toml` (country, provider, version, crs, h3 resolution, level names), `sources.tsv`, `checks/frame.csv`, `.gitignore` containing `build/`; `build/sources/`, `build/frame/`. Reading and writing are plain functions; TSV and CSV written with LF |
| `cli.py` | `anora new <folder> --country ISO3 [--provider gadm|ocha|local] [--h3 N]`, `anora frame build`, `anora frame check`, `anora rebuild`, `anora status`. `argparse`, no new dependency. Every command prints what it did and exits non-zero on a FAIL. `anora new` prints each available provider's levels and counts and which one it chose and why |
| Needs | P1, P2 |
| Tests | the whole flow on the synthetic country through the `local` provider, in a temp folder, no network |
| Measure | build India from GADM and Pakistan from OCHA for real; record in `docs/findings/india_frame.md`: units per level, cells at resolutions 5, 6 and 7, build time per step, size of each file, every check's result. Do not commit `build/` |

### P4. The server and the map

| | |
|---|---|
| Files | `src/anora/server/app.py`; `web/` (Vite + React + TypeScript + MapLibre GL + deck.gl); `tests/unit/test_server.py` |
| Server | FastAPI on 127.0.0.1 only. `GET /api/project`, `GET /api/levels/{level}/units` (attributes, no geometry), `GET /api/levels/{level}/geometry` (GeoJSON, simplified in the projection to a tolerance chosen per level so a level is at most a few MB, coordinates rounded to 5 decimals), `GET /api/grid` (cell ids and their unit ids, no geometry: the browser draws hexagons from ids), `GET /api/units/{id}` (the card: hierarchy, area, children, neighbours), `GET /api/checks`. Serves the built `web/dist` |
| Front end | level switcher including hexagons; outlines drawn by MapLibre, hexagons by deck.gl's `H3HexagonLayer`; hover highlight and tooltip; click opens a card with the hierarchy, area and the units inside; a checks panel listing every frame check with its measured value; the address holds level, centre and zoom. Works at 390 px wide with no sideways scroll; keyboard reachable; honours `prefers-reduced-motion`. A basemap needs a tile source: use a free style that needs no key, and state which |
| Needs | P2 for `read_frame`; develops against the synthetic country, then India |
| Tests | server endpoints on the synthetic frame with FastAPI's test client; `npm run build` exits 0 |

## Order

P1 and P2 in parallel (they share only `model.py`). Then P3 and P4 in parallel.
