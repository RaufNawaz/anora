"""Loading datasets onto the frame (Phase 2): read a file, put its values on units, and record the
import as a replayable recipe with its checks.

    table.py        read CSV (UTF-8), Stata .dta and Excel .xlsx; tell the kinds of file apart; copy
                    each file into build/sources/datasets/ and pin it in sources.tsv
    match.py        source keys -> units of one level: exact by code or by normalised name, ambiguous,
                    fuzzy suggestions (never accepted without a person), unmatched; saved verdicts replayed
    recipe.py       recipes/<key>.toml, matches/<key>.tsv, checks/<key>.csv, build/layers/<key>.parquet;
                    replay of every kind
    layers.py       what the kinds without a matching step share: the frame's units at every level and
                    its hexagons, intersection areas, the one layer each writes
    points.py       latitude/longitude points counted into every unit and hexagon (DHS displacement)
    raster.py       GeoTIFF zonal mean or sum with exact partial-pixel weighting
    interpolate.py  values on other polygons moved onto every unit and hexagon by area (modelled)
    lines.py        roads, rivers, borders: length density, distance to the nearest, share within B km
    crosswalk.py    older boundaries compared with the frame's, and tables keyed to them bridged onto it
    remove.py       an unused import discarded to build/discarded/ with Undo; a used one retired (decision 5)
"""
