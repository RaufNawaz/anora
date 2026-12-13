"""Generated Stata and R code against the viewer's recorded text.

For every specification that was not refused (its golden has an `entry`), the code must equal the
viewer's character for character. Hexagon specifications produce multi-megabyte strings and are
marked slow; a failure prints only a short window around the first difference.
"""
import goldens
import pytest
from pk import pk_context

from anora.codegen.data import stata_name
from anora.codegen.r import r_code
from anora.codegen.stata import stata_code


def _has_ensure_composite() -> bool:
    try:
        from anora.stats.design import ensure_composite  # noqa: F401
    except ImportError:
        return False
    return True


def _cases():
    out = []
    for row in goldens.load("specs/index.json"):
        if row["refused"] or row["error"]:
            continue
        marks = []
        if row["unit"] == "hex":
            marks.append(pytest.mark.slow)
        if row["name"] == "ols_district_composite" and not _has_ensure_composite():
            marks.append(pytest.mark.xfail(
                reason="anora.stats.design.ensure_composite (Task B) is not available", strict=False))
        out.append(pytest.param(row["name"], marks=marks, id=row["name"]))
    return out


CASES = _cases()


def _golden(name):
    g = goldens.load(f"specs/{name}.json.gz")
    assert g.get("entry") is not None, f"{name}: the golden has no entry"
    return g


def _same_text(got: str, want: str, what: str):
    if got == want:
        return
    n = min(len(got), len(want))
    i = next((j for j in range(n) if got[j] != want[j]), n)
    line = want.count("\n", 0, i) + 1
    col = i - (want.rfind("\n", 0, i) + 1) + 1
    lo = max(0, i - 120)
    pytest.fail(
        f"{what}: first difference at character {i} (line {line}, column {col}); "
        f"lengths got {len(got)}, want {len(want)}\n"
        f"  got:  {got[lo:i + 120]!r}\n"
        f"  want: {want[lo:i + 120]!r}"
    )


@pytest.mark.parametrize("name", CASES)
def test_stata_code(name):
    g = _golden(name)
    _same_text(stata_code(pk_context(), g["entry"]), g["stataCode"], f"{name} stataCode")


@pytest.mark.parametrize("name", CASES)
def test_r_code(name):
    g = _golden(name)
    _same_text(r_code(pk_context(), g["entry"]), g["rCode"], f"{name} rCode")


def test_stata_name():
    cases = goldens.load("primitives.json")["stataName"]
    assert cases
    for c in cases:
        assert stata_name(c["k"], c["i"]) == c["output"], c
