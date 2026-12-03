"""Build a Frame from a BoundarySet: units, grid, crosswalk, neighbours.

Generalises the Shrines pipeline's `build_foundation.py` to any number of levels (spec 4.1):
- units: every level in one table, with area and a representative point in the frame's
  equal-area projection (geometry stays EPSG:4326);
- grid: H3 cells whose centre is inside the country's outline, plus any extra cells passed;
- crosswalk: each cell's centre to the finest level's unit containing it ("within", in EPSG:4326,
  as the original); a centre inside no unit takes the nearest unit in the projection and is
  flagged `assigned_by_nearest = 1`; coarser levels follow from `parent_id`;
- neighbours: contiguity at every level above 0, holes included.

Broken boundaries (overlaps, gaps, orphan parents, duplicate ids) do not stop the build: the
frame is built as well as it can be and `checks.run_checks` names what is wrong. Only a
BoundarySet whose shape is unusable (no levels, levels not numbered 0, 1, 2 ... in order,
missing columns, a CRS other than EPSG:4326) raises ValueError.
"""
from __future__ import annotations

from collections.abc import Iterable

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from .grid import DEFAULT_CELL_CAP, build_grid, cell_centres, default_resolution
from .model import UNIT_COLUMNS, BoundarySet, Frame
from .neighbours import contiguity
from .projection import laea_for

LEVEL_COLUMNS = ["unit_id", "name", "name_alt", "parent_id", "geometry"]
UNIT_TABLE_COLUMNS = UNIT_COLUMNS + ["area_km2", "cx_m", "cy_m"]


def _validate_shape(boundaries: BoundarySet) -> None:
    """Raise ValueError when the BoundarySet cannot be built at all (the module docstring's list)."""
    if not boundaries.levels:
        raise ValueError(f"{boundaries.country}: the BoundarySet has no levels")
    numbers = [lv.level for lv in boundaries.levels]
    if numbers != list(range(len(numbers))):
        raise ValueError(f"{boundaries.country}: levels must be 0, 1, 2 ... in order; got {numbers}")
    for lv in boundaries.levels:
        missing = [c for c in LEVEL_COLUMNS if c not in lv.units.columns]
        if missing:
            raise ValueError(f"{boundaries.country} level {lv.level}: missing columns {missing}")
        if lv.units.crs is None or not lv.units.crs.equals("EPSG:4326"):
            raise ValueError(f"{boundaries.country} level {lv.level}: CRS must be EPSG:4326, "
                             f"got {lv.units.crs}")


def _str_or_none(s: pd.Series) -> pd.Series:
    """Strings, with None/NaN kept missing (pandas' default string dtype)."""
    return pd.Series([None if pd.isna(v) else str(v) for v in s], index=s.index, dtype="str")


def _repair(geoms: np.ndarray) -> np.ndarray:
    """Valid copies for measuring; the stored geometry is never altered."""
    bad = ~shapely.is_valid(geoms)
    if bad.any():
        geoms = geoms.copy()
        geoms[bad] = shapely.make_valid(geoms[bad])
    return geoms


def units_table(boundaries: BoundarySet, crs: str) -> gpd.GeoDataFrame:
    """Every level in one GeoDataFrame: UNIT_COLUMNS plus area_km2, cx_m, cy_m."""
    parts = []
    for lv in boundaries.levels:
        u = lv.units
        parts.append(pd.DataFrame({
            "unit_id": _str_or_none(u["unit_id"]).to_numpy(),
            "level": np.full(len(u), lv.level, dtype="int64"),
            "name": _str_or_none(u["name"]).to_numpy(),
            "name_alt": _str_or_none(u["name_alt"]).to_numpy(),
            "parent_id": _str_or_none(u["parent_id"]).to_numpy(),
            "geometry": np.asarray(u.geometry.values, dtype=object),
        }))
    df = pd.concat(parts, ignore_index=True)
    for c in ["unit_id", "name", "name_alt", "parent_id"]:
        df[c] = df[c].astype("str")
    units = gpd.GeoDataFrame(df, geometry="geometry", crs=4326)
    projected = gpd.GeoSeries(_repair(np.asarray(units.geometry.values, dtype=object)),
                              index=units.index, crs=4326).to_crs(crs)
    units["area_km2"] = projected.area.to_numpy() / 1e6   # m² in the equal-area projection -> km²
    # A representative point (always inside the polygon), not the centroid, which can fall outside.
    rep = projected.representative_point()
    units["cx_m"] = rep.x.round(1).to_numpy()
    units["cy_m"] = rep.y.round(1).to_numpy()
    return units[UNIT_TABLE_COLUMNS]


def outline_of(units: gpd.GeoDataFrame):
    """The country's outline: the union of the level-0 geometry, repaired if invalid."""
    g = np.asarray(units.loc[units["level"] == 0].geometry.values, dtype=object)
    return shapely.union_all(_repair(g))


def build_crosswalk(grid: gpd.GeoDataFrame, units: gpd.GeoDataFrame, crs: str) -> pd.DataFrame:
    """h3_id, unit_id_l1 ... unit_id_ln, assigned_by_nearest (0/1); one row per cell."""
    finest = int(units["level"].max())
    fu = units.loc[units["level"] == finest, ["unit_id", "geometry"]].reset_index(drop=True)
    fu = gpd.GeoDataFrame(fu, geometry=_repair(np.asarray(fu.geometry.values, dtype=object)), crs=4326)
    pts = gpd.GeoDataFrame({"h3_id": grid["h3_id"].to_numpy()},
                           geometry=cell_centres(grid, crs).to_numpy(), crs=4326)
    j = gpd.sjoin(pts, fu, how="left", predicate="within")
    # A centre inside two overlapping units takes the first in table order (the overlap check
    # reports the overlap itself).
    j = j.reset_index(names="_cell").sort_values(["_cell", "index_right"], kind="stable")
    j = j.drop_duplicates("_cell").set_index("_cell").sort_index()
    finest_id = j["unit_id"].astype("str")
    miss = finest_id.isna().to_numpy()
    if miss.any():
        near = gpd.sjoin_nearest(pts.loc[miss, ["geometry"]].to_crs(crs), fu.to_crs(crs), how="left")
        near = near.reset_index(names="_cell").sort_values(["_cell", "index_right"], kind="stable")
        near = near.drop_duplicates("_cell").set_index("_cell")
        finest_id.loc[near.index] = near["unit_id"].astype("str")
    cw = pd.DataFrame({"h3_id": grid["h3_id"].astype("str").to_numpy()})
    cols: dict[int, pd.Series] = {}
    if finest >= 1:
        cols[finest] = pd.Series(finest_id.to_numpy(), dtype="str")
        # Walk up the parent_id chain so every coarser column agrees with the finest by construction.
        for level in range(finest, 1, -1):
            lv = units.loc[units["level"] == level, ["unit_id", "parent_id"]].drop_duplicates("unit_id")
            parent = pd.Series(lv["parent_id"].to_numpy(), index=lv["unit_id"].to_numpy(), dtype="str")
            cols[level - 1] = cols[level].map(parent).astype("str")
        for level in range(1, finest + 1):
            cw[f"unit_id_l{level}"] = cols[level].to_numpy()
            cw[f"unit_id_l{level}"] = cw[f"unit_id_l{level}"].astype("str")
    cw["assigned_by_nearest"] = miss.astype("int64")
    return cw


def build_frame(boundaries: BoundarySet, h3_res: int | None = None, cap: int = DEFAULT_CELL_CAP,
                extra_cells: Iterable[str] = ()) -> Frame:
    """Build the frame for one country.

    h3_res: the grid resolution; None picks `default_resolution(country area, cap)`, the finest
    resolution between 3 and 7 whose expected cell count is under `cap`. The parent resolution
    is one coarser. The default cap (60,000) is provisional until the front end is measured on
    India (spec 4.3, 9).
    extra_cells: cells at h3_res to include even though their centre is outside the outline
    (as the Shrines pipeline added cells holding a site); they are assigned to the nearest unit.
    """
    _validate_shape(boundaries)
    level0 = boundaries.levels[0].units
    outline = shapely.union_all(_repair(np.asarray(level0.geometry.values, dtype=object)))
    crs = laea_for(outline)
    units = units_table(boundaries, crs)
    if h3_res is None:
        area = float(units.loc[units["level"] == 0, "area_km2"].sum())
        h3_res = default_resolution(area, cap)
    h3_res = int(h3_res)
    if not 1 <= h3_res <= 15:
        raise ValueError(f"h3_res must be between 1 and 15, got {h3_res}")
    parent_res = h3_res - 1
    grid = build_grid(outline, h3_res, parent_res, crs, extra_cells)
    crosswalk = build_crosswalk(grid, units, crs)
    neighbours, _ = contiguity(units)
    return Frame(
        country=boundaries.country,
        provider=boundaries.provider,
        version=boundaries.version,
        crs=crs,
        h3_res=h3_res,
        h3_parent_res=parent_res,
        level_names={lv.level: lv.name for lv in boundaries.levels},
        level_names_plural={lv.level: lv.name_plural for lv in boundaries.levels},
        units=units,
        grid=grid,
        crosswalk=crosswalk,
        neighbours=neighbours,
    )
