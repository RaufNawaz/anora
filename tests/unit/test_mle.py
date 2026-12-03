"""anora.stats.mle.score_sandwich's proper-maximum check, through the models that use it: scale-free (a design whose
columns differ by 1e8 in scale is not refused), yet a flat ridge is (the truncated negative binomial's alpha running
to infinity); and zip / zinb's separation refusal only where the share of excess zeros rounds to 1."""
import numpy as np
import pytest
from scipy.special import expit

from anora.stats.hurdle import fit_truncated_nb
from anora.stats.logit import fit_logit
from anora.stats.zeroinfl import fit_zinb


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
