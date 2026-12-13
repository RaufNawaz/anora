"""The frame: a country's (or study area's) administrative units at every level, an H3 hexagon grid over them and
the crosswalk between the two, built once from a boundary source and read by everything else.

    providers/      fetch the boundaries (gadm, ocha, local files) as a BoundarySet (model.py)
    build.py        BoundarySet -> Frame: units, grid (grid.py), crosswalk, neighbours (neighbours.py), in the
                    equal-area projection of projection.py
    io.py           write_frame and read_frame: build/frame/ (units.parquet, grid.parquet, frame.json, ...)
    checks.py       the seven frame checks (checks/frame.csv)
    display.py      each level's polygons simplified for the map (build/frame/display/)

`anora frame build` runs them in that order (anora.cli); the server and the analysis read what io.py wrote.
"""
