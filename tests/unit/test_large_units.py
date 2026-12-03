"""A regressor in large units (GDP in dollars, b ~ 1e-12): the likelihood fits that search with BFGS or finite
differences (zip, zinb, the truncated negative binomial, Firth's logit) run on columns rescaled to unit size
(anora.stats.mle.unit_scale) and map b and V back, so the fit is the unit-scale one with b and its SE 1e10 times
smaller. Each once refused ("did not converge", "no proper maximum")."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.hurdle import fit_truncated_nb
from anora.stats.logit import fit_firth
from anora.stats.mixed import _poisson
from anora.stats.zeroinfl import fit_zinb, fit_zip

HERE = Path(__file__).parent
S = np.r_[1.0, 1e10, 1.0]                              # the second column in units 1e10 times smaller


def _same(r, big, keys=("b",)):
    """big's coefficient and SE on the scaled column are r's / 1e10; the rest and log L unchanged."""
    for k in keys:
        assert np.allclose(np.array(big[k]) * S[:len(big[k])] ** (k == "b"), r[k], rtol=1e-6, atol=1e-10)
    assert np.allclose(np.sqrt(np.diag(big["V"])) * S, np.sqrt(np.diag(r["V"])), rtol=1e-5)
    assert big["ll"] == pytest.approx(r["ll"], abs=1e-7)


def test_zero_inflated_and_truncated_nb():
    c = json.loads((HERE / "stata_zinb.json").read_text())["cases"][1]          # inflate(x1 x2)
    X, y = np.array(c["X"]), np.array(c["y"])
    off = np.log(c["pop"]) if "pop" in c else None
    b0 = _poisson(X, y, np.zeros(len(y)) if off is None else off)[0]
    Xs = X * S
    for fit in (fit_zip, fit_zinb):
        r, big = fit(X, y, b0, off, None, X), fit(Xs, y, b0 / S, off, None, Xs)
        _same(r, big)
        assert np.allclose(np.array(big["g"]) * S, r["g"], rtol=1e-6)
    pos = y > 0
    _same(fit_truncated_nb(X[pos], y[pos]), fit_truncated_nb(Xs[pos], y[pos]))


def test_firth():
    rng = np.random.default_rng(1)
    X = np.column_stack([np.ones(120), rng.normal(size=120), rng.normal(size=120)])
    y = (rng.random(120) < 1 / (1 + np.exp(-X @ [0.2, 1.0, -0.5]))).astype(float)
    r, big = fit_firth(X, y, [1]), fit_firth(X * S, y, [1])
    assert np.allclose(np.array(big["b"]) * S, r["b"], rtol=1e-6)
    assert np.allclose(np.sqrt(np.diag(big["V"])) * S, np.sqrt(np.diag(r["V"])), rtol=1e-5)
    assert big["tests"][0]["p"] == pytest.approx(r["tests"][0]["p"], rel=1e-6)
    assert big["tests"][0]["lo"] * 1e10 == pytest.approx(r["tests"][0]["lo"], rel=1e-6)


def test_rank_guards_judge_unit_length_columns():
    """A column in units ~1e13 beside a share: numpy's raw matrix_rank calls the design collinear; the guards of the
    mixed model, 2SLS, Box-Cox and the permutation test judge unit-length columns (mle.full_rank) and fit it."""
    from anora.stats.boxcox import fit_boxcox
    from anora.stats.iv import fit_2sls
    from anora.stats.mixed import fit_mixed
    from anora.stats.permtest import freedman_lane
    r = np.random.default_rng(3)
    n = 120
    share, gdp, z = r.uniform(size=n), r.lognormal(30, 1, n), r.normal(size=n)
    X = np.column_stack([np.ones(n), share, gdp])
    assert np.linalg.matrix_rank(X) < 3                    # the raw rank the old guards used
    y = np.exp(1 + share + 1e-13 * gdp / 2 + r.normal(0, 0.3, n))
    assert fit_mixed(y, X, r.integers(0, 8, n))["b"] is not None
    assert fit_boxcox(y, X)["theta"] is not None
    assert fit_2sls(y, np.column_stack([X, z + r.normal(size=n)]), 3, np.column_stack([z, z ** 2]))["b"] is not None
    assert freedman_lane(X, y, 1, B=99)["p"] is not None
