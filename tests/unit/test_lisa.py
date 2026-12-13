"""anora.spatial.lisa: local Moran's I on rook grids, against its definition."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from anora.spatial.lisa import local_moran


def rook(w: int, h: int) -> list[list[int]]:
    return [[(r + dr) * w + c + dc for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))
             if 0 <= r + dr < h and 0 <= c + dc < w] for r in range(h) for c in range(w)]


def test_the_statistic_is_its_definition():
    rng = np.random.default_rng(3)
    x, nb = rng.normal(size=30), rook(6, 5)
    out = local_moran(x, nb, perms=99)
    z = x - x.mean()
    m2 = (z ** 2).sum() / 30
    for i in range(30):
        assert out["I"][i] == pytest.approx(z[i] * np.mean(z[nb[i]]) / m2, rel=1e-12)
    S0 = 30                                                  # every unit has a neighbour
    glob = 30 / S0 * sum(z[i] * np.mean(z[nb[i]]) for i in range(30)) / (z ** 2).sum()
    assert out["I"].sum() / S0 == pytest.approx(glob, rel=1e-12)
    assert ((out["p"] >= 1 / 100) & (out["p"] <= 0.5 + 1 / 100)).all()


def test_a_trend_has_a_low_and_a_high_corner():
    w = h = 20
    rng = np.random.default_rng(1)
    x = np.array([r + c + rng.normal() for r in range(h) for c in range(w)])
    out = local_moran(x, rook(w, h), perms=999, seed=4)
    low = [r * w + c for r in range(h) for c in range(w) if r + c <= 4]
    high = [r * w + c for r in range(h) for c in range(w) if r + c >= 34]
    assert (out["cluster"][low] == "LL").all() and (out["cluster"][high] == "HH").all()
    assert not np.isin(out["cluster"], ["HL", "LH"]).any()
    noise = local_moran(rng.normal(size=w * h), rook(w, h), perms=999, seed=4)
    assert (noise["cluster"] != "ns").sum() <= 3                # FDR keeps chance clusters rare


def test_seeded_isolates_and_adjustments():
    rng = np.random.default_rng(2)
    x, nb = rng.normal(size=20), rook(5, 4)
    a, b = local_moran(x, nb, seed=9), local_moran(x, nb, seed=9)
    assert np.array_equal(a["p"], b["p"]) and not np.array_equal(a["p"], local_moran(x, nb, seed=10)["p"])
    nb[0] = []
    nb[1].remove(0)
    nb[5].remove(0)
    out = local_moran(x, nb, adjust="bonferroni")
    assert out["cluster"][0] == "isolate" and out["quadrant"][0] is None and np.isnan(out["p"][0])
    assert np.allclose(out["p_adj"][1:], np.minimum(out["p"][1:] * 19, 1))
    raw = local_moran(x, nb, adjust="none")
    assert np.array_equal(raw["p_adj"][1:], raw["p"][1:])
    for bad in ({"adjust": "holm"}, {"perms": 10}):
        with pytest.raises(ValueError):
            local_moran(x, nb, **bad)


def test_gi_star_is_its_definition_and_finds_the_corners():
    from anora.spatial.lisa import getis_ord
    w = h = 20
    rng = np.random.default_rng(5)
    x = np.array([r + c + rng.normal() for r in range(h) for c in range(w)])
    nb = rook(w, h)
    out = getis_ord(x, nb)
    n, xbar = len(x), x.mean()
    S = np.sqrt((x ** 2).sum() / n - xbar ** 2)
    for i in (0, 37, 399):
        Wi = len(nb[i]) + 1
        want = (x[i] + x[nb[i]].sum() - xbar * Wi) / (S * np.sqrt((n * Wi - Wi ** 2) / (n - 1)))
        assert out["z"][i] == pytest.approx(want, rel=1e-12)
    assert out["cluster"][0] == "cold" and out["cluster"][399] == "hot"
    nb[0], nb[1], nb[20] = [], [j for j in nb[1] if j], [j for j in nb[20] if j]
    iso = getis_ord(x, nb, adjust="none")
    assert iso["cluster"][0] == "isolate" and np.isnan(iso["z"][0]) and np.array_equal(iso["p_adj"][1:], iso["p"][1:])


def ring(n: int) -> list[list[int]]:
    return [[(i - 1) % n, (i + 1) % n] for i in range(n)]


def test_ties_are_counted_in_both_tails():
    # A unit at the mean: every simulated I is 0, as is its own; nothing to see, p = 1.
    out = local_moran(np.array([1, 2, 3, 4, 5] * 6, dtype=float), ring(30))
    assert (out["p"][2::5] == 1.0).all() and (out["cluster"][2::5] == "ns").all()
    # Every other unit a neighbour: the draws cannot differ from what is seen.
    full = local_moran(np.arange(6.0), [[j for j in range(6) if j != i] for i in range(6)], perms=99)
    assert (full["p"] == 1.0).all() and (full["cluster"] == "ns").all()
    # 0/1 data: a 1 between two 0s is not a rare draw when most units are 0.
    x = np.zeros(30)
    x[::3] = 1.0
    low = local_moran(x, ring(30))
    assert low["p"][0] > 0.1 and (low["cluster"] == "ns").all()


def test_eb_rate_and_eb_moran_match_esda():
    """esda 2.10 assuncao_rate (its docstring example too), Moran_Rate and Moran_Local_Rate on the Geary lattice
    with Poisson counts over uneven populations (esda_moran_rate.json)."""
    import json
    from pathlib import Path

    from anora.spatial.lisa import eb_rate, local_moran
    e = np.array([30, 25, 25, 15, 33, 21, 30, 20])
    b = np.array([100, 100, 110, 90, 100, 90, 110, 90])
    assert np.allclose(eb_rate(e, b)[:4], [1.03843594, -0.04099089, -0.56250375, -1.73061861], atol=1e-8)
    d = json.loads((Path(__file__).parent / "esda_moran_rate.json").read_text(encoding="utf-8"))
    z = eb_rate(d["e"], d["b"])
    n = len(z)
    assert np.allclose(z, d["z"], rtol=1e-12)
    r = local_moran(z, d["nb"], perms=99)
    assert np.allclose(r["I"] * (n - 1) / n, d["Is"], rtol=1e-12) and np.nansum(r["I"]) / n == pytest.approx(d["I"])


def test_general_g_matches_esda():
    """esda 2.10 G (binary weights) on the Geary lattice's exp(x), with its contiguity and with asymmetric 3-neighbour
    lists (esda_general_g.json); esda's p_norm is one-sided, ours two-sided."""
    import json
    from pathlib import Path

    from anora.spatial.lisa import general_g
    d = json.loads((Path(__file__).parent / "esda_general_g.json").read_text(encoding="utf-8"))
    for nb, want in ((d["nb"], d["sym"]), (d["nb_asym"], d["asym"])):
        g = general_g(d["x"], nb)
        for k in ("G", "EG", "VG", "z"):
            assert g[k] == pytest.approx(want[k], rel=1e-10), k
        assert g["p"] == pytest.approx(2 * want["p_one"], rel=1e-9)
    assert general_g([-1.0, *d["x"][1:]], d["nb"]) is None and general_g(d["x"], [[] for _ in d["x"]]) is None


def test_bivariate_local_moran_matches_esda():
    """esda 2.10 Moran_Local_BV and Moran_BV (9,999 permutations, seed 3) on the Geary lattice (esda_moran_bv.json)."""
    import json
    from pathlib import Path

    from anora.spatial.lisa import local_moran_bv
    d = json.loads((Path(__file__).parent / "esda_moran_bv.json").read_text(encoding="utf-8"))
    n = len(d["x"])
    r = local_moran_bv(d["x"], d["y"], d["nb"], perms=9999, seed=3, adjust="none")
    assert np.allclose(r["I"] * (n - 1) / n, d["Is"], rtol=1e-12) and r["global_I"] == pytest.approx(d["I_global"])
    assert [{1: "HH", 2: "LH", 3: "LL", 4: "HL"}[q] for q in d["q"]] == r["quadrant"].tolist()
    assert np.abs(r["p"] - np.array(d["p_sim"])).max() < 0.03                      # different draws, same test


def test_local_geary_matches_esda():
    """esda 2.10 Geary_Local on a 7 x 6 queen lattice (esda_geary.json); then the labels as GeoDa's."""
    import json
    from pathlib import Path

    from anora.spatial.lisa import local_geary
    d = json.loads((Path(__file__).parent / "esda_geary.json").read_text(encoding="utf-8"))
    r = local_geary(d["x"], d["nb"], perms=199, seed=1, adjust="none")
    assert np.allclose(r["c"], d["c"], rtol=1e-12) and r["C"] == pytest.approx(d["C"], rel=1e-12)
    z = (np.array(d["x"]) - np.mean(d["x"])) / np.std(d["x"])
    for i, cl in enumerate(r["cluster"]):
        if cl in ("HH", "LL", "OP"):
            assert r["c"][i] < np.mean(r["c"]) and r["p"][i] <= 0.05
            assert (cl == "HH") == (z[i] > 0 and r["lag"][i] > 0) and (cl == "LL") == (z[i] < 0 and r["lag"][i] < 0)
        elif cl == "NEG":
            assert r["c"][i] > np.mean(r["c"])
    assert {"HH", "LL"} & set(r["cluster"])                          # the trend makes like neighbours
    assert local_geary(d["x"], d["nb"], perms=199, seed=1, adjust="none")["p"].tolist() == r["p"].tolist()


def test_local_join_count_matches_esda():
    # esda 2.10's Join_Counts_Local (alternative "greater", 99,999 permutations) on a queen 8 x 8 lattice: the same
    # joins, and the exact hypergeometric p its permutation p estimates.
    from anora.spatial.lisa import local_join_count
    ref = json.loads((Path(__file__).parent / "esda_join_count.json").read_text())
    r = local_join_count(ref["y"], ref["nb"], adjust="none")
    assert r["joins"].tolist() == ref["LJC"]
    for p, q in zip(r["p"], ref["p_sim"], strict=True):
        assert (q is None) == bool(np.isnan(p)) and (q is None or abs(p - q) < 0.006)
    assert set(r["cluster"]) <= {"join", "ns", "zero"}
    with pytest.raises(ValueError, match="0 or 1"):
        local_join_count([0, 2, 1], [[1], [0, 2], [1]])


def test_multivariate_local_geary_matches_esda():
    # esda 2.10's Geary_Local_MV (row-standardised rook 8 x 8 lattice, three variables, 99,999 permutations): the
    # same c, and pseudo p within what two runs of 99,999 draws differ by.
    from anora.spatial.lisa import local_geary_mv
    ref = json.loads((Path(__file__).parent / "esda_geary_mv.json").read_text())
    r = local_geary_mv(ref["X"], ref["nb"], perms=99999, adjust="none")
    assert r["c"] == pytest.approx(ref["c"], rel=1e-10)
    assert np.abs(r["p"] - np.array(ref["p_sim"])).max() < 0.01
    with pytest.raises(ValueError, match="same value"):
        local_geary_mv([[1, 2], [1, 3], [1, 4]], [[1], [0, 2], [1]])


def test_neighbor_match_matches_geoda():
    # pygeoda 0.1.3's neighbor_match_test (6 nearest neighbours, two standardised variables, Euclidean): the same
    # matches and GeoDa's probability of exactly that many.
    from anora.spatial.lisa import neighbor_match
    ref = json.loads((Path(__file__).parent / "geoda_neighbor_match.json").read_text())
    r = neighbor_match(ref["X"], ref["nb"], adjust="none")
    assert r["matches"].tolist() == ref["cardinality"]
    want = [np.nan if p is None else p for p in ref["probability"]]
    assert np.allclose(r["prob"], want, rtol=1e-9, equal_nan=True)
    assert (r["p"][r["matches"] > 0] >= r["prob"][r["matches"] > 0]).all()


@pytest.mark.parametrize("levels", [2, 3, 50])
def test_neighbor_match_ties_go_to_the_lower_position(levels):
    """Variables on a few integer levels (many units at one distance, many at distance 0 from the unit itself): the
    tree's k nearest in the variables are the brute-force stable sort's, ties to the lower position."""
    from anora.spatial.lisa import neighbor_match
    rng = np.random.default_rng(levels)
    n = 400
    X = rng.integers(0, levels, size=(n, 2)).astype(float)
    nb = [sorted({int(j) for j in rng.choice(n, size=rng.integers(0, 9), replace=False)} - {i}) for i in range(n)]
    Z = (X - X.mean(axis=0)) / X.std(axis=0, ddof=1)
    want = []
    for i, a in enumerate(nb):                         # the O(n² log n) rule the tree replaced
        d = ((Z - Z[i]) ** 2).sum(axis=1)
        d[i] = np.inf
        want.append(len(set(np.argsort(d, kind="stable")[: len(a)].tolist()) & set(a)) if a else 0)
    assert neighbor_match(X, nb, adjust="none")["matches"].tolist() == want


def test_losh_matches_esda():
    # esda 2.10's LOSH (chi-square inference) on a rook 9 x 9 lattice with each unit its own neighbour (binary), a
    # variable three times as spread in the first three columns.
    from anora.spatial.lisa import losh
    ref = json.loads((Path(__file__).parent / "esda_losh.json").read_text())
    r = losh(ref["x"], ref["nb"], adjust="none")
    assert r["H"] == pytest.approx(ref["Hi"], rel=1e-10) and r["var"] == pytest.approx(ref["VarHi"], rel=1e-10)
    assert r["p"] == pytest.approx(ref["pval"], rel=1e-8, abs=1e-14)


def test_losh_refuses_when_no_unit_differs_from_its_neighbours():
    from anora.spatial.lisa import losh
    with pytest.raises(ValueError, match="neighbours' mean"):
        losh([1.0, 2.0, 3.0, 4.0], [[], [], [], []])


def test_lee_l_matches_spdep():
    """spdep's lee on spreg_gm_lag.json's first X column and y (one unit with no neighbour); x with itself gives
    the spatial smoothing scalar, n / S2 * sum (W z)^2 / sum z^2."""
    from anora.spatial.lisa import lee_l
    from anora.spatial.lmtests import _lag, _row_std
    here = Path(__file__).parent
    R = json.loads((here / "spreg_gm_lag.json").read_text())
    ref = json.loads((here / "spdep_lee.json").read_text())
    x = np.array(R["X"])[:, 0]
    assert lee_l(x, R["y"], R["nb"]) == pytest.approx(ref["L"], rel=1e-12)
    z = x - x.mean()
    wz = _lag(_row_std(R["nb"], len(x)), z)
    assert lee_l(x, x, R["nb"]) == pytest.approx(len(x) / sum(1 for a in R["nb"] if a) * (wz @ wz) / (z @ z))
    assert lee_l(x, np.ones(len(x)), R["nb"]) is None and lee_l(x, x, [[] for _ in x]) is None


def test_gi_and_gi_star_match_spdep_localG():
    """Gi (the unit left out) and Gi* against R spdep's localG with binary weights, without and with include.self
    (spdep_local_g.json: a 12 x 12 rook grid with one isolate, where spdep gives Gi* of the unit alone, Anora none)."""
    import json
    from pathlib import Path

    from anora.spatial.lisa import getis_ord
    d = json.loads((Path(__file__).parent / "spdep_local_g.json").read_text())
    x, nb = np.array(d["x"]), [a if isinstance(a, list) else [a] for a in d["nb"]]
    for star, want in ((False, d["gi"]), (True, d["gi_star"])):
        z = getis_ord(x, nb, star=star)["z"]
        want = np.array([np.nan if v is None else v for v in want])
        have = [i for i, a in enumerate(nb) if a]
        assert np.allclose(z[have], want[have], rtol=0, atol=1e-12) and np.isnan(z[5])


def test_gi_survives_a_large_offset():
    """Gi and Gi* are the same when every value shifts by 1e8 (review of e7e1122: the sd once rounded to 0)."""
    from anora.spatial.lisa import getis_ord
    nb, x = [[1], [0, 2], [1, 3], [2, 4], [3]], np.array([0.1, 0.2, 0.3, 0.1, 0.5])
    for star in (False, True):
        assert np.allclose(getis_ord(x + 1e8, nb, star=star)["z"], getis_ord(x, nb, star=star)["z"], atol=1e-6)
