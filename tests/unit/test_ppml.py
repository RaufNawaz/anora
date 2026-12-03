"""Poisson pseudo-maximum likelihood (anora.stats.ppml) against Stata 19's poisson, vce(robust) / vce(cluster) and
margins, dydx on a non-count outcome with 0s (stata_ppml.json), and the separated units ppmlhdfe leaves out."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.ppml import fit_ppml, separated_rows

REF = json.loads((Path(__file__).parent / "stata_ppml.json").read_text())
D = {k: np.array(v) for k, v in REF["data"].items()}
X = np.column_stack([np.ones(len(D["y"])), D["x1"], D["x2"]])
ORDER = [1, 2, 0]                                      # ours (constant first) in Stata's order (x1 x2 _cons)


def test_robust_and_clustered_match_stata():
    """log L to 1e-9; b to Stata's convergence (5e-8); the sandwich SEs and average slopes to 1e-7."""
    r = fit_ppml(X, D["y"], ame_cols=[1, 2])
    st = REF["robust"]
    assert r["ll"] == pytest.approx(st["ll"], abs=1e-9)
    assert np.allclose(np.array(r["b"])[ORDER], st["b"], atol=5e-8)
    assert np.allclose(np.sqrt(np.diag(r["V"]))[ORDER], st["se"], rtol=1e-7)
    assert np.allclose(r["ame"], st["ame"], rtol=1e-7) and np.allclose(r["ame_se"], st["ame_se"], rtol=1e-6)
    c = fit_ppml(X, D["y"], D["c"])
    assert np.allclose(np.sqrt(np.diag(c["V"]))[ORDER], REF["cluster"]["se"], rtol=1e-7)


def test_separated_units_left_out():
    """d is 1 only where y is 0: exactly those units go (Stata's poisson instead reports b_d = -18, converged), and
    the fit on the rest is Stata's on d == 0."""
    out = separated_rows(np.column_stack([X, D["d"]]), D["y"])
    assert (out == (D["d"] == 1)).all() and not separated_rows(X, D["y"]).any()
    r = fit_ppml(X[~out], D["y"][~out])
    assert (~out).sum() == REF["separated"]["n"]
    assert np.allclose(np.array(r["b"])[ORDER], REF["separated"]["b"], atol=5e-8)
    assert np.allclose(np.sqrt(np.diag(r["V"]))[ORDER], REF["separated"]["se"], rtol=1e-7)
    g = np.repeat([0.0, 1.0], 5)                       # a fixed-effect group whose outcome is 0 throughout
    Xg = np.column_stack([np.ones(10), np.arange(10.0) % 3, g])
    assert (separated_rows(Xg, np.r_[np.arange(1.0, 6), np.zeros(5)]) == (g == 1)).all()


def test_refusals():
    with pytest.raises(ValueError, match="negative"):
        fit_ppml(X, D["y"] - 1)
    with pytest.raises(ValueError, match="collinear"):
        fit_ppml(np.column_stack([X, X[:, 1] * 2]), D["y"])


@pytest.mark.parametrize("far", [1e6, 1e10, 1e13])
def test_a_far_out_zero_is_not_separated(far):
    """Scaled on the positive rows: one unit at 0 with x far beyond the rest does not make x look null among the
    positives (it was dropped from 1e10 on), while an all-0 fixed-effect group still is."""
    r = np.random.default_rng(4)
    x = r.uniform(0, 1, 60)
    y = r.poisson(np.exp(0.5 + x)).astype(float)
    y[0], x[0] = 0.0, far
    X = np.column_stack([np.ones(60), x])
    assert not separated_rows(X, y)[0]
    g = np.zeros(60)
    g[50:] = 1
    y2 = y.copy()
    y2[50:] = 0
    assert separated_rows(np.column_stack([X, g]), y2)[50:].all()
