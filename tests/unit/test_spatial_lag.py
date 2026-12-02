"""The spatial lag model by S2SLS (anora.spatial.lag) against PySAL spreg's GM_Lag (spreg_gm_lag.json, made in a
separate environment): coefficients, rho, and the homoskedastic and White covariances, with an isolate."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from anora.spatial.lag import gm_error, gm_error_het, gm_lag
from anora.spatial.ml import ML_MAX, ml_error, ml_lag

REF = json.loads((Path(__file__).parent / "spreg_gm_lag.json").read_text())


@pytest.mark.parametrize(("robust", "key"), [(False, "None"), (True, "white")])
def test_matches_spreg(robust, key):
    n = len(REF["y"])
    X = np.column_stack([np.ones(n), np.array(REF["X"])])
    r = gm_lag(REF["y"], X, REF["nb"], robust=robust)
    assert [*r["b"], r["rho"]] == pytest.approx(REF[key]["betas"], rel=1e-10)
    assert np.array(r["V"]) == pytest.approx(np.array(REF[key]["vm"]), rel=1e-9)


def test_error_model_matches_spreg():
    """spreg stops its L-BFGS-B on lambda early; this minimises the same moments to the end."""
    n = len(REF["y"])
    X = np.column_stack([np.ones(n), np.array(REF["X"])])
    e = REF["error"]
    r = gm_error(e["y"], X, REF["nb"])
    assert [*r["b"], r["lam"]] == pytest.approx(e["betas"], abs=1e-6)
    assert np.array(r["V"]) == pytest.approx(np.array(e["vm"]), rel=1e-6) and not r["at_bound"]


def test_maximum_likelihood_matches_spreg():
    """spreg's ML_Lag and ML_Error (method full): it stops its search at 1e-7 and approximates (I - rho W)^-1 X b
    by a power series; this searches to the end and solves exactly."""
    n = len(REF["y"])
    X = np.column_stack([np.ones(n), np.array(REF["X"])])
    a = ml_lag(REF["y"], X, REF["nb"])
    assert [*a["b"], a["rho"]] == pytest.approx(REF["ml_lag"]["betas"], abs=1e-7)
    assert np.array(a["V"]) == pytest.approx(np.array(REF["ml_lag"]["vm"]), abs=1e-8)
    assert a["ll"] == pytest.approx(REF["ml_lag"]["logll"], abs=1e-6)
    b = ml_error(REF["error"]["y"], X, REF["nb"])
    assert [*b["b"], b["lam"]] == pytest.approx(REF["ml_error"]["betas"], abs=1e-7)
    assert np.array(b["V"]) == pytest.approx(np.array(REF["ml_error"]["vm"]), abs=1e-8)
    assert b["ll"] == pytest.approx(REF["ml_error"]["logll"], abs=1e-6)
    big = ML_MAX + 1
    with pytest.raises(ValueError, match="at most"):
        ml_lag(np.zeros(big), np.ones((big, 1)), [[] for _ in range(big)])


def test_spatial_durbin_is_the_lag_model_with_w_x():
    """spreg's GM_Lag and ML_Lag with slx_lags=1 are the lag model on [1, X, W X] (instruments W² X in GM)."""
    from anora.spatial.lmtests import _lag, _row_std
    n = len(REF["y"])
    X0 = np.array(REF["X"])
    Wr = _row_std(REF["nb"], n)
    X = np.column_stack([np.ones(n), X0, *[_lag(Wr, X0[:, j]) for j in range(X0.shape[1])]])
    for robust, key in ((False, "sdm_gm"), (True, "sdm_white")):
        r = gm_lag(REF["y"], X, REF["nb"], robust=robust)
        assert [*r["b"], r["rho"]] == pytest.approx(REF[key]["betas"], rel=1e-10)
        assert np.array(r["V"]) == pytest.approx(np.array(REF[key]["vm"]), rel=1e-9)
    m = ml_lag(REF["y"], X, REF["nb"])
    assert [*m["b"], m["rho"]] == pytest.approx(REF["sdm_ml"]["betas"], abs=1e-7)
    k = X.shape[1] + 1
    assert np.array(m["V"]) == pytest.approx(np.array(REF["sdm_ml"]["vm"])[:k, :k], abs=1e-8)
    assert m["ll"] == pytest.approx(REF["sdm_ml"]["ll"], abs=1e-6)


def test_mean_direct_matches_spreg_full_impacts():
    from anora.spatial.lag import mean_direct
    n = len(REF["y"])
    r = gm_lag(REF["y"], np.column_stack([np.ones(n), np.array(REF["X"])]), REF["nb"])
    a = mean_direct(REF["nb"], r["rho"])
    assert [a, 1 / (1 - r["rho"]) - a, 1 / (1 - r["rho"])] == pytest.approx(REF["impacts_full"], rel=1e-10)
    assert mean_direct(REF["nb"], 1.0) is None


@pytest.mark.parametrize(("key", "y"), [("lag_y", REF["y"]), ("error_y", REF["error"]["y"])])
def test_heteroskedastic_error_model_matches_spreg(key, y):
    """spreg's GM_Error_Het stops its L-BFGS-B on lambda at about 1e-8; this searches to the end."""
    n = len(REF["y"])
    h = gm_error_het(y, np.column_stack([np.ones(n), np.array(REF["X"])]), REF["nb"])
    ref = REF["het"][key]
    assert [*h["b"], h["lam"]] == pytest.approx(ref["betas"], abs=1e-7)
    assert np.sqrt(np.diag(h["V"])) == pytest.approx(np.sqrt(np.diag(ref["vm"])), abs=1e-8)


def test_anselin_kelejian_matches_spreg():
    n = len(REF["y"])
    X = np.column_stack([np.ones(n), np.array(REF["X"])])
    for y, key in ((REF["y"], "None"), (REF["y"], "white"), (REF["error"]["y"], "error_y")):
        r = gm_lag(y, X, REF["nb"], robust=key == "white")
        assert [r["ak"], r["p_ak"]] == pytest.approx(REF["ak"][key], rel=1e-9)


@pytest.mark.parametrize("key", ["y", "error_y"])
def test_common_factor_matches_spreg(key):
    from anora.spatial.lag import common_factor
    from anora.spatial.lmtests import _lag, _row_std
    n = len(REF["y"])
    y = REF["y"] if key == "y" else REF["error"]["y"]
    X0 = np.array(REF["X"])
    Wr = _row_std(REF["nb"], n)
    X = np.column_stack([np.ones(n), X0, *[_lag(Wr, X0[:, j]) for j in range(2)]])
    idx = [1, 2, 3, 4, 5]                              # b, theta, rho
    for name, r in ((f"gm_{key}_None", gm_lag(y, X, REF["nb"])), (f"gm_{key}_white", gm_lag(y, X, REF["nb"], robust=True)),
                    (f"ml_{key}", ml_lag(y, X, REF["nb"]))):
        V = np.asarray(r["V"])[np.ix_(idx, idx)]
        tol = 1e-9 if name.startswith("gm") else 1e-5     # spreg's ML stops its search at 1e-7
        assert common_factor(r["b"][1:3], r["b"][3:5], r["rho"], V) == pytest.approx(REF["comfac"][name], rel=tol)


def test_refusals():
    n = 10
    X = np.column_stack([np.ones(n), np.arange(n, dtype=float)])
    with pytest.raises(ValueError, match="no unit"):
        gm_lag(np.arange(n, dtype=float), X, [[] for _ in range(n)])
    everyone = [[j for j in range(n) if j != i] for i in range(n)]
    with pytest.raises(ValueError, match="not identified"):
        gm_lag(np.arange(n, dtype=float), X[:, :1], everyone)        # the constant alone has no lag to use
