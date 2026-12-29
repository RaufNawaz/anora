"""How unequal one variable is across the units (anora.analysis.inequality): Gini, Theil T and L, CV, and the
Theil split within and between groups."""
from __future__ import annotations

import numpy as np
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_explore import built  # noqa: F401  (the module-scoped project)
from test_server_analysis import W

from anora.analysis import explore as ex
from anora.analysis import inequality as iq
from anora.analysis.context import project_context_for
from anora.server.app import create_app


def _brute(y):
    """Each measure from its textbook definition over equally weighted values (ineqdeco's)."""
    y = np.asarray(y, dtype=np.float64)
    mu = y.mean()
    return {"gini": np.abs(y[:, None] - y[None, :]).sum() / (2 * len(y) ** 2 * mu),
            "theil_t": np.mean(np.where(y > 0, y / mu * np.log(np.where(y > 0, y, 1) / mu), 0)),
            "theil_l": np.mean(np.log(mu / y)) if (y > 0).all() else None, "cv": y.std() / mu}


def test_measures_match_definitions_and_integer_weights_match_repeated_units():
    rng = np.random.default_rng(4)
    for y in (rng.lognormal(size=40), rng.integers(0, 6, size=30).astype(float)):  # the second with ties and 0s
        w = rng.integers(1, 5, size=len(y))
        got, want = iq.measures(y, w), _brute(np.repeat(y, w))
        for k in ("gini", "theil_t", "cv"):
            assert got[k] == pytest.approx(want[k], rel=1e-12), k
        assert (got["theil_l"] is None) == (want["theil_l"] is None)
        if want["theil_l"] is not None:
            assert got["theil_l"] == pytest.approx(want["theil_l"], rel=1e-12)
    assert iq.measures([5, 5, 5], [1, 2, 3])["gini"] == pytest.approx(0, abs=1e-15)
    assert iq.measures([0, 0, 0, 1], [1, 1, 1, 1])["gini"] == pytest.approx(0.75)   # one of n holds it all: (n-1)/n
    assert iq.measures([0.1] * 7, range(1, 8)) | {"n": 0, "mean": 0} == {"n": 0, "mean": 0, "gini": 0.0, "theil_t": 0.0,
                                                                         "theil_l": 0.0, "cv": 0.0}   # not +-1e-16
    assert iq.measures([0, 0], [1, 1])["gini"] is None                 # a group of 0s: only T (0) defined, no NaN
    big, small = iq.measures([1e200, 3e200, 7e200], [1, 2, 1]), iq.measures([1, 3, 7], [1, 2, 1])
    assert big["cv"] == pytest.approx(small["cv"]) and big["gini"] == pytest.approx(small["gini"])


@pytest.mark.parametrize("weighted", [False, True])
def test_lorenz_curve_gives_the_gini(weighted):
    """Every unit's point: the area under the straight segments gives measures()' Gini (ties and 0s included); the
    curve runs (0, 0) to (1, 1), never falls, and is thinned to the points asked for, ends kept."""
    r = np.random.default_rng(5)
    y = np.r_[r.lognormal(0, 1, 300), [0.0, 0.0, 2.0, 2.0, 2.0]]
    w = r.uniform(0.2, 4, len(y)) if weighted else np.ones(len(y))
    c = iq.lorenz(y, w, points=10_000)
    p, l = np.array([q["p"] for q in c]), np.array([q["l"] for q in c])
    assert len(c) == len(y) + 1 and (c[0], c[-1]) == ({"p": 0.0, "l": 0.0}, {"p": 1.0, "l": 1.0})
    assert (np.diff(p) > 0).all() and (np.diff(l) >= 0).all()
    assert 1 - (np.diff(p) * (l[1:] + l[:-1])).sum() == pytest.approx(iq.measures(y, w)["gini"], rel=1e-12)
    thin = iq.lorenz(y, w)
    assert len(thin) <= 201 and thin[-1] == c[-1] and all(q in c for q in thin)


def test_lorenz_thinned_by_weight_too():
    """Most of the weight in the top 100 of 10,000 ranks: the thinned curve still gives the Gini (rank alone drew
    one chord, its area a Gini of 0.009 beside 0.322)."""
    r = np.random.default_rng(1)
    y = np.sort(r.lognormal(0, 1, 10_000))
    w = np.ones(len(y))
    w[-100:] = 1e4
    c = iq.lorenz(y, w)
    p, l = np.array([q["p"] for q in c]), np.array([q["l"] for q in c])
    assert 1 - (np.diff(p) * (l[1:] + l[:-1])).sum() == pytest.approx(iq.measures(y, w)["gini"], abs=0.01)


def test_view_and_exact_theil_split(built):  # noqa: F811
    ctx = project_context_for(built)
    r = iq.inequality(ctx, sp.FINE_KEY, "n_shrines", "none", weight="population", group=sp.TOP_KEY)
    vals = ex.column(ctx, sp.FINE_KEY, "n_shrines", "none")
    assert r["n"] + r["missing"] == len(vals) and (r["theil_l"] is None) == (r["zeros"] > 0)
    g = r["groups"]
    assert len(g["rows"]) == 3 and sum(x["pop_share"] for x in g["rows"]) == pytest.approx(1)
    assert g["within_t"] + g["between_t"] == pytest.approx(g["total"]["theil_t"], rel=1e-12)
    if g["within_l"] is not None:
        assert g["within_l"] + g["between_l"] == pytest.approx(g["total"]["theil_l"], rel=1e-12)
    p = iq.inequality(ctx, sp.FINE_KEY, "population", group=sp.TOP_KEY)["groups"]   # no 0s: L splits too
    assert p["within_l"] + p["between_l"] == pytest.approx(p["total"]["theil_l"], rel=1e-12)
    with pytest.raises(ex.ExploreError, match="negative"):
        iq.inequality(ctx, sp.FINE_KEY, "lights")
    with pytest.raises(ex.ExploreError, match="no hex groups"):
        iq.inequality(ctx, sp.FINE_KEY, "population", group="hex")


def test_route_and_blinding(built, tmp_path):  # noqa: F811
    url = f"/api/explore/inequality?unit={sp.FINE_KEY}&x=population&group={sp.TOP_KEY}"
    with TestClient(create_app(built, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        r = c.get(url)
        assert r.status_code == 200 and r.json()["groups"]["rows"], r.text
        assert c.get(url + "&w=welfare").status_code != 403                  # not blinded yet
        assert c.get(f"/api/explore/inequality?unit={sp.FINE_KEY}&x=lights").status_code == 422
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        assert c.get(f"/api/explore/inequality?unit={sp.FINE_KEY}&x=welfare").status_code == 403
        assert c.get(url + "&w=welfare").status_code == 403                  # the weight is a variable too
        assert c.get(url).status_code == 200
