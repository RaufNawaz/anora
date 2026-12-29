"""The plan's machine-independent performance budgets, checked (PLAN_1_0 P5's budgets row and "Performance budgets":
"only the sample's CI bound fails a push").

    python tools/perf/budgets.py (--ci | --reference) --demo FOLDER
    python tools/perf/budgets.py --wheel PATH [--wheel PATH ...]
    python tools/perf/budgets.py --ready PROJECT [--runs N]
    (any together; --timeout S and --anora CMD as in tools/perf/ready.py)

--demo times `anora demo FOLDER`, the command CI's browser job ran bare, prints its output and leaves the sample in
FOLDER for the steps after it; --ci or --reference says which bound (15 s in CI, 5 s on the reference machines). A
demo that exits non-zero, cannot start or is still running after --timeout (default 300 s; then it is stopped) is
FAILED, never within. --wheel checks a file's size in bytes. --ready times "Server ready" with tools/perf/ready.py's
own functions, --runs times (default 5), and compares the slowest run. Each row prints measured against budget; exit 0
when every row asked is within (a measure equal to its budget is within), 1 when one is over or failed, 2 on a usage
error (nothing asked, no machine for --demo, a wheel that is not a file).

Left out, on purpose: the GPU rows (first idle map, click to selection, pan p90, software WebGL), which need Rauf's
Windows laptop or a self-hosted GPU machine and are not run by any workflow here; the fresh machine and note-to-result
rows (a clean VM, a person); the installer's 300 MB (door B, desktop.yml) and the installed size (recorded only).
Standard library only, like ready.py."""
from __future__ import annotations

import argparse
import importlib.util
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent


def _load_ready():
    """tools/perf/ready.py, reused (tools/perf is not a package)."""
    spec = importlib.util.spec_from_file_location("perf_ready", HERE / "ready.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ready = _load_ready()


class Budget(NamedTuple):
    name: str           # what a row prints
    limit: float        # within when the measure is at most this
    unit: str           # "s" or "bytes"
    row: str            # the first cell of its row in docs/PLAN_1_0.md's "Performance budgets" table


# Read from docs/PLAN_1_0.md, "Performance budgets" (line numbers at 355313e).
BUDGETS = {
    # line 537: | Sample built offline | reference machines, the sample | not measured | 5 s (CI: 15 s) | ...
    "demo-ci": Budget("Sample built offline (CI)", 15, "s", "Sample built offline"),
    "demo-reference": Budget("Sample built offline (reference machines)", 5, "s", "Sample built offline"),
    # line 539: | Wheel | Linux, trial | 6.3 MB, `ts.worker` included | 10 MB (Call) | `uv build --wheel; ls -l dist` |
    # (MB read as 1,000,000 bytes, the stricter reading; docs/findings/green_floor_2027-01.md's wheel sizes are so.)
    "wheel": Budget("Wheel", 10_000_000, "bytes", "Wheel"),
    # line 532: | Server ready (`anora open` to first answer) | Linux, warm disk, Testland | 1.47 s | 3 s | ready.py |
    "ready": Budget("Server ready", 3, "s", "Server ready (`anora open` to first answer)"),
}
DEMO_TIMEOUT = 300      # seconds a demo may run before it is stopped and FAILED (a guard, not a budget)


class Failed(Exception):
    """The measure could not be taken: the command failed, could not start or was stopped."""


def _amount(value: float, unit: str) -> str:
    return f"{value:,.0f} bytes" if unit == "bytes" else f"{value:g} s"


def report(budget: Budget, measured: float, note: str = "") -> bool:
    """Print one row; True when within."""
    within = measured <= budget.limit
    shown = f"{measured:,.0f} bytes" if budget.unit == "bytes" else f"{measured:.2f} s"
    print(f"{budget.name}: {shown}, budget {_amount(budget.limit, budget.unit)}: {'within' if within else 'OVER'}"
          + (f" ({note})" if note else ""), flush=True)
    return within


def failed(budget: Budget, why: str) -> bool:
    print(f"{budget.name}: FAILED, {why}", flush=True)
    return False


def time_demo(folder: str, command: list[str], timeout: float) -> float:
    """Seconds `<command> demo FOLDER` took; its output is printed. Failed when it exits non-zero, cannot start or
    outlasts timeout (then it and its children are stopped, as ready.py stops a server)."""
    env = dict(os.environ)
    if command == ready.anora_command():        # this checkout's Anora, as ready.once does
        env["PYTHONPATH"] = os.pathsep.join(x for x in (str(ready.REPO / "src"), env.get("PYTHONPATH")) if x)
    group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
             else {"start_new_session": True})
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as out:
        t0 = time.perf_counter()
        try:
            p = subprocess.Popen([*command, "demo", folder], stdin=subprocess.DEVNULL, stdout=out,
                                 stderr=subprocess.STDOUT, env=env, **group)
        except OSError as e:
            raise Failed(f"could not start {command[0]}: {e}") from None
        try:
            p.wait(timeout)
            secs = time.perf_counter() - t0
        except subprocess.TimeoutExpired:
            secs = None
        finally:
            ready._stop(p)                      # the group: nothing it started outlives it
            out.seek(0)
            text = out.read().rstrip()
            if text:
                print(text, flush=True)
    if secs is None:
        raise Failed(f"anora demo was stopped after {timeout:g} s")
    if p.returncode != 0:
        raise Failed(f"anora demo exited {p.returncode}")
    return secs


def time_ready(project: str, command: list[str], timeout: float, runs: int) -> tuple[float, str]:
    """The slowest of runs times from `anora open` to its first 200 (ready.once), with a note naming the median."""
    times = []
    for _ in range(runs):
        try:
            times.append(ready.once(project, ready.free_port(), timeout, command))
        except ready.NotReady as e:
            raise Failed(str(e)) from None
    return max(times), f"slowest of {runs} runs; median {statistics.median(times):.2f} s"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="budgets.py", description=__doc__.split("\n\n")[0])
    machine = ap.add_mutually_exclusive_group()
    machine.add_argument("--ci", action="store_true", help="--demo's bound in CI (15 s)")
    machine.add_argument("--reference", action="store_true", help="--demo's bound on the reference machines (5 s)")
    ap.add_argument("--demo", metavar="FOLDER", help="time `anora demo FOLDER` and leave the sample there")
    ap.add_argument("--wheel", metavar="PATH", action="append", default=[], help="check this wheel's size")
    ap.add_argument("--ready", metavar="PROJECT", help="time `anora open` on PROJECT with tools/perf/ready.py")
    ap.add_argument("--runs", type=int, default=5, help="--ready's runs (default 5)")
    ap.add_argument("--timeout", type=float, default=None,
                    help=f"seconds a demo (default {DEMO_TIMEOUT}) or a ready run (default 60) may take")
    ap.add_argument("--anora", default=None, help="the command that runs Anora (default: this Python, this checkout)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:                     # argparse's usage error (2), or --help (0)
        return int(e.code or 0)
    if not (args.demo or args.wheel or args.ready):
        ap.print_usage(sys.stderr)
        print("budgets.py: nothing to check: give --demo, --wheel or --ready", file=sys.stderr)
        return 2
    if args.demo and not (args.ci or args.reference):
        print("budgets.py: --demo needs --ci or --reference (15 s or 5 s)", file=sys.stderr)
        return 2
    if (args.timeout is not None and args.timeout <= 0) or args.runs < 1:
        print("budgets.py: --timeout and --runs must be positive", file=sys.stderr)
        return 2
    for path in args.wheel:
        if not Path(path).is_file():
            print(f"budgets.py: no wheel at {path}", file=sys.stderr)
            return 2
    command = ready.split_command(args.anora) if args.anora else ready.anora_command()

    ok = True
    try:
        if args.demo:
            budget = BUDGETS["demo-ci" if args.ci else "demo-reference"]
            try:
                ok &= report(budget, time_demo(args.demo, command, args.timeout or DEMO_TIMEOUT))
            except Failed as e:
                ok &= failed(budget, str(e))
        if args.ready:
            try:
                ok &= report(BUDGETS["ready"], *time_ready(args.ready, command, args.timeout or 60, args.runs))
            except Failed as e:
                ok &= failed(BUDGETS["ready"], str(e))
    except KeyboardInterrupt:
        print("budgets.py: stopped (Ctrl+C); what it started was stopped", file=sys.stderr)
        return 130
    for path in args.wheel:
        ok &= report(BUDGETS["wheel"], Path(path).stat().st_size, Path(path).name)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
