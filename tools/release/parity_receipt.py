#!/usr/bin/env python3
"""A release's parity receipt (docs/PLAN_1_0.md G1; PARITY.md, "Release receipts").

Runs `pytest tests/parity tests/unit` with a JUnit report (slow tests included; or reads a report already made, with
--junit, and the record of differences made with it, with --diffs), then writes the receipt (Markdown, and the same in
JSON beside it) and prints the PARITY.md "Release receipts" row that sums it up:

  - the SHA-256 of tests/parity/pakistan/GOLDEN.sha256, tests/parity/synthetic/GOLDEN.sha256 and
    tests/parity/TOLERANCES.json (a manifest that is absent, as in a public tree, is named absent);
  - each test file's result: passed, failed, errors, skipped, xfailed (from the JUnit report);
  - numpy's and scipy's versions and the BLAS each was built with (numpy.show_config, scipy.show_config);
  - the Stata and R versions, or "absent" (anora.external finds them as the parity tests do);
  - whether a stranger can reproduce each file: tests/parity/test_synthetic.py yes (the synthetic goldens are
    public), every other parity file no (the Pakistan goldens are not), tests/unit "unmeasured" (its fixtures are
    not yet sorted by licence);
  - the largest difference (PLAN_1_0 P6): pytest runs with tools/release/largest_diff.py (-p largest_diff), which
    notes each number goldens.close and runlocal.compare judged; per parity file and over all of them, the largest
    absolute and relative difference among the comparisons that passed, how many passed and failed, and the files
    whose comparisons it cannot see, named "not covered" (or "partly covered"), never given a number (RECEIPT_NOTE).

It never edits PARITY.md, a tolerance or a golden: the row is printed, for Rauf to add to PARITY.md with the release;
the receipt is a file to attach to the release (release.yml attaches it, its JSON and the record, on a v* tag).

Usage, from the repository root:
    python tools/release/parity_receipt.py --tag v0.1.0
    python tools/release/parity_receipt.py --tag v0.1.0 --junit report.xml --diffs diffs.json --out receipt.md
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import json
import os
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
PLUGIN = Path(__file__).resolve().parent / "largest_diff.py"
RECEIPT_NOTE = (
    "The largest-difference column (PLAN_1_0 P6; tools/release/largest_diff.py, a pytest plugin, recorded it): among "
    "the comparisons that passed through goldens.close (tests/goldens.py; goldens.assert_close and test_run._judge "
    "call it) and anora.codegen.runlocal.compare (test_codegen_run), the largest absolute difference |a - b|, the "
    "largest relative difference |a - b| / max(|a|, |b|) where the relative bound decided (the difference above the "
    "comparison's absolute floor), each with its file; how many comparisons passed and failed (a failed one is counted, "
    "never measured); and the parity files where no comparison was seen (\"not covered\": they compare with ==, "
    "pytest.approx, math.isclose or abs(a - b) <= tol, which the plugin does not see) or only some (\"partly "
    "covered\", the forms it does not see named with their lines). The share of its tolerance is |a - b| over the "
    "bound the comparison allowed, max(abs_, rel * max(|a|, |b|)). The plugin calls the two functions with the same "
    "arguments and returns what they return.")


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


def diffs_of(junit: Path) -> Path:
    """Where a run's record of differences is written beside its JUnit report: x.junit.xml -> x.diffs.json."""
    return junit.with_suffix("").with_suffix(".diffs.json")


def run_pytest(junit: Path, extra: list[str]) -> int:
    """`pytest -q tests/parity tests/unit`, slow tests included, with a JUnit report holding each case's file and the
    largest_diff plugin writing its record to diffs_of(junit)."""
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "largest_diff", f"--largest-diff={diffs_of(junit)}", *SUITES,
           f"--junitxml={junit}", "-o", "junit_family=xunit1", *extra]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in (str(PLUGIN.parent), os.environ.get("PYTHONPATH"))
                                                       if p)}
    print("running:", " ".join(cmd), file=sys.stderr)
    return subprocess.run(cmd, cwd=ROOT, env=env, check=False).returncode


def _g(v) -> str:
    return "none" if v is None else f"{v:.3g}"


def differences(record: dict | None) -> dict | None:
    """The parity files' largest differences from the plugin's record: per file, and over all of them with the file
    each largest is in."""
    if record is None:
        return None
    files = {f: s for f, s in record["files"].items() if f.startswith("tests/parity/")}
    out = {"files": {}, "overall": {"passed": 0, "failed": 0, "failed_expected": 0}}
    for f, s in files.items():
        out["files"][f] = {k: s.get(k, 0) for k in ("passed", "failed", "failed_expected", "not_numeric", "coverage",
                                                    "unwatched")}
        for k in ("passed", "failed", "failed_expected"):
            out["overall"][k] += s.get(k, 0)
        for k in ("abs", "rel", "share"):
            out["files"][f][k] = s[k]["value"] if s[k] else None
            best = out["overall"].get(k)
            if s[k] and (best is None or s[k]["value"] > best):
                out["overall"].update({k: s[k]["value"], f"{k}_file": f, f"{k}_at": s[k]})
    for k in ("abs", "rel", "share"):
        out["overall"].setdefault(k, None)
    out["test_run_seen"] = record.get("test_run_seen")
    return out


def _failed_n(s: dict) -> str:
    """How many comparisons failed, and how many of those were inside tests that ended as expected failures."""
    e = s.get("failed_expected", 0)
    return f"{s['failed']}" + (f" ({e} of them in expected-failure tests)" if e else "")


def _failed(s: dict) -> str:
    n, _, rest = _failed_n(s).partition(" ")
    return f"{n} failed" + (f" {rest}" if rest else "")


def largest(d: dict | None, why: str) -> str:
    """The row's largest-difference cell."""
    if d is None:
        return f"not measured (no record of differences: {why})"
    o, files = d["overall"], d["files"]
    seen = sum(1 for s in files.values() if s["passed"] + s["failed"])
    cell = (f"absolute {_g(o['abs'])}" + (f" ({o['abs_file']})" if o["abs"] is not None else "")
            + f", relative {_g(o['rel'])}" + (f" ({o['rel_file']})" if o["rel"] is not None else "")
            + f"; {o['passed']} comparisons passed, {_failed(o)}, in {seen} of {len(files)} parity "
            + ("file" if len(files) == 1 else "files"))
    for label in ("not covered", "partly covered", "no test ran"):
        named = [f for f, s in files.items() if s["coverage"] == label]
        if named:
            cell += f"; {label}: {', '.join(named)}"
    return cell


def totals(res: dict[str, Counter], prefix: str) -> Counter:
    return sum((c for f, c in res.items() if f.startswith(prefix + "/")), Counter())


def _files(n: int) -> str:
    return f"{n} file" if n == 1 else f"{n} files"


def _counts(c: Counter) -> str:
    return ", ".join(f"{c[k]} {k}" for k in OUTCOMES if c[k]) or "none run"


def row(tag: str, date: str, hashes: dict[str, str], res: dict[str, Counter], nums: dict[str, str], stata: str,
        r: str, receipt: str, largest_cell: str = "") -> str:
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
             f"`{hashes['tolerances']}`", files, numbers, external, stranger, largest_cell, f"`{receipt}`"]
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


def _seen(s: dict) -> str:
    lines: dict[str, list[str]] = {}
    for u in s["unwatched"]:
        lines.setdefault(u["form"], []).append(str(u["line"]))
    forms = ", ".join(f"{k} line{'s' if len(v) > 1 else ''} {', '.join(v)}" for k, v in lines.items())
    return f"{s['coverage']} ({forms})" if forms and s["coverage"] != "covered" else s["coverage"]


def _at(o: dict, k: str) -> str:
    a = o[f"{k}_at"]
    return (f"{_g(o[k])} in `{a['test']}` ({a['a']!r} against {a['b']!r}; tolerance relative {a['rel_tol']:g}, "
            f"absolute {a['abs_tol']:g})")


def difference_lines(d: dict | None, why: str) -> list[str]:
    lines = ["", "## Largest differences", "", RECEIPT_NOTE, ""]
    if d is None:
        return lines + [f"Not measured: no record of differences ({why})."]
    o = d["overall"]
    lines += [f"- Largest {name}: {_at(o, k)}" if o[k] is not None else f"- Largest {name}: none"
              for k, name in (("abs", "absolute difference"), ("rel", "relative difference"),
                              ("share", "share of its tolerance"))]
    seen = d.get("test_run_seen")
    if seen:
        lines.append(f"- The record test_run's _judge keeps (_SEEN), over every _judge call (test_run, test_synthetic and "
                     f"test_project_context), to compare with the largest values above: relative {_g(seen.get('rel'))} at "
                     f"{seen.get('rel_at') or 'none'}; absolute, distribution-derived, {_g(seen.get('abs'))} at "
                     f"{seen.get('abs_at') or 'none'}")
    lines += ["", ("| File | Comparisons passed | failed | Largest absolute difference | Largest relative difference "
                   "| Largest share of its tolerance | Seen |"), "|---|---|---|---|---|---|---|"]
    lines += [f"| `{f}` | {s['passed']} | {_failed_n(s)} | {_g(s['abs'])} | {_g(s['rel'])} | {_g(s['share'])} | "
              f"{_seen(s)} |" for f, s in d["files"].items()]
    return lines


def receipt_text(tag: str, date: str, hashes: dict[str, str], res: dict[str, Counter], nums: dict[str, str],
                 stata: str, r: str, the_row: str, command: str, d: dict | None = None,
                 why: str = "not recorded") -> str:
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
    lines += difference_lines(d, why)
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tag", required=True, help="the release tag, e.g. v0.1.0")
    ap.add_argument("--junit", type=Path, help="read this JUnit report instead of running pytest")
    ap.add_argument("--diffs", type=Path, help="with --junit: the largest_diff record made in the same run")
    ap.add_argument("--out", type=Path, help="where the receipt is written (default build/parity_receipt_<tag>.md)")
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("pytest_args", nargs="*", help="after --: passed to pytest (e.g. -m 'not slow' for a trial)")
    args = ap.parse_args(argv)
    out = args.out or ROOT / "build" / f"parity_receipt_{args.tag}.md"
    if args.junit:
        junit, command = args.junit, f"the JUnit report {args.junit}"
        diffs, why = args.diffs, "--junit without --diffs"
    else:
        junit = out.with_suffix(".junit.xml")
        diffs, why = diffs_of(junit), "the run wrote none"
        junit.parent.mkdir(parents=True, exist_ok=True)
        junit.unlink(missing_ok=True)                   # an earlier run's report is never read as this run's
        diffs.unlink(missing_ok=True)
        code = run_pytest(junit, args.pytest_args)
        command = shlex.join(["pytest", "-q", *SUITES, *args.pytest_args])
        if code not in (0, 1) or not junit.is_file():   # usage error, interrupted, nothing collected, no report
            print(f"no receipt: {command} exited {code}" + ("" if junit.is_file() else ", with no report"),
                  file=sys.stderr)
            return code or 1
    hashes = {k: sha256(ROOT, rel) for k, rel in HASHED.items()}
    res = results(junit)
    d = differences(json.loads(diffs.read_text(encoding="utf-8")) if diffs and diffs.is_file() else None)
    if diffs and not diffs.is_file():
        why = f"{diffs.name} is missing"
    nums, stata, r = numerics(), stata_version(), r_version()
    the_row = row(args.tag, args.date, hashes, res, nums, stata, r, out.name, largest(d, why))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(receipt_text(args.tag, args.date, hashes, res, nums, stata, r, the_row, command, d, why),
                   encoding="utf-8")
    data = {"tag": args.tag, "date": args.date, "command": command, "hashes": {HASHED[k]: v for k, v in hashes.items()},
            "numerics": nums, "Stata": stata, "R": r, "results": {f: dict(c) for f, c in res.items()},
            "reproducible": {f: reproducible(f) for f in res}, "largest_difference": d, "row": the_row}
    # next to the Markdown, and never the same path as it (an --out that already ends in .json)
    (out.with_name(out.name + ".json") if out.suffix == ".json" else out.with_suffix(".json")).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(the_row)
    print(f"receipt written to {out}", file=sys.stderr)
    bad = sum(c["failed"] + c["error"] for c in res.values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
