"""The parity guard (docs/VISION.md, build order, CI): the recorded reference outputs and the tolerances they are
compared at never change silently. Parity with Stata and R is never loosened.

    tests/parity/pakistan/GOLDEN.sha256   every file under tests/parity/pakistan/golden (sha256sum's format;
                                          text files hashed with LF line endings, so a Windows checkout agrees)
    tests/parity/TOLERANCES.json          every tolerance literal in tests/parity/*.py and tests/goldens.py

A change to either fails this test. Regenerating them is a decision, to be named in the commit message:

    .venv/Scripts/python tests/unit/test_guard.py --write
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parents[1]
GOLDEN = TESTS / "parity" / "pakistan" / "golden"
MANIFEST = TESTS / "parity" / "pakistan" / "GOLDEN.sha256"
TOLS = TESTS / "parity" / "TOLERANCES.json"
_TOL = re.compile(r"\b(rel_tol|abs_tol|rel|abs_?|REL|ABS|TOL|tol|atol|rtol)\s*=\s*([0-9][0-9_.]*(?:[eE][-+]?[0-9]+)?)")


def golden_hashes() -> dict[str, str]:
    out = {}
    for f in sorted(p for p in GOLDEN.rglob("*") if p.is_file()):
        b = f.read_bytes()
        if f.suffix != ".gz":
            b = b.replace(b"\r\n", b"\n")
        out[f.relative_to(GOLDEN).as_posix()] = hashlib.sha256(b).hexdigest()
    return out


def tolerances() -> dict[str, list[str]]:
    out = {}
    for f in [TESTS / "goldens.py", *sorted((TESTS / "parity").glob("*.py"))]:      # goldens.close's defaults too
        hits = [f"{m.group(1)}={m.group(2)}" for m in _TOL.finditer(f.read_text(encoding="utf-8"))]
        if hits:
            out[f.name] = hits
    return out


def read_manifest() -> dict[str, str]:
    rows = (x.split("  ", 1) for x in MANIFEST.read_text(encoding="utf-8").splitlines() if x.strip())
    return {name: h for h, name in rows}


@pytest.mark.skipif((TESTS.parent / "PUBLIC_TREE").is_file(), reason="a public tree (tools/release/public_tree.py's "
                    "marker): no tests/parity/pakistan/; anywhere else a missing folder is red")
def test_goldens_unchanged():
    got, want = golden_hashes(), read_manifest()
    assert got.keys() == want.keys(), f"golden files added or removed: {sorted(got.keys() ^ want.keys())}"
    changed = sorted(k for k in got if got[k] != want[k])
    assert not changed, f"golden files changed: {changed}"


def test_tolerances_unchanged():
    want = json.loads(TOLS.read_text(encoding="utf-8"))
    assert tolerances() == want, "a tolerance in tests/parity changed: parity is never loosened"


def test_runtime_tolerances():
    from anora.codegen import runlocal
    assert runlocal.REL == 1e-6                 # Stata, R and Python reproduce each estimate to a relative 1e-6


if __name__ == "__main__" and sys.argv[1:] == ["--write"]:
    MANIFEST.write_text("".join(f"{h}  {n}\n" for n, h in golden_hashes().items()), encoding="utf-8", newline="\n")
    TOLS.write_text(json.dumps(tolerances(), indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"Written: {MANIFEST} and {TOLS}")
