"""The response table of referee rounds (anora.analysis.rounds): for each round, each request with the tests that
answer it and their estimates, then every hypothesis tested during the round with its Benjamini-Hochberg p within
the round and across all tests. Markdown or LaTeX (anora.paper.prereg_report's writers). Every number is a logged
one; nothing is worded causally.
"""
from __future__ import annotations

import json

from anora.analysis import rounds as rd
from anora.analysis.log import read_log
from anora.analysis.prereg import _var as pr_var
from anora.analysis.verify_log import NOT_ANCHORED
from anora.paper import common as c
from anora.paper.prereg_report import to_md, to_tex
from anora.stats.run import head_p, hyp_key

TITLE = "Responses to the referees"
REQ_HEAD = ["Request", "Asked", "Tests", "Estimates", "Note"]
HYP_HEAD = ["Test", "Explanatory variable", "Expected sign", "Observed sign", "Coefficient", "Headline p",
            "BH p, this round", "BH p, all tests"]


def _estimates(e: dict, fam: dict, fa: dict) -> str:
    """One answering test's estimates in a line: each explanatory variable's b, headline p and BH p
    within the round (`fam`). `fa`, the all-tests family, is not used here; the hypothesis table shows it."""
    if e.get("error"):
        return f"#{e['id']} did not run: {e['error']}"
    return "; ".join(f"#{e['id']} {pr_var(t)}: b = {c.num(t['b'])}, headline p = {c.pnum(head_p(t))}, BH p in the "
                     f"round {c.pnum(fam['adjusted'].get(hyp_key(e, t)))}" for t in c.x_terms(e))


def build(project_dir) -> dict:
    """The report's blocks, in prereg_report's shape: ("h", text), ("p", text), ("table", head, rows).
    RoundError when no round was opened."""
    st = rd.state(project_dir)
    if not st["rounds"]:
        raise rd.RoundError("no round has been opened (`anora round open --title ...`)")
    log = read_log(project_dir)
    by_id = {json.dumps(e["id"]): e for e in log}   # keyed by JSON text, so 3 and "3" stay distinct ids
    fams = rd.families(project_dir, log)
    fa = fams["all"]
    B: list[tuple] = [("p", (f"{c.count(len(st['rounds']), 'round')} of review, written from the analysis log's hash chain. "
                            f"Benjamini-Hochberg is adjusted within each round's tests and across all {c.count(fa['m'], 'hypothesis', 'hypotheses')} "
                            "in the log; both are given, because a round's re-runs are still part of everything that was tried."))]
    for r in st["rounds"]:
        fam = fams[r["id"]]
        B += [("h", f"{r['id']}: {r['title']}"),
              ("p", f"Opened {r['opened']} by {r['by']}; " + (f"closed {r['closed']}." if r["closed"] else "still open.")
               + f" {c.count(len(r['tests']), 'test')} run during the round ({c.count(fam['m'], 'hypothesis', 'hypotheses')}).")]
        rows = []
        for q in r["requests"]:
            tests = [t for a in q["answers"] for t in a["tests"]]
            est = [_estimates(by_id[json.dumps(t)], fam, fa) for t in tests if json.dumps(t) in by_id]
            notes = [a["note"] for a in q["answers"] if a["note"]]
            rows.append([q["id"], q["text"], ", ".join(f"#{t}" for t in tests) or "none yet", "; ".join(est) or "—",
                         " ".join(notes) or ""])
        B.append(("table", REQ_HEAD, rows) if rows else ("p", "No request was recorded in this round."))
        hyp = []
        for e in (by_id[json.dumps(t)] for t in r["tests"] if json.dumps(t) in by_id):
            if e.get("error"):
                hyp.append([str(e["id"]), f"did not run: {e['error']}", "", "", "", "", "", ""])
                continue
            for t in c.x_terms(e):
                k = hyp_key(e, t)
                hyp.append([str(e["id"]), pr_var(t), c.SIGN.get(t.get("sign"), c.NR), c.observed(t["b"]), c.num(t["b"]),
                            c.pnum(head_p(t)), c.pnum(fam["adjusted"].get(k)), c.pnum(fa["adjusted"].get(k))])
        if hyp:
            B.append(("table", HYP_HEAD, hyp))
    B += [("p", c.READ_WITH), ("p", NOT_ANCHORED)]
    return {"title": TITLE, "blocks": B, "families": fams}


def render(project_dir, fmt: str = "md") -> str:
    """The report as "tex", else Markdown."""
    r = build(project_dir)
    return to_tex(r) if fmt == "tex" else to_md(r)
