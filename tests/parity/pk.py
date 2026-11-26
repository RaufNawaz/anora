"""The Pakistan Context, built from the recorded goldens. Import pk_context() in parity tests."""
import copy
from functools import lru_cache

import goldens

from anora.stats.context import Context, UnitGeometry, UnitTable, Variable

UNITS = ["hex", "tehsil", "district", "province"]


@lru_cache(maxsize=1)
def _base() -> Context:
    m = goldens.load("meta.json")
    tables, geometry = {}, {}
    for u in UNITS:
        t = goldens.load(f"tables/{u}.json.gz")
        g = goldens.load(f"geometry/{u}.json.gz")
        polys = None if u == "hex" else goldens.load(f"geometry/{u}_polygons.json.gz")["geometry"]
        tables[u] = UnitTable(u, t["ids"], t["names"], t["columns"])
        geometry[u] = UnitGeometry(u, g["contiguity"], g["centroids"], g["dist"], g["prov"], polys)
    return Context(
        units=UNITS,
        unit1={"hex": "hexagon", "tehsil": "tehsil", "district": "district", "province": "province"},
        unitn={"hex": "populated hexagons", "tehsil": "tehsils", "district": "districts", "province": "provinces"},
        tables=tables,
        geometry=geometry,
        variables={v["key"]: Variable(v["key"], v["label"], v["group"], v["units"], v["good"]) for v in m["variables"]},
        groups=m["GROUPS"],
        fe_at=m["FE_AT"],
        expo=m["EXPO"],
        cuts=m["CUTS"],
        min_df=m["MIN_DF"],
        placebo_r=m["PLACEBO_R"],
        sc_max_c=m["SC_MAX_C"],
        lahore=m["LAHORE"],
        km=m["KM"],
    )


def pk_context() -> Context:
    """A fresh Context each call: tests may add a composite column without affecting each other.

    The big tables are shared read-only except `columns` and `variables`, which are shallow-copied.
    """
    b = _base()
    c = copy.copy(b)
    c.tables = {u: UnitTable(t.unit, t.ids, t.names, dict(t.columns)) for u, t in b.tables.items()}
    c.variables = dict(b.variables)
    return c
