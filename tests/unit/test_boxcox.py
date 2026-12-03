"""Box-Cox of the outcome (anora.stats.boxcox) against Stata 19's boxcox y x1 x2, model(lhsonly) (stata_boxcox.json)."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.boxcox import fit_boxcox

CASES = json.loads((Path(__file__).parent / "stata_boxcox.json").read_text())["cases"]


@pytest.mark.parametrize("case", range(len(CASES)), ids=[c["name"] for c in CASES])
def test_boxcox_matches_stata(case):
    """theta, its standard error, b and sigma at theta to Stata's convergence (case c's search stops short in Stata:
    our log likelihood is the higher); the LR tests of -1, 0 and 1 to rounding."""
    c = CASES[case]
    st = c["stata"]
    r = fit_boxcox(c["y"], c["X"])
    tol = 1e-4 if c["name"] == "c" else 1e-6
    assert r["ll"] >= st["ll"] - 1e-12 and r["ll"] == pytest.approx(st["ll"], abs=1e-9)
    assert r["theta"] == pytest.approx(st["theta"], rel=tol) and r["se"] == pytest.approx(st["se_theta"], rel=1e-5)
    assert [*r["b"][1:], r["b"][0], r["sigma"]] == pytest.approx([*st["b"][:3], st["b"][4]], rel=tol)
    assert [t["chi2"] for t in r["tests"]] == pytest.approx([st["chi2_tm1"], st["chi2_t0"], st["chi2_t1"]], rel=1e-9, abs=1e-9)
    assert [t["ll"] for t in r["tests"]] == pytest.approx([st["ll_tm1"], st["ll_t0"], st["ll_t1"]], rel=1e-12)
    assert r["lo"] < r["theta"] < r["hi"] and not r["at_bound"]


def test_boxcox_refusals():
    c = CASES[0]
    y, X = np.array(c["y"]), np.array(c["X"])
    with pytest.raises(ValueError, match="above 0"):
        fit_boxcox(np.r_[0.0, y[1:]], X)
    with pytest.raises(ValueError, match="constant"):
        fit_boxcox(np.ones(len(y)), X)
    with pytest.raises(ValueError, match="collinear"):
        fit_boxcox(y, np.column_stack([X, 2 * X[:, 1]]))


def test_boxcox_whatever_the_units():
    """theta and its SE do not depend on y's units (on y's own units y^theta fell below rounding beside the 1 near
    1e6 at theta -3, and theta moved to -2); log L shifts by -n log c; b and sigma map as y(theta) does."""
    c = CASES[0]
    y, X = np.array(c["y"]), np.array(c["X"])
    r = np.random.default_rng(3)
    yn = np.exp(-np.log(np.abs(X @ [2.0, 0.3, -0.2] + r.normal(0, 0.15, len(y)))) / 3)   # theta near -3
    for v in (y, yn):
        a = fit_boxcox(v, X)
        for k in (1e3, 1e6):
            s = fit_boxcox(v * k, X)
            assert s["theta"] == pytest.approx(a["theta"], abs=1e-6) and s["se"] == pytest.approx(a["se"], rel=1e-5)
            assert s["ll"] == pytest.approx(a["ll"] - len(v) * np.log(k), rel=1e-12)
            assert [t["chi2"] for t in s["tests"]] == pytest.approx([t["chi2"] for t in a["tests"]], rel=1e-7, abs=1e-9)
            m = k ** s["theta"]
            assert s["sigma"] == pytest.approx(m * a["sigma"], rel=1e-6)
            assert s["b"][1:] == pytest.approx([m * b for b in a["b"][1:]], rel=1e-6)


def test_boxcox_at_the_bound():
    """theta at the search's edge: no SE or interval (the curvature there is not the maximum's)."""
    c = CASES[0]
    X = np.array(c["X"])
    y = np.exp(np.log(np.abs(X @ [5.0, 0.3, -0.2]) * 6) / 9)   # y^9 linear in X: theta beyond 6
    r = fit_boxcox(y, X)
    assert r["at_bound"] and r["se"] is None and r["lo"] is None and r["hi"] is None and r["theta"] > 5.99


def test_boxcox_exact_fit_and_overflow():
    """An exact fit (theta 1, residuals 0) and a scale whose power overflows are refused, not rounding reported."""
    x = np.arange(8.0)
    X = np.column_stack([np.ones(8), x])
    with pytest.raises(ValueError, match="exactly"):
        fit_boxcox(1 + x, X)
    with pytest.raises(ValueError, match="floating point"):
        fit_boxcox(1e60 * (5 + 0.3 * x + 0.01 * np.sin(7 * x)) ** (1 / 9), X)   # theta at 6, gm^6 near 1e360
