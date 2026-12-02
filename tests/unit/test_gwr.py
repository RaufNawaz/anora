"""Geographically weighted regression (anora.stats.gwr) against PySAL's mgwr 2.2.1 (Sel_BW golden-section search on
AICc, adaptive bisquare kernel, spherical coordinates) on simulated data with a slope that drifts east, in
mgwr_gwr.json."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.gwr import gwr

REF = json.loads((Path(__file__).parent / "mgwr_gwr.json").read_text())


def test_matches_mgwr():
    X = np.column_stack([np.ones(len(REF["y"])), REF["x1"], REF["x2"]])
    r = gwr(REF["y"], X, REF["lon"], REF["lat"])
    assert r["bw"] == REF["bw"]
    assert r["aicc"] == pytest.approx(REF["aicc"], rel=1e-9) and r["tr_s"] == pytest.approx(REF["tr_s"], rel=1e-9)
    assert r["r2"] == pytest.approx(REF["r2"], rel=1e-9)
    assert np.allclose(r["beta"], REF["beta"], rtol=1e-8, atol=1e-10)
    assert np.allclose(r["se"], REF["se"], rtol=1e-8, atol=1e-10)


def test_refusals():
    rng = np.random.default_rng(0)
    with pytest.raises(ValueError, match="at least"):
        gwr(rng.normal(size=30), np.ones((30, 1)), rng.uniform(size=30), rng.uniform(size=30))
    lon = rng.uniform(size=60)
    lon[3] = np.nan
    with pytest.raises(ValueError, match="no centroid"):
        gwr(rng.normal(size=60), np.ones((60, 1)), lon, rng.uniform(size=60))
