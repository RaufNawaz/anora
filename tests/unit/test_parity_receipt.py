"""tools/release/parity_receipt.py (docs/PLAN_1_0.md G1): the receipt's PARITY.md row has that table's columns, the
hashes of both GOLDEN.sha256 files and TOLERANCES.json, each file's results from a JUnit report, and who can
reproduce what; it never edits PARITY.md, a tolerance or a golden."""
import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

JUNIT = """<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest">
<testcase classname="tests.parity.test_synthetic" name="test_present" time="0.1"/>
<testcase classname="tests.parity.test_synthetic" name="test_run_spec[a]" time="0.1">
  <skipped type="pytest.xfail" message="a finding"/></testcase>
<testcase classname="tests.parity.test_run" name="test_valid_spec[x]" time="0.1"/>
<testcase classname="tests.parity.test_run" name="test_valid_spec[y]" time="0.1"><failure message="no"/></testcase>
<testcase classname="tests.parity.test_codegen_run" name="test_stata[x]" time="0.0">
  <skipped type="pytest.skip" message="Stata not found"/></testcase>
<testcase classname="tests.unit.test_guard" name="test_tolerances_unchanged" time="0.1"/>
<testcase classname="tests.unit.test_public_tree.TestNothing" name="test_x" time="0.1"/>
<testcase classname="" name="tests.unit.test_broken" time="0.0"><error message="collection failure"/></testcase>
<testcase classname="tests.parity.test_jsnum" name="test_a" file="tests/parity/test_jsnum.py" time="0.1"/>
</testsuite></testsuites>
"""


def _tool():
    spec = importlib.util.spec_from_file_location("parity_receipt", ROOT / "tools/release/parity_receipt.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _columns() -> list[str]:
    text = (ROOT / "PARITY.md").read_text(encoding="utf-8")
    head = text.split("## Release receipts", 1)[1].strip().splitlines()[0]
    return [c.strip() for c in head.strip("|").split("|")]


def test_results_per_file(tmp_path):
    pr = _tool()
    (tmp_path / "r.xml").write_text(JUNIT, encoding="utf-8")
    res = pr.results(tmp_path / "r.xml")
    assert res["tests/parity/test_synthetic.py"] == {"passed": 1, "xfailed": 1}
    assert res["tests/parity/test_run.py"] == {"passed": 1, "failed": 1}
    assert res["tests/parity/test_codegen_run.py"] == {"skipped": 1}
    assert res["tests/unit/test_public_tree.py"] == {"passed": 1}           # a class's case, by its file
    assert res["tests/unit/test_broken.py"] == {"error": 1}                 # a collection error
    assert res["tests/parity/test_jsnum.py"] == {"passed": 1}               # xunit1's file attribute
    assert [pr.reproducible(f) for f in ("tests/parity/test_synthetic.py", "tests/parity/test_run.py",
                                         "tests/parity/test_jsnum.py", "tests/unit/test_guard.py")] == \
        ["yes", "no", "yes (no golden read)", "unmeasured"]


def test_the_parity_files_said_to_read_pakistan_are_those_a_public_tree_leaves_out():
    import conftest
    pr = _tool()
    said = {f"parity/{p.name}" for p in sorted((ROOT / "tests/parity").glob("test_*.py")) if pr.reads_pakistan(p)}
    assert said == {p for p in conftest.pakistan_modules() if p.split("/")[1].startswith("test_")}


def test_row_matches_the_table_and_holds_the_hashes(tmp_path, monkeypatch, capsys):
    pr = _tool()
    (tmp_path / "r.xml").write_text(JUNIT, encoding="utf-8")
    monkeypatch.setattr(pr, "numerics", lambda: {"numpy": "2.5.5", "numpy BLAS": "scipy-openblas 0.3.34",
                                                 "scipy": "1.18.1", "scipy BLAS": "scipy-openblas 0.3.31.dev"})
    monkeypatch.setattr(pr, "stata_version", lambda: "absent")
    monkeypatch.setattr(pr, "r_version", lambda: "R 4.3.3")
    guarded = {p: p.read_bytes() for p in (ROOT / "PARITY.md", ROOT / "tests/parity/TOLERANCES.json")}
    out = tmp_path / "receipt.md"
    code = pr.main(["--tag", "v0.0.0-test", "--date", "2026-12-27", "--junit", str(tmp_path / "r.xml"),
                    "--out", str(out)])
    assert code == 1                                    # a failure and an error in the report
    row = capsys.readouterr().out.strip()
    cells = [c.strip() for c in row.strip("|").split(" | ")]
    assert row.startswith("| ") and row.endswith(" |") and len(cells) == len(_columns()) == 10
    tag, date, golden, tols, files, nums, ext, stranger, largest, receipt = cells
    assert (tag, date, largest, receipt) == ("`v0.0.0-test`", "2026-12-27", "", "`receipt.md`")

    def h(rel):
        p = ROOT / rel
        return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "absent"
    assert golden == (f"pakistan `{h('tests/parity/pakistan/GOLDEN.sha256')}`; "
                      f"synthetic `{h('tests/parity/synthetic/GOLDEN.sha256')}`")
    assert tols == f"`{h('tests/parity/TOLERANCES.json')}`"
    assert files == ("tests/parity: 4 files, 3 passed, 1 failed, 1 skipped, 1 xfailed; "
                     "tests/unit: 3 files, 2 passed, 1 error")
    assert nums == "numpy 2.5.5, scipy 1.18.1; BLAS: numpy scipy-openblas 0.3.34, scipy scipy-openblas 0.3.31.dev"
    assert ext == "Stata absent; R 4.3.3"
    assert stranger == ("synthetic goldens yes (1 file); Pakistan goldens no (2 files); "
                        "other parity files yes, no golden read (1 file); tests/unit fixtures unmeasured (3 files)")
    text = out.read_text(encoding="utf-8")
    assert row in text and f"| `tests/parity/TOLERANCES.json` | `{h('tests/parity/TOLERANCES.json')}` |" in text
    assert "| `tests/parity/test_run.py` | 1 | 1 | 0 | 0 | 0 | no |" in text
    assert all(p.read_bytes() == b for p, b in guarded.items())          # PARITY.md and the tolerances untouched


def test_absent_manifest_is_named(tmp_path):
    pr = _tool()
    assert pr.sha256(tmp_path, "tests/parity/pakistan/GOLDEN.sha256") == "absent"     # a public tree


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-ins are shell scripts")
def test_stata_and_r_versions_are_read(tmp_path, monkeypatch):
    """A stand-in Stata (it writes the do-file's log as Stata's batch mode does) and a stand-in Rscript; absent when
    the setting names no file. Stata is not on this machine, so its real output is not checked here."""
    pr = _tool()
    stata = tmp_path / "stata-mp"
    stata.write_text('#!/bin/sh\nprintf "anora-stata-version 18.5 MP\\n" > "${3%.do}.log"\n', encoding="utf-8")
    rscript = tmp_path / "Rscript"
    rscript.write_text('#!/bin/sh\necho "Rscript (R) version 4.3.3 (2024-02-29)" >&2\n', encoding="utf-8")
    stata.chmod(0o755)
    rscript.chmod(0o755)
    monkeypatch.setenv("ANORA_STATA", str(stata))
    monkeypatch.setenv("ANORA_RSCRIPT", str(rscript))
    assert (pr.stata_version(), pr.r_version()) == ("Stata 18.5 MP", "R 4.3.3")
    monkeypatch.setenv("ANORA_STATA", str(tmp_path / "none"))
    monkeypatch.setenv("ANORA_RSCRIPT", str(tmp_path / "none"))
    assert (pr.stata_version(), pr.r_version()) == ("absent", "absent")


@pytest.mark.parametrize("code, writes", [(4, False), (2, True), (5, True), (0, False)])
def test_no_receipt_from_a_run_that_ended_early_or_left_no_report(tmp_path, monkeypatch, capsys, code, writes):
    """A usage error (4, no report), an interruption (2, a partial report), nothing collected (5) or a report missing
    after exit 0: no row, no receipt, pytest's code (or 1); a report left by an earlier run is never read as this run's."""
    pr = _tool()
    out = tmp_path / "receipt.md"
    out.with_suffix(".junit.xml").write_text(JUNIT.replace("<failure message=\"no\"/>", ""), encoding="utf-8")

    def run(junit, extra):
        if writes:
            junit.write_text('<testsuites><testsuite name="pytest"/></testsuites>', encoding="utf-8")
        return code
    monkeypatch.setattr(pr, "run_pytest", run)
    assert pr.main(["--tag", "vX", "--out", str(out), "--", "--bogus"]) == (code or 1)
    assert not out.exists() and capsys.readouterr().out == ""
    assert writes or not out.with_suffix(".junit.xml").exists()          # the stale report was removed first


def test_a_run_that_wrote_its_report_makes_the_receipt(tmp_path, monkeypatch, capsys):
    pr = _tool()
    out = tmp_path / "receipt.md"
    monkeypatch.setattr(pr, "run_pytest", lambda junit, extra: junit.write_text(JUNIT, encoding="utf-8") and 1)
    monkeypatch.setattr(pr, "stata_version", lambda: "absent")
    monkeypatch.setattr(pr, "r_version", lambda: "absent")
    assert pr.main(["--tag", "vX", "--out", str(out)]) == 1 and out.is_file()
    assert "tests/parity: 4 files" in capsys.readouterr().out
