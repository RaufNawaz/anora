"""The AI's tools (anora.ai.tools): each one Project method of one of the nine kinds, no tool for a person's own acts,
what a tool sends back cut to a fixed length, a test the AI ran logged with "via", and every tool asked for a blinded
variable refused.

The file and run tools (kinds 5 to 7) are tested against the real anora.workbench: listed, read, written against the
file's SHA-256 and run, the run logged with via, no blinded column in the script's table and no AI key in its
environment. Only the shape test below records their calls in place of the module.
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
    """A recorder in place of anora.workbench with the contract's signatures, for the shape test, which runs on no
    project folder; returns its calls."""
    calls = []
    files = types.ModuleType("anora.workbench.files")
    files.tree = lambda d: calls.append(("tree", d)) or [{"path": "code/a.do", "kind": "file", "writable": True, "size": 1}]
    files.read = lambda d, rel: calls.append(("read", rel)) or {"path": rel, "text": "x\n", "sha256": "s", "writable": True,
                                                                 "unit": None}
    files.write = lambda d, rel, text, base_sha256: calls.append(("write", rel, text, base_sha256)) or {"path": rel,
                                                                                                             "sha256": "t"}
    run = types.ModuleType("anora.workbench.run")
    run.run_file = lambda d, rel, by=None: calls.append(("run", rel, by)) or {"id": "r", "ok": True, "output": "done"}
    run.blinded_in = lambda d, res: []
    pkg = types.ModuleType("anora.workbench")
    pkg.files, pkg.run, pkg.Blinded = files, run, Exception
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


def _sent(name, p, args):
    """The JSON a tool sent back, asserting it is not an error."""
    sent, err = tl.call(tl.TOOLS[name], p, args, "ai:x/y")
    assert not err, sent
    return json.loads(sent)


def test_the_code_tools_on_the_real_workbench(root, monkeypatch):
    from anora.analysis.log import events
    from anora.workbench import files, set_language
    monkeypatch.setenv("OPENAI_API_KEY", "sk-not-for-scripts")
    set_language(root, "python")
    files.create(root, "code/a.py", sp.FINE_KEY)
    p = anora.open(root)
    assert "code/a.py" in [e["path"] for e in _sent("list_files", p, {})]
    got = _sent("read_file", p, {"path": "code/a.py"})
    text = got["text"] + 'import os\nprint("KEY", os.environ.get("OPENAI_API_KEY"))\nd["twice"] = 2 * d["lights"]\n'
    _sent("write_file", p, {"path": "code/a.py", "text": text, "base_sha256": got["sha256"]})
    sent, err = tl.call(tl.TOOLS["write_file"], p, {"path": "code/a.py", "text": "x", "base_sha256": got["sha256"]}, "v")
    assert err and "changed on disk" in sent                      # the AI's stale copy does not overwrite
    sent, err = tl.call(tl.TOOLS["write_file"], p, {"path": "data/a.py", "text": "x"}, "v")
    assert err and "only text files under code/" in sent
    run = _sent("run_file", p, {"path": "code/a.py"})
    assert run["ok"], run["error"]
    assert "KEY None" in run["output"] and [v["name"] for v in run["new"]] == ["twice"]
    assert events(root, "code-run")[-1]["via"] == "ai:x/y"


def test_a_script_the_ai_runs_never_sees_a_blinded_column(root):
    from anora.analysis import prereg as pr
    from anora.analysis.context import project_context_for
    from anora.workbench import files, set_language
    pr.draft(root, title="T", blind=True)
    pr.add_test(root, project_context_for(root), sp.spec())
    set_language(root, "python")
    files.create(root, "code/a.py", sp.FINE_KEY)
    f = files.read(root, "code/a.py")
    files.write(root, "code/a.py", f["text"] + "print(sorted(d.columns))\n", f["sha256"])
    run = _sent("run_file", anora.open(root), {"path": "code/a.py"})
    assert run["ok"] and "'lights'" in run["output"] and "welfare" not in run["output"], run["output"]


def test_a_run_naming_a_blinded_variable_is_withheld_from_the_ai(root):
    # As GET /api/code/runs/{id} withholds it from the page; the run is still logged.
    from anora.analysis import prereg as pr
    from anora.analysis.context import project_context_for
    from anora.analysis.log import events
    from anora.workbench import files, set_language
    set_language(root, "python")
    files.create(root, "code/a.py", sp.FINE_KEY)
    f = files.read(root, "code/a.py")
    files.write(root, "code/a.py", f["text"] + "print('welfare')\n", f["sha256"])
    pr.draft(root, title="T", blind=True)
    pr.add_test(root, project_context_for(root), sp.spec())
    sent, err = tl.call(tl.TOOLS["run_file"], anora.open(root), {"path": "code/a.py"}, "ai:x/y")
    assert err and "blinded" in sent and "welfare" in sent, sent
    assert events(root, "code-run")[-1]["via"] == "ai:x/y"


BLINDED = {  # each tool that can be asked for a variable, asked for the blinded "welfare"
    "describe": {"keys": ["welfare"]}, "correlations": {"keys": ["lights", "welfare"]}, "distribution": {"x": "welfare"},
    "by_group": {"x": "welfare", "group": sp.TOP_KEY}, "inequality": {"x": "welfare"},
    "correlogram": {"x": "welfare"}, "diagnostics": None, "lm_tests": None,
    "rows": {"dataset": "welfare", "column": "welfare", "level": "2"},
    "run_test": {"statement": "s", "outcome": "welfare", "x": ["n_shrines"], "signs": "+"},
}


@pytest.mark.parametrize("name", BLINDED)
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
    # A code file can name any variable: reading it and running it are checked in the tests above and in
    # test_workbench_blinding (files.read refuses a conjecture file holding blinded values).
    assert {n for n, t in tl.TOOLS.items() if t.kind in (5, 7) and "path" in t.params} == {"read_file", "run_file"}
