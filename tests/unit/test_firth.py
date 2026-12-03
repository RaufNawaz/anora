"""Firth's penalized logit (anora.stats.logit.fit_firth) against R's logistf 1.26.1 (r_logistf.json)."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.logit import fit_firth, separated

CASES = json.loads((Path(__file__).parent / "r_logistf.json").read_text())["cases"]


@pytest.mark.parametrize("case", range(len(CASES)), ids=[c["name"] for c in CASES])
def test_firth_matches_logistf(case):
    """The penalized log likelihoods to 1e-11; b to logistf's convergence (the maximum is flat: R's b sits 1e-12 below
    it in penalized ll, up to 3e-6 away); SEs (logistf's augmented-data information); the PLR p's; the profile
    intervals of every column but case c's last two group dummies, where logistf's profile stops short of the cut
    (at its lower end for the group-2 dummy the penalized LR is 3.818, not 3.841: ours solves it)."""
    c = CASES[case]
    r = c["r"]
    X = np.array(c["X"])
    k = X.shape[1]
    f = fit_firth(X, c["y"], range(k))
    assert f["ll"] == pytest.approx(r["loglik"][0], abs=1e-10) and f["ll0"] == pytest.approx(r["loglik"][1], abs=1e-10)
    assert f["b"] == pytest.approx(r["b"], abs=5e-6)
    assert np.sqrt(np.diag(f["V"])) == pytest.approx(r["se"], rel=1e-5)
    assert [t["p"] for t in f["tests"]] == pytest.approx(r["p"], rel=1e-7, abs=1e-15)   # R prints a p below 1e-16 as 0
    ok = range(k - 2) if c["name"] == "c" else range(k)
    assert [f["tests"][j]["lo"] for j in ok] == pytest.approx([r["lo"][j] for j in ok], abs=1e-9)
    assert [f["tests"][j]["hi"] for j in ok] == pytest.approx([r["hi"][j] for j in ok], abs=1e-9)
    assert separated(X, np.array(c["y"])) == (c["name"] in ("c", "d", "e"))   # a: all 1 above x1 0.8, both below: not
    # separated. e (n 25, y = x1 > 0.7): the profile has more than one stationary point past b1 21.9, where a fit from
    # the top alone ends 0.2 short of logistf's upper end and b0's lower end 0.5 short


def test_firth_complete_separation_at_large_n():
    """y = (x > 0) at n 2000: the penalized maximum sits at b1 in the thousands, past 200 Newton steps capped at 5."""
    x = np.random.default_rng(1).standard_normal(2000)
    f = fit_firth(np.column_stack([np.ones(2000), x]), (x > 0).astype(float), [1])
    assert f["b"][1] > 500 and f["tests"][0]["lo"] > 50 and f["iter"] > 200


def test_firth_refusals():
    X = np.array(CASES[1]["X"])
    y = np.array(CASES[1]["y"])
    with pytest.raises(ValueError, match="0 or 1"):
        fit_firth(X, y / 2)
    with pytest.raises(ValueError, match="never varies"):
        fit_firth(X, np.ones(len(y)))
    with pytest.raises(ValueError, match="collinear"):
        fit_firth(np.column_stack([X, X[:, 1]]), y)
