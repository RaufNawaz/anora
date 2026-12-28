"""tools/perf/ready.py, the "Server ready" budget's command (PLAN_1_0 G3): it starts `anora open` on a free port,
polls GET /api/project until it answers 200, prints each run's seconds with the median and maximum, and always stops
what it started, also when the server never answers (then it exits non-zero)."""
from __future__ import annotations

import importlib.util
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

import pytest

from anora import sample

REPO = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(os.name == "nt", reason="reads the process table with ps")


def _tool():
    spec = importlib.util.spec_from_file_location("perf_ready", REPO / "tools" / "perf" / "ready.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _left(mark: str) -> list[str]:
    """Processes still running whose command line names mark (ps itself excluded), after a moment to be reaped."""
    for _ in range(20):
        rows = subprocess.run(["ps", "-ww", "-eo", "pid,args"], capture_output=True, text=True, check=True).stdout
        found = [r for r in rows.splitlines()[1:] if mark in r and " ps -ww " not in r]
        if not found:
            return []
        time.sleep(0.1)
    return found


def test_the_sample_answers_and_nothing_is_left(tmp_path, capsys):
    folder = tmp_path / "ready_sample"
    sample.build(folder, say=lambda m: None)          # what `anora demo <folder>` writes
    ready = _tool()
    secs = ready.once(folder, ready.free_port(), timeout=60, command=ready.anora_command())
    assert secs > 0
    assert _left(str(folder)) == []
    assert ready.main([str(folder), "--runs", "2", "--timeout", "60"]) == 0
    out = capsys.readouterr().out
    assert out.count("run ") == 2 and "median" in out and "maximum" in out
    assert _left(str(folder)) == []


def test_a_server_that_never_answers_times_out_and_is_stopped(tmp_path, capsys):
    mark = str(tmp_path / "never_serves")
    # A stand-in for `anora open` that never serves and starts a child of its own: both must be gone afterwards.
    child = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)', " \
            f"{mark!r}]); time.sleep(600)"
    command = shlex.join([sys.executable, "-c", child])
    ready = _tool()
    t0 = time.monotonic()
    code = ready.main([mark, "--timeout", "2", "--anora", command])
    assert code != 0
    assert time.monotonic() - t0 < 30
    assert "timed out" in capsys.readouterr().err
    assert _left(mark) == []


def test_a_server_that_exits_before_answering_fails(tmp_path, capsys):
    ready = _tool()
    command = shlex.join([sys.executable, "-c", "import sys; print('no frame here'); sys.exit(3)"])
    assert ready.main([str(tmp_path), "--timeout", "20", "--anora", command]) != 0
    err = capsys.readouterr().err
    assert "exited (3)" in err and "no frame here" in err


def test_a_server_already_on_the_asked_port_is_not_the_one_timed(tmp_path, capsys):
    # Review finding (G3): a stand-in answering 200 on the asked port must not be timed; the server moves to the next
    # free port (bind_port) and only the port its ready line names is polled.
    import http.server
    import threading

    class Ok(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *a):
            pass

    held = None
    for asked in range(8790, 8700, -1):         # below LAST_PORT, so bind_port may move to the next one, kept free
        try:
            held = http.server.ThreadingHTTPServer(("127.0.0.1", asked), Ok)
        except OSError:
            continue
        if _free(asked + 1):
            break
        held.server_close()
        held = None
    assert held is not None
    threading.Thread(target=held.serve_forever, daemon=True).start()
    try:
        port = held.server_address[1]
        ready = _tool()
        # A stand-in for `anora open` that waits, then prints a ready line naming a port nothing answers on: the
        # held server's 200 must not count, so the run times out instead of reporting a near-zero time.
        dead = ready.free_port()
        script = f"import time; time.sleep(0.5); print('Anora at http://127.0.0.1:{dead}/', flush=True); time.sleep(600)"
        command = shlex.join([sys.executable, "-c", script])
        assert ready.main([str(tmp_path), "--port", str(port), "--timeout", "3", "--anora", command]) == 1
        assert "timed out" in capsys.readouterr().err
        # The real server: asked for the held port, it moves to the next free one, and that one is timed.
        folder = tmp_path / "ready_sample"
        sample.build(folder, say=lambda m: None)
        assert ready.once(folder, port, timeout=60, command=ready.anora_command()) > 0.05
        assert _left(str(folder)) == []
    finally:
        held.shutdown()
        held.server_close()


def _free(port: int) -> bool:
    import socket
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def test_a_windows_path_given_to_anora_keeps_its_backslashes():
    ready = _tool()
    path = r"C:\Users\someone\.venv\Scripts\anora.exe"
    assert ready.split_command(path, nt=True) == [path]
    assert ready.split_command(f'"{path}" --verbose', nt=True) == [path, "--verbose"]
    assert ready.split_command("anora", nt=True) == ["anora"]
    assert ready.split_command("a 'b c'", nt=False) == ["a", "b c"]


def test_a_command_that_cannot_start_fails_without_a_traceback(tmp_path, capsys):
    ready = _tool()
    assert ready.main([str(tmp_path), "--anora", str(tmp_path / "no_such_anora")]) == 1
    assert "could not start" in capsys.readouterr().err
