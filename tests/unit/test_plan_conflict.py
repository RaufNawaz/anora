"""A stale Plan view cannot overwrite a newer plan (PLAN_1_0 0.1 Alpha gate, "no data-loss bug").

GET /api/plan gives file_sha256, the SHA-256 of analyses/plan.toml's bytes (null when there is none). PUT /api/plan
and POST /api/plan/amend with a plan need base_sha256, the file_sha256 the client read (null: it saw no plan); a
different file on disk is a 409 and nothing is written, and a body without the key is refused. POST /api/plan/seal
takes the same base when it is sent. The case it guards: "Add to plan" on the Test form, then Save in a Plan view
opened earlier, which used to drop the added test.
"""
from __future__ import annotations

import hashlib
import shutil
import threading
import time

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make

from anora.analysis import log as lg
from anora.analysis import prereg as pr
from anora.analysis.context import project_context_for
from anora.server.app import create_app


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("planconflict"))


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    return r


@pytest.fixture
def client(root, tmp_path):
    with TestClient(create_app(root, web_dist=tmp_path / "dist"), base_url=BASE) as c:
        yield c


def body(*statements, **kw) -> dict:
    """A draft plan with one test per statement (each its own specification)."""
    ses = ["hc1", "classical", "hc3"]
    return {"title": "T", "authors": "", "known": "", "blind": False,
            "tests": [{"statement": s, "spec": sp.spec(se=ses[i])} for i, s in enumerate(statements)], **kw}


def on_disk(root) -> bytes | None:
    path = root / pr.PLAN
    return path.read_bytes() if path.is_file() else None


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def test_get_gives_the_file_sha256(client, root):
    assert client.get("/api/plan").json()["file_sha256"] is None
    r = client.put("/api/plan", headers=W, json=body("a", base_sha256=None))
    assert r.status_code == 200, r.text
    got = client.get("/api/plan").json()["file_sha256"]
    assert got == sha(on_disk(root)) == r.json()["file_sha256"]
    # The bytes, not the plan's content hash: a comment changes it.
    (root / pr.PLAN).write_bytes(b"# a note\n" + on_disk(root))
    assert client.get("/api/plan").json()["file_sha256"] == sha(on_disk(root)) != got
    assert pr.file_sha256(root) == sha(on_disk(root))


def test_first_write_with_a_null_base(client, root):
    r = client.put("/api/plan", headers=W, json=body("a", base_sha256=None))
    assert r.status_code == 200, r.text
    assert [t["statement"] for t in pr.read_plan(root)["tests"]] == ["a"]


def test_matching_base_is_written(client, root):
    first = client.put("/api/plan", headers=W, json=body("a", base_sha256=None)).json()["file_sha256"]
    r = client.put("/api/plan", headers=W, json=body("a", "b", base_sha256=first))
    assert r.status_code == 200, r.text
    assert [t["statement"] for t in pr.read_plan(root)["tests"]] == ["a", "b"]


def test_stale_base_is_409_and_the_file_unchanged(client, root):
    first = client.put("/api/plan", headers=W, json=body("a", base_sha256=None)).json()["file_sha256"]
    assert client.put("/api/plan", headers=W, json=body("a", "b", base_sha256=first)).status_code == 200
    before = on_disk(root)
    r = client.put("/api/plan", headers=W, json=body("c", base_sha256=first))
    assert r.status_code == 409
    assert "changed since" in r.json()["detail"]
    assert on_disk(root) == before


def test_null_base_with_an_existing_file_is_409(client, root):
    assert client.put("/api/plan", headers=W, json=body("a", base_sha256=None)).status_code == 200
    before = on_disk(root)
    r = client.put("/api/plan", headers=W, json=body("c", base_sha256=None))
    assert r.status_code == 409
    assert on_disk(root) == before


@pytest.mark.parametrize("exists", [False, True])
def test_missing_base_key_is_refused(client, root, exists):
    if exists:
        assert client.put("/api/plan", headers=W, json=body("a", base_sha256=None)).status_code == 200
    before = on_disk(root)
    r = client.put("/api/plan", headers=W, json=body("c"))
    assert r.status_code == 422
    assert "base_sha256" in r.json()["detail"]
    assert on_disk(root) == before


def test_add_to_plan_then_a_stale_save(client, root):
    """The bug: the Plan view opened first, Add to plan from the Test form, then the view's Save."""
    assert client.put("/api/plan", headers=W, json=body("a", base_sha256=None)).status_code == 200
    view = client.get("/api/plan").json()                    # the Plan view loads
    added = client.get("/api/plan").json()                   # addToPlan reads, then writes with that base
    tests = [{"statement": t["statement"], "spec": t["spec"], "id": t["id"]} for t in added["plan"]["tests"]]
    r = client.put("/api/plan", headers=W, json={**body(), "tests": [*tests, body("x", "added")["tests"][1]],
                                                 "base_sha256": added["file_sha256"]})
    assert r.status_code == 200, r.text
    stale = {**body(), "title": "Edited in the view", "base_sha256": view["file_sha256"],
             "tests": [{"statement": t["statement"], "spec": t["spec"], "id": t["id"]} for t in view["plan"]["tests"]]}
    assert client.put("/api/plan", headers=W, json=stale).status_code == 409
    assert [t["statement"] for t in client.get("/api/plan").json()["plan"]["tests"]] == ["a", "added"]


def test_a_write_during_the_get_leaves_its_pair_stale(client, root, monkeypatch):
    """GET's plan and file_sha256 come from one read of plan.toml: a write that lands while GET works out the state
    (another tab's Add to plan) must not give the old plan with the new file's hash, whose Save would then pass."""
    assert client.put("/api/plan", headers=W, json=body("a", base_sha256=None)).status_code == 200
    state, fired = pr.state, []

    def state_then_a_write(r):
        out = state(r)
        if not fired:
            fired.append(1)
            pr.replace_plan(r, None, body("a", "added"), pr.file_sha256(r))
        return out

    monkeypatch.setattr(pr, "state", state_then_a_write)
    view = client.get("/api/plan").json()
    monkeypatch.setattr(pr, "state", state)
    assert fired and [t["statement"] for t in view["plan"]["tests"]] == ["a"]
    stale = {**body(), "title": "Edited in the view", "base_sha256": view["file_sha256"],
             "tests": [{"statement": t["statement"], "spec": t["spec"], "id": t["id"]} for t in view["plan"]["tests"]]}
    assert client.put("/api/plan", headers=W, json=stale).status_code == 409
    assert [t["statement"] for t in pr.read_plan(root)["tests"]] == ["a", "added"]


def test_put_gives_the_hash_of_what_it_wrote(client, root, monkeypatch):
    """PUT's file_sha256 is the hash of the bytes it wrote, not of whatever plan.toml holds by the time it answers."""
    state, written = pr.state, []

    def a_write_then_state(r):
        written.append(on_disk(r))                            # what the PUT wrote; then another writer's file
        pr.proj.write_text(r / pr.PLAN, 'title = "later"\n')
        return state(r)

    monkeypatch.setattr(pr, "state", a_write_then_state)
    r = client.put("/api/plan", headers=W, json=body("a", base_sha256=None))
    monkeypatch.setattr(pr, "state", state)
    assert r.status_code == 200, r.text
    assert r.json()["file_sha256"] == sha(written[0]) != pr.file_sha256(root)


def test_two_new_tests_in_one_save(client, root):
    """Two tests without ids (the Plan view's two added specifications, saved at once) were refused as "two planned
    tests are called None"; they are numbered."""
    r = client.put("/api/plan", headers=W, json=body("a", "b", base_sha256=None))
    assert r.status_code == 200, r.text
    assert [t["id"] for t in pr.read_plan(root)["tests"]] == ["p1", "p2"]
    with pytest.raises(pr.PlanError, match="two planned tests are called p1"):
        pr._normal({"tests": [{"id": "p1", "statement": "a", "spec": {}}, {"id": "p1", "statement": "b", "spec": {}}]})


def test_replace_plan_refuses_a_stale_base(root):
    ctx = project_context_for(root)
    pr.replace_plan(root, ctx, body("a"), None)
    before = on_disk(root)
    with pytest.raises(pr.PlanConflict):
        pr.replace_plan(root, ctx, body("b"), sha(b"something else"))
    with pytest.raises(pr.PlanConflict):
        pr.replace_plan(root, ctx, body("b"), None)
    assert on_disk(root) == before
    assert issubclass(pr.PlanConflict, pr.PlanState)          # the routes' 409


def test_two_saves_from_one_base_one_wins(root, monkeypatch):
    """The check and the write are one step: a second save from the same base, made while the first is writing,
    is refused rather than written over it."""
    ctx = project_context_for(root)
    pr.replace_plan(root, ctx, body("a"), None)
    base = pr.file_sha256(root)
    write = pr._write

    def slow(project_dir, plan):
        time.sleep(0.3)
        return write(project_dir, plan)

    monkeypatch.setattr(pr, "_write", slow)
    out: list = []

    def save(s):
        try:
            pr.replace_plan(root, ctx, body("a", s), base)
            out.append(s)
        except pr.PlanConflict:
            out.append("conflict")

    ts = [threading.Thread(target=save, args=(s,)) for s in ("b", "c")]
    for t in ts:
        t.start()
        time.sleep(0.05)
    for t in ts:
        t.join()
    assert sorted(out) == ["b", "conflict"]
    assert [t["statement"] for t in pr.read_plan(root)["tests"]] == ["a", "b"]


def test_amend_with_a_plan_needs_its_base(client, root):
    first = client.put("/api/plan", headers=W, json=body("a", base_sha256=None)).json()["file_sha256"]
    assert client.post("/api/plan/seal", headers=W, json={"base_sha256": first}).status_code == 200
    sealed = client.get("/api/plan").json()["file_sha256"]
    before, log = on_disk(root), (root / lg.LOG).read_bytes()
    plan = body("a", "b")
    r = client.post("/api/plan/amend", headers=W, json={"reason": "r", "plan": plan})
    assert r.status_code == 422 and "base_sha256" in r.json()["detail"]
    r = client.post("/api/plan/amend", headers=W, json={"reason": "r", "plan": plan, "base_sha256": sha(b"stale")})
    assert r.status_code == 409
    assert on_disk(root) == before and (root / lg.LOG).read_bytes() == log
    r = client.post("/api/plan/amend", headers=W, json={"reason": "r", "plan": plan, "base_sha256": sealed})
    assert r.status_code == 200, r.text
    assert [t["statement"] for t in pr.read_plan(root)["tests"]] == ["a", "b"]


def test_amend_without_a_plan_records_the_file_as_it_is(client, root):
    assert client.put("/api/plan", headers=W, json=body("a", base_sha256=None)).status_code == 200
    assert client.post("/api/plan/seal", headers=W).status_code == 200      # no body: the CLI's seal, as before
    path = root / pr.PLAN
    path.write_text(path.read_text(encoding="utf-8").replace('se = "hc1"', 'se = "classical"'), encoding="utf-8")
    seen = client.get("/api/plan").json()["file_sha256"]
    path.write_text(path.read_text(encoding="utf-8").replace("title = ", "# edited again\ntitle = "), encoding="utf-8")
    r = client.post("/api/plan/amend", headers=W, json={"reason": "edited by hand", "base_sha256": seen})
    assert r.status_code == 409                                              # the file changed again since it was read
    r = client.post("/api/plan/amend", headers=W, json={"reason": "edited by hand"})
    assert r.status_code == 200, r.text


def test_seal_with_a_stale_base_seals_nothing(client, root):
    first = client.put("/api/plan", headers=W, json=body("a", base_sha256=None)).json()["file_sha256"]
    assert client.put("/api/plan", headers=W, json=body("a", "b", base_sha256=first)).status_code == 200
    before, log = on_disk(root), (root / lg.LOG).read_bytes() if (root / lg.LOG).is_file() else None
    r = client.post("/api/plan/seal", headers=W, json={"base_sha256": first})
    assert r.status_code == 409 and "changed since" in r.json()["detail"]
    assert on_disk(root) == before
    assert ((root / lg.LOG).read_bytes() if (root / lg.LOG).is_file() else None) == log
    assert not client.get("/api/plan").json()["state"]["sealed"]
