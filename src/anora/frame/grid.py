"""The H3 hexagon grid: which cells make up a country, and the resolution chosen by default.

Generalises `build_h3_grid` in the Shrines pipeline (`docs/findings/shrines_build_foundation.py.txt`):
cells whose centre falls inside the outline, plus any extra cells the caller passes (cells holding
a point whose centre falls just outside the outline). Two deliberate differences: the parent
resolution is a parameter, not a constant, and a cell's area is measured in the frame's
equal-area projection (model.py: areas are never computed elsewhere) instead of with
`h3.cell_area` on H3's sphere.
"""
from __future__ import annotations

from collections.abc import Iterable

import geopandas as gpd
import h3
import pandas as pd
from shapely.geometry import Polygon, mapping
from shapely.geometry.base import BaseGeometry

MIN_DEFAULT_RES = 3       # never coarser than this by default (about 12,400 km2 a cell)
MAX_DEFAULT_RES = 7       # never finer than this by default (about 5.2 km2 a cell)
DEFAULT_CELL_CAP = 60000  # provisional: see default_resolution

GRID_COLUMNS = ["h3_id", "h3_parent", "area_km2", "cx_m", "cy_m", "geometry"]


def expected_cells(area_km2: float, res: int) -> float:
    """Expected number of cells covering `area_km2`: the area over H3's mean cell area at `res`."""
    return float(area_km2) / h3.average_hexagon_area(res, unit="km^2")


def default_resolution(area_km2: float, cap: int = DEFAULT_CELL_CAP) -> int:
    """The finest H3 resolution, between 3 and 7, whose expected cell count is under `cap`.

    The expected count is the country's area over `h3.average_hexagon_area` at that resolution.
    When even resolution 3 would exceed the cap, 3 is returned (the coarsest allowed).

    The cap of 60,000 is provisional: spec 4.3 and 9 set it once the front end's limits
    (drawing and hovering hexagons) are measured on India. Change DEFAULT_CELL_CAP then.
    """
    if not area_km2 > 0:
        raise ValueError(f"area_km2 must be positive, got {area_km2!r}")
    for res in range(MAX_DEFAULT_RES, MIN_DEFAULT_RES - 1, -1):
        if expected_cells(area_km2, res) < cap:
            return res
    return MIN_DEFAULT_RES


def cells_in_outline(outline: BaseGeometry, res: int) -> set[str]:
    """Cells whose centre lies inside the outline, one polygon at a time (holes respected)."""
    polys = getattr(outline, "geoms", [outline])
    cells: set[str] = set()
    for p in polys:
        if p.is_empty or p.geom_type != "Polygon":
            continue
        cells |= set(h3.geo_to_cells(mapping(p), res))
    return cells


def _check_extra(extra_cells: Iterable[str], res: int) -> set[str]:
    """The extra cells as a set; ValueError for one that is not a valid H3 cell at `res`."""
    out = set()
    for c in extra_cells:
        c = str(c)
        if not h3.is_valid_cell(c):
            raise ValueError(f"extra cell {c!r} is not a valid H3 cell")
        if h3.get_resolution(c) != res:
            raise ValueError(f"extra cell {c!r} is at resolution {h3.get_resolution(c)}, not {res}")
        out.add(c)
    return out


def build_grid(outline: BaseGeometry, res: int, parent_res: int, crs: str,
               extra_cells: Iterable[str] = ()) -> gpd.GeoDataFrame:
    """One row per cell: h3_id, h3_parent, area_km2, cx_m, cy_m, geometry (EPSG:4326).

    `cx_m`, `cy_m` are the centroid of the cell's polygon in `crs`, as the Shrines pipeline
    computed them; the crosswalk uses that point (back in EPSG:4326) as the cell's centre.
    """
    if not 0 <= parent_res < res <= 15:
        raise ValueError(f"need 0 <= parent_res < res <= 15, got res={res}, parent_res={parent_res}")
    cells = cells_in_outline(outline, res) | _check_extra(extra_cells, res)
    ids = sorted(cells)
    # h3 returns (lat, lng) pairs; shapely and GeoJSON want (x=lng, y=lat).
    polys = [Polygon([(lng, lat) for lat, lng in h3.cell_to_boundary(c)]) for c in ids]
    parents = [h3.cell_to_parent(c, parent_res) for c in ids]
    grid = gpd.GeoDataFrame({"h3_id": pd.Series(ids, dtype="str"),
                             "h3_parent": pd.Series(parents, dtype="str")},
                            geometry=gpd.GeoSeries(polys, crs=4326))
    projected = grid.geometry.to_crs(crs)
    cen = projected.centroid
    grid["area_km2"] = projected.area.to_numpy() / 1e6
    grid["cx_m"] = cen.x.round(1).to_numpy()
    grid["cy_m"] = cen.y.round(1).to_numpy()
    return grid[GRID_COLUMNS]


def cell_centres(grid: gpd.GeoDataFrame, crs: str) -> gpd.GeoSeries:
    """Each cell's centre in EPSG:4326, indexed like the grid: the centroid of its polygon in `crs`
    (unrounded; cx_m and cy_m store it rounded to 0.1 m), as the Shrines pipeline used."""
    return grid.geometry.to_crs(crs).centroid.to_crs(4326)
