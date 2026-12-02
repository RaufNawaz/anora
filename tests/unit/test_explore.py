"""Exploration (anora.analysis.explore, GET /api/explore): one variable's summary and histogram, two variables'
pairs and correlations, transforms, unknown names refused, and a planned outcome withheld while blinded."""
from __future__ import annotations

import math
import shutil

import numpy as np
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make

from anora.analysis import explore as ex
from anora.analysis import prereg as pr
from anora.analysis.context import project_context_for
from anora.server.app import create_app


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("explore"))


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    return r


def test_one_variable(built):
    ctx = project_context_for(built)
    r = ex.explore(ctx, sp.FINE_KEY, "welfare")
    vals = [v for v in ctx.tables[sp.FINE_KEY].columns["welfare"] if v is not None]
    assert r["x"]["n"] == len(vals) and r["x"]["mean"] == pytest.approx(np.mean(vals))
    assert r["x"]["median"] == pytest.approx(np.median(vals)) and sum(b["n"] for b in r["x"]["bins"]) == len(vals)
    assert "pairs" not in r and "no p-value" in r["note"]


def test_two_variables_and_transforms(built):
    ctx = project_context_for(built)
    r = ex.explore(ctx, sp.FINE_KEY, "n_shrines", "log1p", "welfare")
    px = np.array([p["x"] for p in r["pairs"]])
    py = np.array([p["y"] for p in r["pairs"]])
    raw = dict(zip(ctx.tables[sp.FINE_KEY].ids, ctx.tables[sp.FINE_KEY].columns["n_shrines"], strict=True))
    assert all(p["x"] == pytest.approx(math.log1p(raw[p["id"]])) for p in r["pairs"])
    assert r["r"] == pytest.approx(np.corrcoef(px, py)[0, 1]) and -1 <= r["rho"] <= 1 and r["n_pairs"] == len(px)
    z = ex.explore(ctx, sp.FINE_KEY, "welfare", "z")["x"]
    assert z["mean"] == pytest.approx(0, abs=1e-12) and z["sd"] == pytest.approx(1)


def test_refusals(built):
    ctx = project_context_for(built)
    for args, msg in (((sp.FINE_KEY, "nope"), "no variable"), (("nowhere", "welfare"), "no unit"),
                      ((sp.FINE_KEY, "welfare", "cube"), "no transform")):
        with pytest.raises(ex.ExploreError, match=msg):
            ex.explore(ctx, *args)


def test_server_and_blinding(root, tmp_path):
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        ok = c.get(f"/api/explore?unit={sp.FINE_KEY}&x=n_shrines&y=welfare")
        assert ok.status_code == 200 and ok.json()["n_pairs"] > 0
        assert c.get(f"/api/explore?unit={sp.FINE_KEY}&x=nope").status_code == 422
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}]}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        assert c.get(f"/api/explore?unit={sp.FINE_KEY}&x=n_shrines&y=welfare").status_code == 403
        assert c.get(f"/api/explore?unit={sp.FINE_KEY}&x=n_shrines").status_code == 200
        assert c.get(f"/api/lisa?unit={sp.FINE_KEY}&x=welfare").status_code == 403
        assert c.get(f"/api/explore/correlations?unit={sp.FINE_KEY}&keys=lights,welfare").status_code == 403
        ok = c.get(f"/api/explore/correlations?unit={sp.FINE_KEY}&keys=lights,n_shrines")
        assert ok.status_code == 200 and ok.json()["r"][0][0] == pytest.approx(1.0), ok.text
        assert c.get(f"/api/explore/describe?unit={sp.FINE_KEY}&keys=lights,welfare").status_code == 403
        assert c.get(f"/api/explore/describe?unit={sp.FINE_KEY}&keys=composite").status_code == 403
        d = c.get(f"/api/explore/describe?unit={sp.FINE_KEY}&keys=lights,n_shrines").json()
        assert [r["key"] for r in d["rows"]] == ["lights", "n_shrines"] and "bins" not in d["rows"][0]
        assert c.get(f"/api/explore?unit={sp.FINE_KEY}&x=n_shrines&y=lights&c=welfare:z").status_code == 403
        r = c.get(f"/api/explore?unit={sp.FINE_KEY}&x=n_shrines&tfx=log1p&y=lights&c=population")
        assert r.status_code == 200 and r.json()["binned_controls"][0]["key"] == "population", r.text
        r = c.get(f"/api/lisa?unit={sp.FINE_KEY}&x=n_shrines&tf=log1p&perms=199")
        assert r.status_code == 200 and sum(r.json()["counts"].values()) == r.json()["n"]
        assert c.get(f"/api/lisa?unit={sp.FINE_KEY}&x=n_shrines&adjust=holm").status_code == 422
        assert pr.state(root)["blinded"] == ["welfare"]


def test_lisa(built):
    ctx = project_context_for(built)
    r = ex.lisa(ctx, sp.FINE_KEY, "welfare", perms=199, seed=3)
    vals = [v for v in ctx.tables[sp.FINE_KEY].columns["welfare"] if v is not None]
    assert r["n"] == len(vals) and len(r["rows"]) == len(vals) and "not why" in r["note"]
    z = np.array(vals) - np.mean(vals)
    row = next(x for x in r["rows"] if x["cluster"] != "isolate")
    zi = row["value"] - np.mean(vals)
    assert row["I"] == pytest.approx(zi * row["lag"] / (z @ z / len(z)), rel=1e-12)
    assert ex.lisa(ctx, sp.FINE_KEY, "welfare", perms=199, seed=3) == r
    zs = np.array([x["value"] for x in r["rows"] if x["lag"] is not None]) - np.mean(vals)
    lags = np.array([x["lag"] for x in r["rows"] if x["lag"] is not None])
    assert r["global_I"] == pytest.approx(len(vals) / len(zs) * (zs @ lags) / (z @ z), rel=1e-12)
    assert ex.lisa(ctx, sp.FINE_KEY, "welfare", weights="knn", k=4, perms=199)["w"] == "4 nearest centroids"
    for kw, msg in (({"adjust": "holm"}, "no adjustment"), ({"weights": "queen"}, "no weights"),
                    ({"perms": 5}, "perms"), ({"alpha": 2.0}, "alpha")):
        with pytest.raises(ex.ExploreError, match=msg):
            ex.lisa(ctx, sp.FINE_KEY, "welfare", **kw)



def test_lisa_refuses_a_run_of_minutes(built, monkeypatch):
    monkeypatch.setattr(ex, "MAX_DRAWS", 36 * 500)
    with pytest.raises(ex.ExploreError, match="at most 500 permutations"):
        ex.lisa(project_context_for(built), sp.FINE_KEY, "welfare", perms=999)


def test_hot_spots(built):
    ctx = project_context_for(built)
    g = ex.lisa(ctx, sp.FINE_KEY, "welfare", stat="gi")
    assert g["stat"] == "gi" and set(g["counts"]) == {"hot", "cold", "ns", "isolate"} and "perms" not in g
    assert sum(g["counts"].values()) == g["n"] and all("z" in r for r in g["rows"])
    with pytest.raises(ex.ExploreError, match="no statistic"):
        ex.lisa(ctx, sp.FINE_KEY, "welfare", stat="geary")


def test_binned_scatter_and_its_covariate_adjustment():
    rng = np.random.default_rng(0)
    n = 2000
    w = rng.normal(size=n)
    x = w + rng.normal(size=n)
    y = x + 2 * w + rng.normal(size=n)                   # the slope on x, w held fixed, is 1
    raw = ex.binned(x, y)
    assert len(raw) == 20 and sum(b["n"] for b in raw) == n
    first = raw[0]
    inb = (x >= first["lo"]) & (x < first["hi"])
    assert first["y"] == pytest.approx(y[inb].mean()) and first["n"] == inb.sum()
    slope = lambda bins: np.polyfit([b["x"] for b in bins], [b["y"] for b in bins], 1)[0]
    adj = ex.binned(x, y, w[:, None])
    assert slope(raw) == pytest.approx(2.0, abs=0.2) and slope(adj) == pytest.approx(1.0, abs=0.15)
    D = np.array([[(x[i] >= b["lo"]) and (x[i] < b["hi"] or k == len(adj) - 1) for k, b in enumerate(adj)]
                  for i in range(n)], dtype=float)
    coef = np.linalg.lstsq(np.hstack([D, w[:, None]]), y, rcond=None)[0]
    assert [b["y"] for b in adj] == pytest.approx(list(coef[:-1] + w.mean() * coef[-1]))
    assert ex.binned(np.ones(10), np.arange(10.0)) == []


def test_explore_carries_the_binned_scatter(built):
    ctx = project_context_for(built)
    r = ex.explore(ctx, sp.FINE_KEY, "n_shrines", "log1p", "welfare", c=[("lights", "none")])
    assert r["binned"] and r["binned_controls"][0]["key"] == "lights" and r["binned_n"] <= r["n_pairs"]
    assert "binned" not in ex.explore(ctx, sp.FINE_KEY, "welfare")


def test_describe_matches_one_variable(built):
    ctx = project_context_for(built)
    d = ex.describe(ctx, sp.FINE_KEY, ["welfare", "lights", "welfare"])
    one = ex.explore(ctx, sp.FINE_KEY, "welfare")["x"]
    assert len(d["rows"]) == 2 and d["rows"][0] == {"key": "welfare", "label": d["rows"][0]["label"],
                                                    **{k: v for k, v in one.items() if k not in ("bins", "tf")}}
    with pytest.raises(ex.ExploreError, match="name 1 to"):
        ex.describe(ctx, sp.FINE_KEY, [])


def test_correlation_matrix(built):
    ctx = project_context_for(built)
    m = ex.correlations(ctx, sp.FINE_KEY, ["welfare", "lights", "n_shrines", "lights"])
    assert m["keys"] == ["welfare", "lights", "n_shrines"] and m["r"][0][0] == pytest.approx(1.0)
    pair = ex.explore(ctx, sp.FINE_KEY, "welfare", "none", "lights")
    assert m["r"][0][1] == m["r"][1][0] == pytest.approx(pair["r"]) and m["n"][0][1] == pair["n_pairs"]
    with pytest.raises(ex.ExploreError, match="name 2 to"):
        ex.correlations(ctx, sp.FINE_KEY, ["welfare"])
