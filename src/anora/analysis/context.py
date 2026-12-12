"""The statistics Context of a project: its frame (build/frame/) joined with its data layers.

project_context(frame_dir, layers, codebook, level_keys) reads what the frame wrote (frame.json,
units.parquet, neighbours.parquet, crosswalk.parquet; anora.frame.io) and returns the Context that
anora.stats.run_spec and the code generators take:

- units: one per level >= 1, named by its level key, plus "hex" for the H3 grid (when the frame has
  one), finest first;
- tables: each level's ids and names in units.parquet's order, with one column per layer value
  column (None where a unit has no row);
- geometry: contiguity from neighbours.parquet (or, with contiguity="vertex", the viewer's
  shared-vertex rule), the H3 ring for hexagons; centroids by anora.spatial.geometry;
- group_ids from the parent chain (the crosswalk for hexagons); clusters and fixed effects by every
  level above the unit;
- variables from the codebook: good from direction, count, population (-> Poisson exposure).

Level keys name the levels in specifications and are written into generated Stata, R and Python
as identifiers, so each is a valid identifier of at most MAX_KEY characters (owner's decision,
1 December 2026: an editable `[levels] keys` in anora.toml, defaulting to short slugs of the level
names; reading anora.toml is the caller's job, so the keys arrive as an argument).
"""
from __future__ import annotations

import json
import math
import re
import tomllib
import unicodedata
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import mapping

from anora.frame.providers import pluralise
from anora.spatial.geometry import centroid_hex, centroid_polygon, contiguity_hex, contiguity_polygons
from anora.stats.context import Context, UnitGeometry, UnitTable, Variable

HEX = "hex"
# Stata names are at most 32 characters and the generated do-file prefixes a group with "g_".
MAX_KEY = 30
# Conley distance cutoffs in km offered for standard errors (Context.cuts).
CUTS = [50, 100, 200, 500]
_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
# Names the generated code uses itself (id, y, x1.., c1.., touse, d, m, constant), Stata's and R's
# reserved words, and the grid's own unit.
_RESERVED = {
    HEX, "id", "y", "touse", "d", "m", "constant", "if", "in", "int", "long", "byte", "float", "double",
    "str", "strl", "using", "with", "else", "repeat", "while", "function", "for", "next", "break", "true",
    "false", "null", "na", "nan", "inf",
}
# x1.. and c1.. are the names the generated code gives regressors and controls.
_GENERATED = re.compile(r"^[xc]\d+$", re.IGNORECASE)
# A codebook "direction" in any of its spellings -> True when a higher value is better.
_GOOD = {
    "higher is better": True, "higher_is_better": True, "higher": True, "up": True, "+": True,
    "positive": True, "good": True, "lower is better": False, "lower_is_better": False, "lower": False,
    "down": False, "-": False, "negative": False, "bad": False,
}


# ---- level keys -----------------------------------------------------------------------------------

def slug(name: str) -> str:
    """A short identifier from a level name: "province or territory" -> "province_or_territory".

    ASCII letters, digits and "_", starting with a letter, at most MAX_KEY characters. Empty when
    the name has no Latin letter or digit at all (resolve_level_keys then uses "level<n>").
    """
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    if s and not s[0].isalpha():  # a key starts with a letter (_KEY); R names cannot start with a digit
        s = "l_" + s
    return s[:MAX_KEY].rstrip("_")


def _key_problem(k) -> str | None:
    """Why k cannot be a level key, or None when it can."""
    if not isinstance(k, str) or not _KEY.match(k):
        return "a key starts with a letter and holds only letters, digits and _"
    if len(k) > MAX_KEY:
        return f"a key is at most {MAX_KEY} characters (Stata's 32 less the g_ prefix)"
    if k.lower() in _RESERVED or _GENERATED.match(k):
        return "the generated code or Stata/R uses this name itself"
    return None


def resolve_level_keys(level_names: dict[int, str], keys: dict | None = None) -> dict[int, str]:
    """{level: key} for every level >= 1: keys[level] where given (anora.toml [levels] keys, whose
    TOML keys may be strings), else slug(level name), made unique. Raises ValueError for a given key
    that is not a valid identifier, or two levels with one key."""
    given = {int(k): v for k, v in (keys or {}).items()}
    out: dict[int, str] = {}
    for lv in sorted(int(x) for x in level_names if int(x) >= 1):
        if lv in given:
            k = given[lv]
            why = _key_problem(k)
            if why:
                raise ValueError(f"[levels] keys: {k!r} for level {lv} cannot be used: {why}")
        else:
            k = slug(level_names[lv]) or f"level{lv}"
            # A slug that is reserved or taken by a coarser level gets its level number appended.
            if _key_problem(k) or k in out.values():
                k = f"{k[:MAX_KEY - 4]}_l{lv}" if k[0].isalpha() else f"level{lv}"
        if k in out.values():
            raise ValueError(f"[levels] keys: {k!r} names two levels")
        out[lv] = k
    return out


# ---- reading the project -------------------------------------------------------------------------

def _id(v) -> str | None:
    """A unit id from a Parquet column: None for a missing one.

    shortcut: the frame writes some missing ids as the text "None"/"nan" (pandas' astype("str")), so
    those strings count as missing; a unit really called "None" would be lost, which no boundary
    file seen so far has.
    """
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = str(v)
    return None if s in ("", "None", "nan", "<NA>") else s


def _direction(v) -> bool | None:
    """A codebook direction as True (higher is better), False, or None when absent or unrecognised."""
    if isinstance(v, bool):
        return v
    return _GOOD.get(str(v).strip().lower()) if v is not None else None


def _codebook_of(key: str, data: dict) -> dict[str, dict]:
    """A recipe's codebook fields per variable key, from its [[columns]] (anora.ingest.recipe:
    name, label, unit, direction, count, population, rate, year, native_level, caveat)."""
    cols = data.get("columns")
    if not isinstance(cols, list):
        return {}
    # The dataset's title names the group its variables are listed under (without one: the layer's key,
    # project_context's default).
    title = str((data.get("source") or {}).get("title") or "").strip()
    group = {"group": title} if title else {}
    # A column named "value" is the layer's single variable, so it takes the layer's key.
    return {(key if c["name"] == "value" else str(c["name"])): {**group, **{k: v for k, v in c.items() if k != "name"}}
            for c in cols if isinstance(c, dict) and "name" in c}


def load_layers(project_dir) -> tuple[dict[str, pd.DataFrame], dict[str, dict]]:
    """(layers, codebook) from build/layers/<key>.parquet and recipes/<key>.toml. A layer's level
    (the recipe's [match] level) goes into df.attrs["level"]; a layer without a recipe has no
    codebook fields and is joined at every level holding its ids; a recipe without a layer (its
    import has a FAIL) is ignored."""
    root = Path(project_dir)
    layers: dict[str, pd.DataFrame] = {}
    codebook: dict[str, dict] = {}
    for p in sorted((root / "build" / "layers").glob("*.parquet")):
        df = pd.read_parquet(p)
        layers[p.stem] = df
        r = root / "recipes" / f"{p.stem}.toml"
        if r.is_file():
            data = tomllib.loads(r.read_text(encoding="utf-8"))
            codebook.update(_codebook_of(p.stem, data))
            # A variable kept from code (anora.workbench) keeps its level in [code].
            level = (data.get("match") or data.get("code") or {}).get("level")
            if isinstance(level, int) and not isinstance(level, bool):
                df.attrs["level"] = level
    return layers, codebook


def _value_columns(df: pd.DataFrame) -> list[str]:
    """A layer's variables: its numeric, non-boolean columns other than unit_id."""
    return [c for c in df.columns if c != "unit_id" and pd.api.types.is_numeric_dtype(df[c])
            and not pd.api.types.is_bool_dtype(df[c])]


def _join(tables: dict[str, UnitTable], layers: dict[str, pd.DataFrame],
          keys: dict[int, str]) -> dict[str, tuple[str, str]]:
    """Add every layer's value columns to the table of its level (df.attrs["level"]), or, with no
    level given, to every table holding its ids. Returns {variable key: (layer key, column)}; a
    column called "value" takes its layer's key."""
    where: dict[str, tuple[str, str]] = {}
    for lk, df in layers.items():
        lv = df.attrs.get("level")
        # No level: try every table; a table gets the column only where some id matches (below).
        targets = list(tables.values()) if lv is None else [tables[keys[lv]]] if lv in keys else []
        if "unit_id" not in df.columns:
            raise ValueError(f"layer {lk}: no unit_id column")
        ids = df["unit_id"].map(_id)
        df, ids = df[ids.notna()], ids[ids.notna()]  # a row without a unit id cannot be placed
        dup = sorted({str(x) for x in ids[ids.duplicated(keep=False)]})
        if dup:
            raise ValueError(f"layer {lk}: two rows for one unit ({', '.join(dup[:5])}); rows are never summed")
        for col in _value_columns(df):
            key = lk if col == "value" else str(col)
            if key in where:
                raise ValueError(f"the column {key} is in two layers: {where[key][0]} and {lk}")
            where[key] = (lk, col)
            s = pd.Series(df[col].to_numpy(), index=ids.to_numpy())
            for t in targets:
                v = s.reindex(t.ids)
                if v.notna().any():
                    t.columns[key] = [None if pd.isna(x) else x for x in v.tolist()]
    return where


def project_context(frame_dir, layers: dict[str, pd.DataFrame], codebook: dict[str, dict],
                    level_keys: dict | None = None, *, contiguity: str = "frame", knn_mean_lat: bool = True,
                    fragility_unit: str | None = None) -> Context:
    """The Context of a built frame and its data layers.

    layers: {layer key: DataFrame with unit_id and numeric value columns}; unit ids may be from any
    level or H3 cells. codebook: {variable key: {label, direction, count, population, group, ...}}.
    level_keys: {level: key} from anora.toml [levels] keys (default: slugs of the level names).
    contiguity: "frame" (neighbours.parquet: polygons sharing any point) or "vertex" (the Shrines
    viewer's rule: sharing a boundary vertex). knn_mean_lat: k-nearest-neighbour weights scale
    longitude by the cosine of the sample's mean latitude (False: cos 30 degrees, the viewer's).
    fragility_unit: anora.toml [analysis] fragility_unit, the unit the fragility check drops.
    """
    if contiguity not in ("frame", "vertex"):
        raise ValueError(f"contiguity must be 'frame' or 'vertex', got {contiguity!r}")
    fd = Path(frame_dir)
    meta = json.loads((fd / "frame.json").read_text(encoding="utf-8"))
    names = {int(k): v for k, v in meta["level_names"].items()}
    plural = {int(k): v for k, v in meta.get("level_names_plural", {}).items()}
    keys = resolve_level_keys(names, level_keys)
    levels = sorted(keys)                       # 1 = the coarsest
    if not levels:
        raise ValueError(f"{fd}: the frame has no level below the country")
    units_df = gpd.read_parquet(fd / "units.parquet")
    nb_df = pd.read_parquet(fd / "neighbours.parquet") if contiguity == "frame" else None

    tables: dict[str, UnitTable] = {}
    geometry: dict[str, UnitGeometry] = {}
    parent: dict[int, dict[str, str | None]] = {}
    group_ids: dict[str, dict[str, list]] = {}
    for lv in levels:
        k = keys[lv]
        rows = units_df[units_df["level"] == lv]
        ids = [_id(x) for x in rows["unit_id"]]
        parent[lv] = dict(zip(ids, (_id(x) for x in rows["parent_id"])))
        polys = [mapping(g) for g in rows.geometry]
        if nb_df is not None:
            at = {x: i for i, x in enumerate(ids)}
            nb: list[list[int]] = [[] for _ in ids]
            sub = nb_df[nb_df["level"] == lv]
            for a, b in zip(sub["unit_id"].astype(str), sub["neighbour_id"].astype(str)):
                if a in at and b in at:
                    nb[at[a]].append(at[b])
            cont = [sorted(set(x)) for x in nb]  # a pair listed twice counts once
        else:
            cont = contiguity_polygons(polys)
        tables[k] = UnitTable(k, ids, [str(x) for x in rows["name"]])
        # own ids, then each level above along the parent chain
        chain = {k: list(ids)}
        cur = list(ids)
        for up in range(lv - 1, 0, -1):
            cur = [parent[up + 1].get(x) if x else None for x in cur]
            chain[keys[up]] = cur
        group_ids[k] = chain
        geometry[k] = UnitGeometry(k, cont, [centroid_polygon(p) for p in polys], [], [], polys)

    cw_path = fd / "crosswalk.parquet"
    cw = pd.read_parquet(cw_path) if cw_path.is_file() else None
    has_hex = cw is not None and len(cw) > 0
    if has_hex:
        hids = [str(x) for x in cw["h3_id"]]
        tables[HEX] = UnitTable(HEX, hids, [f"hexagon {c}" for c in hids])
        col = {lv: f"unit_id_l{lv}" for lv in levels}
        # One unit_id_l<n> column per level; a level missing from the crosswalk leaves hexagons ungrouped.
        group_ids[HEX] = {keys[lv]: ([_id(x) for x in cw[col[lv]]] if col[lv] in cw.columns else [None] * len(hids))
                          for lv in levels}
        group_ids[HEX][HEX] = hids
        geometry[HEX] = UnitGeometry(HEX, contiguity_hex(hids), [centroid_hex(c) for c in hids], [], [], None)

    # Finest first: hexagons, then the levels from the deepest up.
    units = ([HEX] if has_hex else []) + [keys[lv] for lv in reversed(levels)]
    top = keys[levels[0]]
    second = keys[levels[1]] if len(levels) > 1 else None
    for u, g in geometry.items():
        # The viewer's dist/prov, kept filled for code that still reads them.
        g.prov = group_ids[u][top]
        g.dist = group_ids[u].get(second) if second else [None] * len(tables[u])
        if g.dist is None:
            g.dist = [None] * len(tables[u])

    where = _join(tables, layers, keys)
    variables: dict[str, Variable] = {}
    expo: list[str] = []
    for key, (lk, _) in where.items():
        cb = codebook.get(key) or {}
        have = [u for u in units if key in tables[u].columns]
        variables[key] = Variable(key, str(cb.get("label") or key), str(cb.get("group") or lk), have,
                                  _direction(cb.get("direction")), bool(cb.get("count", False)), lk,
                                  bool(cb.get("rate", False)))
        if cb.get("population"):
            expo.append(key)

    # A level groups the hexagons and every finer level, never itself or a coarser one.
    groups = {keys[lv]: [u for u in units if u == HEX or (u in keys.values() and _level(keys, u) > lv)]
              for lv in levels}
    unit1 = {keys[lv]: names[lv] for lv in levels}
    unitn = {keys[lv]: plural.get(lv) or pluralise(names[lv]) for lv in levels}
    unit1[HEX], unitn[HEX] = "hexagon", "hexagons"
    return Context(
        units=units, unit1=unit1, unitn=unitn, tables=tables, geometry=geometry, variables=variables,
        groups=groups, fe_at={g: list(v) for g, v in groups.items()}, expo=expo, cuts=list(CUTS),
        group_ids=group_ids, top_group=top, fragility_rule="share", fragility_unit=fragility_unit,
        code_header="Anora", knn_mean_lat=knn_mean_lat, level_of={k: lv for lv, k in keys.items()},
    )


def _level(keys: dict[int, str], k: str) -> int:
    """The level number of level key k."""
    return next(lv for lv, v in keys.items() if v == k)


def project_context_for(project_dir, level_keys: dict | None = None, *, fragility_unit: str | None = None,
                        contiguity: str = "frame") -> Context:
    """project_context for a project folder: build/frame/ with build/layers/ and recipes/."""
    root = Path(project_dir)
    layers, codebook = load_layers(root)
    return project_context(root / "build" / "frame", layers, codebook, level_keys, contiguity=contiguity,
                           fragility_unit=fragility_unit)
