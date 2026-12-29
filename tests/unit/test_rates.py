"""Rates of a count per population, raw and smoothed (anora.analysis.rates), against R spdep 1.4.3's EBest,
EBlocal (geoda = TRUE) and probmap on a 10 x 10 queen grid with an island (spdep_rates.json), and the view, route and
blinding on the synthetic project."""
import json
from pathlib import Path

import numpy as np
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_explore import built  # noqa: F401  (the module-scoped project)
from test_server_analysis import W

from anora.analysis import rates as rt
from anora.analysis.context import project_context_for
from anora.analysis.explore import ExploreError
from anora.server.app import create_app

R = json.loads((Path(__file__).parent / "spdep_rates.json").read_text(encoding="utf-8"))


def test_smoothing_matches_spdep():
    s = rt.smooth(R["n"], R["x"], R["nb"])
    for ours, theirs in (("raw", "raw"), ("eb", "eb"), ("local", "local"), ("spatial", "spatial"), ("expected", "expected")):
        np.testing.assert_allclose(s[ours], R[theirs], rtol=1e-12, atol=0)
    np.testing.assert_allclose(100 * s["excess"], R["relrisk"], rtol=1e-12)
    assert s["a"] == pytest.approx(R["a"], rel=1e-12) and s["b"] == pytest.approx(R["b"], rel=1e-12)


def test_no_events_nearby_stays_at_zero():
    """A neighbourhood with no events: its reference rate is 0, and so is the local EB rate (spdep gives NaN)."""
    s = rt.smooth([0, 0, 5], [10, 20, 30], [[1], [0], []])
    assert s["local"][:2].tolist() == [0.0, 0.0] and s["local"][2] == pytest.approx(5 / 30)


def test_view_route_and_blinding(built, tmp_path):  # noqa: F811
    ctx = project_context_for(built)
    r = rt.rates(ctx, sp.FINE_KEY, "n_shrines", "population")
    assert r["n"] + r["missing"] == len(ctx.tables[sp.FINE_KEY].ids) and len(r["rows"]) == r["n"]
    ev = sum(x["events"] for x in r["rows"])
    assert sum(x["expected"] for x in r["rows"]) == pytest.approx(ev)    # the expected counts add up to the events
    for kw, msg in (({"x": "welfare"}, "not a count"), ({"per": "lights"}, "not a population")):
        with pytest.raises(ExploreError, match=msg):
            rt.rates(ctx, sp.FINE_KEY, kw.get("x", "n_shrines"), kw.get("per", "population"))
    url = f"/api/explore/rates?unit={sp.FINE_KEY}&x=n_shrines&per=population"
    with TestClient(create_app(built, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        assert c.get(url).status_code == 200 and c.get(url + "&weights=knn&k=4").json()["w"].startswith("4")
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        assert c.get(f"/api/explore/rates?unit={sp.FINE_KEY}&x=n_shrines&per=welfare").status_code == 403
