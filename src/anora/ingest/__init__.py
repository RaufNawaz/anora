"""Loading datasets onto the frame (Phase 2, slice 1): read a table, match its keys to units, and
record the import as a replayable recipe with its checks.

    table.py   read CSV (UTF-8) and Stata .dta; copy the file into build/sources/datasets/ and pin it
               in sources.tsv
    match.py   source keys -> units of one level: exact by code or by normalised name, ambiguous,
               fuzzy suggestions (never accepted without a person), unmatched; saved verdicts replayed
    recipe.py  recipes/<key>.toml, matches/<key>.tsv, checks/<key>.csv, build/layers/<key>.parquet
"""
