"""The wild cluster bootstrap (anora.stats.wildboot) against the wildboottest package (0.3, WCR11, Rademacher,
full enumeration) on two made-up clustered samples; wildboottest_ref.json holds its inputs and results."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.wildboot import wild_cluster_ci, wild_cluster_p

REF = json.loads((Path(__file__).parent / "wildboottest_ref.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("r", REF, ids=lambda r: f"G={r['G']}")
def test_matches_wildboottest(r):
    o = wild_cluster_p(r["X"], r["y"], r["cl"], 1, B=r["B"])
    assert o["enumerated"] and o["B"] == 2 ** r["G"] and o["t"] == pytest.approx(r["t"], rel=1e-10)
    # the two draws that reproduce |t| count here; wildboottest's strict > counts them as rounding falls
    assert r["p"] in (pytest.approx(o["p"]), pytest.approx(o["p"] - 2 / o["B"]))


def test_random_draws_are_seeded_and_calibrated():
    rng = np.random.default_rng(0)
    G, m = 30, 10
    g = np.repeat(np.arange(G), m)
    hits = 0
    for _ in range(40):                                               # under the null: p is not piled up near 0
        X = np.column_stack([np.ones(G * m), rng.normal(size=G)[g] + rng.normal(size=G * m)])
        y = rng.normal(size=G)[g] + rng.normal(size=G * m)
        o = wild_cluster_p(X, y, g, 1, B=199, seed=5)
        hits += o["p"] <= 0.05
        assert not o["enumerated"] and o["B"] == 199
    assert hits <= 6
    assert wild_cluster_p(X, y, g, 1, B=199, seed=5) == o
    with pytest.raises(ValueError, match="one cluster"):
        wild_cluster_p(X, y, np.zeros(G * m), 1)


@pytest.mark.parametrize(("G", "B"), [(8, 9999), (30, 999)])
def test_interval_inverts_the_test(G, B):
    """The interval's bounds are where the bootstrap p of b_j = b0 (refitted under that null) crosses 0.05: above
    it just inside, at or below just outside. No external reference: boottest needs Stata, and wildboottest tests
    b_j = 0 only."""
    rng = np.random.default_rng(5)
    n = 200
    g = rng.integers(0, G, n)
    X = np.column_stack([np.ones(n), rng.normal(size=n) + rng.normal(size=G)[g], rng.normal(size=n)])
    y = X @ [1, 0.3, 0.2] + rng.normal(size=n) + rng.normal(size=G)[g]
    ci = wild_cluster_ci(X, y, g, 1, B)
    b = np.linalg.lstsq(X, y, rcond=None)[0][1]
    assert ci["lo"] < b < ci["hi"]
    for bound, inward in ((ci["lo"], 1), (ci["hi"], -1)):
        assert wild_cluster_p(X, y, g, 1, B, b0=bound + inward * 1e-6)["p"] > 0.05
        assert wild_cluster_p(X, y, g, 1, B, b0=bound - inward * 1e-6)["p"] <= 0.05
    assert wild_cluster_p(X, y, g, 1, B, b0=0.0) == wild_cluster_p(X, y, g, 1, B)
    p = wild_cluster_p(X, y, g, 1, B)                  # the interval's pass gives the test's p and t (wildboot_of)
    assert ci["p"] == p["p"] and ci["t"] == pytest.approx(p["t"], rel=1e-12)
    assert (ci["B"], ci["G"], ci["enumerated"]) == (p["B"], p["G"], p["enumerated"])
