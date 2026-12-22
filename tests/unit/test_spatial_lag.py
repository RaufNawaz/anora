"""The spatial lag model by S2SLS (anora.spatial.lag) against PySAL spreg's GM_Lag (spreg_gm_lag.json, made in a
separate environment): coefficients, rho, and the homoskedastic and White covariances, with an isolate."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from anora.spatial.lag import gm_error, gm_error_het, gm_lag, total_split
from anora.spatial.ml import ML_MAX, _dense, hausman, ml_error, ml_lag, ml_sac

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


def test_spatial_durbin_error_matches_spatialreg():
    """R's spatialreg errorsarlm(y ~ X, Durbin = TRUE, method = "eigen") on this y, X and W (spatialreg_sdem.json):
    the ML error model on [1, X, W X]."""
    from anora.spatial.lmtests import _lag, _row_std
    ref = json.loads((Path(__file__).parent / "spatialreg_sdem.json").read_text())
    n = len(REF["y"])
    X0 = np.array(REF["X"])
    Wr = _row_std(REF["nb"], n)
    X = np.column_stack([np.ones(n), X0, *[_lag(Wr, X0[:, j]) for j in range(X0.shape[1])]])
    m = ml_error(REF["y"], X, REF["nb"])
    assert [m["lam"], *m["b"]] == pytest.approx(ref["coef"], abs=1e-7)
    V = np.array(m["V"])
    assert np.sqrt(np.diag(V)[:X.shape[1]]) == pytest.approx(ref["se"], abs=1e-7)
    assert np.sqrt(V[-1, -1]) == pytest.approx(ref["lambda_se"], abs=1e-6)
    assert m["ll"] == pytest.approx(ref["ll"], abs=1e-6)


def test_sac_matches_spatialreg():
    """R spatialreg's sacsarlm(y ~ X, method = "eigen") on this y, X and W (spatialreg_sac.json, its optimiser at
    rel.tol 1e-14): the estimates, log likelihood and asymptotic standard errors."""
    ref = json.loads((Path(__file__).parent / "spatialreg_sac.json").read_text())
    n = len(REF["y"])
    X = np.column_stack([np.ones(n), np.array(REF["X"])])
    m = ml_sac(REF["y"], X, REF["nb"])
    assert [*m["b"], m["rho"], m["lam"]] == pytest.approx([*ref["b"], ref["rho"], ref["lambda"]], abs=1e-6)
    assert m["ll"] == pytest.approx(ref["ll"], abs=1e-8) and m["sig2"] == pytest.approx(ref["s2"], rel=1e-6)
    assert np.sqrt(np.diag(m["V"])) == pytest.approx([*ref["se"], ref["rho_se"], ref["lambda_se"]], rel=1e-6)


def test_spatial_hausman_matches_spatialreg():
    """R spatialreg's Hausman.test(errorsarlm(..., method = "eigen")) on a 10 x 12 rook torus, where every unit has 4
    neighbours and the row-standardised W is symmetric (spatialreg_hausman.json). V_ols - V_sem is near singular along
    the constant (condition about 1e14), so the two agree to 5 digits, not more. Off a regular grid it is checked
    against the dense formula with A A'."""
    ref = json.loads((Path(__file__).parent / "spatialreg_hausman.json").read_text())
    n = len(ref["y"])
    X = np.column_stack([np.ones(n), np.array(ref["X"])])
    e = ml_error(ref["y"], X, ref["nb"])
    assert [e["lam"], *e["b"]] == pytest.approx(ref["b"], abs=1e-7)
    h = hausman(ref["y"], X, ref["nb"], e)
    assert h["df"] == ref["df"] and h["stat"] == pytest.approx(ref["stat"], rel=1e-4) and h["p"] == pytest.approx(ref["p"], rel=1e-4)
    X = np.column_stack([np.ones(len(REF["y"])), np.array(REF["X"])])
    y = np.asarray(REF["y"])
    e = ml_error(y, X, REF["nb"])
    A = np.linalg.inv(np.eye(len(y)) - e["lam"] * _dense(REF["nb"], len(y)))
    R = np.linalg.inv(X.T @ X)
    Vo = e["sig2"] * R @ X.T @ A @ A.T @ X @ R
    d = R @ X.T @ y - np.asarray(e["b"])
    assert hausman(y, X, REF["nb"], e)["stat"] == pytest.approx(d @ np.linalg.inv(Vo - np.asarray(e["V"])[:X.shape[1], :X.shape[1]]) @ d, rel=1e-6)


def mult(nb, rho, theta=False):
    """total_split's multiplier of b (or of theta): the split of a coefficient of 1."""
    r = total_split(nb, rho, [0.0 if theta else 1.0], np.zeros((3, 3) if theta else (2, 2)), theta=[1.0] if theta else None)
    return None if r is None else r[0]


def test_direct_matches_spreg_full_impacts():
    """The direct multiplier tr((I - rho W)^-1) / n as spreg's "full" spat_impacts; spreg's total 1 / (1 - rho)
    ignores the fixture's isolate (unit 7), so only direct is compared."""
    n = len(REF["y"])
    r = gm_lag(REF["y"], np.column_stack([np.ones(n), np.array(REF["X"])]), REF["nb"])
    assert mult(REF["nb"], r["rho"])["direct"] == pytest.approx(REF["impacts_full"][0], rel=1e-10)
    assert mult(REF["nb"], 1.0) is None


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


def test_totals_count_isolates():
    """The fixture's unit 7 has no neighbours: the average total is mean((I - rho W)^-1 1), below 1 / (1 - rho)."""
    from anora.spatial.ml import _dense
    n = len(REF["y"])
    Wd = _dense(REF["nb"], n)
    S = np.linalg.inv(np.eye(n) - 0.6 * Wd)
    t1, tw = mult(REF["nb"], 0.6)["total"], mult(REF["nb"], 0.6, theta=True)["total"]
    assert t1 == pytest.approx(S.sum() / n, rel=1e-10) and tw == pytest.approx((S @ Wd).sum() / n, rel=1e-10)
    assert t1 < 1 / (1 - 0.6)
    nb = [[j for j in a if j != 7] for a in REF["nb"]]     # no link to or from an isolate: still unit 7 alone
    full = [a if a else [(i + 1) % n] for i, a in enumerate(nb)]
    assert mult(full, 0.6)["total"] == pytest.approx(1 / (1 - 0.6), rel=1e-10) and mult(full, 1.0) is None


def test_residual_moran_folds_its_p():
    """A negative I gets a small p from the lower tail, as esda's p_sim."""
    from anora.spatial.lag import resid_moran
    n = 200
    nb = [[(i - 1) % n, (i + 1) % n] for i in range(n)]
    alt = np.where(np.arange(n) % 2 == 0, 1.0, -1.0) + np.random.default_rng(0).normal(0, 0.3, n)
    r = resid_moran(alt, nb)
    assert r["I"] < -0.5 and r["p"] == pytest.approx(1 / 1000)
    assert resid_moran(-alt[::-1].cumsum(), nb)["p"] == pytest.approx(1 / 1000)       # a trend: positive I


def test_heteroskedastic_lambda_at_its_bound_is_flagged():
    from anora.spatial.lag import _het_lambda
    assert _het_lambda(np.eye(2), np.array([2.0, 4.0])) > 0.99 - 1e-6


def test_eigenvalues_symmetric_and_not():
    from anora.spatial.ml import _dense, _eigvals
    n = len(REF["nb"])
    sym = [sorted(set(a) | {i2 for i2, b in enumerate(REF["nb"]) if i in b}) for i, a in enumerate(REF["nb"])]
    for nb in (REF["nb"], sym):
        ev = _eigvals(tuple(tuple(a) for a in nb))
        assert np.sort_complex(ev) == pytest.approx(np.sort_complex(np.linalg.eigvals(_dense(nb, n))), abs=1e-9)


def test_hac_matches_spreg():
    n = len(REF["y"])
    h = REF["hac"]
    r = gm_lag(REF["y"], np.column_stack([np.ones(n), np.array(REF["X"])]), REF["nb"], coords=h["coords"], cuts=h["cuts"])
    for V, se in zip(r["V_hac"], h["se"], strict=True):
        assert np.sqrt(np.diag(V)) == pytest.approx(se, rel=1e-10)


def test_refusals():
    n = 10
    X = np.column_stack([np.ones(n), np.arange(n, dtype=float)])
    with pytest.raises(ValueError, match="no unit"):
        gm_lag(np.arange(n, dtype=float), X, [[] for _ in range(n)])
    everyone = [[j for j in range(n) if j != i] for i in range(n)]
    with pytest.raises(ValueError, match="not identified"):
        gm_lag(np.arange(n, dtype=float), X[:, :1], everyone)        # the constant alone has no lag to use
    ring = [[(i - 1) % n, (i + 1) % n] for i in range(n)]
    for f in (ml_lag, ml_error, ml_sac, gm_lag, gm_error, gm_error_het):   # ML: unbounded likelihood; GM: 0 variance
        with pytest.raises(ValueError, match="exact"):
            f(X @ [1.0, 2.0], X, ring)
        for c in (0.0, 1e6 + 0.1):                                     # a constant outcome: rho runs to 1 (lag), sigma to 0
            with pytest.raises(ValueError, match="does not vary"):
                f(np.full(n, c), X, ring)
        with pytest.raises(ValueError, match="exact"):              # rounding scales with the mean, not the spread
            f(1e8 + X @ [1.0, 2.0], X, ring)
    noisy = 1e8 + np.random.default_rng(1).normal(size=n) * 1e-3     # tiny spread about a large mean is still data
    for f in (ml_lag, ml_error, gm_error, gm_error_het):
        f(noisy, X, ring)


def test_a_link_listed_twice_counts_once():
    """The app removes duplicate links upstream; the library calls must agree when one slips through (review #14)."""
    nb2 = [a + a[:1] for a in REF["nb"]]
    n = len(REF["y"])
    X = np.column_stack([np.ones(n), np.array(REF["X"])])
    assert mult(nb2, 0.4)["direct"] == pytest.approx(mult(REF["nb"], 0.4)["direct"], rel=1e-12)
    e1, e2 = ml_error(REF["y"], X, REF["nb"]), ml_error(REF["y"], X, nb2)
    assert e2["lam"] == pytest.approx(e1["lam"], abs=1e-10)
    assert hausman(REF["y"], X, nb2, e2)["stat"] == pytest.approx(hausman(REF["y"], X, REF["nb"], e1)["stat"], rel=1e-6)


@pytest.mark.parametrize("w", ["rook", "knn"])
def test_gm_sac_matches_spreg_gm_combo(w, monkeypatch):
    """spreg 1.9.2's GM_Combo (spreg_lm_durbin.json: 64 units, rook and 4 nearest neighbours). spreg's L-BFGS-B stops
    lambda's search early (here up to 3e-6 off), so with spreg's lambda put in, every number matches to rounding."""
    from anora.spatial import lag
    ref = json.loads((Path(__file__).parent / "spreg_lm_durbin.json").read_text())
    y = np.array(ref["y"])
    X = np.column_stack([np.ones(len(y)), ref["x1"], ref["x2"]])
    gc = ref["gm_combo"][w]
    r = lag.gm_sac(y, X, ref["nb"][w])
    assert [*r["b"], r["rho"], r["lam"]] == pytest.approx(gc["betas"], abs=1e-5)
    monkeypatch.setattr(lag, "_gm_lambda", lambda W, u: gc["betas"][-1])
    r = lag.gm_sac(y, X, ref["nb"][w])
    assert [*r["b"], r["rho"]] == pytest.approx(gc["betas"][:4], rel=1e-10)
    assert np.array(r["V"]) == pytest.approx(np.array(gc["vm"])[:4, :4], rel=1e-10, abs=1e-15)


@pytest.mark.parametrize("case", [0, 1, 2])
def test_robust_gm_sac_matches_spreg_gm_combo_het(case):
    """spreg 1.9.2's GM_Combo_Het (spreg_combo_het.json: rook grids of 81, 144 with an isolate, and 100 units whose
    rho spreg caps at 0.9), its lambda search swapped for the app's so both minimise exactly: b, rho, lambda and
    their joint covariance match to about 1e-8 (lambda minimises a flat objective, so it is found to about the square
    root of machine precision). Unswapped, spreg's L-BFGS-B leaves lambda up to about 1e-5 off."""
    from anora.spatial.lag import gm_sac
    c = json.loads((Path(__file__).parent / "spreg_combo_het.json").read_text())["cases"][case]
    r = gm_sac(np.array(c["y"]), np.array(c["X"]), c["nb"], robust=True)
    assert [*r["b"], r["rho"], r["lam"]] == pytest.approx(c["betas"], rel=1e-7)
    assert np.array(r["V"]) == pytest.approx(np.array(c["vm"]), rel=1e-7, abs=1e-8)
    assert r["at_bound"] is (case == 2) and (case != 2 or r["rho"] == 0.9)


def test_robust_gm_sac_with_an_island_region_and_its_dummy():
    """Three separate rook islands, a dummy for each but the first: W d = d, so H's lagged dummies repeat the dummies
    and H'H is singular (it raised LinAlgError; spreg refuses too). The fit depends only on the space H spans, so it
    equals the fit on H with those lags dropped by hand (review of 6955147)."""
    import scipy.sparse as sps

    from anora.spatial import lag
    from anora.spatial.lmtests import _lag, _row_std
    m = 6
    nb = [[r * m * m + j for j in (i - m, i + m, i - 1, i + 1) if 0 <= j < m * m and (abs(j - i) == m or j // m == i // m)]
          for r in range(3) for i in range(m * m)]
    n = len(nb)
    rng = np.random.default_rng(5)
    g = np.repeat(np.arange(3), m * m)
    X = np.column_stack([np.ones(n), rng.normal(size=n), g == 1, g == 2]).astype(float)
    y = X @ [1, 0.8, 0.5, -0.4] + rng.normal(size=n) * (1 + np.abs(X[:, 1]))
    r = lag.gm_sac(y, X, nb, robust=True)
    W = _row_std(nb, n)
    Hr = np.column_stack([X, _lag(W, X[:, 1])])
    o = lag._sac_het(y, np.column_stack([X, _lag(W, y)]), Hr, sps.csr_matrix((W[2], (W[0], W[1])), shape=(n, n)),
                     lambda v, M: np.linalg.lstsq(Hr @ np.linalg.lstsq(Hr, M, rcond=None)[0], v, rcond=None)[0])
    # lam is the argmin of a bounded 1-D search: a minimum's position is fixed only to about sqrt(eps) of its scale
    # (the objective is flat to rounding there), so the two routes, each through its own LAPACK path, agree to about
    # 1e-8, not to 1e-8 for certain (macOS's Accelerate: 1.3e-8 apart).
    assert [*r["b"], r["rho"], r["lam"]] == pytest.approx([*o["b"], o["rho"], o["lam"]], rel=1e-7, abs=5e-8)
    assert np.array(r["V"]) == pytest.approx(np.array(o["V"]), rel=1e-6)


@pytest.mark.parametrize("case", [0, 1])
@pytest.mark.parametrize("rb", ["none", "white"])
def test_lag_regimes_match_spreg(case, rb):
    """spreg 1.9.2's GM_Lag_Regimes (spreg_lag_regimes.json): b by regime, rho, the covariance and Chow's tests."""
    from anora.spatial.lag import gm_lag_regimes
    c = json.loads((Path(__file__).parent / "spreg_lag_regimes.json").read_text())["cases"][case]
    r = gm_lag_regimes(np.array(c["y"]), np.array(c["X"]), c["nb"], c["regimes"], robust=rb == "white")
    ref = c[rb]
    assert [*np.ravel(r["b"]), r["rho"]] == pytest.approx(ref["betas"], rel=1e-10, abs=1e-13)
    assert r["se_rho"] == pytest.approx(np.sqrt(ref["vm"][-1][-1]), rel=1e-10)
    assert [r["joint"]["stat"]] + [x["stat"] for x in r["cols"]] == pytest.approx(ref["chow"], rel=1e-10)
    with pytest.raises(ValueError, match="one regime"):
        gm_lag_regimes(np.array(c["y"]), np.array(c["X"]), c["nb"], ["a"] * len(c["y"]))


def test_lag_regimes_scale_and_small_regimes():
    """A variable on the scale of 1e7 fits (the rank is checked on Zh, not Zh'Zh, which squares its condition number),
    with the same rho as at unit scale; a regime with no more units than its 2k - 1 instruments is refused."""
    from anora.spatial.lag import gm_lag, gm_lag_regimes
    c = json.loads((Path(__file__).parent / "spreg_lag_regimes.json").read_text())["cases"][0]
    y, X, nb, reg = np.array(c["y"]), np.array(c["X"]), c["nb"], c["regimes"]
    Xb = X.copy()
    Xb[:, 1] *= 1e7
    assert gm_lag_regimes(y, Xb, nb, reg)["rho"] == pytest.approx(gm_lag_regimes(y, X, nb, reg)["rho"], rel=1e-8)
    assert gm_lag(y, Xb, nb)["rho"] == pytest.approx(gm_lag(y, X, nb)["rho"], rel=1e-8)
    k = X.shape[1]
    small = list(reg)
    for i in range(2 * k - 1):
        small[i] = "tiny"
    with pytest.raises(ValueError, match="instruments"):
        gm_lag_regimes(y, X, nb, small)
    # nearly collinear (a float32 copy, or x + 1e-8 noise) is still refused, at any scale; a constant-only X gets a reason
    near = np.column_stack([X, X[:, 1].astype(np.float32).astype(np.float64)])
    near8 = np.column_stack([X, X[:, 1] + 1e-8 * np.random.default_rng(0).standard_normal(len(y))])
    for Z in (near, near8, near8 * 1e7):
        with pytest.raises(ValueError):
            gm_lag(y, Z, nb)
        with pytest.raises(ValueError):
            gm_lag_regimes(y, Z, nb, reg)
    with pytest.raises(ValueError, match="add nothing"):
        gm_lag_regimes(y, X[:, :1], nb, reg)


@pytest.mark.parametrize("case", [0, 1])
@pytest.mark.parametrize("rb", ["none", "white"])
def test_error_regimes_match_spreg(case, rb):
    """spreg 1.9.2's GM_Error_Regimes and GM_Error_Het_Regimes (spreg_error_regimes.json) on the lag-regimes cases:
    X filtered, then split by regime. spreg's lambda search stops short, so agreement is to about 1e-6."""
    from anora.spatial.lag import gm_error_regimes
    here = Path(__file__).parent
    c = json.loads((here / "spreg_lag_regimes.json").read_text())["cases"][case]
    ref = json.loads((here / "spreg_error_regimes.json").read_text())["cases"][case][rb]
    r = gm_error_regimes(np.array(c["y"]), np.array(c["X"]), c["nb"], c["regimes"], robust=rb == "white")
    assert [*np.ravel(r["b"]), r["lam"]] == pytest.approx(ref["betas"], rel=1e-5, abs=1e-6)
    assert [r["joint"]["stat"]] + [x["stat"] for x in r["cols"]] == pytest.approx(ref["chow"], rel=1e-4)
    assert ("se_lam" in r) == (rb == "white")
    if rb == "white":
        assert r["se_lam"] == pytest.approx(np.sqrt(ref["vm"][-1][-1]), rel=1e-4)


@pytest.mark.parametrize("w", ["contiguity", "knn"])
@pytest.mark.parametrize("m", ["lag_ml", "lag_gs2sls", "sdm_ml"])
def test_total_split_matches_stata_estat_impact(w, m):
    """Stata 19's estat impact after spregress (stata_impacts.json): on Stata's own b and V, the direct, indirect and
    total impacts and their delta-method standard errors, for the lag and Spatial Durbin models; symmetric contiguity
    (W's eigenvalues) and 3 nearest neighbours with an isolate (a dense inverse)."""
    from anora.spatial.lag import total_split
    here = Path(__file__).parent
    ref = json.loads((here / "stata_impacts.json").read_text())[w]
    nb = ref["nb"] if w == "knn" else json.loads((here / "spreg_lag_regimes.json").read_text())["cases"][0]["nb"]
    s = ref[m]
    B, V = np.array(s["B"]), np.array(s["V"])
    ix = [0, 1, 3, 4, 5] if m == "sdm_ml" else [0, 1, 3]        # x1 x2 [W:x1 W:x2] W:y in Stata's e(b)
    r = total_split(nb, B[ix[-1]], B[:2], V[np.ix_(ix, ix)], theta=B[3:5] if m == "sdm_ml" else None)
    ours = [t[k] for k in ("direct", "indirect", "total") for t in r]      # Stata's order: direct x1 x2, indirect, total
    assert ours == pytest.approx(s["IB"], rel=1e-12)
    assert [t["se_" + k] for k in ("direct", "indirect", "total") for t in r] == pytest.approx(np.sqrt(np.diag(s["IV"])), rel=1e-12)


def test_gm_lag_total_split_matches_stata_gs2sls():
    """gm_lag is Stata's spregress, gs2sls impower(1): its impacts and their standard errors as estat impact's."""
    from anora.spatial.lag import gm_lag, total_split
    here = Path(__file__).parent
    c = json.loads((here / "spreg_lag_regimes.json").read_text())["cases"][0]
    s = json.loads((here / "stata_impacts.json").read_text())["contiguity"]["lag_gs2sls"]
    g = gm_lag(np.array(c["y"]), np.array(c["X"]), c["nb"])
    k = len(g["b"])
    V = np.asarray(g["V"])[np.ix_([1, 2, k], [1, 2, k])]
    r = total_split(c["nb"], g["rho"], g["b"][1:3], V)
    assert [t[x] for x in ("direct", "indirect", "total") for t in r] == pytest.approx(s["IB"], rel=1e-10)
    assert [t["se_" + x] for x in ("direct", "indirect", "total") for t in r] == pytest.approx(np.sqrt(np.diag(s["IV"])), rel=1e-10)
    assert total_split(c["nb"], 1.0, g["b"][1:3], V) is None
