"""Oster's delta and beta* (anora.stats.oster) against R's robomit 1.0.6 (o_delta, o_beta; it rounds both to 6
decimals), on data written out here; the fixed-effect case is robomit on the data demeaned by group."""
from __future__ import annotations

import numpy as np
import pytest

from anora.stats.oster import oster


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(11)
    n = 300
    g = rng.integers(0, 12, n)
    u = rng.normal(size=n)
    w1 = rng.normal(size=n) + 0.3 * g / 12
    w2 = rng.normal(size=n)
    x = 0.5 * w1 + 0.4 * u + rng.normal(size=n)
    y = 0.6 * x + 0.7 * w1 - 0.4 * w2 + 0.8 * u + 0.2 * g + rng.normal(size=n)
    return y, x, np.column_stack([w1, w2]), np.eye(12)[g][:, 1:]


def test_matches_robomit(data):
    y, x, W, D = data
    r = oster(y, x, W)
    assert [r["b_short"], r["b_long"], r["r2_short"], r["r2_long"]] == pytest.approx(
        [1.096997525841641, 0.898177641195036, 0.398242728918227, 0.557701278405462], rel=1e-10)
    assert r["delta"] == pytest.approx(2.231299, abs=1e-6) and r["beta_star"] == pytest.approx(0.682511, abs=1e-6)
    r9 = oster(y, x, W, rmax=0.9)
    assert r9["delta"] == pytest.approx(1.563598, abs=1e-6) and r9["beta_star"] == pytest.approx(0.450571, abs=1e-6)
    f = oster(y, x, W, D)
    assert [f["b_short"], f["b_long"], f["r2_short"], f["r2_long"]] == pytest.approx(
        [1.098953675093870, 0.859708087647759, 0.425627594417843, 0.611828413472296], rel=1e-10)
    assert f["delta"] == pytest.approx(2.082088, abs=1e-6) and f["beta_star"] == pytest.approx(0.616438, abs=1e-6)


def test_scale_and_degenerate_cases(data):
    y, x, W, _ = data
    r = oster(y, x, W)
    small = oster(y * 1e-7, x, W)                       # an outcome in tiny units: the same delta
    assert small["delta"] == pytest.approx(r["delta"], rel=1e-8)
    rng = np.random.default_rng(1)
    n = 200
    xo = rng.normal(size=n)
    xo -= xo.mean()
    wo = rng.normal(size=n)
    wo -= wo.mean()
    wo -= xo * (wo @ xo) / (xo @ xo)                    # a control exactly uncorrelated with x
    yo = xo + wo + rng.normal(size=n)
    u = oster(yo, xo, wo[:, None])
    assert u["delta"] is None and u["beta_star"] == u["b_long"]
    g = np.repeat(np.arange(10), 20)
    with pytest.raises(ValueError, match="no control varies"):
        oster(yo, xo, g[:, None].astype(float), np.eye(10)[g][:, 1:])   # constant within each group


def test_refusals(data):
    y, x, W, D = data
    with pytest.raises(ValueError, match="no controls"):
        oster(y, x, np.empty((len(y), 0)))
    with pytest.raises(ValueError, match="does not vary"):
        oster(y, D[:, 0], W, D)
