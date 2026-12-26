"""Removing data (decision 5, Rauf, 26 December 2026): discard an unused import, with Undo; retire, never
delete, a dataset a test used.

    build/discarded/<date>/<key>/     a discarded import: its files moved here under their project paths
                                      (recipes/<key>.toml, matches/<key>.tsv and .parents.json,
                                      checks/<key>.csv, build/layers/<key>.parquet,
                                      build/sources/datasets/<key>/), and manifest.json: each file's path and
                                      SHA-256, the sources.tsv lines taken out with their line numbers, and
                                      the build/graph.json entry taken out, the recipes/retired.tsv row
                                      taken out
    recipes/retired.tsv               key, retired (UTC time), by: the retired datasets, hidden from the
                                      pickers; absent when none is

`usage` says what holds a dataset: the logged tests that used it (hidden ones included; by the variables of
each test's specification, and by its data id, dataIdFull or a v1 log's dataId, checked against the
recipes), the tests in analyses/plan.toml that name it, and the datasets whose build needs it (a weighting
population; a code-made variable at its level). `discard` is refused (InUse, 409 in the app) unless nothing
holds it, and while the build graph cannot be read (whether a dataset needs it is then not known); `retire` is
offered exactly when discard is refused. A discard moves every file or none: one that cannot be moved (open in
another program) puts back what was moved. `restore` undoes a discard of a key (the folder named, else the
latest), putting every file back byte-identical, or takes a key off the retired list.

The retired list is its own file, not a field in the recipe, because the recipe's bytes are the dataset's
data id (anora.analysis.log.data_id_full), a plan seal's record and its build step's key: a flag in it would
make every test that used the dataset stale and its build step out of date. A build that does not know the
file ignores it, so the dataset shows in the pickers again there (docs/VISION_1_0.md's format table).
Nothing here writes to the log, and every write is refused in a project a newer Anora saved.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

from anora import fetch
from anora import project as proj
from anora.author import author
from anora.ingest import recipe as rc
from anora.ingest.table import IngestError, check_key

DISCARDED = Path("build") / "discarded"
RETIRED = Path("recipes") / "retired.tsv"
RETIRED_COLUMNS = ["key", "retired", "by"]
MANIFEST = "manifest.json"


class Refused(IngestError):
    """Asked of a dataset in a state that does not allow it (409 in the app): retire an unused one, put one back
    over a dataset added since."""


class InUse(Refused):
    """The dataset cannot be discarded: a logged test used it, a planned test names it or a dataset needs it."""

    def __init__(self, message: str, use: dict):
        super().__init__(message)
        self.use = use


def _now() -> str:
    """The current UTC time to the second, ISO 8601."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _writable(project: proj.Project) -> None:
    """ProjectError when a newer Anora saved the project (PLAN_1_0 A15): it is opened read-only."""
    if project.read_only:
        raise proj.ProjectError(project.read_only)


# --------------------------------------------------------------------------- what holds a dataset

def _columns(project: proj.Project, key: str) -> set[str]:
    """The variable keys a dataset gives: its layer's columns and its recipe's (a lone "value" goes by the key)."""
    import tomllib

    import pyarrow.parquet as pq
    names: set[str] = set()
    lp = rc.layer_path(project, key)
    if lp.is_file():
        names |= set(pq.read_schema(lp).names) - {"unit_id"}
    try:
        cols = tomllib.loads(rc.recipe_path(project, key).read_text(encoding="utf-8")).get("columns") or []
        names |= {str(c["name"]) for c in cols if isinstance(c, dict) and "name" in c}
    except (OSError, ValueError):
        pass
    return {key if n == "value" else n for n in names}


def _spec_keys(spec: dict) -> list[str]:
    """The variables a specification reads: outcome, explanatory, controls, exposure and a composite's parts."""
    keys = [v.get("key") for v in [spec.get("y") or {}, *(spec.get("x") or []), *(spec.get("c") or [])]]
    keys += [spec.get("exposure")] + list(spec.get("composite") or [])
    return [str(k) for k in keys if k and k != "composite"]


def _needed_by(project: proj.Project, key: str) -> tuple[list[str], list[str], str | None]:
    """(the datasets whose build step needs this one, those of them that are code-made, None); ([], [], why) when
    the build graph cannot be read: then nothing is known to need it or not, and discard is refused."""
    from anora import graph
    try:
        ns = graph.nodes(project)
    except (proj.ProjectError, ValueError, KeyError, OSError) as e:
        return [], [], f"the build graph cannot be read ({e})"
    need = [n.split(":", 1)[1] for n, node in ns.items() if n.startswith("dataset:") and f"dataset:{key}" in node.needs]
    code = [k for k in need if _kind(project, k) == "code"]
    return need, code, None


def _kind(project: proj.Project, key: str) -> str:
    """A recipe's kind, "" when it cannot be read."""
    try:
        return rc.read_recipe(project, key).kind
    except proj.ProjectError:
        return ""


def usage(project: proj.Project, key: str, log: list[dict] | None = None) -> dict:
    """What holds dataset `key`: {tests: [{id, hidden, via}], planned: [ids], needed_by: [keys], retired: row or
    None, made_from: [keys], graph_error: why the build graph cannot be read, or None}. A test's via is the dataset it read that needs this one (None: it read this one);
    needed_by leaves out the code-made variables at its level, made_from lists them (they are made again from what
    is there when their file runs). Ids and keys only, never a value, so it answers while the plan blinds an
    outcome."""
    from anora.analysis.log import data_id_full, read_log
    from anora.analysis.prereg import PlanError, read_plan
    check_key(key)
    folder = project.folder
    keys = rc.list_keys(project)
    cols = {k: _columns(project, k) for k in keys}
    layer_of = {c: k for k, cs in cols.items() for c in cs}
    need, code, graph_error = _needed_by(project, key)
    holders = {key: None, **{k: k for k in need}}       # a dataset whose variables count as this one's, and via whom
    tests, ids = [], {}           # ids: data ids by the set of recipes, as many tests share their variables

    def data_id(keys: frozenset) -> str:
        if keys not in ids:
            ids[keys] = data_id_full(folder, keys)
        return ids[keys]

    for e in read_log(folder) if log is None else log:
        spec = e.get("spec")
        if not isinstance(spec, dict):
            continue
        used = _spec_keys(spec)
        via = next(((h, v) for h, v in holders.items() if cols.get(h, set()) & set(used)), None)
        if via is None:
            # The data id: the recipes the run read. Taken with this dataset added, it names the run's data only
            # if the run read it (a variable since renamed or moved shows here, not by its key). A key no dataset
            # gives now is either the frame's own (it names itself in the id) or was this dataset's: both tried.
            known = {layer_of[k] for k in used if k in layer_of}
            loose = sorted({k for k in used if k not in layer_of})[:6]
            full, short = e.get("dataIdFull"), e.get("dataId")
            for h, v in holders.items():
                for mask in range(2 ** len(loose)):
                    d = data_id(frozenset(known | {h} | {k for i, k in enumerate(loose) if mask >> i & 1}))
                    if (full and d == full) or (not full and short and d[:len(str(short))] == short):
                        via = (h, v)
                        break
                if via is not None:
                    break
        if via is not None:
            tests.append({"id": e.get("id"), "hidden": bool(e.get("cleared")), "via": via[1]})
    try:
        plan = read_plan(folder)
    except PlanError:
        plan = None
    planned = [t["id"] for t in (plan or {}).get("tests", []) if cols.get(key, set()) & set(_spec_keys(t["spec"]))]
    return {"tests": tests, "planned": planned, "needed_by": [k for k in need if k not in code],
            "made_from": code, "retired": retired(project).get(key), "graph_error": graph_error}


def refusal(use: dict) -> str | None:
    """Why the dataset cannot be discarded (None: it can), naming every test, planned test and dataset."""
    parts = []
    if use["tests"]:
        ids = [str(t["id"]) + (" (hidden)" if t["hidden"] else "") + (f" through {t['via']}" if t["via"] else "")
               for t in use["tests"]]
        parts.append(f"logged test{'s' if len(ids) > 1 else ''} {', '.join(ids)} used it")
    if use["planned"]:
        parts.append(f"planned test{'s' if len(use['planned']) > 1 else ''} {', '.join(use['planned'])} in "
                     f"analyses/plan.toml name{'' if len(use['planned']) > 1 else 's'} it")
    if use["needed_by"]:
        parts.append(f"dataset{'s' if len(use['needed_by']) > 1 else ''} {', '.join(use['needed_by'])} "
                     f"need{'' if len(use['needed_by']) > 1 else 's'} it to build")
    if use.get("graph_error"):
        parts.append(f"{use['graph_error']}, so whether another dataset needs it to build is not known (fix that "
                     f"recipe; `anora rebuild` names it)")
    return "; ".join(parts) or None


# --------------------------------------------------------------------------- discard and its Undo

def _files(project: proj.Project, key: str) -> list[Path]:
    """The dataset's files and folders that exist: recipe, verdicts, parent mappings, checks, layer, source copy."""
    paths = [rc.recipe_path(project, key), rc.matches_path(project, key), rc.parents_path(project, key),
             rc.checks_path(project, key), rc.layer_path(project, key), project.datasets_dir / key]
    return [p for p in paths if p.exists()]


def _source_line(line: str, key: str) -> bool:
    """True for a sources.tsv line of this dataset ("dataset:<key>" or "dataset:<key>:<role>")."""
    first = line.split("\t", 1)[0]
    return first == f"{proj.DATASET_SOURCE_PREFIX}{key}" or first.startswith(f"{proj.DATASET_SOURCE_PREFIX}{key}:")


def _sha(path: Path) -> str | None:
    """A file's SHA-256, None when it is absent."""
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _write_graph(project: proj.Project, rec: dict) -> None:
    """build/graph.json as anora.graph.record writes it (so an entry put back gives the same bytes)."""
    from anora import graph
    proj.write_text(project.folder / graph.GRAPH, json.dumps(rec, indent=1, sort_keys=True) + "\n")


def discard(project: proj.Project, key: str, now: str | None = None) -> dict:
    """Move dataset `key`'s files to build/discarded/<date>/<key>/ and take its sources.tsv lines and
    build/graph.json entry out, writing what was moved to the folder's manifest.json. InUse when a logged test
    used it, a planned test names it or a dataset needs it (`retire` is for those). Returns the manifest."""
    from anora import graph
    from anora.analysis.log import writing
    _writable(project)
    rc.read_recipe(project, key)                     # IngestError naming the datasets when there is no such one
    with writing(project.folder):                    # no test is logged between the check and the move
        use = usage(project, key)
        why = refusal(use)
        if why:
            raise InUse(f"dataset {key} cannot be discarded: {why}. It can be retired instead (hidden from the "
                        f"pickers, kept, so the log still verifies and its tests re-run): "
                        f"`anora data retire {key}`", use)
        ts = now or _now()
        base = project.folder / DISCARDED / ts[:10]
        dest, n = base / key, 1
        while dest.exists():
            n += 1
            dest = base / f"{key}-{n}"
        moved, done, undone = [], [], []        # done: (from, to) of each move; undone: how to put a rewrite back
        src_path = project.sources_path
        try:
            for src in _files(project, key):
                rel = src.relative_to(project.folder).as_posix()
                files = sorted(f for f in src.rglob("*") if f.is_file()) if src.is_dir() else [src]
                moved += [{"path": f.relative_to(project.folder).as_posix(), "sha256": fetch.sha256_file(f)}
                          for f in files]
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.move(str(src), str(dest / rel))
                except OSError as e:
                    raise Refused(f"dataset {key} was not discarded: {rel} could not be moved ({e.strerror or e}); "
                                  f"close it if another program has it open and try again; nothing was "
                                  f"discarded") from e
                done.append((src, dest / rel))
            text = src_path.read_text(encoding="utf-8") if src_path.is_file() else ""
            lines = text.splitlines(keepends=True)
            taken = [{"line": i, "text": t} for i, t in enumerate(lines) if _source_line(t, key)]
            if taken:
                proj.write_text(src_path, "".join(t for t in lines if not _source_line(t, key)))
                undone.append(lambda: proj.write_text(src_path, text))
            rec = graph.read_record(project)
            entry = rec.pop(f"dataset:{key}", None)
            if entry is not None:
                _write_graph(project, rec)
                undone.append(lambda: _write_graph(project, {**rec, f"dataset:{key}": entry}))
            rows = retired(project)
            row = rows.pop(key, None)                 # a retired one nothing holds now: Undo puts the row back
            if row is not None:
                _write_retired(project, rows)
                undone.append(lambda: _write_retired(project, {**rows, key: row}))
            manifest = {"key": key, "discarded": ts, "by": author(project.folder),
                        "folder": dest.relative_to(project.folder).as_posix(), "files": moved,
                        "sources": taken, "graph": entry, "retired": row}
            proj.write_text(dest / MANIFEST, json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
        except BaseException as e:
            for put_back in reversed(undone):
                put_back()
            for src, to in reversed(done):
                shutil.move(str(to), str(src))
            shutil.rmtree(dest, ignore_errors=True)
            for d in (base, base.parent):
                if d.is_dir() and not any(d.iterdir()):
                    d.rmdir()
            if isinstance(e, OSError):
                raise Refused(f"dataset {key} was not discarded: {e}; nothing was discarded") from e
            raise
    return manifest


def discarded(project: proj.Project) -> list[dict]:
    """Every discard still in build/discarded/ that Undo can put back, the latest first: its manifest."""
    root = project.folder / DISCARDED
    out = []
    for m in root.glob(f"*/*/{MANIFEST}") if root.is_dir() else []:
        try:
            out.append(json.loads(m.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda d: (str(d.get("discarded", "")), str(d.get("folder", ""))), reverse=True)


def undo(project: proj.Project, key: str, folder: str | None = None) -> dict:
    """Put a discard of `key` back (the one in `folder`, as its manifest names it; else the latest): every file to
    its path with its bytes, the sources.tsv lines at their line numbers, the build/graph.json entry, its
    recipes/retired.tsv row. IngestError when there is none, or when a dataset of that key was added since (its
    files would be overwritten). Returns the manifest."""
    from anora import graph
    _writable(project)
    check_key(key)
    found = [d for d in discarded(project) if d.get("key") == key and folder in (None, d.get("folder"))]
    if not found:
        raise IngestError(f"no discarded dataset {key} in {folder or DISCARDED.as_posix() + '/'}")
    m = found[0]
    dest = project.folder / m["folder"]
    there = [f["path"] for f in m["files"] if (project.folder / f["path"]).exists()]
    if there or rc.recipe_path(project, key).exists():
        raise Refused(f"dataset {key} cannot be put back: {', '.join(there) or rc.recipe_path(project, key).name} "
                          f"exists (a dataset {key} was added since); discard that one first")
    for f in m["files"]:
        stored = dest / f["path"]
        if not stored.is_file() or fetch.sha256_file(stored) != f["sha256"]:
            raise IngestError(f"{m['folder']}/{f['path']} is missing or changed since it was discarded; nothing was "
                              f"put back")
    back = []
    for f in m["files"]:
        target = project.folder / f["path"]
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(dest / f["path"], target)
        except OSError as e:                         # every file back, or none
            for t, stored in reversed(back):
                os.replace(t, stored)
            raise Refused(f"dataset {key} was not put back: {f['path']} could not be moved ({e.strerror or e}); "
                          f"nothing was put back") from e
        back.append((target, dest / f["path"]))
    if m["sources"]:
        src_path = project.sources_path
        lines = src_path.read_text(encoding="utf-8").splitlines(keepends=True) if src_path.is_file() else []
        for t in m["sources"]:                       # in line order, so each goes back where it was
            lines.insert(min(t["line"], len(lines)), t["text"])
        proj.write_text(src_path, "".join(lines))
    if m["graph"] is not None:
        rec = graph.read_record(project)
        rec[f"dataset:{key}"] = m["graph"]
        _write_graph(project, rec)
    if m.get("retired"):
        _write_retired(project, {**retired(project), key: m["retired"]})
    (dest / MANIFEST).unlink()
    for d in sorted((p for p in dest.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        d.rmdir()                                    # the folders the files left, now empty
    for d in (dest, dest.parent, dest.parent.parent):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    return m


# --------------------------------------------------------------------------- retire

def retired(project: proj.Project) -> dict[str, dict]:
    """recipes/retired.tsv by key: {key, retired, by}; {} when there is none. `project`: a Project or its folder."""
    path = Path(getattr(project, "folder", project)) / RETIRED
    if not path.is_file():
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:     # a BOM from Excel or Notepad is not the header
        rows = list(csv.reader(f, delimiter="\t"))
    if not rows or rows[0] != RETIRED_COLUMNS:
        raise IngestError(f"{RETIRED.as_posix()}: the header must be {RETIRED_COLUMNS}; it is {rows[0] if rows else []}")
    return {r[0]: dict(zip(RETIRED_COLUMNS, r, strict=False)) for r in rows[1:] if r}


def _write_retired(project: proj.Project, rows: dict[str, dict]) -> None:
    """recipes/retired.tsv sorted by key; removed when no dataset is retired."""
    path = project.folder / RETIRED
    if not rows:
        path.unlink(missing_ok=True)
        return
    text = "\t".join(RETIRED_COLUMNS) + "\n" + "".join(
        "\t".join(str(rows[k].get(c, "")) for c in RETIRED_COLUMNS) + "\n" for k in sorted(rows))
    proj.write_text(path, text)


def retire(project: proj.Project, key: str, now: str | None = None) -> dict:
    """Put dataset `key` on the retired list: hidden from the pickers, every file kept. IngestError when it is
    already retired or nothing holds it (then it is discarded instead, with Undo). Returns its row."""
    _writable(project)
    rc.read_recipe(project, key)
    rows = retired(project)
    if key in rows:
        raise Refused(f"dataset {key} is already retired ({rows[key]['retired']}); `anora data restore {key}` "
                          f"un-retires it")
    if refusal(usage(project, key)) is None:
        raise Refused(f"no logged test used dataset {key}, no planned test names it and no dataset needs it: "
                          f"discard it instead (`anora data discard {key}`), which Undo puts back")
    rows[key] = {"key": key, "retired": now or _now(), "by": author(project.folder)}
    _write_retired(project, rows)
    return rows[key]


def restore(project: proj.Project, key: str, folder: str | None = None) -> dict:
    """Undo for both: put back the discard in `folder` when it is named; else un-retire a retired dataset, else put
    its last discard back. {"restored": "retired" | "discarded", ...}."""
    _writable(project)
    if folder is not None:
        return {"restored": "discarded", **undo(project, key, folder)}
    rows = retired(project)
    if check_key(key) in rows:
        row = rows.pop(key)
        _write_retired(project, rows)
        return {"restored": "retired", **row}
    return {"restored": "discarded", **undo(project, key)}
