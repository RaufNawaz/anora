"""A count's rate per population at a unit level, raw and smoothed (GeoDa's Rates maps; R spdep's EBest, EBlocal and
probmap). A raw rate n_i / x_i of a unit with few people swings on a handful of events, so the map's extremes are its
smallest units; smoothing pulls each rate towards a reference in proportion to how little it rests on:

  overall rate      b = sum n / sum x;  expected count E_i = x_i b;  excess risk n_i / E_i (spdep's relRisk / 100)
  Empirical Bayes   towards b (Marshall 1991's moments, spdep's EBest, Poisson):
                    s2 = sum x_i (r_i - b)^2 / sum x;  a = max(s2 - b / mean x, 0);  r_i <- b + a (r_i - b) / (a + b / x_i)
  spatial rate      m_i = the events over the population of i and its neighbours (GeoDa's spatial rate)
  local EB          towards m_i, with i and its neighbours J_i as the reference (spdep's EBlocal, geoda = TRUE):
                    a_i = max(sum_J x_j (r_j - m_i)^2 / sum_J x_j - m_i / mean_J x, 0);
                    r_i <- m_i + (r_i - m_i) a_i / (a_i + m_i / x_i)
Neighbours are the level's contiguity (k nearest centroids if asked) among the units with both values and a positive
population. Descriptive, like explore(): no p-values (spdep's probmap is one, so it is left out).
"""
from __future__ import annotations

import numpy as np

from anora.analysis.explore import ExploreError, column
from anora.spatial.moran import neighbours
from anora.stats.context import Context


def smooth(n, x, nb) -> dict:
    """{b, a, raw, expected, excess, eb, spatial, local} for events n >= 0 over populations x > 0 (sum n > 0), nb
    each unit's neighbours (positions, the unit itself not listed). A local reference with no events gives 0."""
    n, x = np.asarray(n, dtype=np.float64), np.asarray(x, dtype=np.float64)
    raw = n / x
    b = n.sum() / x.sum()
    a = max(float((x * (raw - b) ** 2).sum() / x.sum() - b / x.mean()), 0.0)
    out = {"b": float(b), "a": a, "raw": raw, "expected": x * b, "excess": n / (x * b), "eb": b + a * (raw - b) / (a + b / x)}
    m, ai = np.empty(len(n)), np.empty(len(n))
    size = np.array([len(js) for js in nb])
    for k in np.unique(size):                         # the units with k neighbours at once, a row each: a row sums
        I = np.flatnonzero(size == k)                 # as np.sum does, so the same bits as a unit-by-unit loop
        J = np.array([[i, *nb[i]] for i in I])        # the unit and its neighbours (spdep's include.self)
        m[I] = n[J].sum(axis=1) / x[J].sum(axis=1)
        ai[I] = np.maximum((x[J] * (raw[J] - m[I, None]) ** 2).sum(axis=1) / x[J].sum(axis=1)
                           - m[I] / x[J].mean(axis=1), 0.0)
    d = ai + m / x
    out |= {"spatial": m, "local": np.where(d > 0, m + (raw - m) * ai / np.where(d > 0, d, 1), m)}
    return out


def rates(ctx: Context, unit: str, x: str, per: str, weights: str = "contig", k: int = 6) -> dict:
    """{unit, units, key, label, per {key, label}, w, n, missing, b, a, rows: [{id, name, events, population, raw,
    expected, excess, eb, spatial, local}]} over the units with both values and a positive population. ExploreError
    when x is not a count, per not a population column, a count is negative, or there are no events."""
    if x not in ctx.variables:
        raise ExploreError(f"no variable {x!r}")
    if not ctx.variables[x].is_count():
        raise ExploreError(f"{ctx.label(x)} is not a count, so it has no rate")
    if per not in ctx.expo:
        raise ExploreError(f"{per} is not a population column (they are {', '.join(ctx.expo) or 'none'})")
    if weights not in ("contig", "knn", "dist") or k < 1:
        raise ExploreError("weights: contig (shared boundary), knn with k of 1 or more, or dist (a distance band)")
    ev, pop = column(ctx, unit, x, "none"), column(ctx, unit, per, "none")
    idx = [i for i, (v, p) in enumerate(zip(ev, pop, strict=True)) if v is not None and p is not None and p > 0]
    if not idx:
        raise ExploreError("no unit has both a count and a positive population")
    n = np.array([ev[i] for i in idx])
    if (n < 0).any():
        raise ExploreError(f"{ctx.label(x)} is below 0 somewhere: a count of events cannot be")
    if n.sum() == 0:
        raise ExploreError(f"{ctx.label(x)} is 0 everywhere: no rate to smooth")
    try:
        nbw = neighbours(ctx, {"weights": weights, "k": k}, unit, idx)
    except ValueError as err:                            # a distance band too wide to list
        raise ExploreError(str(err)) from None
    s = smooth(n, [pop[i] for i in idx], nbw["nb"])
    t = ctx.tables[unit]
    cols = ("raw", "expected", "excess", "eb", "spatial", "local")
    return {"unit": unit, "units": ctx.unitn.get(unit, unit), "key": x, "label": ctx.label(x),
            "per": {"key": per, "label": ctx.label(per)}, "w": nbw["w"], "n": len(idx), "missing": len(ev) - len(idx),
            "b": s["b"], "a": s["a"],
            "rows": [{"id": t.ids[f], "name": t.names[f], "events": ev[f], "population": pop[f],
                      **{c: float(s[c][j]) for c in cols}} for j, f in enumerate(idx)]}
