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


@pytest.mark.parametrize("se, clustered", [("classical", False), ("hc1", False), ("hc1", True)])
def test_anderson_rubin_set_is_where_the_reduced_form_test_crosses(data, se, clustered):
    """At each bound the AR statistic (y - b0 x on Z, the instrument's t squared) is the 5% critical value; at 0 it
    is the reduced form's test. A weak instrument (noise) gives the line outside two values or every value."""
    from scipy.stats import f as fdist

    from anora.stats.iv import _ols
    y, X, Zx, cl = data
    c = cl if clustered else None
    Z = np.column_stack([X[:, [0, 2]], Zx[:, :1]])

    def ar(b0):
        b, V, _, _ = _ols(y - b0 * X[:, 1], Z, c, se)
        return b[-1] ** 2 / V[-1, -1]
    r = fit_2sls(y, X, 1, Zx[:, :1], cl=c, se=se)
    a = r["ar"]
    q = fdist.isf(0.05, 1, r["df"])
    assert a["kind"] == "interval" and a["lo"] < r["b"][1] < a["hi"] and a["F"] == pytest.approx(ar(0.0), rel=1e-10)
    assert ar(a["lo"]) == pytest.approx(q, rel=1e-8) and ar(a["hi"]) == pytest.approx(q, rel=1e-8)
    noise = np.random.default_rng(1).normal(size=(len(y), 1))
    w = fit_2sls(y, X, 1, noise, cl=c, se=se)["ar"]
    assert w["kind"] in ("outside", "all")
    if w["kind"] == "outside":
        Z = np.column_stack([X[:, [0, 2]], noise])
        assert ar(w["lo"]) == pytest.approx(q, rel=1e-8) and ar(w["hi"]) == pytest.approx(q, rel=1e-8)
    assert fit_2sls(y, X, 1, Zx, cl=c, se=se)["ar"]["kind"] is None


def test_refusals(data):
    y, X, Zx, _ = data
    with pytest.raises(ValueError, match="collinear"):
        fit_2sls(y, X, 1, X[:, [2]])
    with pytest.raises(ValueError, match="exactly"):
        fit_2sls(y, X, 1, X[:, [1]] * 2 + 1)
    with pytest.raises(ValueError, match="one cluster"):      # was ZeroDivisionError (G - 1), a 500 from the server
        fit_2sls(y, X, 1, Zx, cl=np.zeros(len(y)))


def test_anderson_rubin_df_is_the_reduced_forms(data):
    """With three instruments the AR F has n - (columns of Z) degrees of freedom, as statsmodels' F test of the
    reduced form (and ivreg2's N - L)."""
    y, X, Zx, _ = data
    Z3 = np.column_stack([Zx, Zx[:, 0] * Zx[:, 1]])
    r = fit_2sls(y, X, 1, Z3, se="classical")
    Z = np.column_stack([X[:, [0, 2]], Z3])
    ft = sm.OLS(y, Z).fit().f_test(np.eye(5)[2:])
    assert r["ar"]["df2"] == len(y) - 5 and r["ar"]["F"] == pytest.approx(float(ft.fvalue), rel=1e-10)
    assert r["ar"]["p"] == pytest.approx(float(ft.pvalue), rel=1e-10)
