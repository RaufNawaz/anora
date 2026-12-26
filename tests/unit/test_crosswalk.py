"""Boundary-year crosswalks and bridging (anora.ingest.crosswalk) on the synthetic country of
tests/synthetic_project.py (36 one-degree squares D<c><r> at 60+c E, 40+r N; provinces P0-P2).

The "old" boundaries: D00 and D01 as one unit (split since), D10 as two halves (merged since), the
line between D20 and D21 at 41.3 N (redrawn since), D02 under another name, D30 reaching 0.0001
degrees into D31 (a sliver), one unit outside the country, and no D55 (new since)."""
from __future__ import annotations

import shutil

import geopandas as gpd
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from shapely.geometry import box
from test_cli import run
from test_cli_data import built_template, folder  # noqa: F401 - fixtures
from test_ingest_points import synthetic
from test_server import BASE

from anora import project as proj
from anora.ingest import crosswalk as cw
from anora.ingest import recipe as rc
from anora.server.app import create_app

W = {"X-Anora": "1"}
SPECIAL = {"D00", "D01", "D10", "D20", "D21", "D02", "D30", "D31", "D55"}


def old_units() -> list[tuple[str, str, object]]:
    rows = [(f"D{c}{r}", f"District {c}{r}", box(60 + c, 40 + r, 61 + c, 41 + r))
            for c in range(6) for r in range(6) if f"D{c}{r}" not in SPECIAL]
    return rows + [
        ("D00D01", "District 00-01", box(60, 40, 61, 42)),
        ("D10a", "District 10 West", box(61, 40, 61.5, 41)), ("D10b", "District 10 East", box(61.5, 40, 62, 41)),
        ("D20", "District 20", box(62, 40, 63, 41.3)), ("D21", "District 21", box(62, 41.3, 63, 42)),
        ("D02", "Old Town", box(60, 42, 61, 43)),
        ("D30", "District 30", box(63, 40, 64, 41.0001)), ("D31", "District 31", box(63, 41.0001, 64, 42)),
        ("X1", "Elsewhere", box(70, 40, 71, 41)),
    ]


def old_gpkg(path):
    rows = old_units()
    gpd.GeoDataFrame({"code": [r[0] for r in rows], "dname": [r[1] for r in rows]},
                     geometry=[r[2] for r in rows], crs=4326).to_file(path, driver="GPKG")
    return path


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    return synthetic(tmp_path_factory.mktemp("syn") / "p")


@pytest.fixture
def project(template, tmp_path):
    shutil.copytree(template.folder, tmp_path / "p")
    return proj.load(tmp_path / "p")


@pytest.fixture
def built(project, tmp_path):
    xw = cw.build_crosswalk(project, old_gpkg(tmp_path / "old.gpkg"), "code", "dname", key="old")
    assert not xw.failed, xw.checks
    return project, xw


def table(path, rows, header="code,pop,rate"):
    path.write_text(header + "\n" + "".join(",".join(map(str, r)) + "\n" for r in rows), encoding="utf-8", newline="\n")
    return path


def values() -> dict[str, tuple[float, float]]:
    """pop and rate for every old unit inside the country."""
    return {code: (100.0 + n, 1.0 + n / 10) for n, (code, _, _) in enumerate(old_units()) if code != "X1"}


def layer(p, key):
    return pd.read_parquet(rc.layer_path(p, key)).set_index("unit_id")


def test_kinds_shares_and_slivers(built):
    p, xw = built
    assert xw.counts == {"unchanged": 29, "renamed": 1, "split": 1, "merged": 2, "redrawn": 2, "no-match": 1,
                         "new": 1, "sliver": 1}
    k = xw.kind_of
    assert (k["D00D01"], k["D10a"], k["D10b"], k["D20"], k["D21"], k["D02"], k["X1"], k["D30"], k["D31"]) == (
        "split", "merged", "merged", "redrawn", "redrawn", "renamed", "no-match", "unchanged", "unchanged")
    assert [r["unit_id"] for r in xw.rows if r["kind"] == "new"] == ["D55"]
    (sl,) = [r for r in xw.rows if r["kind"] == "sliver"]
    assert (sl["old_id"], sl["unit_id"]) == ("D30", "D31") and sl["share_of_old"] < 1e-3 and sl["share_of_new"] < 1e-3
    shares = pd.DataFrame([r for r in xw.rows if r["kind"] not in ("sliver", "no-match", "new")]).groupby("old_id")["share_of_old"].sum()
    assert (shares.drop("D30") - 1).abs().max() < 1e-9                       # every old unit's pieces cover it
    assert shares["D30"] == pytest.approx(1 - sl["share_of_old"], abs=1e-9)  # but the sliver, reported
    split = {r["unit_id"]: r for r in xw.rows if r["old_id"] == "D00D01"}
    assert set(split) == {"D00", "D01"} and all(r["share_of_new"] == pytest.approx(1, abs=1e-9) for r in split.values())
    c = {x["check"]: x for x in xw.checks}
    assert c["slivers"]["measured"].startswith("1 piece below 0.10% of both units' area: D30 in D31")
    assert "36 old units: 29 unchanged, 1 renamed, 1 split, 2 merged, 2 redrawn, 1 no-match" in c["kinds"]["measured"]
    assert c["coverage"]["result"] == "warn"                                  # X1 lies outside, D55 is uncovered
    # Tracked text with LF line endings, the polygons pinned, and a rebuild gives the same rows.
    tsv = cw.crosswalks_dir(p) / "old.tsv"
    assert b"\r\n" not in tsv.read_bytes() and tsv.read_text(encoding="utf-8").startswith("old_id\told_name\tunit_id")
    assert any(s.key == "dataset:old:crosswalk" for s in proj.read_sources(p))
    assert cw.read_crosswalk(p, "old").rows == cw.replay_crosswalk(p, "old").rows
    assert cw.describe(p, "old")["level"] == 2 and cw.describe(p, "old")["counts"]["split"] == 1


def test_bridge_by_area_keeps_totals_and_averages_rates(built, tmp_path):
    p, xw = built
    v = values()
    res = cw.add_bridged(p, table(tmp_path / "t.csv", [(k, a, b) for k, (a, b) in v.items()]), key="t",
                         crosswalk="old", key_column="code", by="code", extensive=["pop"], intensive=["rate"])
    assert not res.failed, res.checks
    df = layer(p, "t")
    assert len(df) == 36
    share = {(r["old_id"], r["unit_id"]): r["share_of_old"] for r in xw.rows}
    assert df.loc["D00", "pop"] == pytest.approx(v["D00D01"][0] * share[("D00D01", "D00")], rel=1e-9)
    assert df.loc[["D00", "D01"], "pop"].sum() == pytest.approx(v["D00D01"][0], rel=1e-9)
    assert df.loc["D10", "pop"] == pytest.approx(v["D10a"][0] + v["D10b"][0], rel=1e-9)
    assert df.loc[["D20", "D21"], "pop"].sum() == pytest.approx(v["D20"][0] + v["D21"][0], rel=1e-9)
    lost = v["D30"][0] * share[("D30", "D31")]                                # the sliver's part, dropped
    total = sum(a for a, _ in v.values())
    assert df["pop"].sum() == pytest.approx(total - lost, rel=1e-9)
    assert pd.isna(df.loc["D55", "pop"]) and pd.isna(df.loc["D55", "rate"])  # no old unit: no value
    assert df.loc["D00", "rate"] == pytest.approx(v["D00D01"][1]) and df.loc["D01", "rate"] == pytest.approx(v["D00D01"][1])
    assert df.loc["D10", "rate"] == pytest.approx((v["D10a"][1] + v["D10b"][1]) / 2, rel=1e-6)
    assert df.loc["D02", "rate"] == pytest.approx(v["D02"][1])
    c = {x["check"]: x for x in res.checks}
    assert c["landed"]["result"] == "warn" and f"{(total - lost) / total:.4%}" in c["landed"]["measured"]
    assert "29 unchanged, 1 renamed, 1 split, 2 merged, 2 redrawn" in c["kinds"]["measured"]
    assert c["slivers"]["measured"].startswith("1 sliver of the table's old units dropped: D30 in D31")
    cols = {x["name"]: x for x in rc.read_recipe(p, "t").columns}
    assert cols["pop"]["modelled"] is True and "crosswalk old" in cols["pop"]["method"] and "(extensive)" in cols["pop"]["method"]
    assert "(intensive)" in cols["rate"]["method"] and rc.read_recipe(p, "t").kind == "bridged"
    rc.layer_path(p, "t").unlink()
    assert not rc.replay(p, "t").failed and layer(p, "t").equals(df)
    # An old unit the table leaves out spoils the frame units it covers.
    res = cw.add_bridged(p, table(tmp_path / "t2.csv", [(k, a, b) for k, (a, b) in v.items() if k != "D10a"]), key="t2",
                         crosswalk="old", key_column="code", by="code", extensive=["pop"])
    assert not res.failed and pd.isna(layer(p, "t2").loc["D10", "pop"]) and layer(p, "t2").loc["D11", "pop"] == v["D11"][0]


def test_population_weights(built, tmp_path):
    p, _ = built
    people = {f"D{c}{r}": 1 for c in range(6) for r in range(6)} | {"D00": 100, "D01": 300}
    rc.add_dataset(p, table(tmp_path / "census.csv", people.items(), "code,people"), key="census", level=2,
                   key_column="code", by="code")
    v = values()
    res = cw.add_bridged(p, table(tmp_path / "t.csv", [(k, a, b) for k, (a, b) in v.items()]), key="t",
                         crosswalk="old", key_column="code", by="code", extensive=["pop"], intensive=["rate"],
                         weights="population:people")
    assert not res.failed, res.checks
    df = layer(p, "t")
    assert df.loc["D00", "pop"] == pytest.approx(0.25 * v["D00D01"][0], rel=1e-9)
    assert df.loc["D01", "pop"] == pytest.approx(0.75 * v["D00D01"][0], rel=1e-9)
    assert df.loc["D10", "pop"] == pytest.approx(v["D10a"][0] + v["D10b"][0], rel=1e-9)
    assert "population of its pieces (census.people" in rc.read_recipe(p, "t").columns[0]["method"]
    assert {x["check"]: x for x in res.checks}["population"]["result"] == "pass"
    with pytest.raises(cw.IngestError, match="no dataset's layer has it"):
        cw.add_bridged(p, tmp_path / "t.csv", key="t3", crosswalk="old", key_column="code", by="code",
                       extensive=["pop"], weights="population:nope")


def test_a_key_not_in_the_crosswalk_fails_and_names_are_confirmed(built, tmp_path):
    p, _ = built
    res = cw.add_bridged(p, table(tmp_path / "bad.csv", [("D00D01", 1, 1), ("ZZZ", 2, 2)]), key="bad",
                         crosswalk="old", key_column="code", by="code", extensive=["pop"])
    c = {x["check"]: x for x in res.checks}
    assert res.failed and c["unmatched"]["result"] == "FAIL" and "'ZZZ'" in c["unmatched"]["measured"]
    assert not rc.layer_path(p, "bad").exists()
    names = table(tmp_path / "names.csv", [("Old Town", 5, 1), ("Distrct 11", 7, 1)], "dname,pop,rate")
    res = cw.add_bridged(p, names, key="byname", crosswalk="old", key_column="dname", extensive=["pop"])
    assert res.failed and [x["source_key"] for x in res.unresolved] == ["Distrct 11"]
    assert res.unresolved[0]["suggestions"][0]["unit_id"] == "D11"
    rc.set_verdict(p, "byname", "Distrct 11", "D11")
    res = rc.replay(p, "byname")
    assert not res.failed, res.checks
    assert layer(p, "byname").loc["D02", "pop"] == 5 and layer(p, "byname").loc["D11", "pop"] == 7
    with pytest.raises(cw.IngestError, match="no old unit 'D99'"):
        rc.set_verdict(p, "byname", "Distrct 11", "D99")


def test_bad_crosswalk_arguments(project, tmp_path):
    path = old_gpkg(tmp_path / "old.gpkg")
    for kw, msg in (({"id_col": "nope"}, "no column 'nope'"), ({"level": 7}, "no level 7"),
                    ({"tolerance": 0.6}, "sliver tolerance")):
        with pytest.raises(cw.IngestError, match=msg):
            cw.build_crosswalk(project, path, **{"id_col": "code", **kw})
    gpd.GeoDataFrame({"code": ["A", "B"]}, geometry=[box(60, 40, 62, 42), box(61, 41, 63, 43)], crs=4326).to_file(
        tmp_path / "over.gpkg")
    xw = cw.build_crosswalk(project, tmp_path / "over.gpkg", "code")
    assert xw.failed and not (cw.crosswalks_dir(project) / "over.tsv").exists()
    with pytest.raises(cw.IngestError, match="has no rows"):
        cw.add_bridged(project, tmp_path / "x.csv", key="x", crosswalk="over", key_column="code", extensive=["pop"])
    assert not cw.build_crosswalk(project, path, "code", key="nonames").failed
    with pytest.raises(cw.IngestError, match="match by code"):
        cw.add_bridged(project, tmp_path / "x.csv", key="x", crosswalk="nonames", key_column="code", extensive=["pop"])


def test_cli_crosswalk_bridge_and_rebuild(folder, capsys, tmp_path):  # noqa: F811
    # test_cli_data's country: D1a 10-11 E 0-1 N, D1c 10-11 E 1-2 N, D2b, D2d (11-12 E), D2f the island.
    gpd.GeoDataFrame({"code": ["W", "E1", "E2", "I"], "dname": ["West", "East Lower", "East Upper", "Island"]},
                     geometry=[box(10, 0, 11, 2), box(11, 0, 12, 1), box(11, 1, 12, 2), box(13, 0, 13.5, 0.5)],
                     crs=4326).to_file(tmp_path / "dist1991.gpkg", driver="GPKG")
    code, out, err = run(capsys, "crosswalk", "add", str(tmp_path / "dist1991.gpkg"), "--project", str(folder),
                         "--id", "code", "--name", "dname")
    assert code == 0, out + err
    assert "Crosswalk dist1991: dist1991.gpkg (gpkg" in out and "1 split" in out and "W West -> D1a" in out
    assert "Written: crosswalks/dist1991.tsv" in out
    code, out, err = run(capsys, "crosswalk", "show", "dist1991", "--project", str(folder))
    assert code == 0 and "split (1):" in out and "3 renamed" not in out, out
    (tmp_path / "old.csv").write_text("code,people\nW,100\nE1,30\nE2,40\nI,5\n", encoding="utf-8", newline="\n")
    code, out, err = run(capsys, "data", "add", str(tmp_path / "old.csv"), "--project", str(folder),
                         "--old-boundaries", "dist1991", "--key", "code", "--by", "code", "--extensive", "people")
    assert code == 0, out + err
    assert "bridged onto the frame's units through a crosswalk: crosswalk dist1991, weights area" in out
    assert "matched to the old units of crosswalk dist1991 by code" in out and "people: modelled; bridged" in out
    df = pd.read_parquet(folder / "build" / "layers" / "old.parquet").set_index("unit_id")
    assert df.loc[["D1a", "D1c"], "people"].sum() == pytest.approx(100, rel=1e-6) and df.loc["D2f", "people"] == pytest.approx(5, rel=1e-6)
    code, out, err = run(capsys, "data", "add", str(tmp_path / "old.csv"), "--project", str(folder),
                         "--old-boundaries", "dist1991", "--key", "code", "--lat", "x")
    assert code == 2 and "--lat belong to another kind" in err
    (folder / "crosswalks" / "dist1991.tsv").unlink()
    (folder / "build" / "layers" / "old.parquet").unlink()
    code, out, err = run(capsys, "rebuild", "--project", str(folder))
    assert code == 0, out + err
    assert out.index("rebuilding crosswalks/dist1991.tsv") < out.index("replaying recipes/old.toml")
    assert (folder / "crosswalks" / "dist1991.tsv").is_file() and (folder / "build" / "layers" / "old.parquet").is_file()
    assert run(capsys, "crosswalk", "show", "nope", "--project", str(folder))[0] == 2


def test_server_endpoints(project, tmp_path):
    with TestClient(create_app(project.folder, web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/crosswalks").json() == []
        sha = c.post("/api/datasets?filename=old.gpkg", content=old_gpkg(tmp_path / "old.gpkg").read_bytes(),
                     headers=W).json()["sha256"]
        r = c.post("/api/crosswalks", headers=W, json={"sha256": sha, "filename": "old.gpkg", "id_column": "code",
                                                       "name_column": "dname", "key": "old"})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["key"] == "old" and d["level"] == 2 and d["counts"]["merged"] == 2 and not d["failed"]
        assert {"old_id", "old_name", "unit_id", "unit_name", "level", "share_of_old", "share_of_new", "kind"} == set(d["rows"][0])
        (listed,) = c.get("/api/crosswalks").json()
        assert listed["counts"] == d["counts"] and "rows" not in listed
        assert c.get("/api/crosswalks/old").json()["rows"] == d["rows"]
        assert c.get("/api/crosswalks/nope").status_code == 404
        for body, status in (({"sha256": sha, "filename": "old.gpkg"}, 400),
                             ({"sha256": "0" * 64, "filename": "x.gpkg", "id_column": "code"}, 404),
                             ({"sha256": sha, "filename": "old.gpkg", "id_column": "code", "level": 9}, 400)):
            assert c.post("/api/crosswalks", headers=W, json=body).status_code == status, body
        tsha = c.post("/api/datasets?filename=t.csv", content=b"code,pop\nD00D01,10\nD10a,1\n", headers=W).json()["sha256"]
        r = c.post("/api/datasets/t/add", headers=W, json={"kind": "bridged", "sha256": tsha, "filename": "t.csv",
                                                          "crosswalk": "old", "key_column": "code", "by": "code",
                                                          "extensive": ["pop"]})
        assert r.status_code == 200, r.text
        assert r.json()["kind"] == "bridged" and r.json()["layer"] and r.json()["columns"][0]["modelled"] is True
        assert c.get("/api/datasets/t/layer/pop?level=2").json()["D00"] > 0
        assert c.post("/api/datasets/t/import", headers=W).json()["layer"]


def test_a_bridged_csv_is_read_in_the_reading_stated(built, tmp_path):
    """A semicolon, decimal-comma table bridged: the reading stated is used, recorded, and replayed (review finding)."""
    p, _ = built
    v = values()
    path = tmp_path / "t.csv"
    path.write_text("code;pop;rate\n" + "".join(f"{k};{a};{b}\n".replace(".", ",") for k, (a, b) in v.items()),
                    encoding="cp1252", newline="\n")
    with pytest.raises(rc.IngestError, match="one column holding semicolons"):
        cw.add_bridged(p, path, key="t", crosswalk="old", key_column="code", by="code", extensive=["pop"])
    res = cw.add_bridged(p, path, key="t", crosswalk="old", key_column="code", by="code", extensive=["pop"],
                         intensive=["rate"], delimiter=";", decimal=",")
    assert not res.failed, res.checks
    df = layer(p, "t")
    assert df.loc["D02", "rate"] == pytest.approx(v["D02"][1])
    assert rc.read_recipe(p, "t").dialect == rc.Dialect(delimiter=";", decimal=",")
    rc.layer_path(p, "t").unlink()
    assert not rc.replay(p, "t").failed and layer(p, "t").equals(df)
