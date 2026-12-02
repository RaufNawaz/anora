"""A refit (fragility, leave-one-out) can leave one cluster or no residual degrees of freedom. The
viewer's JavaScript then divides by zero and gets Infinity or NaN, which its callers read as "no p";
the Python port must give the same, not raise ZeroDivisionError."""
import math

import numpy as np

from anora.stats.models import fit_ols, fit_poisson


def test_ols_with_one_cluster_gives_non_finite_variances_not_an_error():
    n = 6
    X = [np.ones(n), np.arange(n, dtype=float)]
    y = np.array([1.0, 2.5, 2.0, 4.0, 5.5, 5.0])
    f = fit_ols(X, y, n, cl=np.zeros(n, dtype=int))
    assert f["G"] == 1 and f["dfP"] == 0
    assert all(not math.isfinite(v) for v in (f["Vr"][0][0], f["Vr"][1][1]))


def test_ols_with_no_residual_degrees_of_freedom_gives_non_finite_not_an_error():
    n = 2
    X = [np.ones(n), np.array([0.0, 1.0])]
    f = fit_ols(X, np.array([1.0, 3.0]), n)
    assert f["df"] == 0 and not math.isfinite(f["Vc"][1][1])


def test_poisson_with_one_cluster_gives_non_finite_variances_not_an_error():
    n = 6
    X = [np.ones(n), np.arange(n, dtype=float)]
    y = np.array([1.0, 2.0, 2.0, 4.0, 6.0, 7.0])
    f = fit_poisson(X, y, None, n, cl=np.zeros(n, dtype=int))
    assert "error" not in f
    assert not math.isfinite(f["Vr"][1][1])


def test_a_refit_that_leaves_one_cluster_is_no_result_not_an_error():
    # The failure seen in the app: a district test clustered by province, where dropping a
    # province in the fragility checks leaves one cluster.
    from types import SimpleNamespace

    from anora.stats.robust import refit
    n = 8
    d = {"n": n, "k": 2, "nFe": 0, "X": [np.ones(n), np.arange(n, dtype=float)],
         "y": np.array([1.0, 2.0, 2.5, 4.0, 4.5, 6.0, 6.5, 8.0]), "off": None,
         "cl": np.array([0, 0, 0, 0, 1, 1, 1, 1])}
    ctx = SimpleNamespace(min_df=3)
    keep = [c == 0 for c in d["cl"]]
    assert refit(ctx, d, keep, pois=False, cls=False) is None
