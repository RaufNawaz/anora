"""The zero-inflated Poisson (anora.stats.zeroinfl) against statsmodels' ZeroInflatedPoisson with a constant
inflation: coefficients, pi, the log likelihood, and the robust and clustered sandwiches from statsmodels' own
scores, the Hessian by differencing them (statsmodels' hessian for this model leaves out the b-g cross terms; its
parameters are (g, b), ours (b, g))."""
from __future__ import annotations

import numpy as np
import pytest
import statsmodels.api as sm
from statsmodels.discrete.count_model import ZeroInflatedPoisson
from statsmodels.tools.numdiff import approx_fprime

from anora.stats.zeroinfl import fit_zip


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(4)
    n = 600
    X = np.column_stack([np.ones(n), rng.normal(size=n), rng.uniform(size=n)])
    off = np.log(rng.uniform(1, 3, n))
    y = rng.poisson(np.exp(X @ [0.3, 0.4, -0.5] + off)).astype(float)
    y[rng.random(n) < 0.25] = 0.0
    return X, y, off, rng.integers(0, 30, n)


def test_matches_statsmodels(data):
    X, y, off, cl = data
    n = len(y)
    p = sm.GLM(y, X, family=sm.families.Poisson(), offset=off).fit()
    r = fit_zip(X, y, p.params, off)
    mod = ZeroInflatedPoisson(y, X, exog_infl=np.ones((n, 1)), offset=off, inflation="logit")
    m = mod.fit(start_params=np.r_[r["g"], r["b"]], method="newton", maxiter=200, tol=1e-14, disp=0)
    assert r["b"] == pytest.approx(m.params[1:], rel=1e-7) and r["g"] == pytest.approx(m.params[0], rel=1e-7)
    assert r["ll"] == pytest.approx(m.llf, rel=1e-12) and r["ll_poisson"] == pytest.approx(p.llf, rel=1e-12)
    order = [1, 2, 3, 0]                                   # statsmodels (g, b) -> ours (b, g)
    S = mod.score_obs(m.params)[:, order]
    H = approx_fprime(m.params, mod.score, centered=True)[np.ix_(order, order)]
    Hi = np.linalg.inv(-H)
    assert np.array(r["V"]) == pytest.approx((Hi @ S.T @ S @ Hi * n / (n - 1))[:3, :3], rel=1e-6)
    Sg = np.zeros((30, 4))
    np.add.at(Sg, cl, S)
    rc = fit_zip(X, y, p.params, off, cl=cl)
    assert np.array(rc["V"]) == pytest.approx((Hi @ Sg.T @ Sg @ Hi * 30 / 29)[:3, :3], rel=1e-6)
    assert 0.15 < r["pi"] < 0.35 and r["zeros"]["observed"] == int((y == 0).sum())
    z = r["zeros"]
    assert abs(z["predicted"] - z["observed"]) < abs(z["predicted_poisson"] - z["observed"])


def test_refusals():
    rng = np.random.default_rng(1)
    n = 400
    X = np.column_stack([np.ones(n), rng.normal(size=n)])
    y = rng.poisson(np.exp(0.5 + 0.3 * X[:, 1])).astype(float)
    p = sm.GLM(y, X, family=sm.families.Poisson()).fit()
    try:
        r = fit_zip(X, y, p.params)
        assert r["pi"] < 0.05
    except ValueError as err:
        assert "runs to 0" in str(err)
    with pytest.raises(ValueError, match="no unit has a count of 0"):
        fit_zip(X, y + 1, p.params)
