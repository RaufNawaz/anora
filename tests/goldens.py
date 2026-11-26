"""Read the reference outputs recorded from the Shrines viewer (tests/parity/pakistan/golden/).

tools/goldens/make_goldens.cjs writes them. JSON has no NaN or Infinity, so the recorder writes a
non-finite number as the string "NaN", "Infinity" or "-Infinity"; load() turns those back into
floats. Nothing else is changed: None stays None, lists stay lists.
"""
import gzip
import json
import math
from functools import cache
from pathlib import Path

GOLDEN = Path(__file__).resolve().parent / "parity" / "pakistan" / "golden"
_NONFINITE = {"NaN": math.nan, "Infinity": math.inf, "-Infinity": -math.inf}


def _decode(v):
    if isinstance(v, str):
        return _NONFINITE.get(v, v)
    if isinstance(v, list):
        return [_decode(x) for x in v]
    if isinstance(v, dict):
        return {k: _decode(x) for k, x in v.items()}
    return v


@cache
def load(name: str):
    """load("primitives.json"), load("specs/ols_district_hc1.json.gz"), load("tables/district.json.gz")."""
    path = GOLDEN / name
    opener = gzip.open if name.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        return _decode(json.load(f))


def spec_names(include_refused: bool = True, include_hex: bool = True) -> list[str]:
    """Names of the recorded specifications, in the order they were run."""
    out = []
    for row in load("specs/index.json"):
        if not include_refused and (row["refused"] or row["error"]):
            continue
        if not include_hex and row["unit"] == "hex":
            continue
        out.append(row["name"])
    return out


def close(a, b, rel=1e-9, abs_=1e-12) -> bool:
    """True when two numbers agree; None equals None, NaN equals NaN, infinities must match."""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, float) and math.isnan(a):
        return isinstance(b, float) and math.isnan(b)
    if math.isinf(a) or math.isinf(b):
        return a == b
    return abs(a - b) <= max(abs_, rel * max(abs(a), abs(b)))


def assert_close(got, want, rel=1e-9, abs_=1e-12, path="value"):
    """Recursive comparison of numbers, lists and dicts, naming the first place that differs."""
    if isinstance(want, dict):
        assert isinstance(got, dict), f"{path}: expected a dict, got {type(got).__name__}"
        for k, w in want.items():
            assert k in got, f"{path}: missing key {k!r}"
            assert_close(got[k], w, rel, abs_, f"{path}.{k}")
    elif isinstance(want, list):
        got = list(got)
        assert len(got) == len(want), f"{path}: length {len(got)} != {len(want)}"
        for i, (g, w) in enumerate(zip(got, want)):
            assert_close(g, w, rel, abs_, f"{path}[{i}]")
    elif isinstance(want, (bool, str)):
        assert got == want, f"{path}: {got!r} != {want!r}"
    elif want is None:
        assert got is None, f"{path}: expected None, got {got!r}"
    else:
        assert got is not None, f"{path}: got None, expected {want!r}"
        assert close(float(got), float(want), rel, abs_), f"{path}: {got!r} != {want!r}"
