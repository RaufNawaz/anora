"""The deviations report of a pre-registration (anora.analysis.prereg): the plan as sealed and each amendment,
what Anora can see and cannot prove, the tests before the seal, each planned test beside what was run, and
every hypothesis in the log with its Benjamini-Hochberg-adjusted p within the planned family and across the
whole log, both always (never the planned family alone). Markdown or LaTeX. Every number is a logged one.
"""
from __future__ import annotations

from anora.analysis import prereg as pr
from anora.analysis.log import read_log
from anora.analysis.verify_log import NOT_ANCHORED
from anora.paper import common as c
from anora.stats.run import head_p, hyp_key

TITLE = "Pre-registration: planned and run"
PLANNED_HEAD = ["Planned test", "Statement", "Planned specification", "Run as planned", "Deviating runs"]
HYP_HEAD = ["Test", "Plan", "Explanatory variable", "Expected sign", "Observed sign", "Headline p",
            "BH p, planned family", "BH p, all tests"]


def _val(v) -> str:
    """A plan or spec field's value in words: a variable by name, a list in brackets with signs, None as "none"."""
    if isinstance(v, dict):
        return pr._var(v) if "key" in v else ", ".join(f"{k} {_val(x)}" for k, x in sorted(v.items()))
    if isinstance(v, list):
        return "[" + ", ".join(_val(x) + (f" {x['sign']}" if isinstance(x, dict) and x.get("sign") else "")
                               for x in v) + "]"
    return "none" if v is None else str(v)


def differs_text(d: list[dict]) -> str:
    """How a deviating run differs from its planned test: "field: planned X, run Y; ..."."""
    return "; ".join(f"{x['field']}: planned {_val(x['planned'])}, run {_val(x['run'])}" for x in d)


def build(project_dir) -> dict:
    """The report's blocks: ("h", text), ("p", text), ("table", head, rows)."""
    plan, st = pr.read_plan(project_dir), pr.state(project_dir)
    if plan is None:
        raise pr.NoPlan(f"no plan: {pr.PLAN.as_posix()} does not exist (`anora plan new`)")
    ev = pr.seal_events(project_dir)
    log, labs = read_log(project_dir), pr.labels(project_dir)
    fam = pr.families(project_dir, log, labs)
    B: list[tuple] = [("p", f"{plan['title'] or 'Untitled plan'}. Authors: {plan['authors'] or c.NR}.")]
    if not ev:
        B.append(("p", f"The plan is a draft: it is not sealed. Its SHA-256 now is {st['sha256']}."))
    else:
        s0 = ev[0]
        B.append(("p", (f"The plan was sealed on {s0['ts']} by {s0['by']} (plan SHA-256 {s0['plan_sha256']}, "
                       f"{c.count(s0['n_planned'], 'planned test')}); the seal is the analysis log's line with hash "
                       f"{s0['hash']}. Outcome blinding before the seal was {'on' if s0['blinding']['on'] else 'off'}.")))
        for a in ev[1:]:
            ch = a["changes"]
            what = ([f"{x['field']} changed" for x in ch["fields"]] + [f"added {i}" for i in ch["added"]]
                    + [f"removed {i}" for i in ch["removed"]]
                    + [f"{x['id']}: " + ", ".join(f"{f['field']} was {_val(f['was'])}, now {_val(f['now'])}"
                                                  for f in x["fields"]) for x in ch["changed"]])
            B.append(("p", (f"Amended on {a['ts']} by {a['by']}, after {c.count(a['tests_since_last_seal']['count'], 'test')} "
                           f"had been run since the previous version (SHA-256 {a['previous_sha256']}, now "
                           f"{a['plan_sha256']}). Reason: {a['reason']} Changes: {'; '.join(what)}.")))
        if st["modified"]:
            B.append(("p", (f"{pr.PLAN.as_posix()} on disk no longer matches the sealed plan (SHA-256 now {st['sha256']}): "
                           "it was edited without `anora plan amend`. This report uses the plan as sealed in the log.")))
        tb = s0["tests_before_seal"]
        B.append(("p", f"Before the seal the log held {c.count(tb['count'], 'test')}"
                       + (f" ({', '.join(map(str, tb['ids']))})" if tb["ids"] else "")
                       + f"; {tb['with_planned_outcome']} used a planned outcome and {tb['identical_to_planned']} "
                         "were identical to a planned test. Datasets loaded at the seal: "
                       + (", ".join(f"{d['key']} (recipe {d['recipe_sha256'][:12]})" for d in s0["datasets_loaded"])
                          or "none") + "."))
    B += [("p", pr.SEES), ("p", pr.CANNOT), ("h", "What the researchers knew about the data"),
          ("p", plan["known"] or c.NR)]

    sealed = ev[-1]["plan"] if ev else plan   # the latest sealed version (after amendments), not the file on disk
    rows = []
    for t in sealed["tests"]:
        ran = [str(e["id"]) for e in log if (lab := pr.label_of(labs, e))["status"] == "planned"
               and lab["plan_id"] == t["id"]]
        dev = [f"{e['id']} ({differs_text(lab['differs'])})" for e in log
               if (lab := pr.label_of(labs, e))["status"] == "deviation" and lab["plan_id"] == t["id"]]
        rows.append([t["id"], t["statement"], pr.spec_text(t), ", ".join(ran) or "not run", "; ".join(dev) or "none"])
    B += [("h", "Planned and run"), ("table", PLANNED_HEAD, rows)]

    n = {s: sum(1 for e in log if pr.label_of(labs, e)["status"] == s) for s in pr.STATUSES}
    fp, fa = fam["planned"], fam["all"]
    B += [("h", "Every hypothesis, adjusted within the planned family and across all tests"),
          ("p", (f"Of the {c.count(len(log), 'test')} in the log, {n['planned']} ran as planned, {n['deviation']} "
                f"deviate from a planned test, {n['exploratory']} are exploratory and {n['pre-seal']} were run before "
                f"the seal. Benjamini-Hochberg within the planned family covers {c.count(fp['m'], 'hypothesis', 'hypotheses')}; "
                f"across all tests it covers {fa['m']} ({fa['hidden']} hidden test(s) counted). Each hypothesis is counted "
                "once, at its first run's headline p. Both are reported: the planned family alone would leave out "
                "everything else that was tried."))]
    hyp = []
    for e in log:
        lab = pr.label_of(labs, e)
        tag = lab["status"] + (f" ({lab['plan_id']})" if lab["plan_id"] else "")
        if e.get("error"):
            hyp.append([str(e["id"]), tag, f"did not run: {e['error']}", "", "", "", "", ""])
            continue
        for t in c.x_terms(e):
            k = hyp_key(e, t)
            hyp.append([str(e["id"]), tag, pr._var(t), c.SIGN.get(t.get("sign"), c.NR), c.observed(t["b"]),
                        c.pnum(head_p(t)), c.pnum(fp["adjusted"].get(k)) if lab["status"] == "planned" else "—",
                        c.pnum(fa["adjusted"].get(k))])
    B += [("table", HYP_HEAD, hyp), ("p", c.READ_WITH), ("p", NOT_ANCHORED)]
    return {"title": TITLE, "blocks": B, "families": fam, "counts": n}


def to_md(r: dict) -> str:
    """A built report's blocks as Markdown (also the writer of rounds_report)."""
    L = [f"# {r['title']}", ""]
    for b in r["blocks"]:
        if b[0] == "h":
            L += [f"## {b[1]}", ""]
        elif b[0] == "p":
            L += [c.md(b[1]), ""]
        else:
            L += ["| " + " | ".join(b[1]) + " |", "|" + "---|" * len(b[1]),
                  *["| " + " | ".join(c.md(x) for x in row) + " |" for row in b[2]], ""]
    return "\n".join(L)


def to_tex(r: dict) -> str:
    """A built report's blocks as LaTeX to \\input, tables as longtables (also the writer of rounds_report)."""
    L = [f"% Anora: {r['title']}, from analyses/plan.toml and analyses/log.jsonl.",
         r"% Needs \usepackage{booktabs}, \usepackage{longtable} and \usepackage{array} in the preamble.",
         rf"\section*{{{c.tex(r['title'])}}}"]
    for b in r["blocks"]:
        if b[0] == "h":
            L.append(rf"\subsection*{{{c.tex(b[1])}}}")
        elif b[0] == "p":
            L += [c.tex(b[1]), ""]
        else:
            w = f"{0.95 / len(b[1]):.3f}"   # equal columns sharing 95% of the line, leaving room for padding
            spec = "".join(rf">{{\raggedright\arraybackslash}}p{{{w}\linewidth}}" for _ in b[1])
            L += [r"\begingroup\scriptsize\setlength{\tabcolsep}{3pt}", rf"\begin{{longtable}}{{{spec}}}", r"\toprule",
                  " & ".join(c.tex(h) for h in b[1]) + r" \\", r"\midrule", r"\endhead",
                  *[" & ".join(c.tex(x) for x in row) + r" \\" for row in b[2]], r"\bottomrule", r"\end{longtable}",
                  r"\endgroup", ""]
    return "\n".join(L) + "\n"


def render(project_dir, fmt: str = "md") -> str:
    """The report as "tex", else Markdown; NoPlan when the project has no plan."""
    r = build(project_dir)
    return to_tex(r) if fmt == "tex" else to_md(r)
