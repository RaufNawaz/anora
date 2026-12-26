"""GADM 4.1: one GeoPackage per country from geodata.ucdavis.edu.

Measured on 26 November 2026 (docs/findings/boundary_sources.md) in gadm41_IND.gpkg and
gadm41_PAK.gpkg:

- layer `ADM_ADM_<n>` is level n (n = 0, 1, 2, 3 in both files), CRS EPSG:4326, MultiPolygon;
- level 0 has `GID_0` and `COUNTRY` only (gadm.org's metadata page calls the name `NAME_0`; the
  file does not);
- level n >= 1 has `GID_<n>`, `NAME_<n>`, `VARNAME_<n>`, `NL_NAME_<n>`, `TYPE_<n>`, `ENGTYPE_<n>`,
  `CC_<n>`, `HASC_<n>` and the GID and NAME of every level above it; missing text is the string
  "NA", not null;
- level 0 can hold more than one row: besides the ISO code, rows with GID_0 "Z01", "Z06", ...
  carry the same COUNTRY. They are kept as GADM gives them, and listed in the notes.

Mapping: unit_id = GID_<n>; name = NAME_<n> (level 0: COUNTRY); name_alt = VARNAME_<n> ("NA" ->
None; None at level 0); parent_id = GID_<n-1>. Level names come from ENGTYPE_<n> through
`level_name_from_types`; level 0 is "country".

Licence: GADM's own wording, quoted below; the data may not be redistributed, so
`redistributable` is False.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import geopandas as gpd
import pyogrio

from anora import fetch, ledger
from anora.frame.model import BoundaryLevel, BoundarySet, ProviderUnavailable
from anora.frame.providers import (
    BoundaryValidationError,
    level_name_from_types,
    make_units,
    validate_boundary_set,
)

VERSION = "4.1"
URL = "https://geodata.ucdavis.edu/gadm/gadm4.1/gpkg/gadm41_{iso3}.gpkg"
LICENCE_URL = "https://gadm.org/license.html"
# Quoted exactly from https://gadm.org/license.html, read 26 November 2026.
LICENCE = ("The data are freely available for academic use and other non-commercial use. "
           "Redistribution or commercial use is not allowed without prior permission.")
LICENCE_NOTE = f"licence quoted from {LICENCE_URL}, read 2026-11-26"
NOT_REDISTRIBUTABLE_NOTE = ("GADM geometry may not be redistributed: keep it under build/, never commit or "
                            "share it")
PUBLISHER = "GADM"
LAYER_RE = re.compile(r"^ADM_ADM_(\d+)$")
ISO3_RE = re.compile(r"^[A-Z]{3}$")


def _iso3(country: str) -> str:
    """The country code trimmed and upper-cased ("ind " -> "IND"); not checked against ISO3_RE."""
    return country.strip().upper()


def file_name(country: str) -> str:
    """GADM's file name for the country: "gadm41_IND.gpkg"."""
    return f"gadm41_{_iso3(country)}.gpkg"


def level_layers(path: Path) -> list[tuple[int, str]]:
    """[(level, layer name)] for the ADM_ADM_<n> layers of a GADM GeoPackage, by level."""
    found = []
    for name, _ in pyogrio.list_layers(path):
        m = LAYER_RE.match(str(name))
        if m:
            found.append((int(m.group(1)), str(name)))
    found.sort()
    if not found:
        raise BoundaryValidationError(f"{path} has no layer named ADM_ADM_<n>; its layers are "
                                      f"{[str(n) for n, _ in pyogrio.list_layers(path)]}")
    if [n for n, _ in found] != list(range(len(found))):
        raise BoundaryValidationError(f"{path}: the ADM_ADM_<n> layers are not 0, 1, 2, ... ({found})")
    return found


def _need(df, cols: list[str], path: Path, layer: str) -> None:
    """Raise BoundaryValidationError naming the columns of `cols` the layer lacks."""
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise BoundaryValidationError(f"{path} layer {layer} lacks the column(s) {missing}; its columns "
                                      f"are {list(df.columns)}")


def read_levels(path: Path, iso3: str) -> tuple[str, list[BoundaryLevel], list[str]]:
    """Read a GADM 4.1 GeoPackage: (country name, levels, notes). Not yet validated."""
    path = Path(path)
    levels: list[BoundaryLevel] = []
    notes: list[str] = []
    country_name = iso3
    for n, layer in level_layers(path):
        df = gpd.read_file(path, layer=layer)
        if n == 0:
            _need(df, ["GID_0", "COUNTRY"], path, layer)
            units = make_units(df, "GID_0", "COUNTRY", None, None)
            own = df[df["GID_0"] == iso3]
            country_name = str((own if len(own) else df)["COUNTRY"].iloc[0])
            name, plural = "country", "countries"
            others = sorted(set(df["GID_0"]) - {iso3})
            if others:
                notes.append(f"GADM's file for {iso3} has {len(df)} level-0 units: GID_0 "
                             f"{', '.join(map(str, df['GID_0']))}, each with COUNTRY "
                             f"{', '.join(sorted(set(map(str, df['COUNTRY']))))}. They are kept as GADM "
                             f"gives them, as separate level-0 units.")
        else:
            gid, name_col, alt, parent, etype = f"GID_{n}", f"NAME_{n}", f"VARNAME_{n}", f"GID_{n-1}", \
                f"ENGTYPE_{n}"
            _need(df, [gid, name_col, parent, etype, "GID_0"], path, layer)
            units = make_units(df, gid, name_col, alt if alt in df.columns else None, parent)
            name, plural, mix = level_name_from_types(df[etype], n)
            if mix:
                notes.append(mix)
            other = df[df["GID_0"] != iso3]
            if len(other):
                by_code = Counter(other["GID_0"])
                desc = ", ".join(f"{k} {v}" for k, v in sorted(by_code.items()))
                line = (f"level {n} ({name}): {len(other)} of {len(df)} units sit under a GID_0 other than "
                        f"{iso3} ({desc})")
                if n == 1:
                    line += ": " + "; ".join(f"{g} {nm}" for g, nm in zip(other[gid], other[name_col],
                                                                         strict=True))
                notes.append(line)
            if n == 1:
                shared = {k: v for k, v in Counter(df[name_col]).items() if v > 1}
                if shared:
                    notes.append("level 1: names used by more than one unit (different GIDs): "
                                 + ", ".join(f"{k} ({v})" for k, v in sorted(shared.items())))
        levels.append(BoundaryLevel(level=n, name=name, name_plural=plural, units=units))
    if any(lv.units["name_alt"].notna().any() for lv in levels):
        notes.append("name_alt is GADM's VARNAME_<n> (variant names, separated by '|'); GADM's \"NA\" is "
                     "read as no alternative name")
    return country_name, levels, notes


class GadmProvider:
    """GADM 4.1. `cache_dir`, when given, lets `describe` read levels and counts from a file
    already downloaded there (as `<cache_dir>/gadm/gadm41_<ISO3>.gpkg`) instead of asking the
    server only whether the file exists."""

    name = "gadm"
    version = VERSION

    def __init__(self, cache_dir: Path | None = None):
        """`cache_dir`: where `describe` looks for an already downloaded file (None: ask the server)."""
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None

    def url(self, country: str) -> str:
        """The download URL of the country's GeoPackage."""
        return URL.format(iso3=_iso3(country))

    def path_in(self, cache_dir: Path, country: str) -> Path:
        """Where the country's GeoPackage is kept under a cache folder."""
        return Path(cache_dir) / "gadm" / file_name(country)

    def describe(self, country: str) -> dict:
        """As `Provider.describe`: from the cached file when there is one, else an HTTP HEAD on its URL."""
        iso3 = _iso3(country)
        base = {"version": VERSION, "licence": LICENCE, "url": self.url(iso3) if ISO3_RE.match(iso3) else ""}
        if not ISO3_RE.match(iso3):
            return {**base, "available": False, "levels": [],
                    "note": f"{country!r} is not an ISO 3166-1 alpha-3 code"}
        if self.cache_dir is not None:
            path = self.path_in(self.cache_dir, iso3)
            # Only a completed download has its SHA-256 sidecar; a file without one may be partial.
            if path.is_file() and fetch.sidecar_path(path).is_file():
                levels = []
                for n, layer in level_layers(path):
                    count = pyogrio.read_info(path, layer=layer)["features"]
                    if n == 0:
                        lname = "country"
                    else:
                        types = pyogrio.read_dataframe(path, layer=layer, columns=[f"ENGTYPE_{n}"],
                                                       read_geometry=False)[f"ENGTYPE_{n}"]
                        lname = level_name_from_types(types, n)[0]
                    levels.append({"level": n, "name": lname, "n_units": int(count)})
                return {**base, "available": True, "levels": levels, "note": f"read from {path}"}
        with ledger.because("boundaries from GADM: is the country's file there"):
            status, size = fetch.head(self.url(iso3))
        if status == 200:
            sz = f" ({size:,} bytes)" if size is not None else ""
            return {**base, "available": True, "levels": [],
                    "note": f"GADM has {file_name(iso3)}{sz}; its levels and unit counts are known once it "
                            f"is downloaded"}
        return {**base, "available": False, "levels": [],
                "note": f"GADM answered HTTP {status} for {self.url(iso3)}"}

    def fetch(self, country: str, cache_dir: Path) -> BoundarySet:
        """Download (or reuse) the GeoPackage and return the validated BoundarySet; a 404 is
        ProviderUnavailable, any other HTTP failure propagates as FetchError."""
        iso3 = _iso3(country)
        if not ISO3_RE.match(iso3):
            raise ProviderUnavailable(f"{country!r} is not an ISO 3166-1 alpha-3 code")
        url = self.url(iso3)
        try:
            with ledger.because("boundaries from GADM: the country's file"):
                dl = fetch.download(url, self.path_in(cache_dir, iso3))
        except fetch.FetchError as e:
            if e.status == 404:
                raise ProviderUnavailable(f"GADM has no file for {iso3}: {url} answered HTTP 404") from e
            raise
        country_name, levels, notes = read_levels(dl.path, iso3)
        bs = BoundarySet(
            country=iso3, country_name=country_name, provider=self.name, version=VERSION,
            licence=LICENCE, redistributable=False, levels=levels,
            sources=[dl.source_file(key=f"gadm41_{iso3}", publisher=PUBLISHER, licence=LICENCE,
                                    licence_url=LICENCE_URL, note=LICENCE_NOTE)],
            notes=[*notes, NOT_REDISTRIBUTABLE_NOTE],
        )
        return validate_boundary_set(bs)
