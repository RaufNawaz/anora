"""Time "Server ready" (PLAN_1_0 G3, the plan's "Performance budgets"): from starting `anora open` to the first 200
from GET /api/project, once per run, on a free port of 127.0.0.1 and with no browser.

    uv run python tools/perf/ready.py <project> [--port N] [--runs N] [--timeout S] [--anora CMD]

Prints each run's seconds, then the median and the maximum. Each run's server, and every process it started, is
stopped when the run ends: answered, timed out, failed, or Ctrl+C. Exit 0 when every run answered; 1 when one timed
out or the server exited before answering; 130 on Ctrl+C. The read needs no launch cookie (only changes do,
anora.server.token). --anora names the command that runs Anora (default: this Python with this checkout's src first
on PYTHONPATH), e.g. --anora anora for an installed one; `open --project <project> --no-browser --port <N>` is
appended to it (on Windows its backslashes are kept). Only the port the server's ready line names is polled, once
that line is printed (bind_port listens before it, and moves to the next free port when the asked one is taken), so
another server already answering on the asked port is never the one timed."""
from __future__ import annotations

import argparse
import os
import re
import shlex
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
READY_LINE = re.compile(r"at http://127\.0\.0\.1:(\d+)/")
POLL = 0.05                                     # seconds between two polls
STOP_WAIT = 5                                   # seconds a stopped server has to exit before it is killed


class NotReady(Exception):
    """The server did not answer 200: it timed out or it exited first."""


def anora_command() -> list[str]:
    """The default command: this Python running anora.cli.main (the checkout has no anora/__main__.py)."""
    return [sys.executable, "-c", "import sys; from anora.cli import main; sys.argv[0] = 'anora'; sys.exit(main())"]


def split_command(text: str, nt: bool = os.name == "nt") -> list[str]:
    """--anora's words: POSIX rules, except on Windows, where a backslash is a path separator, not an escape."""
    if not nt:
        return shlex.split(text)
    return [w[1:-1] if len(w) > 1 and w[0] == w[-1] and w[0] in "\"'" else w for w in shlex.split(text, posix=False)]


def free_port() -> int:
    """A port of 127.0.0.1 nothing listens on now (the OS's pick)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _answers(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/project", timeout=2) as r:
            return r.status == 200
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
        return False


def _stop(p: subprocess.Popen) -> None:
    """Stop the server and every process in its group: SIGTERM, then after STOP_WAIT, or once it has exited, SIGKILL
    to whatever of the group is left (a child of the server's that outlived it). Windows: taskkill of the tree."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, check=False)
        p.wait()
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(p.pid, sig)
        except ProcessLookupError:
            pass
        try:
            p.wait(STOP_WAIT)
        except subprocess.TimeoutExpired:
            continue


def once(project, port: int, timeout: float, command: list[str]) -> float:
    """Seconds from starting the server to its first 200 from /api/project; NotReady otherwise. Always stops it."""
    env = dict(os.environ)
    if command == anora_command():              # this checkout's Anora, whatever else is installed
        env["PYTHONPATH"] = os.pathsep.join(x for x in (str(REPO / "src"), env.get("PYTHONPATH")) if x)
    argv = [*command, "open", "--project", str(project), "--no-browser", "--port", str(port)]
    group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
             else {"start_new_session": True})  # its own group: Ctrl+C here reaches only this script, which stops it
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as out:
        t0 = time.perf_counter()
        try:
            p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env, **group)
        except OSError as e:
            raise NotReady(f"could not start {command[0]}: {e}") from None
        try:
            while True:
                out.seek(0)
                m = READY_LINE.search(out.read())
                if m and _answers(int(m.group(1))):     # not before: something else may answer on the asked port
                    return time.perf_counter() - t0
                if p.poll() is not None:
                    out.seek(0)
                    raise NotReady(f"the server exited ({p.returncode}) before answering:\n{out.read().strip()}")
                if time.perf_counter() - t0 > timeout:
                    raise NotReady(f"timed out: no 200 from /api/project within {timeout:g} s")
                time.sleep(POLL)
        finally:
            _stop(p)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ready.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("project", help="the project folder `anora open` serves")
    ap.add_argument("--port", type=int, default=None, help="the port to ask for (default: a free one, each run)")
    ap.add_argument("--runs", type=int, default=5, help="how many runs (default 5)")
    ap.add_argument("--timeout", type=float, default=60, help="seconds a run may wait for its 200 (default 60)")
    ap.add_argument("--anora", default=None, help="the command that runs Anora (default: this Python, this checkout)")
    args = ap.parse_args(argv)
    command = split_command(args.anora) if args.anora else anora_command()
    times: list[float] = []
    try:
        for i in range(1, args.runs + 1):
            secs = once(args.project, args.port or free_port(), args.timeout, command)
            times.append(secs)
            print(f"run {i}: {secs:.2f} s", flush=True)
    except NotReady as e:
        print(f"ready.py: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("ready.py: stopped (Ctrl+C); the server was stopped", file=sys.stderr)
        return 130
    print(f"median {statistics.median(times):.2f} s, maximum {max(times):.2f} s ({len(times)} runs of "
          f"`anora open` on {args.project})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
