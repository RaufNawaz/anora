"""Paper outputs (anora.paper) on the made-up project of tests/synthetic_project.py: the regression
table's numbers equal the log's, no output words a result causally, the hand-written .docx is a valid
zip of well-formed XML with a real table of the right shape, the LaTeX compiles (when pdflatex is on
PATH), numbers.tex's macros are valid, unique and equal to the entries, the appendix's counts are
log_bh's, the methods paragraph says "not recorded" for what is not recorded, and the CLI, the server
and the export package write them."""
from __future__ import annotations

import csv
import io
import json
import re
import shutil
import subprocess
import zipfile
from xml.etree import ElementTree as ET

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient

from anora import cli, paper
from anora import project as proj
from anora.analysis import jobs as jb
from anora.analysis import more
from anora.analysis.context import project_context_for
from anora.analysis.log import LOG, append, entry_of, log_bh, read_log, run_and_log, set_hidden
from anora.export import build_package
from anora.frame.io import read_frame
from anora.frame.model import SourceFile
from anora.paper import appendix, methods, numbers, tables
from anora.paper import common as c
from anora.server.app import create_app
from anora.stats.run import head_p, hyp_key

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CAUSAL = re.compile(r"\b(effects?|impacts?|impacted|causes?|caused|causal(ly)?|causing|drives?|driven|driving|"
                    r"lead(s)? to|led to|affects?|affected|affecting)\b", re.IGNORECASE)


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("paper") / "p"
    sp.build(root)
    # One column recorded as modelled and measured per province; the others record neither.
    r = root / "recipes" / "welfare.toml"
    r.write_text(r.read_text(encoding="utf-8").replace(
        'name = "lights"\nlabel = "Night lights"',
        'name = "lights"\nlabel = "Night lights"\nmodelled = true\nmethod = "satellite composite"\nnative_level = 1'),
        encoding="utf-8", newline="\n")
    f = read_frame(root / "build" / "frame")
    p = proj.Project(folder=root, country="XXX", country_name="Testland", provider="ocha", provider_version="",
                     licence="CC BY-IGO", redistributable=True, crs=f.crs, h3_res=f.h3_res,
                     h3_parent_res=f.h3_parent_res, cell_cap=60_000, level_names=f.level_names,
                     level_names_plural=f.level_names_plural)
    p.save()
    raw = root / "build" / "sources" / "ocha" / "xxx.zip"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(b"boundaries\n")
    proj.write_sources(p, [SourceFile("ocha_xxx", "https://example.org/xxx.zip", raw, "ab" * 32, "2026-12-01", "OCHA",
                                      "CC BY-IGO", "", "")])
    (root / "matches").mkdir()
    (root / "matches" / "welfare.tsv").write_text(
        "source_key\tsource_parent\tunit_id\tunit_name\thow\tdecided\tby\n"
        "D00\t\tD00\tDistrict 00\texact_code\t\t\nD01\t\tD01\tDistrict 01\tconfirmed\t2026-12-01\tg\n"
        "D02\t\t\t\trejected\t2026-12-01\tg\nX99\t\t\t\tunmatched\t\t\n", encoding="utf-8", newline="\n")
    ctx = project_context_for(root)
    e1 = run_and_log(root, ctx, sp.spec())
    e2 = run_and_log(root, ctx, sp.spec(model="poisson", y={"key": "cases", "tf": "none"}, exposure="population",
                                        se="cl_" + sp.TOP_KEY, c=[]))
    e3 = run_and_log(root, ctx, sp.spec(x=[{"key": "lights", "tf": "none", "sign": "-"}], c=[]))
    set_hidden(root, e3["id"])
    s = sp.spec(statement="did not run")
    append(root, entry_of(s, {"unit": s["unit"], "error": "made-up failure"}, "made-1", "2026-12-01T00:00:00Z", None))
    cx, _ = jb.ContextCache(root).get()
    more.save_curve(root, more.curve(cx, e1, {"c": True, "u": False, "tf": True, "fe": False}))
    return root, [e1["id"], e2["id"], e3["id"]]


@pytest.fixture(scope="module")
def pp(project):
    return paper.load(project[0])


def entry(pp_, id_):
    return next(e for e in pp_.log if e["id"] == id_)


def every_output(pp_, ids) -> dict[str, str]:
    out = {f"table.{f}": tables.render(pp_, ids, f) for f in ("md", "tex")}
    out["table.stars.md"] = tables.render(pp_, ids, "md", ci=True, stars=True)
    out |= {f"appendix.{f}": appendix.render(pp_, f) for f in ("md", "tex")}
    out |= {f"methods.{f}": methods.render(pp_, f) for f in ("md", "tex")}
    out |= {f"numbers.{f}": numbers.render(pp_, f) for f in ("tex", "csv")}
    for name, data in (("table.docx", tables.render(pp_, ids, "docx")), ("appendix.docx", appendix.render(pp_, "docx"))):
        out[name] = " ".join(t.text or "" for t in ET.fromstring(zipfile.ZipFile(io.BytesIO(data))
                                                                  .read("word/document.xml")).iter(W + "t"))
    return out


def test_table_brief_controls_and_bare_tabular(project, pp):
    """brief: one Controls row of Yes/No for the controls' coefficients (named in the notes); bare: the tabular
    alone, the title and notes as comments, to \\input inside the author's own float."""
    _, (t1, _, t3) = project
    full, brief = tables.build(pp, [t1, t3]), tables.build(pp, [t1, t3], brief=True)
    lights = c.name(pp, "lights", "none")
    rows = lambda t, name: [r for r in t["rows"] if r and r[0] == name]
    assert len(rows(full, lights)) == 2 and len(rows(brief, lights)) == 1      # t1's control row gone, t3's x kept
    assert rows(brief, "Controls") == [["Controls", "Yes", "No"]] and not rows(full, "Controls")
    assert f"Controls (coefficients not shown): {lights}." in brief["notes"]
    lines = tables.render(pp, [t1], "tex", bare=True).splitlines()
    start = next(i for i, x in enumerate(lines) if x.startswith(r"\begin{tabular}"))
    assert all(x.startswith("%") for x in lines[:start]) and lines[-1] == r"\end{tabular}"
    assert not any(x.startswith(r"\begin{table}") for x in lines)


def test_table_values_equal_the_log_entries(project, pp):
    _, (t1, t2, _) = project
    t = tables.build(pp, [t1, t2])
    rows = {r[0]: r[1:] for r in t["rows"] if r is not None and r[0]}
    adj = log_bh(project[0])["adjusted"]
    E = [entry(pp, t1), entry(pp, t2)]
    x = [next(t for t in e["terms"] if t["role"] == "x") for e in E]
    name = c.name(pp, "n_shrines", "log1p")
    assert rows[name] == [c.num(tt["b"]) for tt in x]
    i = next(k for k, r in enumerate(t["rows"]) if r and r[0] == name)
    assert t["rows"][i + 1][1:] == [f"({c.num(tt['seR'])})" for tt in x]     # hc1 and clustered: seR
    assert rows["Headline p"] == [c.pnum(head_p(tt)) for tt in x]
    assert rows["BH-adjusted p"] == [c.pnum(adj[hyp_key(e, tt)]) for e, tt in zip(E, x)]
    assert rows["N"] == [str(e["n"]) for e in E] and rows["Test"] == [t1, t2]
    assert rows["R²"] == [c.num(E[0]["r2"]), ""] and rows["Pseudo-R²"] == ["", c.num(E[1]["pseudo"])]
    assert rows["Expected sign"] == ["positive", "positive"]
    assert rows["Conley cutoffs (km)"] == ["50, 100, 200, 500"] * 2
    assert any(f"{log_bh(project[0])['m']} distinct hypotheses" in n for n in t["notes"])
    # no stars by default; asked for, the thresholds are stated
    md = tables.render(pp, [t1, t2], "md")
    assert not any("*" in line for line in md.splitlines() if line.startswith("|")) and c.STARS_NOTE not in md
    ci = tables.build(pp, [t1, t2], ci=True, stars=True)
    i = next(k for k, r in enumerate(ci["rows"]) if r and r[0] == name)
    assert ci["rows"][i + 1][1] == f"[{c.num(x[0]['loR'])}, {c.num(x[0]['hiR'])}]"
    assert ci["rows"][i][1] == c.num(x[0]["b"]) + c.stars(head_p(x[0])) and c.STARS_NOTE in ci["notes"]
    got = list(csv.reader(io.StringIO(tables.render(pp, [t1, t2], "csv"))))
    assert got[1] == t["head"] and next(r for r in got[2:] if r and r[0] == name) == [name, *rows[name]]
    assert got[-len(t["notes"])][0].startswith("Notes: ") and len(got) == 3 + sum(r is not None for r in t["rows"]) + len(t["notes"])
    tex = tables.render(pp, [t1, t2], "tex")
    assert r"\toprule" in tex and r"\bottomrule" in tex and r"\documentclass" not in tex
    assert tables.render(pp, [t1, t2], "tex", standalone=True).rstrip().endswith(r"\end{document}")


def test_a_test_that_did_not_run_or_is_missing_is_refused(pp):
    with pytest.raises(c.PaperError, match="did not run"):
        tables.build(pp, ["made-1"])
    with pytest.raises(c.PaperError, match="no test"):
        tables.build(pp, ["nobody-9"])


def test_no_output_words_a_result_causally(project, pp):
    for name, text in every_output(pp, project[1][:2]).items():
        hits = CAUSAL.findall(re.sub(r"fixed effects", "", text, flags=re.IGNORECASE))
        assert not hits, (name, hits)


def test_the_docx_is_a_valid_zip_of_well_formed_xml_with_a_real_table(project, pp):
    ids = project[1][:2]
    for data, t, k in ((tables.render(pp, ids, "docx"), tables.build(pp, ids), 3),
                       (appendix.render(pp, "docx"), None, len(appendix.HEAD))):
        z = zipfile.ZipFile(io.BytesIO(data))
        assert z.testzip() is None
        assert set(z.namelist()) == {"[Content_Types].xml", "_rels/.rels", "word/_rels/document.xml.rels",
                                     "word/document.xml", "word/styles.xml"}
        for n in z.namelist():
            ET.fromstring(z.read(n))                  # raises on XML that is not well formed
        doc = ET.fromstring(z.read("word/document.xml"))
        tbls = list(doc.iter(W + "tbl"))
        assert len(tbls) == 1
        want = 1 + (sum(1 for r in t["rows"] if r is not None) if t else len(appendix.build(pp)["rows"]))
        trs = tbls[0].findall(W + "tr")
        assert len(trs) == want and all(len(tr.findall(W + "tc")) == k for tr in trs)
        assert all(tc.find(W + "p") is not None for tr in trs for tc in tr.findall(W + "tc"))
        assert doc.find(f"{W}body/{W}sectPr") is not None
    assert tables.render(pp, ids, "docx") == tables.render(pp, ids, "docx")      # same content, same bytes


@pytest.mark.skipif(shutil.which("pdflatex") is None, reason="pdflatex is not on PATH, so the LaTeX is not compiled")
def test_the_latex_compiles(project, pp, tmp_path):
    ids = project[1][:2]
    docs = {"table": tables.render(pp, ids, "tex", standalone=True),
            "appendix": appendix.render(pp, "tex", standalone=True),
            "methods": methods.render(pp, "tex", standalone=True)}
    (tmp_path / "numbers.tex").write_text(numbers.render(pp, "tex"), encoding="utf-8", newline="\n")
    first = numbers.rows(pp)[0]["macro"]
    docs["numbers"] = ("\\documentclass{article}\n\\input{numbers.tex}\n\\begin{document}\nn is \\" + first
                       + ".\n\\end{document}\n")
    for name, text in docs.items():
        (tmp_path / f"{name}.tex").write_text(text, encoding="utf-8", newline="\n")
        r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", f"{name}.tex"], check=False,
                           cwd=tmp_path,
                           capture_output=True, text=True, errors="replace", timeout=300)
        assert r.returncode == 0, (name, r.stdout[-2000:])


def test_numbers_macros_are_valid_unique_and_equal_the_entries(project, pp):
    R = numbers.rows(pp)
    names = [r["macro"] for r in R]
    assert all(re.fullmatch(r"[A-Za-z]+", n) for n in names) and len(set(names)) == len(names)
    shown = {e["id"] for e in c.chosen(pp)}
    assert {r["test"] for r in R} == shown and project[1][2] not in shown      # the hidden test is not shown
    raw = [json.loads(s) for s in (project[0] / LOG).read_text(encoding="utf-8").splitlines() if s.strip()]
    hashes = {o["id"]: o["hash"] for o in raw if o.get("type") == "test"}
    tex = numbers.render(pp, "tex")
    for r in R:
        e = entry(pp, r["test"])
        if r["quantity"] == "N":
            want = e["n"]
        elif r["quantity"] in ("RTwo", "PseudoRTwo"):
            want = e["r2" if r["quantity"] == "RTwo" else "pseudo"]
        else:
            t = next(t for t in e["terms"] if r["term"] == ("constant" if t["key"] is None else t["key"]
                                                            if t["tf"] == "none" else f"{t['tf']}({t['key']})"))
            o = c.own(e, t)
            want = {"Coef": t["b"], "Se": o["se"], "CiLow": o["lo"], "CiHigh": o["hi"], "P": o["p"], "PHead": head_p(t),
                    "PBh": c.bh_p(pp, e, t)}[r["quantity"]]
        assert r["value"] == want, r
        assert "\\newcommand{\\" + r["macro"] + "}{" + c.tex(r["text"]) + "}" in tex
        assert r["log_hash"] == hashes[r["test"]] and f"% test {r['test']}: log line SHA-256 {r['log_hash']}" in tex
    rows = list(csv.DictReader(io.StringIO(numbers.render(pp, "csv"))))
    assert [x["macro"] for x in rows] == names
    assert all(float(x["value"]) == r["value"] for x, r in zip(rows, R) if r["value"] is not None)
    assert numbers.letters("rauf-3") == "RaufDashThree" and numbers.letters("log1p") == "LogOneP"


def test_the_appendix_counts_are_log_bh(project, pp):
    b = log_bh(project[0])
    a = appendix.build(pp)
    assert b["hidden"] == 1
    tail = ("each run is logged, but none is in the adjustment, because what a hand-written script tests cannot be "
            "read from it.")
    n = len(read_log(project[0]))
    assert a["text"][0] == (f"We ran {n} tests of {b['m']} distinct hypotheses; 1 of these "
                            "tests is not shown in the main text and remains in the multiple-testing adjustment. "
                            f"An AI ran 0 of the {n} tests. We also ran code files 0 times; {tail}")
    # A run of a code file is a code-run event in the log (anora.workbench.run), counted here and nowhere in BH; a
    # test an AI ran carries "via": "ai:<provider>/<model>" (anora.ai) and is counted as the AI's.
    from anora.analysis.log import append_event
    copy = project[0].parent / "with-a-code-run"
    shutil.copytree(project[0], copy)
    append_event(copy, {"event": "code-run", "file": "code/a.py", "finished": True})
    run_and_log(copy, project_context_for(copy), sp.spec(), via="ai:openai/m1")
    assert appendix.disclosure(paper.load(copy)).endswith(
        f"An AI ran 1 of the {n + 1} tests. We also ran code files 1 time; {tail}")
    assert log_bh(copy)["m"] == b["m"]
    assert [r[0] for r in a["rows"] if r[0]] == [str(e["id"]) for e in read_log(project[0])]
    hidden = next(r for r in a["rows"] if r[0] == project[1][2])
    assert hidden[1] == "hidden" and hidden[5:7] == ["negative", c.observed(entry(pp, project[1][2])["terms"][1]["b"])]
    assert next(r for r in a["rows"] if r[0] == "made-1")[4] == "did not run: made-up failure"
    assert len(a["curves"]) == 1 and a["curves"][0].startswith(f"Test {project[1][0]}, ")
    assert a["curve_note"].startswith("Exploratory.") and "not logged" in a["curve_note"]
    assert "## Specification curves" in appendix.render(pp, "md")


def test_the_methods_paragraph_says_not_recorded_for_an_absent_field(project, pp):
    S = methods.sentences(pp)
    text = " ".join(s for s, _ in S)
    assert "(version not recorded; licence CC BY-IGO)" in text
    assert "For Welfare index, modelled: not recorded; native level: not recorded." in text
    assert ("For Night lights, modelled: yes (satellite composite); native level: province or territory (level 1), "
            f"coarser than the unit of test {project[1][0]}.") in text
    assert (f"Of its 4 distinct keys, matched to {pp.p.level_names_plural[2]} by code, 1 matched exactly, 1 were "
            "confirmed by a person, 1 were rejected and 1 remain unmatched.") in text
    assert "The boundary file xxx.zip has SHA-256 " + "ab" * 32 in text
    assert f"Hexagons are H3 cells at resolution {pp.p.h3_res}" in text and pp.p.crs in text
    assert "Dataset shrines is read from shrines.csv (SHA-256 shrines0000)." in text
    assert all(src for _, src in S)
    tex = methods.render(pp, "tex")
    assert "% 1: anora.toml [boundaries]" in tex
    assert "Where each sentence comes from:" in methods.render(pp, "md")


def test_cli_paper(project, tmp_path, capsys):
    root, (t1, t2, _) = project
    out = tmp_path / "t.docx"
    assert cli.main(["paper", "table", t1, t2, "--format", "docx", "--out", str(out), "--project", str(root)]) == 0
    assert zipfile.ZipFile(out).testzip() is None
    capsys.readouterr()
    assert cli.main(["paper", "table", t1, "--format", "md", "--project", str(root)]) == 0
    assert capsys.readouterr().out.startswith(f"**Tests {t1}**")
    assert cli.main(["paper", "numbers", "--out", str(tmp_path / "numbers.tex"), "--project", str(root)]) == 0
    assert (tmp_path / "numbers.tex").is_file() and (tmp_path / "numbers.csv").is_file()
    assert b"\r" not in (tmp_path / "numbers.tex").read_bytes()
    assert cli.main(["paper", "appendix", "--format", "md", "--project", str(root)]) == 0
    assert "We ran " in capsys.readouterr().out
    assert cli.main(["paper", "methods", "--format", "tex", "--project", str(root)]) == 0
    assert cli.main(["paper", "table", "nobody-9", "--project", str(root)]) == 2
    assert "no test #nobody-9" in capsys.readouterr().err
    assert cli.main(["paper", "appendix", "--format", "docx", "--project", str(root)]) == 2


def test_server_paper(project, pp, tmp_path):
    root, (t1, t2, _) = project
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        r = cl.get(f"/api/paper/table?ids={t1},{t2}&format=md")
        assert r.status_code == 200 and r.text == tables.render(pp, [t1, t2], "md")
        assert "content-disposition" not in r.headers
        r = cl.get(f"/api/paper/table?ids={t1}&format=tex&download=1")
        assert 'filename="paper_table.tex"' in r.headers["content-disposition"]
        r = cl.get(f"/api/paper/table?ids={t1}&format=csv")
        assert r.headers["content-type"].startswith("text/csv") and r.text == tables.render(pp, [t1], "csv")
        r = cl.get(f"/api/paper/table?ids={t1},{t2}&format=json&stars=1")   # what Figures draws on screen
        assert r.headers["content-type"].startswith("application/json") and r.json() == tables.build(pp, [t1, t2], stars=True)
        r = cl.get(f"/api/paper/table?ids={t1}&format=docx")
        assert r.status_code == 200 and zipfile.ZipFile(io.BytesIO(r.content)).testzip() is None
        assert r.text and "attachment" in r.headers["content-disposition"]
        assert cl.get("/api/paper/appendix?format=md").text == appendix.render(pp, "md")
        assert cl.get("/api/paper/methods").text == methods.render(pp, "md")
        assert cl.get("/api/paper/numbers?format=csv").text == numbers.render(pp, "csv")
        assert cl.get("/api/paper/table").status_code == 422
        assert cl.get("/api/paper/table?ids=../x").status_code == 422
        assert cl.get("/api/paper/methods?format=docx").status_code == 422
        r = cl.get("/api/paper/table?ids=nobody-9")
        assert r.status_code == 400 and "no test" in r.json()["detail"]


def test_the_export_package_writes_paper(project, tmp_path):
    root, _ = project
    out = build_package(root, tmp_path / "pkg", include=("results",))
    assert sorted(f.name for f in (out / "paper").iterdir()) == sorted([*paper.FILES, *paper.TABLE_FILES])
    assert (out / "paper" / "appendix.md").read_text(encoding="utf-8") == appendix.render(paper.load(root), "md")
    assert "We ran " in (out / "paper" / "appendix.md").read_text(encoding="utf-8")


def test_summary_statistics_describe_the_tests_sample(project, pp, tmp_path, capsys):
    import numpy as np

    from anora.paper import sumstats
    from anora.stats.design import cj_data
    root, (t1, t2, _) = project
    t = sumstats.build(pp, [t1])
    e = entry(pp, t1)
    assert [r[1] for r in t["rows"]] == ["Outcome", "Explanatory", "Control"] and {r[2] for r in t["rows"]} == {str(e["n"])}
    y = np.array(cj_data(pp.ctx, e["spec"], e["unit"])["y"])
    assert t["rows"][0][3] == c.num(float(y.mean())) and t["rows"][0][4] == c.num(float(y.std(ddof=1)))
    tex = sumstats.render(pp, [t1], "tex")
    assert tex.startswith("% Anora summary statistics from the project's data") and "log.jsonl" not in tex
    assert "Summary statistics, test" in sumstats.render(pp, [t2], "md")
    with pytest.raises(c.PaperError, match="name one test"):
        sumstats.build(pp, [t1, t2])
    assert cli.main(["paper", "sumstats", t1, "--format", "md", "--project", str(root)]) == 0
    assert capsys.readouterr().out.startswith(f"**Summary statistics, test {t1}**")
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        assert cl.get(f"/api/paper/sumstats?ids={t1}&format=md").text == sumstats.render(pp, [t1], "md")
        assert cl.get("/api/paper/sumstats").status_code == 422
        assert cl.get(f"/api/paper/sumstats?ids={t1}&format=md&corr=true").text == sumstats.render(pp, [t1], "md", corr=True)
    k = sumstats.build(pp, [t1], corr=True)
    d = cj_data(pp.ctx, e["spec"], e["unit"])
    R = np.corrcoef(np.column_stack([d["y"], *d["X"][1:]]), rowvar=False)
    assert k["head"] == ["", "(1)", "(2)", "(3)"] and k["rows"][0][1:] == ["1", "", ""]
    assert k["rows"][2][1] == c.num(float(R[2, 0])) and k["rows"][2][3] == "1" and k["rows"][1][3] == ""
    assert sumstats.render(pp, [t1], "tex", corr=True).startswith("% Anora correlations from the project's data")
    assert cli.main(["paper", "sumstats", t1, "--corr", "--format", "md", "--project", str(root)]) == 0
    assert capsys.readouterr().out.startswith(f"**Correlations, test {t1}**")


def test_summary_statistics_refuse_changed_data(project, tmp_path):
    from anora.paper import sumstats
    root, (t1, _, _) = project
    copy = tmp_path / "p"
    shutil.copytree(root, copy)
    rec = copy / "recipes" / "welfare.toml"
    rec.write_text(rec.read_text(encoding="utf-8") + "# edited\n", encoding="utf-8", newline="\n")
    with pytest.raises(c.PaperError, match="data changed"):
        sumstats.build(paper.load(copy), [t1])


def test_coefplot_draws_the_logged_estimates(project, pp, tmp_path, capsys):
    from xml.etree import ElementTree as ET2

    from anora.paper import coefplot
    root, (t1, t2, _) = project
    R = coefplot.rows(pp, [t1, t2])
    t = next(x for x in entry(pp, t1)["terms"] if x["role"] == "x")
    assert R[0]["test"] == str(t1) and R[0]["b"] == t["b"] and R[0]["lo"] == c.own(entry(pp, t1), t)["lo"]
    svg = coefplot.render(pp, [t1, t2], "svg")
    tree = ET2.fromstring(svg)                                       # well-formed
    assert len(tree.findall("{http://www.w3.org/2000/svg}circle")) == len(R) and "(Poisson)" in svg
    assert coefplot.render(pp, [t1], "csv").splitlines()[0] == "test,outcome,term,model,b,lo,hi,se"
    assert cli.main(["paper", "coefplot", t1, "--format", "csv", "--project", str(root)]) == 0
    assert capsys.readouterr().out.startswith("test,outcome")
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        r = cl.get(f"/api/paper/coefplot?ids={t1},{t2}")
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml") and r.text == svg
        assert cl.get("/api/paper/coefplot").status_code == 422


def test_summary_statistics_are_blinded_with_the_outcome(project, tmp_path, capsys):
    from anora.analysis import prereg as pr
    root, (t1, _, _) = project
    copy = tmp_path / "p"
    shutil.copytree(root, copy)
    pr.draft(copy, title="T", blind=True)
    pr.add_test(copy, project_context_for(copy), sp.spec())                 # welfare, t1's outcome, is planned
    assert cli.main(["paper", "sumstats", t1, "--format", "md", "--project", str(copy)]) == 2
    assert "blinded" in capsys.readouterr().err
    with TestClient(create_app(copy, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        r = cl.get(f"/api/paper/sumstats?ids={t1}&format=md")
        assert r.status_code == 403 and "welfare" in r.json()["detail"], r.text
        assert cl.get(f"/api/paper/sumstats?ids={t1}&format=md&corr=true").status_code == 403
        for part in ("quantiles", "spatial", "checks"):
            assert cl.get(f"/api/paper/{part}?ids={t1}&format=md").status_code == 403, part
        assert cl.get(f"/api/lisa?unit={sp.FINE_KEY}&x=composite").status_code == 403
    assert cli.main(["paper", "spatial", t1, "--format", "md", "--project", str(copy)]) == 2


def test_quantile_table_puts_the_tests_quantile_fits_beside_its_ols(project, pp, tmp_path, capsys):
    from anora.analysis import more
    from anora.paper import quantiles
    root, (t1, t2, _) = project
    e = entry(pp, t1)
    t = quantiles.build(pp, [t1])
    assert t["head"] == ["", "OLS", "q = 0.1", "q = 0.25", "q = 0.5", "q = 0.75", "q = 0.9"]
    med = more.quantile_of(pp.ctx, e, 0.5)["terms"]
    assert len(t["rows"]) == 2 * len(med)
    assert t["rows"][0][1] == c.num(med[0]["ols"]) and t["rows"][0][4] == c.num(med[0]["b"])
    assert t["rows"][1][4] == f"({c.num(med[0]['se'])})"
    assert quantiles.render(pp, [t1], "tex").startswith("% Anora quantile regressions from the project's data")
    with pytest.raises(c.PaperError, match="name one test"):
        quantiles.build(pp, [t1, t2])
    assert cli.main(["paper", "quantiles", t1, "--format", "md", "--project", str(root)]) == 0
    assert capsys.readouterr().out.startswith(f"**Quantile regressions, test {t1}**")
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        assert cl.get(f"/api/paper/quantiles?ids={t1}&format=md").text == quantiles.render(pp, [t1], "md")
        assert cl.get("/api/paper/quantiles").status_code == 422


def test_spatial_models_table(project, pp, tmp_path, capsys):
    from anora.analysis import more
    from anora.paper import spatial
    root, (t1, t2, _) = project
    e = entry(pp, t1)
    t = spatial.build(pp, [t1])
    d = more.lag_of(pp.ctx, e)
    assert t["head"] == ["", "OLS", "Spatial lag", "Spatial error", "SLX", "Spatial Durbin"]
    assert t["rows"][0][5] == c.num(d["sdm"]["terms"][0]["b"]) and all(len(r) == 6 for r in t["rows"])
    assert t["rows"][0][1] == c.num(d["terms"][0]["b_ols"]) and t["rows"][0][2] == c.num(d["terms"][0]["b"])
    assert any(r[0] == "ρ (W y)" and r[2] == c.num(d["rho"]) for r in t["rows"])
    assert spatial.render(pp, [t1], "tex").startswith("% Anora spatial models from the project's data")
    with pytest.raises(c.PaperError, match="name one test"):
        spatial.build(pp, [t1, t2])
    assert cli.main(["paper", "spatial", t1, "--format", "md", "--project", str(root)]) == 0
    assert capsys.readouterr().out.startswith(f"**Spatial models, test {t1}**")
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        assert cl.get(f"/api/paper/spatial?ids={t1}&format=md").text == spatial.render(pp, [t1], "md")
        assert cl.get("/api/paper/spatial").status_code == 422


def test_checks_table_has_each_ols_tests_diagnostics(project, pp, tmp_path, capsys):
    from anora.analysis import more
    from anora.paper import checks
    root, (t1, t2, t3) = project
    t = checks.build(pp, [t1, t3])
    d1 = more.diagnostics_of(pp.ctx, entry(pp, t1))
    assert t["head"] == ["", "(1)", "(2)"] and t["rows"][0] == ["Test", str(t1), str(t3)]
    rows = {r[0]: r[1:] for r in t["rows"]}
    assert rows["N"][0] == str(d1["n"]) and rows["Breusch-Pagan p"][0] == c.pnum(d1["bp"]["p"])
    assert rows["White p"][0] == c.pnum(d1["white"]["p"]) and rows["Condition number"][0] == c.num(d1["cond"])
    assert rows["Largest VIF"][0] == c.num(max(x["vif"] for x in d1["terms"]))
    with pytest.raises(c.PaperError, match="Poisson"):
        checks.build(pp, [t1, t2])
    assert checks.render(pp, [t1], "tex").startswith("% Anora specification checks from the project's data")
    assert cli.main(["paper", "checks", t1, t3, "--format", "md", "--project", str(root)]) == 0
    assert capsys.readouterr().out.startswith("**Specification checks**")
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        assert cl.get(f"/api/paper/checks?ids={t1},{t3}&format=md").text == checks.render(pp, [t1, t3], "md")
        assert cl.get("/api/paper/checks").status_code == 422


def test_eform_shows_poisson_columns_as_rate_ratios(project, pp, tmp_path):
    import math

    from anora.paper import tables
    root, (t1, t2, _) = project
    plain, ef = tables.build(pp, [t1, t2]), tables.build(pp, [t1, t2], eform=True)
    e2 = entry(pp, t2)
    t = next(x for x in e2["terms"] if x["role"] == "x")
    name = c.name(pp, t["key"], t["tf"])
    i = next(j for j, r in enumerate(ef["rows"]) if r and r[0] == name)
    assert ef["rows"][i][2] == c.num(math.exp(t["b"])) and ef["rows"][i + 1][2] == f"({c.num(math.exp(t['b']) * t['seR'])})"
    assert ef["rows"][i][1] == plain["rows"][i][1]                    # the OLS column is unchanged
    assert any("rate ratios" in n for n in ef["notes"]) and not any("rate ratios" in n for n in plain["notes"])
    ci = tables.build(pp, [t2], ci=True, eform=True)
    j = next(k for k, r in enumerate(ci["rows"]) if r and r[0] == name)
    assert ci["rows"][j + 1][1] == f"[{c.num(math.exp(t['loR']))}, {c.num(math.exp(t['hiR']))}]"
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        assert cl.get(f"/api/paper/table?ids={t1},{t2}&format=md&eform=1").text == tables.render(pp, [t1, t2], "md", eform=True)


def test_a_line_break_in_a_title_cannot_end_a_latex_comment():
    from anora.paper import tables
    assert tables.comment("A\n\\input{x}") == "A \\input{x}" and tables.comment("n1\r\nmore") == "n1 more"


# ---- the paper's own text (anora.paper.manuscript) and the export for submission ---------------------------------

def test_the_template_inputs_what_anora_writes_and_starts_once(project, tmp_path):
    from anora.paper import manuscript
    from anora.workbench import Conflict
    from anora.workbench import files as wf
    copy = tmp_path / "p"
    shutil.copytree(project[0], copy)
    f = manuscript.start(copy)
    assert f["path"] == "code/paper/main.tex" and f["writable"] and f["text"] == manuscript.TEMPLATE
    for inp in ("numbers", "methods", "table", "appendix"):
        assert f"\\input{{{inp}}}" in manuscript.TEMPLATE
    assert all(x in manuscript.TEMPLATE for x in (r"\begin{abstract}", r"\section{Introduction}", r"\bibliography"))
    with pytest.raises(Conflict):
        manuscript.start(copy)
    wf.write(copy, "code/paper/references.bib", "@misc{x, title={X}}\n")
    assert manuscript.sources(copy) == ["code/paper/main.tex", "code/paper/references.bib"]


def test_tex_is_found_on_the_path_in_order(monkeypatch):
    from anora import external
    on = {"pdflatex": "/tex/pdflatex", "tectonic": "/tex/tectonic"}
    monkeypatch.setattr(external.shutil, "which", lambda n: on.get(n))
    assert external.find_tex().stem == "pdflatex"                # latexmk comes first, but is absent
    on["latexmk"] = "/tex/latexmk"
    assert external.find_tex().stem == "latexmk"
    on.clear()
    assert external.find_tex() is None and external.tex_places()[0] == "latexmk on PATH"


def test_without_tex_the_build_writes_the_tex_and_says_so(project, tmp_path, monkeypatch):
    from anora.paper import manuscript
    monkeypatch.setattr(manuscript, "find_tex", lambda: None)
    copy = tmp_path / "p"
    shutil.copytree(project[0], copy)
    t1 = project[1][0]
    assert "start it from the template" in manuscript.build_pdf(copy)["log"]
    manuscript.start(copy)
    r = manuscript.build_pdf(copy, [t1])
    assert not r["ok"] and r["tex"] is None and r["pdf"] is None and "no TeX was found" in r["log"]
    built = copy / "build" / "paper"
    assert (built / "main.tex").read_text(encoding="utf-8") == manuscript.TEMPLATE
    assert (built / "table.tex").read_text(encoding="utf-8") == tables.render(paper.load(copy), [t1], "tex")
    assert {"numbers.tex", "methods.tex", "appendix.tex", "coefplot.svg"} <= {f.name for f in built.iterdir()}


@pytest.mark.skipif(not any(shutil.which(n) for n in ("latexmk", "pdflatex", "tectonic")),
                    reason="no TeX on PATH, so the template is not compiled")
def test_the_template_compiles(project, tmp_path):
    from anora.paper import manuscript
    copy = tmp_path / "p"
    shutil.copytree(project[0], copy)
    manuscript.start(copy)
    r = manuscript.build_pdf(copy, project[1][:2])
    assert r["ok"] and (copy / r["pdf"]).is_file(), r["log"]


def test_the_package_carries_the_paper_and_how_to_rebuild_it(project, tmp_path):
    from anora.export import ExportError
    from anora.export.verify import check_files
    from anora.paper import manuscript
    copy = tmp_path / "p"
    shutil.copytree(project[0], copy)
    manuscript.start(copy)
    t2 = project[1][1]
    out = build_package(copy, tmp_path / "pkg", paper_ids=[t2])
    assert {f.name for f in (out / "paper").iterdir()} == {"main.tex", *paper.FILES, *paper.TABLE_FILES}
    assert (out / "paper" / "main.tex").read_bytes() == (copy / manuscript.MAIN).read_bytes()
    assert (out / "paper" / "table.tex").read_text(encoding="utf-8") == tables.render(paper.load(copy), [t2], "tex")
    assert any((out / "code" / lang).is_dir() for lang in ("stata", "r", "python"))
    assert "### Rebuilding the paper" in (out / "README.md").read_text(encoding="utf-8")
    assert "paper/main.tex" in (out / "MANIFEST.sha256").read_text(encoding="utf-8")
    assert check_files(out)["result"] == "PASS"
    with pytest.raises(ExportError, match="no test that ran"):
        build_package(copy, tmp_path / "pkg2", paper_ids=["made-1"])


def test_the_server_starts_the_main_file_builds_and_exports_for_submission(project, tmp_path, monkeypatch):
    from anora.paper import manuscript
    monkeypatch.setattr(manuscript, "find_tex", lambda: None)
    copy = tmp_path / "p"
    shutil.copytree(project[0], copy)
    t1 = project[1][0]
    w = {"X-Anora": "1"}
    with TestClient(create_app(copy, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        assert cl.get("/api/paper/manuscript").json()["exists"] is False
        assert cl.post("/api/paper/manuscript", headers=w).status_code == 201
        assert cl.post("/api/paper/manuscript", headers=w).status_code == 409
        assert cl.get("/api/paper/manuscript").json()["exists"] is True
        r = cl.post("/api/paper/pdf", json={"ids": [t1]}, headers=w).json()
        assert r["ok"] is False and "no TeX" in r["log"]
        assert cl.get("/api/paper/main.pdf").status_code == 404
        assert cl.post("/api/paper/pdf", json={"ids": ["../x"]}, headers=w).status_code == 422
        r = cl.post("/api/export", json={"paper_ids": [t1]}, headers=w)
        assert r.status_code == 200, r.text
        assert {"paper/main.tex", "paper/table.tex"} <= {x["path"] for x in r.json()["included"]}
        assert cl.post("/api/export", json={"paper_ids": "x"}, headers=w).status_code == 422


def test_a_blinded_plan_refuses_the_package_from_the_page_python_and_the_cli(project, tmp_path):
    # Its data/layers/*.csv, the scripts' inline data and the workbench tables would hold the planned outcome.
    from anora.analysis import prereg as pr
    from anora.export import ExportError
    copy = tmp_path / "p"
    shutil.copytree(project[0], copy)
    pr.draft(copy, title="T", blind=True)
    pr.add_test(copy, project_context_for(copy), sp.spec())          # welfare, a planned outcome
    with TestClient(create_app(copy, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        r = cl.post("/api/export", json={"paper_ids": [project[1][0]]}, headers={"X-Anora": "1"})
        assert r.status_code == 400 and "blinding" in r.json()["detail"] and "welfare" in r.json()["detail"]
        assert cl.get("/api/export/manifest").status_code == 400
    assert not (copy / "build" / "exports").exists()                                # nothing written
    with pytest.raises(ExportError, match="blinding"):
        build_package(copy, tmp_path / "pkg")
    assert not (tmp_path / "pkg").exists()
    assert cli.main(["export", str(tmp_path / "pkg3"), "--project", str(copy)]) != 0
    assert not (tmp_path / "pkg3").exists()


def test_blinding_refuses_the_pdf_and_a_zip_made_before_it(project, tmp_path, monkeypatch):
    # main.tex can \input any file of the project (../exports/<ts>/data/layers/<outcome>.csv), and a zip made before
    # the plan blinded an outcome holds its values.
    from anora.analysis import prereg as pr
    from anora.paper import manuscript
    from anora.workbench import Blinded
    monkeypatch.setattr(manuscript, "find_tex", lambda: None)
    copy = tmp_path / "p"
    shutil.copytree(project[0], copy)
    manuscript.start(copy)
    (copy / manuscript.BUILD).mkdir(parents=True)
    (copy / manuscript.BUILD / "main.pdf").write_bytes(b"%PDF-1.4 made before the plan\n")
    w = {"X-Anora": "1"}
    with TestClient(create_app(copy, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        name = cl.post("/api/export", headers=w).json()["name"]
        assert cl.get(f"/api/export/{name}.zip").status_code == 200
        assert cl.get("/api/paper/main.pdf").status_code == 200
        pr.draft(copy, title="T", blind=True)
        pr.add_test(copy, project_context_for(copy), sp.spec())          # welfare, a planned outcome
        for r in (cl.get(f"/api/export/{name}.zip"), cl.get("/api/paper/main.pdf"),
                  cl.post("/api/paper/pdf", json={"ids": [project[1][0]]}, headers=w)):
            assert r.status_code == 403 and "welfare" in r.json()["detail"], r.text
    with pytest.raises(Blinded, match="welfare"):
        manuscript.build_pdf(copy)


def test_every_file_of_code_paper_reaches_the_build_and_the_package(project, tmp_path, monkeypatch):
    from anora.export.verify import check_files
    from anora.paper import manuscript
    monkeypatch.setattr(manuscript, "find_tex", lambda: None)
    copy = tmp_path / "p"
    shutil.copytree(project[0], copy)
    manuscript.start(copy)
    figs = copy / "code" / "paper" / "figures"
    figs.mkdir()
    (figs / "map.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (copy / "code" / "paper" / "journal.sty").write_text("% a style\n", encoding="utf-8")
    (copy / "code" / "paper" / ".secret").write_text("not sent\n", encoding="utf-8")
    want = {"code/paper/main.tex", "code/paper/journal.sty", "code/paper/figures/map.png"}
    assert set(manuscript.sources(copy)) == want
    manuscript.build_pdf(copy)
    assert (copy / "build" / "paper" / "figures" / "map.png").read_bytes() == (figs / "map.png").read_bytes()
    assert (copy / "build" / "paper" / "journal.sty").is_file() and not (copy / "build" / "paper" / ".secret").exists()
    out = build_package(copy, tmp_path / "pkg")
    assert {"paper/figures/map.png", "paper/journal.sty"} <= {f.relative_to(out).as_posix() for f in out.rglob("*")}
    assert check_files(out)["result"] == "PASS"         # the manifest lists what was written


def test_a_bad_id_keeps_the_last_build_and_tex_runs_without_a_shell_or_files_above(project, tmp_path, monkeypatch):
    import sys

    from anora.paper import manuscript
    monkeypatch.setattr(manuscript, "find_tex", lambda: None)
    copy = tmp_path / "p"
    shutil.copytree(project[0], copy)
    manuscript.start(copy)
    t1 = project[1][0]
    manuscript.build_pdf(copy, [t1, t1])
    with pytest.raises(c.PaperError):
        manuscript.build_pdf(copy, ["nobody-9"])
    assert (copy / "build" / "paper" / "table.tex").is_file()
    for name in ("pdflatex", "latexmk"):
        assert all("-no-shell-escape" in a for a in manuscript.command(manuscript.Path(f"/tex/{name}")))
    show = "import os; print(os.environ['openin_any'], os.environ['openout_any'])"
    code, out = manuscript._run([sys.executable, "-c", show], tmp_path)
    assert code == 0 and out.split() == ["p", "p"]
    monkeypatch.setattr(manuscript, "TIMEOUT", 1)
    assert manuscript._run([sys.executable, "-c", "import time; time.sleep(30)"], tmp_path) == (None, "")
