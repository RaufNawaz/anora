"""The /api/code routes (anora.server.code_routes; the table in docs/PLAN_WORKBENCH_CONTRACT.md): each answers as
the contract says, errors as {"detail"} with 400, 404, 409 or 403, and every write route is refused without the
X-Anora: 1 header or from another Origin."""
from __future__ import annotations

import shutil
import time

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make

from anora.analysis import prereg as pr
from anora.analysis.context import project_context_for
from anora.server.app import create_app

FINE = sp.FINE_KEY
WRITES = [("put", "/api/code/language", {"language": "python"}),
          ("put", "/api/code/file", {"path": "code/a.py", "text": "", "base_sha256": None}),
          ("post", "/api/code/file", {"path": "code/a.py", "unit": None}),
          ("post", "/api/code/rename", {"from": "code/a.py", "to": "code/b.py"}),
          ("delete", "/api/code/file?path=code/a.py", None),
          ("post", "/api/code/run", {"path": "code/a.py"}),
          ("post", "/api/code/keep", {"run": "0" * 12, "picks": []}),
          ("post", "/api/code/add-to-main", {"path": "code/a.py", "write": False, "base_sha256": None}),
          ("post", "/api/code/run-all", None)]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("wbs") / "p")


@pytest.fixture
def client(built, tmp_path):
    root = tmp_path / "p"
    shutil.copytree(built, root)
    (root / "recipes" / "census.toml").unlink()        # no level: anora.graph cannot read it (as test_workbench_run)
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        yield root, c


def finished(c, run_id: str, limit: float = 120) -> dict:
    """GET /runs/{id} until the run is no longer running."""
    t0 = time.time()
    while time.time() - t0 < limit:
        r = c.get(f"/api/code/runs/{run_id}").json()
        assert isinstance(r["new"], list) and isinstance(r["refused"], list), r      # the page reads both while it runs
        if r["state"] != "running":
            return r
        time.sleep(0.2)
    raise AssertionError(f"run {run_id} not finished in {limit} s")


def test_every_write_route_is_refused_without_the_header_or_from_another_origin(client):
    root, c = client
    for method, path, body in WRITES:
        kw = {} if body is None else {"json": body}
        r = c.request(method.upper(), path, **kw)
        assert r.status_code == 403 and "X-Anora" in r.json()["detail"], path
        r = c.request(method.upper(), path, headers={**W, "Origin": "http://evil.example"}, **kw)
        assert r.status_code == 403 and "Origin" in r.json()["detail"], path
    assert not (root / "code").exists() and "[code]" not in (root / "anora.toml").read_text(encoding="utf-8")


def test_the_code_routes_from_the_language_to_run_all(client):
    root, c = client
    s = c.get("/api/code/state").json()
    assert s["language"] is None and "python" in s["available"] and FINE in [u["key"] for u in s["units"]]
    assert c.put("/api/code/language", headers=W, json={"language": "cobol"}).status_code == 400
    s = c.put("/api/code/language", headers=W, json={"language": "python"}).json()
    assert s["ext"] == ".py" and {"key": FINE, "main": f"code/main_{FINE}.py", "main_exists": False}.items() <= next(
        u for u in s["units"] if u["key"] == FINE).items()

    # Files: made, read, written, renamed, deleted; paths outside code/ or the project refused.
    r = c.post("/api/code/file", headers=W, json={"path": "code/gap.py", "unit": FINE})
    assert r.status_code == 201 and r.json()["unit"] == FINE and r.json()["writable"] is True
    assert c.post("/api/code/file", headers=W, json={"path": "code/gap.py", "unit": FINE}).status_code == 409
    f = c.get("/api/code/file", params={"path": "code/gap.py"}).json()
    w = c.put("/api/code/file", headers=W, json={"path": "code/gap.py", "base_sha256": f["sha256"],
                                                  "text": f["text"] + 'd["gap"] = d["welfare"] - d["lights"]\n'})
    assert w.status_code == 200 and w.json()["path"] == "code/gap.py"
    assert c.put("/api/code/file", headers=W, json={"path": "code/gap.py", "text": "",
                                                     "base_sha256": f["sha256"]}).status_code == 409
    for bad in ("../x.py", "anora.toml", "/etc/passwd"):
        r = c.put("/api/code/file", headers=W, json={"path": bad, "text": "", "base_sha256": None})
        assert r.status_code == 400 and r.json()["detail"], bad
    assert c.get("/api/code/file", params={"path": "../anora.toml"}).status_code == 400
    assert c.get("/api/code/file", params={"path": "code/none.py"}).status_code == 404
    assert "code/gap.py" in [e["path"] for e in c.get("/api/code/tree").json()["entries"]]
    c.post("/api/code/file", headers=W, json={"path": "code/notes/n.md", "unit": None})
    assert c.post("/api/code/rename", headers=W, json={"from": "code/notes/n.md", "to": "code/notes/m.md"}).json() \
        == {"path": "code/notes/m.md"}
    assert c.delete("/api/code/file", headers=W, params={"path": "code/notes/m.md"}).status_code == 204
    assert c.delete("/api/code/file", headers=W, params={"path": "code/notes/m.md"}).status_code == 404

    # Run, read the result, keep.
    r = c.post("/api/code/run", headers=W, json={"path": "code/gap.py"})
    assert r.status_code == 202
    run = finished(c, r.json()["id"])
    assert run["state"] == "done" and [x["name"] for x in run["new"]] == ["gap"]
    assert c.post("/api/code/run", headers=W, json={"path": "anora.toml"}).status_code == 400
    assert c.post("/api/code/run", headers=W, json={"path": "code/none.py"}).status_code == 404
    assert c.get("/api/code/runs/abc").status_code == 404
    assert c.post("/api/code/keep", headers=W, json={"run": run["id"], "picks": [{"name": "gap", "label": ""}]}) \
        .status_code == 400
    r = c.post("/api/code/keep", headers=W, json={"run": run["id"], "picks": [{"name": "gap", "label": "G"}]})
    assert r.json() == {"kept": ["gap"]}

    # Add to main (shown, then written), and run all.
    shown = c.post("/api/code/add-to-main", headers=W, json={"path": "code/gap.py", "write": False}).json()
    assert shown["before"] == "" and shown["sha256"] is None and not (root / shown["main"]).exists()
    done = c.post("/api/code/add-to-main", headers=W, json={"path": "code/gap.py", "write": True,
                                                            "base_sha256": shown["sha256"]}).json()
    assert (root / done["main"]).is_file()
    assert c.post("/api/code/add-to-main", headers=W, json={"path": "code/gap.py", "write": True,
                                                            "base_sha256": "0" * 64}).status_code == 409
    r = c.post("/api/code/run-all", headers=W)
    assert r.status_code == 202 and len(r.json()["ids"]) == 1
    assert finished(c, r.json()["ids"][0])["path"] == done["main"]

    # While the plan blinds welfare, a run of a file naming it is withheld.
    pr.draft(root, title="T", blind=True)
    pr.add_test(root, project_context_for(root), sp.spec())
    r = c.get(f"/api/code/runs/{run['id']}")
    assert r.status_code == 403 and "welfare" in r.json()["detail"]


def test_a_frame_folder_has_no_code(tmp_path, built):
    shutil.copytree(built / "build" / "frame", tmp_path / "f")
    with TestClient(create_app(tmp_path / "f", web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/code/state").status_code == 404
