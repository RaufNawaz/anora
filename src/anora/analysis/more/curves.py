"""The same test at every unit (logged) and the specification curve (not logged).
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

from anora.analysis.flags import fn
from anora.analysis.log import _decode, _plain, run_and_log
from anora.codegen.data import SIGNL
from anora.stats.context import Context
from anora.stats.curve import SC_MAX, curve_specs, quick_fit
from anora.stats.design import cj_data
from anora.stats.jsnum import js_str
from anora.stats.run import head_p, valid_spec

CURVES = Path("analyses") / "curves"     # <id>.json: the last curve drawn for a test


EVERY_UNIT_NOTE = (
    "Coefficient with its headline p (the largest of the robust, Conley and spatial-noise placebo p-values). Read "
    "this as scale sensitivity, not as a test of the modifiable areal unit problem, which would also need different "
    "zonings at one scale. Each unit has its own sample (the units left out differ, and a variable may reach only "
    "some units), and z-scores use that unit's own spread, so the coefficients estimate different quantities and "
    "need not agree even if nothing about places changed. Each re-run is logged as a further test.")


CURVE_NOTE = (
    "Re-estimates this test under every combination of the choices ticked and shows the coefficient each one "
    "gives, sorted, with the choices beneath it. It is not logged and adds no hypothesis to the multiple-testing "
    "count: it shows how much this result rests on choices, and it shows every one of them, so it cannot be used "
    "to pick the one that works. Coefficients are standardised so that units and transforms compare.")


CURVE_P_NOTE = (
    "p uses the test's own standard errors (robust, classical or clustered) where the unit allows them, otherwise "
    "robust; it does not allow for spatial correlation, so read the recorded test's Conley and placebo p beside it.")


def _row(ctx: Context, e: dict) -> dict:
    """What the viewer's table shows of one run."""
    if e.get("error"):
        return {"error": e["error"]}
    return {"n": e["n"], "dropped": e["nMiss"] + e["nBad"], "few": e["few"],
            "terms": [{"key": t["key"], "tf": t["tf"], "b": t["b"], "p": head_p(t)} for t in e["terms"]
                      if t["role"] == "x"],
            "fit": e.get("pseudo") if e["model"] == "poisson" else e.get("r2"),
            "moran": {"I": e["moran"]["I"], "p": e["moran"]["p"]} if e.get("moran") else None}


def every_unit(project_dir, ctx: Context, e: dict) -> dict:
    """Run test e at every unit where it can run, finest first, each logged as a re-run of e (maupOf),
    so each counts in Benjamini-Hochberg once per new hypothesis. Returns {of, ids, rows, note}."""
    rows, ids = [], []
    w = e["spec"].get("weights")
    for u in ctx.units:
        row = {"unit": u, "name": ctx.unit1.get(u, u), "level": (ctx.level_of or {}).get(u), "id": None,
               "as_tested": u == e["unit"], "skipped": None}
        if u == e["unit"]:
            rows.append({**row, "id": e["id"], **_row(ctx, e)})
            continue
        # H3 cells take only ring-1 weights; a test run on cells falls back to contiguity at polygon units
        spec = {**e["spec"], "unit": u, "weights": "h3" if u == "hex" else "contig" if w == "h3" else w}
        why = valid_spec(ctx, spec)
        d = cj_data(ctx, spec, u) if why is None else {"error": why}
        if "error" in d:
            rows.append({**row, "skipped": d["error"]})
            continue
        r = run_and_log(project_dir, ctx, spec, maup_of=e["id"], info=e.get("ctx"))
        ids.append(r["id"])
        rows.append({**row, "id": r["id"], **_row(ctx, r)})
    return {"of": e["id"], "ids": ids, "rows": rows, "note": EVERY_UNIT_NOTE}


def default_dims(e: dict) -> dict:
    """The viewer's boxes as first ticked: controls (when there are any), the unit, the outcome's
    transform (OLS), not the fixed effects."""
    s = e["spec"]
    return {"c": bool(s["c"]), "u": True, "tf": s["model"] == "ols", "fe": False}


def curve(ctx: Context, e: dict, dims: dict, xi: int = 0) -> dict:
    """Every specification of test e's curve fitted for the coefficient of its explanatory variable
    xi, sorted by the standardised coefficient as the viewer sorts them. ValueError for more than
    SC_MAX specifications."""
    s = e["spec"]
    valid_spec(ctx, s)                      # registers a composite's parts
    specs = curve_specs(ctx, e, dims)
    if len(specs) > SC_MAX:
        raise ValueError(f"{len(specs):,} specifications: more than {SC_MAX:,}, untick a choice")
    t0 = time.perf_counter()
    res = []
    for sp in specs:
        try:
            r = quick_fit(ctx, sp, 1 + xi)
        except Exception as err:  # noqa: BLE001 - the viewer counts any failure as one not estimated
            r = {"error": str(err) or type(err).__name__}
        res.append(r)
    secs = time.perf_counter() - t0
    items = [(i, sp, r) for i, (sp, r) in enumerate(zip(specs, res))
             if "error" not in r and isinstance(r["std"], float) and math.isfinite(r["std"])]
    items.sort(key=lambda x: x[2]["std"])
    v = s["x"][xi]
    want = 1 if v.get("sign") == "+" else -1 if v.get("sign") == "-" else 0
    n = len(items)

    def sig(r):
        return r["p"] is not None and r["p"] < 0.05

    def sgn(x):
        return (x > 0) - (x < 0)

    n_same = sum(1 for *_, r in items if want and sgn(r["std"]) == want)
    n_sig = sum(1 for *_, r in items if sig(r))
    n_sig_same = sum(1 for *_, r in items if sig(r) and want and sgn(r["std"]) == want)
    n_sig_opp = sum(1 for *_, r in items if sig(r) and want and sgn(r["std"]) == -want)
    med = items[n >> 1][2]["std"] if n else None       # the upper middle for an even n, as the viewer takes it
    # the spec matching the test (unit, transform, FE, number of controls); -1 if it failed or was not drawn
    as_tested = next((k for k, (_, sp, _) in enumerate(items)
                      if sp["unit"] == s["unit"] and sp["y"]["tf"] == s["y"]["tf"]
                      and (sp.get("fe") or None) == (s.get("fe") or None) and len(sp["c"]) == len(s["c"])), -1)
    bad = len(res) - n

    def pct(a):
        return f"{math.floor(100 * a / n + 0.5)}%" if n else "—"     # Math.round, not round-half-even

    took = f"{round(secs * 1000)} ms" if secs < 1 else f"{secs:.1f} s"
    signs = (f"{pct(n_same)} have the expected sign ({SIGNL[v['sign']]}); {pct(n_sig_same)} have it with p < 0.05, "
             f"and {pct(n_sig_opp)} have the opposite sign with p < 0.05." if want
             else f"No sign was predicted; {pct(n_sig)} have p < 0.05.")
    text = (f"{n} specifications estimated"
            + (f", {bad} could not be (a variable missing at that unit, a transform undefined, collinear)" if bad else "")
            + f", in {took}. Median standardised coefficient {fn(med, 3)}. {signs}")
    return {
        "id": e["id"], "x": xi, "term": {"key": v["key"], "tf": v["tf"], "sign": v.get("sign")}, "dims": dims,
        "n_specs": len(specs), "exploratory": True, "logged": False, "note": CURVE_NOTE, "p_note": CURVE_P_NOTE,
        "items": [{"rank": k + 1, "i": i, "as_tested": k == as_tested, "spec": sp, **r}
                  for k, (i, sp, r) in enumerate(items)],
        "failed": [{"i": i, "spec": sp, "error": r["error"]} for i, (sp, r) in enumerate(zip(specs, res)) if "error" in r],
        "summary": {"n": n, "failed": bad, "median": med, "expected": v.get("sign"), "same_sign": n_same, "sig": n_sig,
                    "sig_same": n_sig_same, "sig_opposite": n_sig_opp, "seconds": round(secs, 3), "text": text},
    }


def save_curve(project_dir, c: dict) -> Path:
    """Write curve c to analyses/curves/<id>.json (the last one drawn per test; a NaN raises, as JSON has none)."""
    p = Path(project_dir) / CURVES / f"{c['id']}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(_plain(c), ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n",
                 encoding="utf-8", newline="\n")
    return p


def read_curve(project_dir, id_) -> dict | None:
    """The curve save_curve wrote for test id_, or None when none was drawn."""
    p = Path(project_dir) / CURVES / f"{id_}.json"
    return _decode(json.loads(p.read_text(encoding="utf-8"))) if p.is_file() else None


def _js(v) -> str:
    """String(v), with null and undefined as ''."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    return js_str(v) if isinstance(v, (int, float)) else str(v)


def curve_csv(c: dict) -> str:
    """The viewer's curve CSV: a byte-order mark, every cell quoted, CRLF between lines."""
    head = ["rank", "unit", "outcome_transform", "fixed_effects", "se", "controls", "n", "b", "se_b", "p", "std_coef",
            "std_lo95", "std_hi95", "as_tested"]
    lines = [",".join(head)]
    for x in c["items"]:
        sp = x["spec"]
        row = [x["rank"], sp["unit"], sp["y"]["tf"], sp.get("fe") or "", sp["se"],
               " ".join(f"{w['key']}:{w['tf']}" for w in sp["c"]), x["n"], x["b"], x["se"], x["p"], x["std"], x["lo"],
               x["hi"], "yes" if x["as_tested"] else ""]
        lines.append(",".join('"' + _js(t).replace('"', '""') + '"' for t in row))
    return "\ufeff" + "\r\n".join(lines)
