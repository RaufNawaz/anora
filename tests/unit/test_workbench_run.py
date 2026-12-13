"""Conjecture files, running code files, the table read back and the variables kept (anora.workbench.conjecture, .run,
.table, .variables; docs/SPEC_WORKBENCH.md section 7 B, docs/PLAN_WORKBENCH_CONTRACT.md).

The check the spec asks for: an unedited conjecture file, run, gives the logged estimates to 1e-6 (the comparison
anora.codegen.runlocal.compare makes of the generated code): in Python always, in Stata and R under the stata and
rlang markers, skipped where the program is absent."""
from __future__ import annotations

import json
import shutil

import pandas as pd
import pytest
import synthetic_project as sp
from test_server_analysis import make

import anora
from anora import cli, graph
from anora import project as proj
from anora.analysis import prereg as pr
from anora.analysis.context import project_context_for
from anora.analysis.log import LOG, events
from anora.analysis.verify_log import verify
from anora.api import Refused
from anora.codegen import runlocal
from anora.external import find_rscript, find_stata, rscript_places, stata_places
from anora.workbench import Conflict, WorkbenchError, conjecture, files, set_language
from anora.workbench import table as tb
from anora.workbench import variables as wv
from anora.workbench.run import run_file

FINE, TOP = sp.FINE_KEY, sp.TOP_KEY


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("wbr") / "p")


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    # The made-up census recipe has no level, which anora.graph cannot read; its layer is joined without it.
    (r / "recipes" / "census.toml").unlink()
    return r


def code(root, rel, unit, body: str) -> str:
    """A new code file at unit: its table lines, then body."""
    files.create(root, rel, unit)
    t = files.read(root, rel)
    files.write(root, rel, t["text"] + body, t["sha256"])
    return rel


def _fits(root, lang: str, parse, extra: str = "") -> None:
    """Log a test, then run its conjecture file (with extra appended, the lines that print the estimates) and check
    it against the log to 1e-6."""
    set_language(root, lang)
    e = anora.open(root).test(sp.spec(se=f"cl_{TOP}"))
    rel = conjecture.path_of(e["id"], lang)
    text = files.read(root, rel)["text"]
    assert text.splitlines()[0].endswith(f"anora: table {FINE}") and "D00" not in text      # no data inline
    if extra:
        rel = code(root, f"code/check{rel[-3:] if lang != 'r' else '.R'}", FINE, "")
        files.write(root, rel, text + "\n" + extra)
    run = run_file(root, rel)
    assert run["state"] == "done" and run["ok"], run["error"]
    n, got = parse(run["output"])
    cmp = runlocal.compare(e, {"n": n, "terms": got})
    assert cmp["ok"], cmp["problems"]
    assert run["units"] == 36 and run["dropped"] == 0 and run["new"] == [] and run["refused"] == []


def test_a_python_conjecture_file_fits_the_log(root):
    e = anora.open(root).test(sp.spec())               # logged before the language is chosen: written when it is
    assert not (root / "code").exists()
    set_language(root, "python")
    assert (root / conjecture.path_of(e["id"], "python")).is_file()
    _fits(root, "python", runlocal.parse_python)
    ev = events(root, "code-run")
    assert len(ev) == 1 and ev[0]["finished"] is True and ev[0]["language"] == "python"
    assert ev[0]["test"] == sp.tid(root, 2) and ev[0]["file"] == f"code/conjectures/{sp.tid(root, 2)}.py"
    assert verify(root / LOG)[0] is True                  # the chain takes the new event


@pytest.mark.stata
def test_a_stata_conjecture_file_fits_the_log(root):
    if find_stata() is None:
        pytest.skip("Stata not found: looked for " + ", ".join(stata_places()))
    e = anora.open(root).test(sp.spec(se=f"cl_{TOP}"))
    _fits(root, "stata", runlocal.parse_stata, runlocal.stata_tail(e))


@pytest.mark.rlang
def test_an_r_conjecture_file_fits_the_log(root):
    rscript = find_rscript()
    if rscript is None:
        pytest.skip("Rscript not found: looked for " + ", ".join(rscript_places()))
    if runlocal.r_missing(str(rscript), ("sandwich", "lmtest")):
        pytest.skip("R package sandwich or lmtest missing")
    _fits(root, "r", runlocal.parse_r, runlocal.R_TAIL)


def test_a_composite_keeps_its_data_inline(root):
    set_language(root, "python")
    s = sp.spec(c=[{"key": "composite", "tf": "none"}], composite=["welfare", "n_shrines"])
    rec = root / "recipes" / "shrines.toml"             # a composite takes indicators with a direction
    rec.write_text(rec.read_text(encoding="utf-8").replace('direction = ""', 'direction = "higher is better"'),
                   encoding="utf-8", newline="\n")
    e = anora.open(root).test({**s, "y": {"key": "lights", "tf": "none"}})
    assert "error" not in e, e
    text = files.read(root, conjecture.path_of(e["id"], "python"))["text"]
    assert "ROWS = [" in text and "anora: table" not in text


def test_variables_come_back_are_kept_in_order_and_owned(root):
    set_language(root, "python")
    p = anora.open(root)
    gap = code(root, "code/gap.py", FINE, 'd["gap"] = d["welfare"] - d["lights"]\nd = d[d["id"] != "D00"]\n'
               'd["y"] = 1\nd["value"] = 2\nd["empty"] = np.nan\n')
    run = run_file(root, gap)
    assert run["ok"] and run["state"] == "done" and run["error"] is None and run["language"] == "python"
    assert run["units"] == 36 and run["dropped"] == 1 and run["sha256"] == files.read(root, gap)["sha256"]
    [x] = run["new"]
    w = p.layer("welfare", "welfare", 2) - p.layer("welfare", "lights", 2)
    assert x["name"] == "gap" and x["n"] == 35 and x["missing"] == 1 and x["exists"] is False and x["owner"] is None
    assert x["max"] == pytest.approx(w.drop("D00").max(), rel=1e-15)
    assert {r["name"]: r["why"] for r in run["refused"]} == {"value": "the generated code uses this name itself",
                                                             "empty": "it has no value at any unit"}
    assert json.loads((root / "build/code/runs" / f"{run['id']}.json").read_text(encoding="utf-8"))["new"] == [x]
    with pytest.raises(WorkbenchError, match="label"):
        wv.keep(root, run, [{"name": "gap", "label": ""}])
    with pytest.raises(WorkbenchError, match="no value"):
        wv.keep(root, run, [{"name": "empty", "label": "E"}])
    assert wv.keep(root, run, [{"name": "gap", "label": "Welfare less lights", "replace": False}]) == ["gap"]
    r = wv.code_variables(root)["gap"]
    assert r.kind == "code" and r.options == {"path": gap, "unit": FINE, "level": 2, "number": 1, "language": "python"}
    assert r.columns[0]["label"] == "Welfare less lights" and r.sha256 == run["sha256"]
    got = p.layer("code-gap", "gap", 2)
    assert got.notna().sum() == 35 and got.drop("D00").equals(w.drop("D00").rename("gap"))
    assert {"key": "gap", "label": "Welfare less lights"}.items() <= next(
        v for v in p.variables() if v["key"] == "gap").items()
    assert "dataset:code-gap" in graph.read_record(proj.load(root))

    # A later file builds on gap; gap's own file never sees gap or what came after it.
    later = code(root, "code/later.py", FINE, 'd["gap2"] = d["gap"] * 2\n')
    run2 = run_file(root, later)
    assert [x["name"] for x in run2["new"]] == ["gap2"]
    wv.keep(root, run2, [{"name": "gap2", "label": "Twice the gap"}])
    ctx = project_context_for(root)
    assert tb.columns(root, ctx, later, FINE)[-1] == "gap" and "gap2" not in tb.columns(root, ctx, later, FINE)
    assert not {"gap", "gap2"} & set(tb.columns(root, ctx, gap, FINE))
    assert tb.columns(root, ctx, "code/new.py", FINE)[-2:] == ["gap", "gap2"]
    with pytest.raises(Conflict, match="makes the kept"):
        files.delete(root, gap)
    assert p.test(sp.spec(y={"key": "gap", "tf": "none"}))["spec"]["y"]["key"] == "gap"     # usable as an outcome

    # Add to main: the main file loads its table once, then the body; it makes gap with the same values and owns it.
    main = f"code/main_{FINE}.py"
    shown = conjecture.add_to_main(root, gap)
    assert shown["main"] == main and shown["before"] == "" and shown["sha256"] is None and not (root / main).exists()
    assert shown["after"].count("anora: table") == 1 and "# ---- from code/gap.py ----" in shown["after"]
    done = conjecture.add_to_main(root, gap, write=True)
    assert files.read(root, main)["sha256"] == done["sha256"]
    with pytest.raises(Conflict):
        conjecture.add_to_main(root, later, write=True, base_sha256="0" * 64)
    run3 = run_file(root, main)
    x = next(v for v in run3["new"] if v["name"] == "gap")
    assert x["exists"] is True and x["same"] is True and x["owner"] == gap
    wv.keep(root, run3, [{"name": "gap", "label": "Welfare less lights"}])
    assert wv.code_variables(root)["gap"].options["path"] == main and wv.code_variables(root)["gap"].options["number"] == 1
    assert conjecture.main_files(root) == [main]


def test_what_is_refused_and_a_table_that_comes_back_wrong(root):
    set_language(root, "python")
    rel = code(root, "code/prov.py", TOP, 'd["welfare"] = 1.0\nd["lights2"] = 2.0\n')
    run = run_file(root, rel)
    assert run["refused"] == [{"name": "welfare", "why": "an imported variable has this name"}]
    assert [x["name"] for x in run["new"]] == ["lights2"] and run["units"] == 3
    files.write(root, rel, files.read(root, rel)["text"] + "d = pd.concat([d, d.head(1)])\n")
    run = run_file(root, rel)
    assert run["ok"] and run["new"] == [] and "1 unit(s) twice (P0)" in run["error"]
    with pytest.raises(WorkbenchError):
        wv.keep(root, run, [{"name": "lights2", "label": "x"}])
    files.write(root, rel, files.read(root, rel)["text"] + "raise SystemExit('stopped here')\n")
    run = run_file(root, rel)
    assert run["state"] == "failed" and run["ok"] is False and "exit code 1" in run["error"]
    assert "stopped here" in run["output"]
    assert [e["finished"] for e in events(root, "code-run")] == [True, True, False]


def test_a_name_differing_only_in_case_or_a_code_key_cannot_overwrite_a_kept_variable(root):
    from anora.ingest import recipe as rc
    from anora.ingest.table import IngestError
    set_language(root, "python")
    one = code(root, "code/one.py", FINE, 'd["pop2"] = d["welfare"] * 2\n')
    other = code(root, "code/other.py", FINE, 'd["Pop2"] = d["welfare"] * 3\n')
    stale = run_file(root, other)                         # run before pop2 was kept: Pop2 looks new
    assert [x["name"] for x in stale["new"]] == ["Pop2"]
    wv.keep(root, run_file(root, one), [{"name": "pop2", "label": "Twice"}])
    run = run_file(root, other)
    assert run["new"] == [] and run["refused"] == [{"name": "Pop2", "why": "the variable pop2 differs from it only in case"}]
    with pytest.raises(Conflict, match="only in case"):
        wv.keep(root, stale, [{"name": "Pop2", "label": "Thrice"}])
    assert wv.code_variables(root)["pop2"].options["path"] == one
    with pytest.raises(IngestError, match="kept for variables made by code"):
        rc.add_dataset(proj.load(root), root / "build" / "code" / "runs" / f"{run['id']}.csv", key="code-pop2",
                       level=2, key_column="id", by="code")
    assert wv.code_variables(root)["pop2"].columns[0]["label"] == "Twice"
    both = code(root, "code/both.py", FINE, 'd["Pop3"] = d["welfare"]\nd["pop3"] = d["welfare"] * 2\n')
    run = run_file(root, both)                            # two columns of one table, one recipe: neither is kept
    assert run["new"] == [] and [x["name"] for x in run["refused"]] == ["Pop3", "pop3"]
    assert {x["why"] for x in run["refused"]} == {"another column of the table differs from it only in case"}


def test_a_code_variable_is_blinded_by_its_files_text_and_rebuild_reruns_it(root):
    set_language(root, "python")
    p = anora.open(root)
    gap = code(root, "code/gap.py", FINE, 'd["gap"] = d["welfare"] - d["lights"]\n')
    wv.keep(root, run_file(root, gap), [{"name": "gap", "label": "G"}])
    other = code(root, "code/other.py", FINE, 'd["gap3"] = d["gap"] + 1\n')
    wv.keep(root, run_file(root, other), [{"name": "gap3", "label": "G3"}])
    pg = proj.load(root)
    for n in graph.nodes(pg):
        graph.note_built(pg, n)

    # Rebuild: the edited file runs again, its variable refreshed without asking, the one built on it after it.
    files.write(root, gap, files.read(root, gap)["text"].replace("- d[\"lights\"]", "- 2 * d[\"lights\"]"))
    assert cli.main(["rebuild", "--project", str(root)]) == cli.EXIT_OK
    w = p.layer("welfare", "welfare", 2) - 2 * p.layer("welfare", "lights", 2)
    assert p.layer("code-gap", "gap", 2).equals(w.rename("gap"))
    assert p.layer("code-gap3", "gap3", 2).equals((w + 1).rename("gap3"))
    assert [e["via"] for e in events(root, "code-run")][-2:] == ["rebuild", "rebuild"]
    files.write(root, gap, files.read(root, gap)["text"] + "raise SystemExit(3)\n")
    assert cli.main(["rebuild", "--project", str(root)]) == cli.EXIT_FAIL
    assert p.layer("code-gap", "gap", 2).equals(w.rename("gap"))                      # left as it was: stale
    assert [r["stale"] for r in graph.plan(pg) if r["name"] == "dataset:code-gap"] == [True]

    pr.draft(root, title="T", blind=True)
    pr.add_test(root, project_context_for(root), sp.spec())
    assert set(pr.state(root)["blinded"]) == {"welfare", "gap", "gap3"}
    with pytest.raises(Refused, match="gap is blinded"):
        p.layer("code-gap", "gap", 2)
    cols = tb.columns(root, project_context_for(root), "code/new.py", FINE)
    assert not {"welfare", "gap", "gap3"} & set(cols) and "lights" in cols
    hdr = tb.write(root, project_context_for(root), "code/new.py", FINE)
    assert pd.read_csv(hdr["path"]).columns.tolist() == ["id", "name", TOP, *cols]


def test_runs_go_one_at_a_time_whoever_asks(root, monkeypatch):
    # The page's queue and the AI's run_file tool both call run_file: they share made.json and build/code/.
    import threading
    import time

    from anora.workbench import run as wr
    set_language(root, "python")
    for rel in ("code/a.py", "code/b.py"):
        files.write(root, rel, "x = 1\n")
    now, most = [0], [0]

    def slow(*a):
        now[0] += 1
        most[0] = max(most[0], now[0])
        time.sleep(0.3)
        now[0] -= 1
        return ""

    monkeypatch.setattr(wr, "_execute", slow)
    ts = [threading.Thread(target=run_file, args=(root, rel)) for rel in ("code/a.py", "code/b.py")]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert most[0] == 1


def test_a_rename_moves_the_names_a_file_made(root):
    wv.set_made(root, "code/a.py", ["gap"])
    wv.moved(root, "code/a.py", "code/b.py")
    assert wv.made(root) == {"code/b.py": ["gap"]}               # a new code/a.py may make gap again
