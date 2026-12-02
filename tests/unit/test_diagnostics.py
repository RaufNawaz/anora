"""Specification checks (anora.stats.diagnostics) against statsmodels: VIF, Breusch-Pagan (Koenker),
Jarque-Bera and RESET with Stata's powers 2 to 4."""
from __future__ import annotations

import numpy as np
import pytest
import statsmodels.api as sm
from scipy.stats import poisson
from statsmodels.stats.diagnostic import het_breuschpagan, het_white, linear_reset
from statsmodels.stats.outliers_influence import variance_inflation_factor
from statsmodels.stats.stattools import jarque_bera

from anora.stats.diagnostics import diagnostics, dispersion


def test_matches_statsmodels():
    rng = np.random.default_rng(4)
    n = 200
    x1 = rng.normal(size=n)
    x2 = 0.6 * x1 + rng.normal(size=n)
    dummies = np.eye(4)[rng.integers(0, 4, n)][:, 1:]                 # conditioned on, not reported
    y = 1 + x1 + 0.5 * x2**2 + rng.standard_t(4, size=n) * (1 + abs(x1))
    X = np.column_stack([np.ones(n), x1, x2, dummies])
    r = diagnostics(y, X, 2)
    fit = sm.OLS(y, X).fit()
    assert r["vif"] == pytest.approx([variance_inflation_factor(X, j) for j in (1, 2)], rel=1e-10)
    assert r["bp"]["stat"] == pytest.approx(het_breuschpagan(fit.resid, X[:, :3], robust=True)[0], rel=1e-10)
    lm, lmp = het_white(fit.resid, X[:, :3])[:2]
    assert r["white"]["stat"] == pytest.approx(lm, rel=1e-10) and r["white"]["p"] == pytest.approx(lmp, rel=1e-8)
    assert r["white"]["df"] == 5
    d = (x1 > 0).astype(float)                                    # a dummy's square is itself: dropped, not counted
    assert diagnostics(y, np.column_stack([np.ones(n), x1, d]), 2)["white"]["df"] == 4
    assert r["bp"]["df"] == 2 and r["jb"]["stat"] == pytest.approx(jarque_bera(fit.resid)[0], rel=1e-10)
    ref = linear_reset(fit, power=4, test_type="fitted", use_f=True)
    assert r["reset"]["stat"] == pytest.approx(float(ref.fvalue), rel=1e-8) and r["reset"]["df"] == [3, n - 9]
    Xs = X[:, :3] / np.linalg.norm(X[:, :3], axis=0)          # Belsley: unit-length columns, intercept in
    ev = np.linalg.eigvalsh(Xs.T @ Xs)
    assert r["cond"] == pytest.approx(np.sqrt(ev.max() / ev.min()), rel=1e-9)
    assert [r["ic"][k] for k in ("ll", "aic", "bic")] == pytest.approx([fit.llf, fit.aic, fit.bic], rel=1e-10)


def test_collinear_and_exact():
    rng = np.random.default_rng(0)
    x = rng.normal(size=50)
    X = np.column_stack([np.ones(50), x, 2 * x])
    assert diagnostics(x + rng.normal(size=50), X, 2)["vif"] == [None, None]
    with pytest.raises(ValueError, match="exact"):
        diagnostics(3 * x, X[:, :2], 1)


def test_dispersion_matches_statsmodels_and_aer_formulas():
    # Checked separately, outside the tests, against AER::dispersiontest's RecreationDemand example (Kleiber and
    # Zeileis 2008): dispersion 6.566, z 2.4116, p 0.00794; NB2 alpha 1.316, z 2.938, p 0.00165, all matched.
    rng = np.random.default_rng(3)
    n = 400
    X = np.column_stack([np.ones(n), rng.normal(size=n), rng.normal(size=n)])
    mu0 = np.exp(X @ [0.5, 0.4, -0.3])
    for y, over in ((rng.poisson(mu0), False), (rng.negative_binomial(1.0, 1 / (1 + mu0)), True)):
        g = sm.GLM(y, X, family=sm.families.Poisson()).fit()
        d = dispersion(y, g.mu, 3)
        assert d["pearson"]["stat"] == pytest.approx(g.pearson_chi2, rel=1e-10)
        assert d["deviance"]["stat"] == pytest.approx(g.deviance, rel=1e-10)
        assert [d["ic"][k] for k in ("ll", "aic")] == pytest.approx([g.llf, g.aic], rel=1e-10)
        assert d["ic"]["bic"] == pytest.approx(-2 * g.llf + 3 * np.log(n), rel=1e-10)     # Stata's BIC, not GLM's
        aux = ((y - g.mu) ** 2 - y) / g.mu
        assert d["nb1"]["dispersion"] == pytest.approx(1 + aux.mean())
        assert d["nb1"]["z"] == pytest.approx(np.sqrt(n) * aux.mean() / aux.std(ddof=1))
        o = sm.OLS(aux, g.mu).fit()
        assert d["nb2"]["alpha"] == pytest.approx(o.params[0]) and d["nb2"]["z"] == pytest.approx(o.tvalues[0])
        assert d["zeros"]["observed"] == int((y == 0).sum())
        assert d["zeros"]["predicted"] == pytest.approx(poisson.pmf(0, g.mu).sum(), rel=1e-12)   # sum of dpois(0, mu)
        assert (d["nb2"]["p"] < 0.001) == over and (d["pearson"]["ratio"] > 1.5) == over


def test_qq_points_match_r_rstandard_and_ppoints():
    from scipy.stats import norm
    from statsmodels.stats.outliers_influence import OLSInfluence

    from anora.stats.diagnostics import qq_points
    rng = np.random.default_rng(4)
    for n in (8, 60):
        X = np.column_stack([np.ones(n), rng.normal(size=n), rng.normal(size=n)])
        y = X @ [1, 2, -1] + rng.standard_t(4, size=n)
        fit = sm.OLS(y, X).fit()
        q = qq_points(X, fit.resid)
        a = 3 / 8 if n <= 10 else 1 / 2
        assert np.allclose(q["resid"], np.sort(OLSInfluence(fit).resid_studentized_internal), rtol=1e-10)
        assert np.allclose(q["theory"], norm.ppf((np.arange(1, n + 1) - a) / (n + 1 - 2 * a)), rtol=1e-12)
    big = qq_points(np.ones((5000, 1)), rng.normal(size=5000))
    assert len(big["resid"]) == 1000 and big["n"] == 5000 and big["resid"] == sorted(big["resid"])
