"""The scripting API (anora.api) writes what the CLI and the server write for the same actions.

Each action is done twice, into two copies: once with `anora ...` (cli.main) or through the server's
endpoint, once with the API. The files are then compared byte for byte, leaving out only the
timestamps the formats already carry (anora.toml `created`, sources.tsv `fetched`, matches/*.tsv
`decided`, the log's `ts` and header `created`, and the `prev`/`hash` chain that covers them). The CLI has no command that runs a test, so log lines are compared
with POST /api/conjectures.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_cli import new_args, write_country
from test_cli_data import built_template, folder, pop_csv  # noqa: F401 - fixtures
from test_ingest_interpolate import strips
from test_ingest_points import csv as points_csv
from test_ingest_points import synthetic
from test_ingest_raster import tif, values
from test_server_analysis import BASE, W, make, wait

import anora
from anora import cli
from anora.api import Refused
from anora.server.app import create_app

TRACKED = ("anora.toml", "sources.tsv", "recipes", "matches", "checks", "build/layers", "build/sources/datasets")


def _without(data: bytes, rel: str) -> bytes:
    """The file with the timestamps its format carries blanked."""
    lines = data.split(b"\n")
    if rel == "anora.toml":
        lines = [b"created = ..." if x.startswith(b"created = ") else x for x in lines]
    elif rel == "sources.tsv" or rel.startswith("matches/"):
        col = 4 if rel == "sources.tsv" else 5            # fetched; decided
        lines = [b"\t".join(f[:col] + [b"..."] + f[col + 1:]) if len(f := x.split(b"\t")) > col else x
                 for x in lines]
    return b"\n".join(lines)


def assert_same_files(a, b) -> int:
    """Every tracked file and layer of project a equals project b's. Returns how many were compared."""
    def files(root):
        out = set()
        for t in TRACKED:
            p = root / t
            out |= {p.relative_to(root).as_posix()} if p.is_file() else \
                {f.relative_to(root).as_posix() for f in p.rglob("*") if f.is_file()} if p.is_dir() else set()
        return out

    fa, fb = files(a), files(b)
    assert fa == fb
    for rel in sorted(fa):
        assert _without((a / rel).read_bytes(), rel) == _without((b / rel).read_bytes(), rel), rel
    return len(fa)


def test_new_frame_build_tables_verdicts_and_rebuild_match_the_cli(tmp_path):
    p_gpkg, d_gpkg = write_country(tmp_path / "data")
    a, b = tmp_path / "cli" / "proj", tmp_path / "api" / "proj"
    pop = pop_csv(tmp_path / "pop.csv")

    assert cli.main(new_args(a, p_gpkg, d_gpkg)) == 0
    assert cli.main(["frame", "build", "--project", str(a)]) == 0
    assert cli.main(["data", "add", str(pop), "--project", str(a), "--level", "2", "--key", "district"]) == 1
    assert cli.main(["data", "confirm", "pop", "East Lowr", "D2b", "--project", str(a)]) == 0
    assert cli.main(["rebuild", "--project", str(a)]) == 0

    p = anora.new(b, "XXX", "local", levels=[f"{p_gpkg}:code:label", f"{d_gpkg}:code:label:prov"],
                  add_country_level=True, country_name="Testland", level_names=["province", "district"], h3=5)
    checks = p.frame_build()
    assert checks and not any(c["result"] == "FAIL" for c in checks)
    res = p.add_table(pop, level=2, key="district")
    assert res.failed and res.layer is None
    [x] = res.unresolved
    assert x["source_key"] == "East Lowr" and x["suggestions"][0]["unit_id"] == "D2b"
    v = p.confirm("pop", "East Lowr", "D2b")
    assert v.unresolved == 0 and v.row["how"] == "confirmed" and v.result.layer is not None
    assert "dataset:pop" in json.loads((b / "build" / "graph.json").read_text(encoding="utf-8"))   # recorded at import
    assert p.rebuild() is True

    assert assert_same_files(a, b) >= 8
    assert p.levels == {0: "country", 1: "province", 2: "district"}
    assert len(p.units(2)) == 5 and p.status()["frame"]["h3_res"] == 5
    assert [d["key"] for d in p.datasets()] == ["pop"] and p.datasets()[0]["layer"] is True
    s = p.layer("pop", "pop", 2)
    assert s.to_dict() == {"D1a": 10.0, "D1c": 20.0, "D2b": 30.0, "D2d": 40.0, "D2f": 5.0}
    with pytest.raises(ValueError, match="at level 2, not 1"):
        p.layer("pop", "pop", 1)


@pytest.fixture(scope="module")
def empty(tmp_path_factory):
    return synthetic(tmp_path_factory.mktemp("api") / "p").folder


def test_points_raster_polygons_and_a_rejection_match_the_cli(empty, tmp_path):
    a, b = tmp_path / "cli", tmp_path / "api"
    shutil.copytree(empty, a)
    shutil.copytree(empty, b)
    src = tmp_path / "in"
    src.mkdir()
    table = src / "welfare.csv"
    table.write_text("district,welfare\nDistrict 00,1.5\ndistrict 01,2\nDistrct 02,3\nNowhere,4\n", encoding="utf-8",
                     newline="\n")
    pts = points_csv(src / "pts.csv", [(1, 40.5, 60.5, "U", 2), (2, 41.5, 61.5, "R", 3), (3, 45.5, 65.5, "U", 5)])
    ras = tif(src / "lights.tif", values())
    gpkg = strips(src / "zones.gpkg")

    def c(*argv):
        return cli.main([*argv, "--project", str(a)])

    assert c("data", "add", str(table), "--level", "2", "--key", "district") == 1
    assert c("data", "confirm", "welfare", "Distrct 02", "D02") == 0
    assert c("data", "reject", "welfare", "Nowhere") == 0
    assert c("data", "add", str(pts), "--lat", "lat", "--lon", "lon", "--value", "v", "--stat", "mean") == 0
    assert c("data", "add", str(ras), "--raster-stat", "sum") == 0
    assert c("data", "add", str(gpkg), "--id", "zid", "--extensive", "pop", "--intensive", "dens") == 0

    p = anora.open(b)
    res = p.add_table(table, level=2, key="district")
    assert sorted(x["source_key"] for x in res.unresolved) == ["Distrct 02", "Nowhere"]
    assert p.confirm("welfare", "Distrct 02", "D02").result is None          # one key still unresolved
    v = p.reject("welfare", "Nowhere")
    assert v.unresolved == 0 and not v.result.failed
    assert not p.add_points(pts, lat="lat", lon="lon", value="v", stat="mean").failed
    assert not p.add_raster(ras, stat="sum").failed
    assert not p.add_polygons(gpkg, id="zid", extensive=["pop"], intensive=["dens"]).failed

    assert assert_same_files(a, b) >= 15
    assert p.layer("welfare", "welfare", 2).notna().sum() == 3
    assert len(p.layer("pts", "n_pts", "hex")) == len(p.layer("zones", "pop", "hex")) > 0


@pytest.fixture(scope="module")
def analysed(tmp_path_factory):
    return make(tmp_path_factory.mktemp("cj"))


def _ts_blank(data: bytes) -> bytes:
    """The times (the entry's ts, the log header's created, quoted in the generated code's header too)
    and the hash chain (prev and hash, which cover the times) blanked."""
    data = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", b"...", data)
    return re.sub(rb'"(prev|hash)":"[0-9a-f]{64}"', rb'"\1":"..."', data)


def test_a_test_through_the_api_equals_the_server_endpoint(analysed, tmp_path):
    a, b = tmp_path / "server", tmp_path / "api"
    shutil.copytree(analysed, a)
    shutil.copytree(analysed, b)
    with TestClient(create_app(a, web_dist=tmp_path), base_url=BASE) as c:
        r = c.post("/api/conjectures", headers=W, json=sp.spec())
        assert r.status_code == 200, r.text
        assert wait(c, r.json()["job"])["state"] == "done"
        first = sp.tid(a, 1)
        code = c.get(f"/api/analyses/{first}/code/python").text
        refused = c.post("/api/conjectures", headers=W, json=sp.spec(x=[])).json()["detail"]

    p = anora.open(b)
    e = p.test(sp.spec())
    assert e["id"] == first == sp.tid(b, 1) and "error" not in e
    for rel in ("analyses/log.jsonl", f"analyses/units/{first}.json"):
        assert _ts_blank((a / rel).read_bytes()) == _ts_blank((b / rel).read_bytes()), rel
    assert _ts_blank(p.code(first, "python").encode()) == _ts_blank(code.encode())
    with pytest.raises(Refused) as why:
        p.test(sp.spec(x=[]))
    assert str(why.value) == refused and len(p.log()) == 1

    # The keyword form builds the same specification (the page's key order, its defaults overridden).
    e2 = p.test("test", "welfare", ("n_shrines", "log1p"), "+", controls=["lights"], perms=199, mperms=199, seed=7)
    assert e2["spec"] == sp.spec() and e2["terms"] == e["terms"]
    assert p.bh()["m"] == 1 and p.flags(first) == p.flags(sp.after(first))
    with pytest.raises(Refused, match="expected signs"):
        p.test("test", "welfare", ["n_shrines", "lights"], "+")

    cv = p.curve(first, fe=True)
    assert cv["logged"] is False and (b / "analyses" / "curves" / f"{first}.json").is_file() and len(p.log()) == 2
    eu = p.every_unit(first)
    assert eu["of"] == first and len(p.log()) == 2 + len(eu["ids"])      # the layers are at one level: all skipped
    assert [r["unit"] for r in eu["rows"] if r["as_tested"]] == [sp.FINE_KEY]
    assert {x["key"] for x in p.variables()} >= {"welfare", "n_shrines", "lights", "population", "cases"}


def test_a_crosswalk_and_a_bridged_table_match_the_cli(folder, tmp_path):  # noqa: F811
    import geopandas as gpd
    from shapely.geometry import box
    gpd.GeoDataFrame({"code": ["W", "E1", "E2", "I"], "dname": ["West", "East Lower", "East Upper", "Island"]},
                     geometry=[box(10, 0, 11, 2), box(11, 0, 12, 1), box(11, 1, 12, 2), box(13, 0, 13.5, 0.5)],
                     crs=4326).to_file(tmp_path / "dist1991.gpkg", driver="GPKG")
    (tmp_path / "old.csv").write_text("code,people\nW,100\nE1,30\nE2,40\nI,5\n", encoding="utf-8", newline="\n")
    b = tmp_path / "api"
    shutil.copytree(folder, b)
    assert cli.main(["crosswalk", "add", str(tmp_path / "dist1991.gpkg"), "--project", str(folder), "--id", "code",
                     "--name", "dname"]) == 0
    assert cli.main(["data", "add", str(tmp_path / "old.csv"), "--project", str(folder), "--old-boundaries",
                     "dist1991", "--key", "code", "--by", "code", "--extensive", "people"]) == 0
    p = anora.open(b)
    xw = p.add_crosswalk(tmp_path / "dist1991.gpkg", id="code", name_col="dname")
    res = p.add_bridged(tmp_path / "old.csv", crosswalk=xw.key, key="code", by="code", extensive=["people"])
    assert res.layer is not None
    assert assert_same_files(folder, b) >= 6
    for rel in ("crosswalks/dist1991.toml", "crosswalks/dist1991.tsv"):
        assert (folder / rel).read_bytes() == (b / rel).read_bytes(), rel
    rec = json.loads((b / "build" / "graph.json").read_text(encoding="utf-8"))
    assert {"crosswalk:dist1991", "dataset:old"} <= rec.keys()


def test_explore_hide_and_blinding(analysed, tmp_path):
    from anora.analysis import prereg as pr
    from anora.analysis.context import project_context_for
    b = tmp_path / "p"
    shutil.copytree(analysed, b)
    p = anora.open(b)
    one = p.explore("welfare")
    two = p.explore(("n_shrines", "log1p"), "welfare")
    assert one["unit"] == sp.FINE_KEY and "pairs" not in one and two["n_pairs"] > 2 and -1 <= two["r"] <= 1
    with pytest.raises(Refused, match="no variable"):
        p.explore("nope")
    e = p.test(sp.spec())
    assert set(p.lm(e["id"])["tests"]) >= {"lm_lag", "lm_error"} and p.diagnostics(e["id"])["reset"]["df"][0] == 3
    assert len(p.predictions(e["id"], points=3)["rows"]) == 3
    assert 0 <= p.sensitivity(e["id"])["rows"][0]["rv_q"] <= 1
    with pytest.raises(Refused, match="not clustered"):
        p.wildboot(e["id"])
    assert len(p.avplot(e["id"])["points"]) == e["n"]
    with pytest.raises(Refused, match="no number 2"):
        p.predictions(e["id"], x=1)
    assert p.hide(e["id"])["cleared"] is True and p.log()[0]["cleared"] is True
    assert "cleared" not in p.hide(e["id"], False)
    pr.draft(b, title="T", blind=True)
    pr.add_test(b, project_context_for(b), sp.spec())
    with pytest.raises(Refused, match="welfare is blinded"):
        p.explore("n_shrines", "welfare")
    assert p.explore("n_shrines")["x"]["n"] > 0
    with pytest.raises(Refused, match="welfare is blinded"):
        p.lisa("welfare")
    with pytest.raises(Refused, match="welfare is blinded"):
        p.lisa("lights", "welfare")
    for call in (lambda: p.lisa("lights", "composite"), lambda: p.correlogram("composite"),
                 lambda: p.explore("lights", "composite")):
        with pytest.raises(Refused, match="a composite is blinded"):
            call()
    for per_test in (p.lm, p.diagnostics, p.predictions, p.sensitivity, p.wildboot, p.avplot, p.dispersion, p.every_unit,
                     p.curve):
        with pytest.raises(Refused, match="welfare is blinded"):
            per_test(e["id"])
    with pytest.raises(Refused, match="welfare is blinded"):
        p.explore("n_shrines", "lights", controls=["welfare"])
    assert p.explore("n_shrines", "lights", controls=[("population", "log1p")])["binned_controls"][0]["tf"] == "log1p"
    with pytest.raises(Refused, match="welfare is blinded"):
        p.correlations(["lights", "welfare"])
    for x, per in (("n_shrines", "welfare"), ("welfare", "population")):
        with pytest.raises(Refused, match="welfare is blinded"):
            p.rates(x, per)
    assert p.correlations(["lights", "n_shrines"])["n"][0][1] > 0
    assert p.describe(["lights"])["rows"][0]["n"] > 0
    with pytest.raises(Refused, match="welfare is blinded"):
        p.describe(["welfare"])
    assert p.correlogram("lights", perms=99)["rows"]
    with pytest.raises(Refused, match="welfare is blinded"):
        p.correlogram("welfare")
    pw = p.power(("n_shrines", "log1p"), ["lights"])
    assert pw["rows"][0]["tf"] == "log1p" and 0 < pw["rows"][0]["mde"] < 5 and pw["df"] == pw["n"] - 3
    with pytest.raises(Refused, match="welfare is blinded"):
        p.power(["lights", "welfare"])
    assert p.lisa("lights", ("n_shrines", "log1p"), perms=99)["y"]["tf"] == "log1p"
    assert p.by_group("lights", sp.TOP_KEY)["rows"]
    with pytest.raises(Refused, match="welfare is blinded"):
        p.by_group("welfare", sp.TOP_KEY)
    li = p.lisa(("n_shrines", "log1p"), perms=99)
    assert li["unit"] == sp.FINE_KEY and li["perms"] == 99 and sum(li["counts"].values()) == li["n"]


def test_import_anora_loads_no_data_library():
    code = ("import sys, anora; heavy = [m for m in ('pandas', 'geopandas', 'numpy', 'pyarrow', 'anora.api') "
            "if m in sys.modules]; print(heavy); assert callable(anora.open) and 'anora.api' in sys.modules")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]", out.stdout + out.stderr
