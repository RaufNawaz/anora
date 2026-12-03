"""The zero-truncated Poisson (anora.stats.hurdle), the count part of a hurdle model, against statsmodels'
TruncatedLFPoisson: coefficients, the log likelihood, and the robust and clustered sandwiches from statsmodels'
own scores, the Hessian by differencing them (its hessian is numerical)."""
from __future__ import annotations

import numpy as np
import pytest
from statsmodels.discrete.truncated_model import TruncatedLFPoisson
from statsmodels.tools.numdiff import approx_fprime

from anora.stats.hurdle import fit_truncated_poisson


def test_matches_statsmodels():
    rng = np.random.default_rng(5)
    n = 800
    X = np.column_stack([np.ones(n), rng.normal(size=n), rng.uniform(size=n)])
    off = np.log(rng.uniform(0.5, 2, n))
    y = rng.poisson(np.exp(X @ [-0.2, 0.5, 0.6] + off)).astype(float)
    cl = rng.integers(0, 25, n)
    pos = y > 0
    Xp, yp, op, cp = X[pos], y[pos], off[pos], cl[pos]
    m = TruncatedLFPoisson(yp, Xp, offset=op)
    f = m.fit(method="newton", maxiter=200, tol=1e-14, disp=0)
    r = fit_truncated_poisson(Xp, yp, op)
    assert r["b"] == pytest.approx(f.params, rel=1e-8) and r["ll"] == pytest.approx(f.llf, rel=1e-12)
    k = len(yp)
    S, Hi = m.score_obs(f.params), np.linalg.inv(-approx_fprime(f.params, m.score, centered=True))
    assert np.array(r["V"]) == pytest.approx(Hi @ S.T @ S @ Hi * k / (k - 1), rel=1e-6)
    Sg = np.zeros((25, 3))
    np.add.at(Sg, cp, S)
    rc = fit_truncated_poisson(Xp, yp, op, cl=cp)
    assert np.array(rc["V"]) == pytest.approx(Hi @ Sg.T @ Sg @ Hi * 25 / 24, rel=1e-6)
    with pytest.raises(ValueError, match="positive"):
        fit_truncated_poisson(X, y, off)


def test_the_hurdle_matches_pscl():
    """The two parts against R's pscl 1.5.9 (pscl_hurdle.json): hurdle(y ~ x + w + offset(off) | x + w,
    dist = "poisson", zero.dist = "binomial"), the offset in the count part only, as hurdle_of fits it. pscl
    maximises by optim (reltol 1e-14), so to about 1e-6."""
    import json
    from pathlib import Path

    from anora.stats.logit import fit_logit
    ref = json.loads((Path(__file__).parent / "pscl_hurdle.json").read_text())
    rng = np.random.default_rng(41)
    n = 300
    x, w, off = rng.normal(size=n), rng.uniform(size=n), np.log(rng.uniform(0.5, 2, n))
    y = rng.poisson(np.exp(0.3 + 0.5 * x + off)).astype(float)
    y[rng.random(n) < 1 / (1 + np.exp(-(-0.5 + 0.8 * w)))] = 0
    X = np.column_stack([np.ones(n), x, w])
    pos = y > 0
    c = fit_truncated_poisson(X[pos], y[pos], off[pos])
    z = fit_logit(X, pos.astype(float))
    assert c["b"] == pytest.approx(ref["count"], rel=1e-5) and z["b"] == pytest.approx(ref["zero"], rel=1e-5)
    assert c["ll"] + z["ll"] == pytest.approx(ref["ll"], rel=1e-9)
