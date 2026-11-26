"""Run the generated Python, Stata and R code and compare what each prints with the viewer's estimates.

For every specification that was not refused and is not at hexagon level, the generated code is
written to a temporary directory and run; each named term's coefficient and standard error
(constant, x1.., c1..; the fixed-effect dummies are not compared) must agree with
golden["runSpec"]["terms"] (`b`, and `seC` when the spec's se is "classical", else `seR`) to
relative 1e-6, and the number of units used must equal runSpec["n"].

The Stata and R tests are marked `stata` and `rlang`. They skip, saying exactly what was missing,
when the program or an R package is not found; they never pass without comparing numbers. The
generators are not changed for the run: a few lines are appended to the copy that is run, to print
the estimates at full precision.
"""
from __future__ import annotations

import re
import subprocess
import sys
import time
from functools import cache

import goldens
import pytest
from pk import pk_context

from anora.codegen.python import python_code
from anora.codegen.r import r_code
from anora.codegen.stata import stata_code
from anora.external import find_rscript, find_stata, rscript_places, run_stata, stata_places

REL = 1e-6
TIMEOUT = 300.0
CASES = goldens.spec_names(include_refused=False, include_hex=False)

_TERM = re.compile(r"^ANORA_TERM\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
_N = re.compile(r"^ANORA_N\s+(\d+)\s*$")


def _golden(name: str) -> dict:
    g = goldens.load(f"specs/{name}.json.gz")
    assert g.get("entry") is not None, f"{name}: the golden has no entry"
    return g


def _want(g: dict) -> tuple[int, dict[str, tuple[float, float]]]:
    """runSpec's n and {term name: (b, se)}, the terms named as in the generated code."""
    se = "seC" if g["entry"]["spec"]["se"] == "classical" else "seR"
    seen: dict[str, int] = {}
    out = {}
    for t in g["runSpec"]["terms"]:
        if t["role"] == "const":
            nm = "constant"
        else:
            seen[t["role"]] = seen.get(t["role"], 0) + 1
            nm = f"{t['role']}{seen[t['role']]}"
        out[nm] = (t["b"], t[se])
    return g["runSpec"]["n"], out


def _rel(a: float, b: float) -> float:
    m = max(abs(a), abs(b))
    return 0.0 if m == 0 else abs(a - b) / m


def _compare(lang: str, name: str, n: int | None, got: dict[str, tuple[float, float]], g: dict) -> float:
    """Assert every named term agrees to REL; return the largest relative difference."""
    want_n, want = _want(g)
    assert n == want_n, f"{lang} {name}: N = {n}, the viewer used {want_n}"
    assert set(got) == set(want), f"{lang} {name}: printed terms {sorted(got)}, expected {sorted(want)}"
    worst, bad = 0.0, []
    for nm, (wb, wse) in want.items():
        gb, gse = got[nm]
        for what, a, w in (("b", gb, wb), ("se", gse, wse)):
            r = _rel(a, w)
            worst = max(worst, r)
            if not r <= REL:
                bad.append(f"{nm} {what}: got {a!r}, viewer {w!r} (relative difference {r:.3g})")
    assert not bad, f"{lang} {name}: " + "; ".join(bad)
    print(f"\n{lang} {name}: largest relative difference {worst:.3g}")
    return worst


def _parse_number(lang: str, text: str) -> float:
    try:
        return float(text)
    except ValueError:
        pytest.fail(f"{lang}: could not read a number from {text!r}")


# ---------------------------------------------------------------------------------------------- Python


@pytest.mark.parametrize("name", CASES)
def test_python(name, tmp_path):
    g = _golden(name)
    script = tmp_path / "replicate.py"
    script.write_text(python_code(pk_context(), g["entry"]), encoding="utf-8", newline="\n")
    p = subprocess.run(
        [sys.executable, str(script)], cwd=str(tmp_path), capture_output=True, timeout=TIMEOUT,
        encoding="utf-8", errors="replace", check=False,
    )
    assert p.returncode == 0, f"python {name}: exit code {p.returncode}\n{p.stdout}\n{p.stderr}"
    n, got = None, {}
    for line in p.stdout.splitlines():
        m = re.match(r"^N = (\d+)$", line)
        if m:
            n = int(m.group(1))
        m = re.match(r"^(constant|[xc]\d+) (\S+) (\S+)$", line)
        if m:
            got[m.group(1)] = (_parse_number("python", m.group(2)), _parse_number("python", m.group(3)))
    _compare("python", name, n, got, g)


# ---------------------------------------------------------------------------------------------- Stata


def _stata_tail(g: dict) -> str:
    """Lines appended to the copy that is run: N and each named term's _b and _se at 17 digits."""
    _, want = _want(g)
    lines = [
        "",
        "* Appended by tests/parity/test_codegen_run.py: the estimates at full precision",
        "set linesize 255",
        'display "ANORA_N " %12.0f e(N)',
    ]
    for nm in want:
        v = "_cons" if nm == "constant" else nm
        lines.append(f'display "ANORA_TERM {nm} " %24.17g _b[{v}] " " %24.17g _se[{v}]')
    return "\n".join(lines) + "\n"


@pytest.mark.stata
@pytest.mark.parametrize("name", CASES)
def test_stata(name, tmp_path):
    stata = find_stata()
    if stata is None:
        pytest.skip("Stata not found: looked for " + ", ".join(stata_places()))
    g = _golden(name)
    do = tmp_path / "replicate.do"
    code = stata_code(pk_context(), g["entry"]) + "\n" + _stata_tail(g)
    do.write_text(code, encoding="utf-8", newline="\n")
    t0 = time.perf_counter()
    log = run_stata(do, TIMEOUT, stata)
    secs = time.perf_counter() - t0
    text = log.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if re.match(r"^r\(\d+\);", line):
            context = "\n".join(lines[max(0, i - 25):i + 1])
            pytest.fail(f"stata {name}: the do-file stopped with {line}\n{context}")
    n, got = None, {}
    for line in lines:
        m = _N.match(line)
        if m:
            n = int(m.group(1))
        m = _TERM.match(line)
        if m:
            got[m.group(1)] = (_parse_number("stata", m.group(2)), _parse_number("stata", m.group(3)))
    print(f"\nstata {name}: ran in {secs:.2f} s")
    _compare("stata", name, n, got, g)


# ---------------------------------------------------------------------------------------------- R


def _r_packages(code: str) -> list[str]:
    """Packages the R code loads or calls (library(p), p::f), outside comment lines."""
    found: list[str] = []
    for line in code.splitlines():
        if line.lstrip().startswith("#"):
            continue
        names = re.findall(r"\blibrary\(([A-Za-z][\w.]*)\)", line) + re.findall(r"\b([A-Za-z][\w.]*)::", line)
        for p in names:
            if p not in found:
                found.append(p)
    return found


@cache
def _r_missing(rscript: str, packages: tuple[str, ...]) -> tuple[str, ...]:
    """The packages R cannot load, asked of R itself (nothing is installed)."""
    if not packages:
        return ()
    vec = ", ".join(f'"{p}"' for p in packages)
    expr = f'for (p in c({vec})) if (!requireNamespace(p, quietly = TRUE)) cat(p, "\\n", sep = "")'
    p = subprocess.run(
        [rscript, "-e", expr], capture_output=True, timeout=120, encoding="utf-8", errors="replace",
        check=False,
    )
    if p.returncode != 0:
        pytest.fail(f"Rscript could not check packages (exit code {p.returncode}): {p.stdout}{p.stderr}")
    return tuple(x.strip() for x in p.stdout.splitlines() if x.strip())


# The generated code's last evaluated expression is coeftest(...) or summary(m); .Last.value holds it.
_R_TAIL = """
# Appended by tests/parity/test_codegen_run.py: the estimates at full precision
.anora <- .Last.value
stopifnot(inherits(.anora, "coeftest") || inherits(.anora, "summary.lm"))
.anora_ct <- if (inherits(.anora, "summary.lm")) coef(.anora) else unclass(.anora)
cat("ANORA_N", nobs(m), "\\n")
for (.nm in rownames(.anora_ct)) cat("ANORA_TERM", .nm, sprintf("%.17g", .anora_ct[.nm, 1]),
                                     sprintf("%.17g", .anora_ct[.nm, 2]), "\\n")
"""


@pytest.mark.rlang
@pytest.mark.parametrize("name", CASES)
def test_r(name, tmp_path):
    rscript = find_rscript()
    if rscript is None:
        pytest.skip("Rscript not found: looked for " + ", ".join(rscript_places()))
    g = _golden(name)
    code = r_code(pk_context(), g["entry"])
    missing = _r_missing(str(rscript), tuple(_r_packages(code)))
    if missing:
        pytest.skip(f"R package(s) missing: {', '.join(missing)} (not installed for {rscript})")
    script = tmp_path / "replicate.R"
    script.write_text(code + "\n" + _R_TAIL, encoding="utf-8", newline="\n")
    p = subprocess.run(
        [str(rscript), script.name], cwd=str(tmp_path), capture_output=True, timeout=TIMEOUT,
        encoding="utf-8", errors="replace", check=False,
    )
    assert p.returncode == 0, f"R {name}: exit code {p.returncode}\n{p.stdout[-3000:]}\n{p.stderr[-3000:]}"
    n, got = None, {}
    for line in p.stdout.splitlines():
        m = _N.match(line)
        if m:
            n = int(m.group(1))
        m = _TERM.match(line)
        if m:
            nm = "constant" if m.group(1) == "(Intercept)" else m.group(1)
            if nm == "constant" or re.fullmatch(r"[xc]\d+", nm):
                got[nm] = (_parse_number("R", m.group(2)), _parse_number("R", m.group(3)))
    _compare("R", name, n, got, g)
