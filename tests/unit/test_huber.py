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


def test_fixed_effects_swept_and_singletons_dropped():
    """With groups the fit is RLM's with the group dummies on the units that share a group; a unit alone in its
    group is dropped (its residual would be 0 and pull the MAD down)."""
    rng = np.random.default_rng(2)
    n, G = 300, 40
    g = rng.integers(0, G, n)
    g[:6] = G + np.arange(6)                               # six singletons
    x = rng.normal(size=n) + 0.2 * g / G
    y = 1 + 0.5 * x + 0.3 * np.sin(g) + rng.standard_t(2, size=n)
    X = np.column_stack([np.ones(n), x])
    r = fit_huber(X, y, groups=g)
    keep = np.array(r["keep"])
    assert (keep == (np.bincount(g)[g] > 1)).all() and not keep[:6].any()
    gk = g[keep]
    D = (gk[:, None] == np.unique(gk)[None, 1:]).astype(float)
    Xd = np.column_stack([np.ones(keep.sum()), x[keep], D])
    m = sm.RLM(y[keep], Xd, M=sm.robust.norms.HuberT()).fit(tol=1e-15, maxiter=2000, conv="coefs")
    assert r["b"][0] is None and r["b"][1] == pytest.approx(m.params[1], rel=1e-9)
    assert r["V"][1][1] == pytest.approx(m.bcov_scaled[1, 1], rel=1e-8) and r["scale"] == pytest.approx(m.scale, rel=1e-9)
