"""anora.stats.mle.score_sandwich's proper-maximum check, through the models that use it: scale-free (a design whose
columns differ by 1e8 in scale is not refused), yet a flat ridge is (the truncated negative binomial's alpha running
to infinity); zip / zinb's separation refusals (by the LP up front, and where the share rounds to 1, not where it is
near 0); mle.full_rank on columns in far-apart units."""
import numpy as np
import pytest
from scipy.special import expit

from anora.stats.gamma import fit_gamma
from anora.stats.hurdle import fit_truncated_nb
from anora.stats.logit import fit_logit
from anora.stats.zeroinfl import fit_zinb, fit_zip


def test_graded_design_is_not_refused():
    """Columns scaled by 1e-6 to 1e6 (with means far from 0): the unscaled Hessian's top eigenvalue rounds to >= 0,
    yet the fit is fine: its SEs are the rescaled design's, divided by the scales."""
    rng = np.random.default_rng(171)
    n = 400
    s = 10.0 ** rng.uniform(-6, 6, 3)
    Z = rng.normal(size=(n, 3)) + rng.uniform(-3, 3, 3)
    y = (rng.uniform(size=n) < expit(Z @ [0.5, -0.4, 0.3])).astype(float)
    r = fit_logit(np.column_stack([np.ones(n), Z * s]), y, None, False)
    r1 = fit_logit(np.column_stack([np.ones(n), Z]), y, None, False)
    assert np.sqrt(np.diag(r["V"]))[1:] == pytest.approx(np.sqrt(np.diag(r1["V"]))[1:] / s, rel=1e-6)


def test_truncated_nb_ridge_is_refused():
    """NB2 counts with alpha 20 and few positives: the truncated NB's alpha runs to infinity (the logarithmic
    distribution's limit), where only b0 + ln alpha is identified; it reported alpha 1e12 with nan SEs."""
    rng = np.random.default_rng(4 + 100 * 1000)
    n = 1000
    x = rng.normal(size=n)
    mu = np.exp(0.7 + 0.5 * x)
    y = rng.negative_binomial(1 / 20, 1 / (1 + 20 * mu)).astype(float)
    X = np.column_stack([np.ones(n), x])
    with pytest.raises(ValueError, match="no proper maximum"):
        fit_truncated_nb(X[y > 0], y[y > 0])


def test_zinb_far_negative_inflation_is_not_separation():
    """The inflation's logit from -40 to 40 over x, zeros and positives on both sides of pi = 1/2: pi near 0 at
    small x is harmless, so the fit stands (it was refused as separation)."""
    rng = np.random.default_rng(7)
    n = 1500
    x = rng.uniform(0, 200, n)
    z = rng.normal(size=n)
    X, Z = np.column_stack([np.ones(n), z]), np.column_stack([np.ones(n), x])
    mu = np.exp(1 + 0.4 * z)
    y = np.where(rng.uniform(size=n) < expit(-40 + 0.4 * x), 0, rng.negative_binomial(2, 1 / (1 + 0.5 * mu))).astype(float)
    r = fit_zinb(X, y, np.linalg.lstsq(X, np.log(y + 0.5), rcond=None)[0], Z=Z)
    assert np.all(np.isfinite(np.diag(r["Vg"]))) and r["g"][1] > 0


def test_columns_in_far_apart_units_are_not_collinear():
    """GDP in dollars (1e9 to 1e13) beside a share: numpy's matrix_rank on the raw columns called this collinear
    (its tolerance above the true small singular values); on unit-length columns it is full rank, and the fit is
    the rescaled design's."""
    rng = np.random.default_rng(2)
    n = 3000
    gdp, sh = np.exp(rng.uniform(np.log(1e9), np.log(1e13), n)), rng.uniform(0, 1, n)
    y = rng.gamma(2.0, np.exp(1 + 0.2 * np.log(gdp / 1e11) - 0.5 * sh) / 2)
    r = fit_gamma(np.column_stack([np.ones(n), gdp, sh]), y)
    r1 = fit_gamma(np.column_stack([np.ones(n), gdp / 1e11, sh]), y)
    assert r["b"][1] * 1e11 == pytest.approx(r1["b"][1], rel=1e-8)
    with pytest.raises(ValueError, match="collinear"):
        fit_gamma(np.column_stack([np.ones(n), gdp, sh, 2 * sh]), y)


@pytest.mark.parametrize("fit", [fit_zip, fit_zinb])
def test_inflation_dummy_that_separates_the_zeros(fit):
    """A dummy that is 1 only where the count is 0: its inflation coefficient runs off (Stata: 22.6, SE 6448), yet the
    fit stops with the share short of rounding to 1 and a tiny SE; refused up front by the LP."""
    rng = np.random.default_rng(11)
    n = 400
    z = rng.normal(size=n)
    d = (rng.random(n) < 0.15).astype(float)
    X = np.column_stack([np.ones(n), z])
    y = rng.poisson(rng.gamma(2.0, np.exp(0.8 + 0.3 * z) / 2)).astype(float)
    y[(rng.random(n) < 0.2) | (d == 1)] = 0
    with pytest.raises(ValueError, match="separates the excess zeros"):
        fit(X, y, np.linalg.lstsq(X, np.log(y + 0.5), rcond=None)[0], Z=np.column_stack([np.ones(n), d]))
