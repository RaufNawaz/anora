"""The "what was tried" appendix: every test in the analysis log in order, hidden ones included and
marked, with its statement, its outcome variable, each explanatory variable's expected and observed
sign, headline p and Benjamini-Hochberg-adjusted p; the disclosure sentence with N, M and H from the
log; and each specification curve drawn (analyses/curves/*.json) summarised, with its exploratory note.
Markdown, LaTeX (longtable) or Word.
"""
from __future__ import annotations

import json

from anora.analysis import prereg as pr
from anora.analysis.log import _decode
from anora.analysis.more import CURVE_NOTE, CURVE_P_NOTE, CURVES
from anora.paper import common as c
from anora.paper.docx import docx
from anora.paper.tables import PREAMBLE
from anora.stats.run import head_p

TITLE = "What was tried"
HEAD = ["Test", "Shown", "Statement", "Outcome variable", "Explanatory variable", "Expected sign", "Observed sign",
        "Headline p", "BH-adjusted p"]
WIDTHS = (".08", ".06", ".19", ".11", ".13", ".08", ".08", ".07", ".07")
# Once a plan is sealed (anora.analysis.prereg), a Plan column after Shown: planned, deviation, exploratory, pre-seal.
PLAN_HEAD = [*HEAD[:2], "Plan", *HEAD[2:]]
PLAN_WIDTHS = (".08", ".06", ".08", ".13", ".11", ".13", ".08", ".08", ".07", ".07")


def disclosure(pp: c.Paper) -> str:
    """The fixed sentence: N tests, M distinct hypotheses, H hidden (anora.stats.run.bh's m and hidden), A of the N
    run by an AI (log entries whose "via" is "ai:<provider>/<model>", anora.ai), and R runs of code files (the log's
    code-run events, anora.workbench.run), which are outside the adjustment; and the checks opened, when there are
    any."""
    from anora.workbench.run import count
    n, m, h, r = len(pp.log), pp.bh["m"], pp.bh["hidden"], count(pp.root)
    a = sum(str(e.get("via") or "").startswith("ai:") for e in pp.log)
    return (f"We ran {c.count(n, 'test')} of {c.count(m, 'distinct hypothesis', 'distinct hypotheses')}; "
            f"{h} of these tests {'is' if h == 1 else 'are'} not shown in the main text and "
            f"{'remains' if h == 1 else 'remain'} in the multiple-testing adjustment. An AI ran {a} of the "
            f"{c.count(n, 'test')}. We also ran code files "
            f"{c.count(r, 'time')}; each run is logged, but none is in the adjustment, because what a hand-written "
            "script tests cannot be read from it." + _opened(pp))


def _opened(pp: c.Paper) -> str:
    """The disclosure's sentence on checks opened (check-viewed events, decision 7; anora.analysis.checkview), only
    when the log holds any, so a log without them reads as it did."""
    from anora.analysis.checkview import KIND
    from anora.analysis.log import events
    k = len(events(pp.root, KIND))
    return (f" The log records {c.count(k, 'on-demand check')} opened in Anora's app (one line per result shown in a "
            "session; checks run from the command line or Python are not recorded); none is a test, and none is in the "
            "adjustment." if k else "")


def _curves(pp: c.Paper) -> list[dict]:
    """Every saved specification curve, in the log order of the test it was drawn from (unknown ids last)."""
    d = pp.root / CURVES
    # Ids keyed by their JSON text, so an int id and the same id read back from a file compare equal.
    order = {json.dumps(e.get("id")): i for i, e in enumerate(pp.log)}
    out = [_decode(json.loads(f.read_text(encoding="utf-8"))) for f in sorted(d.glob("*.json"))] if d.is_dir() else []
    return sorted(out, key=lambda x: order.get(json.dumps(x.get("id")), len(order)))


def _plan_text(pp: c.Paper, ev: list[dict], labs: dict) -> str:
    """The paragraph on the sealed plan: when it was sealed, and how many tests are planned, deviations,
    exploratory or pre-seal. `ev`: the seal events, first seal first; `labs`: each test's plan label."""
    n = {s: sum(1 for e in pp.log if pr.label_of(labs, e)["status"] == s) for s in pr.STATUSES}
    fam = pr.families(pp.root, pp.log, labs)
    return (f"A plan of {c.count(ev[0]['n_planned'], 'test')} was sealed on {ev[0]['ts']} (SHA-256 "
            f"{ev[0]['plan_sha256']}" + (f", amended {c.count(len(ev) - 1, 'time')}" if len(ev) > 1 else "")
            + f"). Of the tests above, {n['planned']} ran as planned, {n['deviation']} deviate from a planned test, "
            f"{n['exploratory']} are exploratory and {n['pre-seal']} were run before the seal. Benjamini-Hochberg within "
            f"the planned family covers {c.count(fam['planned']['m'], 'hypothesis', 'hypotheses')}; the adjusted p "
            "above is across all tests. The plan report (plan_report.md) gives both, with each deviation's fields.")


def build(pp: c.Paper) -> dict:
    """The appendix as data: {title, text (paragraphs), head, widths, rows (one per test and explanatory
    variable; the test's own cells only on its first row), curves, curve_note, read_with}."""
    rows = []
    ev = pr.seal_events(pp.root)
    labs = pr.labels(pp.root) if ev else None
    for e in pp.log:
        test = str(e["id"]) + (f" (re-run of {e['maupOf']})" if e.get("maupOf") is not None else "")
        base = [test, "hidden" if e.get("cleared") else "yes", e.get("statement") or "",
                c.name(pp, e["spec"]["y"]["key"], e["spec"]["y"]["tf"])]
        if labs is not None:
            lab = pr.label_of(labs, e)
            base.insert(2, lab["status"] + (f" ({lab['plan_id']})" if lab["plan_id"] else ""))
        blank = [""] * len(base)
        if e.get("error"):
            rows.append([*base, f"did not run: {e['error']}", "", "", "", ""])
            continue
        for t in c.x_terms(e):
            rows.append([*base, c.name(pp, t["key"], t["tf"]), c.SIGN.get(t.get("sign"), c.NR), c.observed(t["b"]),
                         c.pnum(head_p(t)), c.pnum(c.bh_p(pp, e, t))])
            base = blank
    failed = sum(1 for e in pp.log if e.get("error"))
    text = [disclosure(pp),
            (f"Each distinct hypothesis (a specification at a unit and one of its explanatory variables) is counted "
             f"once, at its first run's headline p, and the Benjamini-Hochberg adjustment covers all {pp.bh['m']}. "
             "The headline p is the largest of the p from the test's own standard errors, the Conley p at each cutoff "
             "and the spatial-noise placebo p.")]
    if ev:
        text.append(_plan_text(pp, ev, labs))
    if failed:
        text.append(f"{failed} of the {c.count(len(pp.log), 'test')} did not run and "
                    f"{'adds' if failed == 1 else 'add'} no hypothesis; {'it is' if failed == 1 else 'they are'} "
                    "listed below.")
    curves = []
    for cv in _curves(pp):
        tm = cv.get("term") or {}
        curves.append(f"Test {cv.get('id')}, {c.name(pp, tm.get('key'), tm.get('tf', 'none'))}: "
                      f"{(cv.get('summary') or {}).get('text') or c.NR}")
    return {"title": TITLE, "text": text, "rows": rows, "curves": curves, "head": PLAN_HEAD if ev else HEAD,
            "widths": PLAN_WIDTHS if ev else WIDTHS,
            "curve_note": f"Exploratory. {CURVE_NOTE} {CURVE_P_NOTE}", "read_with": c.READ_WITH}


def to_md(a: dict) -> str:
    """The built appendix as Markdown (a pipe table)."""
    L = [f"# {a['title']}", "", *[x for t in a["text"] for x in (c.md(t), "")],
         "| " + " | ".join(a["head"]) + " |", "|" + "---|" * len(a["head"])]
    L += ["| " + " | ".join(c.md(x) for x in r) + " |" for r in a["rows"]]
    L += ["", c.md(a["read_with"]), ""]
    if a["curves"]:
        L += ["## Specification curves", "", c.md(a["curve_note"]), ""] + [f"- {c.md(x)}" for x in a["curves"]] + [""]
    return "\n".join(L)


def to_tex(a: dict, standalone: bool = False) -> str:
    """The built appendix as LaTeX: a longtable (it runs over pages) to \\input, or with `standalone`
    a whole document that compiles on its own."""
    # p{} columns, ragged right, at the fractions of the line width in a["widths"].
    spec = "".join(rf">{{\raggedright\arraybackslash}}p{{{w}\linewidth}}" for w in a["widths"])
    L = [f"% Anora: {a['title']}, from analyses/log.jsonl."]
    if not standalone:
        L.append(r"% Needs \usepackage{booktabs}, \usepackage{longtable} and \usepackage{array} in the preamble.")
    L += [rf"\section*{{{c.tex(a['title'])}}}", *[c.tex(t) + "\n" for t in a["text"]],
          r"\begingroup\scriptsize\setlength{\tabcolsep}{3pt}", rf"\begin{{longtable}}{{{spec}}}", r"\toprule",
          " & ".join(c.tex(h) for h in a["head"]) + r" \\", r"\midrule", r"\endhead",
          *[" & ".join(c.tex(x) for x in r) + r" \\" for r in a["rows"]], r"\bottomrule", r"\end{longtable}",
          r"\endgroup", "", c.tex(a["read_with"]), ""]
    if a["curves"]:
        L += [r"\subsection*{Specification curves}", c.tex(a["curve_note"]), "", r"\begin{itemize}",
              *[rf"\item {c.tex(x)}" for x in a["curves"]], r"\end{itemize}"]
    if standalone:
        return "\n".join([*PREAMBLE[:-1], r"\usepackage{array}", PREAMBLE[-1], *L, r"\end{document}"]) + "\n"
    return "\n".join(L) + "\n"


def to_docx(a: dict) -> bytes:
    """The built appendix as a landscape Word document (nine columns do not fit portrait)."""
    blocks = [("title", a["title"]), *[("para", t) for t in a["text"]], ("table", [a["head"], *a["rows"]], 1),
              ("note", a["read_with"])]
    if a["curves"]:
        blocks += [("heading", "Specification curves"), ("note", a["curve_note"]), *[("para", x) for x in a["curves"]]]
    return docx(blocks, landscape=True)


def render(pp: c.Paper, fmt: str, standalone: bool = False):
    """The appendix in `fmt`: "md" or "tex" (str), anything else Word (bytes)."""
    a = build(pp)
    return to_md(a) if fmt == "md" else to_tex(a, standalone) if fmt == "tex" else to_docx(a)
