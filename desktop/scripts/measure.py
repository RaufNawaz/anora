#!/usr/bin/env python3
"""Door B's measures on Linux (PLAN_1_0 0.3 spike; docs/findings/door_b_spike.md), each printed as one line:

    python3 desktop/scripts/measure.py sizes SIDECAR_DIR [INSTALLER ...]
    python3 desktop/scripts/measure.py start APP_BINARY [RUNS] [--cold]
    python3 desktop/scripts/measure.py crash APP_BINARY

sizes: each installer's bytes; the sidecar's size unpacked, split into the interpreter, its site-packages (the
largest packages by name), the map (anora/web), the manual (anora/manual) and the compiled .pyc files.

start: RUNS (default 5) starts of the app on $DISPLAY (an X server with a window manager, for the polite close),
each timed by the shell's own line "start screen loaded N ms after the shell started" (the start screen's page loaded
in the webview); the median and every run. After the first start: memory at idle (the proportional set size, PSS,
of the shell, its WebKit processes and the sidecar, after IDLE_SECONDS), then the window closed as a person closes it
(wmctrl -c, the window manager's close) and how long until no process of the app is left; the other runs are closed
the same way. With --cold, the system's file cache is dropped before each start (needs root), so each start reads
the app from disk.

crash: the app started, then its shell killed outright (SIGKILL, as a crash leaves it: no window close, no clean-up)
once the start screen loaded; how long until no process of the app is left (the sidecar stops when its input closes).

The app's settings and webview data go to a throwaway HOME."""
from __future__ import annotations

import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

IDLE_SECONDS = 10
LOADED = re.compile(r"start screen loaded (\d+) ms")


def mb(n: float) -> str:
    return f"{n / 1e6:.1f} MB"


def du(path: Path) -> int:
    """Bytes on disk-independent terms: the sum of the files' sizes (symbolic links not followed)."""
    if path.is_file():
        return path.stat().st_size
    return sum(f.lstat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink())


def sizes(sidecar: Path, installers: list[Path]) -> None:
    for i in installers:
        print(f"installer {i.name}: {mb(i.stat().st_size)}")
    total = du(sidecar)
    site = next(p for p in (sidecar / "python/lib/python3.12/site-packages", sidecar / "python/Lib/site-packages")
                if p.is_dir())
    pyc = sum(f.stat().st_size for f in sidecar.rglob("*.pyc"))
    print(f"sidecar unpacked: {mb(total)}; the interpreter without site-packages {mb(total - du(site))}; "
          f"site-packages {mb(du(site))}; .pyc files (all) {mb(pyc)}")
    groups: dict[str, int] = {}
    for child in site.iterdir():
        name = re.sub(r"(\.libs|-[\d.]+\.dist-info|\.dist-info)$", "", child.name).lower().replace("_", "-")
        groups[name] = groups.get(name, 0) + du(child)
    top = sorted(groups.items(), key=lambda kv: -kv[1])[:12]
    print("site-packages largest (with their .libs): " + "; ".join(f"{k} {mb(v)}" for k, v in top))
    anora = site / "anora"
    print(f"anora {mb(du(anora))}: the map (anora/web) {mb(du(anora / 'web'))}, the manual (anora/manual) "
          f"{mb(du(anora / 'manual'))}")


def tree(pid: int) -> list[int]:
    """pid and every descendant."""
    kids: dict[int, list[int]] = {}
    for d in Path("/proc").iterdir():
        if d.name.isdigit():
            try:
                ppid = int((d / "stat").read_text().rsplit(")", 1)[1].split()[1])
            except (OSError, IndexError, ValueError):
                continue
            kids.setdefault(ppid, []).append(int(d.name))
    out, todo = [], [pid]
    while todo:
        p = todo.pop()
        out.append(p)
        todo.extend(kids.get(p, []))
    return out


def pss(pid: int) -> tuple[str, int]:
    try:
        name = Path(f"/proc/{pid}/comm").read_text().strip()
        for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
            if line.startswith("Pss:"):
                return name, int(line.split()[1]) * 1024
    except OSError:
        pass
    return "?", 0


def alive(pids: list[int]) -> list[int]:
    return [p for p in pids if Path(f"/proc/{p}").exists()
            and Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"]


def one_start(app: str, env: dict, cold: bool, measure_memory: bool) -> int | None:
    if cold:
        subprocess.run(["sync"], check=True)
        Path("/proc/sys/vm/drop_caches").write_text("3\n")
    p = subprocess.Popen([app], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    ms = None
    t = time.monotonic()
    while time.monotonic() - t < 180:
        line = p.stderr.readline()
        if not line:
            break
        m = LOADED.search(line)
        if m:
            ms = int(m.group(1))
            break
    pids = tree(p.pid)
    if measure_memory and ms is not None:
        time.sleep(IDLE_SECONDS)
        pids = tree(p.pid)
        parts = [pss(q) for q in pids]
        print(f"memory at idle ({IDLE_SECONDS} s after the start screen loaded), PSS: {mb(sum(b for _, b in parts))} "
              f"in all; " + "; ".join(f"{n} {mb(b)}" for n, b in sorted(parts, key=lambda x: -x[1]) if b))
    closed = time.monotonic()
    subprocess.run(["wmctrl", "-c", "Anora"], env=env, check=False)
    while alive(pids) and time.monotonic() - closed < 30:
        time.sleep(0.05)
    left = alive(pids)
    if measure_memory:
        print(f"window closed (wmctrl -c): {len(pids)} processes of the app, {len(left)} left after "
              f"{time.monotonic() - closed:.2f} s{': ' + ', '.join(pss(q)[0] for q in left) if left else ''}")
    for q in left:
        os.kill(q, 9)
    p.stderr.close()
    p.wait()
    return ms


def throwaway_env() -> dict:
    home = Path(tempfile.mkdtemp(prefix="anora-measure-"))
    return {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local/share"), "XDG_CACHE_HOME": str(home / ".cache")}


def crash(app: str) -> None:
    p = subprocess.Popen([app], env=throwaway_env(), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    t = time.monotonic()
    while time.monotonic() - t < 180:
        line = p.stderr.readline()
        if not line or LOADED.search(line):
            break
    time.sleep(2)
    pids = tree(p.pid)
    names = [pss(q)[0] for q in pids]
    killed = time.monotonic()
    os.kill(p.pid, 9)
    p.wait()
    while alive(pids[1:]) and time.monotonic() - killed < 30:
        time.sleep(0.05)
    left = alive(pids[1:])
    print(f"shell killed (SIGKILL) with the start screen open: processes {names}; {len(left)} left after "
          f"{time.monotonic() - killed:.2f} s{': ' + ', '.join(pss(q)[0] for q in left) if left else ''}")
    for q in left:
        os.kill(q, 9)


def start(app: str, runs: int, cold: bool) -> None:
    env = throwaway_env()
    times = [one_start(app, env, cold, measure_memory=(i == 0)) for i in range(runs)]
    got = [t for t in times if t is not None]
    print(f"start to the start screen loaded ({'cold: file cache dropped before each' if cold else 'warm'}), "
          f"{len(got)} of {runs} runs: median {statistics.median(got) if got else 'none'} ms; runs {times}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["sizes"] and len(a) >= 2:
        sizes(Path(a[1]), [Path(x) for x in a[2:]])
    elif a[:1] == ["crash"] and len(a) == 2:
        crash(a[1])
    elif a[:1] == ["start"] and len(a) >= 2:
        cold = "--cold" in a
        rest = [x for x in a[2:] if x != "--cold"]
        start(a[1], int(rest[0]) if rest else 5, cold)
    else:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        sys.exit(2)
