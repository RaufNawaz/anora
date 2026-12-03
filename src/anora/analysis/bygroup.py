"""One variable summarised within each province or district (Stata's tabstat, by(); a box plot over the groups):
per group n, mean, sd (n - 1), min, quartiles and max over the units with a value. Descriptive, like explore().
"""
from __future__ import annotations

import numpy as np

from anora.analysis.explore import ExploreError, column
from anora.stats.context import Context

MAX_GROUPS = 200


def group_names(ctx: Context, unit: str, group: str) -> dict:
    """{group id: its name} for a grouping the unit takes (shared with anora.analysis.inequality). ExploreError for a
    grouping the unit cannot take."""
    if group not in ctx.groups or unit not in ctx.groups[group]:
        allowed = [g for g, us in ctx.groups.items() if unit in us]
        raise ExploreError(f"no {group} groups at the {ctx.unitn.get(unit, unit)}; "
                           f"the groupings here are {', '.join(allowed) or 'none'}")
    tab = ctx.tables.get(group)
    return dict(zip(tab.ids, tab.names, strict=True)) if tab is not None else {}


def by_group(ctx: Context, unit: str, x: str, tf: str, group: str) -> dict:
    """{unit, units, key, tf, label, group, name, plural, n, missing, no_group, rows: [{id, name, n, mean, sd, min,
    q25, median, q75, max}]}, rows sorted by name. ExploreError for a grouping the unit cannot take, or more than
    MAX_GROUPS groups."""
    names = group_names(ctx, unit, group)
    vals = column(ctx, unit, x, tf)
    ids = ctx.group_of(group, unit)
    by: dict[str, list[float]] = {}
    no_group = 0
    for v, g in zip(vals, ids, strict=True):
        if v is None:
            continue
        if not g:  # a unit outside every group is counted in no_group, not silently dropped
            no_group += 1
            continue
        by.setdefault(g, []).append(v)
    if len(by) > MAX_GROUPS:
        raise ExploreError(f"{len(by):,} {ctx.group_label(group, True)}: a summary here is limited to {MAX_GROUPS}")
    rows = []
    for g, a in by.items():
        a = np.asarray(a, dtype=np.float64)
        q = np.quantile(a, [0, 0.25, 0.5, 0.75, 1])
        rows.append({"id": g, "name": names.get(g, g), "n": len(a), "mean": float(a.mean()),
                     "sd": float(a.std(ddof=1)) if len(a) > 1 else None, "min": float(q[0]), "q25": float(q[1]),
                     "median": float(q[2]), "q75": float(q[3]), "max": float(q[4])})
    rows.sort(key=lambda r: str(r["name"]))
    return {"unit": unit, "units": ctx.unitn.get(unit, unit), "key": x, "tf": tf, "label": ctx.variables[x].label,
            "group": group, "name": ctx.group_label(group), "plural": ctx.group_label(group, True),
            "n": sum(r["n"] for r in rows), "missing": sum(v is None for v in vals), "no_group": no_group,
            "rows": rows}
