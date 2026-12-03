"""The random-intercept model (anora.stats.mixed) against Stata 19's mixed (stata_mixed.json)."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.mixed import fit_mixed

CASES = json.loads((Path(__file__).parent / "stata_mixed.json").read_text())["cases"]


@pytest.mark.parametrize("case", range(len(CASES)))
@pytest.mark.parametrize("m", ["ml", "reml"])
def test_mixed_matches_stata(case, m):
    """The log likelihood to 1e-9 (anora's never lower but for rounding: Stata stops its search earlier), the LR test against OLS
    exactly, and b, its standard errors and the two standard deviations to Stata's convergence, about 1e-6."""
    c = CASES[case]
    st = c[m]
    r = fit_mixed(c["y"], c["X"], c["g"], reml=m == "reml")
    assert r["ll"] == pytest.approx(st["ll"], abs=1e-9) and r["ll"] >= st["ll"] - 1e-12 * abs(st["ll"])
    assert r["lr"] == pytest.approx(st["chi2_c"], rel=1e-8) and r["p_lr"] == pytest.approx(st["p_c"], rel=1e-6)
    assert [*r["b"][1:], r["b"][0]] == pytest.approx(st["b"][:3], rel=1e-5, abs=1e-6)
    assert [*r["se"][1:], r["se"][0]] == pytest.approx(st["se"][:3], rel=1e-5, abs=1e-6)
    assert [r["sd_u"], r["sd_e"]] == pytest.approx(np.exp(st["b"][3:5]), rel=1e-5, abs=1e-5)
    assert r["icc"] == pytest.approx(r["sd_u"] ** 2 / (r["sd_u"] ** 2 + r["sd_e"] ** 2), rel=1e-12)


def test_mixed_at_the_boundary_and_refusals():
    """Groups whose units differ more within than between: no variance between them, so OLS (LR 0, p 1)."""
    rng = np.random.default_rng(2)
    g = np.repeat(np.arange(20), 5)
    x = rng.normal(size=100)
    y = x + np.tile([-2.0, -1.0, 0.0, 1.0, 2.0], 20)  # every group has the same mean: less between-group spread than chance
    X = np.column_stack([np.ones(100), x])
    r = fit_mixed(y, X, g)
    ols = np.linalg.lstsq(X, y, rcond=None)[0]
    assert r["sd_u"] == 0 and r["icc"] == 0 and r["lr"] == 0 and r["p_lr"] == 1.0
    assert r["b"] == pytest.approx(ols.tolist(), rel=1e-12)
    with pytest.raises(ValueError, match="one group"):
        fit_mixed(y, X, np.zeros(100))
    with pytest.raises(ValueError, match="collinear"):
        fit_mixed(y, np.column_stack([X, 2 * x]), g)


@pytest.mark.parametrize("case", range(len(CASES)))
def test_mixed_robust_matches_stata(case):
    """Stata's mixed ..., vce(robust): b's covariance clustered by group, to Stata's convergence; REML refused."""
    c = CASES[case]
    st = c["ml_robust"]
    r = fit_mixed(c["y"], c["X"], c["g"], reml=False, robust=True)
    assert [*r["b"][1:], r["b"][0]] == pytest.approx(st["b"][:3], rel=1e-5, abs=1e-6)
    assert [*r["se"][1:], r["se"][0]] == pytest.approx(st["se"][:3], rel=1e-5)
    with pytest.raises(ValueError, match="maximum likelihood"):
        fit_mixed(c["y"], c["X"], c["g"], robust=True)


SLOPE = [c for c in CASES if "ml_slope" in c]


@pytest.mark.parametrize("case", range(len(SLOPE)))
@pytest.mark.parametrize("m", ["ml", "reml"])
def test_mixed_slope_matches_stata(case, m):
    """Stata's mixed y x1 x2 || g: x1, cov(unstructured): the log likelihood (never lower but for rounding), b, its
    standard errors, the slope's sd, the correlation and each group's slope (predict, reffects) to Stata's
    convergence; the LR test against the random intercept as lrtest's, from the two log likelihoods. Case a has the
    correlation at 1, where Stata's search stops about 1e-5 short."""
    from anora.stats.mixed import fit_mixed_slope
    c = SLOPE[case]
    st = c[f"{m}_slope"]
    tol = 1e-3 if c["name"] == "a" else 1e-5
    r = fit_mixed_slope(c["y"], c["X"], 1, c["g"], reml=m == "reml")
    assert r["ll"] >= st["ll"] - 1e-12 * abs(st["ll"]) and r["ll"] == pytest.approx(st["ll"], abs=1e-6)
    assert [*r["b"][1:], r["b"][0]] == pytest.approx(st["b"][:3], rel=tol, abs=1e-6)
    assert [*r["se"][1:], r["se"][0]] == pytest.approx(np.sqrt(st["var"][:3]), rel=tol)
    assert [r["sd_u1"], r["sd_u0"], r["sd_e"]] == pytest.approx(np.exp([st["b"][3], st["b"][4], st["b"][6]]), rel=tol)
    assert r["corr"] == pytest.approx(np.tanh(st["b"][5]), abs=tol)
    assert r["slopes"] == pytest.approx((st["b"][0] + np.array(st["u1"])).tolist(), rel=tol, abs=1e-6)
    assert r["lr"] == pytest.approx(2 * (st["ll"] - c[m]["ll"]), rel=tol, abs=1e-6)
    assert r["ll_ri"] == pytest.approx(c[m]["ll"], abs=1e-6)


def test_mixed_slope_refusals():
    from anora.stats.mixed import fit_mixed_slope
    c = SLOPE[0]
    with pytest.raises(ValueError, match="other than the constant"):
        fit_mixed_slope(c["y"], c["X"], 0, c["g"])
    with pytest.raises(ValueError, match="three groups"):
        fit_mixed_slope(c["y"], c["X"], 1, ["a", "b"] * (len(c["y"]) // 2) + ["a"] * (len(c["y"]) % 2))
