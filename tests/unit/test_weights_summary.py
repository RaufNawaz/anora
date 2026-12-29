"""The neighbour summary (anora.analysis.weights): counts as R spdep's summary.nb and n.comp.nb give them on the
synthetic project's levels (checked by hand once: 220 links, 3 to 8, one piece at the fine level; k = 6 nearest
asymmetric), islands and pieces on a hand-made graph, and the route answering while the plan blinds."""
from types import SimpleNamespace

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_explore import built  # noqa: F401  (the module-scoped project)
from test_server_analysis import W

from anora.analysis import weights as wt
from anora.analysis.context import project_context_for
from anora.analysis.explore import ExploreError
from anora.server.app import create_app


def test_levels_match_spdep(built):  # noqa: F811
    ctx = project_context_for(built)
    r = wt.summary(ctx, sp.FINE_KEY)
    assert (r["links"], r["min"], r["max"], r["components"], r["largest"], r["asymmetric"]) == (220, 3, 8, 1, 36, 0)
    assert r["mean"] == pytest.approx(220 / 36) and sum(h["units"] for h in r["histogram"]) == r["n"] == 36
    k = wt.summary(ctx, sp.FINE_KEY, "knn", 6)
    assert (k["links"], k["min"], k["max"], k["components"]) == (216, 6, 6, 1) and k["asymmetric"] > 0
    with pytest.raises(ExploreError, match="six adjacent"):
        wt.summary(ctx, "hex", "knn")


def test_islands_and_pieces(monkeypatch):
    """Two pieces (0-1-2 and 3-4) and an island (5): three components, the largest 3, the island listed."""
    nb = [[1], [0, 2], [1], [4], [3], []]
    ctx = SimpleNamespace(tables={"u": SimpleNamespace(ids=list("abcdef"), names=list("ABCDEF"))}, unitn={})
    monkeypatch.setattr(wt, "neighbours", lambda *a: {"nb": nb, "w": "contiguity"})
    r = wt.summary(ctx, "u")
    assert (r["components"], r["largest"], r["min"], r["max"], r["links"]) == (3, 3, 0, 2, 6)
    assert r["islands"] == [{"id": "f", "name": "F"}] and r["most"][0] == {"id": "b", "name": "B", "neighbours": 2}
    assert r["histogram"] == [{"neighbours": 0, "units": 1}, {"neighbours": 1, "units": 4}, {"neighbours": 2, "units": 1}]


def test_route_answers_while_blinded(built, tmp_path):  # noqa: F811
    with TestClient(create_app(built, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        assert c.get(f"/api/explore/weights?unit={sp.FINE_KEY}&weights=knn&k=4").json()["links"] == 36 * 4
        assert c.get(f"/api/explore/weights?unit={sp.FINE_KEY}&weights=rook").status_code == 422


def test_k_below_one_refused(built):  # noqa: F811
    with pytest.raises(ExploreError, match="one or more"):
        wt.summary(project_context_for(built), sp.FINE_KEY, "knn", 0)


def test_knn_never_lists_itself():
    """A degenerate polygon's infinite centroid: every unit still lists k others and never itself."""
    from anora.spatial.moran import neighbours
    C = {"a": (0.0, 0.0), "b": (1.0, 0.0), "c": (float("inf"), 0.0), "d": (0.0, 1.0)}
    ctx = SimpleNamespace(geometry={"u": SimpleNamespace(centroids=C)}, knn_mean_lat=False)
    nb = neighbours(ctx, {"weights": "knn", "k": 3}, "u", list(C))["nb"]
    assert all(i not in x and len(x) == 3 for i, x in enumerate(nb))


def test_distance_band(built):  # noqa: F811
    """Within d km by haversine (as GWR's distances); by default the least band with no unit alone; the summary and
    the local statistics take it; hexagons keep their ring."""
    import numpy as np

    from anora.analysis import explore as ex
    from anora.spatial.moran import distance_band
    from anora.stats.gwr import distances
    r = np.random.default_rng(0)
    C = np.c_[r.uniform(60, 78, 200), r.uniform(23, 37, 200)]
    D = distances(C[:, 0], C[:, 1])
    np.fill_diagonal(D, np.inf)
    b = distance_band(C)
    assert b["d"] == pytest.approx(D.min(axis=1).max(), rel=1e-12) and min(map(len, b["nb"])) == 1
    assert distance_band(C, 80.0)["nb"] == [np.flatnonzero(D[i] <= 80).tolist() for i in range(200)]
    ctx = project_context_for(built)
    s = wt.summary(ctx, sp.FINE_KEY, "dist")
    assert s["islands"] == [] and s["w"].startswith("centroids within")
    assert ex.lisa(ctx, sp.FINE_KEY, "lights", weights="dist", perms=99)["w"] == s["w"]
    with pytest.raises(ExploreError, match="boundary level"):
        wt.summary(ctx, "hex", "dist")


def test_distance_band_limits():
    """A centroid that is not finite is an island; a band that would give over MAX_BAND neighbours each is refused;
    a band under 1 km is said in metres."""
    import numpy as np

    from anora.spatial.moran import MAX_BAND, distance_band
    C = [(70.0, 30.0), (70.001, 30.0), (float("nan"), 30.0), (70.0, 30.001)]
    b = distance_band(C)
    assert b["nb"][2] == [] and all(2 not in x and x for i, x in enumerate(b["nb"]) if i != 2) and b["w"].endswith(" m")
    r = np.random.default_rng(1)
    dense = np.r_[np.c_[r.uniform(70, 71, 400), r.uniform(30, 31, 400)], [[80.0, 30.0]]]   # one unit far off
    with pytest.raises(ValueError, match="neighbours each"):
        distance_band(dense)
    assert len(distance_band(dense, 5.0)["nb"]) == 401 and MAX_BAND == 100
