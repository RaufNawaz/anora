"""linalg against the viewer's recorded lsq and invSmall (relative 1e-9), plus small identities."""
import goldens
import numpy as np

from anora.stats import linalg

P = goldens.load("primitives.json")


def _cols(X):
    return [np.asarray(c, dtype=np.float64) for c in X]


def test_lsq_primitive():
    p = P["lsq"]
    got = linalg.lsq(_cols(p["X"]), np.asarray(p["y"], float), len(p["y"]))
    assert set(got) == set(p["output"])
    goldens.assert_close(got, p["output"])


def test_inv_small_primitive():
    p = P["invSmall"]
    goldens.assert_close(linalg.inv_small(p["input"]), p["output"])


def test_inv_small_singular_is_none():
    assert linalg.inv_small([[1.0, 2.0], [2.0, 4.0]]) is None


def test_lsq_refuses_rank_deficient_and_names_the_column():
    X = [np.ones(6), np.arange(6.0), np.arange(6.0) * 3 + 1]
    assert linalg.lsq(X, np.arange(6.0), 6) == {"error": "collinear", "col": 2}


def test_qr_and_upper_inv_reproduce_the_design():
    p = P["lsq"]
    cols, n = _cols(p["X"]), len(p["y"])
    F = linalg.qr_factor(cols, n)
    R = F["R"]
    k = F["k"]
    # R'R equals the Gram matrix of the scaled columns.
    S = [c / s for c, s in zip(cols, F["sc"])]
    RtR = linalg.mm([list(r) for r in zip(*R)], R)
    for a in range(k):
        for b in range(k):
            assert abs(RtR[a][b] - float(S[a] @ S[b])) < 1e-12
    Ri = linalg.upper_inv(R)
    eye = linalg.mm(R, Ri)
    for a in range(k):
        for b in range(k):
            assert abs(eye[a][b] - (1.0 if a == b else 0.0)) < 1e-12


def test_norm1_and_mm():
    M = [[1.0, -2.0], [-3.0, 4.0]]
    assert linalg.norm1(M) == 6.0
    assert linalg.mm(M, [[1.0, 0.0], [0.0, 1.0]]) == M


def test_sandwich_and_cluster_sandwich_with_singleton_clusters_agree():
    p = P["fitOLS"]
    cols, n = _cols(p["X"]), len(p["y"])
    B = p["output"]["XtXi"]
    e = np.asarray(p["output"]["resid"])
    V = linalg.sandwich(B, cols, e * e, n)
    C = linalg.cluster_sandwich(B, cols, e, list(range(n)), n)
    assert C["G"] == n
    goldens.assert_close(C["V"], V, rel=1e-12)


def test_cluster_sandwich_counts_clusters_present():
    p = P["fitOLS"]
    cols, n = _cols(p["X"]), len(p["y"])
    C = linalg.cluster_sandwich(p["output"]["XtXi"], cols, np.ones(n), [5, 5, 2, 2, 9, 9], n)
    assert C["G"] == 3
