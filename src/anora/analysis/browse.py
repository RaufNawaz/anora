"""The data browser (spec docs/SPEC_WORKBENCH.md, 7 A): one page of the joined table at a unit level, as the
analysis sees it (ctx.tables[unit]: ids, names, one column per variable), sorted and filtered.

rows(ctx, unit, ...) returns {unit, total, matched, offset, limit, columns, rows}: the columns are the variables at
the unit (only one dataset's with dataset=), ordered by label then key as Project.variables lists them; each row is
{id, name, values} with values aligned with the columns. The server pages (a level can hold about 125,000
hexagons), so at most PAGE_MAX rows are built. A blinded variable's values never leave here: its column comes back
with blinded true and every value None, and sorting by it is refused, so the app, the scripting API and any later
caller get the same answer.
"""
from __future__ import annotations

import math

from anora.analysis.explore import ExploreError
from anora.stats.context import Context

PAGE_MAX = 500


def _value(x):
    """A cell as JSON can carry it: None for a missing value, NaN or infinity."""
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else x


def rows(ctx: Context, unit: str, *, dataset: str | None = None, blinded=frozenset(),
         codebook: dict | None = None, sort: str | None = None, desc: bool = False, q: str = "", offset: int = 0,
         limit: int = 100, retired=frozenset()) -> dict:
    """A page of the table at unit. sort: a column's key, "name" or "id" (None: the table's own order); missing
    values come last whichever way, ties keep the table's order. q: part of a unit's name or id, any case. limit is
    clamped to 1..PAGE_MAX; an offset past the end gives no rows. codebook ({key: {unit, ...}}) adds each column's
    unit of measure. retired: datasets (recipes/retired.tsv, anora.ingest.remove) left out of the every-variable
    table, as from every picker; a dataset asked for by name is shown, retired or not. Raises ExploreError for an
    unknown unit or sort key, a sort by a blinded column, or a negative offset."""
    if unit not in ctx.units:
        raise ExploreError(f"no unit {unit!r}; the units are {', '.join(ctx.units)}")
    if offset < 0:
        raise ExploreError("the offset cannot be negative")
    t = ctx.tables[unit]
    vs = sorted((v for v in ctx.variables.values() if unit in v.units
                 and (v.layer == dataset if dataset is not None else v.layer not in retired)),
                key=lambda v: (v.label.lower(), v.key))
    measure = lambda k: str(((codebook or {}).get(k) or {}).get("unit") or "")
    columns = [{"key": v.key, "label": v.label, "dataset": v.layer, "measure": measure(v.key),
                "blinded": v.key in blinded} for v in vs]
    idx = list(range(len(t)))
    if q:
        s = q.lower()
        idx = [i for i in idx if s in t.names[i].lower() or s in str(t.ids[i]).lower()]
    if sort is not None:
        if sort in blinded:
            raise ExploreError(f"{sort} is blinded by the plan until it is sealed: it cannot be sorted by")
        if sort in ("name", "id"):
            key = (t.names if sort == "name" else t.ids).__getitem__
        elif any(c["key"] == sort for c in columns):
            key = lambda i: _value(t.value(sort, i))
        else:
            raise ExploreError(f"no column {sort!r} at the {ctx.unitn.get(unit, unit)}")
        # Python's sort is stable even reversed, so ties keep the table's order; the missing go after either way.
        have = sorted((i for i in idx if key(i) is not None), key=key, reverse=desc)
        idx = have + [i for i in idx if key(i) is None]
    limit = max(1, min(limit, PAGE_MAX))
    keys = [None if c["blinded"] else c["key"] for c in columns]
    page = [{"id": t.ids[i], "name": t.names[i],
             "values": [None if k is None else _value(t.value(k, i)) for k in keys]} for i in idx[offset:offset + limit]]
    return {"unit": unit, "total": len(t), "matched": len(idx), "offset": offset, "limit": limit,
            "columns": columns, "rows": page}
