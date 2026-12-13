"""The log exported (CSV, Markdown, JSON), a re-run of logged specs, and one unit's data as CSV.
"""
from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime

from anora import __version__
from anora.analysis.flags import fn
from anora.analysis.log import _plain, run_and_log
from anora.analysis.more.curves import _js
from anora.codegen.data import SIGNL
from anora.stats.context import Context
from anora.stats.jsnum import js_str, to_fixed
from anora.stats.run import bh, head_p, hyp_key, valid_spec

RERUN_MAX = 200


def csv_cell(v) -> str:
    """The viewer's csvCell: a formula-like text is defused with a leading apostrophe."""
    s = _js(v)
    if isinstance(v, str) and s[:1] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            numeric = math.isfinite(float(s))
        except ValueError:
            numeric = False
        if not numeric:
            s = "'" + s
    return '"' + s.replace('"', '""') + '"' if any(ch in s for ch in ',"\n\r') else s


def _signof(t: dict) -> dict:
    """{"match": whether term t's coefficient has its predicted sign}, None when no sign was predicted."""
    if not t.get("sign") or t["sign"] == "0":
        return {"match": None}
    return {"match": (t["b"] > 0) - (t["b"] < 0) == (1 if t["sign"] == "+" else -1)}


def log_rows(log: list[dict], cuts: list) -> list[dict]:
    """The viewer's logRows: one row per explanatory variable of each run, one per failed run."""
    adj = bh(log)["adjusted"]
    out = []
    for e in log:
        s, c = e["spec"], e.get("ctx") or {}
        base = {
            "id": e["id"], "timestamp": e["ts"], "statement": e.get("statement") or "", "unit": e["unit"],
            "model": s["model"], "se": s.get("se"), "outcome": s["y"]["key"], "outcome_transform": s["y"]["tf"],
            "controls": "; ".join(v["key"] if v["tf"] == "none" else f"{v['tf']}({v['key']})" for v in s["c"]),
            "exposure": s.get("exposure") or "", "weights": e["moran"]["w"] if e.get("moran") else "",
            "maup_of": "" if e.get("maupOf") is None else e["maupOf"], "hidden": "yes" if e.get("cleared") else "",
            "prefilled_from_map": "yes" if c.get("prefilled") else "",
            "map_views_before": "" if c.get("views") is None else c["views"], "data_id": e.get("dataId") or "",
        }
        if e.get("error"):
            out.append({**base, "error": e["error"]})
            continue
        for t in (t for t in e["terms"] if t["role"] == "x"):
            g = _signof(t)
            ecuts = e.get("cuts") or []
            # one column per project cutoff; '' where this run was not tested at that cutoff
            pk = {f"p_conley_{js_str(cut)}km": (t.get("pK") or [None] * len(ecuts))[ecuts.index(cut)]
                  if cut in ecuts else "" for cut in cuts}
            m = e.get("moran")
            out.append({
                **base, "variable": t["key"], "variable_transform": t["tf"], "expected_sign": SIGNL.get(t.get("sign"), ""),
                "exploratory": "yes" if t.get("sign") == "0" else "", "coef": t["b"], "se_robust": t["seR"],
                "p_robust": t["pR"], "se_classical": t["seC"], "p_classical": t["pC"], **pk,
                "p_placebo": t["placebo"]["p"] if t.get("placebo") else "", "p_headline": head_p(t),
                "p_bh": adj.get(hyp_key(e, t)),
                "sign_matches": "" if g["match"] is None else "yes" if g["match"] else "no",
                "n": e["n"], "dropped": e["nMiss"] + e["nBad"], "r2": "" if e["model"] == "poisson" else e.get("r2"),
                "pseudo_r2": e.get("pseudo") if e["model"] == "poisson" else "",
                "moran_i": m["I"] if m else "", "moran_p": m["p"] if m else "",
                "moran_test": (m.get("method") or "permutation, one-sided (before 30 Oct 2026)") if m else "",
                "error": "",
            })
    return out


def csv_cols(cuts: list) -> list[str]:
    """The log CSV's columns in the viewer's order, a Conley p column per cutoff."""
    return ["id", "timestamp", "statement", "unit", "model", "se", "outcome", "outcome_transform", "variable",
            "variable_transform", "controls", "exposure", "expected_sign", "exploratory", "coef", "se_robust",
            "p_robust", "se_classical", "p_classical", *[f"p_conley_{js_str(c)}km" for c in cuts], "p_placebo",
            "p_headline", "p_bh", "sign_matches", "n", "dropped", "r2", "pseudo_r2", "moran_i", "moran_p",
            "moran_test", "weights", "maup_of", "hidden", "prefilled_from_map", "map_views_before", "data_id", "error"]


def log_csv(log: list[dict], cuts: list) -> str:
    """The viewer's logCSV: log_rows under csv_cols, CRLF line ends."""
    cols = csv_cols(cuts)
    return "\r\n".join([",".join(cols), *(",".join(csv_cell(r.get(k)) for k in cols) for r in log_rows(log, cuts))]) \
        + "\r\n"


def _now() -> str:
    """UTC now as JavaScript's toISOString gives it (milliseconds, Z), as the viewer's exports stamp."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def log_md(log: list[dict], cuts: list, now: str | None = None) -> str:
    """The viewer's logMD, with Anora in place of the viewer and its notes made general."""
    b = bh(log)

    def md(s):
        """s as one Markdown table cell: pipes escaped, line breaks flattened."""
        return re.sub(r"[\r\n  ]+", " ", _js(s).replace("|", "\\|"))

    def fpv(p):
        """A p-value as the viewer prints it (4 decimals, '< 0.0001', '—' for none)."""
        return "—" if p is None or p == "" else "< 0.0001" if p < 0.0001 else to_fixed(p, 4)

    lines = [
        "# Conjectures tested in Anora",
        "",
        (f"Exported {now or _now()} from Anora {__version__}. {len(log)} runs in the log ({b['hidden']} hidden from "
        f"the page's table, all listed here), {b['m']} distinct explanatory-variable hypotheses; the BH column "
        "adjusts the headline p for all of them (Benjamini–Hochberg). The headline p is the largest of the chosen "
        "robust p, the Conley p at every cutoff and the spatial-noise placebo p."),
        "",
        ("| # | Run (UTC) | Conjecture | Specification | Unit | Model | Expected | Coef | Headline p | BH p | Sign | n "
        "| Moran's I (p) |"),
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in log_rows(log, cuts):
        if r.get("error"):
            lines.append(f"| {r['id']} | {r['timestamp'][:19]} | {md(r['statement'])} | | {r['unit']} | {r['model']} "
                         f"| | | | | | | {md(r['error'])} |")
            continue
        y = r["outcome"] if r["outcome_transform"] == "none" else f"{r['outcome_transform']}({r['outcome']})"
        x = r["variable"] if r["variable_transform"] == "none" else f"{r['variable_transform']}({r['variable']})"
        spec = f"{y} ~ {x}" + (f" + {r['controls']}" if r["controls"] else "")
        mor = "—" if r["moran_i"] == "" else f"{fn(r['moran_i'], 3)} ({fpv(r['moran_p'])})"
        of = "" if r["maup_of"] == "" else f" (re-run of #{r['maup_of']})"
        lines.append(
            f"| {r['id']}{of}{' (hidden)' if r['hidden'] else ''} | {r['timestamp'][:19]} | {md(r['statement'])} "
            f"| {md(spec)} "
            f"| {r['unit']} | {r['model']} | {r['expected_sign']}{' (exploratory)' if r['exploratory'] else ''} "
            f"| {fn(r['coef'], 4)} | {fpv(r['p_headline'])} | {fpv(r['p_bh'])} | {r['sign_matches'] or '—'} "
            f"| {r['n']} | {mor} |")
    lines += [
        "",
        ("Read with: these are associations among areal units, not among people (ecological inference), and none of "
        "them says why one thing goes with another. The BH adjustment covers the tests in this log, not the map views "
        "that suggested them. Before citing a result, check its fragility table (the unit one level up that holds "
        "most of the first variable, each top-level unit in turn, the most influential unit)."),
        "",
    ]
    return "\n".join(lines)


def log_json(log: list[dict], now: str | None = None) -> str:
    """The viewer's logJSON (format v2: the specs to re-run, the whole log), each entry with its
    terms' Benjamini-Hochberg-adjusted p (p_bh, null for a term that is not explanatory)."""
    b = bh(log)
    entries = [e if e.get("error") else {**e, "p_bh": [b["adjusted"].get(hyp_key(e, t)) if t["role"] == "x" else None
                                                       for t in e["terms"]]} for e in log]
    return json.dumps(_plain({
        "format": "anora-conjectures", "v": 2, "anora": __version__, "exported": now or _now(),
        "bh": {"m": b["m"], "runs": b["runs"], "hidden": b["hidden"]},
        # re-runs at other units (maupOf) are not specs of their own: specs lists only the tests as first run
        "specs": [e["spec"] for e in log if e.get("maupOf") is None], "log": entries,
    }), ensure_ascii=False, indent=1, allow_nan=False)


def rerun(project_dir, ctx: Context, obj) -> dict:
    """The viewer's rerun: one spec, a list of specs or a whole export ({"specs": [...]}); each of the
    first 200 that valid_spec accepts is run and logged again, marked reimported. Returns {ran, ids,
    refused (each distinct reason), message}."""
    specs = obj if isinstance(obj, list) else obj["specs"] if isinstance(obj, dict) and isinstance(
        obj.get("specs"), list) else [obj]
    ids, bad = [], []
    for s in specs[:RERUN_MAX]:
        why = valid_spec(ctx, s)
        if why:
            bad.append(why)
            continue
        e = run_and_log(project_dir, ctx, s, info={"reimported": True})
        if "refused" in e:
            bad.append(e["refused"])
        else:
            ids.append(e["id"])
    if len(specs) > RERUN_MAX:
        bad.append(f"only the first {RERUN_MAX} specs are run")
    why = list(dict.fromkeys(bad))                     # each reason once, in first-seen order
    ran = len(ids)
    msg = f"{ran} spec{'' if ran == 1 else 's'} re-run" + (f"; {len(bad)} refused ({'; '.join(why)})" if bad else "") + "."
    return {"ran": ran, "ids": ids, "refused": why, "message": msg}


def unit_csv(ctx: Context, u: str) -> str:
    """The viewer's unitCSV for any project: each unit's id (an H3 cell's with its centre), name, the
    id and name of each unit above it, its centroid, and every value at this unit."""
    t = ctx.tables[u]
    ups = [g for g in ctx.units[ctx.units.index(u) + 1:] if g != "hex"]   # coarser units; H3 cells nest in none
    name_of = {g: dict(zip(ctx.tables[g].ids, ctx.tables[g].names)) for g in ups}
    above = {g: ctx.group_of(g, u) for g in ups}
    keys = [k for k in t.columns if k != "composite"]
    cent = ctx.geometry[u].centroids
    hexes = u == "hex"
    head = (["h3", "lat", "lon"] if hexes else ["id", "name"]) + [x for g in ups for x in (f"{g}_id", g)] + \
        ([] if hexes else ["cent_lat", "cent_lon"])
    lines = [",".join(csv_cell(h) for h in head + keys)]
    for i, id_ in enumerate(t.ids):
        lon, lat = cent[i]
        pre = [id_, to_fixed(lat, 5), to_fixed(lon, 5)] if hexes else [id_, t.names[i]]
        for g in ups:
            gid = above[g][i]
            pre += [gid, name_of[g].get(gid, "") if gid else ""]
        if not hexes:
            pre += [to_fixed(lat, 5), to_fixed(lon, 5)]
        lines.append(",".join(csv_cell(v) for v in pre + [t.columns[k][i] for k in keys]))
    return "\r\n".join(lines) + "\r\n"
