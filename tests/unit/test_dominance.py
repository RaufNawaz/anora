"""Shapley (LMG) shares of R² against R's relaimpo 2.2 (relaimpo_lmg.json: calc.relimp(type="lmg", always="g") on
simulated data), and against the definition by orderings."""
from __future__ import annotations

import itertools
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.dominance import MAX_NAMED, _r2, lmg


def test_matches_relaimpo_with_a_column_always_in():
    d = json.loads((Path(__file__).parent / "relaimpo_lmg.json").read_text(encoding="utf-8"))
    y = np.array(d["y"])
    r = lmg(y, np.array(d["named"]).T, np.column_stack([np.ones(len(y)), d["always"]]))
    assert r["shares"] == pytest.approx(d["lmg"], rel=1e-10) and r["r2_full"] == pytest.approx(d["R2"], rel=1e-12)
    assert sum(r["shares"]) == pytest.approx(r["r2_full"] - r["r2_base"]) and sum(r["standardized"]) == pytest.approx(1)


def test_is_the_average_over_orderings():
    rng = np.random.default_rng(2)
    n, p = 50, 4
    N = rng.normal(size=(n, p))
    y = N @ [1, 0.5, 0, -0.3] + rng.normal(size=n)
    B = np.ones((n, 1))
    want = np.zeros(p)
    for order in itertools.permutations(range(p)):
        for k, j in enumerate(order):
            before = list(order[:k])
            want[j] += _r2(y, np.column_stack([B, N[:, [*before, j]]])) - _r2(y, np.column_stack([B, N[:, before]]))
    assert lmg(y, N, B)["shares"] == pytest.approx(want / 24, rel=1e-10)
    with pytest.raises(ValueError, match="at most"):
        lmg(y, rng.normal(size=(n, MAX_NAMED + 1)), B)
