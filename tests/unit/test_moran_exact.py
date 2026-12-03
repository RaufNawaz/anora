"""The exact Moran test of OLS residuals against spdep 1.4.3's lm.morantest.exact (two-sided; spdep_moran_exact.json):
49 units on a 7 x 7 grid, y on a constant and two variables, under rook contiguity, 4 nearest neighbours (W not
symmetric) and rook contiguity with one unit cut off (an isolate, zero.policy = TRUE)."""

import json
from pathlib import Path

import numpy as np
import pytest

from anora.spatial.moran_exact import moran_exact

REF = json.loads((Path(__file__).parent / "spdep_moran_exact.json").read_text())


@pytest.mark.parametrize("w", ["rook", "knn", "iso"])
def test_moran_exact_matches_spdep(w):
    y = np.array(REF["y"])
    X = np.column_stack([np.ones(len(y)), REF["x1"], REF["x2"]])
    r = moran_exact(y - X @ np.linalg.lstsq(X, y, rcond=None)[0], X, REF["nb"][w])
    ref = REF["r_" + w]
    assert r["I"] == pytest.approx(ref["I"], rel=1e-12)
    assert r["sd"] == pytest.approx(ref["sd"], rel=1e-8) and r["p"] == pytest.approx(ref["p"], rel=1e-8)


def test_moran_exact_refuses_no_neighbours():
    with pytest.raises(ValueError, match="neighbour"):
        moran_exact(np.arange(5.0), np.ones((5, 1)), [[] for _ in range(5)])
