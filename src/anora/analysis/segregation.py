"""How unevenly two counts (two groups' populations, say) are spread over the units, as Stata's seg and dissim (R's
OasisR, segregation): Duncan's dissimilarity index D, the isolation of each group and its exposure to the other
(Bell's P*), and Theil's entropy index H; with a grouping, each index within each group (province or district) beside
the overall one. Descriptive, like explore(): no p-values. Every index depends on the units drawn (the modifiable areal
unit problem): smaller units find more of it.

The two counts must be separate groups of the same kind (two religions' or castes' populations, girls' and boys'
enrolment): each unit's total is taken as a + b, so a group paired with a population that already holds it gives
wrong numbers (D comes out (1 - P) times the right one). Pair the group with the rest of the population instead.

With a_i and b_i the two counts in unit i, t_i = a_i + b_i, A, B, T their totals, P = A / T:
  D      = 1/2 sum |a_i / A - b_i / B|            the share of either that would have to move to even it out
  xPx    = sum (a_i / A)(a_i / t_i)               the share of A in the average A member's unit (isolation)
  xPy    = sum (a_i / A)(b_i / t_i)               the share of B there (exposure); xPx + xPy = 1
  H      = sum t_i (E - E_i) / (T E)              E the entropy of P, E_i of a_i / t_i (0 log 0 = 0)
"""
from __future__ import annotations

import numpy as np

from anora.analysis.bygroup import MAX_GROUPS, group_names
from anora.analysis.explore import ExploreError, column
from anora.stats.context import Context


def _entropy(p):
    """-p log p - (1 - p) log(1 - p), 0 at p = 0 or 1."""
    p = np.asarray(p, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        return -np.where(p > 0, p * np.log(p), 0.0) - np.where(p < 1, (1 - p) * np.log1p(-p), 0.0)


def indices(a, b) -> dict | None:
    """{units, total_a, total_b, d, isolation_a, exposure_ab, isolation_b, exposure_ba, h} of counts a, b >= 0 over
    units with t > 0; None when either total is 0 (no index defined). D and H exactly 0 when every unit holds the two
    in one ratio (not rounding noise of either sign)."""
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    top = max(a.max(initial=0), b.max(initial=0))
    a, b = (a / top, b / top) if top > 0 else (a, b)   # every index is scale-free; this keeps the totals finite
    t = a + b
    a, b, t = a[t > 0], b[t > 0], t[t > 0]
    A, B, T = a.sum(), b.sum(), t.sum()
    if A == 0 or B == 0:
        return None
    E = float(_entropy(A / T))
    even = np.ptp(a / t) <= 1e-12                      # one ratio everywhere: no unevenness at all
    return {"units": len(t), "total_a": float(A * top), "total_b": float(B * top),
            "d": 0.0 if even else float(np.abs(a / A - b / B).sum() / 2),
            "isolation_a": float((a / A) @ (a / t)), "exposure_ab": float((a / A) @ (b / t)),
            "isolation_b": float((b / B) @ (b / t)), "exposure_ba": float((b / B) @ (a / t)),
            "h": 0.0 if even else float(t @ (E - _entropy(a / t)) / (T * E))}


def segregation(ctx: Context, unit: str, a: str, b: str, group: str | None = None) -> dict:
    """{unit, units, a, b (the keys), a_label, b_label, n, missing, empty, **indices() but units, groups: None or
    {group, name, plural, no_group, rows: [{id, name, **indices()}] (groups with both counts only), without (groups
    where one of the two is 0 throughout, left out)}}. a and b must be separate groups (see the module). missing:
    units without both counts; empty: units where both are 0 (they hold no one, so count in no index). ExploreError
    for the same variable twice, a negative count, a total of 0, or a grouping the unit cannot take or over
    MAX_GROUPS groups."""
    if a == b:
        raise ExploreError("name two different counts")
    va, vb = column(ctx, unit, a, "none"), column(ctx, unit, b, "none")
    keep = [i for i, (x, y) in enumerate(zip(va, vb, strict=True)) if x is not None and y is not None]
    ya = np.array([va[i] for i in keep], dtype=np.float64)
    yb = np.array([vb[i] for i in keep], dtype=np.float64)
    if (ya < 0).any() or (yb < 0).any():
        raise ExploreError("segregation indices are of counts (people, households), 0 or above; one has negative values")
    r = indices(ya, yb)
    if r is None:
        raise ExploreError("one of the two counts is 0 in every unit with both")
    out = {"unit": unit, "units": ctx.unitn.get(unit, unit), "a": a, "b": b, "a_label": ctx.variables[a].label,
           "b_label": ctx.variables[b].label, "missing": len(va) - len(keep), "empty": int(((ya + yb) == 0).sum()),
           **{k: v for k, v in r.items() if k != "units"}, "n": r["units"], "groups": None}
    if group is None:
        return out
    names = group_names(ctx, unit, group)
    gid = ctx.group_of(group, unit)
    g = np.array([gid[i] or "" for i in keep], dtype=object)
    inside = g != ""
    labels, gi = np.unique(g[inside], return_inverse=True)   # sorted; == on int codes, not per-item object compares
    if len(labels) > MAX_GROUPS:
        raise ExploreError(f"{len(labels):,} {ctx.group_label(group, True)}: a split here is limited to {MAX_GROUPS}")
    rows, without = [], 0
    ya, yb = ya[inside], yb[inside]                    # the units in a group, as gi counts them
    for j, lab in enumerate(labels.tolist()):
        ri = indices(ya[gi == j], yb[gi == j])
        if ri is None:                               # one of the two absent from the whole group: no index
            without += 1
            continue
        rows.append({"id": lab, "name": names.get(lab, lab), **ri})
    rows.sort(key=lambda x: str(x["name"]))
    out["groups"] = {"group": group, "name": ctx.group_label(group), "plural": ctx.group_label(group, True),
                     "no_group": int((~inside).sum()), "rows": rows, "without": without}
    return out
