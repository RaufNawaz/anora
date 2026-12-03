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
