"""A table of the specification checks of one or more OLS tests, one column each (an appendix table): N, the
largest VIF, Belsley's condition number, and the p of Breusch-Pagan, White, RESET and Jarque-Bera, as
anora.analysis.more.diagnostics_of computes them (Stata's estat vif, collin, hettest, imtest, ovtest; R's car and
lmtest), a dash below 10 residual df of the test's fit (more.withhold_p, decision 2). Like the summary statistics
these are recomputed from the data, not read from the log, so the table is refused when the data changed since a
test ran.
"""
from __future__ import annotations

from anora.analysis import jobs as jb
from anora.paper import common as c
from anora.paper import tables

MAX_TESTS = 10


def build(pp: c.Paper, ids) -> dict:
    """{title, head, rows, notes} for the OLS tests named in ids (PaperError otherwise)."""
    from anora.analysis import more
    if not ids:
        raise c.PaperError("name the tests: the table is of those tests")
    if len(ids) > MAX_TESTS:
        raise c.PaperError(f"{len(ids)} tests: the table holds at most {MAX_TESTS}")
    es = c.chosen(pp, ids)
    for e in es:
        if e["spec"]["model"] != "ols":
            raise c.PaperError(f"test #{e['id']} is Poisson: the checks are of OLS tests")
        if jb.current_data_id(pp.root, pp.ctx, e["spec"]) != e.get("dataId"):
            raise c.PaperError(f"the data changed since test #{e['id']} was run; run it again first")
    ds = []
    for e in es:
        try:
            # Decision 2: below 10 residual df of the fit, a dash for each p, as the page withholds them.
            ds.append(more.withhold_p(pp.ctx, more.diagnostics_of(pp.ctx, e), "diagnostics_of", e))
        except ValueError as err:
            raise c.PaperError(f"test #{e['id']}: {err}") from None

    def p(t):
        """A check's p as the table prints it; "" when the check was not computed."""
        return "" if t is None else c.pnum(t["p"])

    def vif(d):
        """The largest VIF; "collinear" when any is undefined (a variable is a combination of the others)."""
        v = [t["vif"] for t in d["terms"]]
        return "collinear" if any(x is None for x in v) else c.num(max(v)) if v else ""

    rows = [["Test", *[str(e["id"]) for e in es]],
            ["N", *[str(d["n"]) for d in ds]],
            ["Largest VIF", *[vif(d) for d in ds]],
            ["Condition number", *["collinear" if d["cond"] is None else c.num(d["cond"]) for d in ds]],
            ["Breusch-Pagan p", *[p(d["bp"]) for d in ds]],
            ["White p", *[p(d["white"]) for d in ds]],
            ["RESET p", *[p(d["reset"]) for d in ds]],
            ["Jarque-Bera p", *[p(d["jb"]) for d in ds]]]
    fe = any(d["fe"] for d in ds)
    notes = [("Specification checks of each test (analysis log) on its own sample: the largest variance inflation "
              "factor of its variables, Belsley's condition number (unit-length columns, the intercept in; above "
              "about 30 flags near-collinearity), Breusch-Pagan (Koenker) and White tests of constant variance, "
              "Ramsey's RESET (the fitted values' squares, cubes and fourth powers added) and Jarque-Bera's test of normal residuals."
              + (" Fixed effects are in each fit and RESET, not in Breusch-Pagan or White." if fe else "")),
             "A small p says an assumption of plain OLS looks strained in that sample, not what to change.",
             "Computed from the project's data, which match each test's recorded data id."]
    notes[2:2] = [f"\u2014: p withheld for test {e['id']}: {d['p_rule']['why']}." for e, d in zip(es, ds, strict=True)
                  if d.get("p_rule", {}).get("withheld")]
    return {"title": "Specification checks", "head": ["", *[f"({i + 1})" for i in range(len(es))]],
            "rows": rows, "notes": notes}


def render(pp: c.Paper, ids, fmt: str, standalone: bool = False):
    """The table in `fmt`, through tables' writers; the LaTeX comment line says it is from the data."""
    t = build(pp, ids)
    if fmt == "tex":
        _, rest = tables.to_tex(t, standalone).split("\n", 1)      # its first line says "from the log"
        return f"% Anora specification checks from the project's data: {t['title']}\n{rest}"
    return tables.to(t, fmt)
