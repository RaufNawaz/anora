# Anora — what to build next (2 December 2026)

*From two pieces of research done on 2 December 2026 at Rauf's request ("research what features
people would want and then add them"): what applied researchers ask of comparable tools (web
sources below), and what the old Shrines viewer did that Anora does not yet. Ranked by evidence
and value. Status as of the date above.*

| # | Feature | Evidence | Status |
|---|---|---|---|
| 1 | Unit matching reviewed one by one, unmatched listed, never dropped | TCI (tci.cornell.edu/?p=2398), IDinsight (idinsight.org/?p=2218), Statalist spmap threads | **built** (slice 1) |
| 2 | Replication package: AEA/REStud README, sources with licence and SHA-256, codebook, data, Stata/R/Python per analysis, the log | AEA Data Editor guidance; REStud README template; Social Science Data Editors' GIS guidance; Anselin on GeoDa's lack of scripting | in progress |
| 3 | Specification curve, same test at every unit, residual map and residuals vs fitted, plain-language warning flags, correlations, log export and re-run | PLAN.md Phase 3; old viewer `curveUI`, `maup`, `residMap`, verdict flags | engine in progress; screens next |
| 4 | Conley SEs at several user-visible cutoffs; Moran's I on residuals; spatial-noise placebo | fixest `vcov_conley` docs; Kelly (CEPR) on persistence; Conley and Kelly (2024) | **built** |
| 5 | Map export (SVG/PNG with legend and source line); links that carry the layer and mode; copy link | old viewer `mapSVG`, `viewHash`; geoplot (Jann) | next |
| 6 | Compare two (bivariate) and composite map modes; search over indicators; rank in the card | old viewer modes; PLAN.md Phase 3 | next |
| 7 | Points from latitude/longitude, with DHS displacement buffers (2 km urban, 5 km rural) | arxiv.org/pdf/1702.08349; IPA data security protocol (GPS is PII) | planned (slice 4) |
| 8 | Area-weighted interpolation between other boundaries, the units and the hexagons (flagged as modelled) | PySAL tobler; R areal | planned |
| 9 | Raster zonal statistics with partial-pixel weighting (night lights, population) | exactextractr; AidData GeoQuery; World Bank night-lights notes | needs rasterio (GDAL): Rauf's approval |
| 10 | Boundary years and lineage: bridge data across census years (district splits) | SHRUG (Novosad); IPUMS GEOLEV; NBER w32206; LTDB | large; to plan |
| 11 | Excel import | — | needs openpyxl: Rauf's approval |
| 12 | Spatial RD (distance to a border, segment fixed effects, an rdrobust hand-off) | Keele and Titiunik; Cattaneo, Titiunik and Yu (2026) | later |
| 13 | Re-run at several H3 resolutions (MAUP) | h3geo.org aggregation notes | later |

What researchers do not want (same sources): black boxes and clicking until a result looks good;
silent inference defaults (e.g. an automatic Conley cutoff); naive permutation placebos on
spatial data; cloud upload of sensitive data; dependence on remote servers or proprietary
licences for replication; bundling boundary files whose licence forbids redistribution.
