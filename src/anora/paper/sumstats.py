"""A summary-statistics table ("Table 1") of one test's sample: the outcome, the explanatory variables and the
controls as the test entered them (after their transforms), over exactly the units in its fit, so its N is the
regression's. N, mean, standard deviation (n - 1), minimum, median and maximum; Markdown, LaTeX or Word through
anora.paper.tables' writers.

Unlike the other paper outputs these numbers are not in the log: they are recomputed from the data, so the
table is refused when the data changed since the test ran (its dataId no longer matches).
"""
from __future__ import annotations

import numpy as np

from anora.analysis import jobs as jb
from anora.paper import common as c
from anora.paper import tables
from anora.stats.design import cj_data
from anora.stats.run import valid_spec

FORMATS = tables.FORMATS


def build(pp: c.Paper, ids) -> dict:
    """{title, head, rows, notes} for the one test named in ids (PaperError otherwise)."""
    if not ids or len(ids) != 1:
        raise c.PaperError("name one test: the table describes that test's sample")
    (e,) = c.chosen(pp, ids)
    s = e["spec"]
    if jb.current_data_id(pp.root, pp.ctx, s) != e.get("dataId"):
        raise c.PaperError(f"the data changed since test #{e['id']} was run; run it again first")
    valid_spec(pp.ctx, s)                   # registers a composite's parts
    d = cj_data(pp.ctx, s, s["unit"])
    if "error" in d:
        raise c.PaperError(f"test #{e['id']} cannot be refitted: {d['error']}")
    cols = [("Outcome", s["y"], d["y"])] + [
        (role, v, d["X"][1 + j]) for j, (role, v) in enumerate([("Explanatory", v) for v in s["x"]]
                                                               + [("Control", v) for v in s["c"]])]
    rows: list = []
    for role, v, vals in cols:
        a = np.asarray(vals, dtype=np.float64)
        sd = float(a.std(ddof=1)) if len(a) > 1 else None
        rows.append([c.name(pp, v["key"], v["tf"]), role, str(len(a)), c.num(float(a.mean())), c.num(sd),
                     c.num(float(a.min())), c.num(float(np.median(a))), c.num(float(a.max()))])
    units = c.unit_name(pp, e["unit"], True)
    notes = [(f"The {d['n']} {units} in the sample of test {e['id']} (analysis log), each variable as the test "
              "entered it, after its transform. Standard deviation with n - 1."),
             "Computed from the project's data, which match the test's recorded data id."]
    return {"title": f"Summary statistics, test {e['id']}",
            "head": ["", "Role", "N", "Mean", "SD", "Min", "Median", "Max"], "rows": rows, "notes": notes}


def render(pp: c.Paper, ids, fmt: str, standalone: bool = False):
    t = build(pp, ids)
    if fmt == "tex":
        _, rest = tables.to_tex(t, standalone).split("\n", 1)      # its first line says "from the log"
        return f"% Anora summary statistics from the project's data: {t['title']}\n{rest}"
    return tables.to_md(t) if fmt == "md" else tables.to_docx(t)
