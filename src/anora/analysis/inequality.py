"""How unequal one variable is across the units (Stata's ineqdec0, which keeps 0s, as ineqdeco does without them;
R's ineq): the Gini coefficient, Theil's T (GE(1)), the mean log deviation (Theil's L, GE(0)) and the coefficient of
variation, each unit weighted by a variable such as population when one is given (as [aweight=]: a weight of 0 leaves
the unit out, as Stata does), and with a grouping, both Theil indices split exactly
into the inequality within the groups and between their means (Shorrocks 1980). Descriptive, like explore(): no
p-values.

With weights w (shares v_i = w_i / W), values y and the weighted mean mu:
  Gini   = 2 cov_w(y, F) / mu, F_i = (the weight up to unit i in the sorted order - w_i / 2) / W
           (with every weight 1: sum_i sum_j |y_i - y_j| / (2 n^2 mu), ineqdeco's)
  T      = sum_i v_i (y_i / mu) log(y_i / mu)          (a 0 adds 0)
  L      = sum_i v_i log(mu / y_i)                       (undefined with a 0: None)
  CV     = sd_w / mu, sd_w with the weights' total as divisor (GE(2) = CV^2 / 2)
Split over groups g with weight shares v_g, value shares s_g = v_g mu_g / mu:
  T = sum_g s_g T_g + sum_g s_g log(mu_g / mu),  L = sum_g v_g L_g + sum_g v_g log(mu / mu_g).
"""
from __future__ import annotations

import numpy as np

from anora.analysis.bygroup import MAX_GROUPS, group_names
from anora.analysis.explore import ExploreError, column
from anora.stats.context import Context


def measures(y, w) -> dict:
    """{n, mean, gini, theil_t, theil_l, cv} of values y >= 0 with weights w > 0 (theil_l None with a 0). Values all
    equal: exactly 0 (not rounding noise of either sign), and with all 0 only theil_t (0) defined."""
    y, w = np.asarray(y, dtype=np.float64), np.asarray(w, dtype=np.float64)
    W = w.sum()
    mu = float(w @ y / W)
    if np.ptp(y) == 0:
        z = 0.0 if y[0] > 0 else None
        return {"n": len(y), "mean": mu, "gini": z, "theil_t": 0.0, "theil_l": z, "cv": z}
    y = y / y.max()                                    # every measure is scale-free; this keeps (y - mu)^2 finite
    m = float(w @ y / W)
    o = np.argsort(y, kind="stable")
    ys, ws = y[o], w[o]
    F = (np.cumsum(ws) - ws / 2) / W                   # each unit's midpoint in the weight distribution (mean 1/2)
    gini = float(2 * (ws @ ((ys - m) * (F - 0.5))) / W / m)
    r = y / m
    with np.errstate(divide="ignore", invalid="ignore"):
        t = float(w @ np.where(r > 0, r * np.log(r), 0.0) / W)
        ell = float(w @ np.log(1 / r) / W) if (y > 0).all() else None
    cv = float(np.sqrt(w @ (y - m) ** 2 / W) / m)
    return {"n": len(y), "mean": mu, "gini": gini, "theil_t": t, "theil_l": ell, "cv": cv}


def lorenz(y, w, points: int = 100) -> list[dict]:
    """The Lorenz curve of values y >= 0 (not all 0) with weights w > 0: [{p, l}], p the share of the weight held by
    the units up to each one in y's order (smallest first), l their share of the total w y; from (0, 0) to (1, 1), at
    up to `points` units evenly spaced in rank and `points` evenly spaced in weight (every unit when there are no
    more): with most of the weight in a few ranks (cities), rank alone would draw one chord. Between two points the
    curve is straight, so 1 - sum (p_k - p_k-1)(l_k + l_k-1) over every unit is measures()' Gini."""
    y, w = np.asarray(y, dtype=np.float64), np.asarray(w, dtype=np.float64)
    o = np.argsort(y, kind="stable")
    p, v = np.cumsum(w[o]), np.cumsum(w[o] * y[o] / y.max())   # divided by the max so the running total stays finite
    at = np.unique(np.r_[np.linspace(0, len(y) - 1, min(len(y), points)).round().astype(int),
                         np.searchsorted(p, np.linspace(0, p[-1], points)).clip(0, len(y) - 1)])
    return [{"p": 0.0, "l": 0.0}] + [{"p": float(p[i] / p[-1]), "l": float(v[i] / v[-1])} for i in at]


def inequality(ctx: Context, unit: str, x: str, tf: str = "none", weight: str | None = None,
               group: str | None = None) -> dict:
    """{unit, units, key, tf, label, weight, weight_label, n, missing, zeros, mean, gini, theil_t, theil_l, cv, lorenz
    (lorenz()), groups}
    over the units with a value (and a weight above 0; one of 0 counts in missing). groups (with a grouping): {group,
    name, plural, no_group, total (measures() over the units in a group), rows: [{id, name, measures..., pop_share,
    value_share}], within_t, between_t, within_l, between_l} (the L parts None with a 0). ExploreError for a negative
    value or weight, no unit left, every value 0 (overall or inside the groups), no unit in a group, or a grouping
    the unit cannot take or over MAX_GROUPS groups."""
    vals = column(ctx, unit, x, tf)
    ws = column(ctx, unit, weight, "none") if weight else [1.0] * len(vals)
    keep = [i for i, (v, w) in enumerate(zip(vals, ws, strict=True)) if v is not None and w]
    if not keep:
        raise ExploreError("no unit has a value" + (" and a weight" if weight else ""))
    y = np.array([vals[i] for i in keep], dtype=np.float64)
    w = np.array([ws[i] for i in keep], dtype=np.float64)
    if (y < 0).any():
        raise ExploreError("inequality measures are of a quantity that is 0 or above; this one has negative values")
    if (w < 0).any():
        raise ExploreError("a weight must be 0 or above in every unit")
    if y.max() == 0:
        raise ExploreError("every value is 0")
    out = {"unit": unit, "units": ctx.unitn.get(unit, unit), "key": x, "tf": tf, "label": ctx.variables[x].label,
           "weight": weight, "weight_label": ctx.variables[weight].label if weight else None,
           "missing": len(vals) - len(keep), "zeros": int((y == 0).sum()), **measures(y, w), "lorenz": lorenz(y, w),
           "groups": None}
    if group is None:
        return out
    names = group_names(ctx, unit, group)
    gid = ctx.group_of(group, unit)
    g = np.array([gid[i] or "" for i in keep], dtype=object)
    inside = g != ""                                   # a unit outside every group is counted, not silently split
    labels, gi = np.unique(g[inside], return_inverse=True)   # sorted; == on int codes, not per-item object compares
    if len(labels) > MAX_GROUPS:
        raise ExploreError(f"{len(labels):,} {ctx.group_label(group, True)}: a split here is limited to {MAX_GROUPS}")
    yg, wg = y[inside], w[inside]
    if not len(yg) or yg.max() == 0:
        raise ExploreError(f"every value inside the {ctx.group_label(group, True)} is 0" if len(yg)
                           else f"no unit with a value lies in a {ctx.group_label(group)}")
    W, mu = wg.sum(), float(wg @ yg / wg.sum())
    rows = []
    for j, lab in enumerate(labels.tolist()):
        m = gi == j
        r = measures(yg[m], wg[m])
        v = float(wg[m].sum() / W)
        rows.append({"id": lab, "name": names.get(lab, lab), **r, "pop_share": v, "value_share": v * r["mean"] / mu})
    rows.sort(key=lambda r: str(r["name"]))
    s = np.array([r["value_share"] for r in rows])
    v = np.array([r["pop_share"] for r in rows])
    mg = np.array([r["mean"] for r in rows])
    with np.errstate(divide="ignore"):
        bt = float(s @ np.where(mg > 0, np.log(mg / mu), 0.0))
    has_l = all(r["theil_l"] is not None for r in rows)
    out["groups"] = {"group": group, "name": ctx.group_label(group), "plural": ctx.group_label(group, True),
                     "no_group": int((~inside).sum()), "rows": rows, "between_t": bt,
                     "within_t": float(s @ np.array([r["theil_t"] for r in rows])),
                     "between_l": float(v @ np.log(mu / mg)) if has_l else None,
                     "within_l": float(v @ np.array([r["theil_l"] for r in rows])) if has_l else None,
                     "total": measures(yg, wg)}
    return out
