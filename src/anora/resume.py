"""Checkpoints and Resume for Anora's long jobs (PLAN_1_0 RESUME; Rauf, 27 December 2026: "an auto resume button and
checkpoints for limits"). docs/findings/resume_2026-12.md maps every job and what can stop it; docs/SPEC_LAUNCHER.md
("Checkpoints and Resume") holds the Calls.

A limit is what stops a job without anything being wrong with it: an HTTP 429 or 408 (with or without Retry-After),
the network dropping, or the server stopping under it. An exception that carries `limit` ({"why": "rate" | "network",
"wait": seconds or None, "status": the HTTP status or None}), itself or anywhere in its chain of causes, is one
(anora.fetch.Limited, anora.ai.providers.ProviderError); everything else, a refusal (any other 4xx), a hash that does
not match or a failed check, is a failure, never resumed.

A checkpoint is one folder per job holding checkpoint.json:

    {"v": 1, "id", "kind", "args": what the job needs to start again, "steps": the finished steps in order,
     "splittable": false when the job starts again from its beginning, "state": "running" | "stopped",
     "why": "rate" | "network" | "stopped" | null, "error": one sentence or null, "created", "updated"}

A project's jobs keep theirs under the project's build/jobs/<job id>/; the start screen's under the settings folder's
jobs/<job id>/ (anora.ai.settings.folder()), because its jobs may have no project yet. A finished, cancelled or failed
job's folder is removed; one stopped by a limit or by the server stopping stays until it is resumed or discarded, and
Anora never removes it by itself. Discard removes that folder only.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

AUTO_TRIES = 3           # automatic resumes of one job after limits that say when they end; then Resume by hand
NETWORK_WAIT_S = 30      # a dropped network says nothing about when it is back: tried again after this long
MAX_WAIT_S = 600         # a Retry-After longer than ten minutes is not waited for: the job stops with Resume
JOBS = Path("build") / "jobs"
FILE = "checkpoint.json"
VERSION = 1


def _now() -> str:
    """The current UTC time to the second, ISO 8601 with Z."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def limit_of(e: BaseException | None) -> dict | None:
    """The limit an exception or one of its causes carries, or None when it is not one."""
    seen = set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        lim = getattr(e, "limit", None)
        if isinstance(lim, dict):
            return lim
        e = e.__cause__ or e.__context__
    return None


def retry_after(value) -> float | None:
    """Seconds to wait from a Retry-After header: a number of seconds or an HTTP date; None when absent or unread."""
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return float(text)
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def waits(lim: dict | None) -> bool:
    """A limit the job may wait out by itself: it says when it ends, and not later than MAX_WAIT_S."""
    return lim is not None and lim.get("wait") is not None and float(lim["wait"]) <= MAX_WAIT_S


def settings_jobs() -> Path:
    """The start screen's checkpoints: jobs/ in the settings folder."""
    from anora.ai.settings import folder
    return folder() / "jobs"


def _write(path: Path, obj: dict) -> None:
    """obj as JSON at path, whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class Checkpoint:
    """One job's checkpoint folder (see the module's docstring)."""

    def __init__(self, folder: Path):
        """The checkpoint in folder (read lazily)."""
        self.folder = Path(folder)
        self.path = self.folder / FILE

    @classmethod
    def new(cls, base: Path, job_id: str, kind: str, args: dict, splittable: bool) -> Checkpoint:
        """A new checkpoint for job job_id under base (a project's build/jobs or the settings folder's jobs)."""
        cp = cls(Path(base) / job_id)
        now = _now()
        _write(cp.path, {"v": VERSION, "id": job_id, "kind": kind, "args": args, "steps": [], "splittable": splittable,
                         "state": "running", "why": None, "error": None, "created": now, "updated": now})
        return cp

    @property
    def id(self) -> str:
        """The job's id (the folder's name)."""
        return self.folder.name

    def read(self) -> dict:
        """checkpoint.json as written; {} when it is gone."""
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _update(self, **kw) -> None:
        """Change fields and write it again (nothing when it was discarded)."""
        data = self.read()
        if data:
            _write(self.path, {**data, **kw, "updated": _now()})

    def done(self, step: str) -> None:
        """Record a finished step (once)."""
        data = self.read()
        if data and step not in data["steps"]:
            self._update(steps=[*data["steps"], step])

    def is_done(self, step: str) -> bool:
        """The step was finished before."""
        return step in self.read().get("steps", [])

    def running(self) -> None:
        """The job runs (again)."""
        self._update(state="running", why=None, error=None)

    def stopped(self, why: str, error: str | None) -> None:
        """The job stopped by a limit (why "rate" or "network") or by the server or the person (why "stopped")."""
        self._update(state="stopped", why=why, error=error)

    def discard(self) -> None:
        """Remove the checkpoint's folder, and nothing else."""
        shutil.rmtree(self.folder, ignore_errors=True)

    def finish(self) -> None:
        """The job is done: its folder removed, or only checkpoint.json when the job handed the folder on (handed_on:
        New study's step 1 holds the files it read there until they are let go, anora.server.study_steps)."""
        if getattr(self, "handed_on", False):
            self.path.unlink(missing_ok=True)
        else:
            self.discard()

    def view(self) -> dict:
        """What the page lists: the job's id, kind, steps done, why it stopped and whether it starts again from its
        beginning."""
        d = self.read()
        return {"id": d.get("id", self.id), "kind": d.get("kind"), "steps": d.get("steps", []),
                "splittable": bool(d.get("splittable")), "why": d.get("why") or "stopped", "error": d.get("error"),
                "created": d.get("created"), "updated": d.get("updated"), "args": d.get("args", {})}


def unfinished(base: Path, live=()) -> list[Checkpoint]:
    """The checkpoints under base whose job is not one running in this process (live: their ids), oldest first."""
    base = Path(base)
    found = [Checkpoint(p.parent) for p in sorted(base.glob(f"*/{FILE}"))] if base.is_dir() else []
    found = [c for c in found if c.read() and c.id not in set(live)]
    return sorted(found, key=lambda c: (c.read().get("created") or "", c.id))


def find(base: Path, job_id: str) -> Checkpoint | None:
    """The checkpoint of job job_id under base, or None (an id that is not a plain folder name is never looked up)."""
    if not job_id or not job_id.replace("-", "").isalnum():
        return None
    cp = Checkpoint(Path(base) / job_id)
    return cp if cp.read() else None
