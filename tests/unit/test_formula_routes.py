"""The formula box's routes (anora.server.formula_routes) on the made-up project of tests/synthetic_project.py: check
reads a formula and writes it three ways, preview summarises its values, both behind the write guard, and preview
is refused for a blinded outcome."""
from __future__ import annotations

import shutil

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make

from anora.server.app import create_app

U = sp.FINE_KEY


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("formula"))


@pytest.fixture
def client(built, tmp_path):
    root = tmp_path / "p"
    shutil.copytree(built, root)
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        yield c


def test_check(client):
    r = client.post("/api/formula/check", headers=W, json={"text": "gap = sqrt(n_shrines) - lights", "unit": U})
    j = r.json()
    assert r.status_code == 200 and j["ok"] and j["error"] is None, j
    assert j["name"] == "gap" and j["uses"] == ["n_shrines", "lights"]
    assert j["latex"] == r"\mathrm{gap} = \sqrt{\mathrm{n\_shrines}} - \mathrm{lights}"
    assert j["code"] == {"stata": "gen double gap = sqrt(n_shrines) - lights",
                         "r": "d$gap <- sqrt(d$n_shrines) - d$lights",
                         "python": 'd["gap"] = np.sqrt(d["n_shrines"]) - d["lights"]'}


@pytest.mark.parametrize("text, at", [("y = lights +", 12), ("y = nope * 2", 4)])
def test_check_says_where(client, text, at):
    j = client.post("/api/formula/check", headers=W, json={"text": text, "unit": U}).json()
    assert not j["ok"] and j["error"]["at"] == at and j["code"] is None and j["latex"] is None, j


@pytest.mark.parametrize("name", ["x2", "touse", "g_province", "share_of_literate_women_in_dist"])
def test_check_refuses_a_name_a_run_would_not_keep(client, name):
    j = client.post("/api/formula/check", headers=W, json={"text": f"{name} = lights", "unit": U}).json()
    assert not j["ok"] and j["error"]["at"] == 0 and j["error"]["message"].startswith(name), j


def test_bad_requests(client):
    assert client.post("/api/formula/check", headers=W, json={"text": "y = lights", "unit": "nope"}).status_code == 422
    assert client.post("/api/formula/check", headers=W, json={"text": 3, "unit": U}).status_code == 422
    assert client.post("/api/formula/preview", headers=W, json={"text": "y = lights +", "unit": U}).status_code == 422


def test_preview(client):
    r = client.post("/api/formula/preview", headers=W, json={"text": "y = lights / n_shrines", "unit": U})
    j = r.json()
    assert r.status_code == 200, j
    assert set(j) == {"n", "missing", "min", "mean", "max", "bins"}
    assert j["n"] > 0 and j["missing"] > 0                      # some units have no shrine: division by zero
    assert j["min"] <= j["mean"] <= j["max"] and sum(b["n"] for b in j["bins"]) == j["n"]


def test_the_write_guard(client):
    for path in ("/api/formula/check", "/api/formula/preview"):
        assert client.post(path, json={"text": "y = lights", "unit": U}).status_code == 403
        r = client.post(path, headers={**W, "Origin": "http://evil.example"}, json={"text": "y = lights", "unit": U})
        assert r.status_code == 403, path


def test_preview_refused_while_blinded(client):
    body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
    assert client.put("/api/plan", headers=W, json=body).status_code == 200
    r = client.post("/api/formula/preview", headers=W, json={"text": "y = lights + welfare", "unit": U})
    assert r.status_code == 403 and "welfare" in r.json()["detail"]
    assert client.post("/api/formula/preview", headers=W, json={"text": "y = lights", "unit": U}).status_code == 200
    assert client.post("/api/formula/check", headers=W, json={"text": "gap = welfare", "unit": U}).json()["ok"]


def test_a_retired_dataset_is_not_offered_to_a_new_formula(client, tmp_path):
    # Decision 5: a retired dataset is hidden from the pickers; the formula box, which has none, says it at the name.
    root = tmp_path / "p"
    (root / "recipes" / "retired.tsv").write_text("key\tretired\tby\nwelfare\t2026-12-26T11:00:00+00:00\tsomeone\n",
                                                  encoding="utf-8", newline="\n")
    j = client.post("/api/formula/check", headers=W, json={"text": "g = n_shrines + lights", "unit": U}).json()
    assert not j["ok"] and j["error"]["at"] == 16, j
    assert j["error"]["message"] == "lights is in dataset welfare, which is retired: un-retire it in Data to use it"
    assert client.post("/api/formula/check", headers=W, json={"text": "g = n_shrines", "unit": U}).json()["ok"]
    v = {x["key"]: x for x in client.get("/api/variables").json()["variables"]}
    assert v["lights"]["retired"] and v["welfare"]["retired"] and not v["n_shrines"]["retired"]


def test_a_retired_list_that_cannot_be_read_is_named_not_a_server_error(client, tmp_path):
    (tmp_path / "p" / "recipes" / "retired.tsv").write_text("dataset\twhen\nwelfare\tx\n", encoding="utf-8")
    for r in (client.get("/api/variables"),
              client.post("/api/formula/check", headers=W, json={"text": "g = n_shrines", "unit": U})):
        assert r.status_code == 400 and "recipes/retired.tsv: the header must be" in r.json()["detail"], r.text
