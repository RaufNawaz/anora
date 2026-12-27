"""The goldens' recording tools (docs/PLAN_1_0.md A14): make_goldens.cjs keeps its defaults when PAGE, OUT, SPECS and
CURVE are unset, and compare_goldens.py says how a re-recorded folder differs from the recorded one."""
from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GOLDENS = ROOT / "tools" / "goldens"


def _tool(name):
    spec = importlib.util.spec_from_file_location(name, GOLDENS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_make_goldens_defaults_are_the_pakistan_goldens():
    s = (GOLDENS / "make_goldens.cjs").read_text(encoding="utf-8")
    assert "env('PAGE', path.join(ROOT, 'tests/parity/pakistan/source/viewer_index.html'))" in s
    assert "env('OUT', path.join(ROOT, 'tests/parity/pakistan/golden'))" in s
    assert "require(env('SPECS', './specs.cjs'))" in s
    assert "(process.env.CURVE || 'ols_tehsil_two_x')" in s


def _write(folder: Path, name: str, obj, gz_os: int = 3) -> str:
    p = folder / "golden" / name if (folder / "golden").exists() else folder / name
    p.parent.mkdir(parents=True, exist_ok=True)
    text = (json.dumps(obj) + "\n").encode()
    b = bytearray(gzip.compress(text, mtime=0)) if name.endswith(".gz") else bytearray(text)
    if name.endswith(".gz"):
        b[9] = gz_os                                          # the gzip header's operating system
    p.write_bytes(bytes(b))
    return hashlib.sha256(bytes(b)).hexdigest()


def test_compare_says_how_each_file_differs(tmp_path):
    cg = _tool("compare_goldens")
    rec, out = tmp_path / "rec", tmp_path / "out"
    (rec / "golden").mkdir(parents=True)
    out.mkdir()
    files = {
        "same.json": ({"a": 1.5}, {"a": 1.5}),
        "text.json.gz": ({"a": [1, 2]}, {"a": [1, 2]}),
        "lastbit.json": ({"b": 0.1 + 0.2}, {"b": 0.3}),
        "differs.json": ({"name": "Islamabad", "D": 5.0}, {"name": "Hyderabad", "D": 0.05}),
        "missing.json": ({"x": 1}, None),
    }
    rows = []
    for name, (want, got) in files.items():
        rows.append(f"{_write(rec, name, want, 19)}  {name}\n")
        if got is not None:
            _write(out, name, got, 3)
    (rec / "GOLDEN.sha256").write_text("".join(rows), encoding="utf-8")
    counts, lines = cg.compare(rec / "GOLDEN.sha256", out)
    status = dict(x.split(": ", 1) for x in lines if not x.startswith(" "))
    assert status == {"same.json": "byte for byte", "text.json.gz": "same JSON text, other bytes",
                      "lastbit.json": "last-bit differences only", "differs.json": "differs",
                      "missing.json": "missing"}
    assert counts == {"byte for byte": 1, "same JSON text, other bytes": 1, "last-bit differences only": 1,
                      "differs": 1, "missing": 1}
    assert any(".name: 'Islamabad' recorded, 'Hyderabad' now" in x for x in lines)
    assert cg.main([str(rec / "GOLDEN.sha256"), str(out)]) == 1
