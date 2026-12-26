"""The build graph (docs/VISION.md, phase 9): what `anora rebuild` must redo, and why.

A project's build is a graph of steps, each with the files it reads and the files it writes:

    frame                 reads anora.toml and the boundary rows of sources.tsv; writes build/frame/
    crosswalk:<key>       reads crosswalks/<key>.toml; needs the frame; writes crosswalks/<key>.tsv and .checks.csv
    dataset:<key>         reads recipes/<key>.toml, matches/<key>.tsv and .parents.json; needs the frame, the
                          crosswalk it bridges through and any dataset whose population it weights by; writes
                          build/layers/<key>.parquet and its checks

A step's key is the SHA-256 of its inputs' bytes and of each step it needs' output hash; its output hash is the
SHA-256 of what it wrote. build/graph.json records both for every step built. A step is up to date when its key
and its outputs on disk match the record; otherwise it is stale, and the reason is named. Because a key holds the
needed steps' output hashes, not their keys, a step rebuilt to identical bytes leaves the steps after it up to
date. Raw sources are pinned inside the inputs (sources.tsv, the recipe's sha256) and checked by each step itself.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from anora import project as proj

GRAPH = Path("build") / "graph.json"


@dataclass
class Node:
    """One build step: the files it reads, the files it writes and the steps it needs first."""
    name: str
    inputs: list[Path]                       # files read (a missing one counts as empty)
    outputs: list[Path]                      # files or folders written
    needs: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)     # needs that name no step (said in the plan)


def _bytes(path: Path) -> bytes:
    """A file's bytes with CRLF as LF, so line endings alone are not a change; b"" when it is absent."""
    return path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() else b""


def _files(paths: list[Path]) -> list[Path]:
    """Every file of the paths, a folder's in sorted order; a missing path gives none."""
    out = []
    for p in paths:
        out += sorted(f for f in p.rglob("*") if f.is_file()) if p.is_dir() else [p] if p.is_file() else []
    return out


def output_hash(root: Path, node: Node) -> str | None:
    """SHA-256 over each output file's path and bytes; None when an output is missing."""
    if any(not p.exists() for p in node.outputs):
        return None
    h = hashlib.sha256()
    for f in _files(node.outputs):
        h.update(f.relative_to(root).as_posix().encode() + b"\0" + hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def _content(f: Path) -> bytes:
    """The bytes of an input file that count for the build: of sources.tsv, only the boundary rows."""
    if f.name == "sources.tsv":            # the frame reads only the boundary rows; a dataset's row is its own
        prefix = proj.DATASET_SOURCE_PREFIX.encode()
        return b"\n".join(x for x in _bytes(f).split(b"\n") if not x.startswith(prefix))
    return _bytes(f)


def inputs(root: Path, node: Node, outs: dict[str, str | None]) -> dict[str, str | None]:
    """Each input file's SHA-256 by its path, and each needed step's output hash by its name."""
    got: dict[str, str | None] = {f.relative_to(root).as_posix(): hashlib.sha256(_content(f)).hexdigest()
                                  for f in node.inputs}
    return got | {n: outs.get(n) for n in sorted(node.needs)}


def input_key(root: Path, node: Node, outs: dict[str, str | None]) -> str:
    """One SHA-256 over a step's inputs (see inputs()); the step is rebuilt when it changes."""
    return hashlib.sha256(json.dumps(inputs(root, node, outs), sort_keys=True).encode()).hexdigest()


# ---- the steps of a project ----------------------------------------------------------------------

def _boundary_rows(p: proj.Project) -> Path:
    """The project's sources.tsv, whose boundary rows the frame reads."""
    return p.folder / "sources.tsv"


def nodes(p: proj.Project) -> dict[str, Node]:
    """Every step, in an order where each comes after the steps it needs (ValueError on a cycle)."""
    from anora.ingest import crosswalk as cw
    from anora.ingest import recipe as rc
    root = p.folder
    out = {"frame": Node("frame", [p.toml_path, _boundary_rows(p)], [p.frame_dir])}
    for k in cw.list_crosswalks(p):
        out[f"crosswalk:{k}"] = Node(f"crosswalk:{k}", [cw._path(p, k, ".toml")],
                                     [cw._path(p, k, ".tsv"), cw._path(p, k, ".checks.csv")], ["frame"])
    recipes = {k: rc.read_recipe(p, k) for k in rc.list_keys(p)}
    for k, r in recipes.items():
        needs, unknown = ["frame"], []
        o = r.options or {}
        if r.kind == "bridged":
            needs.append(f"crosswalk:{o.get('crosswalk')}")
        pop = o.get("population") if r.kind == "lines" else (o.get("weights") if r.kind == "bridged" else "")
        if pop and pop != "area":
            want = str(pop).split(":", 1)[-1].strip()
            ds, _, col = want.partition(".")
            hits = [ds] if col and ds in recipes else [x for x, q in recipes.items() if want in q.column_names and x != k]
            needs += [f"dataset:{x}" for x in hits]
            unknown += [] if hits else [f"population {pop}"]
        if r.kind == "code":
            # Run again when the file or its table's data changed: the imported datasets at its level (or at every
            # level) and the code-made variables kept before it at its unit (anora.workbench.table).
            needs += [f"dataset:{x}" for x, q in recipes.items() if x != k and (
                q.kind != "code" and q.level in (None, o.get("level"))
                or q.kind == "code" and q.options.get("unit") == o.get("unit") and q.options["number"] < o["number"])]
            out[f"dataset:{k}"] = Node(f"dataset:{k}", [rc.recipe_path(p, k), root / o["path"]], [rc.layer_path(p, k)],
                                       needs)
            continue
        maps = [f for f in [rc.parents_path(p, k)] if f.is_file()]     # parent mappings, when a person made one
        out[f"dataset:{k}"] = Node(f"dataset:{k}", [rc.recipe_path(p, k), rc.matches_path(p, k), *maps],
                                   [rc.layer_path(p, k), rc.checks_path(p, k)], needs, unknown)
    for n in out.values():
        n.unknown += [x for x in n.needs if x not in out]
        n.needs = [x for x in n.needs if x in out]
        n.inputs = [f if f.is_absolute() else root / f for f in n.inputs]
    order, seen, busy = [], set(), set()

    def visit(name: str) -> None:
        """Append a step to the order after the steps it needs, depth first; ValueError on a cycle."""
        if name in seen:
            return
        if name in busy:
            raise ValueError(f"the build has a cycle through {name}")
        busy.add(name)
        for x in out[name].needs:
            visit(x)
        busy.discard(name)
        seen.add(name)
        order.append(name)

    for name in out:
        visit(name)
    return {n: out[n] for n in order}


def read_record(p: proj.Project) -> dict:
    """build/graph.json as {step: record}; empty when missing or unreadable, so everything is rebuilt."""
    f = p.folder / GRAPH
    try:
        rec = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        return {}                          # an unreadable record: everything is rebuilt
    if not isinstance(rec, dict):
        return {}
    return {k: v for k, v in rec.items() if isinstance(v, dict)}


def record(p: proj.Project, name: str, node: Node, outs: dict[str, str | None]) -> dict:
    """Write a built step's key and output hash into build/graph.json; returns the entry."""
    rec = read_record(p)
    oh = output_hash(p.folder, node)
    outs[name] = oh
    rec[name] = {"key": input_key(p.folder, node, outs), "inputs": inputs(p.folder, node, outs), "out": oh,
                 "built": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")}
    proj.write_text(p.folder / GRAPH, json.dumps(rec, indent=1, sort_keys=True) + "\n")
    return rec[name]


def note_built(p: proj.Project, name: str) -> dict | None:
    """Record a step just built outside `anora rebuild` (a dataset or crosswalk added from the command line or the
    app), so the next rebuild knows it is up to date. Best effort: an unknown step or an unreadable project records
    nothing, and the import itself is never failed for it."""
    try:
        ns = nodes(p)
        if name not in ns:
            return None
        rec = read_record(p)
        return record(p, name, ns[name], {n: (rec.get(n) or {}).get("out") for n in ns})
    except Exception:  # noqa: BLE001 - recording is never worth failing an import that succeeded
        return None


def stale_tests(p: proj.Project) -> list:
    """The ids of visible logged tests whose data changed since they ran (the Log view's "stale": the recipes of
    the layers they read differ, or a variable is gone). The log is append-only: a re-run is a new test."""
    from anora.analysis.context import project_context_for
    from anora.analysis.jobs import current_data_id
    from anora.analysis.log import read_log
    log = [e for e in read_log(p.folder) if not e.get("error") and not e.get("cleared") and e.get("spec")]
    if not log:
        return []
    ctx = project_context_for(p.folder)
    return [e["id"] for e in log if current_data_id(p.folder, ctx, e["spec"]) != e.get("dataId")]


def why_stale(p: proj.Project, node: Node, r: dict | None, outs: dict[str, str | None], pending: set[str]) -> str | None:
    """Why the step must be built now (None: it is up to date). pending: the steps that will be rebuilt before it."""
    before = [x for x in node.needs if x in pending]
    if r is None:
        return "never built (or built before build/graph.json)"
    if before:
        return "needs " + ", ".join(before) + ", rebuilt first"
    if r.get("key") != input_key(p.folder, node, outs):
        now, was = inputs(p.folder, node, outs), r.get("inputs") or {}
        changed = [k for k in now if now[k] != was.get(k)] + [k for k in was if k not in now]
        return "changed: " + (", ".join(changed) or "its inputs")
    if output_hash(p.folder, node) != r.get("out"):
        return "its output is missing or not as built"
    return None


def plan(p: proj.Project, everything: bool = False) -> list[dict]:
    """[{name, stale, why, needs, unknown}] in build order, nothing built. A step is stale when it was never
    recorded, an input changed, a step it needs is stale (it will be rebuilt first and may change; if it comes out
    identical this one is then left alone), or its outputs are missing or not as built."""
    rec, ns = read_record(p), nodes(p)
    outs = {n: (rec.get(n) or {}).get("out") for n in ns}
    stale: set[str] = set()
    rows = []
    for name, node in ns.items():
        why = "asked for (--all)" if everything else why_stale(p, node, rec.get(name), outs, stale)
        if why:
            stale.add(name)
        rows.append({"name": name, "stale": why is not None, "why": why, "needs": node.needs, "unknown": node.unknown})
    return rows
