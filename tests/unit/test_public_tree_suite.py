"""The suite runs in a public tree, which has no tests/parity/pakistan/ (docs/PLAN_1_0.md 0.5, "Goldens in two
places"; tools/release/public_tree.py). tests/conftest.py leaves out the parity modules that read the Pakistan goldens
there and gives test_synthetic test_run's rules read from test_run.py itself; no file under tests/parity/ changes."""
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import conftest
import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_the_modules_left_out_are_those_that_read_the_pakistan_goldens():
    left = conftest.pakistan_modules()
    assert {"parity/test_run.py", "parity/pk.py", "parity/test_goldens_present.py", "parity/test_geometry.py",
            "parity/test_context.py", "parity/test_codegen_run.py"} <= set(left)
    assert "parity/test_synthetic.py" not in left and "parity/test_jsnum.py" not in left
    assert all(p.startswith("parity/") for p in left)


def test_test_runs_rules_without_the_pakistan_goldens():
    """The stand-in test_run a public tree gets judges as test_run._judge does (same source, no rule copied)."""
    judge = conftest.test_run_rules()._judge
    judge({"b": 1.0, "pR": 0.5, "n": 3}, {"b": 1.0 + 1e-12, "pR": 0.5 + 1e-8, "n": 3})
    with pytest.raises(AssertionError):
        judge({"b": 1.0}, {"b": 1.0 + 1e-6})
    with pytest.raises(AssertionError):
        judge({"n": 3}, {"n": 4})


@pytest.mark.skipif(shutil.which("git") is None or not (ROOT / ".git").exists(), reason="needs git and a checkout")
def test_the_public_tree_collects(tmp_path):
    """The public tree of HEAD (a commit: uncommitted changes are not in it) collects with no error, keeps the guard
    and test_synthetic, and leaves the Pakistan parity modules out."""
    spec = importlib.util.spec_from_file_location("public_tree", ROOT / "tools/release/public_tree.py")
    pt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pt)
    out = tmp_path / "public"
    rev = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                         check=True).stdout.strip()
    findings = pt.build(ROOT, rev, out)[2]
    assert findings == [] and not (out / "tests" / "parity" / "pakistan").exists()
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(out / "src"), os.environ.get("PYTHONPATH", "")])}
    r = subprocess.run([sys.executable, "-m", "pytest", "tests", "--collect-only", "-q", "-p", "no:cacheprovider"],
                       cwd=out, env=env, capture_output=True, text=True, timeout=600, check=False)
    text = r.stdout + r.stderr
    assert r.returncode == 0, text[-3000:]
    assert " error" not in text.splitlines()[-1], text[-3000:]
    assert "tests/parity/test_synthetic.py::test_goldens_unchanged" in text
    assert "tests/unit/test_guard.py::test_tolerances_unchanged" in text
    assert "tests/parity/test_run.py" not in text and "tests/parity/test_goldens_present.py" not in text
    # without public_tree.py's marker the same tree is the private repository with the folder deleted (committed or
    # not, git tracking it or not): the suite refuses to start, so the guard is never skipped there
    (out / "PUBLIC_TREE").unlink()
    r = subprocess.run([sys.executable, "-m", "pytest", "tests/unit/test_guard.py", "-q", "-p", "no:cacheprovider"],
                       cwd=out, env=env, capture_output=True, text=True, timeout=600, check=False)
    assert r.returncode == pytest.ExitCode.USAGE_ERROR and "tests/parity/pakistan/ is missing" in r.stderr, r.stderr
