"""The start screen's splittable jobs stopped at each of their steps and resumed give what an uninterrupted run gives,
byte for byte; a 429 and a dropped network are waited out by themselves; a restart lists the job with Resume and
Discard (PLAN_1_0 RESUME). Downloads come from the stand-in host (tools/ci/standin.py) on 127.0.0.1."""
from __future__ import annotations

import importlib.util
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_providers import write_gadm

from anora import project as proj
from anora import resume
from anora.analysis import jobs as jb
from anora.frame.providers import gadm as gadm_mod
from anora.server import launcher, study_steps

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("standin", ROOT / "tools" / "ci" / "standin.py")
standin = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(standin)
W = {"X-Anora": "1"}


@pytest.fixture(scope="module")
def gpkg(tmp_path_factory) -> bytes:
    return write_gadm(tmp_path_factory.mktemp("g") / "gadm41_XYZ.gpkg").read_bytes()


@pytest.fixture
def host(gpkg, monkeypatch):
    srv = standin.Standin({"/gadm41_XYZ.gpkg": gpkg}).start()
    monkeypatch.setattr(gadm_mod, "URL", srv.url("/gadm41_{iso3}.gpkg"))
    monkeypatch.delenv("ANORA_CACHE_DIR", raising=False)
    yield srv
    srv.close()
    study_steps.release()


@pytest.fixture
def q():
    queue = jb.Jobs("resume-launcher")
    yield queue
    queue.stop_all()
    queue.shutdown()


def wait(q: jb.Jobs, job: str, timeout: float = 120) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        st = q.status(job)
        if st["state"] not in ("queued", "running", "waiting"):
            return st
        time.sleep(0.02)
    raise AssertionError(f"job {job} still {q.status(job)['state']}")


class StopAt:
    """A job's handle that stops it (as the server stopping does) at its k-th progress, counting them all."""

    def __init__(self, h: jb.Handle, k: int | None, seen: list):
        self.h, self.k, self.seen = h, k, seen

    @property
    def checkpoint(self):
        return self.h.checkpoint

    def check(self):
        self.h.check()

    def progress(self, step, text, done=None, total=None):
        self.seen.append(step)
        if len(self.seen) == self.k:
            raise jb.Stopped("stopped")
        self.h.progress(step, text, done, total)


SPEC = {"country": "XYZ", "provider": "gadm"}


def read(q, k=None, seen=None):
    seen = [] if seen is None else seen
    spec = launcher.study_spec(SPEC, False)
    job = launcher.submit_checkpointed(q, "new-study-parts", lambda h, s: study_steps.read_job(StopAt(h, k, seen), s),
                                       spec)
    return job, wait(q, job), seen


def without_token(result: dict) -> dict:
    return {k: v for k, v in result.items() if k != "study"}


def held_file(result: dict) -> bytes:
    st = study_steps.held(result["study"])
    return (st.cache / "gadm" / "gadm41_XYZ.gpkg").read_bytes()


def test_step_one_stopped_at_each_step_and_resumed_reads_what_an_uninterrupted_read_reads(host, q, gpkg):
    host.control(delay=0.0)
    _, whole, seen = read(q)
    assert whole["state"] == "done", whole["error"]
    want, steps = without_token(whole["result"]), list(seen)
    assert held_file(whole["result"]) == gpkg and steps.count("fetch") >= 3        # several chunks: a mid-file stop
    for k in range(1, len(steps) + 1):
        study_steps.release()
        job, st, _ = read(q, k)
        assert st["state"] == "stopped", (k, st)
        cp = resume.find(resume.settings_jobs(), job)
        assert cp.read()["why"] == "stopped" and cp.read()["steps"] == (["fetch"] if steps[k - 1] != "fetch" else [])
        kept = cp.folder / "files" / "gadm" / "gadm41_XYZ.gpkg.part"
        mid = kept.is_file() and kept.stat().st_size > 0
        size = kept.stat().st_size if mid else 0
        before = len(host.requests)
        again = launcher.submit_checkpointed(q, "new-study-parts", study_steps.read_job, launcher.study_spec(SPEC, False),
                                             job)
        assert again == job
        done = wait(q, job)
        assert done["state"] == "done", (k, done)
        assert without_token(done["result"]) == want and held_file(done["result"]) == gpkg, k
        asked = host.requests[before:]
        if mid:                                     # continued by Range, never fetched from byte 0 again
            whole = size == len(held_file(done["result"]))     # stopped after its last byte: nothing more to send
            assert [(r[2], r[3]) for r in asked] == [(f"bytes={size}-", 416 if whole else 206)], k
        elif "fetch" in cp.read().get("steps", []) or steps[k - 1] != "fetch":
            assert asked == []                      # the file was whole: reused by its .sha256
        assert not (cp.folder / resume.FILE).exists()


def test_a_429_with_retry_after_and_a_dropped_network_are_waited_out_by_themselves(host, q, gpkg, monkeypatch):
    monkeypatch.setattr(resume, "NETWORK_WAIT_S", 0.3)
    host.rate(1, retry_after=1)
    seen_waiting = []
    job, _, _ = None, None, None
    spec = launcher.study_spec(SPEC, False)
    job = launcher.submit_checkpointed(q, "new-study-parts", study_steps.read_job, spec)
    end = time.time() + 30
    while time.time() < end and q.status(job)["state"] not in ("done", "failed", "stopped"):
        st = q.status(job)
        if st["state"] == "waiting":
            seen_waiting.append((st["limit"]["why"], st["limit"]["wait"], st["tries"]))
        time.sleep(0.02)
    st = q.status(job)
    assert st["state"] == "done" and held_file(st["result"]) == gpkg
    assert seen_waiting and seen_waiting[0] == ("rate", 1.0, 1)

    study_steps.release()
    host.drop(70_000)
    job = launcher.submit_checkpointed(q, "new-study-parts", study_steps.read_job, launcher.study_spec(SPEC, False))
    st = wait(q, job)
    assert st["state"] == "done" and st["tries"] == 1 and held_file(st["result"]) == gpkg
    assert host.requests[-1][2] == "bytes=65536-" and host.requests[-1][3] == 206


def test_a_refusal_is_not_waited_out(host, q):
    del host.files["/gadm41_XYZ.gpkg"]
    job, st, _ = read(q)
    assert st["state"] == "failed" and st["tries"] == 0
    assert resume.find(resume.settings_jobs(), job) is None


def test_after_a_restart_the_stopped_job_is_listed_and_resumed_or_discarded(host, gpkg, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    host.drop(70_000, n=10)
    with TestClient(launcher.create_launcher(dist, opener=lambda f: ""), base_url="http://127.0.0.1:8750") as c:
        job = c.post("/api/start/parts", json=SPEC, headers=W).json()["job"]
        end = time.time() + 20
        while c.get(f"/api/start/jobs/{job}").json()["state"] != "waiting" and time.time() < end:
            time.sleep(0.02)
        st = c.get(f"/api/start/jobs/{job}").json()
        assert st["state"] == "waiting" and st["limit"]["why"] == "network" and 0 < st["wait"] <= 30
        assert c.post(f"/api/start/jobs/{job}/stop", headers=W).json()["state"] == "stopped"
        assert c.get("/api/start/unfinished").json()["jobs"][0]["id"] == job
    host.drop(0, n=0)
    # The start screen restarted: the job is listed from its checkpoint, with what it had finished.
    with TestClient(launcher.create_launcher(dist, opener=lambda f: ""), base_url="http://127.0.0.1:8750") as c:
        rows = c.get("/api/start/unfinished").json()["jobs"]
        assert [(r["id"], r["kind"], r["why"]) for r in rows] == [(job, "new-study-parts", "network")]
        assert c.post(f"/api/start/jobs/{job}/resume").status_code == 403          # writes need the launch's header
        assert c.post(f"/api/start/jobs/{job}/resume", headers=W).json()["job"] == job
        end = time.time() + 60
        while (st := c.get(f"/api/start/jobs/{job}").json())["state"] not in ("done", "failed") and time.time() < end:
            time.sleep(0.05)
        assert st["state"] == "done" and held_file(st["result"]) == gpkg
        assert host.requests[-1][2] == "bytes=65536-" and c.get("/api/start/unfinished").json()["jobs"] == []
        # Discard: a second job stopped, then discarded; its folder only goes.
        host.rate(1)
        job2 = c.post("/api/start/parts", json=SPEC, headers=W).json()["job"]
        while c.get(f"/api/start/jobs/{job2}").json()["state"] != "stopped" and time.time() < end:
            time.sleep(0.02)
        assert (resume.settings_jobs() / job2 / resume.FILE).is_file()
        assert c.post(f"/api/start/jobs/{job2}/discard", headers=W).json() == {"discarded": job2}
        assert not (resume.settings_jobs() / job2).exists() and (resume.settings_jobs() / job / "files").is_dir()


def project_from_host(where: Path) -> Path:
    bs = proj.fetch_boundaries("gadm", "XYZ", where / "build" / "sources", provider=gadm_mod.GadmProvider())
    proj.create(where, bs, h3_res=5)
    return where


def frame_bytes(folder: Path) -> dict[str, bytes]:
    frame = folder / "build" / "frame"
    return {p.relative_to(frame).as_posix(): p.read_bytes() for p in sorted(frame.rglob("*")) if p.is_file()}


def build(q, folder: Path, k=None, seen=None, job_id=None):
    seen = [] if seen is None else seen
    fn = (lambda h, f: launcher.build_job(StopAt(h, k, seen), f)) if job_id is None else launcher.build_job
    job = launcher.submit_checkpointed(q, "frame-build", fn, folder, job_id)
    return job, wait(q, job), seen


def test_a_frame_build_stopped_at_each_step_and_resumed_writes_the_frame_an_uninterrupted_build_writes(host, q, tmp_path):
    host.control(delay=0.0)
    ref = project_from_host(tmp_path / "ref")
    src = ref / "build" / "sources" / "gadm" / "gadm41_XYZ.gpkg"
    shutil.rmtree(ref / "build" / "frame", ignore_errors=True)
    src.unlink()
    fetch_side = src.with_name(src.name + ".sha256")
    fetch_side.unlink()
    pristine = tmp_path / "pristine"
    shutil.copytree(ref, pristine)
    _, whole, seen = build(q, ref.resolve())
    assert whole["state"] == "done", whole["error"]
    want, steps = frame_bytes(ref), list(seen)
    twice = tmp_path / "twice"
    shutil.copytree(pristine, twice)
    assert build(q, twice.resolve())[1]["state"] == "done" and frame_bytes(twice) == want     # deterministic
    for k in range(1, len(steps) + 1):
        copy = tmp_path / f"k{k}"
        shutil.copytree(pristine, copy)
        job, st, _ = build(q, copy.resolve(), k)
        assert st["state"] == "stopped", (k, st)
        assert not (copy / "build" / "frame" / "frame.json").exists()            # never a frame half built
        done = build(q, copy.resolve(), job_id=job)[1]
        assert done["state"] == "done", (k, done)
        assert frame_bytes(copy) == want, k
        assert resume.find(resume.settings_jobs(), job) is None
