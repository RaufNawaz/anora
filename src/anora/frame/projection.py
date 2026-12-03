"""The frame's equal-area projection: derived from the country's outline, and its distortion measured.

The Shrines pipeline hand-set a Lambert azimuthal equal-area projection on Pakistan
(`+proj=laea +lat_0=30 +lon_0=69`). `laea_for` derives the same kind of projection for any country,
centred on its outline's centroid rounded to whole degrees, so the string is short, stable between
builds and can be written into `anora.toml` once (spec 4.2).
"""
from __future__ import annotations

import math

import geopandas as gpd
import numpy as np
import shapely
from pyproj import Proj
from shapely.geometry.base import BaseGeometry

LAEA_TEMPLATE = "+proj=laea +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m +no_defs"

# Points per side of the grid over the bounding box on which `distortion` evaluates the projection.
DISTORTION_GRID = 41


def repaired(geoms) -> np.ndarray:
    """Valid copies for measuring (make_valid on the invalid ones only; the stored geometry is never
    altered); missing geometries stay missing. The input array itself when every one is valid."""
    geoms = np.asarray(geoms, dtype=object)
    ok = shapely.is_valid(geoms) | shapely.is_missing(geoms)
    if not ok.all():
        geoms = geoms.copy()
        geoms[~ok] = shapely.make_valid(geoms[~ok])
    return geoms


def _as_geometry(outline) -> BaseGeometry:
    """A single shapely geometry in EPSG:4326 from a geometry, GeoSeries or GeoDataFrame."""
    if isinstance(outline, gpd.GeoDataFrame):
        outline = outline.geometry
    if isinstance(outline, gpd.GeoSeries):
        if outline.crs is not None and not outline.crs.equals("EPSG:4326"):
            outline = outline.to_crs(4326)
        geoms = shapely.make_valid(np.asarray(outline.values, dtype=object))
        return shapely.union_all(geoms)
    if isinstance(outline, BaseGeometry):
        return outline if outline.is_valid else shapely.make_valid(outline)
    raise TypeError(f"expected a shapely geometry, GeoSeries or GeoDataFrame, got {type(outline).__name__}")


def _round_half_up(x: float) -> int:
    """Round to the nearest integer, halves up (Python's round() rounds halves to even)."""
    return math.floor(x + 0.5)


def laea_for(outline) -> str:
    """PROJ string of a Lambert azimuthal equal-area projection centred on the outline.

    The centre is the outline's area centroid, found in a provisional equal-area projection
    centred on the planar-degree centroid (so the result is not biased by degrees shrinking
    towards the poles), then rounded to whole degrees (halves round up).

    Not handled: an outline crossing the antimeridian (its degree centroid is meaningless).
    """
    geom = _as_geometry(outline)
    if geom.is_empty:
        raise ValueError("the outline is empty; no projection can be centred on it")
    c0 = geom.centroid
    provisional = LAEA_TEMPLATE.format(lat=round(c0.y, 6), lon=round(c0.x, 6))
    projected = gpd.GeoSeries([geom], crs=4326).to_crs(provisional)
    c1 = gpd.GeoSeries([projected.iloc[0].centroid], crs=provisional).to_crs(4326).iloc[0]
    lat = _round_half_up(c1.y)
    lon = _round_half_up(c1.x)
    lon = ((lon + 180) % 360) - 180   # keep within [-180, 180) after rounding up 179.5
    return LAEA_TEMPLATE.format(lat=lat, lon=lon)


def distortion(outline, crs: str) -> dict:
    """The worst linear scale error of `crs` over the outline's bounding box.

    Evaluated on a DISTORTION_GRID x DISTORTION_GRID grid of points over the bounding box with
    pyproj's projection factors. The linear scale error at a point is the larger of
    (Tissot semi-major axis - 1) and (1 - Tissot semi-minor axis): how far a short distance in
    the worst direction is stretched or shrunk. For an equal-area projection the areal scale is 1
    everywhere, which `max_areal_scale_error` confirms.
    """
    geom = _as_geometry(outline)
    minx, miny, maxx, maxy = geom.bounds
    lons, lats = np.meshgrid(np.linspace(minx, maxx, DISTORTION_GRID),
                             np.linspace(miny, maxy, DISTORTION_GRID))
    lons, lats = lons.ravel(), lats.ravel()
    factors = Proj(crs).get_factors(lons, lats)
    a = np.asarray(factors.tissot_semimajor, dtype=float)
    b = np.asarray(factors.tissot_semiminor, dtype=float)
    areal = np.asarray(factors.areal_scale, dtype=float)
    err = np.maximum(a - 1.0, 1.0 - b)
    i = int(np.nanargmax(err))
    return {
        "crs": crs,
        "max_linear_scale_error": float(err[i]),
        "at_lon": float(lons[i]),
        "at_lat": float(lats[i]),
        "max_areal_scale_error": float(np.nanmax(np.abs(areal - 1.0))),
        "n_points": int(lons.size),
        "bbox": [float(minx), float(miny), float(maxx), float(maxy)],
    }
