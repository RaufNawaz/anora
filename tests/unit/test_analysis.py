"""anora.analysis on a made-up project: the Context from the frame and layers, and the log."""
import json
import math

import pandas as pd
import pytest
import synthetic_project as sp

from anora.analysis import data_id, log_bh, read_log, run_and_log
from anora.analysis.context import load_layers, project_context_for
from anora.analysis.log import LOG, append
from anora.spatial.moran import neighbours
from anora.stats.curve import curve_specs
from anora.stats.run import valid_spec


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    r = tmp_path_factory.mktemp("analysis")
    sp.build(r)
    return r


def test_context_shape(root):
    ctx = project_context_for(root)
    assert ctx.units == ["hex", sp.FINE_KEY, sp.TOP_KEY]
    assert ctx.unit1[sp.TOP_KEY] == sp.TOP and ctx.unitn[sp.FINE_KEY] == "first-level administrative subdivisions of the country"
    assert ctx.groups == {sp.TOP_KEY: ["hex", sp.FINE_KEY], sp.FINE_KEY: ["hex"]}
    assert ctx.top_group == sp.TOP_KEY and ctx.code_header == "Anora" and ctx.fragility_rule == "share"
    fine = ctx.tables[sp.FINE_KEY]
    assert len(fine) == 36 and fine.ids[0] == "D00"
    assert ctx.group_of(sp.TOP_KEY, sp.FINE_KEY)[:13] == ["P0"] * 12 + ["P1"]
    # a square has 8 neighbours inside the block (edges and corners)
    assert ctx.geometry[sp.FINE_KEY].contiguity[7] == [0, 1, 2, 6, 8, 12, 13, 14]
    lon, lat = ctx.geometry[sp.FINE_KEY].centroids[0]
    assert (lon, lat) == pytest.approx((60.5, 40.5))
    # hexagons: the crosswalk gives each cell its units
    hx = ctx.tables["hex"]
    assert len(hx) > 0 and len(ctx.geometry["hex"].centroids) == len(hx)
    fine_of = ctx.group_of(sp.FINE_KEY, "hex")
    top_of = ctx.group_of(sp.TOP_KEY, "hex")
    for f, t in zip(fine_of, top_of):
        assert t == f"P{int(f[1]) // 2}"


def test_variables_from_the_codebook(root):
    ctx = project_context_for(root)
    v = ctx.variables
    assert v["n_shrines"].label == "Shrines (count)" and v["n_shrines"].count is True and v["n_shrines"].good is None
    assert v["welfare"].good is True and v["welfare"].count is False and v["welfare"].group == "welfare"
    assert v["lights"].label == "Night lights" and v["lights"].good is None
    assert v["cases"].count is True and v["cases"].units == [sp.FINE_KEY]   # a "value" column takes the layer key
    assert v["population"].units == [sp.FINE_KEY, sp.TOP_KEY]
    assert ctx.expo == ["population"]
    layers, codebook = load_layers(root)
    assert set(layers) == {"shrines", "welfare", "census", "cases"} and codebook["population"]["year"] == "2023"
    assert layers["shrines"].attrs["level"] == 2 and "level" not in layers["census"].attrs


def test_a_layer_joins_only_its_own_level(tmp_path):
    """Unit ids are unique within a level only: a layer matched at one level never reaches another."""
    sp.build(tmp_path)
    p = tmp_path / "build" / "layers" / "shrines.parquet"
    df = pd.read_parquet(p)
    df.loc[0, "unit_id"] = "P0"            # a level-2 layer naming a level-1 id: not joined there
    df.to_parquet(p, index=False)
    ctx = project_context_for(tmp_path)
    assert ctx.variables["n_shrines"].units == [sp.FINE_KEY]
    assert ctx.tables[sp.FINE_KEY].columns["n_shrines"][0] is None


def test_poisson_needs_a_count_from_the_codebook(root):
    ctx = project_context_for(root)
    ok = sp.spec(model="poisson", se="robust", y={"key": "cases", "tf": "none"}, exposure="population")
    assert valid_spec(ctx, ok) is None
    bad = sp.spec(model="poisson", se="robust", y={"key": "welfare", "tf": "none"})
    assert valid_spec(ctx, bad) == "Poisson needs an untransformed count outcome"


def test_cluster_and_fixed_effects_by_long_level_names(root):
    ctx = project_context_for(root)
    s = sp.spec(fe=sp.TOP_KEY, se=f"cl_{sp.TOP_KEY}")
    assert valid_spec(ctx, s) is None
    bad = sp.spec(se=f"cl_{sp.FINE_KEY}")
    from anora.stats.design import cj_data
    assert cj_data(ctx, bad, sp.FINE_KEY)["error"] == (
        f"Not available at {sp.FINE} level: standard errors clustered by {sp.FINE}.")


def test_an_infinite_value_is_missing(root):
    """A control of inf (a ratio over 0) leaves the unit out, as NaN does; it entered the design, which then read as
    nearly collinear. Ranks skip it too."""
    from anora.stats.corr import rank_of
    from anora.stats.design import cj_data
    ctx = project_context_for(root)
    n = cj_data(ctx, sp.spec(), sp.FINE_KEY)["n"]
    lights = ctx.tables[sp.FINE_KEY].columns["lights"]
    lights[0] = math.inf
    d = cj_data(ctx, sp.spec(), sp.FINE_KEY)
    assert "error" not in d and d["n"] == n - 1
    assert rank_of(lights, 0) is None and rank_of([1.0, -math.inf, 2.0], 2)["n"] == 2


def test_knn_uses_the_mean_latitude(root):
    ctx = project_context_for(root)
    # Three points near 60 degrees north: B is 1.6 degrees east of A, C 1 degree north.
    ctx.geometry[sp.FINE_KEY].centroids = [[0.0, 60.0], [1.6, 60.0], [0.0, 61.0]]
    s = sp.spec(weights="knn", k=1)
    near = neighbours(ctx, s, sp.FINE_KEY, [0, 1, 2])["nb"]
    ctx.knn_mean_lat = False
    at30 = neighbours(ctx, s, sp.FINE_KEY, [0, 1, 2])["nb"]
    # 1.6 cos(60.3) = 0.79 < 1, but 1.6 cos(30) = 1.39 > 1
    assert near[0] == [1] and at30[0] == [2]


def test_curve_uses_the_top_level(root):
    ctx = project_context_for(root)
    e = {"spec": sp.spec()}
    fes = {s["fe"] for s in curve_specs(ctx, e, {"fe": True})}
    assert fes == {None, sp.TOP_KEY}


def test_log_and_bh(root):
    ctx = project_context_for(root)
    assert read_log(root) == []
    assert run_and_log(root, ctx, sp.spec(x=[])) == {"refused": "no explanatory variable"}
    e1 = run_and_log(root, ctx, sp.spec(), now="2026-12-01T00:00:00.000Z")
    e2 = run_and_log(root, ctx, sp.spec(se="classical"))
    assert (e1["id"], e2["id"]) == (sp.tid(root, 1), sp.tid(root, 2)) and e1["ts"] == "2026-12-01T00:00:00.000Z"
    assert "_" not in e1 and e1["dataId"] == data_id(root, ["welfare", "shrines"])
    assert ctx.variables["lights"].layer == "welfare" and ctx.variables["n_shrines"].layer == "shrines"
    log = read_log(root)
    assert [e["id"] for e in log] == [sp.tid(root, 1), sp.tid(root, 2)]
    assert log[0]["terms"][1]["b"] == pytest.approx(e1["terms"][1]["b"], rel=0, abs=0)
    text = (root / LOG).read_bytes()
    assert b"\r\n" not in text and text.count(b"\n") == 3          # the v2 header and two tests
    for line in text.decode("utf-8").splitlines():
        json.loads(line, parse_constant=lambda c: pytest.fail(f"non-JSON constant {c}"))
    b = log_bh(root)
    assert b["m"] == 2 and b["runs"] == 2 and len(b["adjusted"]) == 2


def test_non_finite_numbers_round_trip(tmp_path):
    append(tmp_path, {"id": 1, "terms": [], "x": math.nan, "y": [math.inf, -math.inf]})
    e = read_log(tmp_path)[0]
    assert math.isnan(e["x"]) and e["y"] == [math.inf, -math.inf]


def test_data_id_follows_recipes_and_sources(root):
    a = data_id(root, ["shrines"])
    assert a == data_id(root, ["shrines", "shrines"]) and len(a) == 14
    assert a != data_id(root, ["welfare"])
    r = root / "recipes" / "shrines.toml"
    old = r.read_text(encoding="utf-8")
    try:
        r.write_text(old + "# edited\n", encoding="utf-8", newline="\n")
        assert data_id(root, ["shrines"]) != a
    finally:
        r.write_text(old, encoding="utf-8", newline="\n")
