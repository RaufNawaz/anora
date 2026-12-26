"""The codebook edited in the app and dataset health (PLAN_1_0 0.3; anora.ingest.recipe.edit_codebook,
anora.ingest.health) on tests/synthetic_project.py's country with one real table, rain (matched by code at level 2),
and one set of points: an edit is written to recipes/<key>.toml and nowhere else, so a logged test that used the
dataset is stale in its health (its data id names the recipe's bytes) while the log is never rewritten, and an edit
undone makes it current again; the importer's own flags (modelled, method, count of points) are refused.
"""
from __future__ import annotations

import hashlib
import shutil

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server import BASE
from test_server_analysis import make

from anora import graph
from anora import project as proj
from anora.analysis.context import project_context_for
from anora.analysis.jobs import current_data_id
from anora.analysis.log import run_and_log
from anora.analysis.verify_log import verify
from anora.ingest import health as hl
from anora.ingest import points
from anora.ingest import recipe as rc
from anora.ingest.table import IngestError
from anora.server.app import create_app

W = {"X-Anora": "1"}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("hl"))


@pytest.fixture
def p(built, tmp_path):
    root = tmp_path / "p"
    shutil.copytree(built, root)
    # census.toml, written by hand with no level, is no recipe anora.ingest.recipe reads (as in test_data_remove).
    (root / "recipes" / "census.toml").unlink()
    (root / "build" / "layers" / "census.parquet").unlink()
    p = proj.load(root)
    csv = tmp_path / "rain.csv"
    csv.write_text("code,rain\n" + "".join(f"D{c}{r},{10 * c + r + 0.5}\n" for c in range(6) for r in range(6)
                                           if (c, r) != (5, 5)) + "NOPE,1\n", encoding="utf-8", newline="\n")
    res = rc.add_dataset(p, csv, key="rain", level=2, key_column="code", by="code")
    assert len(res.unresolved) == 1 and res.layer is None                  # NOPE is still to decide
    rc.set_verdict(p, "rain", "NOPE", None)
    res = rc.replay(p, "rain")
    assert res.layer is not None and not res.failed
    graph.note_built(p, "dataset:rain")                       # as the app records an import
    pts = tmp_path / "pts.csv"
    pts.write_text("id,lat,lon\n1,40.5,60.5\n2,45.5,65.5\n", encoding="utf-8", newline="\n")
    assert points.add_points(p, pts, key="pts", lat="lat", lon="lon").layer is not None
    return p


def rain_spec(**kw):
    return sp.spec(x=[{"key": "rain", "tf": "none", "sign": "+"}], c=[], **kw)


def one(rows, key):
    return next(d for d in rows if d["key"] == key)


def test_an_edit_is_written_to_the_recipe_and_nothing_else(p):
    root = p.folder
    before = rc.recipe_path(p, "rain").read_bytes()
    entry, changed = rc.edit_codebook(p, "rain", "rain", {"label": "Rainfall", "unit": "mm a year",
                                                          "caveat": "made up", "rate": False, "year": "2024"})
    assert changed and entry == {"name": "rain", "label": "Rainfall", "unit": "mm a year", "direction": "", "count": None,
                                 "population": None, "year": "2024", "native_level": None, "caveat": "made up",
                                 "rate": False}
    after = rc.recipe_path(p, "rain").read_text(encoding="utf-8")
    assert 'label = "Rainfall"' in after and "rate = false" in after and after.encode() != before
    r = rc.read_recipe(p, "rain")
    assert r.columns == [entry] and r.sha256 and r.level == 2       # the rest of the recipe as it was
    assert project_context_for(root).label("rain") == "Rainfall"
    # The same values again: nothing written, nothing changed.
    written = rc.recipe_path(p, "rain").read_bytes()
    assert rc.edit_codebook(p, "rain", "rain", {"label": "Rainfall", "caveat": "made up"}) == (entry, False)
    assert rc.recipe_path(p, "rain").read_bytes() == written
    # A field cleared: text to "", a flag left out again (the recipe as before rate was stated).
    rc.edit_codebook(p, "rain", "rain", {"label": "", "unit": "", "caveat": "", "rate": None, "year": ""})
    assert rc.recipe_path(p, "rain").read_bytes() == before


def test_what_an_edit_cannot_change(p):
    before = {k: rc.recipe_path(p, k).read_bytes() for k in ("rain", "pts")}
    for args, said in ((("rain", "nope", {"label": "x"}), "no column 'nope' in dataset rain; its columns are rain"),
                       (("nope", "rain", {"label": "x"}), "no dataset 'nope'"),
                       (("rain", "rain", {"name": "x"}), "name is not a codebook field"),
                       (("rain", "rain", {"rate": "yes"}), "rate must be true or false"),
                       (("rain", "rain", {"native_level": "two"}), "native_level must be a level number"),
                       (("rain", "rain", {"native_level": 9}), "no level 9"),
                       (("rain", "rain", {"direction": "sideways"}), "direction must be"),
                       (("rain", "rain", {"modelled": True}), "say how it was made"),
                       (("pts", "n_pts", {"modelled": True, "method": "guessed"}),
                        "modelled is set by the points import"),
                       (("pts", "n_pts", {"count": False}), "count is set by the points import")):
        with pytest.raises(IngestError, match=said):
            rc.edit_codebook(p, *args)
    assert {k: rc.recipe_path(p, k).read_bytes() for k in before} == before
    # A table's modelled flag and method are the person's to state; a point count's label is too.
    entry, _ = rc.edit_codebook(p, "rain", "rain", {"modelled": True, "method": "kriged from 12 gauges"})
    assert entry["modelled"] is True and entry["method"] == "kriged from 12 gauges"
    assert rc.edit_codebook(p, "pts", "n_pts", {"label": "Shrines counted"})[0]["count"] is True


def test_health_of_each_dataset(p):
    h = hl.health(p)
    keys = [d["key"] for d in h["datasets"]]
    assert keys == sorted(keys) and {"pts", "rain"} <= set(keys) and h["stale_error"] is None
    rain = one(h["datasets"], "rain")
    assert rain["kind"] == "table" and rain["layer"] and not rain["retired"]
    assert rain["keys"] == {"rows": 36, "exact": 35, "confirmed": 0, "left_out": 1, "to_decide": 0}
    assert rain["checks"]["fail"] == 0 and rain["checks"]["pass"] + rain["checks"]["warn"] >= 1
    assert rain["modelled"] == [] and rain["not_stated"] == ["rain"]
    assert rain["tests"] == 0 and rain["stale"] == []
    pts = one(h["datasets"], "pts")
    assert pts["keys"] is None and pts["not_stated"] == []
    assert pts["modelled"] == [] and pts["measured"] == ["n_pts"]           # modelled = false: counted, not estimated
    assert pts["checks"]["fail"] == 0


def test_a_logged_test_is_stale_after_an_edit_and_the_log_is_never_rewritten(p):
    root = p.folder
    ctx = project_context_for(root)
    e = run_and_log(root, ctx, rain_spec())
    assert "error" not in e and "refused" not in e
    other = run_and_log(root, ctx, sp.spec())                 # welfare, shrines and lights: not rain
    log = (root / "analyses" / "log.jsonl").read_bytes()
    assert graph.stale_tests(p) == []
    assert one(hl.health(p)["datasets"], "rain")["tests"] == 1
    rc.edit_codebook(p, "rain", "rain", {"unit": "mm"})
    rain = one(hl.health(p)["datasets"], "rain")
    assert rain["stale"] == [e["id"]] and rain["tests"] == 1
    assert other["id"] not in graph.stale_tests(p)            # it read no rain
    assert current_data_id(root, project_context_for(root), e["spec"]) != e["dataId"]
    assert (root / "analyses" / "log.jsonl").read_bytes() == log
    assert verify(root / "analyses" / "log.jsonl")[0]
    rc.edit_codebook(p, "rain", "rain", {"unit": ""})         # undone: the recipe's bytes and the data id as they were
    assert one(hl.health(p)["datasets"], "rain")["stale"] == []


def test_health_names_why_staleness_cannot_be_read(p, tmp_path):
    e = run_and_log(p.folder, project_context_for(p.folder), rain_spec())
    assert "error" not in e
    csv = tmp_path / "again.csv"
    csv.write_text("code,rain\nD00,1\n", encoding="utf-8", newline="\n")
    rc.add_dataset(p, csv, key="again", level=2, key_column="code", by="code")     # rain in two layers
    h = hl.health(p)
    assert h["stale_error"] and "rain" in h["stale_error"]
    assert all(d["stale"] is None for d in h["datasets"]) and one(h["datasets"], "rain")["tests"] == 1


@pytest.fixture
def client(p, tmp_path):
    with TestClient(create_app(p.folder, web_dist=tmp_path), base_url=BASE) as c:
        yield p, c


def test_the_routes(client):
    p, c = client
    h = c.get("/api/datasets/health")
    assert h.status_code == 200 and one(h.json()["datasets"], "rain")["keys"]["exact"] == 35
    r = c.put("/api/datasets/rain/codebook", headers=W, json={"column": "rain", "fields": {"label": "Rainfall",
                                                                                          "rate": True}})
    assert r.status_code == 200, r.text
    assert r.json()["column"]["label"] == "Rainfall" and r.json()["changed"] is True and r.json()["stale"] == []
    assert rc.read_recipe(p, "rain").columns[0]["rate"] is True
    ds = one(c.get("/api/datasets").json(), "rain")
    assert ds["columns"][0]["label"] == "Rainfall"
    # The build step stays up to date: the layer holds no codebook field, so `anora rebuild` has nothing to redo.
    recorded = graph.read_record(p)["dataset:rain"]["inputs"]["recipes/rain.toml"]
    assert recorded == hashlib.sha256(rc.recipe_path(p, "rain").read_bytes()).hexdigest()
    for body, status in (({"column": "nope", "fields": {"label": "x"}}, 400), ({"column": "rain"}, 400),
                         ({"column": "rain", "fields": {"rate": "yes"}}, 400)):
        r = c.put("/api/datasets/rain/codebook", headers=W, json=body)
        assert r.status_code == status, (body, r.text)
    assert c.put("/api/datasets/nope/codebook", headers=W, json={"column": "x", "fields": {}}).status_code == 404
    assert c.put("/api/datasets/rain/codebook", json={"column": "rain", "fields": {}}).status_code == 403


def test_null_clears_a_text_field_and_a_text_field_takes_text_only(p):
    """PUT .../codebook says null clears a field: a text field to "", never the text "None" (review finding)."""
    before = rc.recipe_path(p, "rain").read_bytes()
    assert rc.edit_codebook(p, "rain", "rain", {"label": "Rain", "method": "gauges"})[0]["label"] == "Rain"
    entry, changed = rc.edit_codebook(p, "rain", "rain", {"label": None, "method": None})
    assert changed and entry["label"] == "" and "method" not in entry
    assert rc.recipe_path(p, "rain").read_bytes() == before
    for fields in ({"label": 5}, {"year": 2020}, {"method": True}):
        with pytest.raises(IngestError, match=f"{next(iter(fields))} must be text"):
            rc.edit_codebook(p, "rain", "rain", fields)
    assert rc.recipe_path(p, "rain").read_bytes() == before
