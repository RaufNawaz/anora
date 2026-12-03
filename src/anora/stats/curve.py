"""The specification curve: one result re-fitted under every reasonable variation of its choices.

A literal port of the Shrines viewer (tests/parity/pakistan/source/viewer_index.html 6027-6108):
`SC_TF`, `curveSpecs`, `sdOf` and `quickFit`. The number of controls varied is `ctx.sc_max_c`.
"""
from __future__ import annotations

import math
import re

from anora.stats.context import Context
from anora.stats.design import cj_data, cluster_of, group_ok
from anora.stats.dist import crit, pval
from anora.stats.models import fit_ols, fit_poisson

SC_MAX = 1536  # the viewer's cap on specifications: 2^6 control subsets x 4 units x 3 tf x 2 fe
SC_TF = ["none", "log1p", "asinh"]  # the outcome transforms the curve tries (z-scoring stripped first)

_Z_SUFFIX = re.compile(r"_?z$")  # "log1p_z" -> "log1p", "z" -> "" (then "none")


def _uniq(xs: list) -> list:
    """[...new Set(xs)]: first occurrences, in order."""
    out: list = []
    for x in xs:
        if x not in out:
            out.append(x)
    return out


def curve_specs(ctx: Context, e: dict, dims: dict) -> list[dict]:
    """Every specification of the curve of log entry e (lines 6030-6076).

    dims switches each dimension on: "c" every subset of the first ctx.sc_max_c controls (the rest
    kept in throughout), "u" every unit where all variables exist, "tf" the outcome's transform
    (OLS), "fe" with and without province (ctx.top_group) fixed effects.
    """
    s = e["spec"]
    vary = s["c"][: ctx.sc_max_c]
    fixed = s["c"][ctx.sc_max_c:]
    if dims.get("c") and vary:
        # Bit i of mask m includes vary[i]: all 2^len(vary) subsets, the empty one first.
        subsets = [[v for i, v in enumerate(vary) if m & (1 << i)] + fixed for m in range(1 << len(vary))]
    else:
        subsets = [s["c"]]
    if dims.get("u"):
        units = [
            u for u in ctx.units
            if all(ctx.has(v["key"], u) for v in [s["y"], *s["x"], *s["c"]])
            and not (s["model"] == "poisson" and s.get("exposure") and not ctx.has(s["exposure"], u))
        ]
    else:
        units = [s["unit"]]
    ytf = s["y"]["tf"]
    if dims.get("tf") and s["model"] == "ols":
        base = _Z_SUFFIX.sub("", ytf, count=1) or "none"
        tfs = _uniq([ytf, *[t for t in SC_TF if t != base]])
    else:
        tfs = [ytf]
    sfe = s.get("fe") or None
    # The entry's own choice, then its opposite: none if it had fixed effects, else the top group's.
    fes = _uniq([sfe, None if sfe else (ctx.top_group or "province")]) if dims.get("fe") else [sfe]
    out = []
    for u in units:
        for tf in tfs:
            for fe in fes:
                if fe and not group_ok(ctx, fe, u, True):
                    continue
                # Clusters not defined at this unit fall back to the model's robust default.
                se = s["se"] if group_ok(ctx, cluster_of(s["se"]), u) else ("hc1" if s["model"] == "ols" else "robust")
                for c in subsets:
                    # Hexagons only have H3 weights; polygon levels cannot use them, so h3 becomes contig.
                    out.append({
                        **s,
                        "unit": u,
                        "y": {**s["y"], "tf": tf},
                        "c": c,
                        "fe": fe,
                        "se": se,
                        "weights": "h3" if u == "hex" else ("contig" if s.get("weights") == "h3" else s.get("weights")),
                    })
    return out


def _div(a: float, b: float) -> float:
    """a / b as JavaScript divides: a zero divisor gives an infinity or NaN rather than an error."""
    if b == 0:
        return math.nan if a == 0 or math.isnan(a) else math.copysign(math.inf, a) * math.copysign(1.0, b)
    return a / b


def sd_of(a) -> float:
    """The sample standard deviation, summed left to right."""
    a = [float(t) for t in a]
    m = 0.0
    for t in a:
        m += t
    m /= len(a)
    v = 0.0
    for t in a:
        v += (t - m) ** 2
    return math.sqrt(v / (len(a) - 1))


def quick_fit(ctx: Context, spec: dict, j: int) -> dict:
    """Coefficient j (1 = the first explanatory variable) of a spec: b, se, p, n and the standardised
    coefficient with its interval (lines 6086-6108); or {"error": ...}."""
    d = cj_data(ctx, spec, spec["unit"])
    if "error" in d:
        return {"error": d["error"]}
    pois = spec["model"] == "poisson"
    F = fit_poisson(d["X"], d["y"], d["off"], d["n"], d["cl"]) if pois else fit_ols(d["X"], d["y"], d["n"], d["cl"])
    if "error" in F:
        return {"error": "collinear" if F["error"] == "collinear" else "did not converge"}
    V = F["Vc"] if not pois and spec["se"] == "classical" else F["Vr"]
    b = F["beta"][j]
    vj = float(V[j][j])
    se = math.sqrt(vj) if vj >= 0 else math.nan
    few = d["n"] - d["k"] < ctx.min_df
    df = math.inf if pois else F["dfP"]
    q = None if few else crit(df)
    # Standardised: b sd(x)/sd(y) for OLS; for Poisson b sd(x), on the log-mu scale.
    sc = sd_of(d["X"][j]) / (1 if pois else sd_of(d["y"]))
    return {
        "b": b,
        "se": se,
        "p": None if few else pval(_div(b, se), df),
        "n": d["n"],
        "std": b * sc,
        "lo": None if q is None else (b - q * se) * sc,
        "hi": None if q is None else (b + q * se) * sc,
    }
