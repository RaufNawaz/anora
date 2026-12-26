r"""numbers.tex: one \newcommand per reported number of the chosen tests, so every number in a paper's
text traces to a log id; numbers.csv is its twin with each value in full.

A macro's name is "anora", the test id, the term and the quantity, in letters only as LaTeX requires:
a digit becomes its English word, a dash "Dash", any other character starts a new capitalised word
(\anoraRaufDashThreeNShrinesLogOnepCoef: test rauf-3, log1p(n_shrines), its coefficient). A name that
would repeat one already made gets "Again" and a count word, in order, so names stay unique.

    per term    Coef, Se, CiLow, CiHigh, P (the test's own standard errors)
    per explanatory variable, also   PHead (the headline p), PBh (Benjamini-Hochberg-adjusted)
    per test    N, and RTwo or PseudoRTwo

Each test's macros follow a comment giving its log id and its log line's SHA-256. numbers.tex opens with three
macros of the log itself (PLAN_1_0 0.4), which numbers.csv does not repeat: \anoraLogHash (the log's last line's
SHA-256), \anoraLogLines (its lines, the header included) and \anoraVersion (the Anora that wrote the file).
"""
from __future__ import annotations

import csv
import io
import json

from anora.paper import common as c
from anora.stats.run import head_p

DIGITS = ("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine")
CSV_COLUMNS = ["macro", "test", "term", "quantity", "value", "text", "log_hash"]


def letters(s) -> str:
    """`s` spelled in letters only, for a macro name (the module docstring's rules): "rauf-3" -> "RaufDashThree"."""
    out, up = [], True
    for ch in str(s):
        if "a" <= ch.lower() <= "z":
            out.append(ch.upper() if up else ch)
            up = False
        elif "0" <= ch <= "9":
            out.append(DIGITS[int(ch)])
            up = True
        else:
            out.append("Dash" if ch == "-" else "")
            up = True
    return "".join(out)


def rows(pp: c.Paper, ids=None) -> list[dict]:
    """One dict per number: macro, test, term, quantity, value (as logged), text (as the tables print it),
    log_hash."""
    out: list[dict] = []
    seen: dict[str, int] = {}

    def add(e, term: str, tag: str, q: str, value, text: str):
        """Append one number, its macro name made unique with "Again" + a count word when needed."""
        base = "anora" + letters(e["id"]) + tag + q
        n = seen.get(base, 0)
        seen[base] = n + 1
        out.append({"macro": base if n == 0 else base + "Again" + letters(n + 1), "test": e["id"], "term": term,
                    "quantity": q, "value": value, "text": text,
                    "log_hash": pp.hashes.get(json.dumps(e["id"])) or ""})

    for e in c.chosen(pp, ids):
        add(e, "", "", "N", e["n"], str(e["n"]))
        fit = "pseudo" if e["spec"]["model"] == "poisson" else "r2"
        add(e, "", "", "PseudoRTwo" if fit == "pseudo" else "RTwo", e.get(fit), c.num(e.get(fit)))
        for t in e["terms"]:
            term = "constant" if t["key"] is None else t["key"] if t["tf"] == "none" else f"{t['tf']}({t['key']})"
            tag = "Constant" if t["key"] is None else letters(t["key"]) + ("" if t["tf"] == "none" else letters(t["tf"]))
            o = c.own(e, t)
            for q, v, f in (("Coef", t["b"], c.num), ("Se", o["se"], c.num), ("CiLow", o["lo"], c.num),
                            ("CiHigh", o["hi"], c.num), ("P", o["p"], c.pnum)):
                add(e, term, tag, q, v, f(v))
            if t["role"] == "x":
                add(e, term, tag, "PHead", head_p(t), c.pnum(head_p(t)))
                add(e, term, tag, "PBh", c.bh_p(pp, e, t), c.pnum(c.bh_p(pp, e, t)))
    return out


def log_macros(pp: c.Paper) -> list[str]:
    """\\anoraLogHash, \\anoraLogLines and \\anoraVersion with a comment saying what they hold."""
    from anora import __version__
    return ["", "% the analysis log: its last line's SHA-256 and its lines (the header included); the Anora that wrote this",
            rf"\newcommand{{\anoraLogHash}}{{{pp.last or c.NR}}}", rf"\newcommand{{\anoraLogLines}}{{{pp.lines}}}",
            rf"\newcommand{{\anoraVersion}}{{{c.tex(__version__)}}}"]


def to_tex(R: list[dict], log: list[str] | None = None) -> str:
    """numbers.tex: the log's macros (log_macros), then a \\newcommand per row holding the printed text, a comment
    line before each test."""
    L = ["% Anora numbers.tex: every reported number of the chosen tests, from analyses/log.jsonl, as the tables",
         "% print them (numbers.csv holds each in full). Use the macros in running text, not inside $...$.",
         *(log or [])]
    last = object()   # a sentinel no test id equals, so the first row starts a block
    for r in R:
        if r["test"] != last:
            last = r["test"]
            L += ["", f"% test {r['test']}: log line SHA-256 {r['log_hash'] or c.NR}"]
        L.append(rf"\newcommand{{\{r['macro']}}}{{{c.tex(r['text'])}}}")
    return "\n".join(L) + "\n"


def to_csv(R: list[dict]) -> str:
    """numbers.csv: every row with its unrounded value (None written as "")."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    w.writerows([["" if r[k] is None else r[k] for k in CSV_COLUMNS] for r in R])
    return buf.getvalue()


def render(pp: c.Paper, fmt: str = "tex", ids=None) -> str:
    """numbers.tex ("tex") or numbers.csv (anything else) for tests `ids` (default: every test shown that ran)."""
    R = rows(pp, ids)
    return to_tex(R, log_macros(pp)) if fmt == "tex" else to_csv(R)
