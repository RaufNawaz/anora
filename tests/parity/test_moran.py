"""Task D: neighbour lists and Moran's I of the residuals against the recorded specifications.

neighbours(ctx, spec, u, idx) is compared with the golden's `neighbours`; moran_of(ctx, spec, u, idx,
e, X) with `runSpec.moran`, fed the recorded cjData.idx, the recorded residuals (hidden.resid) and,
for OLS, X = {"cols": cjData.X, "XtXi": fit.XtXi} (None for Poisson), as line 4299 calls it. For
ols_province_few_df the caller blanked z and p (line 4300), so those two keys are not compared there.
"""
import math

import goldens
import numpy as np
import pytest
from pk import pk_context

from anora.spatial.moran import lag_cols, moran_i, moran_of, neighbours

FEW_DF = "ols_province_few_df"


def _case(name):
    return pytest.param(name, marks=pytest.mark.slow) if "_hex_" in name else name


SPECS = [_case(n) for n in goldens.spec_names(include_refused=False)]


def _inputs(name):
    s = goldens.load(f"specs/{name}.json.gz")
    spec, d, F = s["spec"], s["cjData"], s["fit"]
    X = None
    if spec["model"] != "poisson":
        X = {"cols": [np.asarray(c, dtype=np.float64) for c in d["X"]], "XtXi": F["XtXi"]}
    return s, spec, spec["unit"], d["idx"], s["hidden"]["resid"], X


@pytest.mark.parametrize("name", SPECS)
def test_neighbours(name):
    s, spec, u, idx, _, _ = _inputs(name)
    got = neighbours(pk_context(), spec, u, idx)
    want = s["neighbours"]
    assert got["w"] == want["w"]
    assert len(got["nb"]) == len(want["nb"])
    for i, (g, w) in enumerate(zip(got["nb"], want["nb"])):
        assert list(g) == w, f"nb[{i}]: {g} != {w}"


@pytest.mark.parametrize("name", SPECS)
def test_moran_of(name):
    s, spec, u, idx, e, X = _inputs(name)
    got = moran_of(pk_context(), spec, u, idx, e, X)
    want = s["runSpec"]["moran"]
    assert got is not None
    for key in ("iso", "w", "n", "method"):
        assert got[key] == want[key], f"{key}: {got[key]!r} != {want[key]!r}"
    for key in ("I", "EI", "VI"):
        goldens.assert_close(got[key], want[key], rel=1e-9, path=key)
    if name == FEW_DF:
        assert want["z"] is None and want["p"] is None  # blanked by the caller, not by moran_of
        return
    goldens.assert_close(got["z"], want["z"], rel=1e-9, path="z")
    if want["method"] == "permutation":
        assert got["p"] == want["p"], f"p: {got['p']!r} != {want['p']!r}"
    else:
        goldens.assert_close(got["p"], want["p"], rel=0, abs_=1e-6, path="p")


def test_moran_i_is_moran_of_statistic():
    s, spec, u, idx, e, _ = _inputs("ols_tehsil_two_x")
    nb = neighbours(pk_context(), spec, u, idx)["nb"]
    e = np.asarray(e, dtype=np.float64)
    m = 0.0
    for x in e:
        m += x
    m /= len(e)
    z = e - m
    zz = 0.0
    for x in z:
        zz += x * x
    s0 = sum(1 for a in nb if a)
    assert moran_i(nb, z, zz, s0) == s["runSpec"]["moran"]["I"]
    # A permutation that is the identity gives the same statistic.
    assert moran_i(nb, z, zz, s0, np.arange(len(z))) == moran_i(nb, z, zz, s0)


def test_lag_cols_transpose_is_adjoint():
    _, spec, u, idx, _, X = _inputs("ols_tehsil_two_x")
    nb = neighbours(pk_context(), spec, u, idx)["nb"]
    n = len(idx)
    x, y = X["cols"][1], X["cols"][2]
    (Ax,) = lag_cols(nb, [x], n, False)
    (Aty,) = lag_cols(nb, [y], n, True)
    assert math.isclose(float(np.dot(Ax, y)), float(np.dot(x, Aty)), rel_tol=1e-12)
    # Row-standardised: the lag of a constant is that constant on every unit with a neighbour.
    (A1,) = lag_cols(nb, [np.ones(n)], n, False)
    assert all(A1[i] == (1.0 if nb[i] else 0.0) for i in range(n))
