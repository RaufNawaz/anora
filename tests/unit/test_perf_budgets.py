"""tools/perf/budgets.py, the plan's machine-independent performance budgets as a check (PLAN_1_0 P5's budgets row and
"Performance budgets": "only the sample's CI bound fails a push"). It times `anora demo FOLDER` against the sample's
bound (15 s in CI, 5 s on the reference machines), checks a wheel's size against 10 MB and times "Server ready"
through tools/perf/ready.py against 3 s; it prints measured against budget per row and exits 1 when any is over or
failed, 0 when all are within, 2 on a usage error. The budgets are read from docs/PLAN_1_0.md's table, so a test
here holds each number to its row there."""
from __future__ import annotations

import importlib.util
import os
import re
import shlex
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PLAN = REPO / "docs" / "PLAN_1_0.md"


def _tool():
    spec = importlib.util.spec_from_file_location("perf_budgets", REPO / "tools" / "perf" / "budgets.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fake(tmp_path: Path, body: str, nt: bool = os.name == "nt") -> str:
    """A stand-in for Anora: `demo FOLDER` is appended to it, so sys.argv[-1] is the folder. The body is a file, not
    `-c`, and the words are quoted as ready.split_command reads them on this OS (on Windows it cannot read POSIX
    quoting, so a `-c` body with a quote in it was cut there)."""
    script = tmp_path / "fake_anora.py"
    script.write_text(body, encoding="utf-8")
    words = [sys.executable, str(script)]
    return " ".join(f'"{w}"' for w in words) if nt else shlex.join(words)


FAST = ("import pathlib, sys; f = pathlib.Path(sys.argv[-1]); f.mkdir(parents=True); "
        "(f / 'anora.toml').write_text(''); print('sample written')")
SLOW = "import time; time.sleep(1.0); print('slow sample written')"
FAILING = "import sys; print('no sample: the folder is not empty'); sys.exit(3)"


def _row(name: str) -> str:
    rows = [line for line in PLAN.read_text(encoding="utf-8").splitlines() if line.startswith(f"| {name} ")]
    assert len(rows) == 1, (name, rows)
    return rows[0]


def test_every_budget_is_the_plans_number_in_its_row():
    b = _tool().BUDGETS
    assert "| 5 s (CI: 15 s) |" in _row("Sample built offline")
    assert (b["demo-reference"].limit, b["demo-ci"].limit) == (5, 15)
    assert "| 10 MB (Call) |" in _row("Wheel")
    assert b["wheel"].limit == 10_000_000 and b["wheel"].unit == "bytes"
    assert "| 3 s |" in _row("Server ready (`anora open` to first answer)")
    assert b["ready"].limit == 3
    assert "only the sample's CI bound fails a push" in PLAN.read_text(encoding="utf-8")
    for budget in b.values():
        assert budget.row and _row(budget.row)        # each names the plan's row it comes from


def test_a_fast_demo_is_within_and_leaves_the_project(tmp_path, capsys):
    folder = tmp_path / "sample"
    assert _tool().main(["--ci", "--demo", str(folder), "--anora", _fake(tmp_path, FAST)]) == 0
    out = capsys.readouterr().out
    assert "sample written" in out
    assert re.search(r"Sample built offline \(CI\): \d+\.\d\d s, budget 15 s: within", out), out
    assert (folder / "anora.toml").is_file()


def test_a_slow_demo_is_over_and_exits_1(tmp_path, capsys, monkeypatch):
    budgets = _tool()
    monkeypatch.setitem(budgets.BUDGETS, "demo-ci", budgets.BUDGETS["demo-ci"]._replace(limit=0.5))
    assert budgets.main(["--ci", "--demo", str(tmp_path / "s"), "--anora", _fake(tmp_path, SLOW)]) == 1
    out = capsys.readouterr().out
    assert "slow sample written" in out
    assert re.search(r"Sample built offline \(CI\): 1\.\d\d s, budget 0\.5 s: OVER", out), out


def test_the_reference_bound_is_5_s(tmp_path, capsys, monkeypatch):
    budgets = _tool()
    monkeypatch.setitem(budgets.BUDGETS, "demo-reference", budgets.BUDGETS["demo-reference"]._replace(limit=0.5))
    assert budgets.main(["--reference", "--demo", str(tmp_path / "s"), "--anora", _fake(tmp_path, SLOW)]) == 1
    assert "Sample built offline (reference machines)" in capsys.readouterr().out
    assert budgets.main(["--ci", "--demo", str(tmp_path / "t"), "--anora", _fake(tmp_path, SLOW)]) == 0


def test_a_failing_demo_fails_with_its_output_and_is_never_within(tmp_path, capsys):
    assert _tool().main(["--ci", "--demo", str(tmp_path / "s"), "--anora", _fake(tmp_path, FAILING)]) == 1
    cap = capsys.readouterr()
    text = cap.out + cap.err
    assert "no sample: the folder is not empty" in text
    assert "exited 3" in text and "FAILED" in text and ": within" not in text


def test_the_fakes_are_read_as_windows_reads_them(tmp_path, capsys, monkeypatch):
    budgets = _tool()
    split = budgets.ready.split_command
    monkeypatch.setattr(budgets.ready, "split_command", lambda text: split(text, nt=True))
    assert budgets.main(["--ci", "--demo", str(tmp_path / "s"), "--anora", _fake(tmp_path, FAST, nt=True)]) == 0
    assert "sample written" in capsys.readouterr().out
    assert budgets.main(["--ci", "--demo", str(tmp_path / "t"), "--anora", _fake(tmp_path, FAILING, nt=True)]) == 1
    assert "no sample: the folder is not empty" in capsys.readouterr().out


def test_a_demo_that_cannot_start_fails_without_a_traceback(tmp_path, capsys):
    assert _tool().main(["--ci", "--demo", str(tmp_path / "s"), "--anora", str(tmp_path / "no_such_anora")]) == 1
    cap = capsys.readouterr()
    assert "could not start" in cap.out + cap.err and ": within" not in cap.out


def test_a_demo_that_hangs_is_stopped_and_fails(tmp_path, capsys):
    hang = _fake(tmp_path, "import time; print('hanging', flush=True); time.sleep(600)")
    assert _tool().main(["--ci", "--demo", str(tmp_path / "s"), "--anora", hang, "--timeout", "1"]) == 1
    cap = capsys.readouterr()
    assert "stopped after 1 s" in cap.out + cap.err and "hanging" in cap.out + cap.err


def test_a_wheel_just_under_and_just_over_the_bound(tmp_path, capsys):
    budgets = _tool()
    limit = budgets.BUDGETS["wheel"].limit
    under, over = tmp_path / "under.whl", tmp_path / "over.whl"
    with open(under, "wb") as f:
        f.truncate(limit)                               # exactly the bound is within
    with open(over, "wb") as f:
        f.truncate(limit + 1)
    assert budgets.main(["--wheel", str(under)]) == 0
    assert "Wheel: 10,000,000 bytes, budget 10,000,000 bytes: within" in capsys.readouterr().out
    assert budgets.main(["--wheel", str(over)]) == 1
    assert "Wheel: 10,000,001 bytes, budget 10,000,000 bytes: OVER" in capsys.readouterr().out
    assert budgets.main(["--wheel", str(under), "--wheel", str(over)]) == 1   # one over is enough


@pytest.mark.skipif(os.name == "nt", reason="ready.py's stand-in uses a POSIX shell's quoting")
def test_ready_uses_ready_py_and_a_server_that_never_answers_fails(tmp_path, capsys):
    budgets = _tool()
    never = _fake(tmp_path, "import time; time.sleep(600)")
    assert budgets.main(["--ready", str(tmp_path), "--anora", never, "--timeout", "1", "--runs", "1"]) == 1
    cap = capsys.readouterr()
    assert "timed out" in cap.out + cap.err and "FAILED" in cap.out and ": within" not in cap.out


def test_ready_compares_the_slowest_run(tmp_path, capsys, monkeypatch):
    budgets = _tool()
    times = iter([1.0, 2.5, 3.5])
    monkeypatch.setattr(budgets.ready, "once", lambda *a, **k: next(times))
    assert budgets.main(["--ready", str(tmp_path), "--runs", "3"]) == 1
    out = capsys.readouterr().out
    assert "Server ready: 3.50 s, budget 3 s: OVER (slowest of 3 runs; median 2.50 s)" in out
    times = iter([1.0, 2.0])
    assert budgets.main(["--ready", str(tmp_path), "--runs", "2"]) == 0


@pytest.mark.parametrize("argv", [
    [],                                                 # nothing asked
    ["--demo", "x"],                                    # which machine's bound?
    ["--ci", "--reference", "--demo", "x"],
    ["--ci"],
    ["--wheel", "no_such.whl"],
    ["--ci", "--demo", "x", "--timeout", "0"],
])
def test_usage_errors_exit_2(argv, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert _tool().main(argv) == 2


def test_the_workflows_call_it():
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    browser = ci.split("\n  browser:\n", 1)[1]
    assert 'python tools/perf/budgets.py --ci --demo "$PROJECT"' in browser
    assert 'anora demo "$PROJECT"' not in browser       # the bare, untimed demo is gone
    assert 'tools/ci/browser_checks.sh "$PROJECT" shots' in browser
    wheel = (REPO / ".github" / "workflows" / "wheel.yml").read_text(encoding="utf-8")
    assert "tools/perf/budgets.py --wheel" in wheel
