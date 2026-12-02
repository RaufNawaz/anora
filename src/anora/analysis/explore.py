"""Exploration before a test ("A day in 2029", item 5, docs/VISION.md): one variable's distribution at a unit, or
two variables against each other, read from the project's Context as a test would read them.

explore(ctx, unit, x, tf_x, y=None, tf_y="none") returns, for each variable: n, missing (no value, or a value its
transform cannot take, e.g. log1p of a number below -1), mean, standard deviation, minimum, quartiles, maximum and
histogram bins (numpy's "auto" rule); with y, every unit's pair and Pearson's r and Spearman's rho. No p-value is
given: neighbouring units are not independent, and an exploration is not a test; a conjecture is tested with its
sign stated first. Outcome blinding (anora.server.plan_routes) withholds a planned outcome here as everywhere.
"""
from __future__ import annotations

import math

import numpy as np

from anora.stats.context import Context
from anora.stats.corr import spearman
from anora.stats.design import tf_fn
from anora.stats.run import TF

NOTE = ("Descriptive only: no p-value is given, because neighbouring units are not independent. To test an "
        "association, state its sign first and run it as a conjecture.")


class ExploreError(ValueError):
    """The unit, variable or transform asked for does not exist (the message says which)."""


def column(ctx: Context, unit: str, key: str, tf: str) -> list[float | None]:
    """The variable at the unit after its transform; None where there is no value or the transform cannot take it."""
    if unit not in ctx.units:
        raise ExploreError(f"no unit {unit!r}; the units are {', '.join(ctx.units)}")
    v = ctx.variables.get(key)
    if v is None:
        raise ExploreError(f"no variable {key!r}")
    if unit not in v.units:
        raise ExploreError(f"{v.label} has no values at the {ctx.unitn.get(unit, unit)}")
    if tf not in TF:
        raise ExploreError(f"no transform {tf!r}; the transforms are {', '.join(TF)}")
    t = ctx.tables[unit]
    f = tf_fn(tf)
    out: list[float | None] = []
    for i in range(len(t)):
        x = t.value(key, i)
        if x is None or (isinstance(x, float) and math.isnan(x)):
            out.append(None)
            continue
        x = float(x)
        if f is not None:
            with np.errstate(invalid="ignore", divide="ignore"):
                x = float(f(x))
        out.append(x if math.isfinite(x) else None)
    if tf.endswith("z"):
        ok = np.array([x for x in out if x is not None])
        m, s = (ok.mean(), ok.std(ddof=1)) if len(ok) > 1 else (0.0, 0.0)
        out = [None if x is None or s == 0 else (x - m) / s for x in out]
    return out


def summary(vals: list[float | None]) -> dict:
    a = np.array([x for x in vals if x is not None], dtype=float)
    s: dict = {"n": len(a), "missing": int(len(vals) - len(a))}
    if not len(a):
        return s | {"bins": []}
    q = np.quantile(a, [0, 0.25, 0.5, 0.75, 1])
    edges = np.histogram_bin_edges(a, bins="auto") if np.ptp(a) > 0 else np.array([a[0] - 0.5, a[0] + 0.5])
    edges = edges if len(edges) <= 61 else np.linspace(a.min(), a.max(), 61)        # at most 60 bars
    counts, edges = np.histogram(a, bins=edges)
    return s | {"mean": float(a.mean()), "sd": float(a.std(ddof=1)) if len(a) > 1 else None,
                "min": float(q[0]), "q25": float(q[1]), "median": float(q[2]), "q75": float(q[3]), "max": float(q[4]),
                "bins": [{"lo": float(lo), "hi": float(hi), "n": int(n)} for lo, hi, n in zip(edges[:-1], edges[1:], counts)]}


def explore(ctx: Context, unit: str, x: str, tf_x: str = "none", y: str | None = None, tf_y: str = "none") -> dict:
    t = ctx.tables.get(unit)
    xs = column(ctx, unit, x, tf_x)
    out = {"unit": unit, "units": ctx.unitn.get(unit, unit), "n_units": len(t.ids), "note": NOTE,
           "x": {"key": x, "tf": tf_x, "label": ctx.variables[x].label, **summary(xs)}}
    if y is None:
        return out
    ys = column(ctx, unit, y, tf_y)
    both = [i for i in range(len(xs)) if xs[i] is not None and ys[i] is not None]
    px, py = np.array([xs[i] for i in both]), np.array([ys[i] for i in both])
    r = float(np.corrcoef(px, py)[0, 1]) if len(both) > 2 and px.std() > 0 and py.std() > 0 else None
    rho = spearman(list(px), list(py)) if r is not None else None
    r, rho = (v if v is not None and math.isfinite(v) else None for v in (r, rho))
    return out | {"y": {"key": y, "tf": tf_y, "label": ctx.variables[y].label, **summary(ys)},
                  "pairs": [{"id": t.ids[i], "name": t.names[i], "x": xs[i], "y": ys[i]} for i in both],
                  "n_pairs": len(both), "r": r, "rho": rho}
