"""Removing data (decision 5; anora.ingest.remove) on tests/synthetic_project.py's country with one real import,
rain (a table matched by code at level 2: recipe, verdicts, checks, layer, source copy, sources.tsv line):
discarded while no test used it and put back byte-identical; refused for discard once a logged test used it
(hidden or not), retired instead with its data id, the log's chain and the test's re-run unchanged; un-retired.
"""
from __future__ import annotations

import json
import shutil

import pytest
import synthetic_project as sp
from test_server_analysis import make

from anora import project as proj
from anora.analysis.context import project_context_for
from anora.analysis.jobs import current_data_id
from anora.analysis.log import read_log, run_and_log, set_hidden
from anora.analysis.verify_log import verify
from anora.ingest import recipe as rc
from anora.ingest import remove as rm
from anora.ingest.table import IngestError


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("rm"))


@pytest.fixture
def p(built, tmp_path):
    root = tmp_path / "p"
    shutil.copytree(built, root)
    p = proj.load(root)
    csv = tmp_path / "rain.csv"
    csv.write_text("code,rain\n" + "".join(f"D{c}{r},{10 * c + r + 0.5}\n" for c in range(6) for r in range(6)),
                   encoding="utf-8", newline="\n")
    res = rc.add_dataset(p, csv, key="rain", level=2, key_column="code", by="code")
    assert res.layer is not None and not res.failed
    return p


def snapshot(root):
    """Every file under the project with its bytes (the log's lock file aside: it holds nothing)."""
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in sorted(root.rglob("*"))
            if f.is_file() and f.name != "log.lock"}


def rain_spec(**kw):
    return sp.spec(x=[{"key": "rain", "tf": "none", "sign": "+"}], c=[], **kw)


def test_an_unused_import_is_discarded_and_undo_puts_every_file_back(p):
    root = p.folder
    before = snapshot(root)
    assert rm.usage(p, "rain") == {"tests": [], "planned": [], "needed_by": [], "made_from": [], "retired": None}
    m = rm.discard(p, "rain", now="2026-12-26T10:00:00+00:00")
    assert m["folder"] == "build/discarded/2026-12-26/rain"
    assert sorted(f["path"] for f in m["files"]) == [
        "build/layers/rain.parquet", "build/sources/datasets/rain/rain.csv", "checks/rain.csv",
        "matches/rain.tsv", "recipes/rain.toml"]
    assert [t["text"].split("\t")[0] for t in m["sources"]] == ["dataset:rain"]
    assert "rain" not in rc.list_keys(p) and not rc.layer_path(p, "rain").exists()
    assert "dataset:rain" not in (root / "sources.tsv").read_text(encoding="utf-8")
    kept = root / m["folder"]
    for f in m["files"]:                                      # moved, not deleted: every byte is kept
        assert (kept / f["path"]).read_bytes() == before[f["path"]]
    assert json.loads((kept / "manifest.json").read_text(encoding="utf-8"))["key"] == "rain"
    assert [d["key"] for d in rm.discarded(p)] == ["rain"]
    # The variables are gone from the Context; nothing else moved.
    assert "rain" not in project_context_for(root).variables
    after = snapshot(root)
    assert {k for k in before if k not in after} == {f["path"] for f in m["files"]}
    back = rm.restore(p, "rain")
    assert back["restored"] == "discarded"
    assert snapshot(root) == before                           # byte-identical, sources.tsv included
    assert not (root / "build" / "discarded").exists() and rm.discarded(p) == []
    with pytest.raises(IngestError, match="no discarded dataset rain"):
        rm.undo(p, "rain")


def test_undo_refuses_when_a_dataset_of_that_key_was_added_since(p, tmp_path):
    rm.discard(p, "rain")
    csv = tmp_path / "rain.csv"
    rc.add_dataset(p, csv, key="rain", level=2, key_column="code", by="code")
    with pytest.raises(IngestError, match="cannot be put back.*added since"):
        rm.restore(p, "rain")
    assert len(rm.discarded(p)) == 1                          # still there to put back later


def test_a_dataset_a_logged_test_used_is_retired_never_discarded(p):
    root = p.folder
    ctx = project_context_for(root)
    e = run_and_log(root, ctx, rain_spec())
    assert "error" not in e and "refused" not in e
    other = run_and_log(root, ctx, sp.spec())             # welfare, shrines and lights: not rain
    set_hidden(root, e["id"], True)
    use = rm.usage(p, "rain")
    assert use["tests"] == [{"id": e["id"], "hidden": True, "via": None}] and use["retired"] is None
    assert other["id"] not in [t["id"] for t in rm.usage(p, "rain")["tests"]]
    before = snapshot(root)
    with pytest.raises(rm.InUse, match=f"logged test {e['id']} \\(hidden\\) used it.*anora data retire rain") as ex:
        rm.discard(p, "rain")
    assert ex.value.use["tests"][0]["id"] == e["id"]
    assert snapshot(root) == before                           # refused: nothing moved
    with pytest.raises(IngestError, match="discard it instead"):
        rm.retire(p, "cases")                                 # no test used cases
    row = rm.retire(p, "rain", now="2026-12-26T11:00:00+00:00")
    assert row["retired"] == "2026-12-26T11:00:00+00:00"
    assert (root / "recipes" / "retired.tsv").read_text(encoding="utf-8") == (
        f"key\tretired\tby\nrain\t2026-12-26T11:00:00+00:00\t{row['by']}\n")
    assert rm.usage(p, "rain")["retired"] == row and rc.describe(p, "rain")["retired"] == row
    # Every file kept: the recipe's bytes (the data id), the layer, the log's chain; the test is not stale.
    after = snapshot(root)
    assert {k: v for k, v in after.items() if k != "recipes/retired.tsv"} == before
    ctx = project_context_for(root)
    assert current_data_id(root, ctx, e["spec"]) == e["dataId"]
    ok, report = verify(root / "analyses" / "log.jsonl")
    assert ok, report
    again = run_and_log(root, ctx, e["spec"])                # the old test re-runs on the retired dataset
    assert "error" not in again and again["dataIdFull"] == e["dataIdFull"]
    assert again["terms"][1]["b"] == pytest.approx(e["terms"][1]["b"], rel=1e-12)
    assert verify(root / "analyses" / "log.jsonl")[0]
    with pytest.raises(IngestError, match="already retired"):
        rm.retire(p, "rain")
    assert rm.restore(p, "rain")["restored"] == "retired"
    assert rm.retired(p) == {} and not (root / "recipes" / "retired.tsv").exists()


def test_the_data_id_counts_a_test_whose_variable_left_the_recipe(p):
    """A test is found by its data id too: here its variable key no longer names a column of any dataset."""
    root = p.folder
    e = run_and_log(root, project_context_for(root), rain_spec())
    log = read_log(root)
    log[0]["spec"]["x"][0]["key"] = "rain_renamed"            # as if the column had been renamed since
    assert rm.usage(p, "rain", log=log)["tests"] == [{"id": e["id"], "hidden": False, "via": None}]
    log[0]["dataIdFull"] = "0" * 64
    assert rm.usage(p, "rain", log=log)["tests"] == []


def test_a_planned_test_holds_a_dataset_too(p):
    from anora.analysis import prereg as pr
    root = p.folder
    pr.draft(root, title="t")
    pr.add_test(root, project_context_for(root), rain_spec())
    use = rm.usage(p, "rain")
    assert use["tests"] == [] and len(use["planned"]) == 1
    with pytest.raises(rm.InUse, match="planned test .* in analyses/plan.toml names it"):
        rm.discard(p, "rain")


def test_a_project_saved_by_a_newer_anora_is_not_changed(p):
    text = p.toml_path.read_text(encoding="utf-8")
    p.toml_path.write_text(text.replace("format_version = 1", "format_version = 9"), encoding="utf-8", newline="\n")
    ro = proj.load(p.folder)
    assert ro.read_only
    for fn in (rm.discard, rm.retire, rm.restore):
        with pytest.raises(proj.ProjectError, match="newer Anora"):
            fn(ro, "rain")
    assert "rain" in rc.list_keys(ro)


def test_the_api_methods(p):
    from anora import api
    a = api.open_project(p.folder)
    assert a.discard("rain")["key"] == "rain" and "rain" not in rc.list_keys(p)
    assert a.restore("rain")["restored"] == "discarded" and "rain" in rc.list_keys(p)
    with pytest.raises(rm.Refused, match="discard it instead"):
        a.retire("rain")


def test_a_dataset_another_needs_to_build_is_not_discarded(p, monkeypatch):
    from anora import graph
    nodes = {"frame": graph.Node("frame", [], []), "dataset:rain": graph.Node("dataset:rain", [], [], ["frame"]),
             "dataset:roads": graph.Node("dataset:roads", [], [], ["frame", "dataset:rain"]),
             "dataset:code-x": graph.Node("dataset:code-x", [], [], ["frame", "dataset:rain"])}
    monkeypatch.setattr(graph, "nodes", lambda _p: nodes)
    monkeypatch.setattr(rm, "_kind", lambda _p, k: "code" if k.startswith("code-") else "lines")
    use = rm.usage(p, "rain")
    assert use["needed_by"] == ["roads"] and use["made_from"] == ["code-x"]
    with pytest.raises(rm.InUse, match="dataset roads needs it to build"):
        rm.discard(p, "rain")
