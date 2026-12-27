"""Boundaries from files the user supplies: GeoPackage, shapefile, GeoJSON, or anything GDAL reads.

One `LocalLevel` per level says where the level is and which columns hold the code, the name and
the parent's code:

    LocalProvider(levels=[
        LocalLevel(path=Path("pk/provinces.gpkg"), id_column="adm1_pcode", name_column="adm1_name",
                   name="province"),
        LocalLevel(path=Path("pk/districts.shp"), id_column="adm2_pcode", name_column="adm2_name",
                   parent_column="adm1_pcode", name="district"),
        LocalLevel(path=Path("pk/tehsils.gpkg"), layer="tehsils", id_column="code",
                   name_column="name", parent_column=PARENT_BY_CONTAINMENT, name="tehsil"),
    ], add_country_level=True, country_name="Pakistan")

`parent_column=PARENT_BY_CONTAINMENT` finds each unit's parent as the unit one level up that
contains the unit's representative point (a point guaranteed inside it). A unit with no such
parent is an error, listed by id.

The first mapping is level 0 unless `add_country_level=True`, in which case it is level 1 and
level 0 is one unit, the union of level 1, with unit_id the ISO3 code. Files in another CRS are
reprojected to EPSG:4326 (noted); a file with no CRS is refused. The files are hashed and listed
as sources; nothing is downloaded and `cache_dir` is not used.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import pyogrio
import pyogrio.errors
import shapely

from anora import fetch
from anora.frame.model import BoundaryLevel, BoundarySet, SourceFile
from anora.frame.providers import (
    BoundaryValidationError,
    as_id_strings,
    make_units,
    pluralise,
    validate_boundary_set,
)

PARENT_BY_CONTAINMENT = "<containment>"
SHAPEFILE_PARTS = (".shp", ".shx", ".dbf", ".prj", ".cpg")


@dataclass
class LocalLevel:
    """Where one level's file is and which of its columns hold the id, name and parent id."""

    path: Path
    id_column: str
    name_column: str
    layer: str | None = None              # None: the file's only (or first) layer
    parent_column: str | None = None      # None only for level 0; or PARENT_BY_CONTAINMENT
    name_alt_column: str | None = None
    name: str = ""                        # the level's name, singular, e.g. "district"
    name_plural: str = ""                 # default: pluralise(name)


def _files_of(path: Path) -> list[Path]:
    """The files on disk that make up the dataset at `path`, to hash as sources: a shapefile's
    sidecars (.shx, .dbf, ...) beside the .shp, otherwise the file alone; [] when it is missing."""
    path = Path(path)
    if path.suffix.lower() == ".shp":
        return [p for ext in SHAPEFILE_PARTS if (p := path.with_suffix(ext)).is_file()]
    return [path] if path.is_file() else []


def _parent_by_containment(units: gpd.GeoDataFrame, parent: gpd.GeoDataFrame, where: str) -> list:
    """Parent ids by containment of each unit's representative point. Geometry is made valid for
    this test only; the units themselves are validated (and any repair reported) afterwards."""
    pts = gpd.GeoDataFrame({"unit_id": units["unit_id"].to_numpy()},
                           geometry=shapely.make_valid(units.geometry.to_numpy()), crs=units.crs)
    pts = pts.set_geometry(pts.geometry.representative_point())
    par = gpd.GeoDataFrame({"parent_id": parent["unit_id"].to_numpy()},
                           geometry=shapely.make_valid(parent.geometry.to_numpy()), crs=parent.crs)
    hit = gpd.sjoin(pts, par, how="left", predicate="within")
    # sjoin keeps the units' index (0..n-1), so grouping on it gives one entry per unit.
    counts = hit.groupby(level=0)["parent_id"].nunique()
    none = list(units["unit_id"].iloc[[i for i, c in counts.items() if c == 0]])
    many = list(units["unit_id"].iloc[[i for i, c in counts.items() if c > 1]])
    if none:
        raise BoundaryValidationError(f"{where}: no unit one level up contains the representative point of "
                                      f"{', '.join(none[:10])}" + (f" and {len(none) - 10} more"
                                                                   if len(none) > 10 else ""))
    if many:
        raise BoundaryValidationError(f"{where}: more than one unit one level up contains the "
                                      f"representative point of {', '.join(many[:10])}")
    return list(hit.groupby(level=0)["parent_id"].first().sort_index())


class LocalProvider:
    """Boundaries from the user's own files, one LocalLevel per level (see the module docstring)."""

    name = "local"

    def __init__(self, levels: list[LocalLevel], *, add_country_level: bool = False, country_name: str = "",
                 version: str = "", licence: str = "", publisher: str = "", redistributable: bool = False):
        """`levels` coarsest first, as LocalLevel or dicts of its fields; the keyword arguments
        fill the BoundarySet's metadata, which local files cannot supply."""
        if not levels:
            raise ValueError("the local provider needs at least one level mapping")
        self.levels = [lv if isinstance(lv, LocalLevel) else LocalLevel(**lv) for lv in levels]
        self.add_country_level = add_country_level
        self.country_name = country_name
        self.version = version
        self.licence = licence
        self.publisher = publisher
        self.redistributable = redistributable

    def _number(self, i: int) -> int:
        """The level number of the i-th mapping (shifted by one when level 0 is built here)."""
        return i + 1 if self.add_country_level else i

    def describe(self, country: str) -> dict:
        """As `Provider.describe`, from the files' layer info; geometry is not read."""
        try:
            levels = [{"level": 0, "name": "country", "n_units": 1}] if self.add_country_level else []
            for i, m in enumerate(self.levels):
                info = pyogrio.read_info(m.path, layer=m.layer)
                levels.append({"level": self._number(i), "name": m.name or f"level {self._number(i)}",
                               "n_units": int(info["features"])})
        except (OSError, ValueError, pyogrio.errors.DataSourceError, pyogrio.errors.DataLayerError) as e:
            # describe never raises: it reports what it could not read
            return {"available": False, "version": self.version, "licence": self.licence, "levels": [],
                    "url": "", "note": f"could not read the files: {e}"}
        return {"available": True, "version": self.version, "licence": self.licence, "levels": levels,
                "url": "", "note": "files supplied by the user"}

    def fetch(self, country: str, cache_dir: Path | None = None) -> BoundarySet:
        """Read every level, hash its files as sources and return the validated BoundarySet.
        `cache_dir` is accepted for the Provider interface and ignored."""
        iso3 = country.strip().upper()
        out: list[BoundaryLevel] = []
        notes: list[str] = []
        sources: list[SourceFile] = []
        now = datetime.now(UTC).replace(microsecond=0).isoformat()
        for i, m in enumerate(self.levels):
            n = self._number(i)
            where = f"level {n} ({Path(m.path).name}{', layer ' + m.layer if m.layer else ''})"
            files = _files_of(m.path)
            if not files:
                raise FileNotFoundError(f"{where}: {m.path} does not exist")
            for f in files:
                sources.append(SourceFile(key=f"local_l{n}_{f.name}", url="", path=f, sha256=fetch.sha256_file(f),
                                          fetched=now, publisher=self.publisher, licence=self.licence,
                                          note=f"level {n}"))
            df = gpd.read_file(m.path, layer=m.layer)
            cols = [m.id_column, m.name_column] + [c for c in (m.name_alt_column,) if c]
            if m.parent_column not in (None, PARENT_BY_CONTAINMENT):
                cols.append(m.parent_column)
            missing = [c for c in cols if c not in df.columns]
            if missing:
                raise BoundaryValidationError(f"{where}: no column(s) {missing}; the columns are "
                                              f"{[c for c in df.columns if c != df.geometry.name]}")
            if df.crs is None:
                raise BoundaryValidationError(f"{where}: the file has no CRS, so its coordinates cannot be "
                                              f"placed; give it one (EPSG:4326 for longitude/latitude)")
            if df.crs.to_epsg() != 4326:
                notes.append(f"{where}: reprojected from {df.crs.to_string()} to EPSG:4326")
                df = df.to_crs(4326)
            under_country = self.add_country_level and n == 1
            if n == 0 or under_country:
                if m.parent_column is not None:
                    raise BoundaryValidationError(
                        f"{where}: " + ("level 0 has no parent" if n == 0 else
                                        "level 1's parent is the country level built from it")
                        + "; leave parent_column empty")
                parent_col = None
            elif m.parent_column is None:
                raise BoundaryValidationError(f"{where}: below level 0 a parent column is needed, or "
                                              f"PARENT_BY_CONTAINMENT")
            else:
                parent_col = None if m.parent_column == PARENT_BY_CONTAINMENT else m.parent_column
            units = make_units(df, m.id_column, m.name_column, m.name_alt_column, parent_col)
            if under_country:
                units["parent_id"] = iso3
            elif m.parent_column == PARENT_BY_CONTAINMENT:
                units["parent_id"] = _parent_by_containment(units, out[-1].units, where)
                notes.append(f"{where}: parent derived by containment of each unit's representative point")
            name = m.name or f"level {n}"
            plural = m.name_plural or (pluralise(m.name) if m.name else f"level {n} units")
            out.append(BoundaryLevel(level=n, name=name, name_plural=plural, units=units))

        if self.add_country_level:
            top = out[0].units
            outline = shapely.union_all(shapely.make_valid(top.geometry.to_numpy()))
            outline = shapely.get_parts(outline)
            polys = [g for g in outline if g.geom_type in ("Polygon", "MultiPolygon")]
            geom = shapely.union_all(polys)
            l0 = gpd.GeoDataFrame({"unit_id": [iso3], "name": [self.country_name or iso3], "name_alt": [None],
                                   "parent_id": [None]}, geometry=[geom], crs=4326)
            l0["unit_id"] = as_id_strings(l0["unit_id"])
            out.insert(0, BoundaryLevel(level=0, name="country", name_plural="countries", units=l0))
            notes.append(f"level 0 is the union of level 1 ({len(top)} units), with unit_id {iso3}")

        # No name given: level 0's own name when it is one unit, else the code asked for (never one row's name for
        # a level 0 of several, such as provinces: nothing invented).
        top = out[0].units
        country_name = self.country_name or (str(top["name"].iloc[0]) if len(top) == 1 else iso3)
        bs = BoundarySet(country=iso3, country_name=country_name, provider=self.name, version=self.version,
                         licence=self.licence, redistributable=self.redistributable, levels=out,
                         sources=sources, notes=notes)
        return validate_boundary_set(bs)
