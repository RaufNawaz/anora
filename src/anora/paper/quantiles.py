"""A quantile-regression table of one OLS test: its coefficients at the 10th, 25th, 50th, 75th and 90th percentiles
of the outcome (anora.analysis.more.quantile_of; Stata's sqreg columns, R's rq with se = "ker"), one column per
quantile, standard errors beneath. Like the summary statistics these are recomputed from the data, not read from
the log, so the table is refused when the data changed since the test ran.
"""
from __future__ import annotations

from anora.analysis import jobs as jb
from anora.paper import common as c
from anora.paper import tables

QS = (0.1, 0.25, 0.5, 0.75, 0.9)


def build(pp: c.Paper, ids) -> dict:
    """{title, head, rows, notes} for the one OLS test named in ids (PaperError otherwise)."""
    from anora.analysis import more
    if not ids or len(ids) != 1:
        raise c.PaperError("name one test: the table is of that test")
    (e,) = c.chosen(pp, ids)
    if e["spec"]["model"] != "ols":
        raise c.PaperError(f"test #{e['id']} is Poisson: the quantile table is of an OLS test")
    if jb.current_data_id(pp.root, pp.ctx, e["spec"]) != e.get("dataId"):
        raise c.PaperError(f"the data changed since test #{e['id']} was run; run it again first")
    try:
        fits = [more.quantile_of(pp.ctx, e, q) for q in QS]
    except ValueError as err:
        raise c.PaperError(f"test #{e['id']}: {err}") from None
    rows: list = []
    for j, t in enumerate(fits[0]["terms"]):
        rows.append([c.name(pp, t["key"], t["tf"]), c.num(t["ols"]), *[c.num(f["terms"][j]["b"]) for f in fits]])
        # The SE row, under each quantile's coefficient; the OLS column's SE is in the main regression table.
        rows.append(["", "", *[f"({c.num(f['terms'][j]['se'])})" for f in fits]])
    f0 = fits[0]
    units = c.unit_name(pp, e["unit"], True)
    fe = " and fixed effects" if f0["fe"] else ""
    cl = ", not clustered as the test's are" if f0["clustered"] else ""
    notes = [(f"Quantile regressions of test {e['id']} (analysis log) on its {f0['n']} {units}, with the same outcome "
              f"and variables{fe}; the first column is its OLS coefficient. Standard errors in parentheses, robust to "
              f"heteroskedasticity (Powell's kernel sandwich, R's summary.rq se = \"ker\"){cl}."),
             "Each column describes how that quantile of the outcome moves with the variables in this sample.",
             "Computed from the project's data, which match the test's recorded data id."]
    return {"title": f"Quantile regressions, test {e['id']}",
            "head": ["", "OLS", *[f"q = {q:g}" for q in QS]], "rows": rows, "notes": notes}


def render(pp: c.Paper, ids, fmt: str, standalone: bool = False):
    """The table in `fmt`, through tables' writers; the LaTeX comment line says it is from the data."""
    t = build(pp, ids)
    if fmt == "tex":
        _, rest = tables.to_tex(t, standalone).split("\n", 1)      # its first line says "from the log"
        return f"% Anora quantile regressions from the project's data: {t['title']}\n{rest}"
    return tables.to(t, fmt)
