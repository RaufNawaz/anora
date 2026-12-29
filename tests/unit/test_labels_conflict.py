"""The table composer cannot undo labels changed elsewhere (PLAN_1_0 0.1 Alpha gate, "no data-loss bug"; 0.4, "Table
composer and paper/labels.toml").

GET /api/paper/labels gives file_sha256, the SHA-256 of paper/labels.toml's bytes (null when there is none), from the
same read as the labels. PUT /api/paper/labels needs base_sha256, the file_sha256 the composer read (null: it saw no
file); a different file on disk is a 409 and nothing is written, and a body without the key is refused (422). The
case it guards: a second tab, or a hand edit of paper/labels.toml, while the composer is open; the composer sends its
whole {labels, order, omit}, so its next change used to put back the renames, the order and the rows left out as it
had read them.
"""
from __future__ import annotations

import hashlib
import shutil
import threading
import time

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient

from anora import paper
from anora import project as proj
from anora.analysis.context import project_context_for
from anora.analysis.log import run_and_log
from anora.frame.io import read_frame
from anora.paper import labels as lb
from anora.server.app import create_app

SHRINES = "log1p(n_shrines)"
HEADERS = {"X-Anora": "1"}
BASE = "http://127.0.0.1:8750"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("labelsconflict") / "p"
    sp.build(root)
    f = read_frame(root / "build" / "frame")
    proj.Project(folder=root, country="XXX", country_name="Testland", provider="ocha", provider_version="",
                 licence="CC BY-IGO", redistributable=True, crs=f.crs, h3_res=f.h3_res, h3_parent_res=f.h3_parent_res,
                 cell_cap=60_000, level_names=f.level_names, level_names_plural=f.level_names_plural).save()
    ctx = project_context_for(root)
    return root, [run_and_log(root, ctx, sp.spec())["id"], run_and_log(root, ctx, sp.spec(c=[]))["id"]]


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built[0], r)
    return r


@pytest.fixture
def client(root, tmp_path):
    with TestClient(create_app(root, web_dist=tmp_path / "dist"), base_url=BASE) as c:
        yield c


def body(label: str = "Shrines (log)", **kw) -> dict:
    return {"labels": {SHRINES: label}, "order": [], "omit": ["constant"], **kw}


def on_disk(root) -> bytes | None:
    path = root / lb.PATH
    return path.read_bytes() if path.is_file() else None


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def by_hand(root, label: str) -> bytes:
    """paper/labels.toml as a hand edit (or another tab) leaves it."""
    proj.write_text(root / lb.PATH, f'[labels]\n"{SHRINES}" = "{label}"\n\n[rows]\norder = ["lights"]\nomit = []\n')
    return on_disk(root)


def test_get_gives_the_file_sha256(client, root):
    r = client.get("/api/paper/labels")
    assert r.status_code == 200 and r.json()["file_sha256"] is None
    data = by_hand(root, "By hand")
    r = client.get("/api/paper/labels")
    assert r.json()["file_sha256"] == sha(data) and r.json()["labels"] == {SHRINES: "By hand"}


def test_null_base_with_no_file_is_written(client, root):
    r = client.put("/api/paper/labels", headers=HEADERS, json=body(base_sha256=None))
    assert r.status_code == 200, r.text
    assert r.json()["file_sha256"] == sha(on_disk(root)) and lb.read(root)["labels"] == {SHRINES: "Shrines (log)"}


def test_matching_base_is_written(client, root):
    first = client.put("/api/paper/labels", headers=HEADERS, json=body(base_sha256=None)).json()["file_sha256"]
    r = client.put("/api/paper/labels", headers=HEADERS, json=body("Renamed", base_sha256=first))
    assert r.status_code == 200, r.text
    assert r.json()["labels"] == {SHRINES: "Renamed"} and r.json()["file_sha256"] == sha(on_disk(root)) != first


def test_stale_base_is_409_and_the_file_unchanged(client, root):
    """The composer read the file, then it was edited by hand: the composer's next change is refused and the hand
    edit (a label, an order, no row left out) stays byte for byte."""
    first = client.put("/api/paper/labels", headers=HEADERS, json=body(base_sha256=None)).json()["file_sha256"]
    edited = by_hand(root, "By hand")
    r = client.put("/api/paper/labels", headers=HEADERS, json=body("From the composer", base_sha256=first))
    assert r.status_code == 409 and "changed" in r.json()["detail"]
    assert on_disk(root) == edited


def test_null_base_with_an_existing_file_is_409(client, root):
    """A composer that saw no file (null) cannot write over one made since."""
    edited = by_hand(root, "By hand")
    r = client.put("/api/paper/labels", headers=HEADERS, json=body(base_sha256=None))
    assert r.status_code == 409
    assert on_disk(root) == edited


@pytest.mark.parametrize("exists", [False, True])
def test_missing_base_key_is_refused(client, root, exists):
    before = by_hand(root, "By hand") if exists else None
    r = client.put("/api/paper/labels", headers=HEADERS, json=body())
    assert r.status_code == 422 and "base_sha256" in r.json()["detail"]
    assert client.put("/api/paper/labels", headers=HEADERS, json=body(base_sha256=3)).status_code == 422
    assert client.put("/api/paper/labels", headers=HEADERS, json=["labels"]).status_code == 422
    assert on_disk(root) == before


def test_a_wrong_shape_or_a_hypothesis_left_out_is_still_400(client, root, built):
    first = client.put("/api/paper/labels", headers=HEADERS, json=body(base_sha256=None)).json()["file_sha256"]
    before = on_disk(root)
    r = client.put("/api/paper/labels", headers=HEADERS, json={**body(), "omit": [SHRINES], "base_sha256": first})
    assert r.status_code == 400 and "explanatory variable" in r.json()["detail"]
    assert client.put("/api/paper/labels", headers=HEADERS, json={"labels": [], "base_sha256": first}).status_code == 400
    assert on_disk(root) == before


def test_put_answers_as_get_with_the_rows(client, root, built):
    ids = built[1]
    r = client.put(f"/api/paper/labels?ids={ids[0]}", headers=HEADERS, json=body(base_sha256=None))
    assert r.status_code == 200 and r.json()["terms"][0]["label"] == "Shrines (log)"
    assert r.json()["path"] == "paper/labels.toml"
    g = client.get(f"/api/paper/labels?ids={ids[0]}").json()
    assert g == r.json()


def test_a_write_during_the_get_leaves_its_pair_consistent(client, root, monkeypatch):
    """GET's labels and file_sha256 come from one read of paper/labels.toml: a write that lands while GET loads the
    paper (another tab's rename) must not give the old labels with the new file's hash, whose save would then pass
    and put the old labels back."""
    old = client.put("/api/paper/labels", headers=HEADERS, json=body("Old", base_sha256=None)).json()["file_sha256"]
    load, fired = paper.load, []

    def load_then_a_write(r, *a, **kw):
        out = load(r, *a, **kw)
        if not fired:
            fired.append(by_hand(r, "Other tab"))
        return out

    monkeypatch.setattr(paper, "load", load_then_a_write)
    view = client.get("/api/paper/labels").json()
    monkeypatch.setattr(paper, "load", load)
    assert fired
    pairs = [({SHRINES: "Old"}, old), ({SHRINES: "Other tab"}, sha(fired[0]))]
    assert (view["labels"], view["file_sha256"]) in pairs
    r = client.put("/api/paper/labels", headers=HEADERS,
                   json={**body("Composer"), "base_sha256": view["file_sha256"]})
    if view["file_sha256"] == old:
        assert r.status_code == 409 and on_disk(root) == fired[0]
    else:
        assert r.status_code == 200


def test_put_gives_the_hash_of_what_it_wrote(client, root, monkeypatch):
    """PUT's file_sha256 is the hash of the bytes it wrote, not of whatever paper/labels.toml holds once it answers."""
    load, written = paper.load, []

    def a_write_then_load(r, *a, **kw):
        if on_disk(r) is not None and not written:
            written.append(on_disk(r))                    # what the PUT wrote; then another writer's file
            by_hand(r, "Later")
        return load(r, *a, **kw)

    monkeypatch.setattr(paper, "load", a_write_then_load)
    r = client.put("/api/paper/labels", headers=HEADERS, json=body(base_sha256=None))
    monkeypatch.setattr(paper, "load", load)
    assert r.status_code == 200, r.text
    assert written and r.json()["file_sha256"] == sha(written[0]) != sha(on_disk(root))
    assert r.json()["labels"] == {SHRINES: "Shrines (log)"}


def test_replace_refuses_a_stale_base(root):
    lb.replace(root, body(), None, None)
    before = on_disk(root)
    with pytest.raises(lb.LabelsConflict):
        lb.replace(root, body("b"), None, None)
    with pytest.raises(lb.LabelsConflict):
        lb.replace(root, body("b"), None, sha(b"something else"))
    assert on_disk(root) == before
    d, h = lb.replace(root, body("b"), None, sha(before))
    assert d["labels"] == {SHRINES: "b"} and h == sha(on_disk(root)) == lb.read_and_sha256(root)[1]


def test_two_saves_from_one_base_one_wins(root, monkeypatch):
    """The check and the write are one step: a second save from the same base, made while the first is writing, is
    refused rather than written over it."""
    lb.replace(root, body("a"), None, None)
    base = sha(on_disk(root))
    write = lb.proj.write_text

    def slow(path, text):
        time.sleep(0.3)
        return write(path, text)

    monkeypatch.setattr(lb.proj, "write_text", slow)
    out: list = []

    def save(s):
        try:
            lb.replace(root, body(s), None, base)
            out.append(s)
        except lb.LabelsConflict:
            out.append("conflict")

    ts = [threading.Thread(target=save, args=(s,)) for s in ("b", "c")]
    for t in ts:
        t.start()
        time.sleep(0.05)
    for t in ts:
        t.join()
    assert sorted(out) == ["b", "conflict"]
    assert lb.read(root)["labels"] == {SHRINES: "b"}
