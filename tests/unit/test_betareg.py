"""Beta regression (anora.stats.betareg.fit_beta) against Stata 19's betareg, run to tolerance 1e-13, and margins
(stata_betareg.json; at Stata's default tolerances it stops 1e-4 short in b, its log L 2e-6 below ours)."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.betareg import fit_beta

REF = json.loads((Path(__file__).parent / "stata_betareg.json").read_text())


def _design(name):
    """(X with the constant first, y, clusters) for data set A (y x1 x2) or B (y x1 i.grp, clusters c)."""
    d = {k: np.array(v) for k, v in REF["data"][name].items()}
    one = np.ones(len(d["y"]))
    if name == "A":
        return np.column_stack([one, d["x1"], d["x2"]]), d["y"], None
    return np.column_stack([one, d["x1"]] + [d["grp"] == g for g in (2, 3, 4)]).astype(float), d["y"], d["c"]


@pytest.mark.parametrize("case", ["A_oim", "A_robust", "B_cluster"])
def test_beta_matches_stata(case):
    """log L to 1e-10; b and ln phi to 1e-8; SEs to 1e-7 (the Hessian by central differences of the analytic
    gradient); the average slopes of the expected share and their delta-method SEs to 1e-8."""
    c = REF["cases"][case]
    X, y, cl = _design(c["data"])
    cols = [1, 2] if c["data"] == "A" else [1]
    r = fit_beta(X, y, cl, robust=case != "A_oim", ame_cols=cols)
    assert r["ll"] == pytest.approx(c["ll"], abs=1e-10)
    assert np.allclose(np.r_[r["b"], r["ln_phi"]], c["b"], atol=1e-8)
    assert np.allclose(np.r_[np.sqrt(np.diag(r["V"])), r["se_ln_phi"]], c["se"], rtol=1e-7)
    assert np.allclose(r["ame"], c["ame"], rtol=1e-8) and np.allclose(r["ame_se"], c["ame_se"], rtol=1e-8)


def test_beta_refusals():
    X, y, _ = _design("A")
    with pytest.raises(ValueError, match="strictly between 0 and 1"):
        fit_beta(X, np.r_[0.0, y[1:]])
    with pytest.raises(ValueError, match="strictly between 0 and 1"):
        fit_beta(X, np.r_[1.0, y[1:]])
    with pytest.raises(ValueError, match="collinear"):
        fit_beta(np.column_stack([X, X[:, 1] * 3]), y)


def test_beta_column_in_large_units():
    """x1 in units 1e10 times larger (GDP in dollars): the same fit, its coefficient and SE 1e10 times smaller (a step
    by finite differences, 1e-6 of a coefficient of 1e-12, once left it unconverged)."""
    c = REF["cases"]["A_oim"]
    X, y, _ = _design("A")
    r = fit_beta(X * np.r_[1, 1e10, 1], y, ame_cols=[1])
    assert r["ll"] == pytest.approx(c["ll"], abs=1e-10)
    assert r["b"][1] * 1e10 == pytest.approx(c["b"][1], rel=1e-8)
    assert np.sqrt(r["V"][1][1]) * 1e10 == pytest.approx(c["se"][1], rel=1e-7)
