"""The Freedman-Lane permutation test (anora.stats.permtest): its t is statsmodels', and its p is the share of
permuted refits (done here by brute force with the same permutations) at least as extreme."""
from __future__ import annotations

import numpy as np
import pytest
import statsmodels.api as sm

from anora.stats.permtest import _BATCH, freedman_lane


@pytest.mark.parametrize("vc", ["classical", "hc1", "cluster"])
def test_matches_brute_force(vc):
    rng = np.random.default_rng(5)
    n = 40
    x1, x2 = rng.normal(size=n), rng.normal(size=n)
    cl = rng.integers(0, 8, n)
    y = 1 + 0.3 * x1 + x2 + rng.standard_t(3, size=n)
    X = np.column_stack([np.ones(n), x1, x2])
    kw = {"classical": {}, "hc1": {"cov_type": "HC1"}, "cluster": {"cov_type": "cluster", "cov_kwds": {"groups": cl}}}[vc]
    r = freedman_lane(X, y, 1, B=199, seed=3, vc=vc, cl=cl)
    assert r["t"] == pytest.approx(sm.OLS(y, X).fit(**kw).tvalues[1], rel=1e-8)
    red = sm.OLS(y, X[:, [0, 2]]).fit()
    g = np.random.default_rng(3)
    hits = 0
    for _ in range(199 // _BATCH + 1):
        m = min(199, _BATCH)
        for p in np.argsort(g.random((m, n)), axis=1):
            hits += abs(sm.OLS(red.fittedvalues + red.resid[p], X).fit(**kw).tvalues[1]) >= abs(r["t"]) * (1 - 1e-12)
    assert r["p"] == (1 + hits) / 200


def test_refusals_and_null():
    rng = np.random.default_rng(0)
    n = 30
    X = np.column_stack([np.ones(n), rng.normal(size=n)])
    with pytest.raises(ValueError, match="B:"):
        freedman_lane(X, rng.normal(size=n), 1, B=10)
    with pytest.raises(ValueError, match="collinear"):
        freedman_lane(np.column_stack([X, X[:, 1]]), rng.normal(size=n), 1)
    ps = [freedman_lane(X, rng.normal(size=n), 1, B=199, seed=s)["p"] for s in range(40)]
    assert 0.25 < np.mean(ps) < 0.75                  # under the null the p is about uniform


def test_blocks():
    rng = np.random.default_rng(2)
    n = 36
    X = np.column_stack([np.ones(n), rng.normal(size=n)])
    y = X[:, 1] * 0.3 + rng.normal(size=n)
    free = freedman_lane(X, y, 1, B=199, seed=4)
    assert freedman_lane(X, y, 1, B=199, seed=4, blocks=np.zeros(n))["p"] == free["p"]   # one block: a free shuffle
    within = freedman_lane(X, y, 1, B=199, seed=4, blocks=np.repeat(np.arange(6), 6))
    assert within["t"] == free["t"] and 0 < within["p"] <= 1
    with pytest.raises(ValueError, match="one unit"):
        freedman_lane(X, y, 1, B=199, blocks=np.arange(n))


def test_batches_and_whole_numbers(monkeypatch):
    """The p is the same however the draws are batched (large n gets small batches), and B and seed are whole."""
    import anora.stats.permtest as pt
    rng = np.random.default_rng(7)
    n = 50
    X = np.column_stack([np.ones(n), rng.normal(size=n), rng.normal(size=n)])
    y = X[:, 1] * 0.2 + rng.normal(size=n)
    cl = rng.integers(0, 9, n)
    whole = freedman_lane(X, y, 1, B=299, seed=2, vc="cluster", cl=cl)
    monkeypatch.setattr(pt, "_CELLS", n * 7)        # batches of 7 rows
    assert freedman_lane(X, y, 1, B=299, seed=2, vc="cluster", cl=cl) == whole
    for bad in ({"B": 999.0}, {"B": True}, {"seed": 1.5}, {"seed": -1}):
        with pytest.raises(ValueError, match="whole number"):
            freedman_lane(X, y, 1, **bad)
