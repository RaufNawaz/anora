# Third-party notices

Data that Anora ships inside the app. (Python and JavaScript packages are listed with their own licences in
`uv.lock` and `web/package-lock.json`. GADM and OCHA boundaries are never shipped: a project fetches them from
their publisher, as its `sources.tsv` records.)

## Natural Earth (the bundled basemap)

- What: land, lakes, glaciers and ice shelves at 1:50m, Natural Earth 5.1.2, reduced to geometry only, in
  `web/public/basemap/` (served from `web/dist/basemap/`, and `anora/web/basemap/` in a release wheel).
- Source and pins (URL, SHA-256, version): `web/public/basemap/SOURCE.md`.
- Licence: public domain. "All versions of Natural Earth raster + vector map data found on this website are in the
  public domain. You may use the maps in any manner, including modifying the content and design, electronic
  dissemination, and offset printing." (https://www.naturalearthdata.com/about/terms-of-use/)
- Credit (not required): "Made with Natural Earth."
