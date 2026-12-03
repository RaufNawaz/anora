"""The complementary log-log model (anora.stats.logit.fit_cloglog) against Stata 19's cloglog and margins
(stata_cloglog.json)."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.logit import fit_cloglog

REF = json.loads((Path(__file__).parent / "stata_cloglog.json").read_text())
D = {k: np.array(v) for k, v in REF["data"].items()}
X = np.column_stack([np.ones(len(D["y"])), D["x1"], D["x2"]])


@pytest.mark.parametrize(("case", "cl", "robust"), [("oim", None, False), ("robust", None, True), ("cl", "c", True)])
def test_cloglog_matches_stata(case, cl, robust):
    """15% 1s: ll, b, SEs (observed information, as Stata; statsmodels' GLM uses the expected, 3% apart here), the
    average slopes of the probability and their delta-method SEs, all to 1e-12."""
    c = REF["cases"][case]
    r = fit_cloglog(X, D["y"], None if cl is None else D[cl], robust)
    assert r["ll"] == pytest.approx(c["ll"], abs=1e-10)
    assert np.allclose(r["b"], c["b"], atol=1e-12)
    assert np.allclose(np.sqrt(np.diag(r["V"])), c["se"], rtol=1e-12)
    assert np.allclose(r["ame"][1:], c["ame"], rtol=1e-12) and np.allclose(r["ame_se"][1:], c["ame_se"], rtol=1e-12)


def test_cloglog_refusals():
    with pytest.raises(ValueError, match="0 or 1"):
        fit_cloglog(X, D["y"] / 2)
    with pytest.raises(ValueError, match="never varies"):
        fit_cloglog(X, np.zeros(len(D["y"])))
    with pytest.raises(ValueError, match="separation"):
        fit_cloglog(X, (D["x1"] > 0).astype(float))
