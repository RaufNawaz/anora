"""The exact Moran test of OLS residuals against spdep 1.4.3's lm.morantest.exact (two-sided; spdep_moran_exact.json):
49 units on a 7 x 7 grid, y on a constant and two variables, under rook contiguity, 4 nearest neighbours (W not
symmetric) and rook contiguity with one unit cut off (an isolate, zero.policy = TRUE)."""

import json
from pathlib import Path

import numpy as np
import pytest

from anora.spatial.moran_exact import moran_exact

REF = json.loads((Path(__file__).parent / "spdep_moran_exact.json").read_text())


@pytest.mark.parametrize("w", ["rook", "knn", "iso"])
def test_moran_exact_matches_spdep(w):
    y = np.array(REF["y"])
    X = np.column_stack([np.ones(len(y)), REF["x1"], REF["x2"]])
    r = moran_exact(y - X @ np.linalg.lstsq(X, y, rcond=None)[0], X, REF["nb"][w])
    ref = REF["r_" + w]
    assert r["I"] == pytest.approx(ref["I"], rel=1e-12)
    assert r["sd"] == pytest.approx(ref["sd"], rel=1e-8) and r["p"] == pytest.approx(ref["p"], rel=1e-8)


def test_moran_exact_refuses_no_neighbours():
    with pytest.raises(ValueError, match="neighbour"):
        moran_exact(np.arange(5.0), np.ones((5, 1)), [[] for _ in range(5)])
    with pytest.raises(ValueError, match="collinear"):
        moran_exact(np.arange(4.0), np.column_stack([np.ones(4), [1, 1, 0, 0], [0, 0, 1, 1]]), [[1], [0], [3], [2]])


@pytest.mark.parametrize("rho", [0.95, -0.95])
def test_moran_exact_stays_finite_at_the_extremes(rho):
    """Strong autocorrelation either way: 1/2 - II/pi reaches rounding, so sd is kept finite and p floored (~1e-15)."""
    n = 100
    nb = [[j for j in (i - 10, i + 10) if 0 <= j < n] + [j for j in (i - 1, i + 1) if 0 <= j < n and j // 10 == i // 10]
          for i in range(n)]
    W = np.zeros((n, n))
    for i, a in enumerate(nb):
        W[i, a] = 1 / len(a)
    u = np.linalg.solve(np.eye(n) - rho * W, np.random.default_rng(2).normal(size=n))
    X = np.ones((n, 1))
    r = moran_exact(u - u.mean(), X, nb)
    assert np.isfinite(r["sd"]) and 0 < r["p"] < 1e-6 and np.sign(r["sd"]) == np.sign(rho)
