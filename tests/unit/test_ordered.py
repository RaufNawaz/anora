"""anora.stats.ordered against R: ordinal::clm (analytic Hessian) for the estimates and classical covariance, and
sandwich's polr scores for the robust and clustered ones (ordinal_clm.json, its "source" says how)."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.ordered import fit_ordered

REF = json.loads((Path(__file__).parent / "ordinal_clm.json").read_text())["cases"]


@pytest.mark.parametrize("case", [0, 1])
def test_ordered_logit_and_probit_match_r(case):
    c = REF[case]
    X, y, cl = np.array(c["X"]), np.array(c["y"]), np.array(c["cl"])
    for kind, V in (("classical", c["V"]), ("robust", c["V_hc"]), ("cluster", c["V_cl"])):
        r = fit_ordered(X, y, cl if kind == "cluster" else None, robust=kind != "classical", link=c["link"])
        assert [*r["b"], *r["cuts"]] == pytest.approx(c["est"], rel=1e-9, abs=1e-12)
        assert np.array(r["V"]) == pytest.approx(np.array(V), rel=1e-9, abs=1e-13)
        assert r["ll"] == pytest.approx(c["ll"], rel=1e-12)
    assert r["levels"] == sorted(set(c["y"])) and sum(r["counts"]) == len(y)


def test_ordered_refusals():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(50, 1))
    with pytest.raises(ValueError, match="at least 3"):
        fit_ordered(X, (X[:, 0] > 0) * 1.0)
    with pytest.raises(ValueError, match="link"):
        fit_ordered(X, np.arange(50) % 3, link="cloglog")
    with pytest.raises(ValueError, match="one cluster"):
        fit_ordered(X, np.arange(50) % 3, cl=np.zeros(50))
    with pytest.raises(ValueError, match="perfectly"):          # x orders the outcome exactly: b runs off
        fit_ordered(X, np.digitize(X[:, 0], [-0.5, 0.5]))


def test_brant_matches_r_brant_with_a_symmetric_covariance():
    """R's brant 0.3.0 copies each cross-covariance block between two splits untransposed; with that block transposed
    (and glm converged tightly) it agrees to rounding. As shipped it differs by up to 0.5% here."""
    from anora.stats.ordered import brant
    c = REF[0]
    r = brant(np.array(c["X"]), np.array(c["y"]))
    got = [r["joint"]["stat"]] + [x["stat"] for x in r["cols"]]
    assert got == pytest.approx(c["brant"]["stat"], rel=1e-7)
    assert got == pytest.approx(c["brant"]["stat_brant_pkg"], rel=1e-2)
    assert r["joint"]["df"] == 2 * 2 and [x["df"] for x in r["cols"]] == [2, 2]
    with pytest.raises(ValueError, match="at least 3"):
        brant(np.array(c["X"]), np.array(c["y"]) > 3)


def test_quasi_separation_is_refused_and_a_middle_level_dummy_is_not():
    """A 0/1 variable whose 1-units are all at the lowest value has no finite coefficient: the logit used to stop
    with b about -74 and an SE of 1e6, the probit with a negative variance (review of acde898). One that is 1 only
    at a middle level has a finite one."""
    rng = np.random.default_rng(1)
    x = rng.normal(size=200)
    y = np.digitize(x + rng.logistic(size=200), [-1, 0, 1])
    for link in ("logit", "probit"):
        with pytest.raises(ValueError, match="separation"):
            fit_ordered(np.column_stack([x, (rng.random(200) < 0.1) & (y == 0)]), y, link=link)
        r = fit_ordered(np.column_stack([x, (rng.random(200) < 0.3) & (y == 1)]), y, link=link)
        assert abs(r["b"][1]) < 5


@pytest.mark.parametrize("case", [0, 1])
def test_average_slopes_by_value_match_marginaleffects(case):
    """The average slope of the chance of each value (margins, dydx(*) predict(outcome(#))) and its delta-method SE
    against marginaleffects' avg_slopes on clm with Richardson extrapolation; each row sums to 0 over the values."""
    c = REF[case]
    r = fit_ordered(np.array(c["X"]), np.array(c["y"]), robust=False, link=c["link"])
    m = len(c["ame"])
    assert np.array(r["ame"])[:m] == pytest.approx(np.array(c["ame"]), rel=1e-8, abs=1e-12)
    assert np.array(r["ame_se"])[:m] == pytest.approx(np.array(c["ame_se"]), rel=1e-6)
    assert np.abs(np.array(r["ame"]).sum(axis=1)).max() < 1e-12


def test_separation_seen_in_a_column_with_a_large_mean():
    """The LP centres each column: 1000 + 0.1 x (a dummy on one top unit) separates, though scaled by its largest
    value alone its variation fell below the LP's cutoff (review of 329698e)."""
    from anora.stats.ordered import separated_ordered
    rng = np.random.default_rng(2)
    x = rng.normal(size=300)
    y = np.digitize(x + rng.logistic(size=300), [-1, 0, 1])
    top = np.zeros(300)
    top[np.flatnonzero(y == 3)[0]] = 1
    assert separated_ordered(np.column_stack([x, 1000 + 0.1 * top]), y, 4)
    assert not separated_ordered(np.column_stack([x, 1000 + rng.normal(size=300)]), y, 4)
