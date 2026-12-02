"""The analysis log: every conjecture run, one JSON object per line in analyses/log.jsonl.

An entry is the viewer's entryOf (viewer_index.html 4433-4446): the run's result without its hidden
arrays, with an id, a timestamp, the specification and the id of the data it ran on. JSON has no NaN
or Infinity, so those are written as the strings "NaN", "Infinity", "-Infinity", as the goldens do,
and read back as numbers. Benjamini-Hochberg runs across the whole log (anora.stats.run.bh).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from anora.stats.context import Context
from anora.stats.run import bh, run_spec, valid_spec

LOG = Path("analyses") / "log.jsonl"
# <id>.json: each run's per-unit fitted values and residuals. Not analyses/runs/, which holds only
# runs of the generated code (anora.export packages every file there as one).
UNITS = Path("analyses") / "units"
_NONFINITE = {"NaN": math.nan, "Infinity": math.inf, "-Infinity": -math.inf}
# One writer at a time: an append and a rewrite (set_hidden) must not interleave, and two queues
# logging at once must not take the same id. Re-entrant: run_and_log holds it around append.
_WRITE = threading.RLock()


def entry_of(spec: dict, res: dict, id_, ts: str, data_id: str | None, maup_of=None, ctx=None) -> dict:
    """The viewer's entryOf: the log entry of one run (its result without the hidden arrays)."""
    e = {
        "id": id_,
        "ts": ts,
        "dataId": data_id,
        "statement": spec.get("statement"),
        "spec": spec,
        "maupOf": maup_of,
        "ctx": ctx or None,
    }
    if res.get("error"):
        return {**e, "unit": res["unit"], "error": res["error"]}
    return {**e, **{k: v for k, v in res.items() if k != "_"}}


def _plain(v):
    """JSON-ready: NumPy values as Python ones, non-finite numbers as their names."""
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, np.ndarray)):
        return [_plain(x) for x in v]
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        v = float(v)
        return v if math.isfinite(v) else ("NaN" if math.isnan(v) else ("Infinity" if v > 0 else "-Infinity"))
    return v


def _decode(v):
    if isinstance(v, str):
        return _NONFINITE.get(v, v)
    if isinstance(v, list):
        return [_decode(x) for x in v]
    if isinstance(v, dict):
        return {k: _decode(x) for k, x in v.items()}
    return v


def append(project_dir, entry: dict) -> Path:
    """Add one entry to analyses/log.jsonl (created if needed). Returns the log's path."""
    path = Path(project_dir) / LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(_plain(entry), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    with _WRITE, path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(line + "\n")
    return path


def set_hidden(project_dir, id_: int, hidden: bool = True) -> dict:
    """Mark one entry hidden (the viewer's "cleared") or shown again, and return it. The entry stays
    in the log and in the Benjamini-Hochberg family either way. KeyError when there is no such id."""
    path = Path(project_dir) / LOG
    with _WRITE:
        log = read_log(project_dir)
        hit = next((e for e in log if e.get("id") == id_), None)
        if hit is None:
            raise KeyError(id_)
        if hidden:
            hit["cleared"] = True
        else:
            hit.pop("cleared", None)
        tmp = path.with_name(path.name + ".tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as f:
            for e in log:
                f.write(json.dumps(_plain(e), ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
        os.replace(tmp, path)
    return hit


def read_log(project_dir) -> list[dict]:
    """Every entry in the log, oldest first; [] when there is none."""
    path = Path(project_dir) / LOG
    if not path.is_file():
        return []
    with path.open(encoding="utf-8") as f:
        return [_decode(json.loads(s)) for s in f if s.strip()]


def log_bh(project_dir) -> dict:
    """Benjamini-Hochberg across every explanatory-variable hypothesis in the log: {m, runs, hidden,
    adjusted: {hyp_key: adjusted p}} (anora.stats.run.bh)."""
    return bh(read_log(project_dir))


def data_id(project_dir, keys) -> str:
    """The id of the data a run used: a hash of the recipes of the layers it read (each recipe pins
    its source file's SHA-256, so the sources are in it), line endings normalised so macOS and
    Windows agree. 14 hex digits, as the viewer's."""
    root = Path(project_dir)
    h = hashlib.sha256()
    for k in sorted(set(keys)):
        h.update(f"recipe {k}\n".encode())
        r = root / "recipes" / f"{k}.toml"
        if r.is_file():
            h.update(r.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:14]


def _next_id(log: list[dict]) -> int:
    return 1 + max((e["id"] for e in log if isinstance(e.get("id"), int)), default=0)


def units_path(project_dir, id_) -> Path:
    return Path(project_dir) / UNITS / f"{id_}.json"


def write_units(project_dir, id_, ctx: Context, unit: str, hidden: dict) -> dict:
    """Save one run's per-unit values (run_spec's hidden arrays, by unit id) as
    analyses/units/<id>.json, for the residual map and the residuals-against-fitted plot."""
    ids = ctx.tables[unit].ids
    out = {"id": id_, "unit": unit, "ids": [ids[int(f)] for f in hidden["idx"]],
           "y": hidden["y"], "fitted": hidden["fitted"], "resid": hidden["resid"]}
    p = units_path(project_dir, id_)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(_plain(out), separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8",
                 newline="\n")
    return out


def run_and_log(project_dir, ctx: Context, spec: dict, now: str | None = None, maup_of=None,
                info: dict | None = None) -> dict:
    """Validate and run a specification at its unit and append the entry to the log, its per-unit
    values to analyses/units/<id>.json. maup_of: the id of the test this re-runs at another
    unit; info: the entry's ctx (how the run came about).

    Returns {"refused": message} for a specification valid_spec refuses (nothing is logged), else
    the logged entry (which holds "error" when the run itself failed, as the viewer logs it).
    """
    msg = valid_spec(ctx, spec)
    if msg is not None:
        return {"refused": msg}
    # A re-run at another unit skips the correlations and the fragility refits, as the viewer's record.
    res = run_spec(ctx, spec, spec["unit"], maup_of is None)
    used = [v["key"] for v in [spec["y"], *spec["x"], *spec["c"]]] + list(spec.get("composite") or [])
    if spec.get("exposure"):
        used.append(spec["exposure"])
    did = data_id(project_dir, [ctx.variables[k].layer or k for k in used if k != "composite"])
    ts = now or datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    with _WRITE:
        e = entry_of(spec, res, _next_id(read_log(project_dir)), ts, did, maup_of, info)
        append(project_dir, e)
    if "_" in res:
        write_units(project_dir, e["id"], ctx, spec["unit"], res["_"])
    return e
