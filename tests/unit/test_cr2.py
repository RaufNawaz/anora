"""CR2 and its Bell-McCaffrey degrees of freedom against R's clubSandwich 0.7.0 (clubsandwich_cr2.json: vcovCR(lm,
type = "CR2") and coef_test(test = "Satterthwaite") on its own data: 60 units in 7 unequal clusters, with and
without fixed effects nested in the clusters, where (I - H_gg) is singular and the pseudo-inverse is taken; with
three of them single units (singles); and in 2 clusters (two))."""

import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.cr2 import cr2

REF = json.loads((Path(__file__).parent / "clubsandwich_cr2.json").read_text())
D = {k: np.array([row[k] for row in REF["data"]]) for k in REF["data"][0]}


@pytest.mark.parametrize(("case", "G"), [("plain", 7), ("fe", 7), ("singles", 9), ("two", 2)])
def test_cr2_matches_clubsandwich(case, G):
    X = [np.ones(len(D["y"])), D["x1"], D["x2"]]
    if case == "fe":
        X += [(D["fe"] == g).astype(float) for g in (1, 2)]      # factor(fe) in R: group 0 the base
    r = cr2(np.column_stack(X), D["y"], D[case if case in ("singles", "two") else "cl"])
    ref = REF[case]
    assert r["G"] == G
    assert r["V"] == pytest.approx(np.array(ref["V"]), rel=1e-10, abs=1e-14)
    assert r["df"] == pytest.approx(ref["df"], rel=1e-10)
    some = cr2(np.column_stack(X), D["y"], D[case if case in ("singles", "two") else "cl"], cols=[1, 2])
    assert some["df"][1:3] == pytest.approx(ref["df"][1:3], rel=1e-10) and some["df"][0] is None
    assert np.array_equal(some["V"], r["V"]) and all(v is None for v in some["df"][3:])


def test_cr2_refuses_one_cluster():
    with pytest.raises(ValueError, match="2 clusters"):
        cr2(np.ones((5, 1)), np.arange(5.0), [0] * 5)
