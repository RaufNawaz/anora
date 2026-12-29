"""tools/release/parity_receipt.py (docs/PLAN_1_0.md G1): the receipt's PARITY.md row has that table's columns, the
hashes of both GOLDEN.sha256 files and TOLERANCES.json, each file's results from a JUnit report, and who can
reproduce what; it never edits PARITY.md, a tolerance or a golden."""
import hashlib
import importlib.util
import re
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
    assert (tag, date, receipt) == ("`v0.0.0-test`", "2026-12-27", "`receipt.md`")
    assert largest == "not measured (no record of differences: --junit without --diffs)"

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


# ---- the largest-difference column (PLAN_1_0 P6): tools/release/largest_diff.py, a pytest plugin ----------------

FAKE = {
    # 3e-10 against 0 passes by the absolute floor 1e-9 (no relative difference counted); the second test fails, so
    # its difference of 1 is counted as failed and never as the largest that passed.
    "tests/parity/test_abs.py": '''
import goldens
import pytest


def test_known():
    assert goldens.close(3e-10, 0.0, rel=0, abs_=1e-9)
    assert goldens.close(1e-10, 0.0, rel=0, abs_=1e-9)


def test_fails():
    assert goldens.close(1.0, 0.0)


@pytest.mark.xfail(strict=True)
def test_a_finding():
    goldens.assert_close([0.0, 2.0], [0.0, 3.0])
''',
    # through assert_close (which calls close), through a _judge-like helper of the file's own, and None and NaN
    "tests/parity/test_rel.py": '''
import math

import goldens


def _judge(got, want):
    assert goldens.close(float(got), float(want), rel=1e-9), (got, want)


def test_assert_close():
    goldens.assert_close({"x": 100.00000005, "y": [None, math.nan]}, {"x": 100.0, "y": [None, math.nan]})


def test_own_helper():
    _judge(2.0 + 1e-9, 2.0)
''',
    # runlocal.compare, as test_codegen_run calls it: relative 2e-7 on b, the se exact
    "tests/parity/test_codegen_like.py": '''
from anora.codegen import runlocal


def test_compare():
    entry = {"n": 10, "spec": {"se": "robust"}, "terms": [{"role": "x", "b": 0.5, "seR": 0.1}]}
    res = runlocal.compare(entry, {"n": 10, "terms": {"x1": (0.5 * (1 + 2e-7), 0.1)}})
    assert res["ok"], res
''',
    # comparisons the plugin does not see: one file wholly, one in part
    "tests/parity/test_approx.py": '''
import pytest


def test_approx():
    assert 1.0 + 1e-12 == pytest.approx(1.0)
    assert abs(2.0 - 2.0) <= 1e-6


def _bookkeeping(g, w):                 # outside an assert, as test_run's _SEEN line: not a comparison
    return 0.0 if abs(g - w) <= 1e-12 else abs(g - w)
''',
    "tests/parity/test_mixed.py": '''
import math

import goldens


def test_mixed():
    assert goldens.close(5.0, 5.0)
    assert math.isclose(1.0, 1.0)
''',
}


def _fake_suite(tmp_path: Path) -> Path:
    """A throwaway parity-style tree that reads the real tests/goldens.py (read only) from its own conftest."""
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/conftest.py").write_text(f"import sys\nsys.path.insert(0, {str(ROOT / 'tests')!r})\n",
                                                encoding="utf-8")
    for rel, body in FAKE.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    return tmp_path


def _pytest(where: Path, *extra: str):
    import os
    import subprocess
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "tools/release"), str(ROOT / "src"),
                                                         os.environ.get("PYTHONPATH", "")])}
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests", *extra],
                          cwd=where, env=env, capture_output=True, text=True, check=False)


def _outcomes(junit: Path) -> dict:
    import xml.etree.ElementTree as ET
    pr = _tool()
    return {(c.get("classname"), c.get("name")): pr.outcome(c) for c in ET.parse(junit).getroot().iter("testcase")}


@pytest.fixture(scope="module")
def fake_run(tmp_path_factory):
    """The throwaway suite run twice, with the plugin and without: (folder, report, junit with, junit without)."""
    where = _fake_suite(tmp_path_factory.mktemp("fake"))
    with_ = _pytest(where, "-p", "largest_diff", "--largest-diff=diffs.json", "--junitxml=with.xml",
                    "-o", "junit_family=xunit1")
    without = _pytest(where, "--junitxml=without.xml", "-o", "junit_family=xunit1")
    assert with_.returncode == without.returncode == 1, with_.stdout + with_.stderr
    import json
    return where, json.loads((where / "diffs.json").read_text(encoding="utf-8")), where / "with.xml", \
        where / "without.xml"


def test_the_plugin_leaves_every_outcome_as_it_was(fake_run):
    _, _, with_, without = fake_run
    a, b = _outcomes(with_), _outcomes(without)
    assert a == b and len(a) == 8
    assert sorted(a.values()) == ["failed"] + ["passed"] * 6 + ["xfailed"]


def test_the_known_difference_is_the_largest_that_passed(fake_run):
    _, rep, _, _ = fake_run
    f = rep["files"]["tests/parity/test_abs.py"]
    assert f["abs"]["value"] == 3e-10 and f["abs"]["test"] == "tests/parity/test_abs.py::test_known"
    assert f["rel"] is None                                 # both within the absolute floor
    assert f["share"]["value"] == pytest.approx(0.3)
    # test_fails' 1.0 against 0.0 and the xfail's 2.0 against 3.0 failed: counted, never measured
    assert (f["passed"], f["failed"], f["coverage"]) == (3, 2, "covered")     # 2 + the xfail's 0.0 == 0.0
    assert f["by_test"]["tests/parity/test_abs.py::test_fails"]["abs"] is None


def test_assert_close_an_own_helper_and_runlocal_compare_are_seen(fake_run):
    _, rep, _, _ = fake_run
    f = rep["files"]["tests/parity/test_rel.py"]
    assert f["abs"]["value"] == abs(100.00000005 - 100.0) and f["abs"]["test"].endswith("::test_assert_close")
    assert f["rel"]["value"] == pytest.approx(5e-10)
    assert (f["passed"], f["failed"], f["not_numeric"]) == (3, 0, 1)         # x, y[1] (NaN), the helper's; None
    assert f["by_test"]["tests/parity/test_rel.py::test_own_helper"]["abs"]["value"] == abs(2.0 + 1e-9 - 2.0)
    c = rep["files"]["tests/parity/test_codegen_like.py"]
    assert (c["passed"], c["failed"]) == (2, 0) and c["rel"]["value"] == pytest.approx(2e-7)
    assert c["share"]["value"] == pytest.approx(0.2)                          # of runlocal.REL, 1e-6


def test_comparisons_it_cannot_see_are_named_not_measured(fake_run):
    _, rep, _, _ = fake_run
    a, m = rep["files"]["tests/parity/test_approx.py"], rep["files"]["tests/parity/test_mixed.py"]
    assert (a["coverage"], a["abs"], a["passed"]) == ("not covered", None, 0)
    assert [u["form"] for u in a["unwatched"]] == ["approx", "abs(a - b) <= tol"]
    assert m["coverage"] == "partly covered" and m["unwatched"] == [{"form": "isclose", "line": 9}]
    assert rep["overall"]["abs"]["value"] == 0.5 * (1 + 2e-7) - 0.5         # runlocal's b, the largest of all


def test_the_receipt_carries_the_largest_differences(fake_run, monkeypatch, capsys):
    where, _, with_, _ = fake_run
    pr = _tool()
    monkeypatch.setattr(pr, "stata_version", lambda: "absent")
    monkeypatch.setattr(pr, "r_version", lambda: "absent")
    out = where / "receipt.md"
    assert pr.main(["--tag", "vT", "--date", "2026-12-29", "--junit", str(with_), "--diffs",
                    str(where / "diffs.json"), "--out", str(out)]) == 1
    cells = [c.strip() for c in capsys.readouterr().out.strip().strip("|").split(" | ")]
    largest = cells[8]
    assert largest.startswith("absolute 1e-07 (tests/parity/test_codegen_like.py), relative 2e-07 "
                              "(tests/parity/test_codegen_like.py); 9 comparisons passed, 2 failed (1 of them in "
                              "expected-failure tests), in 4 of 5 parity files"), largest
    assert "not covered: tests/parity/test_approx.py" in largest
    assert "partly covered: tests/parity/test_mixed.py" in largest
    text = out.read_text(encoding="utf-8")
    assert ("| `tests/parity/test_abs.py` | 3 | 2 (1 of them in expected-failure tests) | 3e-10 | none | 0.3 | covered |"
            in text)
    assert "| `tests/parity/test_approx.py` | 0 | 0 | none | none | none | not covered (approx line 6, " \
           "abs(a - b) <= tol line 7) |" in text
    import json
    data = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert data["tag"] == "vT" and data["largest_difference"]["files"]["tests/parity/test_abs.py"]["abs"] == 3e-10
    assert data["largest_difference"]["overall"]["abs"] == 0.5 * (1 + 2e-7) - 0.5
    assert data["results"]["tests/parity/test_abs.py"] == {"passed": 1, "failed": 1, "xfailed": 1}
    assert data["largest_difference"]["overall"]["failed_expected"] == 1


def test_an_out_ending_in_json_keeps_the_markdown(fake_run, monkeypatch, capsys):
    where, _, with_, _ = fake_run
    pr = _tool()
    monkeypatch.setattr(pr, "stata_version", lambda: "absent")
    monkeypatch.setattr(pr, "r_version", lambda: "absent")
    out = where / "receipt.json"
    pr.main(["--tag", "vT", "--junit", str(with_), "--diffs", str(where / "diffs.json"), "--out", str(out)])
    import json
    assert out.read_text(encoding="utf-8").startswith("#")                 # the Markdown, not overwritten
    assert json.loads((where / "receipt.json.json").read_text(encoding="utf-8"))["tag"] == "vT"


def test_the_judge_record_is_read_from_a_stand_in_test_run(monkeypatch):
    """In a public tree tests/conftest.py's stand-in test_run holds only _judge; _SEEN is in its globals."""
    import types
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "release"))
    try:
        import largest_diff
    finally:
        sys.path.pop(0)
    def judge():
        return None
    ns = {"_SEEN": {"abs": 1.5e-6, "abs_at": ".x"}}
    stand_in = types.FunctionType(judge.__code__, ns)          # a _judge whose globals are a namespace of its own
    monkeypatch.setitem(sys.modules, "test_run", types.SimpleNamespace(_judge=stand_in))
    assert largest_diff.report()["test_run_seen"] == {"abs": 1.5e-6, "abs_at": ".x"}


def test_without_a_record_the_column_says_so(tmp_path, monkeypatch, capsys):
    pr = _tool()
    (tmp_path / "r.xml").write_text(JUNIT, encoding="utf-8")
    monkeypatch.setattr(pr, "stata_version", lambda: "absent")
    monkeypatch.setattr(pr, "r_version", lambda: "absent")
    pr.main(["--tag", "vX", "--junit", str(tmp_path / "r.xml"), "--out", str(tmp_path / "x.md")])
    assert capsys.readouterr().out.split(" | ")[8] == "not measured (no record of differences: --junit without --diffs)"


def test_the_receipt_runs_pytest_with_the_plugin(tmp_path, monkeypatch):
    import subprocess
    pr = _tool()
    seen = {}
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: seen.update(cmd=cmd, env=kw["env"]) or
                        subprocess.CompletedProcess(cmd, 0))
    pr.run_pytest(tmp_path / "r.junit.xml", ["-m", "not slow"])
    cmd = seen["cmd"]
    assert cmd[cmd.index("-p") + 1] == "largest_diff" and f"--largest-diff={tmp_path / 'r.diffs.json'}" in cmd
    assert seen["env"]["PYTHONPATH"].split(__import__("os").pathsep)[0] == str(ROOT / "tools/release")


def test_release_attaches_the_receipt_on_a_tag():
    """release.yml's receipt job: on a v* tag, after the release job, the receipt (all of tests/parity and tests/unit
    but the network tests; Stata and R absent, as it records) attached to the draft release beside SHA256SUMS."""
    text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    job = text.split("\n  parity-receipt:\n", 1)[1]
    assert job.startswith("    needs: release\n") and "\n    if: github.ref_type == 'tag'\n" in job
    steps = re.split(r"\n      - ", job)
    run = next(s for s in steps if "parity_receipt.py" in s)
    assert '--tag "$GITHUB_REF_NAME"' in run and '--out "release/parity_receipt_$GITHUB_REF_NAME.md"' in run
    up = next(s for s in steps if "gh release upload" in s)
    for suffix in (".md", ".json", ".diffs.json"):
        assert f'"release/parity_receipt_$GITHUB_REF_NAME{suffix}"' in up
    release = text.split("\n  release:\n", 1)[1].split("\n  parity-receipt:\n", 1)[0]
    assert "parity_receipt" not in release                   # the release job's own steps are as they were
