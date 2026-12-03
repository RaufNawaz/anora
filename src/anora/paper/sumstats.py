"""A summary-statistics table ("Table 1") of one test's sample: the outcome, the explanatory variables and the
controls as the test entered them (after their transforms), over exactly the units in its fit, so its N is the
regression's. N, mean, standard deviation (n - 1), minimum, median and maximum; Markdown, LaTeX or Word through
anora.paper.tables' writers. With corr, instead the Pearson correlations among those variables over the same
units ("Table 2", Stata's pwcorr), the lower triangle.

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


def build(pp: c.Paper, ids, corr: bool = False) -> dict:
    """{title, head, rows, notes} for the one test named in ids (PaperError otherwise); corr: its correlations."""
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
    # (role, spec variable, values); d["X"][0] is the intercept column, so variables start at 1.
    cols = [("Outcome", s["y"], d["y"])] + [
        (role, v, d["X"][1 + j]) for j, (role, v) in enumerate([("Explanatory", v) for v in s["x"]]
                                                               + [("Control", v) for v in s["c"]])]
    units = c.unit_name(pp, e["unit"], True)
    if corr:
        return _corr(pp, e, d["n"], units, cols)
    rows: list = []
    for role, v, vals in cols:
        a = np.asarray(vals, dtype=np.float64)
        sd = float(a.std(ddof=1)) if len(a) > 1 else None
        rows.append([c.name(pp, v["key"], v["tf"]), role, str(len(a)), c.num(float(a.mean())), c.num(sd),
                     c.num(float(a.min())), c.num(float(np.median(a))), c.num(float(a.max()))])
    notes = [(f"The {d['n']} {units} in the sample of test {e['id']} (analysis log), each variable as the test "
              "entered it, after its transform. Standard deviation with n - 1."),
             "Computed from the project's data, which match the test's recorded data id."]
    return {"title": f"Summary statistics, test {e['id']}",
            "head": ["", "Role", "N", "Mean", "SD", "Min", "Median", "Max"], "rows": rows, "notes": notes}


def _corr(pp: c.Paper, e: dict, n: int, units: str, cols) -> dict:
    """The correlation table of `build` (corr=True): lower triangle, "—" for a constant variable."""
    A = np.column_stack([np.asarray(vals, dtype=np.float64) for _, _, vals in cols])
    sd = A.std(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        R = np.corrcoef(A, rowvar=False) if n > 2 else np.full((len(cols), len(cols)), np.nan)
    m = len(cols)

    def cell(i, j):
        """Row i, column j: blank above the diagonal, 1 on it, r below it."""
        if j > i:
            return ""
        if j == i:
            return "1"
        return "—" if sd[i] == 0 or sd[j] == 0 or not np.isfinite(R[i, j]) else c.num(float(R[i, j]))
    rows = [[f"({i + 1}) {c.name(pp, v['key'], v['tf'])}", *[cell(i, j) for j in range(m)]]
            for i, (_, v, _) in enumerate(cols)]
    notes = [(f"Pearson correlations among the outcome (1), the explanatory variables and the controls of test "
              f"{e['id']} (analysis log), each as the test entered it, over the {n} {units} in its sample. No "
              "p-values: neighbouring units are not independent."),
             "Computed from the project's data, which match the test's recorded data id."]
    if any("—" in x for r in rows for x in r):
        notes.append("—: a variable with no variation in the sample.")
    return {"title": f"Correlations, test {e['id']}", "head": ["", *[f"({j + 1})" for j in range(m)]], "rows": rows,
            "notes": notes}


def render(pp: c.Paper, ids, fmt: str, standalone: bool = False, corr: bool = False):
    """The table in `fmt`, through tables' writers; the LaTeX comment line says it is from the data."""
    t = build(pp, ids, corr)
    if fmt == "tex":
        _, rest = tables.to_tex(t, standalone).split("\n", 1)      # its first line says "from the log"
        what = "correlations" if corr else "summary statistics"
        return f"% Anora {what} from the project's data: {t['title']}\n{rest}"
    return tables.to(t, fmt)
