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
    y1 = np.maximum(y, 1.0)
    y1[0] = 0.0                                        # one zero, which Poisson already predicts: no excess
    p1 = sm.GLM(y1, X, family=sm.families.Poisson()).fit()
    with pytest.raises(ValueError, match="runs to 0"):
        fit_zip(X, y1, p1.params, Z=X)
    with pytest.raises(ValueError, match="no unit has a count of 0"):
        fit_zip(X, y + 1, p.params)


def test_inflation_covariates_match_statsmodels(data):
    """inflate(varlist): the inflation's logit on Z = [1, x1], as statsmodels' exog_infl and Stata's zip."""
    X, y, off, _ = data
    n = len(y)
    rng = np.random.default_rng(9)
    Z = np.column_stack([np.ones(n), X[:, 1]])
    y = y.copy()
    y[rng.random(n) < 1 / (1 + np.exp(-(-1.5 + 1.0 * X[:, 1])))] = 0.0
    p = sm.GLM(y, X, family=sm.families.Poisson(), offset=off).fit()
    r = fit_zip(X, y, p.params, off, Z=Z)
    mod = ZeroInflatedPoisson(y, X, exog_infl=Z, offset=off, inflation="logit")
    m = mod.fit(start_params=np.r_[r["g"], r["b"]], method="newton", maxiter=200, tol=1e-14, disp=0)
    assert r["g"] == pytest.approx(m.params[:2], rel=1e-7) and r["b"] == pytest.approx(m.params[2:], rel=1e-7)
    assert r["ll"] == pytest.approx(m.llf, rel=1e-12) and r["se_pi"] is None
    order = [2, 3, 4, 0, 1]
    S = mod.score_obs(m.params)[:, order]
    H = approx_fprime(m.params, mod.score, centered=True)[np.ix_(order, order)]
    Hi = np.linalg.inv(-H)
    full = Hi @ S.T @ S @ Hi * n / (n - 1)
    assert np.array(r["V"]) == pytest.approx(full[:3, :3], rel=1e-6)
    assert np.array(r["Vg"]) == pytest.approx(full[3:, 3:], rel=1e-6)
    pis = 1 / (1 + np.exp(-(Z @ r["g"])))
    assert r["pi"] == pytest.approx(pis.mean())
