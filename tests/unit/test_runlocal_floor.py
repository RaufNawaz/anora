"""The rerun floor (Rauf, 27 December 2026; docs/PLAN_1_0.md "What Rauf must decide"): a rerun's number agrees with the
log's when the relative test passes (REL = 1e-6, unchanged) or |a - b| <= ABS = 1e-12, whichever passes. A value near
zero has no relative digits to agree in: the course lane's hand-in, a z-scored outcome with province fixed effects, had
its constant at 3.5e-16 in the rerun and -2.9e-16 in the log, and was refused. The floor is not a loose tolerance: 1e-10
against 0 is still refused, and so is a real difference (1e-3 relative on a coefficient of 0.5).

One rule, in anora.codegen.runlocal (agree, compare) and in verify_package.py (stdlib, written into every package), the
two checked here alike, the second also under a bare Python with no numpy.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from anora.codegen import runlocal as rl
from anora.export import verify_package as vp

LOG_CONST, RUN_CONST = -2.9e-16, 3.5e-16


def entry(const: float = LOG_CONST, x: float = 0.5) -> dict:
    """A logged test: a constant near zero (the z-scored outcome) and one coefficient, robust SEs."""
    return {"id": 3, "n": 120, "spec": {"se": "robust"},
            "terms": [{"role": "const", "b": const, "seR": 0.05}, {"role": "x", "b": x, "seR": 0.1}]}


def got(const: float = RUN_CONST, x: float = 0.5) -> dict:
    return {"n": 120, "terms": {"constant": (const, 0.05), "x1": (x, 0.1)}}


def printed(g: dict) -> str:
    """What the generated Python prints for got g."""
    return f"N = {g['n']}\n" + "".join(f"{k} {b!r} {se!r}\n" for k, (b, se) in g["terms"].items())


CASES = {   # name: (log entry, rerun, agrees)
    "near-zero constant": (entry(), got(), True),
    "real difference": (entry(), got(x=0.5 * (1 + 1e-3)), False),
    "1e-10 against 0": (entry(const=0.0), got(const=1e-10), False),
    "both zero": (entry(const=0.0), got(const=0.0), True),
}


def test_the_rule():
    assert rl.REL == 1e-6 and rl.ABS == 1e-12 and vp.REL == rl.REL and vp.ABS == rl.ABS
    assert rl.agree(RUN_CONST, LOG_CONST) == "absolute"           # relative difference 1.8: refused before
    assert rl.rel(RUN_CONST, LOG_CONST) > 1
    assert rl.agree(0.5 + 1e-8, 0.5) == "relative"
    assert rl.agree(1e-10, 0.0) is None and rl.agree(0.5005, 0.5) is None
    assert rl.agree(float("nan"), 0.0) is None and rl.agree(float("nan"), float("nan")) is None
    for a, b in ((RUN_CONST, LOG_CONST), (0.5 + 1e-8, 0.5), (1e-10, 0.0), (0.5005, 0.5), (0.0, 0.0)):
        assert vp.agree(a, b) == rl.agree(a, b)


@pytest.mark.parametrize("name", CASES)
def test_runlocal_compare(name):
    e, g, ok = CASES[name]
    res = rl.compare(e, g, floor=rl.ABS)
    assert res["ok"] is ok, res["problems"]
    if name == "near-zero constant":
        assert res["floor"] == ["constant b"]
        assert res["worst"] <= rl.REL                  # the largest relative difference of the terms judged relatively
        assert rl.floor_note(res["floor"]) == "constant b agrees within 1e-12 absolute"
    if not ok:
        (p,) = res["problems"]
        assert "relative difference" in p and "absolute difference" in p
        assert "relative 1e-6" in p and "absolute 1e-12" in p           # the refusal names both tests


@pytest.mark.parametrize("name", CASES)
def test_verify_package_compare(name):
    e, g, ok = CASES[name]
    problems, floor = vp.compare(e, printed(g))
    assert (not problems) is ok, problems
    assert floor == (["constant b"] if e["terms"][0]["b"] == LOG_CONST else [])    # the constant near zero
    if not ok:
        assert "relative 1e-6" in problems[0] and "absolute 1e-12" in problems[0]


def test_verify_package_under_a_bare_python(tmp_path):
    """python -I -S (no site-packages: no numpy, no Anora) loads verify_package.py and applies the same rule."""
    script = tmp_path / "probe.py"
    script.write_text(
        "import importlib.util, json, sys\n"
        "s = importlib.util.spec_from_file_location('vp', sys.argv[1]); vp = importlib.util.module_from_spec(s)\n"
        "s.loader.exec_module(vp)\n"
        "assert importlib.util.find_spec('numpy') is None\n"
        "cases = json.loads(sys.argv[2])\n"
        "print(json.dumps([vp.compare(e, out) for e, out in cases]))\n", encoding="utf-8")
    cases = [(e, printed(g)) for e, g, _ in CASES.values()]
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    p = subprocess.run([sys.executable, "-I", "-S", str(script), vp.__file__, json.dumps(cases)], capture_output=True,
                       text=True, env=env, check=False)
    assert p.returncode == 0, p.stderr
    res = json.loads(p.stdout)
    assert [not problems for problems, _ in res] == [ok for _, _, ok in CASES.values()]
    assert res[0][1] == ["constant b"]


def test_verify_package_pass_line_names_the_floor(tmp_path, monkeypatch):
    """check_python's PASS line says which test passed by the floor, and its rule names both tests."""
    pkg = tmp_path / "pkg"
    (pkg / "results").mkdir(parents=True)
    (pkg / "code" / "python").mkdir(parents=True)
    (pkg / "results" / "log.jsonl").write_text(json.dumps(entry()) + "\n", encoding="utf-8")
    (pkg / "code" / "python" / "test_3.py").write_text(f"print({printed(got())!r}, end='')\n", encoding="utf-8")
    monkeypatch.setattr(vp, "find_spec", lambda m: True)            # the script needs none of pandas & co.
    result, detail = vp.check_python(str(pkg), 60)
    assert result == "PASS", detail
    assert "relative 1e-6 or absolute 1e-12" in detail and "test_3: constant b agrees within 1e-12 absolute" in detail
    (pkg / "code" / "python" / "test_3.py").write_text(f"print({printed(got(const=1e-10))!r}, end='')\n",
                                                       encoding="utf-8")
    (pkg / "results" / "log.jsonl").write_text(json.dumps(entry(const=0.0)) + "\n", encoding="utf-8")
    result, detail = vp.check_python(str(pkg), 60)
    assert result == "FAIL" and "absolute 1e-12" in detail


def test_the_floor_is_opt_in():
    """compare's default is relative REL alone, as the parity test (tests/parity/test_codegen_run.py, registered at
    REL=1e-6) calls it: the floor is the reruns' (jobs.run_local, anora verify), passed as floor=ABS."""
    e, g, _ = CASES["near-zero constant"]
    res = rl.compare(e, g)
    assert not res["ok"] and res["floor"] == []
    (p,) = res["problems"]
    assert "relative 1e-6" in p and "absolute 1e-12" not in p
    assert rl.compare(e, g, floor=rl.ABS)["ok"]


def test_the_reruns_pass_the_floor():
    """jobs.run_local and anora verify's run_script compare with floor=ABS."""
    import inspect

    from anora.analysis import jobs
    from anora.export import verify as vf
    for fn in (jobs.run_local, vf.run_script):
        assert "floor=runlocal.ABS" in inspect.getsource(fn) or "floor=rl.ABS" in inspect.getsource(fn), fn


def test_the_course_grading_uses_the_same_rule():
    from anora import course as cs
    assert cs._close(RUN_CONST, LOG_CONST, cs.TOL) and not cs._close(1e-10, 0.0, cs.TOL)
    assert not cs._close(0.5005, 0.5, cs.TOL) and cs._close(0.5 + 1e-8, 0.5, cs.TOL)


@pytest.mark.parametrize("b, want, tol", [(2.0, 1.0, 0.5), (1.111, 1.0, 0.1), (1000.0, 1.0, 1.0), (1.0526, 1.0, 0.05)])
def test_the_course_tolerance_is_relative_to_the_answer(b, want, tol):
    """A lecturer's --tol is relative to the answer (docs/TEACHING.md), not to the larger of the two: a student further
    from the answer does not get a looser test. The floor is added, nothing else."""
    from anora import course as cs
    assert not cs._close(b, want, tol)
    assert cs._close(want * (1 + tol * 0.99), want, tol) and cs._close(want * (1 - tol * 0.99), want, tol)


def test_the_docs_state_the_rule():
    root = Path(__file__).resolve().parents[2]
    for f in ("src/anora/export/verify_package.py", "src/anora/export/verify.py", "src/anora/cli.py"):
        text = (root / f).read_text(encoding="utf-8")
        assert "absolute 1e-12" in text, f


def test_anora_verify_and_the_referee_report_name_the_floor(tmp_path, monkeypatch):
    """anora verify's PASS row says which numbers agreed by the floor; the referee report (anora submit) sums the rows
    up by language and keeps that, under the rule in both its tests."""
    from anora.export import submit as sb
    from anora.export import verify as vf
    root = tmp_path / "pkg"
    (root / "results").mkdir(parents=True)
    (root / "code" / "python").mkdir(parents=True)
    log = [entry() | {"id": 3}, entry(const=0.25) | {"id": 4}]
    (root / "results" / "log.jsonl").write_text("".join(json.dumps(e) + "\n" for e in log), encoding="utf-8")
    for e in log:
        (root / "code" / "python" / f"test_{e['id']}.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(vf, "read_log_file", lambda p: log)
    monkeypatch.setattr(vf, "_program", lambda lang: ("python", None))
    runs = {3: got(), 4: got(const=0.25)}
    monkeypatch.setattr(vf, "run_script", lambda s, e, lang, exe, t: {**rl.compare(e, runs[e["id"]], floor=rl.ABS),
                                                                         "seconds": 0.1})
    rows = vf.check_runs(root, ("python",), 60)
    assert [r["result"] for r in rows] == ["PASS", "PASS"]
    assert "constant b agrees within 1e-12 absolute" in rows[0]["detail"] and rows[0]["floor"] == ["constant b"]
    assert "absolute" not in rows[1]["detail"].split("of the log")[1] and "floor" not in rows[1]
    (summary,) = [r for r in sb._verify_rows(rows) if r["check"] == "run python"]
    assert summary["result"] == "PASS"
    assert summary["detail"] == ("2 of 2 tests reproduce the log's N and estimates to a relative 1e-6 or absolute "
                                 "1e-12; #3: constant b agrees within 1e-12 absolute")


def test_the_sample_study_names_a_floor_pass():
    from anora.sample import study
    line = study.reruns({3: {"ok": True, "floor": ["constant b"]}, 4: {"ok": True}})
    assert line[3].startswith("Python agrees to 1e-6 (constant b agrees within 1e-12 absolute) · ")
    assert line[4].startswith("Python agrees to 1e-6 · ")
