"""Above linalg.EXACT_K columns least squares is LAPACK's and the k x k sums numpy's. On one design with fixed
effects and clusters, both paths (EXACT_K forced to 0 and to beyond k) give the same fit to 1e-9."""
from __future__ import annotations

import numpy as np
import pytest

from anora.stats import linalg
from anora.stats.models import fit_ols


def design(n=400, groups=40, seed=7):
    rng = np.random.default_rng(seed)
    g = rng.integers(0, groups, n)
    x, z = rng.lognormal(size=n), rng.normal(size=n)
    y = 0.4 * np.log1p(x) - z + rng.normal(size=groups)[g] + rng.normal(size=n)
    X = [np.ones(n), np.log1p(x), z] + [(g == j).astype(float) for j in range(1, groups)]
    return X, y, n, g % 13


@pytest.mark.parametrize("clustered", [False, True])
def test_the_wide_path_equals_the_viewers(monkeypatch, clustered):
    X, y, n, cl = design()
    monkeypatch.setattr(linalg, "EXACT_K", 10**6)
    exact = fit_ols(X, y, n, cl if clustered else None)
    monkeypatch.setattr(linalg, "EXACT_K", 0)
    wide = fit_ols(X, y, n, cl if clustered else None)
    for key in ("beta", "resid", "fitted"):
        assert np.allclose(wide[key], exact[key], rtol=1e-9, atol=1e-12), key
    for key in ("XtXi", "Vr", "Vc"):
        assert np.allclose(wide[key], exact[key], rtol=1e-9, atol=1e-15), key
    assert wide["kappa"] == pytest.approx(exact["kappa"], rel=1e-9) and wide["G"] == exact["G"]
    collinear = [*X, X[1] * 2]
    assert fit_ols(collinear, y, n)["error"] == "collinear"


def test_fragility_on_the_wide_path(monkeypatch):
    """Leverage, the most influential unit and every refit's coefficients: the same both ways."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "perf"))
    from scale import SPEC, country

    from anora.stats import robust
    from anora.stats.design import cj_data
    ctx = country(1500, districts=60, states=9)
    d = cj_data(ctx, SPEC, "hex")
    out = {}
    for name, cap in (("exact", 10**6), ("wide", 0)):
        monkeypatch.setattr(linalg, "EXACT_K", cap)
        monkeypatch.setattr(robust, "EXACT_K", cap)
        F = fit_ols(d["X"], d["y"], d["n"], d["cl"])
        out[name] = robust.fragility(ctx, "hex", d, F, False, False)
    a, b = out["exact"], out["wide"]
    assert (a["lev"]["name"], a["top"]["name"]) == (b["lev"]["name"], b["top"]["name"])
    assert a["lev"]["h"] == pytest.approx(b["lev"]["h"], rel=1e-9) and a["top"]["D"] == pytest.approx(b["top"]["D"], rel=1e-9)
    assert np.allclose(a["top"]["fit"]["b"], b["top"]["fit"]["b"], rtol=1e-9, atol=1e-12)
