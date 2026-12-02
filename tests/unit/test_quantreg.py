"""Quantile regression (anora.stats.quantreg) against R's quantreg 6.1: rq() coefficients and summary.rq(se = "ker")
standard errors, t and p, at three quantiles, on simulated heteroskedastic data in quantreg_rq.json."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.quantreg import rq

REF = json.loads((Path(__file__).parent / "quantreg_rq.json").read_text())


@pytest.mark.parametrize("q", [0.25, 0.5, 0.9])
def test_matches_r_quantreg(q):
    y = np.array(REF["y"])
    X = np.column_stack([np.ones(len(y)), REF["x1"], REF["x2"]])
    r = rq(y, X, q)
    want = REF[f"q{q}"]
    assert r["b"] == pytest.approx(want["b"], rel=1e-7, abs=1e-9)
    assert r["se"] == pytest.approx(want["se"], rel=1e-7)
    assert r["p"] == pytest.approx(want["p"], rel=1e-6)


def test_refusals():
    X = np.column_stack([np.ones(3), np.arange(3.0)])
    with pytest.raises(ValueError, match="between 0 and 1"):
        rq(np.arange(3.0), X, 1.0)
    rng = np.random.default_rng(0)
    with pytest.raises(ValueError, match="tied at zero"):         # a zero-heavy outcome at the median
        rq(rng.poisson(0.1, 200).astype(float), np.column_stack([np.ones(200), rng.normal(size=200)]), 0.5)
    with pytest.raises(ValueError, match="units for"):
        rq(np.arange(2.0), X[:2], 0.5)
