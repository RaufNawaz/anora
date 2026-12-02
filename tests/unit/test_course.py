"""Teaching packs (anora.course, `anora course`): a task made from a logged test; a package that reproduces it meets
it; a wrong coefficient, a missing test and an unstated sign do not; a package that fails verification scores 0;
the gradebook CSV. Python re-runs only, as in test_verify."""
from __future__ import annotations

import csv
import io
import shutil
import tomllib

import pytest
import synthetic_project as sp
from test_export import make

from anora import cli
from anora import course as cs
from anora.analysis.log import read_log
from anora.export import build_package

PY = ("python",)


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
    c = tomllib.loads((course / "course.toml").read_text(encoding="utf-8"))
    t = c["task"][0]
    assert (t["id"], t["unit"], t["y"], t["term"], t["tf_term"], t["sign"], t["points"]) == (
        "t1", sp.FINE_KEY, "welfare", "n_shrines", "log1p", "+", 2)
    assert "Week 3" in (course / "README.md").read_text(encoding="utf-8")
    with pytest.raises(cs.CourseError, match="already exists"):
        cs.new(course, "again")
    with pytest.raises(cs.CourseError, match="no test #999"):
        cs.task_from_test(course, built[0], 999, "x")


def test_a_reproducing_package_meets_it(built, course):
    for sub in (built[1], built[1].with_name("pkg.zip")):
        r = cs.grade(course, sub, PY)
        assert r["verified"] and r["points"] == 2 == r["max"], r
        assert r["tasks"][0]["result"] == "met"


def test_wrong_missing_and_unstated_sign(built, course):
    c = cs.load(course)
    t = c["task"][0]
    log = read_log(built[0])
    c["task"] = [t | {"id": "w", "b": t["b"] * 1.01}, t | {"id": "m", "term": "lights"}]
    got = {r["task"]: r["result"] for r in cs.grade_log(c, log)}
    assert got == {"w": "wrong", "m": "missing"}
    unsigned = [e | {"terms": [x | {"sign": None} for x in e["terms"]]} if not e.get("error") else e for e in log]
    r = cs.grade_log({"task": [t]}, unsigned)[0]
    assert r["result"] == "wrong" and "sign" in r["detail"]
    hidden = [e | {"cleared": True} for e in log]
    assert cs.grade_log({"task": [t]}, hidden)[0]["result"] == "missing"


def test_an_unverified_package_scores_nothing(built, course, tmp_path):
    pkg = tmp_path / "pkg"
    shutil.copytree(built[1], pkg)
    (pkg / "extra.txt").write_text("x", encoding="utf-8")
    r = cs.grade(course, pkg, PY)
    assert not r["verified"] and r["points"] == 0 and r["tasks"][0]["result"] == "met"
    assert any(f["check"] == "files" for f in r["failed"])


def test_cli_gradebook(built, course, tmp_path, capsys):
    out = tmp_path / "grades.csv"
    assert cli.main(["course", "grade", str(course), str(built[1]), "--out", str(out)]) == 0
    rows = list(csv.DictReader(io.StringIO(out.read_text(encoding="utf-8"))))
    assert rows[0]["verified"] == "yes" and rows[0]["points"] == "2" and rows[0]["t1"].startswith("met")
    assert "2 of 2" in capsys.readouterr().out
