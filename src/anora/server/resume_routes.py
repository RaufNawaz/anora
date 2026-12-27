"""Checkpoints and Resume for a project's jobs (PLAN_1_0 RESUME; docs/SPEC_LAUNCHER.md, "Checkpoints and Resume"): a
test and a run of a test's code in Stata, R or Python keep a checkpoint under the project's build/jobs/<job id>/ while
they are queued or running (anora.resume), so a server stopped or killed under them leaves them listed when the
project is opened again, with Resume and Discard. Neither can be split: Resume starts the test or the run again from
its beginning, on the data as it is then, and the page says so.

Nothing a job records changes shape. A resumed test is logged once, as one uninterrupted is (one log line, the same
hash rules): before it runs again, the log is read past the entries its checkpoint counted, and a test of the same
specification logged since (the server stopped after the line was written and before the checkpoint went) is taken as
its result, never logged twice. A resumed run likewise counts the `rerun` events of its test and language.

    GET  /api/unfinished             {jobs: [{id, kind, steps, splittable, why, error, created, updated, args}]}
    POST /api/jobs/{id}/resume       {job: id}: started again under its id; 404 when there is no such checkpoint
    POST /api/jobs/{id}/discard      {discarded: id}: its checkpoint's folder removed, nothing else; 409 while it runs
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException

from anora import resume
from anora.analysis import jobs as jb
from anora.analysis.log import events, read_log


def _same(a, b) -> bool:
    """Two specifications as JSON writes them are the same."""
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def logged_since(root, spec: dict, entries_before: int) -> dict | None:
    """The test of this specification logged after the first entries_before entries, or None."""
    return next((e for e in read_log(root)[entries_before:] if _same(e.get("spec"), spec)), None)


def runs_logged(root, id_, lang: str) -> int:
    """How many `rerun` events the log holds for this test and language."""
    return sum(1 for e in events(root, "rerun") if str(e.get("of")) == str(id_) and e.get("lang") == lang)


def submit(queue: jb.Jobs, root, kind: str, fn, args: dict, job_id: str | None = None) -> str:
    """Queue fn() with a checkpoint under root's build/jobs/<id>/ holding args (what starts it again); job_id: the
    checkpoint's, when it is started again after a restart."""
    job_id = job_id or uuid.uuid4().hex[:16]
    base = Path(root) / resume.JOBS
    cp = resume.find(base, job_id) or resume.Checkpoint.new(base, job_id, kind, args, splittable=False)
    return queue.submit(kind, fn, checkpoint=cp, job_id=job_id)


def add_resume_routes(app: FastAPI, root, queues: list[jb.Jobs], starters: dict) -> None:
    """The routes of the module's docstring. starters: {kind: start(args, job_id) -> job id}, kind "test" or "run"
    (a run's kind is run:<lang>)."""
    base = Path(root) / resume.JOBS

    def live() -> set[str]:
        """The ids of the jobs queued or running in this server."""
        return set().union(*(q.live() for q in queues))

    @app.get("/api/unfinished")
    def unfinished():
        """The tests and runs a stopped server left, oldest first."""
        return {"jobs": [c.view() for c in resume.unfinished(base, live=live())]}

    @app.post("/api/jobs/{job_id}/resume")
    def resume_(job_id: str):
        """Start the job again from its checkpoint (from its beginning: neither a test nor a run can be split)."""
        if job_id in live():
            raise HTTPException(409, "The job is still running.")
        cp = resume.find(base, job_id)
        start = starters.get(str((cp.read() if cp else {}).get("kind", "")).split(":")[0])
        if cp is None or start is None:
            raise HTTPException(404, f"No unfinished job {job_id} to resume.")
        return {"job": start(cp.read()["args"], job_id)}

    @app.post("/api/jobs/{job_id}/discard")
    def discard(job_id: str):
        """Remove the job's checkpoint folder, and nothing else."""
        if job_id in live():
            raise HTTPException(409, "The job is still running.")
        cp = resume.find(base, job_id)
        if cp is not None:
            cp.discard()
        return {"discarded": job_id}
