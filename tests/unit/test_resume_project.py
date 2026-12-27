"""A project's tests and runs left by a server that stopped under them are listed when the project is opened again,
with Resume and Discard; a resumed test is logged once, exactly as one uninterrupted, and never twice (PLAN_1_0
RESUME). A kill is stood in for by an exception the job queue does not catch, so the job never ends in this process,
as when the process dies."""
from __future__ import annotations

import shutil
import time

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make

from anora import resume
from anora.analysis import jobs as jb
from anora.analysis import log as anora_log
from anora.analysis.log import read_log
from anora.analysis.verify_log import verify
from anora.server.app import create_app


class Killed(BaseException):
    """The process dying under the job: nothing after it runs, the checkpoint stays."""


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("resume"))


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    return r


def app(root, tmp_path):
    return TestClient(create_app(root, web_dist=tmp_path), base_url=BASE)


def settle(c, job, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        j = c.get(f"/api/jobs/{job}").json()
        if j.get("state") in ("done", "failed", "stopped", "cancelled"):
            return j
        time.sleep(0.05)
    raise AssertionError(f"job {job} not finished")


def killed_test(root, tmp_path, monkeypatch, after_logging: bool) -> str:
    """A test whose server dies before (or just after) its line is written; its job id."""
    real = anora_log.run_and_log

    def dying(*a, **k):
        if after_logging:
            real(*a, **k)
        raise Killed
    monkeypatch.setattr(anora_log, "run_and_log", dying)
    with app(root, tmp_path) as c:
        job = c.post("/api/conjectures", headers=W, json=sp.spec()).json()["job"]
        end = time.time() + 30
        while c.get(f"/api/jobs/{job}").json()["state"] == "queued" and time.time() < end:
            time.sleep(0.02)
        time.sleep(0.5)                              # it dies: "running" for ever in this server
    monkeypatch.setattr(anora_log, "run_and_log", real)
    return job


def entries(root) -> list[dict]:
    return [e for e in read_log(root) if e.get("spec") == sp.spec()]


def test_a_test_the_server_died_under_is_listed_and_resumed_and_logged_once(root, tmp_path, monkeypatch):
    job = killed_test(root, tmp_path, monkeypatch, after_logging=False)
    assert entries(root) == []
    with app(root, tmp_path) as c:                   # the project opened again
        rows = c.get("/api/unfinished").json()["jobs"]
        assert [(r["id"], r["kind"], r["splittable"]) for r in rows] == [(job, "test", False)]
        assert rows[0]["args"]["spec"] == sp.spec()
        got = c.post(f"/api/jobs/{job}/resume", headers=W).json()
        assert got == {"job": job}
        j = settle(c, job)
        assert j["state"] == "done" and j["restarts"] is True
        assert c.get("/api/unfinished").json()["jobs"] == []
    logged = entries(root)
    assert len(logged) == 1 and logged[0]["id"] == j["result"]["id"]
    assert verify(root / anora_log.LOG)[0]          # one line, chained as any other

    # The same test run uninterrupted in another copy logs the same entry but for its time.
    other = tmp_path / "q"
    shutil.copytree(root.parent / "p", other, dirs_exist_ok=True)
    shutil.rmtree(other / "analyses")
    with app(other, tmp_path) as c:
        settle(c, c.post("/api/conjectures", headers=W, json=sp.spec()).json()["job"])
    plain = entries(other)[0]
    assert {k: v for k, v in logged[0].items() if k != "ts"} == {k: v for k, v in plain.items() if k != "ts"}


def test_a_test_logged_just_before_the_server_died_is_never_logged_twice(root, tmp_path, monkeypatch):
    job = killed_test(root, tmp_path, monkeypatch, after_logging=True)
    assert len(entries(root)) == 1
    with app(root, tmp_path) as c:
        assert [r["id"] for r in c.get("/api/unfinished").json()["jobs"]] == [job]
        c.post(f"/api/jobs/{job}/resume", headers=W)
        j = settle(c, job)
    assert j["state"] == "done" and len(entries(root)) == 1 and j["result"]["id"] == entries(root)[0]["id"]


def test_discard_removes_the_checkpoint_folder_only(root, tmp_path, monkeypatch):
    job = killed_test(root, tmp_path, monkeypatch, after_logging=False)
    before = (root / anora_log.LOG).read_bytes() if (root / anora_log.LOG).is_file() else b""
    with app(root, tmp_path) as c:
        assert c.post(f"/api/jobs/{job}/discard").status_code == 403
        assert c.post(f"/api/jobs/{job}/discard", headers=W).json() == {"discarded": job}
        assert c.get("/api/unfinished").json()["jobs"] == []
        assert c.post(f"/api/jobs/{job}/resume", headers=W).status_code == 404
    assert not (root / resume.JOBS / job).exists()
    assert ((root / anora_log.LOG).read_bytes() if (root / anora_log.LOG).is_file() else b"") == before


def test_a_run_logged_just_before_the_server_died_is_not_run_again(root, tmp_path, monkeypatch):
    with app(root, tmp_path) as c:
        j = settle(c, c.post("/api/conjectures", headers=W, json=sp.spec()).json()["job"])
    tid = j["result"]["id"]
    real = jb.run_local

    def dying(*a, **k):
        real(*a, **k)
        raise Killed
    monkeypatch.setattr(jb, "run_local", dying)
    with app(root, tmp_path) as c:
        job = c.post(f"/api/analyses/{tid}/run/python", headers=W).json()["job"]
        end = time.time() + 120
        while not anora_log.events(root, "rerun") and time.time() < end:
            time.sleep(0.05)
        time.sleep(0.3)
    monkeypatch.setattr(jb, "run_local", real)
    assert len(anora_log.events(root, "rerun")) == 1
    with app(root, tmp_path) as c:
        rows = c.get("/api/unfinished").json()["jobs"]
        assert [(r["id"], r["kind"]) for r in rows] == [(job, "run:python")]
        c.post(f"/api/jobs/{job}/resume", headers=W)
        done = settle(c, job)
    assert done["state"] == "done" and done["result"]["lang"] == "python"
    assert len(anora_log.events(root, "rerun")) == 1
