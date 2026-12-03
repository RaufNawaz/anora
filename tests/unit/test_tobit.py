"""The Tobit model (anora.stats.tobit) against R's survival::survreg (survreg_tobit.json, survival 3.8.6:
survreg(Surv(l, r, type = "interval2") ~ x1 + x2, dist = "gaussian"), robust = TRUE and cluster = cl for the
sandwiches, Surv(pmax(y, 0), y > 0, type = "left") for the left limit alone): coefficients, log sigma, the log
likelihood and the covariance of (b, log sigma). survreg's sandwiches have no n / (n - 1) or G / (G - 1)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import norm

from anora.stats.tobit import _parts, fit_tobit

REF = json.loads((Path(__file__).parent / "survreg_tobit.json").read_text())


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(3)
    n = 300
    X = np.column_stack([np.ones(n), rng.normal(size=n), rng.uniform(size=n)])
    y = np.clip(X @ [0.2, 1.0, -0.8] + rng.normal(size=n), 0, 1.5)
    return X, y, rng.integers(0, 20, n)


def full_v(r):
    """survreg's (b, log sigma) covariance from ours: b's block, and log sigma's variance from sigma's."""
    return np.array(r["V"]), (r["se_sigma"] / r["sigma"]) ** 2


@pytest.mark.parametrize("key, lower, upper, how", [("two", 0, 1.5, "model"), ("two_rob", 0, 1.5, "robust"),
                                                    ("two_cl", 0, 1.5, "cluster"), ("left", 0, None, "model"),
                                                    ("left_rob", 0, None, "robust")])
def test_matches_survreg(data, key, lower, upper, how):
    X, y, cl = data
    n = len(y)
    ref = REF[key]
    r = fit_tobit(X, y, lower, upper, cl=cl if how == "cluster" else None, robust=how == "robust")
    assert r["b"] == pytest.approx(ref["coef"], rel=1e-8) and np.log(r["sigma"]) == pytest.approx(ref["logscale"], rel=1e-8)
    assert r["ll"] == pytest.approx(ref["ll"], rel=1e-12)
    k = ref["k"]
    Vr = np.array(ref["var"]).reshape(k, k)
    scale = {"model": 1.0, "robust": n / (n - 1), "cluster": 20 / 19}[how]
    Vb, vt = full_v(r)
    assert Vb == pytest.approx(Vr[:3, :3] * scale, rel=1e-6) and vt == pytest.approx(Vr[3, 3] * scale, rel=1e-6)


def test_average_slope(data):
    """The average slope of E[y | x] equals the slope of the censored mean by differencing x1, and its standard
    error the delta method by differencing (b, log sigma)."""
    X, y, _ = data
    r = fit_tobit(X, y, 0, 1.5, robust=False)
    assert r["n_lower"] == int((y <= 0).sum()) and r["n_upper"] == int((y >= 1.5).sum())

    def mean_y(Xm, b, s):
        xb = Xm @ b
        lw, u = (0 - xb) / s, (1.5 - xb) / s
        return (1.5 * norm.sf(u) + (norm.cdf(u) - norm.cdf(lw)) * xb + s * (norm.pdf(lw) - norm.pdf(u))).mean()

    b, s, h = np.array(r["b"]), r["sigma"], 1e-6
    for j in (1, 2):
        Xp, Xm = X.copy(), X.copy()
        Xp[:, j] += h
        Xm[:, j] -= h
        assert r["ame"][j] == pytest.approx((mean_y(Xp, b, s) - mean_y(Xm, b, s)) / (2 * h), rel=1e-6)
    th = np.r_[b, np.log(s)]

    def ame1(t):
        xb = X @ t[:3]
        sg = np.exp(t[3])
        return t[1] * (norm.cdf((1.5 - xb) / sg) - norm.cdf(-xb / sg)).mean()

    g = np.array([(ame1(th + h * e) - ame1(th - h * e)) / (2 * h) for e in np.eye(4)])
    V = np.linalg.inv(-_parts(th, X, y, y <= 0, y >= 1.5, hessian=True)[2])   # with the b-sigma cross terms
    assert r["ame_se"][1] == pytest.approx(float(np.sqrt(g @ V @ g)), rel=1e-5)


def test_refusals():
    X = np.column_stack([np.ones(5), np.arange(5.0)])
    with pytest.raises(ValueError, match="nothing is censored"):
        fit_tobit(X, np.arange(5.0) + 1, 0)
    with pytest.raises(ValueError, match="every unit"):
        fit_tobit(X, np.zeros(5), 0)
