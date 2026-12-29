"""How well variables hang together as one index (anora.analysis.scale): Cronbach's alpha and the principal components, against
Stata 19's alpha, asis item / std and pca (stata_scale.json), and the view on the synthetic project."""
import json
from pathlib import Path

import numpy as np
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_explore import built  # noqa: F401  (the module-scoped project)
from test_server_analysis import W

from anora.analysis import explore as ex
from anora.analysis import scale as sc
from anora.analysis.context import project_context_for
from anora.server.app import create_app

REF = json.loads((Path(__file__).parent / "stata_scale.json").read_text())


def test_stats_match_stata():
    """alpha, the standardized alpha, the mean correlation, each alpha without an item, the eigenvalues and loadings
    (unit eigenvectors, the same signs here) to 1e-12; the item-rest correlations to 1e-7 (Stata keeps them in floats)."""
    r = sc.stats(np.array(REF["X"]))
    assert (r["alpha"], r["alpha_std"], r["mean_r"]) == (pytest.approx(REF["alpha"], abs=1e-12),
                                                         pytest.approx(REF["alpha_std"], abs=1e-12), pytest.approx(REF["rho"], abs=1e-12))
    assert np.allclose([i["alpha_without"] for i in r["items"]], REF["alpha_without"], atol=1e-12)
    assert np.allclose([i["rest_r"] for i in r["items"]], REF["rest_r"], atol=1e-7)
    assert np.allclose(r["pca"]["eigenvalues"], REF["eigenvalues"], atol=1e-12)
    assert np.allclose(r["pca"]["loadings"], REF["loadings"], atol=1e-12)
    assert r["pca"]["cumulative"][-1] == pytest.approx(1)


def test_view_route_and_blinding(built, tmp_path):  # noqa: F811
    ctx = project_context_for(built)
    r = sc.scale(ctx, sp.FINE_KEY, ["welfare", "lights", "n_shrines"])
    assert r["n"] + r["missing"] == len(ex.column(ctx, sp.FINE_KEY, "welfare", "none")) and len(r["items"]) == 3
    assert [i["key"] for i in r["items"]] == ["welfare", "lights", "n_shrines"]
    with pytest.raises(ex.ExploreError, match="name 2 to"):
        sc.scale(ctx, sp.FINE_KEY, ["welfare"])
    url = f"/api/explore/scale?unit={sp.FINE_KEY}&keys=lights,n_shrines"
    with TestClient(create_app(built, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        assert c.get(url).status_code == 200
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        assert c.get(url + ",welfare").status_code == 403 and c.get(url).status_code == 200


def test_alpha_below_zero_and_shares():
    """alpha below 0 is None (Stata's '.'); with exact rest sums the item-rest r of a constant rest is None, not
    rounding noise."""
    rng = np.random.default_rng(2)
    u = rng.uniform(size=50)
    neg = sc.stats(np.column_stack([u, -u + 0.1 * rng.normal(size=50), rng.normal(size=50)]))
    assert neg["alpha"] is None and neg["alpha_std"] is None
    pc = rng.integers(0, 101, 40).astype(float)
    r = sc.stats(np.column_stack([pc, 100 - pc, rng.normal(size=40)]))
    assert r["items"][2]["rest_r"] is None
