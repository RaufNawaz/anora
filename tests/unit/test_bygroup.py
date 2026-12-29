"""x summarised within each province (anora.analysis.bygroup)."""
from __future__ import annotations

import numpy as np
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_explore import built  # noqa: F401  (the module-scoped project)
from test_server_analysis import W

from anora.analysis import bygroup as bg
from anora.analysis import explore as ex
from anora.analysis.context import project_context_for
from anora.server.app import create_app


def test_summary_within_each_group(built):  # noqa: F811
    ctx = project_context_for(built)
    r = bg.by_group(ctx, sp.FINE_KEY, "welfare", "none", sp.TOP_KEY)
    vals = ex.column(ctx, sp.FINE_KEY, "welfare", "none")
    ids = ctx.group_of(sp.TOP_KEY, sp.FINE_KEY)
    assert len(r["rows"]) == len({g for g in ids if g}) and r["n"] + r["no_group"] == sum(v is not None for v in vals)
    for row in r["rows"]:
        a = np.array([v for v, g in zip(vals, ids, strict=True) if g == row["id"] and v is not None])
        assert row["n"] == len(a) and row["mean"] == pytest.approx(a.mean()) and row["sd"] == pytest.approx(a.std(ddof=1))
        assert row["median"] == pytest.approx(np.median(a)) and row["name"] != row["id"]
    assert [x["name"] for x in r["rows"]] == sorted(x["name"] for x in r["rows"])
    with pytest.raises(ex.ExploreError, match="no hex groups"):
        bg.by_group(ctx, sp.FINE_KEY, "welfare", "none", "hex")


def test_route_and_blinding(built, tmp_path):  # noqa: F811
    with TestClient(create_app(built, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        r = c.get(f"/api/explore/bygroup?unit={sp.FINE_KEY}&x=welfare&group={sp.TOP_KEY}")
        assert r.status_code == 200 and r.json()["rows"], r.text
        assert c.get(f"/api/explore/bygroup?unit={sp.FINE_KEY}&x=welfare&group=nope").status_code == 422
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        assert c.get(f"/api/explore/bygroup?unit={sp.FINE_KEY}&x=welfare&group={sp.TOP_KEY}").status_code == 403
