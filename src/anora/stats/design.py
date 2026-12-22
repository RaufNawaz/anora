"""The composite, the term names and the design matrix of a test.

A literal port of the Shrines viewer (tests/parity/pakistan/source/viewer_index.html): `fmt`
(1357-1369), `compositeOf` (1494-1506), `tfFn` (3019-3020), `ensureComposite`, `goodParts`
(3026-3047), `termName` (3052-3061), `groupOk`, `clusterOf`, `codes` (3085-3093) and `cjData`
(3094-3223). The places filter (`spec.places`, `ensurePlaces`) is not ported.
"""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

import numpy as np

from anora.stats.absorb import absorbs
from anora.stats.context import Context, Variable
from anora.stats.corr import pct_ranks


def _ok(v) -> bool:
    """The viewer's ok(v): not null and not NaN (0 is a value)."""
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def _truthy(v) -> bool:
    """JavaScript truthiness: an empty list or dict is true; None, False, 0, NaN and "" are false."""
    if v is None or v is False or v == "":
        return False
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v != 0 and not math.isnan(v)
    return True


def _is_integer(v) -> bool:
    """Number.isInteger: 2.0 is an integer; NaN, infinities and non-numbers are not."""
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return True
    return isinstance(v, float) and math.isfinite(v) and v.is_integer()


def _to_fixed(x: float, d: int) -> str:
    """Number.prototype.toFixed: the exact binary value rounded half away from zero."""
    x = float(x)
    if math.isnan(x):
        return "NaN"
    if abs(x) >= 1e21:
        return repr(x)  # toFixed falls back to exponential notation from 1e21 up
    if x == 0:
        x = 0.0  # (-0).toFixed(d) is "0.00..."
    return str(Decimal(x).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))


def _js_round(x: float) -> int:
    """Math.round: the nearest integer, halves towards +infinity."""
    r = math.floor(x)
    return r + 1 if x - r >= 0.5 else r


def fmt(v) -> str:
    """The viewer's fmt(v). Math.round(v).toLocaleString() is taken in the en-US locale."""
    if not _ok(v):
        return "—"
    a = abs(v)
    if a >= 1e6:
        return _to_fixed(v / 1e6, 2) + " M"
    if a >= 1e4:
        return f"{_js_round(v):,}"
    if a >= 100:
        return _to_fixed(v, 0)
    if a >= 10:
        return _to_fixed(v, 1)
    return _to_fixed(v, 2)


def tf_fn(tf: str):
    """The transform a tf names before any z-scoring: log1p, asinh, or None."""
    return np.log1p if tf.startswith("log1p") else np.arcsinh if tf.startswith("asinh") else None


def composite_of(ctx: Context, keys: list[str], vals: dict[str, list]) -> list[float | None]:
    """Each component's percentile rank among the units that have every component, turned so that
    higher = better off, averaged with equal weight, times 100; None where a component is missing."""
    n = len(vals[keys[0]])
    all_ = [all(_ok(vals[key][i]) for key in keys) for i in range(n)]
    pr = {key: pct_ranks([v if all_[i] else None for i, v in enumerate(vals[key])]) for key in keys}
    out: list[float | None] = []
    for i in range(n):
        if not all_[i]:
            out.append(None)
            continue
        s = 0.0
        for key in keys:
            s += pr[key][i] if ctx.variables[key].good else 1 - pr[key][i]
        out.append((100 * s) / len(keys))
    return out


def ensure_composite(ctx: Context, parts: list[str], u: str | None) -> None:
    """Register the variable 'composite' of these parts and compute its column at unit u."""
    units = [x for x in ctx.units if all(x in ctx.variables[k].units for k in parts)]
    label = f"Composite of {len(parts)} (rank average: {'; '.join(ctx.variables[k].label for k in parts)})"
    ctx.variables["composite"] = Variable("composite", label, "Derived", units, None)
    if not u or u not in units:
        return
    t = ctx.tables[u]
    vals = {k: [t.value(k, i) for i in range(len(t))] for k in parts}
    t.columns["composite"] = composite_of(ctx, parts, vals)


def good_parts(ctx: Context, c) -> bool:
    """2 to 30 distinct components, each a variable with a direction (good is not None)."""
    return (
        isinstance(c, list)
        and 2 <= len(c) <= 30
        and len(set(c)) == len(c)
        and all(isinstance(k, str) and k in ctx.variables and ctx.variables[k].good is not None for k in c)
    )


def term_name(ctx: Context, key: str, tf: str) -> str:
    """The label of a variable as entered under transform tf, e.g. 'z(log(1 + Population))'."""
    lab = ctx.label(key)
    if tf == "log1p":
        return f"log(1 + {lab})"
    if tf == "z":
        return f"z({lab})"
    if tf == "log1p_z":
        return f"z(log(1 + {lab}))"
    return lab


def group_ok(ctx: Context, g, u: str, fe: bool = False) -> bool:
    """No group asked for, or a known group defined at unit u (for fixed effects, among ctx.fe_at)."""
    return not g or (isinstance(g, str) and g in ctx.groups and u in (ctx.fe_at if fe else ctx.groups)[g])


def cluster_of(se) -> str | None:
    """The group to cluster by from an se choice 'cl_<group>'; None for any other choice."""
    return se[3:] if isinstance(se, str) and se.startswith("cl_") else None


def codes(ids) -> dict:
    """Codes 0..G-1 for each unit's group, in sorted order of the group ids."""
    lv = sorted(set(ids))
    at = {v: i for i, v in enumerate(lv)}
    return {"g": np.array([at[v] for v in ids], dtype=np.int32), "G": len(lv), "levels": lv}


def cj_data(ctx: Context, spec: dict, u: str, absorb: bool = False) -> dict:
    """The sample and design matrix of a test (the viewer's cjData, without `fs`).

    Returns idx, n, k, y, X (a list of columns, the intercept first, then x, c and the fixed-effect
    dummies), off, nMiss, nBad, distinct, nFe, nFeG, nZeroFe, cl; or {"error": message}.

    With absorb, a design that anora.stats.absorb.absorbs (OLS wider than ABSORB_K columns) leaves the dummies
    out: X is [const, x..., c...], and two keys are added, absorbed (True) and fe (each unit's group code, 0 the
    base); k still counts the dummies (the degrees of freedom are the dummy fit's). Only run_spec asks for it;
    every other caller gets the dummies.
    """
    if _truthy(spec.get("composite")):
        ensure_composite(ctx, spec["composite"], u)
    vars_ = [spec["y"], *spec["x"], *spec["c"]]
    pois = spec["model"] == "poisson"
    ex = spec.get("exposure") if pois else None
    ex = ex if _truthy(ex) else None
    fe = spec.get("fe") if _truthy(spec.get("fe")) else None
    clv = cluster_of(spec.get("se"))
    miss = [ctx.label(v["key"]) for v in vars_ if not ctx.has(v["key"], u)]
    if ex and not ctx.has(ex, u):
        miss.append(ctx.label(ex) + " (exposure)")
    if not group_ok(ctx, fe, u, True):
        miss.append(f"{ctx.group_label(fe)} fixed effects")
    if not group_ok(ctx, clv, u):
        miss.append(f"standard errors clustered by {ctx.group_label(clv)}")
    if miss:
        return {"error": f"Not available at {ctx.unit1[u]} level: {'; '.join(miss)}."}
    fe_ids = ctx.group_of(fe, u) if fe else None
    cl_ids = ctx.group_of(clv, u) if clv else None
    if pois and spec["y"]["tf"] != "none":
        return {"error": "A Poisson model takes the count as it is, untransformed."}

    t = ctx.tables[u]
    cols = {v["key"]: t.columns.get(v["key"]) for v in vars_}
    if ex:
        cols[ex] = t.columns.get(ex)

    def val(key, i):
        """Column key's value in row i, None when the table has no such column."""
        c = cols[key]
        return None if c is None else c[i]

    ykey = spec["y"]["key"]
    idx: list[int] = []
    n_miss = n_bad = 0
    for i in range(len(t)):
        if any(not _ok(val(v["key"], i)) for v in vars_) or (ex and not _ok(val(ex, i))):
            n_miss += 1
            continue
        # A unit in no district or province (a hexagon off the boundaries) has no group.
        if (fe_ids is not None and not fe_ids[i]) or (cl_ids is not None and not cl_ids[i]):
            n_miss += 1
            continue
        yv = val(ykey, i)
        neg = next((v for v in vars_ if v["tf"].startswith("log1p") and val(v["key"], i) <= -1), None)
        if neg is not None:
            return {
                "error": f"log(1+x) is undefined for {ctx.label(neg['key'])} in {t.names[i] or t.ids[i]} "
                f"(value {fmt(val(neg['key'], i))}), and dropping such units would select the sample on "
                "the variable. Use asinh(x) instead, which is defined for negatives."
            }
        # log(exposure) needs exposure > 0; a Poisson outcome must be a non-negative whole count.
        if (ex and val(ex, i) <= 0) or (pois and (yv < 0 or not _is_integer(yv))):
            n_bad += 1
            continue
        idx.append(i)

    # Poisson with fixed effects: a group whose count is zero in every unit is separated; its units
    # are dropped, as fixest::fepois and ppmlhdfe drop them.
    n_zero_fe = 0
    if pois and fe:
        any_ = {fe_ids[i] for i in idx if val(ykey, i) > 0}
        keep = [i for i in idx if fe_ids[i] in any_]
        n_zero_fe = len(idx) - len(keep)
        idx = keep

    n = len(idx)
    FE = codes([fe_ids[i] for i in idx]) if fe else None
    CL = codes([cl_ids[i] for i in idx]) if clv else None
    n_fe = FE["G"] - 1 if FE else 0  # G - 1 dummies: the intercept stands for the base group
    k = 1 + len(spec["x"]) + len(spec["c"]) + n_fe
    if CL and CL["G"] < 2:
        return {"error": f"Every one of these {n} {ctx.unitn[u]} is in one {ctx.group_label(clv)}: no clusters."}
    # The viewer's floor: at least 2 residual degrees of freedom (n - k >= 2).
    if n < k + 2:
        return {"error": f"Too few {ctx.unitn[u]} with every value ({n}) to estimate {k} coefficients."}

    def col(v):
        """Variable v over the sample, transformed and z-scored as its tf says; None if it is constant."""
        a = np.array([val(v["key"], i) for i in idx], dtype=np.float64)
        f = tf_fn(v["tf"])
        if f is not None:
            a = f(a)
        if n == 0 or bool(np.all(a == a[0])):
            return None
        if v["tf"].endswith("z"):
            # Plain left-to-right loops and the n - 1 (sample) SD, to match the viewer's JavaScript bit for bit.
            lst = a.tolist()
            m = 0.0
            for x in lst:
                m += x
            m /= n
            s = 0.0
            for x in lst:
                s += (x - m) ** 2
            s = math.sqrt(s / (n - 1))
            a = np.array([(x - m) / s for x in lst], dtype=np.float64)
        return a

    X = [np.ones(n, dtype=np.float64)]
    for v in vars_:
        a = col(v)
        if a is None:
            return {
                "error": f"{term_name(ctx, v['key'], v['tf'])} takes one value across these {n} "
                f"{ctx.unitn[u]}, so there is nothing to estimate."
            }
        X.append(a)
    # vars_ starts with y, so X was [const, y, x..., c...]; take y out. X columns: [const, x, c, FE dummies].
    y = X.pop(1)
    # Fixed effects as dummies after every named regressor, the lowest group the base; none when absorbed.
    absorbed = absorb and absorbs(pois, n_fe, k)
    if FE and not absorbed:
        for g in range(1, FE["G"]):
            X.append((FE["g"] == g).astype(np.float64))
    if pois and not bool(np.any(y > 0)):
        return {"error": f"The count is zero in every one of these {n} {ctx.unitn[u]}."}
    off = np.log(np.array([val(ex, i) for i in idx], dtype=np.float64)) if ex else None

    # Per variable: k = distinct values - 1, m = units off the modal value, whole = every value an integer.
    distinct = {}
    for v in vars_:
        c: dict = {}
        for i in idx:
            x = val(v["key"], i)
            c[x] = c.get(x, 0) + 1
        mode = max(c.values()) if c else -math.inf
        whole = all(_is_integer(x) for x in c)
        distinct[v["key"]] = {"k": len(c) - 1, "m": n - mode, "whole": whole}

    return {
        "idx": np.array(idx, dtype=np.int64),
        "n": n,
        "k": k,
        "y": y,
        "X": X,
        "off": off,
        "nMiss": n_miss,
        "nBad": n_bad,
        "distinct": distinct,
        "nFe": n_fe,
        "nFeG": FE["G"] if FE else 0,
        "nZeroFe": n_zero_fe,
        "cl": CL["g"] if CL else None,
        # Only when absorbed, so the keys are otherwise the viewer's cjData's (tests/parity/test_design.py).
        **({"fe": FE["g"], "absorbed": True} if absorbed else {}),
    }
