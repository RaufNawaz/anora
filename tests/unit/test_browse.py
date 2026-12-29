"""The data browser (anora.analysis.browse, GET /api/explore/rows, Project.rows): a page of the joined table at a
unit level, sorted and filtered, with a blinded column's values withheld."""
from __future__ import annotations

import shutil

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make

import anora
from anora.analysis import browse
from anora.analysis.context import project_context_for
from anora.analysis.explore import ExploreError
from anora.server.app import create_app

FINE = sp.FINE_KEY


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("browse"))


@pytest.fixture
def ctx(built):
    return project_context_for(built)


def test_page_and_columns(ctx):
    t = ctx.tables[FINE]
    d = browse.rows(ctx, FINE)
    assert d["total"] == d["matched"] == len(t) == 36 and len(d["rows"]) == 36 and (d["offset"], d["limit"]) == (0, 100)
    want = sorted((v for v in ctx.variables.values() if FINE in v.units), key=lambda v: (v.label.lower(), v.key))
    assert [c["key"] for c in d["columns"]] == [v.key for v in want]
    assert {c["key"]: c["dataset"] for c in d["columns"]}["lights"] == "welfare"
    assert not any(c["blinded"] for c in d["columns"])
    first = d["rows"][0]
    assert (first["id"], first["name"]) == (t.ids[0], t.names[0])
    assert first["values"] == [t.columns[c["key"]][0] for c in d["columns"]]


def test_sort_puts_missing_last(ctx):
    col = ctx.tables[FINE].columns["welfare"]
    col[3] = col[7] = None
    j = [c["key"] for c in browse.rows(ctx, FINE)["columns"]].index("welfare")
    for desc in (False, True):
        vals = [r["values"][j] for r in browse.rows(ctx, FINE, sort="welfare", desc=desc)["rows"]]
        assert vals[-2:] == [None, None] and vals[:-2] == sorted(vals[:-2], reverse=desc)
    names = [r["name"] for r in browse.rows(ctx, FINE, sort="name", desc=True)["rows"]]
    assert names == sorted(names, reverse=True)


def test_filter_offset_and_cap(ctx):
    t = ctx.tables[FINE]
    d = browse.rows(ctx, FINE, q=t.names[5].upper())
    assert d["matched"] == 1 and d["total"] == 36 and d["rows"][0]["id"] == t.ids[5]
    assert browse.rows(ctx, FINE, q=t.ids[5].lower())["rows"][0]["id"] == t.ids[5]      # the id too
    none = browse.rows(ctx, FINE, q="zzzz")
    assert none["matched"] == 0 and none["rows"] == []
    assert browse.rows(ctx, FINE, offset=10**6)["rows"] == []
    page = browse.rows(ctx, FINE, offset=30, limit=10)
    assert [r["id"] for r in page["rows"]] == t.ids[30:36]
    assert browse.rows(ctx, FINE, limit=10**6)["limit"] == browse.PAGE_MAX == 500
    assert len(browse.rows(ctx, FINE, limit=0)["rows"]) == 1


def test_dataset_and_no_columns(ctx):
    d = browse.rows(ctx, FINE, dataset="welfare")
    assert sorted(c["key"] for c in d["columns"]) == ["lights", "welfare"] and len(d["rows"][0]["values"]) == 2
    assert [c["key"] for c in browse.rows(ctx, FINE, dataset="cases")["columns"]] == ["cases"]   # a "value" column
    empty = browse.rows(ctx, sp.TOP_KEY, dataset="welfare")        # welfare is at the fine level only
    assert empty["columns"] == [] and len(empty["rows"]) == 3 and empty["rows"][0]["values"] == []


def test_blinded_withheld(ctx):
    d = browse.rows(ctx, FINE, blinded={"welfare"})
    j = [c["key"] for c in d["columns"]].index("welfare")
    assert d["columns"][j]["blinded"] and all(r["values"][j] is None for r in d["rows"])
    assert sum(c["blinded"] for c in d["columns"]) == 1
    with pytest.raises(ExploreError, match="blinded"):
        browse.rows(ctx, FINE, sort="welfare", blinded={"welfare"})


def test_refusals(ctx):
    for kw, msg in (({"unit": "nowhere"}, "no unit"), ({"unit": FINE, "sort": "nope"}, "no column"),
                    ({"unit": FINE, "offset": -1}, "offset")):
        with pytest.raises(ExploreError, match=msg):
            browse.rows(ctx, **kw)


def test_route_and_project(built, tmp_path):
    root = tmp_path / "p"
    shutil.copytree(built, root)
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        r = c.get(f"/api/explore/rows?unit={FINE}&limit=5&sort=welfare&desc=1")
        assert r.status_code == 200 and len(r.json()["rows"]) == 5, r.text
        assert r.json() == anora.open(root).rows(unit=FINE, limit=5, sort="welfare", desc=True)
        assert c.get("/api/explore/rows?unit=nowhere").status_code == 422
        body = {"title": "T", "blind": True, "tests": [{"statement": "s", "spec": sp.spec()}], "base_sha256": None}
        assert c.put("/api/plan", headers=W, json=body).status_code == 200
        d = c.get(f"/api/explore/rows?unit={FINE}").json()
        j = [col["key"] for col in d["columns"]].index("welfare")
        assert d["columns"][j]["blinded"] and all(row["values"][j] is None for row in d["rows"])
        assert c.get(f"/api/explore/rows?unit={FINE}&sort=welfare").status_code == 422
        with pytest.raises(anora.api.Refused, match="blinded"):
            anora.open(root).rows(unit=FINE, sort="welfare")


def test_a_retired_dataset_is_left_out_of_every_variable_but_shown_by_name(ctx, built, tmp_path):
    """Decision 5: a retired dataset (recipes/retired.tsv) is hidden from Browse's every-variable table as from the
    pickers; its own table, asked for by name, still shows it."""
    every = browse.rows(ctx, FINE)
    gone = browse.rows(ctx, FINE, retired=frozenset({"welfare"}))
    assert {c["dataset"] for c in every["columns"]} > {"welfare"} and "welfare" not in {c["dataset"] for c in gone["columns"]}
    assert len(gone["rows"][0]["values"]) == len(gone["columns"])
    assert browse.rows(ctx, FINE, dataset="welfare", retired=frozenset({"welfare"})) == browse.rows(ctx, FINE, dataset="welfare")
    with pytest.raises(ExploreError, match="no column"):         # a hidden column is no sort key of the page
        browse.rows(ctx, FINE, sort="lights", retired=frozenset({"welfare"}))
    root = tmp_path / "p"
    shutil.copytree(built, root)
    (root / "recipes" / "retired.tsv").write_text("key\tretired\tby\nwelfare\t2026-12-26T11:00:00+00:00\tzq\n",
                                                  encoding="utf-8")
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        d = c.get(f"/api/explore/rows?unit={FINE}").json()
        assert [col["key"] for col in d["columns"]] == [col["key"] for col in gone["columns"]]
        assert d == anora.open(root).rows(unit=FINE)
        one = c.get(f"/api/explore/rows?unit={FINE}&dataset=welfare").json()
        assert {col["dataset"] for col in one["columns"]} == {"welfare"}
        (root / "recipes" / "retired.tsv").write_text("nope\n", encoding="utf-8")
        r = c.get(f"/api/explore/rows?unit={FINE}")
        assert r.status_code == 400 and "retired.tsv" in r.json()["detail"]
