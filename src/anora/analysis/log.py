"""The analysis log: every conjecture run, one JSON object per line in analyses/log.jsonl.

A test's entry is the viewer's entryOf (viewer_index.html 4433-4446): the run's result without its
hidden arrays, with an id, a timestamp, the specification and the id of the data it ran on. JSON has
no NaN or Infinity, so those are written as the strings "NaN", "Infinity", "-Infinity", as the goldens
do, and read back as numbers. Benjamini-Hochberg runs across the whole log (anora.stats.run.bh),
hidden tests included.

Format v2 (3 December 2026) is a hash chain, appended to and never rewritten:

    {"format":"anora-log","v":2,"created":...,"by":...,"prev":"000…0","hash":...}     the header
    {"type":"test","id":"rauf-1","by":"rauf","dataId":<14 hex>,"dataIdFull":<64 hex>,...,"prev":...,"hash":...}
    {"type":"event","event":"hide","of":"rauf-1","hidden":true,"ts":...,"by":...,"prev":...,"hash":...}
    {"type":"event","event":"anchored","anchor":<hash>,"lines":15,"how":"git","commit":...,...}  anora.analysis.anchor
    {"type":"event","event":"check-viewed","of":"rauf-1","check":...,"params":...,"sha256":...}  analysis.checkview

Each line is canonical JSON (sorted keys, compact) with its SHA-256 appended last as "hash"; "prev" is
the previous line's hash (anora.analysis.verify_log checks the chain). A new test's id is
"<author>-<n>" (anora.author), or "<initials>-<n>" once the person has set initials (anora.userconf), n counting
that author's tests, so co-authors never collide; logged ids never change, and the integer ids of a converted v1
log stay as they were. read_log folds the events into each test's view
("cleared": true while hidden, as the viewer named it). A v1 log (one entry per line, hiding written
into the entry) is still read; any write upgrades it first, keeping it as analyses/log.v1.jsonl.

A merged log (anora.analysis.merge; PLAN_1_0 MERGE) holds both branches' lines unchanged and a merge line,
{"type":"event","event":"merge","parents":[...],"base":...,"aliases":{<line hash>: <id>},...}; read_lines reads a
test a merge gave an alias under that id (its logged id as "aliasOf"); verify_log v3 checks the two parents.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from anora.analysis.verify_log import ZERO, seal
from anora.author import author, prefix
from anora.stats.context import Context
from anora.stats.run import bh, run_spec, valid_spec

LOG = Path("analyses") / "log.jsonl"
# <id>.json: each run's per-unit fitted values and residuals. Not analyses/runs/, which holds only
# runs of the generated code (anora.export packages every file there as one).
UNITS = Path("analyses") / "units"
_NONFINITE = {"NaN": math.nan, "Infinity": math.inf, "-Infinity": -math.inf}
_LINE_ONLY = ("type", "prev", "hash")          # a line's own fields, not the test's
# An id as a URL or the command line gives it: a v1 integer or "<author>-<n>" (also a safe file name).
_ID = re.compile(r"[0-9]+|[a-z0-9]+(?:-[a-z0-9]+)*-[0-9]+")
# One writer at a time: two appends must not chain to the same line, and two queues logging at once
# must not take the same id. Re-entrant: run_and_log holds it around append. writing(project) holds this
# thread lock and, across processes (the server and a script writing at the same moment), the project's
# build/log.lock (PLAN_1_0 F11); build/ is in the project's .gitignore.
_WRITE = threading.RLock()
LOCK = Path("build") / "log.lock"
_held: dict[str, tuple[int, object]] = {}   # project folder -> (depth, open lock file); read and written under _WRITE


def _lock_file(f) -> None:
    """Block until this process holds the whole-file lock on f (flock on macOS and Linux, msvcrt on Windows)."""
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        while True:
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)   # retries for 10 s, then OSError: wait again
                return
            except OSError:
                continue
    import fcntl
    fcntl.flock(f.fileno(), fcntl.LOCK_EX)


def _unlock_file(f) -> None:
    """Release _lock_file's lock."""
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)


@contextmanager
def writing(project_dir):
    """Hold the log's writer lock: _WRITE in this process and build/log.lock across processes. Re-entrant."""
    with _WRITE:
        key = str(Path(project_dir).resolve())
        depth, f = _held.get(key, (0, None))
        if depth == 0:
            path = Path(project_dir) / LOCK
            path.parent.mkdir(parents=True, exist_ok=True)
            f = path.open("a+b")
            try:
                _lock_file(f)
            except BaseException:
                f.close()
                raise
        _held[key] = (depth + 1, f)
        try:
            yield
        finally:
            if depth == 0:
                del _held[key]
                try:
                    _unlock_file(f)
                finally:
                    f.close()
            else:
                _held[key] = (depth, f)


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
    """_plain undone: "NaN", "Infinity" and "-Infinity" back to floats, at any depth."""
    if isinstance(v, str):
        return _NONFINITE.get(v, v)
    if isinstance(v, list):
        return [_decode(x) for x in v]
    if isinstance(v, dict):
        return {k: _decode(x) for k, x in v.items()}
    return v


def _now() -> str:
    """UTC now as ISO 8601 with milliseconds and a Z."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _raw(path: Path) -> list[dict]:
    """The log's lines as stored (non-finite numbers still their names)."""
    if not path.is_file():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(s) for s in f if s.strip()]


def _is_v2(raw: list[dict]) -> bool:
    """The first line is a v2 header."""
    return bool(raw) and raw[0].get("format") == "anora-log"


def log_format(project_dir) -> int | None:
    """2 for a hash-chained log, 1 for one written before (read-only until upgraded), None for none."""
    path = Path(project_dir) / LOG
    if not path.is_file():
        return None
    with path.open(encoding="utf-8") as f:
        first = next((s for s in f if s.strip()), None)
    return None if first is None else 2 if _is_v2([json.loads(first)]) else 1


def _header(project_dir, **extra) -> dict:
    """The first line of a v2 log (sealed with prev = ZERO)."""
    return {"format": "anora-log", "v": 2, "created": _now(), "by": author(project_dir), **extra}


def _sealed(objs: list[dict], prev: str) -> str:
    """The lines for objs, chained from prev."""
    out = []
    for o in objs:
        line = seal({**_plain(o), "prev": prev})
        prev = line[-66:-2]  # the line ends with <64 hex>"}
        out.append(line + "\n")
    return "".join(out)


def build() -> dict:
    """This build of Anora: {"version", "commit", "lock"}; commit and lock (HEAD's 40 hex and uv.lock's SHA-256)
    come from anora/_build.py, which tools/release/write_build.py writes for a release, and are None from a checkout."""
    from anora import __version__
    try:
        from anora import _build  # type: ignore[attr-defined]
    except ImportError:
        _build = None
    return {"version": __version__, "commit": getattr(_build, "COMMIT", None), "lock": getattr(_build, "LOCK", None)}


def _opened_by(raw: list[dict], project_dir) -> list[dict]:
    """[an "opened-by" event] when the log's last one names another build than this (or there is none), else []:
    the first line a build appends says which build wrote from there on (PLAN_1_0 A12). Opening, reading or
    verifying a project writes nothing."""
    me = build()
    last = next((o for o in reversed(raw) if o.get("type") == "event" and o.get("event") == "opened-by"), None)
    if last is not None and all(last.get(k) == v for k, v in me.items()):
        return []
    return [{"type": "event", "event": "opened-by", **me, "ts": _now(), "by": author(project_dir)}]


def _append_lines(project_dir, objs: list[dict]) -> Path:
    """Chain objs onto the end of the log (a v2 log, or none yet: then the header first), after an "opened-by"
    event when this build has not written to it before. The caller holds writing(project_dir)."""
    path = Path(project_dir) / LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = _raw(path)
    if raw and not _is_v2(raw):
        raise ValueError(f"{path} is a v1 log; upgrade it first")
    objs = [*_opened_by(raw, project_dir), *objs]
    if not raw:
        objs = [_header(project_dir), *objs]
    prev = str(raw[-1].get("hash") or "") if raw else ZERO
    # Chaining onto a line without a hash would hide where the chain broke.
    if len(prev) != len(ZERO):
        raise ValueError(f"the last line of {path} has no hash; `anora log verify` shows where the chain breaks")
    text = _sealed(objs, prev)
    if raw and not path.read_bytes().endswith(b"\n"):
        text = "\n" + text               # a last line saved without its newline would swallow the next one
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path


def begin(project_dir, **header) -> Path:
    """Start a log whose header carries extra fields (`anora demo`'s "note": generated, no person did these
    steps). ValueError when the project already has a log. Returns the log's path."""
    path = Path(project_dir) / LOG
    with writing(project_dir):
        if _raw(path):
            raise ValueError(f"{path} already holds a log")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_sealed([_header(project_dir, **header)], ZERO), encoding="utf-8", newline="\n")
    return path


def upgrade(project_dir) -> dict:
    """Convert a v1 log to v2 in place, after copying it to analyses/log.v1.jsonl (or log.v1-2.jsonl,
    ... when that exists). Each entry becomes a test line with its id unchanged, a hidden one also a
    hide event. Returns {upgraded, tests, hidden, backup}; upgraded is False when there is nothing to
    convert (no log, or already v2)."""
    path = Path(project_dir) / LOG
    with writing(project_dir):
        raw = _raw(path)
        if not raw or _is_v2(raw):
            return {"upgraded": False, "tests": sum(1 for o in raw if o.get("type") == "test"), "hidden": 0,
                    "backup": None}
        data = path.read_bytes()
        backup, k = path.with_name("log.v1.jsonl"), 1
        while backup.exists():
            k += 1
            backup = path.with_name(f"log.v1-{k}.jsonl")
        shutil.copyfile(path, backup)
        now, by = _now(), author(project_dir)
        # The header pins the v1 file (lines, SHA-256), so the conversion can be checked against the backup.
        objs = [_header(project_dir, upgraded={"from": 1, "lines": len(raw),
                                               "sha256": hashlib.sha256(data).hexdigest()})]
        hidden = 0
        for e in raw:
            cleared = e.pop("cleared", None)  # in v2 hiding is an event, never a field of the test line
            objs.append({"type": "test", **e})
            if cleared:
                hidden += 1
                # When it was hidden was not recorded in v1: the event carries the conversion's time.
                objs.append({"type": "event", "event": "hide", "of": e.get("id"), "hidden": True, "ts": now,
                             "by": by, "upgraded": True})
        # Write aside and swap in: a crash mid-write leaves the v1 log whole.
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(_sealed(objs, ZERO), encoding="utf-8", newline="\n")
        os.replace(tmp, path)
    return {"upgraded": True, "tests": len(raw), "hidden": hidden, "backup": backup}


def _writable(project_dir) -> None:
    """A write to a v1 log upgrades it first."""
    if log_format(project_dir) == 1:
        upgrade(project_dir)


def append(project_dir, entry: dict) -> Path:
    """Add one test to analyses/log.jsonl (created if needed), as given, with `by` when it has none.
    Returns the log's path."""
    with writing(project_dir):
        _writable(project_dir)
        e = {k: v for k, v in entry.items() if k not in _LINE_ONLY}
        return _append_lines(project_dir, [{"type": "test", **e, "by": e.get("by") or author(project_dir)}])


def set_hidden(project_dir, id_, hidden: bool = True) -> dict:
    """Hide one test (the viewer's "cleared") or show it again, by appending an event, and return its
    view. The test stays in the log and in the Benjamini-Hochberg family either way. KeyError when
    there is no such id."""
    with writing(project_dir):
        _writable(project_dir)
        hit = next((e for e in read_log(project_dir) if e.get("id") == id_), None)
        if hit is None:
            raise KeyError(id_)
        _append_lines(project_dir, [{"type": "event", "event": "hide", "of": hit["id"], "hidden": bool(hidden),
                                     "ts": _now(), "by": author(project_dir)}])
    if hidden:
        hit["cleared"] = True
    else:
        hit.pop("cleared", None)
    return hit


def append_event(project_dir, event: dict) -> dict:
    """Chain one event line ({"event": name, ...}, with ts and by added) onto the log and return it as
    written, its line hash included. read_log ignores events other than "hide"."""
    with writing(project_dir):
        _writable(project_dir)
        obj = {"type": "event", **event, "ts": _now(), "by": author(project_dir)}
        path = _append_lines(project_dir, [obj])
        return _raw(path)[-1]


def events(project_dir, name: str) -> list[dict]:
    """Every event line called name ("code-run", "hide", ...), oldest first, as stored."""
    return [o for o in _raw(Path(project_dir) / LOG) if o.get("type") == "event" and o.get("event") == name]


def read_log(project_dir) -> list[dict]:
    """Every test in the log, oldest first, with its events folded in ("cleared": true while hidden);
    [] when there is none. A v1 log is read as it is (log_format says which)."""
    return read_log_file(Path(project_dir) / LOG)


def read_log_file(path) -> list[dict]:
    """read_log of a log file anywhere (a replication package's results/log.jsonl)."""
    return read_lines(_raw(Path(path)))


def aliases(raw: list[dict]) -> dict[str, str]:
    """{line hash: the id that line's test (or its event's "of") is read as}: the aliases merge lines record when
    two branches logged the same id (anora.analysis.merge); a later merge line's alias wins. {} for a log never
    merged."""
    out: dict[str, str] = {}
    for o in raw:
        if o.get("type") == "event" and o.get("event") == "merge":
            out.update(o.get("aliases") or {})
    return out


def along(raw: list[dict], step, start=None) -> list:
    """step folded over a log's lines as stored, each line's state carried along its own ancestry (its prev, a
    merge line's two parents) rather than line order: in a merged log a line of theirs does not see what only ours
    logged before it (a plan seal, an open round). The state after each line, step(the state before it, the line);
    before a merge line, its first parent's state, or its second's when the first's is still the base's. A log
    never merged is folded in line order."""
    after: dict = {}
    out, state = [], start
    for o in raw:
        if o.get("type") == "event" and o.get("event") == "merge":
            a, b = (after.get(h, start) for h in [*(o.get("parents") or []), None, None][:2])
            state = b if a == after.get(o.get("base"), start) else a
        elif o.get("prev") in after:
            state = after[o["prev"]]
        elif o.get("prev") == ZERO:                     # a header: nothing before it
            state = start
        state = step(state, o)
        if o.get("hash"):
            after[o["hash"]] = state
        out.append(state)
    return out


def read_lines(raw: list[dict]) -> list[dict]:
    """read_log of a log's lines as stored (_raw's list), each test under its alias when a merge gave it one
    (its logged id kept as "aliasOf")."""
    if not _is_v2(raw):
        return [_decode(e) for e in raw]
    views: list[dict] = []
    by_id: dict = {}
    alias = aliases(raw)
    for o in raw[1:]:  # raw[0] is the header
        if o.get("type") == "test":
            v = _decode({k: x for k, x in o.items() if k not in _LINE_ONLY})
            if o.get("hash") in alias:
                v = {**v, "id": alias[o["hash"]], "aliasOf": v.get("id")}
            views.append(v)
            by_id[json.dumps(v.get("id"))] = v          # 1 and "1" are different ids
        elif o.get("type") == "event" and o.get("event") == "hide":
            hit = by_id.get(json.dumps(alias.get(o.get("hash"), o.get("of"))))
            if hit is not None and o.get("hidden"):
                hit["cleared"] = True
            elif hit is not None:
                hit.pop("cleared", None)
    return views


def parse_id(text):
    """A test id from a URL or the command line: an int for a v1 id ("12"), the string for
    "<author>-<n>", None for anything else (so an id is always safe in a file name)."""
    if isinstance(text, int) and not isinstance(text, bool):
        return text
    s = str(text)
    return None if not _ID.fullmatch(s) else int(s) if s.isdigit() else s


def log_bh(project_dir) -> dict:
    """Benjamini-Hochberg across every explanatory-variable hypothesis in the log: {m, runs, hidden,
    adjusted: {hyp_key: adjusted p}} (anora.stats.run.bh)."""
    return bh(read_log(project_dir))


def log_adjust(project_dir, method: str) -> dict:
    """Holm, Bonferroni or Benjamini-Yekutieli over the Benjamini-Hochberg family (each distinct explanatory-
    variable hypothesis once, at its first run's headline p; anora.stats.multiplicity): {method, name, m, adjusted:
    {test id: [adjusted p per term, None for a term that is not explanatory]}}. Computed on demand, not logged.
    ValueError for an unknown method."""
    from anora.stats.multiplicity import METHODS, adjust
    from anora.stats.run import _truthy, head_p, hyp_key
    if method not in METHODS:
        raise ValueError(f"method: one of {', '.join(METHODS)}")
    log = read_log(project_dir)
    first: dict[str, float] = {}
    for e in log:
        if not _truthy(e.get("error")):
            for t in e["terms"]:
                if t["role"] == "x" and head_p(t) is not None:
                    # A hypothesis run again counts once, at its first p, as in Benjamini-Hochberg.
                    first.setdefault(hyp_key(e, t), head_p(t))
    a = dict(zip(first, adjust(list(first.values()), method), strict=True))
    return {"method": method, "name": METHODS[method], "m": len(first),
            "adjusted": {str(e["id"]): [a.get(hyp_key(e, t)) if t["role"] == "x" else None for t in e["terms"]]
                         for e in log if not _truthy(e.get("error"))}}


def data_id_full(project_dir, keys) -> str:
    """The id of the data a run used: a hash of the recipes of the layers it read (each recipe pins
    its source file's SHA-256, so the sources are in it), line endings normalised so macOS and
    Windows agree. 64 hex digits; data_id is its first 14, as the viewer's."""
    root = Path(project_dir)
    h = hashlib.sha256()
    for k in sorted(set(keys)):
        # The name goes in too: a layer without a recipe still counts, and recipes cannot run together.
        h.update(f"recipe {k}\n".encode())
        r = root / "recipes" / f"{k}.toml"
        if r.is_file():
            h.update(r.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def data_id(project_dir, keys) -> str:
    """The short (14 hex) data id the viewer shows: data_id_full's prefix."""
    return data_id_full(project_dir, keys)[:14]


def _next_id(log: list[dict], who: str, prefix: str | None = None) -> str:
    """"<prefix>-<n>" (prefix: who, or who's initials, anora.author.prefix), n one more than the highest of who's
    ids with that prefix or by who (another author's ids never count; with no initials, today's ids exactly)."""
    pre = (prefix or who) + "-"
    n = [int(i[len(pre):]) if i.startswith(pre) and i[len(pre):].isdigit() else int(i.rsplit("-", 1)[1]) for e in log
         if isinstance(i := e.get("id"), str) and (i.startswith(pre) and i[len(pre):].isdigit()
                                                  or e.get("by") == who and i.rsplit("-", 1)[-1].isdigit())]
    return f"{pre}{max(n, default=0) + 1}"


def units_path(project_dir, id_) -> Path:
    """analyses/units/<id>.json, where write_units saves a run's per-unit values."""
    return Path(project_dir) / UNITS / f"{id_}.json"


def write_units(project_dir, id_, ctx: Context, unit: str, hidden: dict) -> dict:
    """Save one run's per-unit values (run_spec's hidden arrays, by unit id) as
    analyses/units/<id>.json, for the residual map and the residuals-against-fitted plot."""
    ids = ctx.tables[unit].ids
    # hidden["idx"] are the table rows the fit used, in the order of y, fitted and resid.
    out = {"id": id_, "unit": unit, "ids": [ids[int(f)] for f in hidden["idx"]],
           "y": hidden["y"], "fitted": hidden["fitted"], "resid": hidden["resid"]}
    p = units_path(project_dir, id_)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(_plain(out), separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8",
                 newline="\n")
    return out


def run_and_log(project_dir, ctx: Context, spec: dict, now: str | None = None, maup_of=None,
                info: dict | None = None, via: str | None = None) -> dict:
    """Validate and run a specification at its unit and append the entry to the log, its per-unit
    values to analyses/units/<id>.json. maup_of: the id of the test this re-runs at another
    unit; info: the entry's ctx (how the run came about); via: "ai:<provider>/<model>" for a test an AI ran.

    Returns {"refused": message} for a specification valid_spec refuses (nothing is logged), else
    the logged entry (which holds "error" when the run itself failed, as the viewer logs it).
    """
    msg = valid_spec(ctx, spec)
    if msg is not None:
        return {"refused": msg}
    # A re-run at another unit skips the correlations and the fragility refits, as the viewer's record. Where the
    # boundaries may not travel the result names units by id (decision 16, anora.analysis.unit_names).
    from anora.analysis import unit_names
    run_ctx = ctx if unit_names.travel(project_dir) else unit_names.ids_context(ctx)
    res = run_spec(run_ctx, spec, spec["unit"], maup_of is None)
    used = [v["key"] for v in [spec["y"], *spec["x"], *spec["c"]]] + list(spec.get("composite") or [])
    if spec.get("exposure"):
        used.append(spec["exposure"])
    full = data_id_full(project_dir, [ctx.variables[k].layer or k for k in used if k != "composite"])
    ts = now or _now()
    who = author(project_dir)
    with writing(project_dir):  # the next id and its append in one step, so no other writer takes the same id
        log = read_log(project_dir)
        e = {**entry_of(spec, res, _next_id(log, who, prefix(log, who)), ts, full[:14], maup_of, info),
             "dataIdFull": full, "by": who, **({"via": via} if via else {})}
        append(project_dir, e)
    if "_" in res:
        write_units(project_dir, e["id"], ctx, spec["unit"], res["_"])
    from anora.workbench.conjecture import logged
    logged(project_dir, ctx, e)         # code/conjectures/<id>, once the project has a code language
    return e


class RepairRefused(ValueError):
    """`anora log repair` found damage it does not mend: an edited line, or one before the last."""


def repair(project_dir) -> dict:
    """Move a torn last line (a crash mid-write: no hash, often no closing brace) to analyses/log.torn-<date>.jsonl
    (log.torn-<date>-2.jsonl, ... when that exists) and cut it from the log, every line before it kept byte for byte
    (PLAN_1_0 LOG-REPAIR). {moved: the file or None when the chain is intact, lines: the lines kept, torn: bytes
    moved}. RepairRefused, nothing moved, when a line before the last does not verify or the last is whole but does
    not verify (edited, not torn): those are restored from the last commit."""
    from anora.analysis.verify_log import _SEALED, check
    path = Path(project_dir) / LOG
    with writing(project_dir):
        data = path.read_bytes() if path.is_file() else b""
        rows = data.split(b"\n")
        last = max((i for i, r in enumerate(rows) if r.strip()), default=None)
        if last is None:
            return {"moved": None, "lines": 0, "torn": 0}
        head = [r.decode("utf-8") for r in rows[:last]]
        tail = rows[last].rstrip(b"\r").decode("utf-8", errors="replace")
        n = sum(1 for r in head if r.strip())
        fix = ("anora log repair moves only a torn last line: restore the log from the last commit (`git checkout -- "
               f"{LOG.as_posix()}`), then merge again with the driver")
        if n:
            ok, out = check(head)
            if not ok:
                raise RepairRefused(f"the log is {out[0]}, before its last line; {fix}")
        whole = _SEALED.fullmatch(tail) is not None
        if whole:
            ok, out = check([*head, tail])
            if ok:
                return {"moved": None, "lines": n + 1, "torn": 0}
            raise RepairRefused(f"line {last + 1}, the last, is a whole line that does not verify "
                                f"({out[0].split(': ', 1)[-1]}): it was edited, not torn; {fix}")
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        dest, k = path.with_name(f"log.torn-{day}.jsonl"), 1
        while dest.exists():
            k += 1
            dest = path.with_name(f"log.torn-{day}-{k}.jsonl")
        with dest.open("xb") as f:          # the torn bytes kept first, then cut from the log
            f.write(rows[last].rstrip(b"\r") + b"\n")
            f.flush()
            os.fsync(f.fileno())
        keep = sum(len(r) + 1 for r in rows[:last])
        with path.open("r+b") as f:
            f.truncate(keep)
    return {"moved": dest, "lines": n, "torn": len(rows[last].rstrip(b"\r"))}
