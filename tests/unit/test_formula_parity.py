"""The line each emitter writes, run in its own program on a small table, equals anora.formula.evaluate: for every
operator and function, with zeros, negatives and missing values in the table so that division by zero, the log of
zero or less and missing inputs are all met. Python always; Stata and R are marked `stata` and `rlang` and skip,
saying what was missing, without them. Stata reads the table with asdouble, as the workbench's table lines do."""
from __future__ import annotations

import math
import re
import subprocess

import numpy as np
import pandas as pd
import pytest

from anora.external import find_rscript, find_stata, rscript_places, run_stata, stata_places
from anora.formula import emit, evaluate, parse
from anora.stats.context import UnitTable

T = UnitTable(unit="district", ids=[f"u{i}" for i in range(8)], names=[f"U {i}" for i in range(8)], columns={
    "a": [1, 2, 0, -1.5, None, 4, 0.5, 3],
    "b": [2, 0, 3, 2.5, 1, None, -2, 0.5],
    "c": [0, 1, 1, 0, None, 1, 2, 0],
    "n": [3, 0, 1, 2, 5, 1, 4, 2],                     # whole numbers, no gap: an integer column in R and pandas
})
CASES = [
    "a + b", "a - b * 2", "(a + b) * c - n / (a * b)", "a / b", "1 / (a / b)", "n / 0 + 1", "-a ^ 2", "a ^ b ^ c",
    "a ^ 0.5", "b ^ -1", "n ^ -1", "a ^ 0", "1 ^ b", "2 ^ a", "(-2) ^ n", "a ^ log(0)",
    "log(a)", "log(a / b)", "log1p(a)", "asinh(a)", "exp(a * 1000)", "exp(-1 / b)", "sqrt(a)", "abs(a) + asinh(0)",
    "min(a, b, 1)", "max(a, b)", "max(1 / b, a)",
    "a == 2", "a != 2", "a < b", "a <= 1", "a > b", "a >= log(b)", "(a > b) + 1", "n == 2", "mean(a) > 1.5",
    "if(c, a, b)", "if(a > b, a, log(b))", "if(1 / b, a, 7)",
    "missing(a / b)", "missing(a) + 1", "a + 1 / 0", "7 * 2",
    "mean(a)", "sd(a / b)", "z(a)", "z(a - mean(a))", "rank(c)", "rank(n)", "share(a)", "share(c) * 10",
    "a - mean(a)", "exp(mean(a))", "1 / sd(c - c)", "share(b - b)",
]


def want(rhs: str) -> list[float | None]:
    """Anora's own values for `y = rhs`."""
    with np.errstate(all="ignore"):
        return evaluate(parse(f"y = {rhs}"), T)


def same(got, expected) -> bool:
    """Equal to 1e-12, missing where missing (a program's NaN or empty cell counts as missing)."""
    got = [None if g is None or (isinstance(g, float) and math.isnan(g)) else float(g) for g in got]
    return len(got) == len(expected) and all(
        (g is None) == (w is None) and (g is None or math.isclose(g, w, rel_tol=1e-12, abs_tol=1e-12))
        for g, w in zip(got, expected))


def frame() -> pd.DataFrame:
    """The table as the workbench hands it to Python, rows labelled as if some had been dropped."""
    d = pd.DataFrame({k: [np.nan if v is None else v for v in col] for k, col in T.columns.items()},
                     index=range(10, 18))
    d["n"] = d["n"].astype("int64")
    return d


def write_csv(path) -> None:
    """The table as a CSV: repr of each float (Stata misreads numpy's), an empty cell for missing."""
    keys = list(T.columns)
    rows = [",".join(["id", *keys])] + [
        ",".join([T.ids[i], *("" if T.columns[k][i] is None else repr(float(T.columns[k][i])) for k in keys)])
        for i in range(len(T))]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def mismatches(out: pd.DataFrame) -> list[str]:
    """Each case whose column y<k> in out differs from Anora's values."""
    return [f"y = {rhs}: got {out[f'y{k}'].tolist()}, want {want(rhs)}"
            for k, rhs in enumerate(CASES) if not same(out[f"y{k}"].tolist(), want(rhs))]


@pytest.mark.parametrize("rhs", CASES)
def test_python(rhs):
    d = frame()
    line = emit(parse(f"y = {rhs}"), "python")
    with np.errstate(all="ignore"):
        exec(line, {"np": np, "pd": pd, "d": d})  # noqa: S102 - the line Anora wrote, as a script would run it
    assert same(d["y"].tolist(), want(rhs)), line


@pytest.mark.stata
def test_stata(tmp_path):
    stata = find_stata()
    if stata is None:
        pytest.skip("Stata not found: looked for " + ", ".join(stata_places()))
    write_csv(tmp_path / "t.csv")
    lines = ['import delimited using "t.csv", clear asdouble varnames(1)']
    lines += [emit(parse(f"y{k} = {rhs}"), "stata") for k, rhs in enumerate(CASES)]
    lines += ["format y* %21.17g", 'export delimited id y* using "out.csv", datafmt replace']
    (tmp_path / "f.do").write_text("\n".join(lines) + "\n", encoding="utf-8")
    log = run_stata(tmp_path / "f.do", timeout=120, stata=stata).read_text(encoding="utf-8", errors="replace")
    assert not re.search(r"^r\(\d+\);", log, re.MULTILINE), log[-3000:]
    assert mismatches(pd.read_csv(tmp_path / "out.csv")) == []


@pytest.mark.rlang
def test_r(tmp_path):
    rscript = find_rscript()
    if rscript is None:
        pytest.skip("Rscript not found: looked for " + ", ".join(rscript_places()))
    write_csv(tmp_path / "t.csv")
    lines = ['d <- read.csv("t.csv")'] + [emit(parse(f"y{k} = {rhs}"), "r") for k, rhs in enumerate(CASES)]
    lines += ['write.csv(d, "out.csv", row.names = FALSE)']
    (tmp_path / "f.R").write_text("\n".join(lines) + "\n", encoding="utf-8")
    r = subprocess.run([str(rscript), "f.R"], check=False, cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    assert mismatches(pd.read_csv(tmp_path / "out.csv")) == []
