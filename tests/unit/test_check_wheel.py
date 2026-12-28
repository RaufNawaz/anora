"""tools/check_wheel.sh (PLAN_1_0 A1, A3; the 1.0 gate's "a fresh machine to the sample's first result"): past serving
the page, the installed wheel reruns the sample's first logged test, exports the package as a zip and verifies it,
and a copy with one logged estimate changed must fail. The copy is made by tools/release/change_estimate.py, which
seals the log again and rewrites MANIFEST.sha256, so only the rerun can tell: checked here on test_export's made-up
project. The script itself is run by wheel.yml, nightly.yml and release.yml (it needs uv and a built web/dist)."""
from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_export import make

from anora.analysis.context import project_context_for
from anora.analysis.log import read_log_file
from anora.export import build_package
from anora.export import verify as vf

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "tools" / "check_wheel.sh"


def _change_estimate():
    spec = importlib.util.spec_from_file_location("change_estimate", REPO / "tools" / "release" / "change_estimate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def package(tmp_path_factory):
    root = make(tmp_path_factory.mktemp("wheel") / "p", redistributable=False)
    project_context_for(root)
    return build_package(root, root.parent / "pkg")


def test_a_changed_estimate_fails_only_its_rerun(package, tmp_path):
    copy = tmp_path / "pkg"
    shutil.copytree(package, copy)
    first = next(e["id"] for e in read_log_file(copy / "results" / "log.jsonl") if not e.get("error"))
    before = (copy / "results" / "log.jsonl").read_text(encoding="utf-8")
    said = _change_estimate().main([str(copy), first])
    assert (copy / "results" / "log.jsonl").read_text(encoding="utf-8") != before
    assert f"#{first}" in said and "1.01" in said
    res = vf.verify(copy, ("python",))
    got = {r["check"]: r["result"] for r in res["rows"]}
    assert got["files"] == "PASS" and got["chain"] == "PASS", res["rows"]      # sealed again: only the run can tell
    assert not res["ok"] and [k for k, v in got.items() if v == "FAIL"] == [f"run python #{first}"]


def test_an_unknown_test_is_refused(package, tmp_path):
    copy = tmp_path / "pkg"
    shutil.copytree(package, copy)
    with pytest.raises(SystemExit, match="no test #nobody-9"):
        _change_estimate().main([str(copy), "nobody-9"])


def _at(lines: list[str], pattern: str) -> int:
    hits = [i for i, x in enumerate(lines) if re.search(pattern, x) and not x.lstrip().startswith("#")]
    assert len(hits) == 1, (pattern, hits)
    return hits[0]


def test_the_script_runs_a_test_exports_and_verifies_with_the_installed_wheel():
    assert subprocess.run(["bash", "-n", str(SCRIPT)], check=False, capture_output=True).returncode == 0
    lines = SCRIPT.read_text(encoding="utf-8").splitlines()
    order = [_at(lines, r"^uv tool install "), _at(lines, r"^unset PYTHONPATH"),
             _at(lines, r'"\$work/bin/anora" demo '),
             _at(lines, r'"\$work/bin/anora" run "\$first" --lang python --project '),
             _at(lines, r'"\$work/bin/anora" export "\$work/package" --zip --project '),
             _at(lines, r'"\$work/bin/anora" verify "\$work/package\.zip" --lang python'),
             _at(lines, r'tools/release/change_estimate\.py" '),
             _at(lines, r'"\$work/bin/anora" verify "\$forged" --lang python'),
             _at(lines, r'"\$work/bin/anora" open ')]
    assert order == sorted(order), order
    text = "\n".join(lines)
    assert "Nothing failed." in text and "to the first pass line" in text
    assert lines[-1].startswith('  "$(unzip -l "$whl" | grep -c \' anora/manual/\') of the manual inside')
