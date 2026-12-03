"""Boundary providers: where a country's administrative units come from.

Three providers (docs/SPEC_PHASE_0_1.md 4.4): `ocha` (OCHA COD-AB from HDX), `gadm` (GADM 4.1) and
`local` (files the user names). Each returns a `BoundarySet` (anora.frame.model) and runs it
through `validate_boundary_set` first, so every provider is held to the same rules:

- `BoundaryLevel.units` has exactly the columns `unit_id, name, name_alt, parent_id, geometry`;
- levels are numbered 0, 1, 2, ... in order, and each has a name;
- `unit_id` is a non-empty string, unique within its level; `name` is a non-empty string;
- `parent_id` is None at level 0 and, below it, a `unit_id` present one level up;
- geometry is a non-empty Polygon or MultiPolygon and valid. An invalid geometry is repaired with
  `shapely.make_valid` (keeping its polygonal part); every repair is counted and named in
  `BoundarySet.notes`, never silent. A geometry that is empty or not polygonal after repair is
  rejected;
- the CRS is EPSG:4326.

Anything else raises `BoundaryValidationError` naming the level, the rule and the offending ids.

`choose_provider(country)` picks OCHA when HDX has a COD-AB for the country, else GADM, and says why.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

import geopandas as gpd
import pandas as pd
import shapely

from anora.frame.model import BoundaryLevel, BoundarySet, Provider, ProviderUnavailable

LEVEL_COLUMNS = ["unit_id", "name", "name_alt", "parent_id", "geometry"]
PROVIDER_NAMES = ("ocha", "gadm", "local")
# How a person reads each provider's name (the map's header uses the same words, web/src/App.tsx).
PROVIDER_LABELS = {"gadm": "GADM", "ocha": "OCHA COD-AB", "local": "local files"}
MAX_IDS_IN_MESSAGE = 10


def provider_label(name: str) -> str:
    """"GADM", "OCHA COD-AB", "local files"; an unknown provider as it is named."""
    return PROVIDER_LABELS.get(name, name)


class BoundaryValidationError(ValueError):
    """A provider's units break one of the rules in this module's docstring."""


# --------------------------------------------------------------------------- level names

_SIBILANT_ENDINGS = ("s", "x", "z", "ch", "sh")
_VOWELS = "aeiou"


def pluralise_word(word: str) -> str:
    """English plural of one word, by three rules and nothing else:

    1. a consonant followed by "y" becomes "-ies" (territory -> territories, county -> counties);
    2. a word ending in s, x, z, ch or sh takes "-es" (parish -> parishes);
    3. anything else takes "-s" (district -> districts, taluk -> taluks, valley -> valleys).

    Irregular plurals are not handled; a level name the rules get wrong is edited in the project.
    """
    if not word:
        return word
    low = word.lower()
    if low.endswith("y") and len(low) > 1 and low[-2] not in _VOWELS:
        return word[:-1] + "ies"
    if low.endswith(_SIBILANT_ENDINGS):
        return word + "es"
    return word + "s"


def pluralise(name: str) -> str:
    """Plural of a level name: the last word of each alternative joined by " or " is pluralised
    ("union territory" -> "union territories"; "province or territory" -> "provinces or
    territories"), or the last word before " of " when there is one ("subdivision of the country"
    -> "subdivisions of the country")."""
    out = []
    for part in name.split(" or "):
        head, sep, tail = part.partition(" of ")
        words = head.split(" ")
        words[-1] = pluralise_word(words[-1])
        out.append(" ".join(words) + sep + tail)
    return " or ".join(out)


def level_name_from_types(values: Iterable, level: int) -> tuple[str, str, str | None]:
    """Name a level from the type of each of its units (GADM's ENGTYPE_<n>).

    Returns (singular, plural, note). The singular is the most common non-empty value, lower-cased
    (a tie goes to the alphabetically first). When the level mixes types, `note` lists each with its
    count, for BoundarySet.notes; otherwise it is None. With no usable value ("", "NA", missing)
    the level is called "admin <n>" ("admin <n> units") and the note says so.
    """
    counts = Counter(str(v).strip() for v in values if not _blank(v) and str(v).strip() != "NA")
    if not counts:
        return (f"admin {level}", f"admin {level} units",
                f"level {level}: the source gives no unit type, so the level is called \"admin {level}\"")
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    singular = ranked[0][0].lower()
    note = None
    if len(ranked) > 1:
        mix = ", ".join(f"{k} {v}" for k, v in ranked)
        note = (f"level {level} mixes unit types ({mix}); it is called \"{singular}\" after the most "
                f"common")
    return singular, pluralise(singular), note


# --------------------------------------------------------------------------- validation

def _blank(v) -> bool:
    """True for None, pd.NA, a float NaN or a string of only whitespace."""
    return v is None or v is pd.NA or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == ""


def _ids(values: Iterable) -> str:
    """The first MAX_IDS_IN_MESSAGE values joined by ", ", then "and N more", for error messages."""
    vals = [str(v) for v in values]
    head = ", ".join(vals[:MAX_IDS_IN_MESSAGE])
    more = len(vals) - MAX_IDS_IN_MESSAGE
    return head + (f" and {more} more" if more > 0 else "")


def as_id_strings(series: pd.Series) -> pd.Series:
    """Codes as strings: whole numbers stay whole ("12", not "12.0"); missing stays None."""
    # A shapefile or CSV can store integer codes as floats once a column holds a missing value.
    if pd.api.types.is_float_dtype(series):
        nonnull = series.dropna()
        if len(nonnull) and (nonnull == nonnull.round()).all():
            series = series.astype("Int64")
    return pd.Series([None if _blank(v) else str(v).strip() for v in series], index=series.index, dtype=object)


def _polygonal(geom):
    """The polygonal part of a geometry (after make_valid), or None if it has none."""
    if geom is None or geom.is_empty:
        return None
    if geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom
    if geom.geom_type == "GeometryCollection":
        polys = [g for g in shapely.get_parts(geom) if g.geom_type in ("Polygon", "MultiPolygon")]
        if polys:
            out = shapely.union_all(polys)
            if out.geom_type in ("Polygon", "MultiPolygon") and not out.is_empty:
                return out
    return None


def validate_level(units: gpd.GeoDataFrame, level: int, parent_ids: set[str] | None,
                   label: str = "") -> tuple[gpd.GeoDataFrame, list[str]]:
    """Check one level's units, repair invalid geometry, and return (units, notes).

    `parent_ids` is the set of unit ids one level up (None for level 0). Raises
    BoundaryValidationError at the first broken rule.
    """
    where = f"level {level}" + (f" ({label})" if label else "")
    if not isinstance(units, gpd.GeoDataFrame):
        raise BoundaryValidationError(f"{where}: units is a {type(units).__name__}, not a GeoDataFrame")
    if list(units.columns) != LEVEL_COLUMNS:
        raise BoundaryValidationError(f"{where}: columns are {list(units.columns)}; they must be exactly "
                                      f"{LEVEL_COLUMNS}")
    try:
        active = units.geometry.name
    except AttributeError:
        active = None
    if active != "geometry":
        raise BoundaryValidationError(f"{where}: the active geometry column is {active!r}, not 'geometry'")
    if len(units) == 0:
        raise BoundaryValidationError(f"{where}: has no units")
    if units.crs is None:
        raise BoundaryValidationError(f"{where}: has no CRS; it must be EPSG:4326")
    if units.crs.to_epsg() != 4326:
        raise BoundaryValidationError(f"{where}: CRS is {units.crs.to_string()}; it must be EPSG:4326")

    blank_id = units.index[units["unit_id"].map(_blank)]
    if len(blank_id):
        raise BoundaryValidationError(f"{where}: {len(blank_id)} units have no unit_id (rows {_ids(blank_id)})")
    if not units["unit_id"].map(lambda v: isinstance(v, str)).all():
        raise BoundaryValidationError(f"{where}: unit_id must be a string in every row")
    dup = units["unit_id"][units["unit_id"].duplicated(keep=False)]
    if len(dup):
        raise BoundaryValidationError(f"{where}: unit_id is not unique: {_ids(sorted(set(dup)))}")
    nameless = units["unit_id"][units["name"].map(_blank)]
    if len(nameless):
        raise BoundaryValidationError(f"{where}: {len(nameless)} units have no name: {_ids(nameless)}")

    if parent_ids is None:
        has_parent = units["unit_id"][~units["parent_id"].map(_blank)]
        if len(has_parent):
            raise BoundaryValidationError(f"{where}: level 0 units must have no parent_id, but "
                                          f"{_ids(has_parent)} have one")
    else:
        orphan = units["unit_id"][units["parent_id"].map(_blank)]
        if len(orphan):
            raise BoundaryValidationError(f"{where}: {len(orphan)} units have no parent_id: {_ids(orphan)}")
        missing = units[~units["parent_id"].isin(parent_ids)]
        if len(missing):
            pairs = [f"{u} -> {p}" for u, p in zip(missing["unit_id"], missing["parent_id"], strict=True)]
            raise BoundaryValidationError(f"{where}: {len(missing)} units name a parent_id that is not a "
                                          f"unit one level up: {_ids(pairs)}")

    no_geom = units["unit_id"][[g is None or g.is_empty for g in units.geometry.array]]
    if len(no_geom):
        raise BoundaryValidationError(f"{where}: {len(no_geom)} units have no geometry: {_ids(no_geom)}")
    kinds = units.geometry.geom_type
    wrong = units[~kinds.isin(["Polygon", "MultiPolygon"])]
    if len(wrong):
        pairs = [f"{u} ({k})" for u, k in zip(wrong["unit_id"], wrong.geometry.geom_type, strict=True)]
        raise BoundaryValidationError(f"{where}: geometry must be Polygon or MultiPolygon: {_ids(pairs)}")

    notes: list[str] = []
    invalid = ~units.geometry.is_valid
    if invalid.any():
        units = units.copy()
        repaired_ids = list(units.loc[invalid, "unit_id"])
        fixed = [_polygonal(shapely.make_valid(g)) for g in units.loc[invalid, "geometry"]]
        lost = [u for u, g in zip(repaired_ids, fixed, strict=True) if g is None]
        if lost:
            raise BoundaryValidationError(f"{where}: geometry is invalid and make_valid leaves no polygon: "
                                          f"{_ids(lost)}")
        units.loc[invalid, "geometry"] = gpd.GeoSeries(fixed, index=units.index[invalid], crs=units.crs)
        still = units["unit_id"][~units.geometry.is_valid]
        if len(still):
            raise BoundaryValidationError(f"{where}: geometry still invalid after make_valid: {_ids(still)}")
        notes.append(f"{where}: {len(repaired_ids)} of {len(units)} geometries were invalid and were "
                     f"repaired with shapely.make_valid: {_ids(repaired_ids)}")
    return units, notes


def validate_boundary_set(bs: BoundarySet) -> BoundarySet:
    """Validate every level in order, repairing geometry where needed; add the repair notes to
    bs.notes and return the same BoundarySet holding the repaired units.
    Raises BoundaryValidationError."""
    if not bs.levels:
        raise BoundaryValidationError(f"{bs.provider} {bs.country}: no levels")
    numbers = [lv.level for lv in bs.levels]
    if numbers != list(range(len(bs.levels))):
        raise BoundaryValidationError(f"{bs.provider} {bs.country}: levels are {numbers}; they must be "
                                      f"0, 1, 2, ... in order")
    parent_ids: set[str] | None = None
    repairs = 0
    for lv in bs.levels:
        if not lv.name or not lv.name_plural:
            raise BoundaryValidationError(f"level {lv.level}: the level has no name")
        lv.units, notes = validate_level(lv.units, lv.level, parent_ids, lv.name)
        bs.notes.extend(notes)
        repairs += len(notes)
        parent_ids = set(lv.units["unit_id"])
    if repairs == 0:
        bs.notes.append("geometry: every unit at every level was valid; none was repaired")
    return bs


def make_units(df: gpd.GeoDataFrame, id_col: str, name_col: str, name_alt_col: str | None,
               parent_col: str | None) -> gpd.GeoDataFrame:
    """A units table with exactly LEVEL_COLUMNS, from a source table's columns.

    Missing alternative names ("", "NA", null) become None. With `parent_col` None, parent_id is
    None in every row (level 0). The CRS is kept as it is: callers reproject before validating.
    """
    def alt(v):
        """An alternative name, or None for a blank or GADM's "NA" placeholder."""
        return None if _blank(v) or str(v).strip() == "NA" else str(v).strip()

    def column(values) -> pd.Series:
        """An object-dtype Series, so a missing value stays None, not NaN."""
        return pd.Series(list(values), dtype=object)

    none = [None] * len(df)
    out = gpd.GeoDataFrame({
        "unit_id": column(as_id_strings(df[id_col])),
        "name": column(None if _blank(v) else str(v).strip() for v in df[name_col]),
        "name_alt": column(alt(v) for v in df[name_alt_col]) if name_alt_col else column(none),
        "parent_id": column(as_id_strings(df[parent_col])) if parent_col else column(none),
        "geometry": gpd.GeoSeries(df.geometry.to_numpy(), crs=df.crs),
    }, geometry="geometry", crs=df.crs)
    return out[LEVEL_COLUMNS]


# --------------------------------------------------------------------------- choosing

def get_provider(name: str, **kwargs) -> Provider:
    """The provider called `name` ("ocha", "gadm" or "local"). Keyword arguments go to its
    constructor (`local` needs `levels`: see anora.frame.providers.local.LocalProvider)."""
    key = name.strip().lower()
    if key == "gadm":
        from anora.frame.providers.gadm import GadmProvider
        return GadmProvider(**kwargs)
    if key == "ocha":
        from anora.frame.providers.ocha import OchaProvider
        return OchaProvider(**kwargs)
    if key == "local":
        from anora.frame.providers.local import LocalProvider
        return LocalProvider(**kwargs)
    raise ValueError(f"unknown boundary provider {name!r}; the providers are {', '.join(PROVIDER_NAMES)}")


def choose_provider(country: str, requested: str | None = None) -> tuple[Provider, str]:
    """Which provider a new project uses, and one sentence saying why (spec 4.4).

    With nothing requested: OCHA when its `describe` says HDX has a COD-AB for the country, else
    GADM. A requested provider is used as asked; `ocha` for a country without a COD-AB raises
    ProviderUnavailable and never falls back to GADM. `local` cannot be chosen here (it needs a
    level mapping). A network failure while asking HDX raises anora.fetch.FetchError: it says
    nothing about whether the country has a COD-AB, so it does not decide the choice.
    """
    iso3 = country.strip().upper()
    if requested is not None:
        key = requested.strip().lower()
        if key == "local":
            raise ValueError("the local provider needs its level mapping: use get_provider('local', levels=...)")
        p = get_provider(key)
        if key == "ocha":
            d = p.describe(iso3)
            if not d.get("available"):
                raise ProviderUnavailable(f"OCHA has no COD-AB for {iso3}, and --provider ocha does not fall "
                                          f"back to GADM. {d.get('note', '')}".rstrip())
            return p, f"OCHA COD-AB is used because it was requested and HDX has it for {iso3} ({d['url']})."
        return p, f"GADM {p.version} is used because it was requested."

    ocha = get_provider("ocha")
    d = ocha.describe(iso3)
    if d.get("available"):
        return ocha, (f"OCHA COD-AB is used because HDX has it for {iso3} ({d['url']}); OCHA is preferred "
                      f"where it exists, for its official boundaries and stable P-codes, and "
                      f"--provider gadm overrides it.")
    gadm = get_provider("gadm")
    return gadm, f"GADM {gadm.version} is used because OCHA has no COD-AB for {iso3}: {d.get('note', '')}"


__all__ = [
    "LEVEL_COLUMNS",
    "PROVIDER_NAMES",
    "BoundaryLevel",
    "BoundarySet",
    "BoundaryValidationError",
    "ProviderUnavailable",
    "as_id_strings",
    "choose_provider",
    "get_provider",
    "level_name_from_types",
    "make_units",
    "pluralise",
    "pluralise_word",
    "validate_boundary_set",
    "validate_level",
]
