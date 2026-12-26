"""Dataset health (PLAN_1_0 0.3): for each dataset of a project, in one line of the Data section, what Anora already
records about it, counted and never judged:

    keys        a table's (or a bridged table's) source keys: rows, exact (by code or name), confirmed by a person,
                left out (rejected) and still to decide; None for the kinds with no matching step
    checks      the import's checks by result (pass, warn, fail); None before the first import
    modelled    the columns the codebook marks modelled = true, with the method that says how they were made;
                measured: those marked modelled = false; not_stated: those that say neither
    tests       how many logged tests read it (anora.ingest.remove.usage, a hidden test counted)
    stale       the ids of those whose data changed since they ran (anora.graph.stale_tests: the recipes they read,
                codebook included, differ from their data id); None when that cannot be worked out, with the
                reason once for the project in stale_error

Ids and counts only, never a value, so it answers while the plan blinds an outcome.
"""
from __future__ import annotations

from anora import project as proj
from anora.frame.checks import FAIL, PASS, WARN
from anora.ingest import recipe as rc


def _keys(d: dict) -> dict | None:
    """A matched dataset's keys by verdict (None for the kinds that place values without matching keys)."""
    if d["kind"] not in ("table", "bridged"):
        return None
    n = d["matches"]
    return {"rows": sum(n.values()), "exact": n.get("exact_code", 0) + n.get("exact_name", 0),
            "confirmed": n.get("confirmed", 0), "left_out": n.get("rejected", 0), "to_decide": d["unresolved"]}


def _checks(rows: list[dict] | None) -> dict | None:
    """The checks counted by result."""
    if rows is None:
        return None
    return {"pass": sum(r["result"] == PASS for r in rows), "warn": sum(r["result"] == WARN for r in rows),
            "fail": sum(r["result"] == FAIL for r in rows)}


def health(project: proj.Project) -> dict:
    """{datasets: [{key, kind, layer, retired, keys, checks, modelled: [{column, method}], measured, not_stated,
    tests, stale}], stale_error}, the datasets in key order (see the module's docstring); a dataset whose recipe
    or checks cannot be read is {key, error}."""
    from anora import graph
    from anora.analysis.log import read_log
    from anora.ingest import remove as rm
    log = read_log(project.folder)
    try:
        stale, stale_error = set(graph.stale_tests(project)), None
    except Exception as e:  # noqa: BLE001 - a project whose Context cannot be built still has its other facts shown
        stale, stale_error = None, f"which tests are stale cannot be worked out: {e}"
    out = []
    for key in rc.list_keys(project):
        try:
            d = rc.describe(project, key)
        except (proj.ProjectError, ValueError) as e:       # a recipe or checks file that cannot be read: named
            out.append({"key": key, "error": str(e)})
            continue
        cols = d["columns"]
        tests = [t["id"] for t in rm.usage(project, key, log)["tests"]]
        out.append({"key": key, "kind": d["kind"], "layer": d["layer"], "retired": d["retired"] is not None,
                    "keys": _keys(d), "checks": _checks(d["checks"]),
                    "modelled": [{"column": c["name"], "method": c.get("method") or ""}
                                 for c in cols if c.get("modelled") is True],
                    "measured": [c["name"] for c in cols if c.get("modelled") is False],
                    "not_stated": [c["name"] for c in cols if c.get("modelled") is None],
                    "tests": len(tests), "stale": None if stale is None else [i for i in tests if i in stale]})
    return {"datasets": out, "stale_error": stale_error}
