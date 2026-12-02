"""The spatial lag model by S2SLS (anora.spatial.lag) against PySAL spreg's GM_Lag (spreg_gm_lag.json, made in a
separate environment): coefficients, rho, and the homoskedastic and White covariances, with an isolate."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from anora.spatial.lag import gm_lag

REF = json.loads((Path(__file__).parent / "spreg_gm_lag.json").read_text())


@pytest.mark.parametrize(("robust", "key"), [(False, "None"), (True, "white")])
def test_matches_spreg(robust, key):
    n = len(REF["y"])
    X = np.column_stack([np.ones(n), np.array(REF["X"])])
    r = gm_lag(REF["y"], X, REF["nb"], robust=robust)
    assert [*r["b"], r["rho"]] == pytest.approx(REF[key]["betas"], rel=1e-10)
    assert np.array(r["V"]) == pytest.approx(np.array(REF[key]["vm"]), rel=1e-9)


def test_refusals():
    n = 10
    X = np.column_stack([np.ones(n), np.arange(n, dtype=float)])
    with pytest.raises(ValueError, match="no unit"):
        gm_lag(np.arange(n, dtype=float), X, [[] for _ in range(n)])
    everyone = [[j for j in range(n) if j != i] for i in range(n)]
    with pytest.raises(ValueError, match="not identified"):
        gm_lag(np.arange(n, dtype=float), X[:, :1], everyone)        # the constant alone has no lag to use
