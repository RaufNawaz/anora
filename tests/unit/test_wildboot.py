"""The wild cluster bootstrap (anora.stats.wildboot) against the wildboottest package (0.3, WCR11, Rademacher,
full enumeration) on two made-up clustered samples; wildboottest_ref.json holds its inputs and results."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.wildboot import wild_cluster_p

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
