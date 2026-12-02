"""Sensitivity to an omitted variable (anora.stats.sensitivity) against sensemakr (PySensemakr 0.1, Cinelli and
Hazlett 2020) on its Darfur example: directlyharmed's coefficient on peacefactor, benchmarked on female.
darfur_sensemakr.json holds sensemakr's numbers (its sensitivity_statistics and bias_functions)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from anora.stats.sensitivity import bound, robustness

D = json.loads((Path(__file__).parent / "darfur_sensemakr.json").read_text(encoding="utf-8"))


def test_robustness_value_matches_sensemakr():
    r = robustness(D["t"], D["df"])
    assert r["r2yd_x"] == pytest.approx(D["r2yd"], rel=1e-10)
    assert r["rv_q"] == pytest.approx(D["rv_q"], rel=1e-10) and r["rv_qa"] == pytest.approx(D["rv_qa"], rel=1e-10)
    assert robustness(0.5, 100)["rv_qa"] == 0.0                     # not significant to begin with


@pytest.mark.parametrize("row", D["bounds"], ids=lambda r: f"{r['k']}x female")
def test_benchmark_bounds_match_sensemakr(row):
    r = bound(D["b"], D["se"], D["df"], D["r2dxj"], D["r2yxj"], k=row["k"])
    for ours, theirs in (("r2dz_x", "r2dz"), ("r2yz_dx", "r2yz"), ("b", "b"), ("se", "se"), ("t", "t")):
        assert r[ours] == pytest.approx(row[theirs], rel=1e-10), ours


def test_a_benchmark_too_strong_to_bound():
    assert bound(1.0, 0.1, 50, 0.6, 0.1, k=2)["b"] is None
    full = bound(1.0, 0.1, 50, 0.01, 0.6, k=1)                       # the outcome bound caps at 1
    assert full["r2yz_dx"] == 1.0 and full["t"] is None and full["lo"] is None and full["b"] is not None
