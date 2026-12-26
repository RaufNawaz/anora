"""Anora's own log file (anora.applog, PLAN_1_0 A8): <settings folder>/logs/anora.log, five files of 1 MB, the
versions at start, warnings and errors; a failing route writes where it failed and the error's type, with paths
inside the project relative to it and no value of the data it read."""
from __future__ import annotations

import logging
import shutil

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, make

from anora import applog
from anora.server.app import create_app


@pytest.fixture
def logdir(tmp_path, monkeypatch):
    monkeypatch.setenv("ANORA_SETTINGS_DIR", str(tmp_path / "settings"))
    yield tmp_path / "settings" / "logs"
    applog.stop()


def test_the_log_file_starts_with_the_versions_and_takes_warnings(logdir, tmp_path):
    path = applog.start()
    assert path == logdir / "anora.log"
    assert applog.start() == path                               # once per process
    logging.getLogger("anora.fetch").warning("could not reach data.example.org; retry 1 of 2")
    logging.getLogger("anora.fetch").info("not written: below a warning")
    text = path.read_text(encoding="utf-8")
    assert text.count("Anora ") == 1 and "Python " in text and "numpy " in text
    assert "could not reach data.example.org; retry 1 of 2" in text and "not written" not in text
    h = next(h for h in logging.getLogger().handlers if getattr(h, "baseFilename", "") == str(path))
    assert (h.maxBytes, h.backupCount) == (1_000_000, 4)        # five files of 1 MB


def test_a_failing_route_writes_its_error_and_no_value_it_read(logdir, tmp_path, monkeypatch):
    root = tmp_path / "proj"
    shutil.copytree(make(tmp_path / "built"), root)
    from anora.analysis import browse
    real = browse.rows
    seen = {}

    def broken(ctx, unit, **kw):
        page = real(ctx, unit, **kw)
        row = page["rows"][0]
        seen["values"] = [str(v) for v in row.values() if v not in (None, "")]
        raise ValueError(f"cannot sort {seen['values']} in {root / 'build' / 'layers'}")

    monkeypatch.setattr(browse, "rows", broken)
    applog.start(root)
    client = TestClient(create_app(root), base_url=BASE, raise_server_exceptions=False)
    r = client.get("/api/explore/rows", params={"unit": sp.FINE_KEY, "q": "District 03"})
    assert r.status_code == 500
    text = (logdir / "anora.log").read_text(encoding="utf-8")
    assert "GET /api/explore/rows failed: ValueError" in text
    assert "anora/server/explore_routes.py" in text.replace("\\", "/")
    assert str(root) not in text and "District 03" not in text
    assert seen["values"] and not any(v in text for v in seen["values"] if len(v) > 3)


def test_a_failing_job_writes_its_kind_and_error_type_and_no_message(logdir, tmp_path):
    """Test runs, local runs and workbench code runs are queued jobs: one that fails is written to the log file
    with its kind, the error's type and its frames, never the error's message."""
    import time

    from anora.analysis import jobs as jb
    applog.start(tmp_path)

    def boom():
        raise RuntimeError("District 03 has 12.5 in column y")

    q = jb.Jobs("t")
    job = q.submit("run-local", boom)
    for _ in range(200):
        if q.status(job)["state"] == "failed":
            break
        time.sleep(0.01)
    q.shutdown()
    assert q.status(job)["state"] == "failed"
    text = (logdir / "anora.log").read_text(encoding="utf-8")
    assert "job run-local failed: RuntimeError" in text
    assert "in boom" in text and "District 03" not in text and "12.5" not in text
