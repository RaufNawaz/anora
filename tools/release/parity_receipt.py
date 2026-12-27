#!/usr/bin/env python3
"""A release's parity receipt (docs/PLAN_1_0.md G1; PARITY.md, "Release receipts").

Runs `pytest tests/parity tests/unit` with a JUnit report (slow tests included; or reads a report already made, with
--junit), then writes the receipt and prints the PARITY.md "Release receipts" row that sums it up:

  - the SHA-256 of tests/parity/pakistan/GOLDEN.sha256, tests/parity/synthetic/GOLDEN.sha256 and
    tests/parity/TOLERANCES.json (a manifest that is absent, as in a public tree, is named absent);
  - each test file's result: passed, failed, errors, skipped, xfailed (from the JUnit report);
  - numpy's and scipy's versions and the BLAS each was built with (numpy.show_config, scipy.show_config);
  - the Stata and R versions, or "absent" (anora.external finds them as the parity tests do);
  - whether a stranger can reproduce each file: tests/parity/test_synthetic.py yes (the synthetic goldens are
    public), every other parity file no (the Pakistan goldens are not), tests/unit "unmeasured" (its fixtures are
    not yet sorted by licence).

The largest-difference column waits for 1.0 (G1) and is left empty. It never edits PARITY.md, a tolerance or a golden:
the row is printed, for Rauf to add to PARITY.md with the release; the receipt is a file to attach to the release.

Usage, from the repository root:
    python tools/release/parity_receipt.py --tag v0.1.0
    python tools/release/parity_receipt.py --tag v0.1.0 --junit report.xml --out receipt.md
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import platform
import re
import shlex
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HASHED = {"pakistan": "tests/parity/pakistan/GOLDEN.sha256", "synthetic": "tests/parity/synthetic/GOLDEN.sha256",
          "tolerances": "tests/parity/TOLERANCES.json"}
OUTCOMES = ("passed", "failed", "error", "skipped", "xfailed")
SUITES = ("tests/parity", "tests/unit")
NO_GOLDEN = "yes (no golden read)"


def sha256(root: Path, rel: str) -> str:
    p = root / rel
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "absent"


def _file_of(root: Path, classname: str, name: str, file: str | None) -> str:
    """The test file a JUnit testcase belongs to: its `file` (xunit1), else the longest dotted prefix of its classname
    that is a .py file (tests.unit.test_x.TestY -> tests/unit/test_x.py); a collection error has the module in name."""
    if file:
        return Path(file).as_posix()
    parts = (classname or name).split(".")
    for i in range(len(parts), 0, -1):
        rel = "/".join(parts[:i]) + ".py"
        if (root / rel).is_file():
            return rel
    return "/".join(parts) + ".py"


def outcome(case: ET.Element) -> str:
    if case.find("failure") is not None:
        return "failed"
    if case.find("error") is not None:
        return "error"
    skipped = case.find("skipped")
    if skipped is not None:
        return "xfailed" if skipped.get("type") == "pytest.xfail" else "skipped"
    return "passed"


def results(junit: Path, root: Path = ROOT) -> dict[str, Counter]:
    """Per test file, the count of each outcome."""
    out: dict[str, Counter] = {}
    for case in ET.parse(junit).getroot().iter("testcase"):
        f = _file_of(root, case.get("classname", ""), case.get("name", ""), case.get("file"))
        out.setdefault(f, Counter())[outcome(case)] += 1
    return dict(sorted(out.items()))


def reads_pakistan(path: Path) -> bool:
    """A parity file reads the Pakistan goldens when it imports goldens or pk (tests/conftest.py's rule, by which a
    public tree leaves it out); a file not here is taken to read them."""
    if not path.is_file():
        return True
    body = ast.parse(path.read_text(encoding="utf-8")).body
    names = {a.name.split(".")[0] for n in body if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split(".")[0] for n in body if isinstance(n, ast.ImportFrom) and n.module}
    return bool(names & {"goldens", "pk"})


def reproducible(path: str, root: Path = ROOT) -> str:
    """Whether a stranger can reproduce a file's results: the synthetic goldens yes, the Pakistan goldens no, a parity
    file that reads no golden (test_jsnum: Node's output, written in the file) yes, tests/unit unmeasured."""
    if path == "tests/parity/test_synthetic.py":
        return "yes"
    if path.startswith("tests/parity/"):
        return "no" if reads_pakistan(root / path) else NO_GOLDEN
    return "unmeasured"


def _blas(config: dict) -> str:
    b = config.get("Build Dependencies", {}).get("blas", {})
    return f"{b.get('name', '?')} {b.get('version', '?')}".strip()


def numerics() -> dict[str, str]:
    import numpy
    import scipy
    return {"Python": f"{platform.python_version()} on {platform.platform()}",
            "numpy": numpy.__version__, "numpy BLAS": _blas(numpy.show_config(mode="dicts")),
            "scipy": scipy.__version__, "scipy BLAS": _blas(scipy.show_config(mode="dicts"))}


def r_version() -> str:
    from anora.external import find_rscript
    exe = find_rscript()
    if exe is None:
        return "absent"
    r = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60, check=False)
    m = re.search(r"version (\d+\.\d+\.\d+)", r.stdout + r.stderr)
    return f"R {m.group(1)}" if m else f"R (version not read from {exe})"


def stata_version() -> str:
    from anora.external import find_stata, run_stata
    exe = find_stata()
    if exe is None:
        return "absent"
    with tempfile.TemporaryDirectory() as d:
        do = Path(d) / "version.do"
        do.write_text('display "anora-stata-version " c(stata_version) " " c(edition_real)\n', encoding="utf-8")
        try:
            log = run_stata(do, timeout=180).read_text(encoding="utf-8", errors="replace")
        except (OSError, RuntimeError, TimeoutError) as e:
            return f"Stata at {exe} (version not read: {e})"
    m = re.search(r"^anora-stata-version (\S+) (\S+)", log, re.MULTILINE)
    return f"Stata {m.group(1)} {m.group(2)}" if m else f"Stata at {exe} (version not read)"


def run_pytest(junit: Path, extra: list[str]) -> int:
    """`pytest -q tests/parity tests/unit`, slow tests included, with a JUnit report holding each case's file."""
    cmd = [sys.executable, "-m", "pytest", "-q", *SUITES, f"--junitxml={junit}", "-o", "junit_family=xunit1", *extra]
    print("running:", " ".join(cmd), file=sys.stderr)
    return subprocess.run(cmd, cwd=ROOT, check=False).returncode


def totals(res: dict[str, Counter], prefix: str) -> Counter:
    return sum((c for f, c in res.items() if f.startswith(prefix + "/")), Counter())


def _files(n: int) -> str:
    return f"{n} file" if n == 1 else f"{n} files"


def _counts(c: Counter) -> str:
    return ", ".join(f"{c[k]} {k}" for k in OUTCOMES if c[k]) or "none run"


def row(tag: str, date: str, hashes: dict[str, str], res: dict[str, Counter], nums: dict[str, str], stata: str,
        r: str, receipt: str) -> str:
    """The PARITY.md "Release receipts" row (its ten columns, in order)."""
    files = "; ".join(f"{s}: {_files(sum(1 for f in res if f.startswith(s + '/')))}, {_counts(totals(res, s))}"
                      for s in SUITES)
    by = Counter()
    for f in res:
        by[reproducible(f)] += 1
    stranger = (f"synthetic goldens yes ({_files(by['yes'])}); Pakistan goldens no ({_files(by['no'])}); "
                f"other parity files yes, no golden read ({_files(by[NO_GOLDEN])}); "
                f"tests/unit fixtures unmeasured ({_files(by['unmeasured'])})")
    numbers = (f"numpy {nums['numpy']}, scipy {nums['scipy']}; "
               f"BLAS: numpy {nums['numpy BLAS']}, scipy {nums['scipy BLAS']}")
    external = f"{'Stata absent' if stata == 'absent' else stata}; {'R absent' if r == 'absent' else r}"
    cells = [f"`{tag}`", date, f"pakistan `{hashes['pakistan']}`; synthetic `{hashes['synthetic']}`",
             f"`{hashes['tolerances']}`", files, numbers, external, stranger, "", f"`{receipt}`"]
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


def receipt_text(tag: str, date: str, hashes: dict[str, str], res: dict[str, Counter], nums: dict[str, str],
                 stata: str, r: str, the_row: str, command: str) -> str:
    made = f"Made {date} by tools/release/parity_receipt.py (docs/PLAN_1_0.md G1). The PARITY.md row:"
    lines = [f"# Parity receipt for {tag}", "", made, "", the_row, "", "## Files hashed", "",
             "| File | SHA-256 |", "|---|---|"]
    lines += [f"| `{HASHED[k]}` | `{hashes[k]}` |" for k in HASHED]
    lines += ["", "## Numerics and external programs", "", "| | |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in nums.items()]
    lines += [f"| Stata | {stata} |", f"| R | {r} |", "", "## Each test file", "", f"From: {command}", "",
              "| File | " + " | ".join(OUTCOMES) + " | A stranger can reproduce |",
              "|---|" + "---|" * (len(OUTCOMES) + 1)]
    lines += [f"| `{f}` | " + " | ".join(str(c[k]) for k in OUTCOMES) + f" | {reproducible(f)} |"
              for f, c in res.items()]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tag", required=True, help="the release tag, e.g. v0.1.0")
    ap.add_argument("--junit", type=Path, help="read this JUnit report instead of running pytest")
    ap.add_argument("--out", type=Path, help="where the receipt is written (default build/parity_receipt_<tag>.md)")
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("pytest_args", nargs="*", help="after --: passed to pytest (e.g. -m 'not slow' for a trial)")
    args = ap.parse_args(argv)
    out = args.out or ROOT / "build" / f"parity_receipt_{args.tag}.md"
    if args.junit:
        junit, command = args.junit, f"the JUnit report {args.junit}"
    else:
        junit = out.with_suffix(".junit.xml")
        junit.parent.mkdir(parents=True, exist_ok=True)
        junit.unlink(missing_ok=True)                   # an earlier run's report is never read as this run's
        code = run_pytest(junit, args.pytest_args)
        command = shlex.join(["pytest", "-q", *SUITES, *args.pytest_args])
        if code not in (0, 1) or not junit.is_file():   # usage error, interrupted, nothing collected, no report
            print(f"no receipt: {command} exited {code}" + ("" if junit.is_file() else ", with no report"),
                  file=sys.stderr)
            return code or 1
    hashes = {k: sha256(ROOT, rel) for k, rel in HASHED.items()}
    res = results(junit)
    nums, stata, r = numerics(), stata_version(), r_version()
    the_row = row(args.tag, args.date, hashes, res, nums, stata, r, out.name)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(receipt_text(args.tag, args.date, hashes, res, nums, stata, r, the_row, command), encoding="utf-8")
    print(the_row)
    print(f"receipt written to {out}", file=sys.stderr)
    bad = sum(c["failed"] + c["error"] for c in res.values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
