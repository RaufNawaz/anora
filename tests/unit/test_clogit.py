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
