"""Huber's M-estimator (anora.stats.huber) against statsmodels' RLM with its defaults (HuberT, MAD scale, H1),
run to the fixed point."""
from __future__ import annotations

import numpy as np
import pytest
import statsmodels.api as sm

from anora.stats.huber import fit_huber


def test_matches_statsmodels():
    rng = np.random.default_rng(9)
    n = 200
    X = np.column_stack([np.ones(n), rng.normal(size=n), rng.normal(size=n)])
    y = X @ [1.0, 0.5, -0.3] + rng.standard_t(2, size=n)
    y[:5] += 15                                            # a few far-off units
    r = fit_huber(X, y)
    m = sm.RLM(y, X, M=sm.robust.norms.HuberT()).fit(tol=1e-15, maxiter=2000, conv="coefs")
    assert r["b"] == pytest.approx(m.params, rel=1e-9)
    assert r["scale"] == pytest.approx(m.scale, rel=1e-9)
    assert np.array(r["V"]) == pytest.approx(m.bcov_scaled, rel=1e-8)
    assert r["weights"] == pytest.approx(m.weights, rel=1e-8)
    assert min(r["weights"][:5]) < 0.5                    # the far-off units are downweighted


def test_refusals():
    X = np.column_stack([np.ones(6), [1.0, 2, 3, 4, 5, 6]])
    with pytest.raises(ValueError, match="collinear"):
        fit_huber(np.column_stack([X, X[:, 1]]), np.arange(6.0))
    with pytest.raises(ValueError, match="scale is 0"):
        fit_huber(X, 2 * X[:, 1])
