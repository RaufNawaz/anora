"""The dataset endpoints and the write guard, on test_server.py's synthetic project (units at level 2:
XX1a, XX1c, XX2b, XX2d, XX2e, XX2f, named "Unit <id>")."""
from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient
from test_server import BASE, L2, make_project

from anora.ingest import recipe as rc
from anora.server.app import create_app

W = {"X-Anora": "1"}
CSV = b"code,pop,label\r\nXX1a,10,a\r\nXX2b,20,b\r\nxx2f,30,c\r\n"


@pytest.fixture(scope="module")
def frame_dir(tmp_path_factory):
    from test_frame import TEST_RES, boundary_set

    from anora.frame.build import build_frame
    from anora.frame.io import write_frame
    return write_frame(build_frame(boundary_set("equator"), h3_res=TEST_RES), tmp_path_factory.mktemp("frame"))


@pytest.fixture
def setup(frame_dir, tmp_path):
    p = make_project(tmp_path / "p", frame_dir)
    with TestClient(create_app(p.folder, web_dist=tmp_path, max_body=1000), base_url=BASE) as c:
        yield p, c


def upload(c, name="pop.csv", body=CSV, headers=W):
    return c.post(f"/api/datasets?filename={name}", content=body, headers=headers)


def test_upload_and_preview(setup):
    p, c = setup
    r = upload(c, name="../../evil/pop.csv")
    assert r.status_code == 200, r.text
    d = r.json()
    sha = hashlib.sha256(CSV).hexdigest()
    assert d["filename"] == "pop.csv" and d["sha256"] == sha and d["format"] == "csv" and d["key"] == "pop"
    assert d["columns"] == ["code", "pop", "label"] and d["n_rows"] == 3
    assert d["rows"][0] == ["XX1a", "10", "a"]
    assert [f.name for f in p.uploads_dir.iterdir()] == [f"{sha}.csv"]         # only there, by its hash
    assert not (p.folder.parent / "evil").exists() and not (p.folder / "evil").exists()
    assert upload(c, name="pop.xlsx").status_code == 400
    assert upload(c, name="latin.csv", body="code\nSão\n".encode("cp1252")).json()["detail"].startswith(
        "latin.csv is not UTF-8")
    assert upload(c, body=b"").status_code == 400


def test_write_guard(setup):
    _, c = setup
    for origin in ("http://evil.example", "http://127.0.0.1:9999", "http://localhost:8761", "null"):
        r = upload(c, headers={**W, "Origin": origin})
        assert r.status_code == 403 and "Origin" in r.json()["detail"], origin
    for origin in ("http://127.0.0.1:8750", "http://localhost:8750"):
        assert upload(c, headers={**W, "Origin": origin}).status_code == 200, origin
    r = upload(c, headers={"Origin": "http://127.0.0.1:8750"})
    assert r.status_code == 403 and "X-Anora" in r.json()["detail"]
    assert upload(c, headers={"X-Anora": "yes"}).status_code == 403
    r = upload(c, body=b"code,pop\n" + b"x,1\n" * 300)
    assert r.status_code == 413 and "limit is 1,000" in r.json()["detail"]
    for method in ("put", "delete", "patch"):
        assert getattr(c, method)("/api/datasets/pop/verdicts").status_code == 403, method
    assert c.get("/api/datasets").status_code == 200                       # reads need no header
    assert c.post("/api/datasets?filename=a.csv", content=CSV, headers={**W, "Host": "evil.example"}).status_code == 400


def test_match_verdicts_import_and_layer(setup):
    p, c = setup
    sha = upload(c).json()["sha256"]
    r = c.post("/api/datasets/pop/match", headers=W,
               json={"sha256": sha, "filename": "pop.csv", "level": 2, "key_column": "code", "by": "code"})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["unresolved"] == 1 and t["failed"] and not t["layer"] and t["left_out"] == ["label"]
    rows = {x["source_key"]: x for x in t["rows"]}
    assert rows["XX1a"]["how"] == "exact_code" and rows["xx2f"]["how"] == "unmatched"
    assert rows["xx2f"]["suggestions"][0]["unit_id"] == "XX2f"
    assert (p.folder / "recipes" / "pop.toml").is_file()
    assert c.post("/api/datasets/pop/import", headers=W).json()["failed"]

    r = c.put("/api/datasets/pop/verdicts", headers=W,
              json={"verdicts": [{"source_key": "xx2f", "source_parent": "", "unit_id": "XX2f"}]})
    assert r.status_code == 200 and r.json()["unresolved"] == 0
    assert rc.read_matches(p, "pop")[("xx2f", "")]["how"] == "confirmed"              # persisted
    bad = c.put("/api/datasets/pop/verdicts", headers=W, json={"verdicts": [{"source_key": "xx2f"}]})
    assert bad.status_code == 400                                         # unit_id must be stated, even null
    bad = c.put("/api/datasets/pop/verdicts", headers=W,
                json={"verdicts": [{"source_key": "xx2f", "unit_id": "XX9z"}]})
    assert bad.status_code == 400 and "no unit 'XX9z'" in bad.json()["detail"]
    bad = c.put("/api/datasets/pop/verdicts", headers=W, json={"verdicts": [
        {"source_key": "xx2f", "unit_id": None}, {"source_key": "xx2f", "unit_id": "XX9z"}]})
    assert bad.status_code == 400 and rc.read_matches(p, "pop")[("xx2f", "")]["how"] == "confirmed"   # all or none

    r = c.post("/api/datasets/pop/import", headers=W)
    assert r.status_code == 200 and not r.json()["failed"] and r.json()["layer"]
    (d,) = c.get("/api/datasets").json()
    assert d["key"] == "pop" and d["level"] == 2 and d["matches"] == {"confirmed": 1, "exact_code": 2}
    assert d["layer"] and not d["failed"] and [x["check"] for x in d["checks"]][:2] == ["rows_read", "keys"]

    r = c.get("/api/datasets/pop/layer/pop?level=2")
    assert r.status_code == 200
    assert r.json() == {u: {"XX1a": 10.0, "XX2b": 20.0, "XX2f": 30.0}.get(u) for u in L2}
    tag = r.headers["etag"]
    assert c.get("/api/datasets/pop/layer/pop?level=2", headers={"If-None-Match": tag}).status_code == 304
    assert c.get("/api/datasets/pop/layer/pop?level=1").status_code == 404
    assert c.get("/api/datasets/pop/layer/label?level=2").status_code == 404
    assert c.get("/api/datasets/nope/layer/pop?level=2").status_code == 404

    # Re-matching the dataset's own file (no upload) replays the saved verdict.
    (p.folder / "build" / "graph.json").unlink(missing_ok=True)
    r = c.post("/api/datasets/pop/match", headers=W, json={"level": 2, "key_column": "code", "by": "code"})
    assert r.status_code == 200 and r.json()["unresolved"] == 0 and r.json()["layer"]
    from anora import graph
    assert "dataset:pop" in graph.read_record(p)              # as /add: `anora rebuild` sees it up to date


def test_names(setup):
    p, c = setup
    sha = upload(c).json()["sha256"]
    c.post("/api/datasets/pop/match", headers=W,
           json={"sha256": sha, "filename": "pop.csv", "level": 2, "key_column": "code", "by": "code"})
    assert c.put("/api/datasets/pop/names", json={"title": "Population"}).status_code == 403     # the write guard
    r = c.put("/api/datasets/pop/names", headers=W, json={"title": "Population, 2023", "labels": {"pop": "People"}})
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "Population, 2023" and r.json()["columns"][0]["label"] == "People"
    assert rc.read_recipe(p, "pop").title == "Population, 2023"                             # persisted
    r = c.put("/api/datasets/pop/names", headers=W, json={"labels": {"pop": ""}})           # the title is kept
    assert r.json()["title"] == "Population, 2023" and r.json()["columns"][0]["label"] == ""
    for body in ({"title": 3}, {"labels": ["pop"]}, {"labels": {"pop": None}}):
        assert c.put("/api/datasets/pop/names", headers=W, json=body).status_code == 400, body
    bad = c.put("/api/datasets/pop/names", headers=W, json={"labels": {"nope": "x"}})
    assert bad.status_code == 400 and "no column 'nope'" in bad.json()["detail"]
    assert c.put("/api/datasets/nope/names", headers=W, json={"title": "x"}).status_code == 404


def test_match_errors(setup):
    _, c = setup
    sha = upload(c).json()["sha256"]
    for body, status in (({"sha256": "../x", "filename": "pop.csv", "level": 2, "key_column": "code"}, 400),
                         ({"sha256": "0" * 64, "filename": "pop.csv", "level": 2, "key_column": "code"}, 404),
                         ({"sha256": sha, "filename": "pop.csv", "key_column": "code"}, 400),
                         ({"sha256": sha, "filename": "pop.csv", "level": 2, "key_column": "nope"}, 400),
                         ({"level": 2, "key_column": "code"}, 404)):
        r = c.post("/api/datasets/pop/match", headers=W, json=body)
        assert r.status_code == status, (body, r.text)
    r = c.post(f"/api/datasets/{'frame'}/match", headers=W,
               json={"sha256": sha, "filename": "pop.csv", "level": 2, "key_column": "code"})
    assert r.status_code == 400 and "reserved" in r.json()["detail"]


def test_matching_a_workbook_again_keeps_its_sheet_and_verdicts(setup, tmp_path):
    """The page's Review button posts /match with no sheet: the same workbook keeps the sheet it was added from."""
    import pandas as pd
    p, c = setup
    x = tmp_path / "two.xlsx"
    with pd.ExcelWriter(x) as w:
        pd.DataFrame({"name": ["zzz", "yyy"], "v": [1, 2]}).to_excel(w, sheet_name="A", index=False)
        pd.DataFrame({"name": ["Unit XX1a", "Typo Name"], "v": [5, 6]}).to_excel(w, sheet_name="B", index=False)
    rc.add_dataset(p, x, key="two", level=2, key_column="name", by="name", sheet="B")
    rc.set_verdict(p, "two", "Typo Name", "XX2b")
    r = c.post("/api/datasets/two/match", headers=W, json={"level": 2, "key_column": "name", "by": "name",
                                                            "columns": ["v"]})
    assert r.status_code == 200, r.text
    assert rc.read_recipe(p, "two").sheet == "B"
    assert {k[0]: v["how"] for k, v in rc.read_matches(p, "two").items()} == {"Unit XX1a": "exact_name",
                                                                               "Typo Name": "confirmed"}


def test_the_list_answers_while_an_import_holds_the_write_lock(setup):
    """An import holds project.WRITE for minutes; GET /api/datasets reads the atomically written files without it."""
    import threading

    from anora import project as proj
    _, c = setup
    held, done = threading.Event(), threading.Event()

    def hold():
        with proj.WRITE:
            held.set()
            done.wait(30)

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        held.wait(10)
        got = []
        reader = threading.Thread(target=lambda: got.append(c.get("/api/datasets")))
        reader.start()
        reader.join(10)
        assert got and got[0].status_code == 200 and got[0].json() == []
    finally:
        done.set()
        holder.join()


def test_a_frame_folder_has_no_datasets(frame_dir, tmp_path):
    with TestClient(create_app(frame_dir, web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/datasets").status_code == 404
        assert upload(c).status_code == 404
