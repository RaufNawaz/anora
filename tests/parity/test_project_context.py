"""Pakistan built the generic way: the golden polygons through the local provider and the frame
builder, the golden tables as data layers, and anora.analysis.project_context; pk_context is not
used. run_spec on that Context must reproduce the golden runSpec of every district- and tehsil-level
specification at test_run's tolerances.

Two choices differ from a project's defaults, each because the viewer was specific there:
- contiguity="vertex": the viewer joins units sharing a boundary vertex; a project's frame joins
  units sharing any point. On these polygons the frame finds every viewer pair plus pairs that
  overlap without a shared vertex (test_frame_contiguity_is_the_viewers_plus_overlaps names them);
- knn_mean_lat=False: the viewer's k-nearest distances scale longitude by cos(30 degrees).

Excluded from the comparison, and only this: fragility's Lahore row. The generic rule replaces it
by "drop" (the unit one level up holding most of x1), which has no golden.
"""
from __future__ import annotations

import copy

import geopandas as gpd
import goldens
import pandas as pd
import pytest
import shapely
from shapely.geometry import shape
from test_robust import check_rebased
from test_run import _judge

from anora.analysis.context import project_context
from anora.frame.build import build_frame
from anora.frame.io import write_frame
from anora.frame.providers.local import LocalLevel, LocalProvider
from anora.stats.run import run_spec, valid_spec

LEVELS = [("province", None), ("district", 3), ("tehsil", 5)]   # parent = the id's first n characters
INDEX = goldens.load("specs/index.json")
CASES = [r["name"] for r in INDEX if r["unit"] in ("district", "tehsil")]
RUN = [r["name"] for r in INDEX if r["unit"] in ("district", "tehsil") and r["refused"] is None]


@pytest.fixture(scope="module")
def frame_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("pk_generic")
    levels = []
    for u, cut in LEVELS:
        p = goldens.load(f"geometry/{u}_polygons.json.gz")
        t = goldens.load(f"tables/{u}.json.gz")
        assert p["ids"] == t["ids"]
        df = gpd.GeoDataFrame(
            {"code": t["ids"], "name": t["names"], "parent": [i[:cut] if cut else None for i in t["ids"]]},
            geometry=[shape(g) for g in p["geometry"]], crs=4326,
        )
        # GeoPackage stores doubles exactly; GeoJSON would round the coordinates.
        f = d / f"{u}.gpkg"
        df.to_file(f, driver="GPKG")
        levels.append(LocalLevel(path=f, id_column="code", name_column="name",
                                 parent_column="parent" if cut else None, name=u))
    bs = LocalProvider(levels, add_country_level=True, country_name="Pakistan").fetch("PAK")
    assert "geometry: every unit at every level was valid; none was repaired" in bs.notes
    # A coarse grid: no hexagon specification is compared here.
    return write_frame(build_frame(bs, h3_res=4), d / "frame")


def _layers_and_codebook():
    meta = goldens.load("meta.json")
    rows: dict[str, list] = {}
    for u, _ in LEVELS:
        t = goldens.load(f"tables/{u}.json.gz")
        for key, col in t["columns"].items():
            rows.setdefault(key, []).extend((i, v) for i, v in zip(t["ids"], col) if v is not None)
    layers = {k: pd.DataFrame(r, columns=["unit_id", k]) for k, r in rows.items() if r}
    codebook = {
        v["key"]: {"label": v["label"], "group": v["group"], "direction": v["good"],
                   "count": v["key"].startswith("n_"), "population": v["key"] in meta["EXPO"]}
        for v in meta["variables"]
    }
    return layers, codebook


@pytest.fixture(scope="module")
def base(frame_dir):
    layers, codebook = _layers_and_codebook()
    # level_keys None: the default slugs of "province", "district", "tehsil" are those words.
    return project_context(frame_dir, layers, codebook, None, contiguity="vertex", knn_mean_lat=False)


@pytest.fixture
def ctx(base):
    """A fresh copy per test, as pk_context gives: a composite column must not leak between tests."""
    c = copy.copy(base)
    c.tables = {u: copy.copy(t) for u, t in base.tables.items()}
    for t in c.tables.values():
        t.columns = dict(t.columns)
    c.variables = dict(base.variables)
    return c


def test_shape(base):
    assert base.units == ["hex", "tehsil", "district", "province"]
    meta = goldens.load("meta.json")
    for u in ("tehsil", "district", "province"):
        assert base.tables[u].ids == goldens.load(f"tables/{u}.json.gz")["ids"]
        assert base.tables[u].names == goldens.load(f"tables/{u}.json.gz")["names"]
    for g, us in meta["GROUPS"].items():
        assert base.groups[g] == us
    for g, us in meta["FE_AT"].items():
        # The generic rule allows fixed effects at every level above the unit; the viewer did not
        # allow district fixed effects at hexagon level.
        assert [u for u in base.fe_at[g] if u in us] == us
    assert sorted(base.expo) == sorted(meta["EXPO"])


def test_variables_exist_where_the_viewer_had_them(base):
    """A variable's units are where the data has a value; the viewer's list, hexagons aside."""
    diff = []
    for v in goldens.load("meta.json")["variables"]:
        want = [u for u in v["units"] if u != "hex"]
        got = base.variables[v["key"]].units if v["key"] in base.variables else []
        if [u for u in got if u != "hex"] != want:
            diff.append(f"{v['key']}: viewer {want}, generic {got}")
    assert not diff, "\n".join(diff)


@pytest.mark.parametrize("u", ["province", "district", "tehsil"])
def test_centroids_equal_the_viewers(base, u):
    want = goldens.load(f"geometry/{u}.json.gz")["centroids"]
    got = base.geometry[u].centroids
    diff = [(base.tables[u].ids[i], g, w) for i, (g, w) in enumerate(zip(got, want)) if g != w]
    assert not diff, f"{u}: {len(diff)} centroids differ, e.g. {diff[:3]}"


@pytest.mark.parametrize("u", ["province", "district", "tehsil"])
def test_vertex_contiguity_equals_the_viewers(base, u):
    assert base.geometry[u].contiguity == goldens.load(f"geometry/{u}.json.gz")["contiguity"]


@pytest.mark.parametrize("u", ["district", "tehsil"])
def test_groups_equal_the_viewers(base, u):
    g = goldens.load(f"geometry/{u}.json.gz")
    assert base.group_of("province", u) == g["prov"]
    assert base.group_of("district", u) == g["dist"]


# Pairs the frame (any shared point) adds to the viewer's (a shared vertex), counted once each:
# all are polygons that overlap in an area without sharing a vertex.
FRAME_EXTRA = {"province": 1, "district": 8, "tehsil": 33}


@pytest.mark.parametrize("u", ["province", "district", "tehsil"])
def test_frame_contiguity_is_the_viewers_plus_overlaps(frame_dir, u):
    frame = project_context(frame_dir, {}, {}, None).geometry[u].contiguity
    want = goldens.load(f"geometry/{u}.json.gz")["contiguity"]
    polys = goldens.load(f"geometry/{u}_polygons.json.gz")
    ids = polys["ids"]
    geoms = [shape(g) for g in polys["geometry"]]
    pf = {(i, j) for i, a in enumerate(frame) for j in a}
    pw = {(i, j) for i, a in enumerate(want) for j in a}
    assert pw <= pf, f"{u}: the frame misses viewer pairs {sorted(pw - pf)[:10]}"
    extra = sorted((i, j) for i, j in pf - pw if i < j)
    report = []
    for i, j in extra:
        vi = set(map(tuple, shapely.get_coordinates(geoms[i]).tolist()))
        vj = set(map(tuple, shapely.get_coordinates(geoms[j]).tolist()))
        area = geoms[i].intersection(geoms[j]).area
        report.append(f"{ids[i]}-{ids[j]} overlap {area:.3g} sq deg")
        assert not (vi & vj), f"{u}: {ids[i]} and {ids[j]} share a vertex but the viewer has them apart"
        assert area > 0, f"{u}: {ids[i]} and {ids[j]} neither share a vertex nor overlap"
    print(f"\n{u}: the frame adds {len(extra)} pairs: " + "; ".join(report))
    assert len(extra) == FRAME_EXTRA[u], f"{u}: {len(extra)} extra pairs: " + "; ".join(report)


@pytest.mark.parametrize("name", CASES)
def test_valid_spec(ctx, name):
    g = goldens.load(f"specs/{name}.json.gz")
    assert valid_spec(ctx, g["spec"]) == g["validSpec"]


def test_the_curve_endpoint_reproduces_curve_json(frame_dir, tmp_path):
    """POST /api/analyses/{id}/curve on a project folder holding this frame and these layers: each
    specification, and its fit to test_curve's tolerances, is the golden one with its index."""
    import shutil
    import time

    from fastapi.testclient import TestClient

    from anora import project as proj
    from anora.analysis import jobs as jb
    from anora.analysis.log import append
    from anora.frame.io import read_frame
    from anora.server.app import create_app

    curve = goldens.load("curve.json")
    root = tmp_path / "pk"
    shutil.copytree(frame_dir, root / "build" / "frame")
    (root / "build" / "layers").mkdir(parents=True)
    for k, df in _layers_and_codebook()[0].items():
        df.to_parquet(root / "build" / "layers" / f"{k}.parquet", index=False)
    f = read_frame(root / "build" / "frame")
    proj.Project(folder=root, country="PAK", country_name="Pakistan", provider="local", provider_version="test",
                 licence="none", redistributable=True, crs=f.crs, h3_res=f.h3_res, h3_parent_res=f.h3_parent_res,
                 cell_cap=60_000, level_names=f.level_names, level_names_plural=f.level_names_plural).save()
    e = goldens.load(f"specs/{curve['entry'].removeprefix('golden-')}.json.gz")["entry"]
    ctx, _ = jb.ContextCache(root).get()
    append(root, {**e, "id": 1, "dataId": jb.current_data_id(root, ctx, e["spec"])})
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        r = c.post("/api/analyses/1/curve", headers={"X-Anora": "1"}, json={**curve["dims"], "x": 0})
        assert r.status_code == 200, r.text
        assert r.json()["n_specs"] == len(curve["curveSpecs"]) == 48
        t0 = time.time()
        while (j := c.get(f"/api/jobs/{r.json()['job']}").json())["state"] not in ("done", "failed"):
            assert time.time() - t0 < 600
            time.sleep(0.2)
    assert j["state"] == "done", j
    res = j["result"]
    assert [x["std"] for x in res["items"]] == sorted(x["std"] for x in res["items"])
    assert sorted([x["i"] for x in res["items"]] + [x["i"] for x in res["failed"]]) == list(range(48))
    for x in res["failed"]:
        assert x["spec"] == curve["curveSpecs"][x["i"]] and curve["quickFit"][x["i"]]["error"] == x["error"]
    for x in res["items"]:
        want = curve["quickFit"][x["i"]]
        assert x["spec"] == curve["curveSpecs"][x["i"]], x["i"]
        assert x["n"] == want["n"]
        for key in ("b", "se", "std"):
            assert goldens.close(x[key], want[key], rel=1e-9), (x["i"], key, x[key], want[key])
        for key in ("p", "lo", "hi"):
            assert goldens.close(x[key], want[key], rel=1e-6, abs_=1e-6), (x["i"], key, x[key], want[key])
    print(f"\ncurve through the endpoint: {len(res['items'])} estimated, {len(res['failed'])} not; "
          + res["summary"]["text"])


@pytest.mark.parametrize("name", RUN)
def test_run_spec(ctx, name):
    g = goldens.load(f"specs/{name}.json.gz")
    spec = g["spec"]
    got = run_spec(ctx, spec, spec["unit"], True)
    want = dict(g["runSpec"])
    hidden = got.pop("_")
    # The one exclusion: the generic "drop" row replaces the viewer's Lahore row.
    drop = got["frag"].pop("drop")
    want["frag"] = {k: v for k, v in want["frag"].items() if k != "lahore"}
    rebased = []
    _judge(got, want, [name], rebased=rebased)
    check_rebased(name, got["frag"]["lopo"], rebased)   # the fits where the viewer recorded None
    h = g["hidden"]
    assert [int(i) for i in hidden["idx"]] == h["idx"]
    assert "skipped" in drop or (drop["nDrop"] > 0 and drop["level"] in ("province", "district")), drop
    print(f"\n{name}: in place of Lahore, " + (drop.get("skipped") or
          f"{drop['name']} ({drop['level']}, {drop['share']:.1%} of x1, {drop['nDrop']} units)"))
