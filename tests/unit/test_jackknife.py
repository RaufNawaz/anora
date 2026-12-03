"""Jackknife standard errors (anora.stats.jackknife) against R's sandwich 3.1.3 (sandwich_jackknife.json):
vcovHC(type = "HC3") without clusters, vcovJK(cluster = ~cl, center = "estimate") (CV3) with them, and with
fixed effects clustered by their own groups (each refit leaves a dummy all 0) R's own loop of lm refits."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.jackknife import jackknife

REF = json.loads((Path(__file__).parent / "sandwich_jackknife.json").read_text())


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(21)
    n = 120
    g = rng.integers(0, 8, n)
    x = rng.normal(size=n) + 0.3 * g
    w = rng.uniform(size=n)
    y = 1 + 0.5 * x - 0.2 * w + 0.4 * g + rng.normal(size=n) * (1 + np.abs(x))
    return y, np.column_stack([np.ones(n), x, w]), g, rng.integers(0, 15, n)


def test_hc3_and_cv3_match_sandwich(data):
    y, X, _, cl = data
    assert jackknife(X, y)["V"].ravel() == pytest.approx(REF["hc3"], rel=1e-10)
    r = jackknife(X, y, cl)
    assert r["V"].ravel() == pytest.approx(REF["jk"], rel=1e-10) and r["G"] == 15 and r["df"] == 14


def test_fixed_effects_clustered_by_their_groups(data):
    y, X, g, _ = data
    D = (g[:, None] == np.arange(1, 8)[None, :]).astype(float)   # group 0 the base
    Xf = np.column_stack([X, D])
    r = jackknife(Xf, y, g)
    assert r["V"][1:3, 1:3].ravel() == pytest.approx(REF["fe_jk"], rel=1e-9)
    assert jackknife(Xf, y)["V"][1:3, 1:3].ravel() == pytest.approx(REF["fe_hc3"], rel=1e-10)


def test_a_unit_alone_in_its_group_adds_nothing(data):
    y, X, g, _ = data
    g = g.copy()
    g[0] = 99                                          # alone: leverage 1, residual 0
    D = (g[:, None] == np.array([1, 2, 3, 4, 5, 6, 7, 99])[None, :]).astype(float)
    r = jackknife(np.column_stack([X, D]), y)
    rest = jackknife(np.column_stack([X, D[:, :-1]])[1:], y[1:])
    assert np.isfinite(r["V"]).all() and r["V"][1:3, 1:3] == pytest.approx(rest["V"][1:3, 1:3], rel=1e-9)


def test_refusals(data):
    y, X, _, _ = data
    with pytest.raises(ValueError, match="one cluster"):
        jackknife(X, y, np.zeros(len(y)))


def test_poisson_cv3_matches_sandwich():
    """CV3 of a Poisson fit with an offset against sandwich::vcovJK of the glm (sandwich_jackknife_poisson.json),
    and with fixed effects clustered by their own groups against R's loop of glm refits."""
    from anora.stats.jackknife import jackknife_poisson
    ref = json.loads((Path(__file__).parent / "sandwich_jackknife_poisson.json").read_text())
    rng = np.random.default_rng(31)
    n = 150
    g = rng.integers(0, 6, n)
    x, w, off = rng.normal(size=n), rng.uniform(size=n), np.log(rng.uniform(1, 3, n))
    y = rng.poisson(np.exp(0.2 + 0.4 * x - 0.3 * w + 0.15 * g + off)).astype(float)
    cl = rng.integers(0, 12, n)
    X = np.column_stack([np.ones(n), x, w])
    assert jackknife_poisson(X, y, off, cl)["V"].ravel() == pytest.approx(ref["jk"], rel=1e-7)
    Xf = np.column_stack([X, (g[:, None] == np.arange(1, 6)[None, :]).astype(float)])
    r = jackknife_poisson(Xf, y, off, g)
    assert r["V"][1:3, 1:3].ravel() == pytest.approx(ref["fe_jk"], rel=1e-7) and r["G"] == 6
    assert np.isnan(r["b_minus"][1, 3]) and not np.isnan(r["b_minus"][1, :3]).any()   # group 1's dummy dropped
    with pytest.raises(ValueError, match="not clustered"):
        jackknife_poisson(X, y, off)
