"""How unevenly two counts are spread over the units (anora.analysis.segregation): each index against an independent
form of its definition, the two extremes, and the view, route and blinding on the synthetic project."""
import numpy as np
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_explore import built  # noqa: F401  (the module-scoped project)
from test_server_analysis import W

from anora.analysis import explore as ex
from anora.analysis import segregation as sg
from anora.analysis.context import project_context_for
from anora.server.app import create_app


def test_indices_match_other_forms():
    """D as sum t |p - P| / (2 T P (1 - P)); H as the mutual information of group and unit over the entropy of
    group (Theil and Finizza 1971); isolation and exposure summing to 1; units holding no one ignored."""
    rng = np.random.default_rng(9)
    t = rng.integers(50, 2000, 60)
    a = rng.binomial(t, rng.beta(2, 5, 60)).astype(float)
    b = t - a
    a[3], b[5], a[7], b[7] = 0, 0, 0, 0
    r = sg.indices(a, b)
    t = a + b
    T, P = t.sum(), a.sum() / t.sum()
    p = np.divide(a, t, out=np.zeros_like(a), where=t > 0)
    assert r["d"] == pytest.approx((t * np.abs(p - P)).sum() / (2 * T * P * (1 - P)), rel=1e-13)
    J = np.column_stack([a, b])[t > 0] / T                               # the joint distribution of unit and group
    mi = (J * np.log(np.where(J > 0, J, 1) / (J.sum(axis=1, keepdims=True) * J.sum(axis=0)))).sum()
    assert r["h"] == pytest.approx(mi / -(P * np.log(P) + (1 - P) * np.log(1 - P)), rel=1e-12)
    assert r["isolation_a"] + r["exposure_ab"] == pytest.approx(1) and r["units"] == 59
    assert r["isolation_b"] + r["exposure_ba"] == pytest.approx(1)
    even, apart = sg.indices([10, 20, 30], [20, 40, 60]), sg.indices([5, 0], [0, 7])
    assert even["d"] == 0.0 and even["h"] == 0.0                     # exactly, not +-1e-16
    big, small = sg.indices([3e300, 1e300, 2e300], [1e300, 2e300, 2e300]), sg.indices([3, 1, 2], [1, 2, 2])
    assert big["d"] == pytest.approx(small["d"]) and big["h"] == pytest.approx(small["h"]) and big["total_a"] == 6e300
    assert (apart["d"], apart["h"], apart["isolation_a"]) == (1.0, pytest.approx(1.0), 1.0)
    assert sg.indices([0, 0], [3, 4]) is None


def test_view_route_and_blinding(built, tmp_path):  # noqa: F811
    ctx = project_context_for(built)
    r = sg.segregation(ctx, sp.FINE_KEY, "n_shrines", "population", sp.TOP_KEY)   # not a meaningful pair: plumbing only
    assert r["n"] + r["missing"] + r["empty"] == len(ex.column(ctx, sp.FINE_KEY, "population", "none"))
    assert 0 <= r["d"] <= 1 and len(r["groups"]["rows"]) + r["groups"]["without"] == 3
    with pytest.raises(ex.ExploreError, match="negative"):
        sg.segregation(ctx, sp.FINE_KEY, "lights", "population")
    with pytest.raises(ex.ExploreError, match="two different"):
        sg.segregation(ctx, sp.FINE_KEY, "population", "population")
    url = f"/api/explore/segregation?unit={sp.FINE_KEY}&a=n_shrines&b=population"
    with TestClient(create_app(built, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        assert c.get(url).status_code == 200
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        assert c.get(url).status_code == 200
        assert c.get(f"/api/explore/segregation?unit={sp.FINE_KEY}&a=welfare&b=population").status_code == 403
        assert c.get(f"/api/explore/segregation?unit={sp.FINE_KEY}&a=population&b=welfare").status_code == 403
