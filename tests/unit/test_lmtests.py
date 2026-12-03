"""anora.spatial.lmtests against dense matrix algebra, and against PySAL spreg on the Columbus data."""
from __future__ import annotations

import numpy as np
import pytest

from anora.spatial.lmtests import lm_tests


def dense(y, X, nb):
    n = len(y)
    W = np.zeros((n, n))
    for i, a in enumerate(nb):
        W[i, a] = 1 / len(a) if a else 0
    b = np.linalg.solve(X.T @ X, X.T @ y)
    e = y - X @ b
    s2 = e @ e / n
    M = np.eye(n) - X @ np.linalg.solve(X.T @ X, X.T)
    T = np.trace(W.T @ W + W @ W)
    D = (W @ X @ b) @ M @ (W @ X @ b) / s2 + T
    le, ll = e @ W @ e / s2, e @ W @ y / s2
    return {"lm_error": le ** 2 / T, "lm_lag": ll ** 2 / D, "rlm_error": (le - T / D * ll) ** 2 / (T - T ** 2 / D),
            "rlm_lag": (ll - le) ** 2 / (D - T), "sarma": (ll - le) ** 2 / (D - T) + le ** 2 / T}


def test_against_dense_algebra_with_an_isolate():
    rng = np.random.default_rng(4)
    w = h = 7
    nb = [[(r + dr) * w + c + dc for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1), (1, 1))
           if 0 <= r + dr < h and 0 <= c + dc < w] for r in range(h) for c in range(w)]       # not symmetric
    nb[0] = []
    n = w * h
    X = np.column_stack([np.ones(n), rng.normal(size=n), rng.normal(size=n)])
    y = X @ [1.0, 2.0, -1.0] + rng.normal(size=n)
    got, want = lm_tests(y, X, nb), dense(y, X, nb)
    for k, v in want.items():
        assert got[k]["stat"] == pytest.approx(v, rel=1e-10), k
    assert got["sarma"]["df"] == 2 and 0 <= got["lm_lag"]["p"] <= 1


def test_columbus_as_spreg_reports_it():
    import json
    from pathlib import Path
    d = json.loads((Path(__file__).parent / "columbus_lm.json").read_text(encoding="utf-8"))
    X = np.column_stack([np.ones(49), d["inc"], d["hoval"]])
    got = lm_tests(d["crime"], X, d["nb"])
    for k, v in d["spreg_1_9_2"].items():          # spreg.OLS(..., spat_diag=True), w.transform = "r"
        assert got[k]["stat"] == pytest.approx(v, rel=1e-10), k


def test_undefined_cases_are_refused_not_divided_by_zero():
    X = np.column_stack([np.ones(6), np.arange(6.0)])
    with pytest.raises(ValueError, match="no unit"):
        lm_tests(np.arange(6.0) ** 2, X, [[]] * 6)
    with pytest.raises(ValueError, match="exact"):
        lm_tests(1 + 2 * np.arange(6.0), X, [[(i + 1) % 6] for i in range(6)])


@pytest.mark.parametrize("w", ["rook", "knn"])
def test_koley_bera_wx_tests_match_spreg(w):
    """Koley and Bera's LM tests for WX against spreg 1.9.2's LMtests (spreg_lm_durbin.json: 64 units on an 8 x 8 grid,
    y with a spatial lag and a WX term; rook contiguity and 4 nearest neighbours, which is not symmetric)."""
    import json
    from pathlib import Path

    from anora.spatial.lmtests import lm_durbin
    ref = json.loads((Path(__file__).parent / "spreg_lm_durbin.json").read_text())
    y = np.array(ref["y"])
    Z = np.column_stack([ref["x1"], ref["x2"]])
    X = np.column_stack([np.ones(len(y)), Z])
    lm = lm_tests(y, X, ref["nb"][w])
    d = lm_durbin(y, X, Z, ref["nb"][w], lm)
    r = ref[w]
    assert lm["lm_error"]["stat"] == pytest.approx(r["lme"], rel=1e-10) and lm["lm_lag"]["stat"] == pytest.approx(r["lml"], rel=1e-10)
    for ours, theirs in (("lm_wx", "lmwx"), ("lm_sdm", "lmspdurbin"), ("rlm_wx", "rlmwx"), ("rlm_lag_sdm", "rlmdurlag"),
                         ("lm_slx_error", "lmslxerr")):
        assert d[ours]["stat"] == pytest.approx(r[theirs], rel=1e-10), ours
    assert [d[k]["df"] for k in ("lm_wx", "lm_sdm", "rlm_wx", "rlm_lag_sdm", "lm_slx_error")] == [2, 3, 2, 1, 3]
