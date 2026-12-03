"""Logit (anora.stats.logit) against statsmodels: coefficients, log likelihoods, the robust and clustered
sandwiches (statsmodels' HC0 and cluster pieces with Stata's factors), and the average slopes of the probability (margins, dydx)."""
from __future__ import annotations

import numpy as np
import pytest
import statsmodels.api as sm

from anora.stats.logit import fit_logit, separated


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(6)
    n = 400
    X = np.column_stack([np.ones(n), rng.normal(size=n), rng.integers(0, 2, n)])
    y = (rng.random(n) < 1 / (1 + np.exp(-(X @ [-0.3, 0.8, -0.6])))).astype(float)
    return X, y, rng.integers(0, 20, n)


def test_matches_statsmodels(data):
    X, y, cl = data
    n = len(y)
    r = fit_logit(X, y)
    m = sm.Logit(y, X).fit(disp=0, cov_type="HC0")
    assert r["b"] == pytest.approx(m.params, rel=1e-9)
    assert r["ll"] == pytest.approx(m.llf, rel=1e-12) and r["ll0"] == pytest.approx(m.llnull, rel=1e-12)
    assert np.array(r["V"]) == pytest.approx(m.cov_params() * n / (n - 1), rel=1e-8)
    me = m.get_margeff(at="overall", method="dydx")
    assert r["ame"][1:] == pytest.approx(me.margeff, rel=1e-9)
    assert r["ame_se"][1:] == pytest.approx(me.margeff_se * np.sqrt(n / (n - 1)), rel=1e-6)
    assert np.array(fit_logit(X, y, robust=False)["V"]) == pytest.approx(sm.Logit(y, X).fit(disp=0).cov_params(), rel=1e-8)
    rc = fit_logit(X, y, cl)
    S = X * (y - m.predict())[:, None]
    Sg = np.zeros((20, 3))
    np.add.at(Sg, cl, S)
    Hi = np.linalg.inv(-m.model.hessian(m.params))
    assert np.array(rc["V"]) == pytest.approx(Hi @ Sg.T @ Sg @ Hi * 20 / 19, rel=1e-8)


def test_units_and_skew_are_not_separation():
    """A variable in large units (b near 800) or a skewed one (p(1 - p) near 1e-13 at one unit) still fits."""
    rng = np.random.default_rng(12)
    n = 2000
    x = rng.lognormal(0, 1.2, n)
    X = np.column_stack([np.ones(n), x])
    y = (rng.random(n) < 1 / (1 + np.exp(-(-1 + 0.8 * x)))).astype(float)
    assert fit_logit(X, y)["b"] == pytest.approx(sm.Logit(y, X).fit(disp=0).params, rel=1e-8)
    z = rng.normal(size=400)
    yz = (rng.random(400) < 1 / (1 + np.exp(-z))).astype(float)
    Xz = np.column_stack([np.ones(400), z / 1000])
    assert fit_logit(Xz, yz)["b"] == pytest.approx(sm.Logit(yz, Xz).fit(disp=0).params, rel=1e-8)


def test_refusals():
    X = np.column_stack([np.ones(6), [1.0, 2, 3, 4, 5, 6]])
    with pytest.raises(ValueError, match="0 or 1"):
        fit_logit(X, [0, 1, 2, 0, 1, 0])
    with pytest.raises(ValueError, match="never varies"):
        fit_logit(X, [1, 1, 1, 1, 1, 1])
    with pytest.raises(ValueError, match="perfectly"):
        fit_logit(X, [0, 0, 0, 1, 1, 1])                 # x separates the outcome
    with pytest.raises(ValueError, match="one cluster"):
        fit_logit(X, [0, 1, 0, 1, 1, 0], cl=[3] * 6)


def test_separation_in_near_collinear_columns():
    """y = 1 where x1 - x2 > 0, both near 1e6: the scaled columns hid it (review #8); the LP on X's basis finds it."""
    rng = np.random.default_rng(3)
    n = 5000
    x2 = 1e6 + rng.normal(0, 10, n)
    t = rng.normal(0, 0.1, n)
    assert separated(np.column_stack([np.ones(n), x2 + t, x2]), (t > 0).astype(float))
    y = (rng.random(n) < 1 / (1 + np.exp(-t * 10))).astype(float)
    assert not separated(np.column_stack([np.ones(n), x2 + t, x2]), y)


def test_fractional_matches_a_binomial_glm():
    """Papke-Wooldridge's fractional logit: statsmodels' binomial GLM on shares, robust (HC0 times n / (n - 1),
    as fracreg) and clustered; classical is not offered, the sandwich is always used."""
    rng = np.random.default_rng(3)
    n = 300
    X = np.column_stack([np.ones(n), rng.normal(size=n), rng.uniform(size=n)])
    y = np.clip(1 / (1 + np.exp(-(X @ [-0.5, 0.6, 1.0]))) + rng.normal(scale=0.1, size=n), 0, 1)
    cl = rng.integers(0, 25, n)
    m = sm.GLM(y, X, family=sm.families.Binomial()).fit(cov_type="HC0")
    r = fit_logit(X, y, robust=False, frac=True)
    assert r["b"] == pytest.approx(m.params, rel=1e-9)
    assert np.array(r["V"]) == pytest.approx(m.cov_params() * n / (n - 1), rel=1e-8)
    mu = m.predict()
    assert r["ll"] == pytest.approx(float((y * np.log(mu) + (1 - y) * np.log(1 - mu)).sum()), rel=1e-12)
    mc = sm.GLM(y, X, family=sm.families.Binomial()).fit(cov_type="cluster", cov_kwds={"groups": cl, "use_correction": False})
    assert np.array(fit_logit(X, y, cl, frac=True)["V"]) == pytest.approx(mc.cov_params() * 25 / 24, rel=1e-8)
    with pytest.raises(ValueError, match="share from 0 to 1"):
        fit_logit(X, y * 100, frac=True)


def test_probit_matches_statsmodels(data):
    """Probit: statsmodels' Probit (observed Hessian), HC0 times n / (n - 1) and the clustered sandwich, margins."""
    from anora.stats.logit import fit_probit
    X, y, cl = data
    n = len(y)
    m = sm.Probit(y, X).fit(disp=0, cov_type="HC0", tol=1e-12)
    r = fit_probit(X, y)
    assert r["b"] == pytest.approx(m.params, rel=1e-9) and r["ll"] == pytest.approx(m.llf, rel=1e-12)
    assert r["ll0"] == pytest.approx(m.llnull, rel=1e-9)      # statsmodels fits its null by iteration
    assert np.array(r["V"]) == pytest.approx(m.cov_params() * n / (n - 1), rel=1e-8)
    assert np.array(fit_probit(X, y, robust=False)["V"]) == pytest.approx(sm.Probit(y, X).fit(disp=0).cov_params(), rel=1e-7)
    me = m.get_margeff(at="overall", method="dydx")
    assert r["ame"][1:] == pytest.approx(me.margeff, rel=1e-9)
    assert r["ame_se"][1:] == pytest.approx(me.margeff_se * np.sqrt(n / (n - 1)), rel=1e-6)
    mc = sm.Probit(y, X).fit(disp=0, cov_type="cluster", cov_kwds={"groups": cl, "use_correction": False})
    assert np.array(fit_probit(X, y, cl)["V"]) == pytest.approx(mc.cov_params() * 20 / 19, rel=1e-8)
    with pytest.raises(ValueError, match="0 or 1"):
        fit_probit(X, np.where(y > 0, 0.5, 0.0))
