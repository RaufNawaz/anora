"""Run the generated Python, Stata and R code and compare what each prints with the viewer's estimates.

For every specification that was not refused and is not at hexagon level, the generated code is
written to a temporary directory and run; each named term's coefficient and standard error
(constant, x1.., c1..; the fixed-effect dummies are not compared) must agree with
golden["runSpec"]["terms"] (`b`, and `seC` when the spec's se is "classical", else `seR`) to
relative 1e-6, and the number of units used must equal runSpec["n"].

The Stata and R tests are marked `stata` and `rlang`. They skip, saying exactly what was missing,
when the program or an R package is not found; they never pass without comparing numbers. The
generators are not changed for the run: a few lines are appended to the copy that is run, to print
the estimates at full precision. Running and parsing live in anora.codegen.runlocal.
"""
from __future__ import annotations

import goldens
import pytest
from pk import pk_context

from anora.codegen import runlocal
from anora.codegen.r import r_code
from anora.external import find_rscript, find_stata, rscript_places, stata_places

REL = 1e-6
TIMEOUT = 300.0
CASES = goldens.spec_names(include_refused=False, include_hex=False)


def _golden(name: str) -> dict:
    g = goldens.load(f"specs/{name}.json.gz")
    assert g.get("entry") is not None, f"{name}: the golden has no entry"
    return g


def _compare(lang: str, name: str, got: dict, g: dict) -> float:
    """Assert every named term agrees with runSpec to REL; return the largest relative difference."""
    assert runlocal.REL == REL
    res = runlocal.compare({**g["runSpec"], "spec": g["entry"]["spec"]}, got)
    assert res["ok"], f"{lang} {name}: " + "; ".join(res["problems"])
    print(f"\n{lang} {name}: largest relative difference {res['worst']:.3g}")
    return res["worst"]


def _run(fn, name, *args, **kw) -> dict:
    try:
        return fn(*args, **kw)
    except runlocal.RunError as e:
        pytest.fail(f"{name}: {e}")


@pytest.mark.parametrize("name", CASES)
def test_python(name, tmp_path):
    g = _golden(name)
    got = _run(runlocal.run_python, name, g["entry"], pk_context(), tmp_path, TIMEOUT)
    _compare("python", name, got, g)


@pytest.mark.stata
@pytest.mark.parametrize("name", CASES)
def test_stata(name, tmp_path):
    stata = find_stata()
    if stata is None:
        pytest.skip("Stata not found: looked for " + ", ".join(stata_places()))
    g = _golden(name)
    got = _run(runlocal.run_stata, name, g["entry"], pk_context(), tmp_path, TIMEOUT, stata)
    print(f"\nstata {name}: ran in {got['seconds']:.2f} s")
    _compare("stata", name, got, g)


@pytest.mark.rlang
@pytest.mark.parametrize("name", CASES)
def test_r(name, tmp_path):
    rscript = find_rscript()
    if rscript is None:
        pytest.skip("Rscript not found: looked for " + ", ".join(rscript_places()))
    g = _golden(name)
    code = r_code(pk_context(), g["entry"])
    missing = runlocal.r_missing(str(rscript), tuple(runlocal.r_packages(code)))
    if missing:
        pytest.skip(f"R package(s) missing: {', '.join(missing)} (not installed for {rscript})")
    got = _run(runlocal.run_r, name, g["entry"], pk_context(), tmp_path, TIMEOUT, rscript)
    _compare("R", name, got, g)
