"""Chow's tests across spatial regimes (anora.stats.regimes) against spreg 1.9.2's OLS_Regimes
(constant_regi="many", cols2regi="all"), classical and White, on simulated data in spreg_regimes.json."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.regimes import chow

REF = json.loads((Path(__file__).parent / "spreg_regimes.json").read_text())


@pytest.mark.parametrize("vc", ["classical", "white"])
def test_matches_spreg(vc):
    y = np.array(REF["y"])
    X = np.column_stack([np.ones(len(y)), REF["x"]])
    r = chow(y, X, REF["regimes"], vc)
    want = REF[vc]
    assert r["joint"]["stat"] == pytest.approx(want["joint"][0], rel=1e-9)
    assert r["joint"]["p"] == pytest.approx(want["joint"][1], rel=1e-6, abs=1e-15)
    assert [c["stat"] for c in r["cols"]] == pytest.approx([row[0] for row in want["regi"]], rel=1e-9)
    assert [c["p"] for c in r["cols"]] == pytest.approx([row[1] for row in want["regi"]], rel=1e-6, abs=1e-15)
    assert np.ravel(r["b"]) == pytest.approx(np.ravel(want["betas"]), rel=1e-9)


def test_refusals():
    X = np.column_stack([np.ones(6), np.arange(6.0)])
    with pytest.raises(ValueError, match="one regime"):
        chow(np.arange(6.0), X, ["a"] * 6)
    with pytest.raises(ValueError, match="too few"):
        chow(np.arange(6.0), X, ["a"] * 4 + ["b"] * 2)
    Xc = np.column_stack([np.ones(8), np.arange(8.0), [1, 1, 1, 1, 0, 1, 0, 1]])        # constant in regime a
    rng = np.random.default_rng(1)
    with pytest.raises(ValueError, match="does not vary"):
        chow(rng.normal(size=8), Xc, ["a"] * 4 + ["b"] * 4)
    y = np.r_[1 + 2 * np.arange(4.0), rng.normal(size=4)]                                 # exact in regime a
    with pytest.raises(ValueError, match="exact"):
        chow(y, np.column_stack([np.ones(8), np.arange(8.0)]), ["a"] * 4 + ["b"] * 4, "white")
    year = np.arange(1990, 2020.0)                     # exact, X mildly ill-conditioned: inv(Z'Z) leaves ~1e-22 y'y
    with pytest.raises(ValueError, match="exact"):
        chow(0.5 * year - 1000, np.column_stack([np.ones(30), year]), np.repeat(["a", "b", "c"], 10))
    with pytest.raises(ValueError, match="covariance"):
        chow(np.arange(6.0), X, ["a"] * 3 + ["b"] * 3, "hc3")
