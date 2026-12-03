"""The zero-truncated Poisson (anora.stats.hurdle), the count part of a hurdle model, against statsmodels'
TruncatedLFPoisson: coefficients, the log likelihood, and the robust and clustered sandwiches from statsmodels'
own scores, the Hessian by differencing them (its hessian is numerical)."""
from __future__ import annotations

import json
from pathlib import Path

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


TNB = json.loads((Path(__file__).parent / "stata_tnbreg.json").read_text())["cases"]


@pytest.mark.parametrize("case", range(len(TNB)), ids=[c["name"] for c in TNB])
def test_truncated_nb_matches_stata(case):
    """Stata's tnbreg ..., ll(0) (robust; with exposure; clustered; alpha 0.03): log likelihood at or above Stata's,
    b and ln alpha to its convergence (ln alpha 1e-4 where it is flat: case d, SE 2), the sandwich SEs."""
    from anora.stats.hurdle import fit_truncated_nb
    c = TNB[case]
    st = c["stata"]
    X = np.array(c["X"])
    r = fit_truncated_nb(X, c["y"], np.log(c["pop"]) if "pop" in c else None, c["cl"] if c["name"] == "c" else None)
    se = np.sqrt(np.diag(r["V"]))
    assert r["ll"] >= st["ll"] - 1e-9 and r["ll"] == pytest.approx(st["ll"], abs=1e-8)
    assert [*r["b"][1:], r["b"][0]] == pytest.approx(st["b"][:3], abs=2e-5)
    assert np.log(r["alpha"]) == pytest.approx(st["b"][3], abs=1e-4)
    assert [*se[1:], se[0]] == pytest.approx(st["se"][:3], rel=5e-5)
    assert r["se_alpha"] / r["alpha"] == pytest.approx(st["se"][3], rel=1e-3)   # flat in ln alpha at case d (alpha 0.03)


def test_truncated_nb_refuses_no_overdispersion():
    from anora.stats.hurdle import fit_truncated_nb
    rng = np.random.default_rng(3)
    X = np.column_stack([np.ones(600), rng.normal(size=600)])
    y = 1 + rng.binomial(4, 0.5, 600).astype(float)   # less spread than Poisson: alpha runs to its edge at 0
    with pytest.raises(ValueError, match="alpha runs to 0"):
        fit_truncated_nb(X, y)
