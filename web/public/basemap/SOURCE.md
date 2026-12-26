# The bundled basemap: source

Anora's default basemap (decision 11, PLAN_1_0 0.3) is drawn from three files in this folder, served by Anora itself
from `web/dist/basemap/` (a release wheel's `anora/web/basemap/`), so the map needs no network. They are built from
Natural Earth 5.1.2, 1:50m physical vectors, by `tools/basemap/build_basemap.py`, which checks each source file
against the SHA-256 below before use and keeps the geometry only (no names; coordinates rounded to 0.01 degree).

- Publisher: Natural Earth (naturalearthdata.com), with the support of NACIS.
- Version: Natural Earth 5.1.2, as the nvkelso/natural-earth-vector repository serves it at its `v5.1.2` tag (the
  publisher's own repository; naturalearthdata.com was not reachable when the files were pinned).
- Licence: public domain ("All versions of Natural Earth raster + vector map data found on this website are in the
  public domain", `LICENSE.md` at the same tag; https://www.naturalearthdata.com/about/terms-of-use/). No attribution
  is required; the map credits "Natural Earth" all the same.
- Pinned: 26 December 2026.

## Source files

| Source file | URL | SHA-256 |
|---|---|---|
| `ne_50m_land.geojson` | https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_50m_land.geojson | `e874b27a51d146452be360cafb3cc50c86001074a67d534113e6534682f9826b` |
| `ne_50m_lakes.geojson` | https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_50m_lakes.geojson | `d350b75978b26fe839b797c2c529b2fb8f47fb3983c03f4964e36d5df9378a52` |
| `ne_50m_glaciated_areas.geojson` | https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_50m_glaciated_areas.geojson | `c7a097b4b8e0d360dc82c90ab20c34b78aa5939a5ec8ab157c18945938e9c0a7` |
| `ne_50m_antarctic_ice_shelves_polys.geojson` | https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_50m_antarctic_ice_shelves_polys.geojson | `fedf866d20e20e37d037fa19968b6d3022fbe5323fd8728527b0f0ddb547e790` |

## Built files

| File | Built from | Bytes | SHA-256 |
|---|---|---|---|
| `land.geojson` | `ne_50m_land` | 903,988 | `533031690d0b91f8f7c7eae401332bd1431f5a68eb13b044cc68cd5bf45c4a28` |
| `lakes.geojson` | `ne_50m_lakes` | 272,708 | `84fd87a84de7f65e03c8812e104b38d52be3404df2aec66dfff4b7360781c316` |
| `ice.geojson` | `ne_50m_glaciated_areas` and `ne_50m_antarctic_ice_shelves_polys` | 294,764 | `4cde05f1e0b52f7062d4397bf69f97a9c0d2a556ef04e14a0af59b258f277c9e` |

Together 1,471,460 bytes. No country borders, place names or roads: the frame draws its own outline (which lines are
countries' borders is a position the app does not take), and names would need a font served with them.

To rebuild (the same inputs give the same bytes; `tests/unit/test_basemap.py` checks this table):

    python -I tools/basemap/build_basemap.py --cache <a new empty folder>
