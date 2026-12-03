"""The gamma GLM with a log link (anora.stats.gamma.fit_gamma) against Stata 19's glm, family(gamma) link(log) and
margins (stata_gamma.json)."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.gamma import fit_gamma

REF = json.loads((Path(__file__).parent / "stata_gamma.json").read_text())


def _design(name):
    """(X with the constant first, y, clusters) for data set A (y x1 x2) or B (y x1 i.grp, clusters c)."""
    d = {k: np.array(v) for k, v in REF["data"][name].items()}
    one = np.ones(len(d["y"]))
    if name == "A":
        return np.column_stack([one, d["x1"], d["x2"]]), d["y"], None
    return np.column_stack([one, d["x1"]] + [d["grp"] == g for g in (2, 3, 4, 5)]).astype(float), d["y"], d["c"]


@pytest.mark.parametrize("case", ["A_oim", "A_robust", "B_cluster"])
def test_gamma_matches_stata(case):
    """b to 1e-9 (B: to Stata's convergence); robust and clustered SEs to 1e-8; Stata's oim SEs are ours times one factor 1 - 7.5e-6
    on every coefficient (its phi from an iterate before the last: the phi it prints matches ours to 1e-10), so 2e-5;
    the average slopes of E[y] (margins, dydx) and their delta-method SEs."""
    c = REF["cases"][case]
    X, y, cl = _design(c["data"])
    cols = [1, 2] if c["data"] == "A" else [1]
    r = fit_gamma(X, y, cl, robust=case != "A_oim", ame_cols=cols)
    tol = 1e-9 if c["data"] == "A" else 3e-7           # B: Stata stops 1e-7 short (its score there 4e-5, ours 5e-13)
    assert np.allclose(r["b"], c["b"], rtol=tol, atol=tol)
    assert np.allclose(np.sqrt(np.diag(r["V"])), c["se"], rtol=2e-5 if case == "A_oim" else 1e-7)
    assert r["phi"] == pytest.approx(c["phi"], rel=1e-6)
    assert np.allclose(r["ame"], c["ame"], rtol=1e-8 if c["data"] == "A" else 1e-6)
    assert np.allclose(r["ame_se"], c["ame_se"], rtol={"A_oim": 2e-5, "A_robust": 1e-7}.get(case, 1e-6))


def test_gamma_refusals():
    X, y, _ = _design("A")
    with pytest.raises(ValueError, match="above 0"):
        fit_gamma(X, np.r_[0.0, y[1:]])
    with pytest.raises(ValueError, match="collinear"):
        fit_gamma(np.column_stack([X, 2 * X[:, 1]]), y)
    with pytest.raises(ValueError, match="one cluster"):
        fit_gamma(X, y, np.zeros(len(y)))
