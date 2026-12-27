"""Background work for the server and `anora run`: a queue that runs one job at a time, the project's
statistics Context built once and rebuilt when its data changes, a log entry as the page shows it,
and running a logged test's generated code in Stata, R or Python on this machine.

    jobs = Jobs("runs"); job_id = jobs.submit("run", fn, *args); jobs.status(job_id)
    job_id = jobs.submit("fetch", fn, *args, handle=True)   # fn(handle, *args): handle.progress(...) shown by
    jobs.cancel(job_id)                                      # status(); once cancelled, handle.check() stops it
    jobs.stop(job_id); jobs.resume(job_id)                   # stopped with its checkpoint kept, and continued
    cache = ContextCache(project_dir); ctx, codebook = cache.get()     # a copy per call
    run_local(project_dir, ctx, entry, "r")                            # also saved in analyses/runs/

A job stopped by a limit (anora.resume.limit_of: a 429, the network) waits and runs again by itself when the limit
says when it ends, at most resume.AUTO_TRIES times (state "waiting", resume_at: when), else it is "stopped" with
Resume; one the server stops (stop_all) or the person stops is "stopped" too. A job given a checkpoint
(anora.resume.Checkpoint) has it removed once it is done, cancelled or failed, and kept while it is stopped.

A composite specification writes into the Context (anora.stats.design.ensure_composite), so every
caller gets its own copy; the copy shares the column lists, which nothing writes into.
"""
from __future__ import annotations

import json
import platform
import re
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

from anora import applog, resume
from anora.analysis.context import load_layers, project_context
from anora.analysis.flags import care_order, flags
from anora.analysis.log import _plain, append_event, data_id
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


class Cancelled(Exception):
    """A job stopped because the person cancelled it (Jobs.cancel): raised by Handle.check inside the job."""


class Stopped(Cancelled):
    """A job stopped by the server stopping or by Stop (Jobs.stop): it keeps its checkpoint and may be resumed."""

    keeps_partial = True        # a download stopped mid-file keeps its .part (anora.fetch)


def _first(e: BaseException) -> str:
    """An exception's first line, or its type's name."""
    text = str(e).strip()
    return text.splitlines()[0] if text else type(e).__name__


class Handle:
    """What a job submitted with handle=True is given first: progress() records where it is (status() shows it) and
    check() raises Cancelled once Jobs.cancel was called, so a job stops at its next check: a download between two
    chunks (anora.fetch.on_chunk), a frame build between its steps (PLAN_1_0 0.2: fetch and frame build as
    cancellable jobs)."""

    def __init__(self, jobs: Jobs, job_id: str):
        """The handle of one job of one queue."""
        self._jobs, self.id = jobs, job_id

    @property
    def cancelled(self) -> bool:
        """Jobs.cancel or Jobs.stop was called for this job."""
        with self._jobs._lock:
            j = self._jobs._jobs[self.id]
            return bool(j["cancel"] or j["stop"])

    @property
    def checkpoint(self) -> resume.Checkpoint | None:
        """The job's checkpoint, when it was given one."""
        return self._jobs._work[self.id][4]

    def check(self) -> None:
        """Raise Stopped when the job was stopped, Cancelled when it was cancelled; otherwise nothing."""
        with self._jobs._lock:
            j = self._jobs._jobs[self.id]
            stop, cancel = j["stop"], j["cancel"]
        if stop:
            raise Stopped("stopped")
        if cancel:
            raise Cancelled("cancelled")

    def progress(self, step: str, text: str, done: float | None = None, total: float | None = None) -> None:
        """Record the step (a short name), what it is doing in words, and done of total when they are known; then
        check()."""
        self._jobs._set(self.id, progress={"step": step, "text": text, "done": done, "total": total})
        self.check()


class Jobs:
    """One worker: jobs run in the order submitted, one at a time. A job's status is kept in memory
    for as long as the server runs, and any queue's status() finds it, so the page polls one URL."""

    def __init__(self, name: str):
        """One worker thread, so the queue's jobs run one at a time; the queue is registered for status()."""
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"anora-{name}")
        self._lock = threading.Lock()
        self._jobs: dict[str, dict] = {}
        self._work: dict[str, tuple] = {}          # id -> (kind, fn, args, handle, checkpoint), to run it again
        self._gen: dict[str, int] = {}             # id -> its latest run (resume adds one): an older run stops
        self._closed = False
        _QUEUES.add(self)

    def _set(self, job_id: str, **kw) -> None:
        """Update one job's record under the lock (the worker writes while the page reads)."""
        with self._lock:
            self._jobs[job_id].update(kw)

    def submit(self, kind: str, fn, *args, handle: bool = False, checkpoint: resume.Checkpoint | None = None,
               job_id: str | None = None) -> str:
        """Queue fn(*args) and return the job's id; its return value becomes the job's result. With handle, fn is
        called as fn(Handle, *args), and may be cancelled (Jobs.cancel), stopped (Jobs.stop) and wait out a limit by
        itself. checkpoint: kept while the job is stopped, removed once it ends otherwise; job_id: the id to use
        (a checkpoint's, when a job is started again after a restart)."""
        job_id = job_id or uuid.uuid4().hex[:16]
        with self._lock:
            self._jobs[job_id] = {"id": job_id, "kind": kind, "state": "queued", "result": None, "error": None,
                                  "submitted": time.time(), "started": None, "finished": None, "progress": None,
                                  "cancel": False, "stop": False, "resume_at": None, "limit": None, "tries": 0,
                                  "resumable": False, "restarts": not (checkpoint and checkpoint.read().get("splittable"))}
            self._work[job_id] = (kind, fn, args, handle, checkpoint)
            self._gen[job_id] = gen = self._gen.get(job_id, -1) + 1
        self._pool.submit(self._run, job_id, gen)
        return job_id

    def _run(self, job_id: str, gen: int = 0) -> None:
        """Run the job on the worker thread, recording its state, result or error; a limit that says when it ends
        is waited out and the job run again, at most resume.AUTO_TRIES times. gen: the run submitted; one that a
        resume has replaced, or a job that ended while it waited its turn, does nothing."""
        kind, fn, args, handle, cp = self._work[job_id]
        with self._lock:
            if self._gen[job_id] != gen or self._jobs[job_id]["state"] != "queued":
                return
            self._jobs[job_id].update(state="running", started=time.time())
        if cp is not None:
            cp.running()
        while True:
            try:
                res = fn(Handle(self, job_id), *args) if handle else fn(*args)
            except Stopped:
                self._stopped(job_id, "stopped", "Stopped before it finished.")
                return
            except Cancelled:
                self._ended(job_id, state="cancelled")
                return
            except Exception as e:  # noqa: BLE001 - whatever stops a job is its answer to the page
                lim = resume.limit_of(e)
                if lim is None:
                    traceback.print_exc(file=sys.stderr)
                    applog.job_error(kind, e)
                    self._ended(job_id, state="failed", error=str(e) or type(e).__name__)
                    return
                with self._lock:
                    tries = self._jobs[job_id]["tries"]
                if not (handle and resume.waits(lim) and tries < resume.AUTO_TRIES):
                    self._stopped(job_id, lim["why"], _first(e), lim)
                    return
                self._set(job_id, state="waiting", tries=tries + 1, error=_first(e),
                          resume_at=time.time() + float(lim["wait"]), limit={**lim, "of": resume.AUTO_TRIES})
                if cp is not None:                  # the server may stop during the wait
                    cp.stopped(lim["why"], _first(e))
                if not self._wait(job_id, lim, gen):
                    return
                self._set(job_id, state="running", resume_at=None, error=None)
                if cp is not None:
                    cp.running()
            else:
                self._ended(job_id, state="done", result=res)
                return

    def _wait(self, job_id: str, lim: dict, gen: int = 0) -> bool:
        """Sleep until the job's resume_at; False (the job ended or stopped) when it is cancelled or stopped first,
        or stopped and resumed between two looks (the resumed run carries on, not this one)."""
        while True:
            with self._lock:
                j = self._jobs[job_id]
                cancel, stop, at = j["cancel"], j["stop"], j["resume_at"]
                if self._gen[job_id] != gen:
                    return False
            if cancel:
                self._ended(job_id, state="cancelled")
                return False
            if stop:
                if j["state"] != "stopped":
                    self._stopped(job_id, lim["why"], f"Stopped while waiting: {j['error']}", lim)
                return False
            if at is None:                          # stopped by Stop between two looks
                return False
            if time.time() >= at:
                return True
            time.sleep(min(0.1, max(0.0, at - time.time())))

    def _ended(self, job_id: str, **kw) -> None:
        """The job is done, cancelled or failed: its checkpoint removed, then its record (a status that says so finds
        no checkpoint)."""
        cp = self._work[job_id][4]
        if cp is not None:
            cp.finish() if kw.get("state") == "done" else cp.discard()
        self._set(job_id, finished=time.time(), resume_at=None, **kw)

    def _stopped(self, job_id: str, why: str, error: str, lim: dict | None = None) -> None:
        """The job stopped by a limit, the server or Stop: resumable, its checkpoint kept."""
        self._set(job_id, state="stopped", finished=time.time(), resume_at=None, error=error, resumable=True,
                  limit=None if lim is None else {**lim, "of": resume.AUTO_TRIES})
        cp = self._work[job_id][4]
        if cp is not None:
            cp.stopped(why, error)

    def stop(self, job_id: str) -> dict | None:
        """Stop a job and keep what it finished (its checkpoint): one waiting out a limit stops waiting, one queued
        never starts, one running stops at its next Handle.check. Its status, or None when this queue has no such
        job."""
        with self._lock:
            j = self._jobs.get(job_id)
            if j is None:
                return None
            j["stop"] = True
            state, lim, error = j["state"], j["limit"], j["error"]
        if state == "queued":
            self._stopped(job_id, "stopped", "Stopped before it started.")
        elif state == "waiting":                    # at once, so the page's Stop answers "stopped"
            self._stopped(job_id, lim["why"], f"Stopped while waiting: {error}", lim)
        return self.status(job_id)

    def stop_all(self) -> None:
        """Jobs.stop for every job of this queue not yet ended (when the server stops): each keeps its checkpoint."""
        with self._lock:
            ids = [i for i, j in self._jobs.items() if j["state"] in ("queued", "running", "waiting")]
        for i in ids:
            self.stop(i)

    def resume(self, job_id: str) -> dict | None:
        """Run a stopped job again under its id, from its checkpoint (a job that cannot be split starts again from
        its beginning). Its status; None when this queue has no such job; ValueError when it is not stopped."""
        with self._lock:
            j = self._jobs.get(job_id)
            if j is None:
                return None
            if j["state"] != "stopped":
                raise ValueError(f"Job {job_id} is {j['state']}; only a stopped job is resumed.")
            j.update(state="queued", cancel=False, stop=False, tries=0, error=None, limit=None, finished=None,
                     resumable=False, submitted=time.time())
            self._gen[job_id] = gen = self._gen[job_id] + 1
        self._pool.submit(self._run, job_id, gen)
        return self.status(job_id)

    def status(self, job_id: str) -> dict | None:
        """A copy of the job's record with seconds run, jobs ahead of it and seconds left to wait, from any queue; None
        if unknown."""
        if job_id not in self._jobs:
            have = sorted((q for q in list(_QUEUES) if job_id in q._jobs), key=lambda q: q._closed)
            other = have[0] if have else None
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
        # Seconds until a job waiting out a limit runs again: the page's countdown.
        j["wait"] = None if j["resume_at"] is None else max(0.0, round(j["resume_at"] - time.time(), 1))
        return j

    def cancel(self, job_id: str) -> dict | None:
        """Ask a job to stop and undo: one still queued (or stopped) never starts again; one running stops at its
        next Handle.check, one waiting out a limit at once (a job without a handle runs to its end). Its checkpoint
        is removed. Its status, or None when this queue has no such job."""
        with self._lock:
            j = self._jobs.get(job_id)
            if j is None:
                return None
            j["cancel"] = True
            ended = j["state"] in ("queued", "stopped")
        if ended:                                   # one stopped is not running: cancelling it discards it
            self._ended(job_id, state="cancelled")
        return self.status(job_id)

    def cancel_all(self) -> None:
        """Jobs.cancel for every job of this queue not yet ended (when the server stops)."""
        with self._lock:
            ids = [i for i, j in self._jobs.items() if j["state"] in ("queued", "running")]
        for i in ids:
            self.cancel(i)

    def _running(self) -> bool:
        """A job of this queue is running now (or holds the worker waiting out a limit)."""
        with self._lock:
            return any(x["state"] in ("running", "waiting") for x in self._jobs.values())

    def live(self) -> set[str]:
        """The ids of this queue's jobs not yet ended or stopped (their checkpoints are not unfinished ones)."""
        with self._lock:
            return {i for i, j in self._jobs.items() if j["state"] in ("queued", "running", "waiting")}

    def shutdown(self) -> None:
        """Stop the worker without waiting; jobs not yet started are dropped. status() in another queue finds this
        one's jobs only when no open queue has the id (a job resumed under its id in the next server is that one's)."""
        self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)


# ---- the project's Context -----------------------------------------------------------------------

def settings(project_dir) -> dict:
    """anora.toml's analysis settings: [levels] keys and [analysis] fragility_unit (both optional)."""
    path = Path(project_dir) / "anora.toml"
    data = tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    fu = (data.get("analysis") or {}).get("fragility_unit")
    return {"level_keys": (data.get("levels") or {}).get("keys"), "fragility_unit": None if fu is None else str(fu)}


def _signature(root: Path) -> tuple:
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
            sig = _signature(self.root)
            if b.ctx is None or sig != b.sig:
                s = settings(self.root)
                layers, codebook = load_layers(self.root)
                b.ctx = project_context(self.root / "build" / "frame", layers, codebook, s["level_keys"],
                                        fragility_unit=s["fragility_unit"])
                b.codebook, b.sig = codebook, sig
            return copy_context(b.ctx), b.codebook


# ---- a log entry as the page shows it ------------------------------------------------------------

def used_keys(spec: dict) -> list[str]:
    """The keys of the outcome, explanatory variables, controls and exposure of a specification."""
    keys = [v["key"] for v in [spec["y"], *spec["x"], *spec["c"]]]
    return keys + ([spec["exposure"]] if spec.get("exposure") else [])


def current_data_id(project_dir, ctx: Context, spec: dict) -> str | None:
    """The data id the specification would run on now (as run_and_log computes it), or None when one
    of its variables is no longer in the project."""
    keys = used_keys(spec) + list(spec.get("composite") or [])
    # "composite" names the index built from spec["composite"], whose components are in keys themselves.
    if any(k != "composite" and k not in ctx.variables for k in keys):
        return None
    return data_id(project_dir, [ctx.variables[k].layer or k for k in keys if k != "composite"])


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
    v["flags"] = care_order(flags(e, ctx, codebook))   # in "Read with care"'s order (decision 20)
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


PROGRAM_NAME = {"stata": "Stata", "r": "R", "python": "Python"}
_EDITION = re.compile(r"stata[-_]?(mp|se|be|ic)", re.IGNORECASE)      # stata-mp, StataSE-64.exe
_STATA_FOLDER = re.compile(r"Stata(?:Now)?(\d{2})", re.IGNORECASE)   # C:/Program Files/StataNow19


def program_info(lang: str, exe=None, printed: dict | None = None) -> dict | None:
    """What ran a test's code, without where it is installed: {"name", "version", "edition"} (PLAN_1_0 F10).
    Stata's version and edition come from what its run printed (runlocal.stata_banner), else the install folder's
    name and the executable's; R's from `Rscript --version`; Python's is this interpreter's. None when not found."""
    if lang == "python":
        return {"name": "Python", "version": platform.python_version(), "edition": None}
    if exe is None:
        return None
    printed = printed or {}
    if lang == "r":
        return {"name": "R", "version": runlocal.r_version(str(exe)), "edition": None}
    folder = next((m.group(1) for part in Path(exe).parts if (m := _STATA_FOLDER.fullmatch(part))), None)
    ed = _EDITION.search(Path(exe).name)
    return {"name": "Stata", "version": printed.get("version") or folder,
            "edition": printed.get("edition") or (ed.group(1).upper() if ed else None)}


def portable(text, *folders):
    """text with the run's own folders, this Python's prefix, the temporary folder and the home folder written as
    <run folder>, <python>, <tmp> and ~, so a run file names no path of this machine (PLAN_1_0 F10)."""
    if not isinstance(text, str) or not text:
        return text
    marks = {str(Path.home()): "~", tempfile.gettempdir(): "<tmp>", sys.prefix: "<python>"}
    for f in folders:
        marks.update({str(Path(f)): "<run folder>", str(Path(f).resolve()): "<run folder>"})
    for k in sorted((k for k in marks if len(k) > 1), key=len, reverse=True):  # the most specific first
        text = text.replace(k, marks[k])
    return text


def without_paths(run: dict) -> dict:
    """A saved run as the package carries it: a run file an older Anora wrote names the program by its path, which
    becomes its name (the version unknown); paths in its error and output are written portably."""
    out = dict(run)
    if not isinstance(out.get("program"), dict) and out.get("program") is not None:
        exe = str(out["program"])
        out["program"] = program_info(out.get("lang", ""), exe) if out.get("lang") == "stata" else {
            "name": PROGRAM_NAME.get(out.get("lang"), out.get("lang")), "version": None, "edition": None}
    for k in ("error", "log_tail"):
        if k in out:
            out[k] = portable(out[k])
    return out


def run_local(project_dir, ctx: Context, entry: dict, lang: str, timeout: float = TIMEOUT) -> dict:
    """Run the entry's generated code in Stata, R or Python, compare what it prints with the entry
    (runlocal.compare: relative 1e-6 or absolute 1e-12), save the result as analyses/runs/<id>_<lang>.json and
    return it.
    A run that fails (a missing program or package, an error, the time limit) is a result too."""
    if lang not in LANGS:
        raise ValueError(f"unknown language {lang!r}; one of {', '.join(LANGS)}")
    s = entry["spec"]
    if s.get("composite"):  # the generated code reads the composite column, so ctx must hold it
        ensure_composite(ctx, s["composite"], s["unit"])
    fn = {"stata": runlocal.run_stata, "r": runlocal.run_r, "python": runlocal.run_python}[lang]
    exe = program(lang)
    out: dict = {"id": entry["id"], "lang": lang, "program": program_info(lang, exe),
                 "ran": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
                 "tolerance": runlocal.REL}
    t0 = time.perf_counter()
    # A file still held open in tmp (Windows) must not turn a finished run into an error.
    with tempfile.TemporaryDirectory(prefix="anora-run-", ignore_cleanup_errors=True) as tmp:
        try:
            got = fn(entry, ctx, tmp, timeout=timeout)
        except RunError as e:
            out.update(ok=False, error=portable(str(e).splitlines()[0], tmp), log_tail=portable(e.log_tail, tmp),
                       seconds=round(time.perf_counter() - t0, 1))
        else:
            if lang == "stata" and got.get("program"):
                out["program"] = program_info(lang, exe, got["program"])
            cmp = runlocal.compare(entry, got, floor=runlocal.ABS)
            _, want = runlocal.want(entry)
            labels = _labels(ctx, entry)
            rows = []
            for nm, (wb, wse) in want.items():
                gb, gse = got["terms"].get(nm, (None, None))
                rows.append({"name": nm, "label": labels.get(nm, nm), "b": wb, "se": wse, "got_b": gb, "got_se": gse,
                             "rel_b": None if gb is None else runlocal.rel(gb, wb),
                             "rel_se": None if gse is None else runlocal.rel(gse, wse)})
            out.update(ok=cmp["ok"], worst=cmp["worst"], floor=cmp["floor"], problems=cmp["problems"], n=got["n"],
                       want_n=entry["n"],
                       terms=rows, log_tail=portable(got["log_tail"], tmp), seconds=round(got["seconds"], 1))
    path = Path(project_dir) / RUNS / f"{entry['id']}_{lang}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_plain(out), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    # Each rerun is chained (PLAN_1_0 F10): which test, in what, and whether it agreed.
    append_event(project_dir, {"event": "rerun", "of": entry["id"], "lang": lang,
                               "version": (out["program"] or {}).get("version"), "ok": out["ok"],
                               "worst": out.get("worst")})
    return out
