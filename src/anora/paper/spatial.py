"""A spatial-models table of one OLS test: its OLS coefficients beside the spatial lag model (S2SLS), the spatial
error model (GM) and SLX and the Spatial Durbin model (anora.analysis.more.lag_of; PySAL spreg's GM_Lag and
GM_Error or GM_Error_Het, OLS with W x, and GM_Lag with slx_lags=1), one
column each, standard errors beneath, rho, lambda and the W x terms in rows of their own. Recomputed from the data,
like the quantile table, so refused when the data changed since the test ran.
"""
from __future__ import annotations

from anora.analysis import jobs as jb
from anora.paper import common as c
from anora.paper import tables


def _se(v) -> str:
    """A standard error in parentheses, "" when the model gives none."""
    return f"({c.num(v)})" if v is not None else ""


def build(pp: c.Paper, ids) -> dict:
    """{title, head, rows, notes} for the one OLS test named in ids (PaperError otherwise)."""
    from anora.analysis import more
    if not ids or len(ids) != 1:
        raise c.PaperError("name one test: the table is of that test")
    (e,) = c.chosen(pp, ids)
    if e["spec"]["model"] != "ols":
        raise c.PaperError(f"test #{e['id']} is Poisson: the spatial models table is of an OLS test")
    if jb.current_data_id(pp.root, pp.ctx, e["spec"]) != e.get("dataId"):
        raise c.PaperError(f"the data changed since test #{e['id']} was run; run it again first")
    try:
        d = more.lag_of(pp.ctx, e)
    except ValueError as err:
        raise c.PaperError(f"test #{e['id']}: {err}") from None
    # Which refits succeeded: a failed one holds {"error": ...} instead of its numbers.
    err = "lam" in d["spatial_error"]
    slx = "df" in d["slx"]
    sdm = d["sdm"].get("terms")
    rows: list = []
    for i, t in enumerate(d["terms"]):
        rows.append([c.name(pp, t["key"], t["tf"]), c.num(t["b_ols"]), c.num(t["b"]),
                     c.num(t["b_err"]) if err else "", c.num(t["b_slx"]) if slx else "",
                     c.num(sdm[i]["b"]) if sdm else ""])
        rows.append(["", _se(t["se_ols"]), _se(t["se"]), _se(t["se_err"]) if err else "",
                     _se(t["se_slx"]) if slx else "", _se(sdm[i]["se"]) if sdm else ""])
    rows.append(["ρ (W y)", "", c.num(d["rho"]), "", "", c.num(d["sdm"]["rho"]) if sdm else ""])
    rows.append(["", "", _se(d["se_rho"]), "", "", _se(d["sdm"]["se_rho"]) if sdm else ""])
    rows.append(["λ (W u)", "", "", c.num(d["spatial_error"]["lam"]) if err else "", "", ""])
    if err and d["spatial_error"].get("se_lam") is not None:
        rows.append(["", "", "", _se(d["spatial_error"]["se_lam"]), "", ""])
    if slx or sdm:
        for i, t in enumerate(d["terms"]):
            rows.append([f"W · {c.name(pp, t['key'], t['tf'])}", "", "", "", c.num(t["theta"]) if slx else "",
                         c.num(sdm[i]["theta"]) if sdm else ""])
            rows.append(["", "", "", "", _se(t["se_theta"]) if slx else "", _se(sdm[i]["se_theta"]) if sdm else ""])
    units = c.unit_name(pp, e["unit"], True)
    fe = " and fixed effects" if d["fe"] else ""
    lag_se = "White's (heteroskedasticity-robust)" if d["robust"] else "homoskedastic"
    notes = [(f"Test {e['id']} (analysis log) on its {d['n']} {units}, with the same outcome and variables{fe}; W its "
              f"own neighbours, row-standardised ({d['w']})"
              + (f", {d['isolates']} with none" if d["isolates"] else "") + "."),
             ("OLS and SLX standard errors are the test's own; the spatial lag model's (S2SLS, as PySAL spreg's "
              f"GM_Lag) are {lag_se}" + (", not clustered" if d["clustered"] else "")
              + ("; the spatial error model's heteroskedasticity-robust (GM, as GM_Error_Het)." if d["robust"]
                 else "; the spatial error model's (GM, as GM_Error) homoskedastic, and its λ has none.")),
             ("In the lag model a coefficient holds the neighbours' outcomes fixed; b / (1 − ρ) counts the feedback. "
              "The Spatial Durbin model is the lag model with the W · terms added (as GM_Lag with slx_lags=1), its "
              "standard errors as the lag model's."),
             "Computed from the project's data, which match the test's recorded data id."]
    off = [name for name, r in (("spatial lag", d["rho"]), ("Spatial Durbin", d["sdm"].get("rho"))) if r is not None and abs(r) >= 1]
    if off:
        notes.insert(2, f"ρ lies outside (−1, 1) in the {' and '.join(off)} model, which then has no stable solution: "
                        "read it as not fitted.")
    if d.get("lag_error"):
        notes.insert(2, f"The spatial lag model could not be fitted: {d['lag_error']}.")
    if not err:
        notes.insert(2, f"The spatial error model could not be fitted: {d['spatial_error']['error']}.")
    if not slx:
        notes.insert(2, f"SLX could not be fitted: {d['slx']['error']}.")
    if not sdm:
        notes.insert(2, f"The Spatial Durbin model could not be fitted: {d['sdm']['error']}.")
    return {"title": f"Spatial models, test {e['id']}", "head": ["", "OLS", "Spatial lag", "Spatial error", "SLX", "Spatial Durbin"],
            "rows": rows, "notes": notes}


def render(pp: c.Paper, ids, fmt: str, standalone: bool = False):
    """The table in `fmt`, through tables' writers; the LaTeX comment line says it is from the data."""
    t = build(pp, ids)
    if fmt == "tex":
        _, rest = tables.to_tex(t, standalone).split("\n", 1)      # its first line says "from the log"
        return f"% Anora spatial models from the project's data: {t['title']}\n{rest}"
    return tables.to(t, fmt)
