"""The multinomial logit (anora.stats.mlogit.fit_mlogit) against Stata 19's mlogit and margins (stata_mlogit.json)."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.mlogit import fit_mlogit

CASES = json.loads((Path(__file__).parent / "stata_mlogit.json").read_text())["cases"]


def _design(nm):
    """Each case's X (the constant first, as fit_mlogit takes it), y, clusters, robust and the AME columns."""
    d = {k: np.array(v) for k, v in CASES[nm]["data"].items()}
    one = np.ones(len(d["y"]))
    if nm == "A":                                      # vce(robust), margins dydx(x1 x2)
        return np.column_stack([one, d["x1"], d["x2"]]), d["y"], None, True, [1, 2]
    if nm == "B":                                      # i.grp (group 1 the base), vce(cluster c), margins dydx(x1)
        return np.column_stack([one, d["x1"]] + [d["grp"] == g for g in (2, 3, 4, 5)]).astype(float), d["y"], d["c"], True, [1]
    return np.column_stack([one, d["x1"]]), d["y"], None, False, []   # oim; values 1 and 2 tie as the most frequent


@pytest.mark.parametrize("nm", ["A", "B", "C"])
def test_mlogit_matches_stata(nm):
    """ll to 1e-10; b and SEs to Stata's convergence (1e-8); the base value (C: Stata's tie rule, the lowest); the
    average slopes of each value's chance and their delta-method SEs (margins) to 1e-8."""
    X, y, cl, robust, cols = _design(nm)
    s = CASES[nm]
    r = fit_mlogit(X, y, cl, robust, cols)
    J = len(r["levels"])
    assert r["ll"] == pytest.approx(s["ll"], abs=1e-10)
    assert r["levels"][r["base"]] == s["base"]
    assert np.allclose(r["B"], s["B"], atol=1e-7)
    se = np.zeros((J, X.shape[1]))
    se[[j for j in range(J) if j != r["base"]]] = np.sqrt(np.diag(r["V"])).reshape(J - 1, -1)
    assert np.allclose(se, s["se"], rtol=1e-7)
    if cols:
        assert np.allclose(r["ame"], s["ame"], atol=1e-8)
        assert np.allclose(r["ame_se"], s["ame_se"], rtol=1e-7)
        assert np.allclose(np.sum(r["ame"], axis=0), 0, atol=1e-12)   # the chances sum to 1, so their slopes to 0


def test_mlogit_refusals():
    X, y, _, _, _ = _design("A")
    with pytest.raises(ValueError, match="at least 3 values"):
        fit_mlogit(X, (y > 1).astype(float))
    with pytest.raises(ValueError, match="one cluster"):
        fit_mlogit(X, y, np.zeros(len(y)))
    ys = y.copy()
    ys[X[:, 1] > 1] = 20.0                             # a fourth value exactly where x1 > 1: its coefficients run off
    ys[(X[:, 1] <= 1) & (ys == 20.0)] = 1.0
    with pytest.raises(ValueError, match="separation"):
        fit_mlogit(X, ys)
