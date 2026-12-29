"""Ward's clusters of the units (anora.analysis.cluster): the partitions and pseudo-F against Stata 19's cluster
wardslinkage, cluster generate and cluster stop (stata_ward.json), and the view, route and blinding."""
import json
from pathlib import Path

import numpy as np
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_explore import built  # noqa: F401  (the module-scoped project)
from test_server_analysis import W

from anora.analysis import cluster as cl
from anora.analysis import explore as ex
from anora.analysis.context import project_context_for
from anora.server.app import create_app

REF = json.loads((Path(__file__).parent / "stata_ward.json").read_text())


def test_partitions_and_pseudo_f_match_stata():
    """The same units together at every k (Stata numbers clusters its own way: compared as a one-to-one map of
    labels), and the pseudo-F to 1e-12."""
    X = np.array(REF["X"])
    Z = (X - X.mean(axis=0)) / X.std(axis=0, ddof=1)
    parts = cl.ward(Z, range(2, 9))
    for k, stata in REF["groups"].items():
        g = parts[int(k)]
        assert len(set(zip(g, stata, strict=True))) == int(k) == len(set(g))
        assert (np.diff(np.bincount(g)[1:]) <= 0).all()            # numbered by size, largest first
    T = (Z * Z).sum()
    for k, f in REF["calinski"].items():
        Wk = cl.within(Z, parts[int(k)])
        assert (T - Wk) / (int(k) - 1) / (Wk / (len(Z) - int(k))) == pytest.approx(f, rel=1e-12)


def test_view_route_and_blinding(built, tmp_path):  # noqa: F811
    ctx = project_context_for(built)
    r = cl.clusters(ctx, sp.FINE_KEY, ["welfare", "lights", "n_shrines"])
    assert r["n"] + r["missing"] == len(ex.column(ctx, sp.FINE_KEY, "welfare", "none"))
    assert r["k"] == max(r["calinski"], key=lambda t: t["f"])["k"] and len(r["groups"]) == r["k"]
    assert sum(gr["n"] for gr in r["groups"]) == r["n"] == len(r["members"])
    X = np.array([[ex.column(ctx, sp.FINE_KEY, k, "none")[i] for k in ("welfare", "lights", "n_shrines")]
                  for i, u in enumerate(ctx.tables[sp.FINE_KEY].ids) if u in {m["id"] for m in r["members"]}])
    assert np.allclose(sum(gr["n"] * np.array(gr["means"]) for gr in r["groups"]) / r["n"], X.mean(axis=0))
    assert cl.clusters(ctx, sp.FINE_KEY, ["welfare", "lights"], k=3)["k"] == 3
    with pytest.raises(ex.ExploreError, match="name 2 to"):
        cl.clusters(ctx, sp.FINE_KEY, ["welfare"])
    with pytest.raises(ex.ExploreError, match="choose 2 to"):
        cl.clusters(ctx, sp.FINE_KEY, ["welfare", "lights"], k=9)
    url = f"/api/explore/clusters?unit={sp.FINE_KEY}&keys=lights,n_shrines"
    with TestClient(create_app(built, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        assert c.get(url).status_code == 200 and c.get(url + "&k=2").json()["k"] == 2
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        assert c.get(url + ",welfare").status_code == 403 and c.get(url).status_code == 200


def test_ties_at_the_cut_and_alike_clusters():
    """A 3 x 3 grid ties: the k the tree cannot be cut at are left out (Stata's cluster generate refuses them), ties
    is flagged, and clusters of identical units give no pseudo-F rather than ~1e16."""
    Z = np.array([[i, j] for i in range(3) for j in range(3)], dtype=float)
    parts = cl.ward(Z, range(2, 9))
    assert all(len(set(g)) == k for k, g in parts.items()) and len(parts) < 7 and cl.tied(Z)
    r = np.random.default_rng(0)
    assert not cl.tied(r.normal(size=(50, 3)))
    twins = np.repeat(r.normal(size=(3, 2)), 4, axis=0)
    g = cl.ward(twins, [3])[3]
    T = (twins - twins.mean(0)) ** 2
    assert cl.within(twins - twins.mean(0), g) <= 1e-12 * T.sum()


def test_too_many_units_and_a_constant(monkeypatch):
    """Over MAX_UNITS is refused before any distance is computed; a constant variable is named."""
    from types import SimpleNamespace
    rng = np.random.default_rng(0)
    vals = {"a": list(rng.normal(size=30)), "b": [1.0] * 30}
    ctx = SimpleNamespace(variables={"a": SimpleNamespace(label="A"), "b": SimpleNamespace(label="B")})
    monkeypatch.setattr(cl, "column", lambda ctx, unit, key, tf: vals[key])
    with pytest.raises(ex.ExploreError, match="B takes one value"):
        cl.clusters(ctx, "u", ["a", "b"])
    monkeypatch.setattr(cl, "MAX_UNITS", 20)
    with pytest.raises(ex.ExploreError, match="limited to 20"):
        cl.clusters(ctx, "u", ["a", "b"])


def test_skater_regions_are_contiguous(built, monkeypatch, tmp_path):  # noqa: F811
    """Every SKATER region is one connected piece of the contiguity graph, none below min_size; a map in pieces and an
    unknown method are refused; the route passes method and min_size."""
    from scipy.sparse.csgraph import connected_components

    from anora.spatial.moran import adjacency, neighbours
    ctx = project_context_for(built)
    keys = ["welfare", "lights", "n_shrines"]
    r = cl.clusters(ctx, sp.FINE_KEY, keys, k=4, method="skater", min_size=3)
    assert r["method"] == "skater" and len(r["groups"]) == 4 and min(g["n"] for g in r["groups"]) >= 3
    ids = ctx.tables[sp.FINE_KEY].ids
    ok = [ids.index(m["id"]) for m in r["members"]]
    A = adjacency(neighbours(ctx, {"weights": "contig"}, sp.FINE_KEY, ok)["nb"])
    for c in range(1, 5):
        mine = [i for i, m in enumerate(r["members"]) if m["cluster"] == c]
        assert connected_components(A[mine][:, mine], directed=False)[0] == 1
    with pytest.raises(ex.ExploreError, match="ward .clusters., skater"):
        cl.clusters(ctx, sp.FINE_KEY, keys, method="dbscan")
    with TestClient(create_app(built, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        url = f"/api/explore/clusters?unit={sp.FINE_KEY}&keys=lights,n_shrines&method=skater&min_size=2"
        assert c.get(url).json()["method"] == "skater"
    monkeypatch.setattr(cl, "neighbours", lambda *a: {"nb": [[1], [0]] + [[] for _ in range(len(ok) - 2)]})
    with pytest.raises(ex.ExploreError, match="separate pieces"):
        cl.clusters(ctx, sp.FINE_KEY, keys, method="skater")


def test_silhouettes_match_r():
    """Each k's average silhouette width and each cluster's, as R cluster's summary(silhouette(g, dist(Z))), to 1e-12;
    a cluster of one is 0."""
    R = json.loads((Path(__file__).parent / "r_silhouette.json").read_text())["widths"]
    X = np.array(REF["X"])
    Z = (X - X.mean(axis=0)) / X.std(axis=0, ddof=1)
    parts = cl.ward(Z, range(2, 9))
    for k, s in cl.silhouettes(Z, parts).items():
        got = [s.mean()] + [s[parts[k] == c].mean() for c in range(1, k + 1)]
        np.testing.assert_allclose(got, R[str(k)], rtol=0, atol=1e-12)
    assert cl.silhouettes(np.array([[0.0], [1.0], [5.0]]), {2: np.array([1, 1, 2])})[2][2] == 0.0


def test_medoids_match_r_pam(built, monkeypatch):  # noqa: F811
    """PAM's medoids and clusters as R cluster's pam(dist(Z), k) for k = 2 to 8 (clusters as a one-to-one map of
    labels); the view names each cluster's typical unit, one of its own; over MAX_MEDOIDS units it is refused."""
    R = json.loads((Path(__file__).parent / "r_pam.json").read_text())
    parts, centre = cl.medoids(np.array(R["Z"]), range(2, 9))
    for f in R["fits"]:
        k = f["k"]
        assert sorted(centre[k]) == f["med"] and len(set(zip(parts[k].tolist(), f["g"], strict=True))) == k
    ctx = project_context_for(built)
    r = cl.clusters(ctx, sp.FINE_KEY, ["welfare", "lights", "n_shrines"], k=3, method="medoids")
    for g in r["groups"]:
        assert any(m["id"] == g["medoid"]["id"] and m["cluster"] == g["cluster"] for m in r["members"])
    monkeypatch.setattr(cl, "MAX_MEDOIDS", 10)
    with pytest.raises(ex.ExploreError, match="limited to 10"):
        cl.clusters(ctx, sp.FINE_KEY, ["welfare", "lights"], method="medoids")


def test_medoids_with_fewer_distinct_rows_than_k():
    """Four distinct rows and k up to 5: equal medoids each keep a cluster (R's cstat), so none is empty."""
    Z = np.repeat(np.array([[0.0, 0.0], [0.0, 1.0], [1.0, 0.0], [1.0, 1.0]]), 3, axis=0)
    parts, centre = cl.medoids(Z, range(2, 6))
    assert all(sorted(set(parts[k].tolist())) == list(range(1, k + 1)) and len(centre[k]) == k for k in parts)


def test_kmeans_from_ward_matches_stata():
    """The same units together as Stata's cluster kmeans, start(group(ward)) at every k (stata_kmeans.json), and
    k-means never leaves more within-cluster variation than the Ward start it moves from."""
    X = np.array(REF["X"])
    Z = (X - X.mean(axis=0)) / X.std(axis=0, ddof=1)
    stata = json.loads((Path(__file__).parent / "stata_kmeans.json").read_text())["groups"]
    start = cl.ward(Z, range(2, 9))
    parts = cl.kmeans(Z, start)
    assert set(parts) == set(start) == set(range(2, 9))             # no k lost
    for k, g in parts.items():
        assert len(set(zip(g, stata[str(k)], strict=True))) == k == len(set(g))
        assert cl.within(Z, g) <= cl.within(Z, start[k]) and (g != start[k]).any()


def test_kmeans_view(built):  # noqa: F811
    """method="kmeans" through the view: a full partition at the chosen k, the method named, and each variable's sd
    over the units clustered (the profile chart's scale)."""
    r = cl.clusters(project_context_for(built), sp.FINE_KEY, ["welfare", "lights", "n_shrines"], k=3, method="kmeans")
    assert r["method"] == "kmeans" and r["k"] == len(r["groups"]) == 3 and sum(g["n"] for g in r["groups"]) == r["n"]
    ctx, ids = project_context_for(built), {m["id"] for m in r["members"]}
    X = np.array([[ex.column(ctx, sp.FINE_KEY, k, "none")[i] for k in ("welfare", "lights", "n_shrines")]
                  for i, u in enumerate(ctx.tables[sp.FINE_KEY].ids) if u in ids])
    assert np.allclose(r["sd"], X.std(axis=0, ddof=1))              # the profile chart's scale
