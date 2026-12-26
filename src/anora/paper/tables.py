"""A regression table from chosen log entries, one column per test, in Markdown, LaTeX (booktabs; a
fragment or a standalone document), Word (anora.paper.docx) or CSV (the cells as shown, then the notes, for a
spreadsheet).

Each term's coefficient with its standard error in parentheses (or its 95% confidence interval in
brackets) under the test's own standard errors; for each explanatory variable the expected sign, the
headline p and the Benjamini-Hochberg-adjusted p; then n, R² or pseudo-R², the model, the unit, the
fixed effects, the standard errors and the Conley cutoffs. Notes state the standard errors, the
cutoffs, the number of units and the BH family's size. No significance stars unless asked for, and
then with their thresholds stated. Every number is the logged one, formatted. With eform, a Poisson column's
coefficients are rate ratios exp(b), their standard errors exp(b) SE (the delta method) and their intervals
exponentiated, as Stata's esttab, eform shows them; OLS columns are unchanged. The project's paper/labels.toml
(anora.paper.labels, written by the composer) renames rows, orders the terms and leaves out control and constant rows,
a note naming those left out; without it the table is as described above.
"""
from __future__ import annotations

import csv
import io
import math

from anora.paper import common as c
from anora.paper import labels as lb
from anora.paper.docx import docx
from anora.stats.run import head_p

FORMATS = ("md", "tex", "docx", "csv")
DASH_NOTE = "—: not computed (too few residual degrees of freedom, or a Conley covariance not positive definite)."


def _find(e: dict, role: str, key, tf: str) -> dict | None:
    """The test's term with this role, variable and transform; None when the test does not have it."""
    return next((t for t in e["terms"] if t["role"] == role and t["key"] == key and t["tf"] == tf), None)


def build(pp: c.Paper, ids, ci: bool = False, stars: bool = False, eform: bool = False) -> dict:
    """{title, head, rows (None: a rule), notes} for the tests ids (PaperError for a bad one)."""
    E = c.chosen(pp, ids)
    if not E:
        raise c.PaperError("no test to tabulate: name the tests, or show one that ran")
    L = pp.labels
    if L.get("error"):
        raise c.PaperError(L["error"])

    def name(key, tf: str = "none") -> str:
        """The row's name: its label in paper/labels.toml, else the codebook's."""
        return L["labels"].get(lb.term_of(key, tf)) or c.name(pp, key, tf)

    k = len(E)
    rows: list = [["Test", *[str(e["id"]) for e in E]],
                  ["Outcome", *[name(e["spec"]["y"]["key"], e["spec"]["y"]["tf"]) for e in E]], None]
    # Every term of any test, once: explanatory variables first, then controls, then the constant (unless
    # paper/labels.toml orders them); the control and constant rows it leaves out are named in a note.
    terms = lb.ordered(L, list(dict.fromkeys((t["role"], t["key"], t["tf"]) for role in ("x", "c", "const")
                                             for e in E for t in e["terms"] if t["role"] == role)))
    held = [str(e["id"]) for e in E if any(lb.term_of(t["key"], t["tf"]) in L["omit"] for t in c.x_terms(e))]
    if held:
        raise c.PaperError(f"paper/labels.toml leaves out an explanatory variable of test {', '.join(held)}: a "
                           "hypothesis's row stays in its table; take it out of [rows] omit")
    left = list(dict.fromkeys(name(key, tf) for role, key, tf in terms if lb.term_of(key, tf) in L["omit"]))
    terms = [r for r in terms if lb.term_of(r[1], r[2]) not in L["omit"]]
    for role, key, tf in terms:
        top, under = [name(key, tf)], [""]
        for e in E:
            t = _find(e, role, key, tf)
            if t is None:
                top.append("")
                under.append("")
                continue
            o = c.own(e, t)
            if eform and e["spec"]["model"] == "poisson":
                b, se, lo, hi = (_exp(t["b"]), _times(_exp(t["b"]), o["se"]), _exp(o["lo"]), _exp(o["hi"]))
            else:
                b, se, lo, hi = t["b"], o["se"], o["lo"], o["hi"]
            top.append(c.num(b) + (c.stars(head_p(t)) if stars else ""))
            under.append(f"[{c.num(lo)}, {c.num(hi)}]" if ci else f"({c.num(se)})")
        rows += [top, under]
    rows.append(None)
    xs = [(key, tf) for role, key, tf in terms if role == "x"]
    for key, tf in xs:
        of = f": {name(key, tf)}" if len(xs) > 1 else ""
        ts = [_find(e, "x", key, tf) for e in E]
        rows += [[f"Expected sign{of}", *["" if t is None else c.SIGN.get(t.get("sign"), c.NR) for t in ts]],
                 [f"Headline p{of}", *["" if t is None else c.pnum(head_p(t)) for t in ts]],
                 [f"BH-adjusted p{of}", *["" if t is None else c.pnum(c.bh_p(pp, e, t)) for e, t in zip(E, ts)]]]
    rows.append(None)
    pois = [e["spec"]["model"] == "poisson" for e in E]
    rows.append(["N", *[str(e["n"]) for e in E]])
    if not all(pois):
        rows.append(["R²", *["" if p else c.num(e.get("r2")) for e, p in zip(E, pois)]])
    if any(pois):
        rows.append(["Pseudo-R²", *[c.num(e.get("pseudo")) if p else "" for e, p in zip(E, pois)]])
    rows += [["Model", *[c.model_text(e) for e in E]],
             ["Unit", *[c.unit_name(pp, e["unit"]) for e in E]],
             ["Fixed effects", *[c.fe_text(pp, e) for e in E]],
             ["Standard errors", *[c.se_text(pp, e) for e in E]],
             ["Conley cutoffs (km)", *[c.km(e.get("cuts")) for e in E]]]

    col = [f"({i + 1})" for i in range(k)]
    what = "95% confidence intervals in brackets" if ci else "standard errors in parentheses"
    cuts = {c.km(e.get("cuts")) for e in E}
    notes = [
        (f"Each column is one test in the analysis log, named by its log id. Coefficients, with {what} beneath, "
         "use each column's own standard errors: " + "; ".join(f"{h} {c.se_text(pp, e)}" for h, e in zip(col, E))
         + "."),
        ("Headline p: the largest of the p from the column's own standard errors, the Conley p at each cutoff "
         "and the spatial-noise placebo p. Conley cutoffs: "
         + (f"{cuts.pop()} km." if len(cuts) == 1 else "; ".join(f"{h} {c.km(e.get('cuts'))} km"
                                                               for h, e in zip(col, E)) + ".")),
        (f"BH-adjusted p: Benjamini-Hochberg across all {pp.bh['m']} distinct hypotheses in the analysis log "
         f"({c.count(len(pp.log), 'test')}, {pp.bh['hidden']} of them hidden from the log's table and counted "
         "all the same)."),
        ("N is the number of units in each column's sample: " + "; ".join(
            f"{h} {e['n']} {c.unit_name(pp, e['unit'], True)}"
            + (f", {e['nMiss'] + e['nBad']} left out for a missing or undefined value" if e["nMiss"] + e["nBad"] else "")
            for h, e in zip(col, E)) + "."),
    ]
    if stars:
        notes.append(c.STARS_NOTE)
    if eform and any(pois):
        notes.append("Poisson columns show rate ratios, exp(b): their standard errors are exp(b) times the "
                     "coefficient's (the delta method) and their intervals the coefficient's exponentiated; the "
                     "p-values are the coefficient's.")
    hidden = [str(e["id"]) for e in E if e.get("cleared")]
    if hidden:
        notes.append(f"Hidden in the analysis log's table: {', '.join(hidden)}.")
    if any("—" in x for r in rows if r for x in r):
        notes.append(DASH_NOTE)
    if left:
        notes.append(f"Rows left out of this table: {', '.join(left)}. Every estimate is in the analysis log.")
    notes.append(c.READ_WITH)
    out = {"title": "Tests " + ", ".join(str(e["id"]) for e in E), "head": ["", *col], "rows": rows, "notes": notes}
    return out | {"labelled": True} if L["labels"] or L["order"] or L["omit"] else out


def to_md(t: dict) -> str:
    """A built table as Markdown: a bold title, a pipe table (rules dropped), then the notes."""
    L = [f"**{c.md(t['title'])}**", "", "| " + " | ".join(c.md(x) for x in t["head"]) + " |",
         "|" + "---|" * len(t["head"])]
    L += ["| " + " | ".join(c.md(x) for x in r) + " |" for r in t["rows"] if r is not None]
    notes = [("Notes: " if i == 0 else "") + c.md(n) for i, n in enumerate(t["notes"])]
    return "\n".join(L) + "\n\n" + "\n\n".join(notes) + "\n"


def _exp(v):
    """exp(v), or None for a missing or non-finite value (printed as "—")."""
    return None if v is None or isinstance(v, str) or not math.isfinite(v) else math.exp(v)


def _times(a, b):
    """a * b, or None when either is missing (the delta-method SE exp(b) * SE)."""
    return None if a is None or b is None or isinstance(b, str) else a * b


def tabular(t: dict) -> list[str]:
    """A built table as a booktabs tabular's lines; a None row is a \\midrule (a trailing one is dropped)."""
    L = [r"\begin{tabular}{l" + "c" * (len(t["head"]) - 1) + "}", r"\toprule",
         " & ".join(c.tex(x) for x in t["head"]) + r" \\", r"\midrule"]
    rows = t["rows"][:-1] if t["rows"] and t["rows"][-1] is None else t["rows"]
    L += [r"\midrule" if r is None else " & ".join(c.tex(x) for x in r) + r" \\" for r in rows]
    return L + [r"\bottomrule", r"\end{tabular}"]


# The preamble of a standalone document (shared by every paper output's LaTeX); the last line begins the body.
PREAMBLE = [r"\documentclass[11pt]{article}", r"\usepackage[T1]{fontenc}", r"\usepackage[utf8]{inputenc}",
            r"\usepackage{booktabs}", r"\usepackage{longtable}", r"\usepackage[margin=2.5cm]{geometry}",
            r"\begin{document}"]


def to_tex(t: dict, standalone: bool = False) -> str:
    """A built table as a LaTeX table float with its notes. Its first line is a comment naming the source,
    which the recomputed tables (sumstats, quantiles, spatial, checks) replace with their own."""
    body = [r"\begin{table}[htbp]", r"\centering", rf"\caption{{{c.tex(t['title'])}}}", *tabular(t),
            r"\par\medskip", r"\begin{minipage}{\linewidth}\footnotesize",
            *[("Notes: " if i == 0 else "") + c.tex(n) + r"\par" for i, n in enumerate(t["notes"])],
            r"\end{minipage}", r"\end{table}"]
    head = ["% Anora regression table from analyses/log.jsonl: " + t["title"]]
    if t.get("labelled"):
        head.append("% Row labels, order and rows left out from paper/labels.toml.")
    if standalone:
        return "\n".join([*head, *PREAMBLE, *body, r"\end{document}"]) + "\n"
    return "\n".join([*head, r"% Needs \usepackage{booktabs} in the preamble.", *body]) + "\n"


def to_docx(t: dict) -> bytes:
    """A built table as a Word document (anora.paper.docx), the head as its one header row."""
    return docx([("title", t["title"]), ("table", [t["head"], *t["rows"]], 1),
                 *[("note", ("Notes: " if i == 0 else "") + n) for i, n in enumerate(t["notes"])]])


def to_csv(t: dict) -> str:
    """A built table as CSV: the title, the head, the rows as printed, a blank line, then one note a line."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([t["title"]])
    w.writerow(t["head"])
    w.writerows(r for r in t["rows"] if r is not None)
    w.writerow([])
    w.writerows([("Notes: " if i == 0 else "") + n] for i, n in enumerate(t["notes"]))
    return buf.getvalue()


def to(t: dict, fmt: str, standalone: bool = False):
    """t rendered as fmt: text (md, tex, csv) or bytes (docx)."""
    return {"md": to_md, "csv": to_csv, "docx": to_docx}[fmt](t) if fmt != "tex" else to_tex(t, standalone)


def render(pp: c.Paper, ids, fmt: str, ci: bool = False, stars: bool = False, standalone: bool = False,
           eform: bool = False):
    """The table as text (md, tex, csv) or bytes (docx)."""
    return to(build(pp, ids, ci, stars, eform), fmt, standalone)
