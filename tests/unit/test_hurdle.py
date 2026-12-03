"""The zero-truncated Poisson (anora.stats.hurdle), the count part of a hurdle model, against statsmodels'
TruncatedLFPoisson: coefficients, the log likelihood, and the robust and clustered sandwiches from statsmodels'
own scores, the Hessian by differencing them (its hessian is numerical)."""
from __future__ import annotations

import numpy as np
import pytest
from statsmodels.discrete.truncated_model import TruncatedLFPoisson
from statsmodels.tools.numdiff import approx_fprime

from anora.stats.hurdle import fit_truncated_poisson


def test_matches_statsmodels():
    rng = np.random.default_rng(5)
    n = 800
    X = np.column_stack([np.ones(n), rng.normal(size=n), rng.uniform(size=n)])
    off = np.log(rng.uniform(0.5, 2, n))
    y = rng.poisson(np.exp(X @ [-0.2, 0.5, 0.6] + off)).astype(float)
    cl = rng.integers(0, 25, n)
    pos = y > 0
    Xp, yp, op, cp = X[pos], y[pos], off[pos], cl[pos]
    m = TruncatedLFPoisson(yp, Xp, offset=op)
    f = m.fit(method="newton", maxiter=200, tol=1e-14, disp=0)
    r = fit_truncated_poisson(Xp, yp, op)
    assert r["b"] == pytest.approx(f.params, rel=1e-8) and r["ll"] == pytest.approx(f.llf, rel=1e-12)
    k = len(yp)
    S, Hi = m.score_obs(f.params), np.linalg.inv(-approx_fprime(f.params, m.score, centered=True))
    assert np.array(r["V"]) == pytest.approx(Hi @ S.T @ S @ Hi * k / (k - 1), rel=1e-6)
    Sg = np.zeros((25, 3))
    np.add.at(Sg, cp, S)
    rc = fit_truncated_poisson(Xp, yp, op, cl=cp)
    assert np.array(rc["V"]) == pytest.approx(Hi @ Sg.T @ Sg @ Hi * 25 / 24, rel=1e-6)
    with pytest.raises(ValueError, match="positive"):
        fit_truncated_poisson(X, y, off)
