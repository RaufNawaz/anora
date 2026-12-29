"""The plate's Next checks (docs/VISION_1_0.md Move 3, layer 2; PLAN_1_0 0.3) and its receipt's place in the log.

Next checks are on-demand checks picked by a fixed table on the logged test, never by an AI: the first three rules
that fire, in table order. Rauf's ruling of 26 December 2026 (decision 3) set the thresholds as called: fewer than
30 clusters, variance above twice the mean, no logged rerun. Nothing here is logged or changes the logged run: each
rule reads the logged entry, the run's per-unit values (analyses/units/<id>.json, as the residual plot does) and the
log's rerun events. A new logged test (the same test at every unit, `maupOf`, counted in Benjamini-Hochberg) is never
a next check; the page shows it apart, under "New test". Re-running across H3 resolutions waits on ROADMAP #13.

    rule          condition on the logged test                              check offered
    one_unit      leaving out its most influential unit changes the sign    DFBETAS and the leverage plot (OLS)
    few_clusters  clustered, fewer than 30 clusters                         wild cluster bootstrap, its resolution (OLS)
    moran         residual Moran's I, p < 0.05                              LM tests for lag and error (OLS)
    binary        the outcome is 0 or 1 in every unit                       logit refit (OLS)
    counts        a count outcome whose variance is above twice its mean   dispersion test, then negative binomial
                                                                            (both need a Poisson test: on OLS, said so)
    rerun         no rerun in Stata or R in the log that finished           rerun the generated code in Stata or R

A count is what the codebook calls one (Variable.is_count: its flag, else the n_ prefix, as flags.py reads it),
whole and none below 0; a rerun finished when it agreed or was compared and differed (one whose program was not
found, or that stopped, is logged too, with ok false and nothing compared).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from anora.analysis.flags import fn, peq
from anora.analysis.log import LOG, _raw, aliases, along, units_path
from anora.analysis.more import WILD_B
from anora.stats.wildboot import MAX_ENUM

CLUSTERS = 30        # decision 3: fewer clusters than this fires the wild cluster bootstrap
DISPERSION = 2       # decision 3: a count's variance above this many times its mean
MORAN_P = 0.05       # the table's: residual Moran's I below this p fires the LM tests
SEALS = ("plan-sealed", "plan-amended")

# (rule, its condition as the page states it, the check it offers, the check's name on the page)
RULES = (
    ("one_unit", "One unit changes the sign", "dfbeta", "DFBETAS and the leverage plot"),
    ("few_clusters", f"Clustered, fewer than {CLUSTERS} clusters", "wildboot", "Wild cluster bootstrap"),
    ("moran", f"Residual Moran's I, p < {MORAN_P}", "lm", "LM tests for lag and error"),
    ("binary", "Outcome 0 or 1 in every unit", "logit", "Logit refit"),
    ("counts", f"Counts with variance above {DISPERSION} times the mean", "dispersion",
     "Dispersion test, then negative binomial"),
    ("rerun", "No logged rerun in Stata or R", "rerun", "Rerun in Stata or R"),
)


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def resolution(G: int) -> str:
    """What the wild cluster bootstrap can resolve on G clusters (anora.stats.wildboot): every sign pattern when
    2^G is at most the draws, its p then in steps of 2 / 2^G (patterns come in mirror pairs); else seeded draws."""
    if 2**G <= min(WILD_B, MAX_ENUM):
        step = 2 / 2**G
        return f"{G} clusters: p in steps of {f'{step:.3f}'.rstrip('0') if step >= 0.001 else f'{step:.2g}'}"
    return f"{G} clusters: {WILD_B:,} random sign patterns"


def outcome_summary(y, is_count: bool) -> dict | None:
    """The fitted outcome's n, mean and variance (n - 1), whether it is 0 or 1 everywhere, and whether it is a count
    (is_count, the variable's Variable.is_count(), and its values whole and none below 0); None for no values."""
    ys = [float(v) for v in y if _num(v) is not None]
    if not ys:
        return None
    n = len(ys)
    mean = sum(ys) / n
    var = sum((v - mean) ** 2 for v in ys) / (n - 1) if n > 1 else None
    nonneg = min(ys) >= 0
    whole = all(v == int(v) for v in ys)
    return {"n": n, "mean": mean, "var": var, "binary": all(v in (0.0, 1.0) for v in ys),
            "count": bool(is_count) and nonneg and whole}


def evaluate(e: dict, outcome: dict | None, reruns: list[dict], *, unit_plural: str = "units",
             y_label: str | None = None, stale: bool = False) -> list[dict]:
    """Every rule of RULES on logged test e, in table order: {rule, when, check, label, fired, why}. outcome is
    outcome_summary's (None when the per-unit values cannot be read), reruns the log's rerun events of e. A test
    that did not run, or whose data changed since (its checks refuse), fires none."""
    s = e.get("spec") or {}
    ols = s.get("model") == "ols"
    raw_y = (s.get("y") or {}).get("tf", "none") == "none"
    alive = not e.get("error") and not stale
    ylab = y_label or (s.get("y") or {}).get("key", "the outcome")
    out = []
    for rule, when, check, label in RULES:
        why, hit = None, False
        if rule == "one_unit":
            top = ((e.get("frag") or {}).get("top") or {})
            fit = top.get("fit")
            for j, t in enumerate(e.get("terms") or []):
                b, fb = _num(t.get("b")), _num(fit["b"][j]) if fit and j < len(fit.get("b") or []) else None
                if t.get("role") == "x" and b is not None and fb is not None and (b > 0) != (fb > 0) and b != 0:
                    hit, why = ols, f"without {top.get('name')} the estimate changes sign"
                    break
        elif rule == "few_clusters":
            G = e.get("G")
            if str(s.get("se") or "").startswith("cl_") and isinstance(G, int) and G < CLUSTERS:
                hit, why = ols, resolution(G)
        elif rule == "moran":
            M = e.get("moran") or {}
            p = _num(M.get("p"))
            if p is not None and p < MORAN_P:
                hit, why = ols, f"Moran's I {fn(M.get('I'), 2)}, {peq(p)}"
        elif rule == "binary":
            if outcome and raw_y and outcome["binary"]:
                hit, why = ols, f"{ylab} is 0 or 1 in every one of the {outcome['n']} {unit_plural}"
        elif rule == "counts":
            var, mean = (_num(outcome.get("var")), _num(outcome.get("mean"))) if outcome else (None, None)
            if outcome and raw_y and outcome["count"] and var is not None and mean and var > DISPERSION * mean:
                hit, why = True, f"variance {fn(var, 2)}, {var / mean:.1f} times the mean {fn(mean, 2)}"
                if ols:
                    why += "; the dispersion test and negative binomial need a Poisson test"
        elif rule == "rerun" and not any(r.get("lang") in ("stata", "r") and finished(r) for r in reruns):
            tried = any(r.get("lang") in ("stata", "r") for r in reruns)
            hit, why = True, "no rerun in Stata or R in the log finished" if tried else "no rerun in Stata or R in the log"
        out.append({"rule": rule, "when": when, "check": check, "label": label, "fired": bool(hit and alive),
                    "why": why})
    return out


def finished(r: dict) -> bool:
    """A logged rerun that ran to the end: it agreed, or it was compared and differed (its worst difference is
    logged). One whose program was not found, or that stopped, is logged with ok false and no worst."""
    return r.get("ok") is True or _num(r.get("worst")) is not None


def first(rows: list[dict], n: int = 3) -> list[dict]:
    """The first n rules that fired, in table order: the Next checks the page offers."""
    return [r for r in rows if r["fired"]][:n]


def place(project_dir, id_) -> dict | None:
    """Where test id_ sits in analyses/log.jsonl: {line, lines, hash, last, seal, reruns}, lines counted from 1 (the
    header is line 1); last the log's last hash, the one to anchor; seal the plan seal or amendment in force when it
    was logged ({line, hash, event, ts}, None before any); reruns its rerun events ({lang, version, ok, worst,
    line}); anchor the log's latest anchored event ({line, anchor, lines, how, commit, ts}, anora.analysis.anchor;
    None before any). None when the log has no such test."""
    raw = _raw(Path(project_dir) / LOG)
    key, alias = json.dumps(id_), aliases(raw)
    got = anchor = None
    reruns = []
    # The seal in force along each line's own ancestry (a merged branch's test never sees the other side's seal).
    seals = along(raw, lambda s, o: o if o.get("type") == "event" and o.get("event") in SEALS else s)
    at = {o.get("hash"): i for i, o in enumerate(raw, 1)}
    for i, (o, s) in enumerate(zip(raw, seals, strict=True), 1):
        if o.get("type") == "event" and o.get("event") == "anchored":
            anchor = {"line": i, "anchor": o.get("anchor"), "lines": o.get("lines"), "how": o.get("how"),
                      "commit": o.get("commit"), "ts": o.get("ts")}
        if o.get("type", "test") == "test" and json.dumps(alias.get(o.get("hash"), o.get("id"))) == key and got is None:
            got = {"line": i, "hash": o.get("hash"), "seal": s and {"line": at[s.get("hash")], "hash": s.get("hash"),
                                                                   "event": s["event"], "ts": s.get("ts")}}
        elif (o.get("type") == "event" and o.get("event") == "rerun"
              and json.dumps(alias.get(o.get("hash"), o.get("of"))) == key):
            reruns.append({"lang": o.get("lang"), "version": o.get("version"), "ok": o.get("ok"),
                           "worst": o.get("worst"), "line": i})
    if got is None:
        return None
    return {**got, "lines": len(raw), "last": raw[-1].get("hash"), "reruns": reruns, "anchor": anchor}


def plate(project_dir, ctx, e: dict, *, stale: bool, blinded: set) -> dict:
    """What the plate shows beyond the log's entry: its place in the log (place()), the outcome's summary from the
    run's per-unit values (or why there is none), every rule of the table and the Next checks. blinded: the blinded
    variables the test reads, a composite's parts among them (none of its per-unit values is then summed up)."""
    at = place(project_dir, e["id"]) or {"line": None, "lines": None, "hash": None, "last": None, "seal": None,
                                         "reruns": [], "anchor": None}
    s = e["spec"]
    ykey = s["y"]["key"]
    outcome, why = None, None
    path = units_path(project_dir, e["id"])
    if e.get("error"):
        why = "the test did not run"
    elif blinded:
        names = sorted(blinded)
        why = f"{' and '.join(names)} {'is' if len(names) == 1 else 'are'} blinded until the plan is sealed"
    elif s["y"].get("tf", "none") != "none":
        why = f"the outcome is transformed ({s['y']['tf']}), so it is neither a count nor 0 or 1"
    elif not path.is_file():
        why = "the run's per-unit values are not in analyses/units/ on this computer"
    else:
        y = json.loads(path.read_text(encoding="utf-8")).get("y") or []
        v = ctx.variables.get(ykey)
        outcome = outcome_summary(y, v is not None and v.is_count())
    rows = evaluate(e, outcome, at["reruns"], unit_plural=ctx.unitn.get(e["unit"], e["unit"]),
                    y_label=ctx.label(ykey), stale=stale)
    return {"id": e["id"], **at, "outcome": outcome, "outcome_why": why, "rules": rows, "next": first(rows),
            "stale": stale}
