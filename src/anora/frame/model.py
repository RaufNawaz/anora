"""The shapes Phase 1 passes around: what a boundary provider returns and what a built frame holds.

Written before the tasks that use it, so that the providers, the frame builder, the command line
and the server agree. Tasks do not change this file; if it is wrong or lacks something, report it.

Geometry is always stored in EPSG:4326 (longitude, latitude). Areas and distances are always
computed in the frame's own equal-area projection (Frame.crs), never in degrees.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import geopandas as gpd
import pandas as pd

UNIT_COLUMNS = ["unit_id", "level", "name", "name_alt", "parent_id", "geometry"]


@dataclass
class SourceFile:
    """One downloaded (or hand-placed) file, as a row of the project's sources.tsv."""

    key: str                      # short stable name, e.g. "gadm41_IND"
    url: str                      # where it came from; "" for a file the user supplied
    path: Path                    # where it is on disk
    sha256: str                   # full hex digest of the file
    fetched: str                  # ISO date-time (UTC) it was downloaded or first read
    publisher: str
    licence: str                  # the licence as the publisher states it
    licence_url: str = ""
    note: str = ""


@dataclass
class BoundaryLevel:
    """Every unit of one administrative level.

    units has exactly these columns: unit_id (str, unique within the level, the provider's own
    stable code), name (str), name_alt (str or None), parent_id (str or None: the unit_id one
    level up; None at level 0), geometry (Polygon or MultiPolygon, EPSG:4326).
    """

    level: int                    # 0 = the country, 1 = the first subdivision, ...
    name: str                     # what the level is called, lower case singular: "district"
    name_plural: str              # "districts"
    units: gpd.GeoDataFrame


@dataclass
class BoundarySet:
    """What a provider returns for one country: its levels, finest last, and where they came from."""

    country: str                  # ISO 3166-1 alpha-3, upper case: "IND"
    country_name: str
    provider: str                 # "gadm", "ocha" or "local"
    version: str                  # the provider's release, e.g. "4.1"; for ocha the dataset's update date
    licence: str
    redistributable: bool         # False: geometry must never be committed or put in a shared project
    levels: list[BoundaryLevel]
    sources: list[SourceFile] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)   # anything a reader should know (disputed areas, ...)


class ProviderUnavailable(Exception):
    """The provider has nothing for this country. The message says what was looked for and where."""


class Provider(Protocol):
    """A boundary source (GADM, OCHA, a local file): describes what it has and fetches it."""

    name: str

    def describe(self, country: str) -> dict:
        """Without downloading geometry where possible: {"available": bool, "version", "licence",
        "levels": [{"level", "name", "n_units" or None}], "url", "note"}. Never raises for a
        country the provider lacks: returns {"available": False, "note": why}."""

    def fetch(self, country: str, cache_dir: Path) -> BoundarySet:
        """Download into cache_dir (reusing a file already there whose SHA-256 is recorded beside
        it) and return the BoundarySet. Raises ProviderUnavailable when there is nothing."""


@dataclass
class Frame:
    """A built frame: every table Phase 2 and 3 join data onto.

    units       one row per unit at every level; UNIT_COLUMNS plus area_km2, cx_m, cy_m
                (a representative point in the frame's projection, metres)
    grid        one row per H3 cell: h3_id, h3_parent, area_km2, cx_m, cy_m, geometry
    crosswalk   one row per H3 cell: h3_id, unit_id_l1 ... unit_id_ln, assigned_by_nearest (0/1)
    neighbours  level, unit_id, neighbour_id, kind ("contiguity")
    """

    country: str
    provider: str
    version: str
    crs: str                      # PROJ string of the equal-area projection
    h3_res: int
    h3_parent_res: int
    level_names: dict[int, str]           # {0: "country", 1: "state", ...}
    level_names_plural: dict[int, str]
    units: gpd.GeoDataFrame
    grid: gpd.GeoDataFrame
    crosswalk: pd.DataFrame
    neighbours: pd.DataFrame
