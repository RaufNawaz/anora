"""The course in the rail (PLAN_1_0 0.4 COURSE; docs/VISION_1_0.md Move 7): the students' sheet says first that the
lecturer sees every try; `anora course pack` makes a student's project from the course project (the sheet without the
answers, none of the lecturer's tests); Hand in builds the zip and verifies it first, refusing with the reason when it
does not verify (a tampered log line); the routes under /api/course for the student and the lecturer. On the sample
(anora.sample), built once."""
from __future__ import annotations

import json
import shutil
import tomllib
import zipfile

import pytest
from fastapi.testclient import TestClient

from anora import cli, sample
from anora import course as cs
from anora.analysis.log import read_log
from anora.api import Project
from anora.author import fixed
from anora.server.app import create_app

BASE = "http://127.0.0.1:8750"
W = {"X-Anora": "1"}
PROMPT = "Regress welfare on clinics per 10,000 people at the district level, robust errors; state the sign first."


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """The sample (the lecturer's course project) and a course folder with one task from sample-1."""
    base = tmp_path_factory.mktemp("course-rail")
    root = base / "sample"
    sample.build(root, say=lambda m: None)
    course = base / "course"
    cs.new(course, "Week 3")
    cs.task_from_test(course, root, "sample-1", PROMPT, points=2)
    return root, course


@pytest.fixture(scope="module")
def packed(built, tmp_path_factory):
    root, course = built
    out = tmp_path_factory.mktemp("pack") / "student"
    res = cs.pack(course, root, out)
    return out, res


def student_test(folder, who="st", wrong=False):
    """The task's test as a student runs it in their own project (wrong: with a control the task does not ask for)."""
    with fixed(who):
        return Project(folder).test("More clinics, higher welfare.", "welfare", "clinics_per_10k", "+",
                                    controls=[("population", "log1p")] if wrong else ())


def test_the_sheet_says_first_that_the_lecturer_sees_every_try(built):
    c = cs.load(built[1])
    text = cs.readme(c)
    assert cs.SEES in text and text.index(cs.SEES) < text.index("## Task t1")
    assert text.index(cs.SEES) < text.index("Each task is a conjecture")      # before anything else after the title
    assert "hidden" in cs.SEES and "every test" in cs.SEES
    s = cs.sheet(c)
    assert s["course"]["title"] == "Week 3" and s["course"]["sees"] == cs.SEES
    assert s["task"] == [{"id": "t1", "prompt": PROMPT, "points": 2}]        # no answer, tolerance or source test


def test_pack_makes_a_students_project(built, packed):
    root, course = built
    out, res = packed
    assert cs.student(root) is None
    s = cs.student(out)
    assert s is not None and s["task"][0]["prompt"] == PROMPT and "b" not in s["task"][0]
    assert "b =" not in (out / cs.SHEET).read_text(encoding="utf-8")
    assert not (out / "analyses" / "log.jsonl").exists() and not (out / "paper").exists()
    assert not (out / "package").exists() and not (out / cs.FOLDER).exists()
    assert (out / "README.md").read_text(encoding="utf-8") == cs.readme(cs.load(course))
    assert (out / "build" / "frame").is_dir()                     # the sample's boundaries may travel (CC0)
    assert (out / "made_up" / "README.md").is_file()               # what marks the sample's files as made up stays
    assert any(x["what"] == "analyses/" and "analysis log" in x["why"] for x in res["left_out"])
    assert read_log(out) == []
    with pytest.raises(cs.CourseError, match="not empty"):
        cs.pack(course, root, out)


def test_pack_leaves_out_the_lecturers_code_outputs(built, tmp_path):
    """With a code language set, code/conjectures/<test id> holds each of the lecturer's tests (statement, sign,
    specification), and build/code/runs and build/code/run the workbench's runs and their output: none of it reaches
    the students."""
    from anora.workbench import set_language
    root = tmp_path / "lecturer"
    shutil.copytree(built[0], root)
    set_language(root, "python")
    assert (root / "code" / "conjectures" / "sample-1.py").is_file()
    for rel in ("build/code/runs/r1.json", "build/code/run/main_district.py", "code/main_district.py"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("# the lecturer's\n", encoding="utf-8")
    out = tmp_path / "student"
    res = cs.pack(built[1], root, out)
    assert not (out / "code" / "conjectures").exists()
    assert not (out / "build" / "code" / "runs").exists() and not (out / "build" / "code" / "run").exists()
    assert (out / "code" / "main_district.py").is_file()           # the project's own code travels: a rebuild runs it
    what = {x["what"] for x in res["left_out"]}
    assert {"code/conjectures/", "build/code/runs/", "build/code/run/"} <= what


def test_pack_leaves_boundaries_that_may_not_travel(built, tmp_path, monkeypatch):
    root, course = built
    monkeypatch.setattr(cs, "_redistributable", lambda p: False)
    res = cs.pack(course, root, tmp_path / "gadm")
    assert not (tmp_path / "gadm" / "build").exists()
    assert any(x["what"].startswith("build/") and "anora rebuild" in x["why"] for x in res["left_out"])


def test_hand_in_verifies_first_and_refuses_a_tampered_log(built, packed, tmp_path):
    pytest.importorskip("statsmodels")
    folder = tmp_path / "student"
    shutil.copytree(packed[0], folder)
    e = student_test(folder)
    assert not e.get("error")
    res = cs.hand_in(folder)
    assert res["ok"] and {c["check"]: c["result"] for c in res["checks"]}["chain"] == "PASS"
    zp = res["zip"]
    assert zp.is_file() and f"{res['name']}/results/log.jsonl" in zipfile.ZipFile(zp).namelist()
    # graded: the zip the student handed in meets the task, fitted again on the course project
    g = cs.grade(built[1], zp, built[0])
    assert g["verified"] and g["points"] == 2, g
    # one edited number in the log: refused with the reason, and no zip is left to hand in
    log = folder / "analyses" / "log.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    i = next(k for k, x in enumerate(lines) if '"type":"test"' in x)
    obj = json.loads(lines[i])
    obj["terms"][1]["b"] = obj["terms"][1]["b"] * 1.5
    lines[i] = json.dumps(obj, separators=(",", ":"))
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    before = sorted((folder / "build" / "handin").glob("*.zip"))
    with pytest.raises(cs.CourseError, match="hash chain") as why:
        cs.hand_in(folder)
    assert "line" in str(why.value) and "not handed in" in str(why.value)
    # An installed Anora ships the manual, not docs/ (branch audit, firstrun 4): the refusal points there and at the CLI.
    assert "TROUBLESHOOTING" not in str(why.value) and "manual's Troubleshooting page" in str(why.value)
    assert "anora log verify" in str(why.value)
    assert sorted((folder / "build" / "handin").glob("*.zip")) == before
    with pytest.raises(cs.CourseError, match="not a student"):
        cs.hand_in(built[0])


def test_routes_for_the_student(packed, tmp_path):
    pytest.importorskip("statsmodels")
    folder = tmp_path / "student"
    shutil.copytree(packed[0], folder)
    with TestClient(create_app(folder, web_dist=tmp_path), base_url=BASE) as c:
        r = c.get("/api/course").json()
        assert r["role"] == "student" and r["sees"] == cs.SEES and r["tasks"][0]["prompt"] == PROMPT
        assert r["sheet"].index(cs.SEES) < r["sheet"].index("## Task")
        assert c.post("/api/course/handin").status_code == 403                    # the write guard
        assert c.post("/api/course/task", headers=W, json={"test": "x", "prompt": "y"}).status_code == 409
        student_test(folder)
        r = c.post("/api/course/handin", headers=W)
        assert r.status_code == 200, r.text
        body = r.json()
        z = c.get(body["download"])
        assert z.status_code == 200 and z.content[:2] == b"PK"
        assert c.get("/api/course/handin/..%2Fanora.toml.zip").status_code == 404
        log = folder / "analyses" / "log.jsonl"
        log.write_text(log.read_text(encoding="utf-8").replace('"by":"st"', '"by":"sx"', 1), encoding="utf-8")
        r = c.post("/api/course/handin", headers=W)
        assert r.status_code == 409 and "hash chain" in r.json()["detail"]


def test_routes_for_the_lecturer(built, packed, tmp_path):
    pytest.importorskip("statsmodels")
    root = tmp_path / "lecturer"
    shutil.copytree(built[0], root)
    subs = tmp_path / "subs"
    subs.mkdir()
    s1 = tmp_path / "s1"
    shutil.copytree(packed[0], s1)
    student_test(s1, "ann")
    shutil.copy(cs.hand_in(s1)["zip"], subs / "ann.zip")
    (subs / "junk.zip").write_text("not a zip", encoding="utf-8")
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        r = c.get("/api/course").json()
        assert r["role"] == "lecturer" and r["course"] is None and r["sees"] == cs.SEES
        assert c.post("/api/course/handin", headers=W).status_code == 409           # not a student's project
        assert c.post("/api/course", headers=W, json={"title": "Week 3"}).status_code == 200
        assert c.post("/api/course", headers=W, json={"title": "again"}).status_code == 409
        r = c.post("/api/course/task", headers=W, json={"test": "sample-1", "prompt": PROMPT, "points": 2})
        assert r.status_code == 200 and r.json()["task"]["from_test"] == "sample-1"
        assert c.post("/api/course/task", headers=W, json={"test": "sample-99", "prompt": "x"}).status_code == 400
        r = c.get("/api/course").json()
        assert r["course"]["title"] == "Week 3" and r["course"]["tasks"][0]["b"] is not None
        assert r["course"]["sheet"].index(cs.SEES) < r["course"]["sheet"].index("## Task")
        r = c.post("/api/course/grade", headers=W, json={"folder": str(subs)})
        assert r.status_code == 200, r.text
        g = r.json()
        rows = {x["submission"]: x for x in g["results"]}
        assert rows["ann.zip"]["verified"] and rows["ann.zip"]["tasks"][0]["result"] == "met"
        assert rows["ann.zip"]["authors"] == ["ann"]
        assert not rows["junk.zip"]["verified"] and rows["junk.zip"]["points"] == 0
        assert g["csv"].startswith("submission,authors,verified")
        assert c.post("/api/course/grade", headers=W, json={"folder": str(tmp_path / "none")}).status_code == 400
        out = tmp_path / "pack2"
        r = c.post("/api/course/pack", headers=W, json={"out": str(out)})
        assert r.status_code == 200 and (out / cs.SHEET).is_file()
        assert tomllib.loads((out / cs.SHEET).read_text(encoding="utf-8"))["task"][0]["id"] == "t1"


def test_cli_pack_and_handin(built, tmp_path, capsys):
    pytest.importorskip("statsmodels")
    root, course = built
    out = tmp_path / "cli-student"
    assert cli.main(["course", "pack", str(course), str(out), "--project", str(root)]) == 0
    assert "Written" in capsys.readouterr().out and cs.student(out) is not None
    student_test(out)
    assert cli.main(["course", "handin", "--project", str(out)]) == 0
    said = capsys.readouterr().out
    assert "PASS  chain" in said and ".zip" in said


def test_no_causal_words_in_the_course_files():
    """The owner's rule (test_conjecture_wording): the course's screens, routes and sheet word nothing causally."""
    from pathlib import Path

    from test_conjecture_wording import _hits
    root = Path(__file__).resolve().parents[2]
    files = ["src/anora/course.py", "src/anora/server/course_routes.py", "web/src/Course.tsx", "web/src/courseApi.ts",
             "docs/TEACHING.md"]
    found = {f: h for f in files if (h := _hits((root / f).read_text(encoding="utf-8")))}
    assert not found, found
