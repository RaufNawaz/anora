"""Specification checks (anora.stats.diagnostics) against statsmodels: VIF, Breusch-Pagan (Koenker),
Jarque-Bera and RESET with Stata's powers 2 to 4."""
from __future__ import annotations

import numpy as np
import pytest
import statsmodels.api as sm
from statsmodels.stats.diagnostic import het_breuschpagan, linear_reset
from statsmodels.stats.outliers_influence import variance_inflation_factor
from statsmodels.stats.stattools import jarque_bera

from anora.stats.diagnostics import diagnostics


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
    assert r["bp"]["df"] == 2 and r["jb"]["stat"] == pytest.approx(jarque_bera(fit.resid)[0], rel=1e-10)
    ref = linear_reset(fit, power=4, test_type="fitted", use_f=True)
    assert r["reset"]["stat"] == pytest.approx(float(ref.fvalue), rel=1e-8) and r["reset"]["df"] == [3, n - 9]


def test_collinear_and_exact():
    rng = np.random.default_rng(0)
    x = rng.normal(size=50)
    X = np.column_stack([np.ones(50), x, 2 * x])
    assert diagnostics(x + rng.normal(size=50), X, 2)["vif"] == [None, None]
    with pytest.raises(ValueError, match="exact"):
        diagnostics(3 * x, X[:, :2], 1)
