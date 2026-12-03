"""The conditional (fixed-effects) logit (anora.stats.clogit.fit_clogit) against Stata 19's clogit (stata_clogit.json)."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.clogit import fit_clogit
from anora.stats.logit import fit_logit

REF = json.loads((Path(__file__).parent / "stata_clogit.json").read_text())
D = {k: np.array(v) for k, v in REF["data"].items()}
X = np.column_stack([D["x1"], D["x2"]])


@pytest.mark.parametrize(("case", "cl", "robust"), [("oim", None, False), ("robust", None, True), ("cluster", "c", True)])
def test_clogit_matches_stata(case, cl, robust):
    """60 groups of 2 to 11 (8 all 0 or all 1, left out): ll, b and SEs to 1e-11; robust is the sandwich over
    groups, as Stata's clogit, vce(robust); clustered over clusters that nest the groups."""
    r = fit_clogit(X, D["y"], D["g"], None if cl is None else D[cl], robust)
    c = REF["cases"][case]
    assert r["ll"] == pytest.approx(REF["ll"], abs=1e-10) and r["n"] == REF["n"] and r["groups"] == 52
    assert np.allclose(r["b"], c["b"], atol=1e-11)
    assert np.allclose(np.sqrt(np.diag(r["V"])), c["se"], rtol=1e-10)


def test_pairs_halve_the_dummy_logit():
    """Groups of 2 with one 1 each: the logit with a dummy per group gives exactly twice the conditional logit's
    coefficient (Abrevaya 1997), the incidental-parameter bias the conditional logit avoids."""
    rng = np.random.default_rng(5)
    G = 200
    g = np.repeat(np.arange(G), 2)
    x = rng.normal(size=2 * G)
    y = np.zeros(2 * G)
    y[2 * np.arange(G) + (rng.random(G) < 1 / (1 + np.exp(-(x[1::2] - x[::2]))))] = 1.0
    c = fit_clogit(x[:, None], y, g)
    d = fit_logit(np.column_stack([x, (g[:, None] == np.arange(G)).astype(float)]), y, None, False)
    assert d["b"][0] == pytest.approx(2 * c["b"][0], rel=1e-6)


def test_clogit_refusals():
    with pytest.raises(ValueError, match="0 or 1"):
        fit_clogit(X, D["y"] * 2, D["g"])
    with pytest.raises(ValueError, match="no group has both"):
        fit_clogit(X, np.ones(len(D["y"])), D["g"])
    with pytest.raises(ValueError, match="constant within every group"):
        fit_clogit(np.column_stack([X, D["g"] * 0.5]), D["y"], D["g"])
    with pytest.raises(ValueError, match="nest the groups"):
        fit_clogit(X, D["y"], D["g"], np.arange(len(D["y"])) % 2, True)
    ys = (X[:, 0] > 0).astype(float)                   # x1 separates the outcome within every group
    with pytest.raises(ValueError, match="separates"):
        fit_clogit(X, ys, D["g"])


def test_groups_recursion_matches_enumeration():
    """_groups (log space, the 0s counted where fewer) against the sum over every set of s units, x in large units."""
    from itertools import combinations

    from anora.stats.clogit import _groups
    rng = np.random.default_rng(5)
    X = rng.normal(size=(1, 7, 2)) * np.r_[1.0, 1e3]
    b = np.r_[0.7, -2e-3]
    eta = X @ b
    for s in range(1, 7):
        sets = [list(c) for c in combinations(range(7), s)]
        tot = np.array([X[0, c].sum(axis=0) for c in sets])
        w = np.exp(np.array([eta[0, c].sum() for c in sets]))
        m = w @ tot / w.sum()
        lf, g, V = _groups(X, eta, np.array([s]))
        assert lf[0] == pytest.approx(np.log(w.sum()), rel=1e-13) and np.allclose(g[0], m, rtol=1e-12)
        assert np.allclose(V[0], (tot - m).T @ ((tot - m) * w[:, None]) / w.sum(), rtol=1e-9)


def test_large_groups_fit():
    """Groups of 800 with a z-scored x at b = 1: one shared rescaling of the recursion underflowed there and refused
    as separation; now fitted, near the truth."""
    rng = np.random.default_rng(7)
    g = np.r_[np.repeat(np.arange(300), 5), 300 + np.repeat(np.arange(3), 800)]
    X = rng.normal(size=(len(g), 2))
    y = (rng.random(len(g)) < 1 / (1 + np.exp(-(X @ np.r_[1.0, -1.0] + rng.normal(size=303)[g])))).astype(float)
    r = fit_clogit(X, y, g)
    assert np.allclose(r["b"], [1, -1], atol=0.15) and np.isfinite(r["V"]).all()
