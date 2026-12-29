"""The table composer (PLAN_1_0 0.4, "Table composer and paper/labels.toml"): paper/labels.toml names the regression
table's rows, orders its terms and leaves out controls, written by the app and readable by hand; without the file
every table is byte for byte what it was; an explanatory variable is never left out; and the table goes into
Overleaf with no hand edit: compiled when pdflatex is on PATH, else checked for its structure (environments
balanced, every tabular row as wide as its column spec, booktabs declared, no siunitx)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tomllib

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient

from anora import paper
from anora import project as proj
from anora.analysis.context import project_context_for
from anora.analysis.log import run_and_log
from anora.frame.io import read_frame
from anora.paper import common as c
from anora.paper import labels as lb
from anora.paper import tables
from anora.server.app import create_app

SHRINES = "log1p(n_shrines)"
HEADERS = {"X-Anora": "1"}


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("composer") / "p"
    sp.build(root)
    f = read_frame(root / "build" / "frame")
    proj.Project(folder=root, country="XXX", country_name="Testland", provider="ocha", provider_version="",
                 licence="CC BY-IGO", redistributable=True, crs=f.crs, h3_res=f.h3_res, h3_parent_res=f.h3_parent_res,
                 cell_cap=60_000, level_names=f.level_names, level_names_plural=f.level_names_plural).save()
    ctx = project_context_for(root)
    e1 = run_and_log(root, ctx, sp.spec())
    e2 = run_and_log(root, ctx, sp.spec(c=[]))
    return root, [e1["id"], e2["id"]]


def fresh(project, tmp_path):
    copy = tmp_path / "p"
    shutil.copytree(project[0], copy)
    return copy


def names(t: dict) -> list[str]:
    """The first cell of every row that is not a rule."""
    return [r[0] for r in t["rows"] if r is not None]


def test_no_labels_file_leaves_every_table_as_it_was(project):
    root, ids = project
    pp = paper.load(root)
    assert not (root / lb.PATH).exists() and lb.read(root) == {"labels": {}, "order": [], "omit": []}
    plain = tables.build(pp, ids)
    assert "Constant" in names(plain) and c.name(pp, "n_shrines", "log1p") in names(plain)
    assert not any("labels.toml" in n for n in plain["notes"])
    assert "labels.toml" not in tables.render(pp, ids, "tex")


def test_labels_round_trip_readable_by_hand(project, tmp_path):
    root = fresh(project, tmp_path)
    path = lb.write(root, {"labels": {SHRINES: "Shrines (log, 1 +)", "welfare": 'Welfare "index"'},
                           "order": ["lights"], "omit": ["constant"]})
    assert path == root / lb.PATH
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# paper/labels.toml") and "\r" not in text
    got = tomllib.loads(text)
    assert got["labels"][SHRINES] == "Shrines (log, 1 +)" and got["rows"]["omit"] == ["constant"]
    assert lb.read(root) == {"labels": {SHRINES: "Shrines (log, 1 +)", "welfare": 'Welfare "index"'},
                             "order": ["lights"], "omit": ["constant"]}
    # The same labels write the same bytes; a blank label is dropped, not written as "".
    lb.write(root, {"labels": {"welfare": 'Welfare "index"', SHRINES: "Shrines (log, 1 +)", "lights": "  "},
                    "order": ["lights"], "omit": ["constant"]})
    assert path.read_text(encoding="utf-8") == text
    with pytest.raises(c.PaperError, match="labels"):
        lb.write(root, {"labels": {SHRINES: 3}})


def test_the_composed_table_renames_orders_and_omits(project, tmp_path):
    root = fresh(project, tmp_path)
    ids = project[1]
    lb.write(root, {"labels": {SHRINES: "Shrines (log)", "welfare": "Welfare", "lights": "Night lights (mean)"},
                    "order": ["lights", SHRINES], "omit": ["constant"]})
    pp = paper.load(root)
    t = tables.build(pp, ids)
    rows = names(t)
    assert rows[:2] == ["Test", "Outcome"] and t["rows"][1][1:] == ["Welfare", "Welfare"]
    assert rows.index("Night lights (mean)") < rows.index("Shrines (log)") and "Constant" not in rows
    assert any(n == "Rows left out of this table: Constant. Every estimate is in the analysis log." for n in t["notes"])
    plain = tables.build(paper.load(project[0]), ids)
    # The numbers are the logged ones, under their new names.
    old = next(r for r in plain["rows"] if r and r[0] == c.name(pp, "n_shrines", "log1p"))
    assert next(r for r in t["rows"] if r and r[0] == "Shrines (log)")[1:] == old[1:]
    tex = tables.render(pp, ids, "tex")
    assert tex.splitlines()[1] == "% Row labels, order and rows left out from paper/labels.toml."
    # A term the tests do not have is ignored, and a label for it changes nothing.
    lb.write(root, {"labels": {"nothing": "Nothing"}, "order": ["nothing"], "omit": ["nothing"]})
    assert tables.build(paper.load(root), ids)["rows"] == plain["rows"]


def test_an_explanatory_variable_is_never_left_out(project, tmp_path):
    root = fresh(project, tmp_path)
    (root / lb.PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / lb.PATH).write_text(f'[rows]\nomit = ["{SHRINES}"]\n', encoding="utf-8")   # written by hand
    with pytest.raises(c.PaperError, match="explanatory variable"):
        tables.build(paper.load(root), project[1])
    with pytest.raises(c.PaperError, match="not valid TOML"):
        (root / lb.PATH).write_text("[rows\n", encoding="utf-8")
        lb.read(root)


def test_rows_that_are_not_a_table_refuse_only_the_table(project, tmp_path):
    root = fresh(project, tmp_path)
    (root / lb.PATH).parent.mkdir(parents=True, exist_ok=True)
    for bad in ('rows = "constant"\n', "rows = 3\n"):
        (root / lb.PATH).write_text(bad, encoding="utf-8")                    # written by hand
        with pytest.raises(c.PaperError, match=r"paper/labels.toml's \[rows\] must be a table"):
            lb.read(root)
        pp = paper.load(root)
        assert "labels.toml" in pp.labels["error"]
        assert paper.methods.render(pp, "md")                                 # the other outputs still render
        with pytest.raises(c.PaperError, match="labels.toml"):
            tables.build(pp, project[1])
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        assert cl.get(f"/api/paper/methods?ids={project[1][0]}").status_code == 200
        r = cl.get(f"/api/paper/table?ids={project[1][0]}")
        assert r.status_code == 400 and "labels.toml" in r.json()["detail"]
        assert cl.get("/api/paper/labels").status_code == 400


def test_an_order_from_one_table_leaves_unnamed_terms_in_their_place():
    x1, x2, c1, const = ("x", "x1", "none"), ("x", "x2", "none"), ("c", "c1", "none"), ("const", None, "none")
    # A test logged after the order was saved: its explanatory variable stays with the others, above the controls.
    assert lb.ordered({"order": ["x1", "c1", "constant"]}, [x1, x2, c1, const]) == [x1, x2, c1, const]
    # Another table's order ([x2, constant]) does not lift the constant above this table's control.
    assert lb.ordered({"order": ["x2", "constant"]}, [x1, c1, const]) == [x1, c1, const]
    # The terms it names keep its order among themselves, in the places they take by default.
    assert lb.ordered({"order": ["c1", "x1"]}, [x1, x2, c1, const]) == [c1, x2, x1, const]
    assert lb.ordered({"order": []}, [x1, c1, const]) == [x1, c1, const]


def test_two_tests_sharing_the_constant_keep_their_own_order(project, tmp_path):
    root = fresh(project, tmp_path)
    ids = project[1]
    plain = names(tables.build(paper.load(root), [ids[0]]))
    # The composer for test 2 (no controls) saves its rows' order: the shared constant is among them.
    lb.write(root, {"labels": {}, "order": [x["term"] for x in lb.terms(paper.load(root), [ids[1]])], "omit": []})
    assert names(tables.build(paper.load(root), [ids[0]])) == plain


def test_terms_lists_each_row_for_the_composer(project, tmp_path):
    root = fresh(project, tmp_path)
    lb.write(root, {"labels": {"lights": "Lights"}, "order": ["lights", SHRINES], "omit": ["constant"]})
    pp = paper.load(root)
    T = lb.terms(pp, project[1])
    assert [x["term"] for x in T] == ["lights", SHRINES, "constant"]
    assert T[0] == {"term": "lights", "role": "c", "name": c.name(pp, "lights"), "label": "Lights", "shown": True}
    assert T[1]["role"] == "x" and T[1]["label"] is None and T[2]["shown"] is False


def test_the_coefficient_plot_carries_each_tests_log_id_and_hash(project):
    from xml.etree import ElementTree as ET

    from anora.paper import coefplot
    root, ids = project
    pp = paper.load(root)
    svg = ET.fromstring(coefplot.render(pp, ids, "svg"))
    meta = svg.find("{http://www.w3.org/2000/svg}metadata")
    assert meta is not None and meta.get("id") == "anora-log"
    for i in ids:
        assert f"test {i}, log line SHA-256 {pp.hashes[json.dumps(i)]}" in meta.text
    assert svg.get("width") == svg.get("viewBox").split()[2]        # drawn at its true size, 96 px an inch


# ---- into Overleaf with no hand edit ----------------------------------------------------------------------------

_BEGIN = re.compile(r"\\(begin|end)\{([a-z*]+)\}")
_UNESCAPED = re.compile(r"(?<!\\)[%$#_^~]")


def structure(tex: str, standalone: bool) -> None:
    """The checks a LaTeX compiler would trip on, for a machine without one."""
    body = [ln.split(" % ")[0] for ln in tex.splitlines() if not ln.startswith("%")]
    stack = []
    for ln in body:
        for kind, env in _BEGIN.findall(ln):
            if kind == "begin":
                stack.append(env)
            else:
                assert stack and stack.pop() == env, (env, ln)
    assert not stack, stack
    spec = re.search(r"\\begin\{tabular\}\{([lcr]+)\}", tex)
    assert spec, "no tabular"
    cols = len(spec.group(1))
    start, end = body.index(next(ln for ln in body if ln.startswith(r"\begin{tabular}"))), body.index(r"\end{tabular}")
    for ln in body[start + 1:end]:
        if ln in (r"\toprule", r"\midrule", r"\bottomrule"):
            continue
        assert ln.endswith(r" \\"), ln
        cells = re.split(r"(?<!\\)&", ln[:-3])
        assert len(cells) == cols, (cols, ln)
        assert not any(_UNESCAPED.search(re.sub(r"\$[^$]*\$", "", x)) for x in cells), ln
    for rule in (r"\toprule", r"\midrule", r"\bottomrule"):
        assert rule in body
    assert "siunitx" not in tex and not re.search(r"\\(num|SI|si)\{", tex)
    if standalone:
        assert r"\usepackage{booktabs}" in tex and body[-1] == r"\end{document}"
    else:
        assert r"% Needs \usepackage{booktabs} in the preamble." in tex and r"\documentclass" not in tex


def composed(project, tmp_path):
    root = fresh(project, tmp_path)
    lb.write(root, {"labels": {SHRINES: "Shrines & temples (log, %)", "welfare": "Welfare_index #1"},
                    "order": ["lights"], "omit": ["constant"]})
    return paper.load(root)


def test_the_table_goes_into_overleaf_without_a_hand_edit(project, tmp_path):
    pp = composed(project, tmp_path)
    for kw in ({}, {"ci": True, "stars": True}, {"eform": True}):
        for standalone in (False, True):
            structure(tables.render(pp, project[1], "tex", standalone=standalone, **kw), standalone)
    structure(tables.render(paper.load(project[0]), project[1], "tex"), False)       # no labels file


@pytest.mark.skipif(shutil.which("pdflatex") is None and not os.environ.get("CI"),
                    reason="pdflatex is not on PATH, so the table is not compiled (CI installs it, and runs this)")
def test_the_composed_table_compiles(project, tmp_path):
    pp, ids = composed(project, tmp_path), project[1]
    (tmp_path / "t.tex").write_text(tables.render(pp, ids, "tex", standalone=True), encoding="utf-8", newline="\n")
    r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "t.tex"], cwd=tmp_path,
                       capture_output=True, text=True, errors="replace", timeout=300, check=False)
    assert r.returncode == 0, r.stdout[-2000:]


# ---- the server ---------------------------------------------------------------------------------------------------

def test_the_labels_route_reads_and_writes_the_file(project, tmp_path):
    root = fresh(project, tmp_path)
    ids = project[1]
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        r = cl.get(f"/api/paper/labels?ids={ids[0]},{ids[1]}")
        assert r.status_code == 200 and r.json()["labels"] == {} and r.json()["path"] == "paper/labels.toml"
        assert [x["term"] for x in r.json()["terms"]] == [SHRINES, "lights", "constant"]
        body = {"labels": {SHRINES: "Shrines (log)"}, "order": [], "omit": ["constant"], "base_sha256": None}
        assert cl.put("/api/paper/labels", json=body).status_code == 403          # the write guard's header
        r = cl.put(f"/api/paper/labels?ids={ids[0]}", json=body, headers=HEADERS)
        assert r.status_code == 200 and r.json()["terms"][0]["label"] == "Shrines (log)"
        body["base_sha256"] = r.json()["file_sha256"]                            # the version now read
        assert lb.read(root)["labels"] == {SHRINES: "Shrines (log)"}
        md = cl.get(f"/api/paper/table?ids={ids[0]}&format=md").text
        assert "Shrines (log)" in md and "| Constant |" not in md
        r = cl.put("/api/paper/labels", json={**body, "omit": [SHRINES]}, headers=HEADERS)
        assert r.status_code == 400 and "explanatory variable" in r.json()["detail"]
        assert lb.read(root)["omit"] == ["constant"]                               # refused: nothing written
        assert cl.put("/api/paper/labels", json={"labels": [], "base_sha256": body["base_sha256"]},
                      headers=HEADERS).status_code == 400
