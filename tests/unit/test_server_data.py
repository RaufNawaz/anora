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
    # Not UTF-8: the preview names the reading it found (PLAN_1_0 0.2); an import that does not state it is refused.
    latin = upload(c, name="latin.csv", body="code,pop\nSão,1\n".encode("cp1252")).json()
    assert latin["dialect"]["encoding"] == "latin-1" and latin["rows"] == [["São", "1"]]
    r = c.post("/api/datasets/latin/match", headers=W, json={"sha256": latin["sha256"], "filename": "latin.csv",
                                                             "level": 2, "key_column": "code"})
    assert r.status_code == 400 and r.json()["detail"].startswith("latin.csv is not UTF-8")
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
    assert r.status_code == 413 and "over the 1,000 bytes" in r.json()["detail"]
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

    r = c.post("/api/datasets/pop/import", headers=W)
    assert r.status_code == 200 and not r.json()["failed"] and r.json()["layer"]
    (d,) = c.get("/api/datasets").json()
    assert d["key"] == "pop" and d["level"] == 2 and d["matches"] == {"confirmed": 1, "exact_code": 2}
    assert d["layer"] and not d["failed"] and [x["check"] for x in d["checks"]][:2] == ["rows_read", "keys"]

    r = c.get("/api/layers/pop/pop?level=2")
    assert r.status_code == 200
    assert r.json() == {u: {"XX1a": 10.0, "XX2b": 20.0, "XX2f": 30.0}.get(u) for u in L2}
    tag = r.headers["etag"]
    assert c.get("/api/layers/pop/pop?level=2", headers={"If-None-Match": tag}).status_code == 304
    assert c.get("/api/layers/pop/pop?level=1").status_code == 404
    assert c.get("/api/layers/pop/label?level=2").status_code == 404
    assert c.get("/api/layers/nope/pop?level=2").status_code == 404

    # Re-matching the dataset's own file (no upload) replays the saved verdict.
    r = c.post("/api/datasets/pop/match", headers=W, json={"level": 2, "key_column": "code", "by": "code"})
    assert r.status_code == 200 and r.json()["unresolved"] == 0 and r.json()["layer"]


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


def test_a_frame_folder_has_no_datasets(frame_dir, tmp_path):
    with TestClient(create_app(frame_dir, web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/datasets").status_code == 404
        assert upload(c).status_code == 404


def test_a_parent_value_is_mapped_with_one_request_listing_its_rows_first(setup):
    # Decision 18: the file spells province XX1 "W" and XX2 "E"; "Unit XX2e" is fuzzy ("Unit XX2ee").
    p, c = setup
    body = b"name,prov,pop\nUnit XX1a,W,1\nUnit XX1c,W,2\nUnit XX2b,E,3\nUnit XX2ee,E,4\n"
    sha = upload(c, name="nt.csv", body=body).json()["sha256"]
    t = c.post("/api/datasets/nt/match", headers=W, json={"sha256": sha, "filename": "nt.csv", "level": 2,
                                                          "key_column": "name", "by": "name",
                                                          "parent_column": "prov"}).json()
    assert t["unresolved"] == 4
    got = {x["source_parent"]: x for x in c.get("/api/datasets/nt/parents").json()["parents"]}
    assert got["W"]["choices"] == [{"unit_id": "XX1", "name": "Unit XX1", "turns_exact": ["Unit XX1a", "Unit XX1c"]}]
    assert got["E"]["choices"][0]["turns_exact"] == ["Unit XX2b"]
    assert c.post("/api/datasets/nt/parents", json={"source_parent": "W", "unit_id": "XX1"}).status_code == 403
    r = c.post("/api/datasets/nt/parents", headers=W, json={"source_parent": "W", "unit_id": "XX1"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["verdict"]["rows"] == ["Unit XX1a", "Unit XX1c"] and d["unresolved"] == 2
    assert [(x["source_key"], x["how"], x["unit_id"]) for x in d["rows"]] == [
        ("Unit XX1a", "exact_name", "XX1a"), ("Unit XX1c", "exact_name", "XX1c")]
    assert [x["source_parent"] for x in d["parents"]] == ["E"]
    assert [(m["source_parent"], m["unit_id"]) for m in d["maps"]] == [("W", "XX1")]
    assert rc.parents_path(p, "nt").is_file()
    r = c.post("/api/datasets/nt/parents", headers=W, json={"source_parent": "E", "unit_id": "XX9"})
    assert r.status_code == 400 and "no unit 'XX9'" in r.json()["detail"]
    assert c.post("/api/datasets/nt/parents", headers=W, json={"source_parent": "E"}).status_code == 400
    assert c.get("/api/datasets/nope/parents").status_code == 404
    r = c.delete("/api/datasets/nt/parents", headers=W, params={"source_parent": "W"})
    assert r.status_code == 200 and [x["source_key"] for x in r.json()["rows"]] == ["Unit XX1a", "Unit XX1c"]
    assert r.json()["unresolved"] == 4 and r.json()["maps"] == [] and not rc.parents_path(p, "nt").exists()
    assert r.json()["rows"][0]["suggestions"]                    # to decide again, with its suggestions


def test_parent_mapping_and_verdicts_rewrite_the_matches_under_one_lock(setup, monkeypatch):
    # The parents routes (ingest_routes) and the verdicts route (app.py) both rewrite matches/<key>.tsv: under two
    # locks a verdict landing inside a mapping's read-and-rewrite was lost. Each now runs under app.py's lock.
    p, c = setup
    body = b"name,prov,pop\nUnit XX1a,W,1\nUnit XX1c,W,2\nUnit XX2b,E,3\nUnit XX2ee,E,4\n"
    sha = upload(c, name="nt.csv", body=body).json()["sha256"]
    c.post("/api/datasets/nt/match", headers=W, json={"sha256": sha, "filename": "nt.csv", "level": 2,
                                                      "key_column": "name", "by": "name", "parent_column": "prov"})
    lock, held = c.app.state.dataset_write_lock, []
    for name in ("map_parent", "unmap_parent", "set_verdict", "parent_proposals"):
        real = getattr(rc, name)
        monkeypatch.setattr(rc, name, lambda *a, _f=real, _n=name, **k: (held.append((_n, lock.locked())), _f(*a, **k))[1])
    assert c.get("/api/datasets/nt/parents").status_code == 200
    assert c.post("/api/datasets/nt/parents", headers=W, json={"source_parent": "W", "unit_id": "XX1"}).status_code == 200
    assert c.put("/api/datasets/nt/verdicts", headers=W, json={"verdicts": [
        {"source_key": "Unit XX2ee", "source_parent": "E", "unit_id": "XX2e"}]}).status_code == 200
    assert c.delete("/api/datasets/nt/parents", headers=W, params={"source_parent": "W"}).status_code == 200
    assert {n for n, _ in held} == {"map_parent", "unmap_parent", "set_verdict", "parent_proposals"}
    assert all(h for _, h in held), held
    rows = rc.read_matches(p, "nt")
    assert next(v for v in rows.values() if v["source_key"] == "Unit XX2ee")["how"] == "confirmed"


def _imported(p, c):
    """pop imported with its one unresolved key confirmed: recipe, verdicts, checks, layer, source copy."""
    sha = upload(c).json()["sha256"]
    c.post("/api/datasets/pop/match", headers=W,
           json={"sha256": sha, "filename": "pop.csv", "level": 2, "key_column": "code", "by": "code"})
    c.put("/api/datasets/pop/verdicts", headers=W,
          json={"verdicts": [{"source_key": "xx2f", "source_parent": "", "unit_id": "XX2f"}]})
    assert c.post("/api/datasets/pop/import", headers=W).json()["layer"]


def _files(root):
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in sorted(root.rglob("*"))
            if f.is_file() and f.name != "log.lock"}


def test_discard_an_unused_import_and_undo_it(setup):
    # Decision 5: an import no logged test used is discarded (DELETE), its files moved to build/discarded/<date>/,
    # and Undo (POST .../restore) puts every one back byte-identical.
    p, c = setup
    _imported(p, c)
    before = _files(p.folder)
    u = c.get("/api/datasets/usage").json()
    assert u == {"datasets": {"pop": {"tests": [], "planned": [], "needed_by": [], "made_from": [], "retired": None,
                                      "graph_error": None, "discard": None}}, "discarded": []}
    assert c.delete("/api/datasets/pop").status_code == 403                       # the write guard
    r = c.delete("/api/datasets/pop", headers=W)
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["key"] == "pop" and m["folder"].startswith("build/discarded/") and len(m["files"]) == 5
    assert c.get("/api/datasets").json() == []                                    # the rail's dot goes with it
    u = c.get("/api/datasets/usage").json()
    assert u["datasets"] == {} and [(d["key"], d["folder"]) for d in u["discarded"]] == [("pop", m["folder"])]
    assert c.delete("/api/datasets/pop", headers=W).status_code == 404
    r = c.post("/api/datasets/pop/restore", headers=W)
    assert r.status_code == 200 and r.json()["restored"] == "discarded"
    assert _files(p.folder) == before
    assert c.post("/api/datasets/pop/restore", headers=W).status_code == 404       # nothing left to put back
    assert c.post("/api/datasets/pop/retire", headers=W).status_code == 409        # unused: discard, not retire


def test_a_dataset_a_logged_test_used_is_retired_not_discarded(setup):
    from anora.analysis.log import append, data_id_full
    from anora.analysis.verify_log import verify
    p, c = setup
    _imported(p, c)
    full = data_id_full(p.folder, ["pop"])
    append(p.folder, {"id": "t-1", "spec": {"y": {"key": "pop", "tf": "none"}, "x": [], "c": []},
                      "dataId": full[:14], "dataIdFull": full})
    u = c.get("/api/datasets/usage").json()["datasets"]["pop"]
    assert u["tests"] == [{"id": "t-1", "hidden": False, "via": None}]
    assert u["discard"] == "logged test t-1 used it"
    r = c.delete("/api/datasets/pop", headers=W)
    assert r.status_code == 409 and "t-1" in r.json()["detail"] and "retire" in r.json()["detail"]
    assert rc.recipe_path(p, "pop").is_file()
    r = c.post("/api/datasets/pop/retire", headers=W)
    assert r.status_code == 200 and r.json()["key"] == "pop"
    (d,) = c.get("/api/datasets").json()
    assert d["retired"]["key"] == "pop" and d["layer"]                            # kept, marked
    assert c.get("/api/datasets/usage").json()["datasets"]["pop"]["retired"]["key"] == "pop"
    assert c.post("/api/datasets/pop/retire", headers=W).status_code == 409
    assert verify(p.folder / "analyses" / "log.jsonl")[0]
    r = c.post("/api/datasets/pop/restore", headers=W)
    assert r.status_code == 200 and r.json()["restored"] == "retired"
    assert c.get("/api/datasets").json()[0]["retired"] is None


def test_a_read_only_project_discards_and_retires_nothing(frame_dir, tmp_path):
    p = make_project(tmp_path / "p", frame_dir)
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        _imported(p, c)
    p.toml_path.write_text(p.toml_path.read_text(encoding="utf-8").replace("format_version = 1", "format_version = 3"),
                           encoding="utf-8", newline="\n")
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        for r in (c.delete("/api/datasets/pop", headers=W), c.post("/api/datasets/pop/retire", headers=W),
                  c.post("/api/datasets/pop/restore", headers=W)):
            assert r.status_code == 409 and "newer Anora" in r.json()["detail"]
        assert c.get("/api/datasets/usage").status_code == 200
    assert rc.recipe_path(p, "pop").is_file()


def test_undo_takes_the_discard_its_row_names(setup):
    # Discarded twice under one key: each row's Undo sends its folder and puts back that discard.
    p, c = setup
    _imported(p, c)
    first = c.delete("/api/datasets/pop", headers=W).json()["folder"]
    _imported(p, c)
    second = c.delete("/api/datasets/pop", headers=W).json()["folder"]
    assert first != second
    r = c.post("/api/datasets/pop/restore", params={"folder": first}, headers=W)
    assert r.status_code == 200 and r.json()["folder"] == first, r.text
    assert [d["folder"] for d in c.get("/api/datasets/usage").json()["discarded"]] == [second]
    assert c.post("/api/datasets/pop/restore", params={"folder": "build/x"}, headers=W).status_code == 404


def test_an_upload_over_the_limit_names_the_command_that_adds_it_from_disk(setup):
    # PLAN_1_0 0.1 Alpha gate and P5 (1): the 413 for an upload says the limit and the way forward, and stores nothing.
    p, c = setup
    r = upload(c, name="big.csv", body=b"code,pop\n" + b"x,1\n" * 300)
    d = r.json()["detail"]
    assert r.status_code == 413, r.text
    assert d.startswith("big.csv is 1,209 bytes, over the 1,000 bytes limit for a file added in the page."), d
    assert "anora data add <path to big.csv> --project <the project folder>" in d and "--level and --key" in d
    assert "has no size limit" in d and "The desktop app has no anora command" in d
    assert not p.uploads_dir.is_dir() or not any(p.uploads_dir.iterdir())


def test_the_limit_is_said_in_mb():
    from anora.server.app import MAX_BODY_BYTES
    from anora.server.ingest_routes import too_large
    d = too_large("survey.dta", 312 * 2**20 + 1, MAX_BODY_BYTES)
    assert d.startswith("survey.dta is 312.1 MB, over the 200 MB limit for a file added in the page."), d
    assert "smaller than 200 MB" in d
    assert too_large("", 300 * 2**20, MAX_BODY_BYTES).startswith("The file is 300 MB, over the 200 MB")


def test_the_upload_through_the_start_screen_gets_the_same_413():
    # Under `anora start` the launcher's own WriteGuard sees /p/<id>/api/datasets first.
    from anora.server.app import WriteGuard
    guard = WriteGuard(None, max_body=1000)
    guard.session.holds = lambda *_: True
    scope = {"type": "http", "method": "POST", "path": "/p/0123456789ab/api/datasets", "query_string": b"filename=a%20b.csv",
             "headers": [(b"x-anora", b"1"), (b"content-length", b"5000")], "server": ("127.0.0.1", 8750)}
    status, detail = guard.refusal(scope)
    assert status == 413 and detail.startswith("a b.csv is 5,000 bytes, over the 1,000 bytes") and "anora data add" in detail


def test_another_route_over_the_limit_keeps_the_plain_413(setup):
    _, c = setup
    r = c.post("/api/analyses/rerun", content=b"[" + b" " * 2000 + b"]", headers=W)
    assert r.status_code == 413 and r.json()["detail"] == "refused: the body is 2,002 bytes; the limit is 1,000"


def test_the_page_has_the_same_limit_as_the_server():
    # web/src/api.ts's MAX_UPLOAD_BYTES: the page refuses a larger file before sending it (Data, Crosswalk, Log).
    import math
    import re
    from pathlib import Path

    from anora.server.app import MAX_BODY_BYTES
    api = (Path(__file__).resolve().parents[2] / "web" / "src" / "api.ts").read_text(encoding="utf-8")
    m = re.search(r"^export const MAX_UPLOAD_BYTES = ([\d *]+);$", api, re.MULTILINE)
    assert m, "api.ts has no MAX_UPLOAD_BYTES"
    assert math.prod(int(x) for x in m.group(1).split("*")) == MAX_BODY_BYTES
