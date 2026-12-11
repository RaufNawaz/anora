"""The AI's tools (anora.ai.tools): each one Project method of one of the nine kinds, no tool for a person's own acts,
what a tool sends back cut to a fixed length, a test the AI ran logged with "via", and every tool asked for a blinded
variable refused.

Waiting for the merge with project B (docs/PLAN_WORKBENCH_CONTRACT.md, "D"): Project.layer and Project.test do not
check blinding in this worktree, so `rows` and `run_test` are marked xfail(strict) below; the file and run tools
(kinds 5 to 7) are tested here against a stand-in anora.workbench, and against the real one at the merge.
"""
from __future__ import annotations

import json
import shutil
import sys
import types
from unittest import mock

import pytest
import synthetic_project as sp
from test_server_analysis import make

import anora
from anora.ai import tools as tl
from anora.api import Project

# Project methods that are a person's acts (SPEC_WORKBENCH section 7 D); sealing and amending a plan are not
# Project methods at all.
PERSON_ONLY = {"confirm", "reject", "hide", "export"}


class Recorder:
    """A stand-in Project that records each attribute a tool reads (a method or a property) and answers MagicMocks."""

    def __init__(self):
        self.used: list[str] = []
        self.folder = "."

    def __getattr__(self, name):
        self.used.append(name)
        return mock.MagicMock()


@pytest.fixture
def workbench(monkeypatch):
    """A stand-in anora.workbench with the signatures of the contract; returns its calls."""
    calls = []
    files = types.ModuleType("anora.workbench.files")
    files.tree = lambda d: calls.append(("tree", d)) or [{"path": "code/a.do", "kind": "file", "writable": True, "size": 1}]
    files.read = lambda d, rel: calls.append(("read", rel)) or {"path": rel, "text": "x\n", "sha256": "s", "writable": True,
                                                                 "unit": None}
    files.write = lambda d, rel, text, base_sha256=None: calls.append(("write", rel, text, base_sha256)) or {"path": rel,
                                                                                                             "sha256": "t"}
    run = types.ModuleType("anora.workbench.run")
    run.run_file = lambda d, rel, by=None: calls.append(("run", rel, by)) or {"id": "r", "ok": True, "output": "done"}
    pkg = types.ModuleType("anora.workbench")
    pkg.files, pkg.run = files, run
    for name, m in (("anora.workbench", pkg), ("anora.workbench.files", files), ("anora.workbench.run", run)):
        monkeypatch.setitem(sys.modules, name, m)
    return calls


ARGS = {  # arguments that fit each tool's schema
    "describe": {"keys": ["lights"]}, "correlations": {"keys": ["lights", "n_shrines"]}, "distribution": {"x": "lights"},
    "by_group": {"x": "lights", "group": sp.TOP_KEY}, "inequality": {"x": "lights"}, "correlogram": {"x": "lights"},
    "diagnostics": {"test": "t-1"}, "lm_tests": {"test": "t-1"},
    "rows": {"dataset": "welfare", "column": "lights", "level": "2"}, "read_file": {"path": "code/a.do"},
    "write_file": {"path": "code/a.do", "text": "y"}, "run_file": {"path": "code/a.do"},
    "run_test": {"statement": "s", "outcome": "welfare", "x": ["n_shrines"], "signs": "+"},
    "add_table": {"path": "t.csv", "level": 2, "key_column": "code"}, "add_points": {"path": "p.csv", "lat": "y", "lon": "x"},
    "add_raster": {"path": "r.tif"},
}


def test_every_tool_is_one_project_method_of_one_kind(workbench):
    assert {t.kind for t in tl.TOOLS.values()} == set(range(1, 10))
    for name, tool in tl.TOOLS.items():
        assert tool.schema()["input_schema"]["required"] == list(tool.required) and set(tool.required) <= set(tool.params)
        assert tl.problem(tool, ARGS.get(name, {})) is None, name
        p = Recorder()
        tool.run(p, ARGS.get(name, {}), "ai:x/y")
        if tool.kind in (5, 6, 7):                          # through anora.workbench, on the project's folder
            assert p.used == [] and workbench, name
        else:
            assert len(p.used) == 1 and hasattr(Project, p.used[0]), (name, p.used)
        assert not set(p.used) & PERSON_ONLY


def test_no_tool_for_a_persons_acts():
    words = ("confirm", "reject", "verdict", "seal", "amend", "hide", "delete", "remove", "export", "keep")
    assert not [n for n in tl.TOOLS if any(w in n for w in words)]


def test_the_code_tools_call_the_workbench_as_declared(workbench):
    p = Recorder()
    tl.TOOLS["write_file"].run(p, {"path": "code/a.do", "text": "y", "base_sha256": "s"}, "ai:x/y")
    tl.TOOLS["run_file"].run(p, {"path": "code/a.do"}, "ai:x/y")
    assert workbench == [("write", "code/a.do", "y", "s"), ("run", "code/a.do", "ai:x/y")]


def test_arguments_the_model_wrote_are_checked():
    t = tl.TOOLS["describe"]
    assert "missing" in tl.problem(t, {})
    assert "not nope" in tl.problem(t, {"keys": ["a"], "nope": 1})
    assert "list of strings" in tl.problem(t, {"keys": "a"})
    assert "one of" in tl.problem(tl.TOOLS["correlations"], {"keys": ["a"], "method": "kendall"})
    assert "JSON object" in tl.problem(t, None)


def test_what_a_tool_sends_back_is_cut():
    text = tl.cut({"v": "x" * (tl.LIMIT * 2)})
    assert len(text) < tl.LIMIT + 200 and text.endswith("ask for less]")
    assert tl.cut([1, 2]) == "[1, 2]"
    sent, err = tl.call(tl.Tool("boom", 1, "", lambda p, a, via: 1 / 0), None, {}, "ai:x/y")
    assert err and sent.startswith("ZeroDivisionError")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("ai_tools"))


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    return r


def test_a_test_the_ai_ran_says_so_in_the_log(root):
    sent, err = tl.call(tl.TOOLS["run_test"], anora.open(root), {
        "statement": "Shrines go with welfare", "outcome": "welfare", "x": ["n_shrines"], "signs": "+",
        "controls": ["lights"], "unit": sp.FINE_KEY}, "ai:openai/m1")
    assert not err, sent
    e = anora.open(root).log()[-1]
    assert e["via"] == "ai:openai/m1" and json.loads(sent)["via"] == "ai:openai/m1"
    from anora.analysis.verify_log import verify
    assert verify(root / "analyses" / "log.jsonl")[0]           # the chain holds with the new field
    rows, err = tl.call(tl.TOOLS["rows"], anora.open(root), {"dataset": "welfare", "column": "lights", "level": "2"}, "v")
    assert not err and len(json.loads(rows)["values"]) == 36


BLINDED = {  # each tool that can be asked for a variable, asked for the blinded "welfare"
    "describe": {"keys": ["welfare"]}, "correlations": {"keys": ["lights", "welfare"]}, "distribution": {"x": "welfare"},
    "by_group": {"x": "welfare", "group": sp.TOP_KEY}, "inequality": {"x": "welfare"},
    "correlogram": {"x": "welfare"}, "diagnostics": None, "lm_tests": None,
    "rows": {"dataset": "welfare", "column": "welfare", "level": "2"},
    "run_test": {"statement": "s", "outcome": "welfare", "x": ["n_shrines"], "signs": "+"},
}
MERGE = "Project.layer and Project.test refuse a blinded variable once project B is merged"


@pytest.mark.parametrize("name", [pytest.param(n, marks=pytest.mark.xfail(reason=MERGE, strict=True))
                                  if n in ("rows", "run_test") else n for n in BLINDED])
def test_every_tool_asked_for_a_blinded_variable_is_refused(root, name):
    from anora.analysis import prereg as pr
    from anora.analysis.context import project_context_for
    p = anora.open(root)
    e = p.test(sp.spec())                         # logged before the plan, so its views show welfare's values
    pr.draft(root, title="T", blind=True)
    pr.add_test(root, project_context_for(root), sp.spec())
    args = BLINDED[name] or {"test": e["id"]}
    n = len(p.log())
    sent, err = tl.call(tl.TOOLS[name], p, args, "ai:x/y")
    assert err and "blinded" in sent, sent
    assert len(p.log()) == n                      # nothing logged either


def test_every_tool_that_names_a_variable_is_in_the_blinding_test():
    names = {n for n, t in tl.TOOLS.items() if set(t.params) & {"x", "keys", "outcome", "dataset", "test"}}
    assert names == set(BLINDED)
