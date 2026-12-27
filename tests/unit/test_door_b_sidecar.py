"""Door B's sidecar entry (desktop/sidecar/anora_sidecar.py, the 0.3 spike): it serves the start screen, prints the
one-time link the shell opens in its webview, and stops when its input closes, which is how the desktop shell's
going away (closed, or killed) reaches it, so no Python is left behind."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

ROOT = Path(__file__).resolve().parents[2]
SIDECAR = ROOT / "desktop" / "sidecar" / "anora_sidecar.py"
LINK = re.compile(r"http://127\.0\.0\.1:(\d+)/\?once=[A-Za-z0-9_-]+")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def start(tmp_path, *args):
    env = {**os.environ, "ANORA_SETTINGS_DIR": str(tmp_path / "settings"), "APPDATA": str(tmp_path / "appdata"),
           "XDG_CONFIG_HOME": str(tmp_path / "config"), "PYTHONPATH": str(ROOT / "src")}
    # -I as the shell runs it would drop PYTHONPATH, which the test needs to find this checkout's anora
    p = subprocess.Popen([sys.executable, str(SIDECAR), *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=env, text=True)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        line = p.stdout.readline()
        if not line:
            break
        m = LINK.search(line)
        if m:
            return p, m.group(0), int(m.group(1))
    p.kill()
    raise AssertionError(f"no one-time link printed: {p.stderr.read()}")


def stopped(p, seconds=15.0) -> bool:
    try:
        p.wait(timeout=seconds)
        return True
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        return False


def test_it_prints_a_one_time_link_that_sets_the_cookie_and_stops_when_its_input_closes(tmp_path):
    p, link, port = start(tmp_path, "--port", "8790")
    try:
        assert 8790 <= port <= 8799
        opener = urllib.request.build_opener(NoRedirect)
        with pytest.raises(urllib.error.HTTPError) as e:
            opener.open(link, timeout=10)
        assert e.value.code == 303 and f"anora_{port}=" in (e.value.headers.get("set-cookie") or "")
    finally:
        p.stdin.close()                         # the shell went away: its end of the pipe closes
    assert stopped(p), "the sidecar kept running after its input closed"


def test_without_a_port_it_asks_for_the_default_and_moves_up_when_taken(tmp_path):
    p, _, port = start(tmp_path)
    q = None
    try:
        q, _, port2 = start(tmp_path)
        assert 8750 <= port < port2 <= 8799
    finally:
        p.stdin.close()
        if q:
            q.stdin.close()
    assert stopped(p) and (q is None or stopped(q))
