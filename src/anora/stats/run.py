"""Running a specification, validating one, and the log's multiple-testing adjustment.

A literal port of the Shrines viewer (tests/parity/pakistan/source/viewer_index.html): `runSpec`
(4196-4314), `hypKey` and `headP` (4450-4467), `bh` (4470-4496) and `validSpec` (4843-4897).

The places filter is not ported: `valid_spec` refuses a specification that sets `places`, and
nothing here calls `ensurePlaces`.
"""
from __future__ import annotations

import json
import math

import numpy as np

from anora.codegen.jsnum import js_str, to_exponential
from anora.spatial.conley import conley
from anora.spatial.moran import moran_of
from anora.stats.absorb import fit_ols_absorbed
from anora.stats.context import Context
from anora.stats.corr import corr_perm
from anora.stats.design import cj_data, cluster_of, ensure_composite, good_parts, group_ok, term_name
from anora.stats.dist import chi2_sf, crit, f_sf, pval
from anora.stats.linalg import inv_small
from anora.stats.models import fit_ols, fit_poisson
from anora.stats.robust import fragility, placebo

# The viewer's TF: the transforms a variable may take (line 3011).
TF = ("none", "log1p", "z", "log1p_z", "asinh", "asinh_z")

_UNDEFINED = object()  # a key absent from a JavaScript object, where it differs from null


# ---- small JavaScript semantics ------------------------------------------------------------------

def _truthy(v) -> bool:
    """JavaScript truthiness: a list or dict is true even when empty."""
    if v is None or v is False or v is _UNDEFINED or v == "":
        return False
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v != 0 and not math.isnan(v)
    return True


def _is_object(v) -> bool:
    """typeof v === 'object' && v !== null (arrays are objects)."""
    return isinstance(v, (dict, list))


def _get(o, k):
    """o[k] for a JavaScript object: undefined for an array or a missing key."""
    return o.get(k, _UNDEFINED) if isinstance(o, dict) else _UNDEFINED


def _nullish(v) -> bool:
    """v == null: null or undefined."""
    return v is None or v is _UNDEFINED


def _js_string(v) -> str:
    """String(v)."""
    if v is _UNDEFINED:
        return "undefined"
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float)):
        return js_str(v)
    if isinstance(v, list):
        return ",".join("" if x is None or x is _UNDEFINED else _js_string(x) for x in v)
    return "[object Object]"


def _slice16(s: str, n: int) -> str:
    """s.slice(0, n), counted in UTF-16 code units as JavaScript counts them."""
    b = s.encode("utf-16-le", "surrogatepass")
    return b[: 2 * n].decode("utf-16-le", "surrogatepass")


def _len16(s: str) -> int:
    """s.length: the number of UTF-16 code units (an astral character counts 2)."""
    return len(s.encode("utf-16-le", "surrogatepass")) // 2


def _is_integer(v) -> bool:
    """Number.isInteger(v)."""
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return True
    return isinstance(v, float) and math.isfinite(v) and v.is_integer()


def _own(o: dict, k) -> bool:
    """The viewer's own(o, k): a string key that o holds."""
    return isinstance(k, str) and k in o


def _div(a: float, b: float) -> float:
    """a / b with IEEE semantics (JavaScript's), where Python raises on a zero divisor."""
    try:
        return a / b
    except ZeroDivisionError:
        if a == 0 or math.isnan(a):
            return math.nan
        return math.copysign(math.inf, a) * math.copysign(1.0, b)


def _sqrt(x: float) -> float:
    """Math.sqrt: NaN for a negative or NaN argument."""
    x = float(x)
    return math.sqrt(x) if x >= 0 else math.nan


def _js_max(*xs) -> float:
    """Math.max: NaN if any argument is NaN."""
    m = -math.inf
    for x in xs:
        if math.isnan(x):
            return math.nan
        m = max(m, x)
    return m


# ---- runSpec -------------------------------------------------------------------------------------

def run_spec(ctx: Context, spec: dict, u: str, full: bool) -> dict:
    """Fit a specification at unit u with every check the viewer runs (lines 4196-4314).

    Returns the viewer's result dict, or {"unit", "error"}. The hidden arrays the viewer attaches as
    a non-enumerable property are under the key "_": idx, resid, fitted, y.
    """
    # absorb: a wide OLS with fixed effects is fitted by demeaning, not dummies (anora.stats.absorb).
    d = cj_data(ctx, spec, u, absorb=True)
    if "error" in d:
        return {"unit": u, "error": d["error"]}
    pois = spec["model"] == "poisson"
    cls = not pois and spec.get("se") == "classical"  # cls: report Vc (classical) rather than Vr (robust)
    if pois:
        F = fit_poisson(d["X"], d["y"], d["off"], d["n"], d["cl"])
    elif d.get("absorbed"):
        F = fit_ols_absorbed(d["X"], d["y"], d["n"], d["fe"], d["cl"])
    else:
        F = fit_ols(d["X"], d["y"], d["n"], d["cl"])
    # One entry per named column of X, in X's order: [const, x..., c...]; FE dummies follow, unnamed.
    tv = (
        [{"key": None, "tf": "none", "role": "const"}]
        + [{**v, "role": "x"} for v in spec["x"]]
        + [{**v, "role": "c"} for v in spec["c"]]
    )
    if "error" in F:
        if F["error"] == "collinear":
            fe = _js_string(spec.get("fe", _UNDEFINED))
            if F["col"] >= len(tv):  # the offending column is a fixed-effect dummy
                fes, fe = ctx.group_label(fe, True), ctx.group_label(fe)
                msg = (
                    f"A regressor does not vary within {fes} at {ctx.unit1[u]} level (or one {fe} decides "
                    f"it), so the {fe} fixed effects absorb it: there is nothing left to estimate. Drop the "
                    "fixed effects or that variable."
                )
            else:
                col = F["col"]
                who = term_name(ctx, tv[col]["key"], tv[col]["tf"]) if col else "the intercept"
                kap = F.get("kappa")
                cond = f" (condition number {to_exponential(kap, 1)})" if _truthy(kap) else ""
                msg = (
                    f"The regressors are (nearly) collinear at {ctx.unit1[u]} level: {who} is close to a "
                    f"combination of the others{cond}."
                )
        else:
            msg = (
                "The Poisson fit did not converge in 100 iterations (a regressor may separate the zeros "
                "from the rest)."
            )
        return {"unit": u, "error": msg}

    n, k = d["n"], d["k"]
    df = math.inf if pois else F["dfP"]  # Poisson: normal reference; OLS: n - k, or G - 1 when clustered
    few = n - k < ctx.min_df  # too few residual df: coefficients shown, no p-values or intervals
    q = None if few else crit(df)  # the two-sided 95% critical value for the intervals

    def P(t):
        """The two-sided p of t at this fit's df; None when there are too few df."""
        return None if few else pval(t, df)

    # Conley SEs: the score is the residual for OLS and y - mu for Poisson.
    cuts = ctx.cuts_for(u)
    cent = ctx.geometry[u].centroids
    C = [cent[int(f)] for f in d["idx"]]
    sc = (np.asarray(d["y"], dtype=np.float64) - F["fitted"]) if pois else F["resid"]
    # The same small-sample factors as Vr without clusters: n/(n-1) for Poisson, n/(n-k) (HC1) for OLS.
    fac = n / (n - 1) if pois else n / (n - k)
    if F.get("absorbed"):
        # Absorbed: the sandwich on the named terms' influence vectors, with an identity bread (absorb's docstring).
        A = F["absorbed"]["A"]
        VK = conley(np.eye(A.shape[1]).tolist(), list(A.T), sc, C, n, cuts, fac, ctx.km)
    else:
        VK = conley(F["XtXi"], d["X"], sc, C, n, cuts, fac, ctx.km)
    pl = None if few else placebo(ctx, spec, u, d, F, pois, cls)

    terms = []
    for j, v in enumerate(tv):
        b = F["beta"][j]
        plj = pl[j - 1] if pl is not None and v["role"] == "x" else None  # pl has one entry per x, X col 1+
        seR = _sqrt(F["Vr"][j][j])
        seC = _sqrt(F["Vc"][j][j])
        seK = [_sqrt(V[j][j]) if V is not None else None for V in VK]
        pK = [P(_div(b, se)) if _truthy(se) else None for se in seK]
        pR = P(_div(b, seR))
        pC = P(_div(b, seC))
        pS = pC if cls else pR
        if pS is None:
            pH = None
        else:
            pp = plj.get("p") if plj is not None else None
            # A missing p counts as 0, so it never raises the maximum.
            pH = _js_max(pS, *[0 if x is None else x for x in pK], 0 if pp is None else pp)
        sign = v.get("sign")
        terms.append({
            "key": v["key"],
            "tf": v["tf"],
            "role": v["role"],
            "sign": sign,
            "b": b,
            "seR": seR,
            "seC": seC,
            "pR": pR,
            "pC": pC,
            "seK": seK,
            "pK": pK,
            "placebo": plj,
            # The headline p: the largest of the chosen SE's p, every Conley cutoff's and the
            # spatial-noise placebo's.
            "pH": pH,
            "loR": None if q is None else b - q * seR,
            "hiR": None if q is None else b + q * seR,
            "loC": None if q is None else b - q * seC,
            "hiC": None if q is None else b + q * seC,
        })

    # Joint Wald test of every non-intercept named coefficient (not the fixed effects).
    kq = len(terms) - 1
    Vsrc = F["Vc"] if cls else F["Vr"]
    Vq = [r[1:kq + 1] for r in Vsrc[1:kq + 1]]  # the block of V for X columns 1..kq (x and c)
    G = F["G"]
    # A cluster-robust V has rank at most G - 1, so with more restrictions than that it is singular.
    Vi = None if G is not None and kq > G - 1 else inv_small(Vq)
    bq = F["beta"][1:kq + 1]
    wald = None
    if Vi is not None and not few:
        # W = b' V^-1 b; chi2(kq) for Poisson, W/kq ~ F(kq, df) for OLS.
        W = 0.0
        for a, ba in enumerate(bq):
            t = 0.0
            for c, vv in enumerate(Vi[a]):
                t += vv * bq[c]
            W += ba * t
        if pois:
            wald = {"stat": W, "df1": kq, "p": chi2_sf(W, kq), "kind": "chi2"}
        else:
            wald = {"stat": W / kq, "df1": kq, "df2": df, "p": f_sf(W / kq, kq, df), "kind": "F"}

    out = {
        "unit": u,
        "n": n,
        "k": k,
        "nMiss": d["nMiss"],
        "nBad": d["nBad"],
        "model": spec["model"],
        "terms": terms,
        "wald": wald,
        "few": few,
        "cuts": cuts,
        "distinct": d["distinct"],
        "kappa": F["kappa"],
        "nFe": d["nFe"],
        "nFeG": d["nFeG"],
        "nZeroFe": d["nZeroFe"],
        "G": G,
    }
    if pois:
        out.update({"pseudo": F["pseudo"], "ll": F["ll"], "ll0": F["ll0"], "disp": F["disp"], "iter": F["iter"]})
    else:
        out.update({"r2": F["r2"], "adj": F["adj"], "df": F["df"]})
        if G is not None:
            out["dfP"] = df
    # Moran's I of the residuals: OLS passes its design (analytic Cliff-Ord moments), Poisson None (permutations).
    out["moran"] = moran_of(ctx, spec, u, d["idx"], F["resid"], None if pois else
                            {"absorbed": F["absorbed"]} if F.get("absorbed") else {"cols": d["X"], "XtXi": F["XtXi"]})
    if few and out["moran"]:
        out["moran"] = {**out["moran"], "z": None, "p": None}
    if full:
        cr = corr_perm(d["y"], d["X"][1:len(tv)], spec["perms"], spec["seed"])
        out["corr"] = [{"key": tv[j + 1]["key"], "tf": tv[j + 1]["tf"], **c} for j, c in enumerate(cr)]
        out["frag"] = fragility(ctx, u, d, F, pois, cls, spec)
    out["_"] = {"idx": d["idx"], "resid": F["resid"], "fitted": F["fitted"], "y": d["y"]}
    return out


# ---- the log: hypotheses and Benjamini-Hochberg --------------------------------------------------

def _json(v) -> str:
    """JSON.stringify of the hypothesis list (undefined inside an array is null)."""
    def clean(x):
        """undefined becomes null in a list and is dropped from an object, as JSON.stringify does."""
        if x is _UNDEFINED:
            return None
        if isinstance(x, list):
            return [clean(y) for y in x]
        if isinstance(x, dict):
            return {k: clean(y) for k, y in x.items() if y is not _UNDEFINED}
        return x
    return json.dumps(clean(v), separators=(",", ":"), ensure_ascii=False)


def _or(a, b):
    """a || b."""
    return a if _truthy(a) else b


def hyp_key(e: dict, t: dict) -> str:
    """A hypothesis: a specification at a unit and one of its explanatory variables (lines 4450-4466)."""
    s = e["spec"]
    model = s.get("model", _UNDEFINED)
    se = s.get("se", _UNDEFINED)
    key = [
        e.get("unit", _UNDEFINED),
        model,
        se if model == "ols" else s.get("exposure", _UNDEFINED),
        s["y"].get("key", _UNDEFINED),
        s["y"].get("tf", _UNDEFINED),
        [[v.get("key", _UNDEFINED), v.get("tf", _UNDEFINED)] for v in s["x"]],
        [[v.get("key", _UNDEFINED), v.get("tf", _UNDEFINED)] for v in s["c"]],
        _or(s.get("composite"), None),
        t.get("key", _UNDEFINED),
    ]
    # Added 31 October 2026; absent (so earlier keys are unchanged) unless used.
    fe = s.get("fe")
    if _truthy(fe) or _truthy(cluster_of(se)):
        key.append([_or(fe, None), se])
    places = s.get("places")
    if _truthy(places):
        key.append(places)
    return _json(key)


def head_p(t: dict):
    """The headline p of a term: pH, or pR for an entry logged before pH existed."""
    return t["pH"] if "pH" in t else t.get("pR")


def bh(log: list[dict]) -> dict:
    """Benjamini-Hochberg across every distinct explanatory-variable hypothesis in the log, hidden
    ones included, each counted once at its first run's headline p (lines 4470-4496).

    Returns {"m", "runs", "hidden", "adjusted": {hyp_key: adjusted p}}.
    """
    first: dict[str, float] = {}
    for e in log:
        if not _truthy(e.get("error")):
            for t in e["terms"]:
                if t["role"] == "x" and head_p(t) is not None:
                    k = hyp_key(e, t)
                    if k not in first:
                        first[k] = head_p(t)
    H = list(first.items())
    m = len(H)
    o = sorted(range(m), key=lambda i: H[i][1])  # ranks by p, ascending; ties keep log order
    adj: dict[str, float] = {}
    run = 1
    # Step-up: adjusted p_(r) = min over s >= r of p_(s) m / s, capped at 1 (run starts at 1).
    for r in range(m - 1, -1, -1):
        run = min(run, (H[o[r]][1] * m) / (r + 1))
        adj[H[o[r]][0]] = run
    return {
        "m": m,
        "runs": sum(0 if _truthy(e.get("error")) else sum(1 for t in e["terms"] if t["role"] == "x") for e in log),
        "hidden": sum(1 for e in log if _truthy(e.get("cleared"))),
        "adjusted": adj,
    }


# ---- validSpec -----------------------------------------------------------------------------------

def valid_spec(ctx: Context, s, lenient: bool = False) -> str | None:
    """Why a specification cannot be run, or None when it can (lines 4843-4897).

    A composite's components are registered in ctx (ensure_composite with no unit), as the viewer
    does. The places filter is not supported.
    """
    if not isinstance(s, dict):
        return "not a conjecture spec"
    y, x, c = _get(s, "y"), _get(s, "x"), _get(s, "c")
    if not _truthy(y) or not _is_object(y) or not isinstance(x, list) or not isinstance(c, list):
        return "not a conjecture spec"
    st = _get(s, "statement")
    if not _nullish(st) and (not isinstance(st, str) or _len16(st) > 4000):
        return "the statement must be text"
    unit = _get(s, "unit")
    if not (isinstance(unit, str) and unit in ctx.units):
        return f"unknown unit {_slice16(_js_string(unit), 40)}"
    if len(x) > 10 or len(c) > 20:
        return "too many variables"
    keys = []
    comp = _get(s, "composite")
    if not _nullish(comp):
        if not good_parts(ctx, comp):
            return "the composite needs 2 to 30 indicators with a direction"
        ensure_composite(ctx, comp, None)
    for v in [y, *x, *c]:
        if not _truthy(v) or not _is_object(v):
            return "a variable is malformed"
        vk, vt = _get(v, "key"), _get(v, "tf")
        if vk == "composite" and _nullish(comp):
            return "the composite has no components"
        if not _own(ctx.variables, vk):
            return f"unknown variable {_slice16(_js_string(vk), 60)}"
        if not (isinstance(vt, str) and vt in TF):
            return f"unknown transform {_slice16(_js_string(vt), 40)}"
        keys.append(vk)
    if len(set(keys)) != len(keys):
        return "a variable appears twice"
    if not _nullish(_get(s, "places")):
        return "the places filter is not supported"
    if not x:
        return "no explanatory variable"
    if any(_get(v, "sign") not in ("+", "-", "0") for v in x):
        return "an expected sign is missing"
    model = _get(s, "model")
    if not (isinstance(model, str) and model in ("ols", "poisson")):
        return f"unknown model {_slice16(_js_string(model), 40)}"
    if model == "poisson" and (not ctx.variables[_get(y, "key")].is_count() or _get(y, "tf") != "none"):
        return "Poisson needs an untransformed count outcome"
    se = _get(s, "se")
    se = None if se is _UNDEFINED else se
    clv = cluster_of(se)
    if not (isinstance(se, str) and se in (("hc1", "classical") if model == "ols" else ("robust",))) and not (
        _truthy(clv) and _own(ctx.groups, clv)
    ):
        return "unknown standard errors"
    fe = _get(s, "fe")
    if not _nullish(fe) and not _own(ctx.groups, fe):
        return "unknown fixed effects"
    fe = None if fe is _UNDEFINED else fe
    if not group_ok(ctx, fe, unit, True) or not group_ok(ctx, clv, unit):
        return "fixed effects or clusters at a level the unit is not below"
    ex = _get(s, "exposure")
    if not _nullish(ex) and not (isinstance(ex, str) and ex in ctx.expo):
        return "unknown exposure"
    w = _get(s, "weights")
    if not (isinstance(w, str) and w in ("contig", "knn", "h3")) and not (lenient and _nullish(w)):
        return "unknown neighbour weights"
    kk = _get(s, "k")
    if not _is_integer(kk) or kk < 1 or kk > 20:
        return "k must be a whole number, 1 to 20"
    perms = _get(s, "perms")
    if not _is_integer(perms) or perms < 99 or perms > 20000:
        return "perms must be a whole number, 99 to 20,000"
    mperms = _get(s, "mperms")
    if not _is_integer(mperms) or mperms < 99 or mperms > 9999:
        return "mperms must be a whole number, 99 to 9,999"
    seed = _get(s, "seed")
    if not _is_integer(seed) or seed < 0 or seed > 4294967295:  # mulberry32 takes a 32-bit unsigned seed
        return "seed must be a whole number"
    return None
