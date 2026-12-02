"""NB2 regression (anora.stats.negbin) against statsmodels' NegativeBinomial (nb2): coefficients, alpha, the log
likelihood, and the robust and clustered sandwiches built from statsmodels' own scores and Hessian."""
from __future__ import annotations

import numpy as np
import pytest
import statsmodels.api as sm

from anora.stats.negbin import fit_nb2


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(8)
    n = 300
    X = np.column_stack([np.ones(n), rng.normal(size=n), rng.normal(size=n)])
    off = np.log(rng.uniform(1, 5, n))
    mu = np.exp(X @ [0.4, 0.5, -0.3] + off)
    y = rng.negative_binomial(1 / 0.7, 1 / (1 + 0.7 * mu)).astype(float)
    cl = rng.integers(0, 15, n)
    m = sm.NegativeBinomial(y, X, loglike_method="nb2", offset=off).fit(disp=0, maxiter=500, method="bfgs", gtol=1e-10)
    return X, y, off, cl, m


def test_matches_statsmodels(data):
    X, y, off, cl, m = data
    p = sm.GLM(y, X, family=sm.families.Poisson(), offset=off).fit()
    r = fit_nb2(X, y, p.params, off)
    assert r["b"] == pytest.approx(m.params[:3], rel=1e-6)
    assert r["alpha"] == pytest.approx(m.params[3], rel=1e-5)
    assert r["ll"] == pytest.approx(m.llf, rel=1e-10)
    assert r["ll_poisson"] == pytest.approx(p.llf, rel=1e-10)
    # the sandwich from statsmodels' own pieces (its params are (b, alpha); ours (b, ln alpha) share the b block)
    S = m.model.score_obs(m.params)
    Hi = np.linalg.inv(-m.model.hessian(m.params))
    V = Hi @ S.T @ S @ Hi * len(y) / (len(y) - 1)
    assert np.array(r["V"]) == pytest.approx(V[:3, :3], rel=1e-7)
    rc = fit_nb2(X, y, p.params, off, cl=cl)
    Sg = np.zeros((15, 4))
    np.add.at(Sg, cl, S)
    Vc = Hi @ Sg.T @ Sg @ Hi * 15 / 14
    assert np.array(rc["V"]) == pytest.approx(Vc[:3, :3], rel=1e-7)
    assert r["lr"]["stat"] > 10 and r["lr"]["p"] < 0.001


def test_no_overdispersion_is_refused():
    rng = np.random.default_rng(1)
    n = 400
    X = np.column_stack([np.ones(n), rng.normal(size=n)])
    y = rng.poisson(np.exp(0.5 + 0.3 * X[:, 1])).astype(float)
    p = sm.GLM(y, X, family=sm.families.Poisson()).fit()
    try:
        r = fit_nb2(X, y, p.params)
        assert r["lr"]["p"] > 0.05
    except ValueError as err:
        assert "alpha runs to 0" in str(err)


def test_a_variable_in_large_units():
    """The standard errors do not depend on the units a variable is in (the Hessian is analytic, not differenced)."""
    rng = np.random.default_rng(4)
    n = 500
    pop = rng.uniform(5e4, 2e5, n)
    x1 = rng.normal(size=n)
    mu = np.exp(0.2 + 0.4 * x1 + 1e-5 * pop)
    y = rng.negative_binomial(1 / 0.5, 1 / (1 + 0.5 * mu)).astype(float)
    raw = np.column_stack([np.ones(n), x1, pop])
    scaled = np.column_stack([np.ones(n), x1, pop / 1e6])
    fr = fit_nb2(raw, y, sm.GLM(y, raw, family=sm.families.Poisson()).fit().params)
    fs = fit_nb2(scaled, y, sm.GLM(y, scaled, family=sm.families.Poisson()).fit().params)
    se_r, se_s = np.sqrt(np.diag(fr["V"])), np.sqrt(np.diag(fs["V"]))
    assert fr["b"][2] * 1e6 == pytest.approx(fs["b"][2], rel=1e-6)
    assert se_r[2] * 1e6 == pytest.approx(se_s[2], rel=1e-6) and se_r[0] == pytest.approx(se_s[0], rel=1e-6)
