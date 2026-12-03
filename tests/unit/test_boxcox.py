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
