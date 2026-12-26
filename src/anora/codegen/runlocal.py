"""Run the generated Python, Stata or R code on this machine and compare what it prints with the
run's own estimates.

run_python / run_stata / run_r(entry, ctx, workdir) write the generated code into workdir (a
folder of its own: Stata writes its log beside the do-file), append a few lines that print N and
each named term's coefficient and standard error at full precision, run it as a direct subprocess
with a time limit that stops the whole process tree, and return {n, terms, seconds, log_tail}.
compare(entry, got) checks every named term (constant, x1.., c1..; not the fixed-effect dummies)
against the entry's b and seR (seC for classical SEs) to relative REL, and N exactly.

A failed run raises RunError carrying the end of the program's output.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from functools import cache
from pathlib import Path

from anora.codegen.python import python_code
from anora.codegen.r import r_code
from anora.codegen.stata import stata_code
from anora.external import _kill_tree, find_rscript, find_stata, rscript_places, stata_places
from anora.external import run_stata as _stata_batch
from anora.stats.context import Context

REL = 1e-6  # relative tolerance: other packages' optimisers and summation orders differ in late digits
TIMEOUT = 300.0  # seconds per run
TAIL_LINES = 40  # output lines kept for a RunError or log_tail

# Lines the appended Stata and R tails print: "ANORA_TERM <name> <b> <se>" and "ANORA_N <n>".
TERM = re.compile(r"^ANORA_TERM\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
N = re.compile(r"^ANORA_N\s+(\d+)\s*$")
# The generated Python prints "N = <n>" and "<name> <b> <se>" itself.
_PY_N = re.compile(r"^N = (\d+)$")
_PY_TERM = re.compile(r"^(constant|[xc]\d+) (\S+) (\S+)$")
_STATA_ERR = re.compile(r"^r\(\d+\);")  # Stata's error line, e.g. "r(111);", ends a batch run


class RunError(Exception):
    """A generated script that did not run to the end; .log_tail holds the end of its output."""

    def __init__(self, message: str, log_tail: str = ""):
        """The message, followed by the end of the script's output when there is any."""
        super().__init__(message + (f"\n{log_tail}" if log_tail else ""))
        self.log_tail = log_tail


def _tail(text: str, n: int = TAIL_LINES) -> str:
    """The last n lines of text."""
    return "\n".join(text.splitlines()[-n:])


# ---- what the run should print -------------------------------------------------------------------

def want(entry: dict) -> tuple[int, dict[str, tuple[float, float]]]:
    """The entry's n and {term name: (b, se)}, the terms named as in the generated code."""
    se = "seC" if entry["spec"]["se"] == "classical" else "seR"
    seen: dict[str, int] = {}
    out = {}
    for t in entry["terms"]:
        if t["role"] == "const":
            nm = "constant"
        else:
            seen[t["role"]] = seen.get(t["role"], 0) + 1
            nm = f"{t['role']}{seen[t['role']]}"
        out[nm] = (t["b"], t[se])
    return entry["n"], out


def rel(a: float, b: float) -> float:
    """|a - b| relative to the larger magnitude; 0 when both are 0."""
    m = max(abs(a), abs(b))
    return 0.0 if m == 0 else abs(a - b) / m


def compare(entry: dict, got: dict) -> dict:
    """{"ok", "worst", "problems"}: got's n and terms (from a run_*) against the entry, to REL."""
    want_n, w = want(entry)
    problems = []
    if got["n"] != want_n:
        problems.append(f"N = {got['n']}, the run used {want_n}")
    if set(got["terms"]) != set(w):
        problems.append(f"printed terms {sorted(got['terms'])}, expected {sorted(w)}")
    worst = 0.0
    for nm, (wb, wse) in w.items():
        if nm not in got["terms"]:
            continue
        gb, gse = got["terms"][nm]
        for what, a, x in (("b", gb, wb), ("se", gse, wse)):
            r = rel(a, x)
            worst = max(worst, r)
            if not r <= REL:  # `not <=` also flags a NaN
                problems.append(f"{nm} {what}: got {a!r}, expected {x!r} (relative difference {r:.3g})")
    return {"ok": not problems, "worst": worst, "problems": problems}


def _number(lang: str, text: str) -> float:
    """float(text), or a RunError naming the language whose output it came from."""
    try:
        return float(text)
    except ValueError:
        raise RunError(f"{lang}: could not read a number from {text!r}") from None


# ---- parsing what each program printed -----------------------------------------------------------

def parse_python(stdout: str) -> tuple[int | None, dict]:
    """N and {term: (b, se)} from the generated Python's output; N is None if it was not printed."""
    n, got = None, {}
    for line in stdout.splitlines():
        m = _PY_N.match(line)
        if m:
            n = int(m.group(1))
        m = _PY_TERM.match(line)
        if m:
            got[m.group(1)] = (_number("python", m.group(2)), _number("python", m.group(3)))
    return n, got


def stata_tail(entry: dict) -> str:
    """Lines appended to the do-file that is run: N and each named term's _b and _se at 17 digits."""
    _, w = want(entry)
    lines = [
        "",
        "* Appended by anora.codegen.runlocal: the estimates at full precision",
        "set linesize 255",  # Stata's maximum, so a long display line is not wrapped
        'display "ANORA_N " %12.0f e(N)',
    ]
    for nm in w:
        v = "_cons" if nm == "constant" else nm  # the do-file names the terms y, x1.., c1.. too
        lines.append(f'display "ANORA_TERM {nm} " %24.17g _b[{v}] " " %24.17g _se[{v}]')
    return "\n".join(lines) + "\n"


def parse_stata(log: str) -> tuple[int | None, dict]:
    """N and terms from a Stata log; RunError at the first `r(<code>);`, with the lines before it."""
    lines = log.splitlines()
    for i, line in enumerate(lines):
        if _STATA_ERR.match(line):
            raise RunError(f"stata: the do-file stopped with {line}", "\n".join(lines[max(0, i - 25):i + 1]))
    n, got = None, {}
    for line in lines:
        m = N.match(line)
        if m:
            n = int(m.group(1))
        m = TERM.match(line)
        if m:
            got[m.group(1)] = (_number("stata", m.group(2)), _number("stata", m.group(3)))
    return n, got


# The generated code's last evaluated expression is coeftest(...) or summary(m); .Last.value holds it.
R_TAIL = """
# Appended by anora.codegen.runlocal: the estimates at full precision
.anora <- .Last.value
stopifnot(inherits(.anora, "coeftest") || inherits(.anora, "summary.lm"))
.anora_ct <- if (inherits(.anora, "summary.lm")) coef(.anora) else unclass(.anora)
cat("ANORA_N", nobs(m), "\\n")
for (.nm in rownames(.anora_ct)) cat("ANORA_TERM", .nm, sprintf("%.17g", .anora_ct[.nm, 1]),
                                     sprintf("%.17g", .anora_ct[.nm, 2]), "\\n")
"""


def parse_r(stdout: str) -> tuple[int | None, dict]:
    """N and the named terms from R's output; fixed-effect rows (factor(...)) are skipped."""
    n, got = None, {}
    for line in stdout.splitlines():
        m = N.match(line)
        if m:
            n = int(m.group(1))
        m = TERM.match(line)
        if m:
            nm = "constant" if m.group(1) == "(Intercept)" else m.group(1)
            if nm == "constant" or re.fullmatch(r"[xc]\d+", nm):
                got[nm] = (_number("R", m.group(2)), _number("R", m.group(3)))
    return n, got


def r_packages(code: str) -> list[str]:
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


@cache  # one Rscript start per (R, packages) per process: it takes seconds
def r_missing(rscript: str, packages: tuple[str, ...]) -> tuple[str, ...]:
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
        raise RuntimeError(f"Rscript could not check packages (exit code {p.returncode}): {p.stdout}{p.stderr}")
    return tuple(x.strip() for x in p.stdout.splitlines() if x.strip())


def r_refusal(missing) -> str:
    """The refusal when R lacks packages the code loads (PLAN_1_0 A13): what is missing, that Anora installs nothing,
    and the line that installs them, for the person to run in R."""
    names = list(missing)
    them = "them" if len(names) > 1 else "it"
    quoted = [json.dumps(p) for p in names]
    call = f"c({', '.join(quoted)})" if len(quoted) > 1 else quoted[0]
    return (f"R is missing {', '.join(names)}. Anora installs nothing. To install {them} yourself, run in R: "
            f"install.packages({call})")


@cache  # one Rscript start per R per process
def r_version(rscript: str) -> str | None:
    """R's version as `Rscript --version` prints it ("Rscript (R) version 4.4.1 (2024-06-14)"), or None."""
    try:
        p = subprocess.run([rscript, "--version"], capture_output=True, timeout=60, encoding="utf-8",
                           errors="replace", check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"version (\d+\.\d+(?:\.\d+)?)", p.stdout + p.stderr)
    return m.group(1) if m else None


# Stata's banner at the top of a batch log: "StataNow 19.5" or "Stata/MP 16.1", then "MP—Parallel Edition".
_STATA_VERSION = re.compile(r"\bStata(?:Now)?(?:/(MP|SE|BE|IC))?\s+(\d+(?:\.\d+)?)\b")
_STATA_EDITION = re.compile(r"\b(MP|SE|BE|IC)\W+\w*\s*Edition\b")


def stata_banner(log: str) -> dict:
    """{"version", "edition"} from the banner in a Stata log's first lines; a value not found is left out."""
    head = "\n".join(log.splitlines()[:30])
    out = {}
    if m := _STATA_VERSION.search(head):
        out["version"] = m.group(2)
        if m.group(1):
            out["edition"] = m.group(1)
    if m := _STATA_EDITION.search(head):
        out["edition"] = m.group(1)
    return out


# ---- running -------------------------------------------------------------------------------------

def _run(args: list[str], cwd: Path, timeout: float, lang: str) -> str:
    """stdout and stderr together; RunError on a non-zero exit or the time limit (tree stopped)."""
    proc = subprocess.Popen(args, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT)
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        raise RunError(f"{lang} did not finish within {timeout:g} s; stopped it") from None
    text = out.decode("utf-8", "replace")
    if proc.returncode != 0:
        raise RunError(f"{lang}: exit code {proc.returncode}", _tail(text))
    return text


def _write(path: Path, text: str) -> Path:
    """Write text as UTF-8 with LF line ends on every platform, creating the folder if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def run_python(entry: dict, ctx: Context, workdir, timeout: float = TIMEOUT, python: str | None = None) -> dict:
    """Run the generated Python (needs pandas, numpy, statsmodels) with this interpreter."""
    script = _write(Path(workdir) / "replicate.py", python_code(ctx, entry))
    t0 = time.perf_counter()
    out = _run([python or sys.executable, script.name], script.parent, timeout, "python")
    n, got = parse_python(out)
    return {"n": n, "terms": got, "seconds": time.perf_counter() - t0, "log_tail": _tail(out)}


def run_stata(entry: dict, ctx: Context, workdir, timeout: float = TIMEOUT, stata: Path | None = None) -> dict:
    """Run the generated do-file in Stata's batch mode (anora.external.run_stata)."""
    exe = stata or find_stata()
    if exe is None:
        raise RunError("Stata not found: looked for " + ", ".join(stata_places()))
    do = _write(Path(workdir) / "replicate.do", stata_code(ctx, entry) + "\n" + stata_tail(entry))
    t0 = time.perf_counter()
    try:
        log = _stata_batch(do, timeout, exe)
    except (TimeoutError, RuntimeError) as e:
        raise RunError(f"stata: {e}") from None
    text = log.read_text(encoding="utf-8", errors="replace")
    n, got = parse_stata(text)
    return {"n": n, "terms": got, "seconds": time.perf_counter() - t0, "log_tail": _tail(text),
            "program": stata_banner(text)}


def run_r(entry: dict, ctx: Context, workdir, timeout: float = TIMEOUT, rscript: Path | None = None) -> dict:
    """Run the generated R with Rscript; RunError naming any R package that is missing."""
    exe = rscript or find_rscript()
    if exe is None:
        raise RunError("Rscript not found: looked for " + ", ".join(rscript_places()))
    code = r_code(ctx, entry)
    missing = r_missing(str(exe), tuple(r_packages(code)))
    if missing:
        raise RunError(r_refusal(missing))
    script = _write(Path(workdir) / "replicate.R", code + "\n" + R_TAIL)
    t0 = time.perf_counter()
    out = _run([str(exe), script.name], script.parent, timeout, "R")
    n, got = parse_r(out)
    return {"n": n, "terms": got, "seconds": time.perf_counter() - t0, "log_tail": _tail(out)}
