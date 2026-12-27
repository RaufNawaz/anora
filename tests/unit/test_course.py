"""Teaching packs (anora.course, `anora course`): a task made from a logged test; a package whose test reproduces
on the course project meets it; a wrong coefficient, a missing test, an unstated sign and a sign stated only after
an unsigned run do not; a forged log (numbers that its specification does not give) does not; a package without a
manifest or with a changed file scores 0; one unreadable submission does not stop the gradebook. No submitted code
is run."""
from __future__ import annotations

import csv
import io
import json
import shutil
import tomllib

import pytest
import synthetic_project as sp
from test_export import make

from anora import cli
from anora import course as cs
from anora.analysis.context import project_context_for
from anora.analysis.log import read_log
from anora.analysis.verify_log import ZERO, seal
from anora.export import build_package


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("course")
    root = make(base / "p", redistributable=False)
    pkg = build_package(root, base / "pkg", make_zip=True)
    return root, pkg


@pytest.fixture
def course(built, tmp_path):
    root, _ = built
    first = next(e for e in read_log(root) if not e.get("error"))
    d = tmp_path / "course"
    cs.new(d, "Week 3")
    cs.task_from_test(d, root, first["id"], "Regress welfare on log(1 + shrines) with lights, HC1 errors.", points=2)
    return d


def test_a_task_from_a_test(built, course):
    t = tomllib.loads((course / "course.toml").read_text(encoding="utf-8"))["task"][0]
    assert (t["id"], t["unit"], t["y"], t["term"], t["tf_term"], t["sign"], t["points"]) == (
        "t1", sp.FINE_KEY, "welfare", "n_shrines", "log1p", "+", 2)
    assert "Week 3" in (course / "README.md").read_text(encoding="utf-8")
    with pytest.raises(cs.CourseError, match="already exists"):
        cs.new(course, "again")
    with pytest.raises(cs.CourseError, match="no test #999"):
        cs.task_from_test(course, built[0], 999, "x")


def test_a_reproducing_package_meets_it(built, course):
    for sub in (built[1], built[1].with_name("pkg.zip")):
        r = cs.grade(course, sub, built[0])
        assert r["verified"] and r["points"] == 2 == r["max"], r
        assert r["tasks"][0]["result"] == "met" and "reproduced on the course data" in r["tasks"][0]["detail"]


def test_wrong_missing_relative_and_signs(built, course):
    c = cs.load(course)
    t = c["task"][0]
    log = read_log(built[0])
    c["task"] = [t | {"id": "w", "b": t["b"] * 1.01}, t | {"id": "m", "term": "lights"}]
    assert {r["task"]: r["result"] for r in cs.grade_log(c, log)} == {"w": "wrong", "m": "missing"}
    small = {"task": [t | {"b": 3e-4}]}                    # relative, not absolute, below 1
    e = next(x for x in log if not x.get("error"))
    near = [e | {"terms": [x | {"b": 3.009e-4} if x.get("key") == "n_shrines" else x for x in e["terms"]]}]
    assert cs.grade_log(small, near)[0]["result"] == "wrong"
    unsigned = [x | {"terms": [y | {"sign": None} for y in x["terms"]]} if not x.get("error") else x for x in log]
    r = cs.grade_log({"task": [t]}, unsigned)[0]
    assert r["result"] == "wrong" and "did not state the sign" in r["detail"]
    later = unsigned + [x for x in log if not x.get("error")][:1]      # the sign stated only after an unsigned run
    assert cs.grade_log({"task": [t]}, later)[0]["result"] == "wrong"
    signed_then_not = log + unsigned[:1]                               # a later unsigned re-run does not undo it
    assert cs.grade_log({"task": [t]}, signed_then_not)[0]["result"] == "met"
    assert cs.grade_log({"task": [t]}, [x | {"cleared": True} for x in log])[0]["result"] == "missing"


def test_a_forged_log_does_not_reproduce(built, course, tmp_path):
    """A hand-made log with a valid chain: the answer's b on a specification that does not give it."""
    t = cs.load(course)["task"][0]
    real = next(e for e in read_log(built[0]) if not e.get("error"))
    other = real["spec"] | {"c": []}                     # without the control: another coefficient
    forged = real | {"spec": other}
    ctx = project_context_for(built[0])
    from anora.stats.run import run_spec
    r = cs.grade_log({"task": [t]}, [forged], lambda s: run_spec(ctx, s, s["unit"], False))[0]
    assert r["result"] == "wrong" and "on the course data" in r["detail"]
    # The reviewer's package: a README and a two-line log, no code and no manifest.
    pkg = tmp_path / "forged"
    (pkg / "results").mkdir(parents=True)
    shutil.copy(built[1] / "README.md", pkg / "README.md")
    head = seal({"format": "anora-log", "v": 2, "created": "2026-12-02T00:00:00Z", "by": "x", "prev": ZERO})
    body = {k: v for k, v in real.items() if k not in ("hash", "prev")} | {"type": "test",
                                                                          "prev": json.loads(head)["hash"]}
    (pkg / "results" / "log.jsonl").write_text(head + "\n" + seal(body) + "\n", encoding="utf-8")
    g = cs.grade(course, pkg, ctx=ctx)
    assert not g["verified"] and g["points"] == 0 and any(f["check"] == "files" for f in g["failed"])


def test_the_refit_itself_must_give_the_answer(built, course):
    """The audit's case: a logged b near the answer, on a specification whose fit on the course data is not within tol
    of it, is wrong; and a logged b the fit does not give (to the reruns' rule) is wrong even when both are near."""
    t = cs.load(course)["task"][0] | {"tol": 0.05}
    real = next(e for e in read_log(built[0]) if not e.get("error"))
    b = next(x["b"] for x in real["terms"] if x.get("key") == "n_shrines")
    ctx = project_context_for(built[0])
    from anora.stats.run import run_spec
    refit = lambda s: run_spec(ctx, s, s["unit"], False)

    def logged(v):
        return [real | {"terms": [x | {"b": v} if x.get("key") == "n_shrines" else x for x in real["terms"]]}]
    # The answer 7% above the fit; the logged b 4% above it: within 0.05 of the answer, and of the fit too.
    r = cs.grade_log({"task": [t | {"b": b * 1.07}]}, logged(b * 1.04), refit)[0]
    assert r["result"] == "wrong" and "on the course data" in r["detail"], r
    assert cs.grade_log({"task": [t | {"b": b * 1.07}]}, logged(b * 1.04))[0]["result"] == "met"   # no refit: as logged
    # The answer is the fit; the logged b 1% off it: the log's number is not what its specification gives.
    r = cs.grade_log({"task": [t | {"b": b}]}, logged(b * 1.01), refit)[0]
    assert r["result"] == "wrong" and "on the course data" in r["detail"], r
    assert cs.grade_log({"task": [t | {"b": b}]}, logged(b), refit)[0]["result"] == "met"


def test_an_unverified_package_scores_nothing(built, course, tmp_path):
    pkg = tmp_path / "pkg"
    shutil.copytree(built[1], pkg)
    (pkg / "extra.txt").write_text("x", encoding="utf-8")
    r = cs.grade(course, pkg, built[0])
    assert not r["verified"] and r["points"] == 0 and r["tasks"][0]["result"] == "met"
    assert any(f["check"] == "files" for f in r["failed"])


def test_cli_gradebook(built, course, tmp_path, capsys):
    out = tmp_path / "grades.csv"
    junk = tmp_path / "not-a-package.txt"
    junk.write_text("=HYPERLINK(1)", encoding="utf-8")
    zp = built[1].with_name("pkg.zip")                  # the same package twice: a copied log
    assert cli.main(["course", "grade", str(course), str(built[1]), str(junk), str(zp), "--project", str(built[0]),
                     "--out", str(out)]) == 0
    rows = list(csv.DictReader(io.StringIO(out.read_text(encoding="utf-8"))))
    assert rows[0]["verified"] == "yes" and rows[0]["points"] == "2" and rows[0]["t1"].startswith("met")
    assert rows[1]["verified"] == "no" and rows[1]["points"] == "0" and "neither a folder" in rows[1]["failed checks"]
    assert rows[0]["shares logged tests with"] == "pkg.zip" and rows[2]["shares logged tests with"] == "pkg"
    assert rows[1]["shares logged tests with"] == ""
    said = capsys.readouterr().out
    assert "2 of 2" in said and "one log was copied" in said
    assert cs._cell("=1+1") == "'=1+1" and cs._cell("-x") == "'-x" and cs._cell("ok") == "ok"
