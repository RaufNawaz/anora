"""Two-stage least squares (anora.stats.iv) against R's fixest::feols(y ~ w | x ~ z1 + z2) (fixest_iv.json, fixest
in the scratch R library; vcov "iid", "hetero" and ~cl): coefficients, standard errors, the first stage's Wald F
(ivwald), the endogeneity test (wh, classical) and Sargan's statistic; the robust endogeneity test against
statsmodels' OLS of the control function with HC1."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import statsmodels.api as sm

from anora.stats.iv import fit_2sls

REF = json.loads((Path(__file__).parent / "fixest_iv.json").read_text())


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(11)
    n = 400
    w, z1, z2, e = rng.normal(size=n), rng.normal(size=n), rng.uniform(size=n), rng.normal(size=n)
    x = 0.6 * z1 + 0.8 * z2 + 0.3 * w + 0.7 * e + rng.normal(size=n)
    y = 1 + 0.5 * x - 0.4 * w + e * (1 + 0.5 * np.abs(w))
    cl = rng.integers(0, 30, n)
    return y, np.column_stack([np.ones(n), x, w]), np.column_stack([z1, z2]), cl


@pytest.mark.parametrize("key, se, clustered, m", [("iid", "classical", False, 2), ("hetero", "hc1", False, 2),
                                                   ("cluster", "hc1", True, 2), ("just_hetero", "hc1", False, 1)])
def test_matches_fixest(data, key, se, clustered, m):
    y, X, Zx, cl = data
    ref = REF[key]
    r = fit_2sls(y, X, 1, Zx[:, :m], cl=cl if clustered else None, se=se)
    assert r["b"] == pytest.approx(ref["b"], rel=1e-10)
    assert np.sqrt(np.diag(r["V"])) == pytest.approx(ref["se"], rel=1e-10)
    assert r["first"]["F"] == pytest.approx(ref["ivwald"], rel=1e-10)
    if se == "classical":
        assert r["endog"]["F"] == pytest.approx(ref["wh"], rel=1e-10)
    if m > 1:
        assert r["sargan"]["stat"] == pytest.approx(ref["sargan"], rel=1e-10) and r["sargan"]["df"] == 1
    else:
        assert r["sargan"] is None


def test_robust_endogeneity_is_the_control_function(data):
    y, X, Zx, _ = data
    r = fit_2sls(y, X, 1, Zx, se="hc1")
    Z = np.column_stack([X[:, [0, 2]], Zx])
    v = X[:, 1] - sm.OLS(X[:, 1], Z).fit().fittedvalues
    cf = sm.OLS(y, np.column_stack([X, v])).fit(cov_type="HC1")
    assert r["endog"]["F"] == pytest.approx(cf.tvalues[-1] ** 2, rel=1e-10)


def test_refusals(data):
    y, X, _, _ = data
    with pytest.raises(ValueError, match="collinear"):
        fit_2sls(y, X, 1, X[:, [2]])
