"""Task F: the specification curve against curve.json.

curve_specs(ctx, entry, dims) for the recorded entry and dims must give the recorded 48
specifications in the same order; quick_fit(ctx, s, 1) on each must give the recorded row:
b, se, std to relative 1e-9; n exactly; p, lo and hi (from the t distribution's cdf and quantile)
to 1e-6 (absolute, or relative for a bound larger than 1), jStat's accuracy.
"""
import goldens
import pytest
from pk import pk_context

from anora.stats.curve import SC_TF, curve_specs, quick_fit, sd_of

CURVE = goldens.load("curve.json")
NAME = CURVE["entry"].removeprefix("golden-")


def _entry():
    e = goldens.load(f"specs/{NAME}.json.gz")["entry"]
    assert e["id"] == CURVE["entry"]
    return e


def test_sc_tf():
    assert SC_TF == ["none", "log1p", "asinh"]


def test_curve_specs():
    got = curve_specs(pk_context(), _entry(), CURVE["dims"])
    want = CURVE["curveSpecs"]
    assert len(got) == len(want) == 48
    for i, (g, w) in enumerate(zip(got, want)):
        assert g == w, f"curveSpecs[{i}]: {g!r} != {w!r}"


@pytest.mark.parametrize("i", range(len(CURVE["curveSpecs"])))
def test_quick_fit(i):
    s = CURVE["curveSpecs"][i]
    got = quick_fit(pk_context(), s, 1)
    want = CURVE["quickFit"][i]
    assert set(got) == set(want)
    if "error" in want:
        assert got["error"] == want["error"]
        return
    assert got["n"] == want["n"]
    for key in ("b", "se", "std"):
        assert goldens.close(got[key], want[key], rel=1e-9), f"{key}: {got[key]!r} != {want[key]!r}"
    for key in ("p", "lo", "hi"):
        assert goldens.close(got[key], want[key], rel=1e-6, abs_=1e-6), f"{key}: {got[key]!r} != {want[key]!r}"


def test_sd_of():
    assert sd_of([1.0, 2.0, 3.0, 4.0]) == pytest.approx(1.2909944487358056, rel=1e-15)
