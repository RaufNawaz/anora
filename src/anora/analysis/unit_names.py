"""Unit names where the boundaries may not travel (Rauf's ruling of 26 December 2026, decision 16).

A unit's name comes from the boundary file (GADM's NAME_<n>), and where that file's licence does not allow
redistribution (anora.toml [boundaries] redistributable = false) the name may not leave the machine either. The
log is a hash chain copied into every package byte for byte, so a name written into it can never be taken out:
the names are kept out at the point a result is produced. `run_and_log` runs such a project's tests on
`ids_context(ctx)`, a Context whose tables name each unit by its unit_id, so the fragility rows (the most
influential unit, the largest leverage, each larger unit left out, the unit dropped by the share rule) and any
error naming a unit carry ids. The paper outputs and the package read the log, so they carry ids too, and the
package's README says how to put the names back. On screen the names stay: the Log view passes each entry
through `on_screen`. A redistributable (OCHA) project is untouched: nothing here runs for it.

Tests logged before the ruling keep the names they were logged with.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from anora.stats.context import Context


def travel(project_dir) -> bool:
    """Whether unit names may leave the machine: the project's boundaries may be redistributed. A folder with no
    anora.toml (no boundaries recorded) keeps the names, as before the ruling."""
    from anora import project as proj
    root = Path(project_dir)
    return not (root / proj.TOML_NAME).is_file() or proj.load(root).redistributable


def ids_context(ctx: Context) -> Context:
    """The Context with every unit named by its id (the tables' names replaced by their ids); nothing else."""
    return replace(ctx, tables={k: replace(t, names=list(t.ids)) for k, t in ctx.tables.items()})


def on_screen(ctx: Context, e: dict) -> dict:
    """A logged entry with the unit ids of its fragility rows named again, for the screen only."""
    F = e.get("frag")
    if not F:
        return e
    named = {}

    def name(level, id_):
        """The name of id_ at this level, or id_ itself (not a unit id there: a name logged before the ruling)."""
        if level not in named:
            t = ctx.tables.get(level)
            named[level] = dict(zip(t.ids, t.names)) if t is not None else {}
        return named[level].get(id_, id_)

    u = e.get("unit")
    near = "district" if ctx.group_ids is None else ctx.units[1]
    tail = f" {ctx.unit1.get(near, near)})"

    def unit_name(s):
        """A lev or top row's name: a unit id at the test's unit, or "hexagon <cell> (<id> <level>)"."""
        if u == "hex" and isinstance(s, str) and s.startswith("hexagon ") and s.endswith(tail) and " (" in s:
            head, _, mid = s[:-len(tail)].partition(" (")
            return f"{head} ({name(near, mid)}{tail}"
        return name(u, s)

    G = dict(F)
    for k in ("lev", "top"):
        if isinstance(F.get(k), dict) and "name" in F[k]:
            G[k] = {**F[k], "name": unit_name(F[k]["name"])}
    top = ctx.top_group or "province"
    if isinstance(F.get("lopo"), list):
        G["lopo"] = [{**r, "name": name(top, r.get("id"))} if r.get("name") == r.get("id") else r for r in F["lopo"]]
    d = F.get("drop")
    if isinstance(d, dict) and d.get("id") is not None and d.get("name") == d["id"]:
        G["drop"] = {**d, "name": name(d.get("level"), d["id"])}
    return {**e, "frag": G}


def named(ctx: Context, log: list[dict]) -> list:
    """The ids of the tests whose fragility rows carry a unit name rather than an id (logged before the ruling)."""
    def is_id(level, s):
        t = ctx.tables.get(level)
        return t is None or s in t.ids
    out = []
    for e in log:
        F = e.get("frag") or {}
        rows = [r for r in [*(F.get("lopo") or []), F.get("drop")] if isinstance(r, dict) and r.get("id") is not None]
        if any(r.get("name") != r["id"] for r in rows) or (e.get("unit") != "hex" and any(
                isinstance(F.get(k), dict) and not is_id(e.get("unit"), F[k].get("name")) for k in ("lev", "top"))):
            out.append(e["id"])
    return out
