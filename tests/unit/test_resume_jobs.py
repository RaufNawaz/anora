"""The job queue's limits, waits, Stop and Resume, and checkpoints (PLAN_1_0 RESUME)."""
from __future__ import annotations

import threading
import time

import pytest

from anora import fetch, resume
from anora.analysis import jobs as jb


def wait_for(q: jb.Jobs, job: str, states=("done", "failed", "cancelled", "stopped"), timeout: float = 10) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        j = q.status(job)
        if j["state"] in states:
            return j
        time.sleep(0.02)
    raise AssertionError(f"job {job} still {q.status(job)['state']}")


def limited(wait, why="rate"):
    return fetch.Limited("the host answered HTTP 429 for x (too many requests).", why=why, wait=wait,
                         status=429 if why == "rate" else None)


@pytest.fixture
def q():
    queue = jb.Jobs("test-resume")
    yield queue
    queue.stop_all()
    queue.shutdown()


def cp_of(tmp_path, kind="read", splittable=True):
    return resume.Checkpoint.new(tmp_path / "jobs", "job1", kind, {"x": 1}, splittable)


def test_a_limit_that_says_when_it_ends_is_waited_out_and_the_job_runs_again_by_itself(q, tmp_path):
    calls, seen = [], []

    def fn(h):
        calls.append(time.time())
        if len(calls) < 3:
            raise limited(0.3)
        return "whole"
    cp = cp_of(tmp_path)
    job = q.submit("read", fn, handle=True, checkpoint=cp, job_id="job1")
    j = wait_for(q, job, states=("waiting",))
    seen.append(j)
    assert j["limit"] == {"why": "rate", "wait": 0.3, "status": 429, "of": resume.AUTO_TRIES} and j["tries"] == 1
    assert 0 <= j["wait"] <= 0.3 and "429" in j["error"]
    assert cp.read()["state"] == "stopped" and cp.read()["why"] == "rate"    # kept should the server stop now
    j = wait_for(q, job)
    assert j["state"] == "done" and j["result"] == "whole" and j["tries"] == 2 and len(calls) == 3
    assert calls[1] - calls[0] >= 0.29 and not cp.folder.exists()           # done: the checkpoint is removed


def test_after_the_tries_or_with_no_wait_said_the_job_is_stopped_with_resume(q, tmp_path):
    n = {"calls": 0}

    def always(h):
        n["calls"] += 1
        raise limited(0.05)
    job = q.submit("read", always, handle=True, checkpoint=cp_of(tmp_path), job_id="job1")
    j = wait_for(q, job)
    assert j["state"] == "stopped" and j["resumable"] and n["calls"] == resume.AUTO_TRIES + 1
    assert (tmp_path / "jobs" / "job1" / resume.FILE).is_file()

    def unsaid(h):
        raise limited(None)
    job2 = q.submit("read", unsaid, handle=True)
    assert wait_for(q, job2)["state"] == "stopped"

    def too_long(h):
        raise limited(resume.MAX_WAIT_S + 1)
    assert wait_for(q, q.submit("read", too_long, handle=True))["state"] == "stopped"


def test_a_refusal_or_a_wrong_result_is_never_resumed_and_drops_its_checkpoint(q, tmp_path):
    n = {"calls": 0}

    def refused(h):
        n["calls"] += 1
        raise fetch.FetchError("host answered HTTP 403 for x.", status=403)
    cp = cp_of(tmp_path)
    j = wait_for(q, q.submit("read", refused, handle=True, checkpoint=cp, job_id="job1"))
    assert j["state"] == "failed" and n["calls"] == 1 and not cp.folder.exists()


def test_stop_during_the_wait_keeps_the_checkpoint_and_resume_continues(q, tmp_path):
    state = {"limit": True}

    def fn(h):
        if state["limit"]:
            raise limited(30)
        return "on"
    cp = cp_of(tmp_path)
    job = q.submit("read", fn, handle=True, checkpoint=cp, job_id="job1")
    wait_for(q, job, states=("waiting",))
    q.stop(job)
    j = wait_for(q, job)
    assert j["state"] == "stopped" and j["error"].startswith("Stopped while waiting") and cp.read()["why"] == "rate"
    state["limit"] = False
    assert q.resume(job)["state"] in ("queued", "running", "done")
    assert wait_for(q, job)["result"] == "on" and not cp.folder.exists()
    with pytest.raises(ValueError, match="only a stopped job"):
        q.resume(job)


def test_a_queued_job_stopped_then_resumed_runs_once(q):
    gate, runs = threading.Event(), []
    q.submit("block", lambda h: gate.wait(5), handle=True)
    wait_for(q, q.submit("probe", lambda h: None, handle=True), states=("queued",))
    job = q.submit("read", lambda h: runs.append(1) or "once", handle=True)
    assert q.stop(job)["state"] == "stopped" and q.resume(job)["state"] == "queued"
    gate.set()
    assert wait_for(q, job)["result"] == "once"
    time.sleep(0.3)                                 # the first submission, still in the pool, does nothing
    assert len(runs) == 1 and q.status(job)["state"] == "done"


def test_stop_and_resume_between_two_looks_of_the_wait_runs_once_without_an_error(q, tmp_path, monkeypatch):
    calls, errors, real_sleep, wait = [], [], time.sleep, jb.Jobs._wait

    def fn(h):
        calls.append(1)
        if len(calls) == 1:
            raise limited(30)
        return "on"

    def sleep(s):                                   # the worker's first sleep in the wait: Stop, then Resume
        if threading.current_thread().name.startswith("anora-test-resume") and not calls[1:]:
            calls.append("stopped")
            q.stop("job1")
            q.resume("job1")
        real_sleep(s)

    def spy(self, *a):
        try:
            return wait(self, *a)
        except Exception as e:
            errors.append(e)
            raise
    monkeypatch.setattr(jb.time, "sleep", sleep)
    monkeypatch.setattr(jb.Jobs, "_wait", spy)
    cp = cp_of(tmp_path)
    job = q.submit("read", fn, handle=True, checkpoint=cp, job_id="job1")
    # not "stopped": the job is stopped, briefly, between the worker's Stop and Resume, and a look may land there
    j = wait_for(q, job, states=("done", "failed", "cancelled"))
    assert j["result"] == "on" and calls == [1, "stopped", 1] and not errors and not cp.folder.exists()


def test_the_server_stopping_stops_a_running_job_at_its_next_check_and_keeps_its_checkpoint(q, tmp_path):
    go = threading.Event()

    def fn(h):
        h.checkpoint.done("fetch")
        go.wait(5)
        h.check()
        return "never"
    cp = cp_of(tmp_path)
    job = q.submit("read", fn, handle=True, checkpoint=cp, job_id="job1")
    wait_for(q, job, states=("running",))
    q.stop_all()
    go.set()
    j = wait_for(q, job)
    assert j["state"] == "stopped" and cp.read()["why"] == "stopped" and cp.read()["steps"] == ["fetch"]
    assert resume.unfinished(tmp_path / "jobs", live=q.live())[0].id == "job1"


def test_cancel_removes_the_checkpoint_and_a_stopped_job_can_be_cancelled(q, tmp_path):
    def fn(h):
        raise limited(None)
    cp = cp_of(tmp_path)
    job = q.submit("read", fn, handle=True, checkpoint=cp, job_id="job1")
    assert wait_for(q, job)["state"] == "stopped" and cp.folder.exists()
    assert q.cancel(job)["state"] == "cancelled" and not cp.folder.exists()


def test_a_job_that_cannot_be_split_says_it_starts_again(q, tmp_path):
    job = q.submit("run", lambda: 1, checkpoint=cp_of(tmp_path, "run", splittable=False), job_id="job1")
    assert wait_for(q, job)["restarts"] is True
    job2 = q.submit("read", lambda h: 1, handle=True, checkpoint=resume.Checkpoint.new(
        tmp_path / "jobs", "job2", "read", {}, True), job_id="job2")
    assert wait_for(q, job2)["restarts"] is False


def test_unfinished_lists_the_checkpoints_not_running_here_and_discard_removes_the_folder_only(tmp_path):
    base = tmp_path / "build" / "jobs"
    a = resume.Checkpoint.new(base, "aaaa", "test", {"spec": {}}, False)
    resume.Checkpoint.new(base, "bbbb", "test", {}, False)
    (tmp_path / "build" / "keep.txt").write_text("mine")
    assert [c.id for c in resume.unfinished(base, live={"bbbb"})] == ["aaaa"]
    assert resume.find(base, "../x") is None and resume.find(base, "aaaa").id == "aaaa"
    a.discard()
    assert [c.id for c in resume.unfinished(base)] == ["bbbb"] and (tmp_path / "build" / "keep.txt").is_file()
