# Phase 1 as built: what was verified, and what is open

*29 November 2026. Written by the reviewing session after re-running each task's tests and
checking the map in a browser. Measurements of the boundary sources are in
`boundary_sources.md`; of the real builds, in `india_frame.md`.*

## Verified

| What | How | Result |
|---|---|---|
| Unit tests | `.venv/bin/python -m pytest tests/unit -q` | 181 passed, 4 skipped (network tests, which need `ANORA_NETWORK=1`) |
| Lint | `.venv/bin/ruff check src tests` | exit 0 |
| Front end builds | `cd web && npm run build` (TypeScript strict) | exit 0 |
| The map on the real Pakistan project (OCHA; 1 / 7 / 160 / 577 units, 22,977 cells) | `anora open --project projects/pak-ocha --port 8761 --no-browser`, then `web/scripts/verify.cjs` in headless Chromium at 1400×900 and 390×844, light and dark | every step passed; no console errors; no sideways scroll |
| The map on the real India project (GADM, all six level-0 rows; 6 / 41 / 676 / 2,347 units, 12,285 cells) | the same, port 8762 | every step passed (116 checks); no console errors |
| Screenshots looked at | Pakistan tehsil card (desktop, light), Pakistan tehsil card (phone, dark), India hexagons (desktop, light) | drawn correctly; attribution present once |

Not verified: Firefox and WebKit; Windows; India at resolution 6 (85,897 cells) in the browser;
hover responsiveness measured in milliseconds; the map with the network unavailable on the real
projects (the agent tested that on the synthetic frame only).

## Measured on India (server on this Mac, first request, before caching)

| Request | Size, gzipped | Time |
|---|---|---|
| States geometry (41) | 231 KB | 1.5 s |
| Districts geometry (676) | 1.17 MB | 4.0 s |
| Taluks geometry (2,347) | 958 KB | 8.6 s |
| Frame checks | — | 99.8 s |

## Open items

1. **The distortion check measures over the bounding box; the spec says over the country.** For
   India the worst point (2.09 %, a warning) is a corner in the sea; inside the outline the
   worst is 1.66 %. To correct in `frame/checks.py`, with a test. Not a loosened tolerance: the
   threshold stays at 2 %.
2. **The coverage check is slow on India** (52–95 s; the checks endpoint took 100 s on first
   load). Run the checks at build time only and have the server read `checks/frame.csv`
   instead of recomputing.
3. **No country name in the frame.** `Frame` and `frame.json` drop
   `BoundarySet.country_name`; with several level-0 rows the header shows the ISO code. The name
   is in `anora.toml`; the server should read the project, not only the frame folder.
4. **Geometry is simplified on first request** (up to 8.6 s for India's taluks). Do it at build
   time and write it beside the frame.
5. **Spec section 9 and the Phase 1 guide disagree** on the API (`/project`, vector tiles
   against `/api/...`, GeoJSON). The guide was followed. The spec should be brought into line.
6. **`Frame` has no islands table and the crosswalk no level-0 column**; both are derived where
   needed. `model.py` should carry them.
7. **`anora new --provider local` cannot take a layer name**, and its version is always empty.
8. **The proposed ochre `#C8862A` has a contrast of 2.75 on the paper background**: usable as a
   line over a dark casing, not as text or as a mark on its own. Settle before the palette is
   treated as final (`design/gemini/00_style_block.md`).
9. **`npm audit`: 11 advisories (3 moderate, 8 high)**, all through `@deck.gl/geo-layers` →
   loaders.gl (`fflate`, `image-size`); the only fix offered is a downgrade. The app is local
   and loads its own data, but this is to resolve before anyone else installs it.
10. **Bundle 2.38 MB (677 KB gzipped)**, mostly MapLibre and deck.gl. Split the hexagon layer
    into its own chunk, loaded when "Hexagons" is first chosen.
11. **Countries crossing the antimeridian** are not handled by `laea_for`.
12. **Pakistan's grid is 22,977 cells; the Shrines foundation's is 22,982.** The foundation's
    outline file and site list are not in this repository, so the five are not accounted for
    cell by cell (`india_frame.md` gives the comparison that was possible).
13. **Nothing has been run on Windows.**
