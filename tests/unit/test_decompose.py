"""The Oaxaca-Blinder split of a gap between two sets of units (anora.analysis.decompose): against Stata 19's regress
within each set and pooled (stata_oaxaca.json), the parts adding to the gap, and the view, route and blinding."""
import json
from pathlib import Path

import numpy as np
import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_explore import built  # noqa: F401  (the module-scoped project)
from test_server_analysis import W

from anora.analysis import decompose as dc
from anora.analysis import explore as ex
from anora.analysis.context import project_context_for
from anora.server.app import create_app

REF = json.loads((Path(__file__).parent / "stata_oaxaca.json").read_text())


def test_split_matches_stata():
    r = dc.split(np.array(REF["y"]), np.array(REF["g"]), np.array(REF["X"]))
    got = [r["gap"], r["twofold"]["levels"], r["twofold"]["coefficients"], r["threefold"]["levels"],
           r["threefold"]["coefficients"], r["threefold"]["interaction"]]
    assert np.allclose(got, [REF[k] for k in ("gap", "expl", "unex", "endow", "coef", "inter")], rtol=1e-12, atol=1e-14)
    assert np.allclose(r["twofold"]["by"], REF["ex_by"], rtol=1e-12) and np.allclose(r["threefold"]["by"], REF["en_by"], rtol=1e-12)
    assert r["twofold"]["levels"] + r["twofold"]["coefficients"] == pytest.approx(r["gap"], rel=1e-12)
    t = r["threefold"]
    assert t["levels"] + t["coefficients"] + t["interaction"] == pytest.approx(r["gap"], rel=1e-12)


def test_an_offset_is_not_collinear():
    """x = 1e8 + noise fits (Stata's regress does), and every part is unchanged by the offset."""
    X, y, g = np.array(REF["X"]), np.array(REF["y"]), np.array(REF["g"])
    a, b = dc.split(y, g, X), dc.split(y, g, X + 1e8)
    assert np.allclose([a["gap"], a["twofold"]["levels"], a["threefold"]["interaction"]],
                       [b["gap"], b["twofold"]["levels"], b["threefold"]["interaction"]], rtol=1e-9)


def test_view_route_and_blinding(built, tmp_path):  # noqa: F811
    ctx = project_context_for(built)
    lights = ex.column(ctx, sp.FINE_KEY, "lights", "none")
    cut = float(np.median([v for v in lights if v is not None]))
    ctx.tables[sp.FINE_KEY].columns["above"] = [None if v is None else float(v > cut) for v in lights]
    ctx.variables["above"] = ctx.variables["lights"]
    r = dc.oaxaca(ctx, sp.FINE_KEY, "welfare", "none", "above", [{"key": "n_shrines", "tf": "log1p"}])
    assert r["n_a"] + r["n_b"] + r["missing"] == len(lights) and r["x"][0]["label"].startswith("log(1 + ")
    assert r["twofold"]["levels"] + r["twofold"]["coefficients"] == pytest.approx(r["gap"])
    with pytest.raises(ex.ExploreError, match="must be 0 or 1"):
        dc.oaxaca(ctx, sp.FINE_KEY, "welfare", "none", "lights", [{"key": "n_shrines"}])
    with pytest.raises(ex.ExploreError, match="must all differ"):
        dc.oaxaca(ctx, sp.FINE_KEY, "welfare", "none", "above", [{"key": "welfare"}])
    url = f"/api/explore/oaxaca?unit={sp.FINE_KEY}&y=lights&by=lights&x=n_shrines"
    with TestClient(create_app(built, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        assert c.get(url).status_code == 422                               # y and by the same: asked and refused
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        for q in ("y=welfare&by=lights&x=n_shrines", "y=lights&by=welfare&x=n_shrines", "y=lights&by=n_shrines&x=n_shrines,welfare:z"):
            assert c.get(f"/api/explore/oaxaca?unit={sp.FINE_KEY}&{q}").status_code == 403
        assert c.get(url).status_code == 422
