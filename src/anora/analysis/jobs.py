"""Background work for the server and `anora run`: a queue that runs one job at a time, the project's
statistics Context built once and rebuilt when its data changes, a log entry as the page shows it,
and running a logged test's generated code in Stata, R or Python on this machine.

    jobs = Jobs("runs"); job_id = jobs.submit("run", fn, *args); jobs.status(job_id)
    cache = ContextCache(project_dir); ctx, codebook = cache.get()     # a copy per call
    run_local(project_dir, ctx, entry, "r")                            # also saved in analyses/runs/

A composite specification writes into the Context (anora.stats.design.ensure_composite), so every
caller gets its own copy; the copy shares the column lists, which nothing writes into.
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import tomllib
import traceback
import uuid
import weakref
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from anora.analysis.context import load_layers, project_context
from anora.analysis.flags import flags
from anora.analysis.log import data_id, data_layers, parse_id, plain, read_log, used_keys
from anora.codegen import runlocal
from anora.codegen.runlocal import RunError
from anora.external import find_rscript, find_stata
from anora.stats.context import Context
from anora.stats.design import ensure_composite, term_name
from anora.stats.run import hyp_key

TIMEOUT = runlocal.TIMEOUT          # 300 s, the owner's limit for a run in Stata, R or Python
RUNS = Path("analyses") / "runs"
LANGS = ("stata", "r", "python")
LANG_NAME = {"stata": "Stata", "r": "R", "python": "Python"}


# ---- the queue -----------------------------------------------------------------------------------

# Every live queue, so status() finds a job whichever queue took it; weak, so a dropped queue is freed.
_QUEUES: weakref.WeakSet = weakref.WeakSet()


class Jobs:
    """One worker: jobs run in the order submitted, one at a time. A job's status is kept in memory
    for as long as the server runs, and any queue's status() finds it, so the page polls one URL."""
    # shortcut: a finished job's record (and its result) is never freed; drop old ones if a server ever runs for weeks.

    def __init__(self, name: str):
        """One worker thread, so the queue's jobs run one at a time; the queue is registered for status()."""
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"anora-{name}")
        self._lock = threading.Lock()
        self._jobs: dict[str, dict] = {}
        _QUEUES.add(self)

    def _set(self, job_id: str, **kw) -> None:
        """Update one job's record under the lock (the worker writes while the page reads)."""
        with self._lock:
            self._jobs[job_id].update(kw)

    def submit(self, kind: str, fn, *args) -> str:
        """Queue fn(*args) and return the job's id; its return value becomes the job's result."""
        job_id = uuid.uuid4().hex[:16]
        with self._lock:
            self._jobs[job_id] = {"id": job_id, "kind": kind, "state": "queued", "result": None, "error": None,
                                  "submitted": time.time(), "started": None, "finished": None}

        def work():
            """Run the job on the worker thread, recording its state, result or error."""
            self._set(job_id, state="running", started=time.time())
            try:
                res = fn(*args)
            except Exception as e:  # noqa: BLE001 - whatever stops a job is its answer to the page
                traceback.print_exc(file=sys.stderr)
                self._set(job_id, state="failed", error=str(e) or type(e).__name__, finished=time.time())
            else:
                self._set(job_id, state="done", result=res, finished=time.time())

        self._pool.submit(work)
        return job_id

    def status(self, job_id: str) -> dict | None:
        """A copy of the job's record with seconds run and jobs ahead of it, from any queue; None if unknown."""
        if job_id not in self._jobs:
            other = next((q for q in list(_QUEUES) if job_id in q._jobs), None)
            return None if other is None else other.status(job_id)
        with self._lock:
            j = self._jobs.get(job_id)
            if j is None:
                return None
            ahead = sum(1 for x in self._jobs.values() if x["state"] == "queued" and x["submitted"] < j["submitted"])
            j = dict(j)
        end = j["finished"] or time.time()
        j["seconds"] = None if j["started"] is None else round(end - j["started"], 1)
        # A queued job also waits for the one running now.
        j["ahead"] = ahead + (1 if j["state"] == "queued" and self._running() else 0)
        return j

    def _running(self) -> bool:
        """A job of this queue is running now."""
        with self._lock:
            return any(x["state"] == "running" for x in self._jobs.values())

    def shutdown(self) -> None:
        """Stop the worker without waiting; jobs not yet started are dropped."""
        self._pool.shutdown(wait=False, cancel_futures=True)


# ---- the project's Context -----------------------------------------------------------------------

def settings(project_dir) -> dict:
    """anora.toml's analysis settings: [levels] keys and [analysis] fragility_unit (both optional)."""
    path = Path(project_dir) / "anora.toml"
    data = tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    fu = (data.get("analysis") or {}).get("fragility_unit")
    return {"level_keys": (data.get("levels") or {}).get("keys"), "fragility_unit": None if fu is None else str(fu)}


def signature(root: Path) -> tuple:
    """What the Context is built from, by name, size and time: anora.toml, the frame, the layers and
    the recipes."""
    paths = [root / "anora.toml", root / "build" / "frame" / "frame.json", root / "build" / "frame" / "units.parquet",
             *sorted((root / "build" / "layers").glob("*.parquet")), *sorted((root / "recipes").glob("*.toml"))]
    out = []
    for p in paths:
        try:
            st = p.stat()
        except OSError:
            continue  # a missing file is simply absent from the signature, so its appearing differs too
        out.append((p.relative_to(root).as_posix(), st.st_size, st.st_mtime_ns))
    return tuple(out)


def copy_context(ctx: Context) -> Context:
    """A Context whose variables and column dicts can be written without touching ctx."""
    return replace(ctx, variables=dict(ctx.variables),
                   tables={k: replace(t, columns=dict(t.columns)) for k, t in ctx.tables.items()})


class _Built:
    """A project's built Context, shared by every ContextCache of that folder while one exists."""

    def __init__(self):
        """An empty slot: nothing built yet, so no signature, Context or codebook."""
        self.lock = threading.Lock()
        self.sig: tuple | None = None
        self.ctx: Context | None = None
        self.codebook: dict[str, dict] = {}


# {resolved project folder: _Built}; an entry lives while some ContextCache of that folder holds it.
_BUILT: weakref.WeakValueDictionary = weakref.WeakValueDictionary()
_BUILT_LOCK = threading.Lock()


class ContextCache:
    """The project's Context and codebook, built on first use and again whenever anora.toml, the
    frame, a layer or a recipe changes. get() returns a copy each time. Caches of one folder share
    the build, so the server's route modules hold one Context between them."""

    def __init__(self, project_dir):
        """Share the slot of this folder (by its resolved path) with every other ContextCache of it, making
        one when none exists."""
        self.root = Path(project_dir)
        with _BUILT_LOCK:
            key = self.root.resolve()
            self._b = _BUILT.get(key)
            if self._b is None:
                self._b = _BUILT[key] = _Built()

    def get(self) -> tuple[Context, dict[str, dict]]:
        """(a copy of the Context, the codebook), rebuilt first when the project's files changed."""
        b = self._b
        with b.lock:
            sig = signature(self.root)
            if b.ctx is None or sig != b.sig:
                s = settings(self.root)
                layers, codebook = load_layers(self.root)
                b.ctx = project_context(self.root / "build" / "frame", layers, codebook, s["level_keys"],
                                        fragility_unit=s["fragility_unit"])
                b.codebook, b.sig = codebook, sig
            return copy_context(b.ctx), b.codebook


# ---- a log entry as the page shows it ------------------------------------------------------------

def current_data_id(project_dir, ctx: Context, spec: dict) -> str | None:
    """The data id the specification would run on now (as run_and_log computes it), or None when one
    of its variables is no longer in the project."""
    layers = data_layers(ctx, spec)
    return None if layers is None else data_id(project_dir, layers)


class Stale(ValueError):
    """A logged test that did not run, or whose data changed since it ran: a refit of it, its code or a run of that
    code would not be the logged test."""


def find_test(project_dir, id_) -> dict:
    """The logged entry with test id id_ ("rauf-3", or a v1 log's 12), its events folded in; KeyError when the log
    has none."""
    key = parse_id(id_)
    e = None if key is None else next((x for x in read_log(project_dir) if x.get("id") == key), None)
    if e is None:
        raise KeyError(f"no test #{id_} in the log")
    return e


def logged_test(project_dir, ctx: Context, id_) -> dict:
    """find_test's entry, Stale when the test did not run or its data changed since (dataId hashes the recipes of the
    layers it read)."""
    e = find_test(project_dir, id_)
    if e.get("error"):
        raise Stale(f"test #{id_} did not run ({e['error']}), so it has no code or refit")
    if current_data_id(project_dir, ctx, e["spec"]) != e.get("dataId"):
        raise Stale(f"the data changed since test #{id_} was run; run it again first")
    return e


def read_runs(project_dir, id_) -> dict[str, dict]:
    """The saved runs of one entry in Stata, R or Python: {lang: result}."""
    out = {}
    for lang in LANGS:
        p = Path(project_dir) / RUNS / f"{id_}_{lang}.json"
        if p.is_file():
            out[lang] = json.loads(p.read_text(encoding="utf-8"))
    return out


def entry_view(project_dir, ctx: Context, codebook: dict, e: dict, adjusted: dict) -> dict:
    """The entry with what the page needs to show it: each term's name, each explanatory variable's
    Benjamini-Hochberg-adjusted headline p, the codebook's caveats on the variables used, whether
    the data changed since the run (stale), the saved runs in Stata, R or Python, the verdict's
    warnings (anora.analysis.flags) and the correlations with each term's name."""
    v = {**e, "runs": read_runs(project_dir, e["id"])}
    s = e["spec"]
    v["stale"] = current_data_id(project_dir, ctx, s) != e.get("dataId")
    v["y_name"] = term_name(ctx, s["y"]["key"], s["y"]["tf"])
    v["caveats"] = [{"key": k, "label": ctx.label(k), "caveat": str(codebook[k]["caveat"]).strip()}
                    for k in dict.fromkeys(used_keys(s)) if str((codebook.get(k) or {}).get("caveat") or "").strip()]
    if e.get("error"):
        return v
    v["names"] = ["(intercept)" if t["role"] == "const" else term_name(ctx, t["key"], t["tf"]) for t in e["terms"]]
    v["bh"] = [adjusted.get(hyp_key(e, t)) if t["role"] == "x" else None for t in e["terms"]]
    v["flags"] = flags(e, ctx, codebook)
    # The outcome with each regressor (viewer 5119-5136), named, with how its p-values were found.
    v["corr"] = [{**c, "name": term_name(ctx, c["key"], c["tf"])} for c in e.get("corr") or []]
    v["corr_note"] = (f"p-values from {s['perms']:,} permutations of the outcome (seed {s['seed']}), two-sided, on "
                      f"the same {e['n']} {ctx.unitn.get(e['unit'], e['unit'])} and transforms as the regression. "
                      "Permutation treats the units as exchangeable, so it shares the regression's blindness to "
                      "spatial correlation.")
    return v


# ---- running the generated code ------------------------------------------------------------------

def _labels(ctx: Context, entry: dict) -> dict[str, str]:
    """{constant, x1.., c1..: the term's name}, in the order runlocal.want names them."""
    seen: dict[str, int] = {}
    out = {}
    for t in entry["terms"]:
        if t["role"] == "const":
            out["constant"] = "(intercept)"
            continue
        seen[t["role"]] = seen.get(t["role"], 0) + 1
        out[f"{t['role']}{seen[t['role']]}"] = term_name(ctx, t["key"], t["tf"])
    return out


def program(lang: str) -> str | None:
    """The Stata or Rscript found on this machine (None when none is), or this Python for python."""
    p = {"stata": find_stata, "r": find_rscript}.get(lang, lambda: Path(sys.executable))()
    return None if p is None else str(p)


def run_local(project_dir, ctx: Context, entry: dict, lang: str, timeout: float = TIMEOUT) -> dict:
    """Run the entry's generated code in Stata, R or Python, compare what it prints with the entry
    (runlocal.compare, relative 1e-6), save the result as analyses/runs/<id>_<lang>.json and return it.
    A run that fails (a missing program or package, an error, the time limit) is a result too."""
    if lang not in LANGS:
        raise ValueError(f"unknown language {lang!r}; one of {', '.join(LANGS)}")
    s = entry["spec"]
    if s.get("composite"):  # the generated code reads the composite column, so ctx must hold it
        ensure_composite(ctx, s["composite"], s["unit"])
    fn = {"stata": runlocal.run_stata, "r": runlocal.run_r, "python": runlocal.run_python}[lang]
    out: dict = {"id": entry["id"], "lang": lang, "program": program(lang),
                 "ran": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
                 "tolerance": runlocal.REL}
    t0 = time.perf_counter()
    # A file still held open in tmp (Windows) must not turn a finished run into an error.
    with tempfile.TemporaryDirectory(prefix="anora-run-", ignore_cleanup_errors=True) as tmp:
        try:
            got = fn(entry, ctx, tmp, timeout=timeout)
        except RunError as e:
            out.update(ok=False, error=str(e).splitlines()[0], log_tail=e.log_tail,
                       seconds=round(time.perf_counter() - t0, 1))
        else:
            cmp = runlocal.compare(entry, got)
            _, want = runlocal.want(entry)
            labels = _labels(ctx, entry)
            rows = []
            for nm, (wb, wse) in want.items():
                gb, gse = got["terms"].get(nm, (None, None))
                rows.append({"name": nm, "label": labels.get(nm, nm), "b": wb, "se": wse, "got_b": gb, "got_se": gse,
                             "rel_b": None if gb is None else runlocal.rel(gb, wb),
                             "rel_se": None if gse is None else runlocal.rel(gse, wse)})
            out.update(ok=cmp["ok"], worst=cmp["worst"], problems=cmp["problems"], n=got["n"], want_n=entry["n"],
                       terms=rows, log_tail=got["log_tail"], seconds=round(got["seconds"], 1))
    path = Path(project_dir) / RUNS / f"{entry['id']}_{lang}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plain(out), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return out
