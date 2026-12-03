"""The data an analysis runs on: one table and one set of spatial structures per unit level.

Everything in anora.stats, anora.spatial and anora.codegen takes a Context as its first argument
where the viewer's JavaScript read page-wide globals (D, CJV, feats(u), adminOf(u), coordsOf(u),
contiguity(u), UNIT1, UNITN, GROUPS, FE_AT, EXPO, LAHORE, CUTS, MIN_DF).

A Context is plain data. anora.analysis.context.project_context builds one from a project on disk;
the parity tests build one from the recorded goldens (tests/parity/pk.py).

Every field added after Phase 0 is optional and its default is the Pakistan viewer's behaviour, so
pk_context() and the goldens are untouched by it (docs/BUILD_GUIDE.md section 5).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class Variable:
    """One variable a test may use (the viewer's CJV[key])."""

    key: str
    label: str
    group: str
    units: list[str]                 # the unit levels it exists at
    good: bool | None = None         # True: higher is better; False: worse; None: no direction
    count: bool | None = None        # a count (Poisson allowed); None: the viewer's rule, a key starting n_
    layer: str | None = None         # the project layer (build/layers/<layer>.parquet) holding it
    rate: bool = False               # the codebook marks it a rate or share (no share of its total)

    def is_count(self) -> bool:
        """A count outcome Poisson may use: the codebook's flag, else the viewer's n_ key prefix."""
        return self.key.startswith("n_") if self.count is None else self.count


@dataclass
class UnitTable:
    """Every unit of one level, in a fixed order, with its values (the viewer's feats(u)).

    columns[key][i] is unit i's value: a float or int, or None when missing. A key absent from
    columns is missing for every unit. Position i is the unit's index everywhere else (idx,
    contiguity, centroids, dist, prov).
    """

    unit: str
    ids: list[str]
    names: list[str]
    columns: dict[str, list] = field(default_factory=dict)

    def __len__(self) -> int:
        """The number of units."""
        return len(self.ids)

    def value(self, key: str, i: int):
        """Unit i's value of key; None when missing or when the table has no such column."""
        col = self.columns.get(key)
        return None if col is None else col[i]


@dataclass
class UnitGeometry:
    """Spatial structures of one level, index-aligned with its UnitTable."""

    unit: str
    contiguity: list[list[int]]              # neighbour indices, ascending (the viewer's contiguity(u))
    centroids: list[list[float]]             # [lon, lat] in degrees (coordsOf(u))
    dist: list[str | None]                   # the district id holding each unit (adminOf(u).dist)
    prov: list[str | None]                   # the province id holding each unit (adminOf(u).prov)
    polygons: list[dict] | None = None       # GeoJSON geometry per unit; None for hexagons


@dataclass
class Context:
    """Every table, geometry, variable and setting a test reads; one per project (or per golden set)."""

    units: list[str]                        # finest first: ["hex", "tehsil", "district", "province"]
    unit1: dict[str, str]                    # singular, in messages: {"hex": "hexagon", ...}
    unitn: dict[str, str]                    # plural, in messages: {"hex": "populated hexagons", ...}
    tables: dict[str, UnitTable]
    geometry: dict[str, UnitGeometry]
    variables: dict[str, Variable]
    groups: dict[str, list[str]]             # GROUPS: clusters by this level are allowed at these units
    fe_at: dict[str, list[str]]              # FE_AT: fixed effects by this level are allowed at these units
    expo: list[str]                          # EXPO: population columns allowed as a Poisson exposure
    cuts: list[float]                        # CUTS: Conley cutoffs in km
    hex_max_cut: float = 200.0               # hexagons use only the cutoffs up to this (cutsFor)
    min_df: int = 10                         # MIN_DF: no inference below this many residual df
    placebo_r: int = 200                     # PLACEBO_R
    sc_max_c: int = 6                        # SC_MAX_C: controls varied in the specification curve
    lahore: str | None = None                # LAHORE: the district the fragility check refits without
    km: float = 6371.0088 * math.pi / 180    # KM: kilometres per degree (111.1950802335329)
    # ---- after Phase 0; each default is the viewer's Pakistan behaviour ----
    group_ids: dict[str, dict[str, list[str | None]]] | None = None  # unit -> group -> id per unit; None: dist/prov
    top_group: str | None = None             # the coarsest group (leave-one-out, the curve's fixed effects); None: province
    fragility_rule: str = "lahore"           # "lahore": drop ctx.lahore; "share": the level-up unit with most of x1
    fragility_unit: str | None = None        # with "share": always drop this unit instead (anora.toml fragility_unit)
    code_header: str = "the Shrines and Welfare viewer"  # "* Test #1 from <this>, recorded ..." in generated code
    knn_mean_lat: bool = False               # k-nearest distances scale longitude by cos(mean latitude), not cos(30)
    level_of: dict[str, int] | None = None   # unit key -> the frame's level number (a project's Context)

    def has(self, key: str, u: str) -> bool:
        """The viewer's cjHas(key, u)."""
        v = self.variables.get(key)
        return v is not None and u in v.units

    def label(self, key: str) -> str:
        """The viewer's cjLab(key)."""
        v = self.variables.get(key)
        return v.label if v is not None else key

    def cuts_for(self, u: str) -> list[float]:
        """The viewer's cutsFor(u)."""
        return [c for c in self.cuts if c <= self.hex_max_cut] if u == "hex" else list(self.cuts)

    def group_of(self, g: str, u: str) -> list[str | None]:
        """The viewer's groupOf(g, u): each unit's province or district id (group_ids[u][g] when set)."""
        if self.group_ids is not None:
            return self.group_ids[u][g]
        geo = self.geometry[u]
        return geo.prov if g == "province" else geo.dist

    def group_label(self, g, plural: bool = False):
        """A group as messages name it: the level's name for a known group, else g as it is (and
        g + "s" in the plural). For Pakistan both are the key itself ("district", "districts")."""
        if isinstance(g, str) and g in self.groups:
            return (self.unitn if plural else self.unit1).get(g, g + "s" if plural else g)
        return g + "s" if plural else g
