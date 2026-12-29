"""A class of 30 graded by refitting (PLAN_1_0 0.4 COURSE's check: "30 zips graded by refitting").

The script below makes 30 hand-in zips from the sample, as 30 students would: a student's project packed from the
course project (`anora course pack`), the task's test run in it and handed in (`course.hand_in`, which verifies
first), once with the right specification and once with a control the task does not ask for. Each student's zip is
one of those two, its log re-chained under the student's own name (every line's `by`, so no two logs share a line).
Twenty-four answer right; three run the wrong specification; one writes the answer's coefficient over the wrong
specification and re-chains the log so it verifies (only refitting catches it); one edits a number in a log line after
it was chained; one hands in a zip with a file missing. `course.grade_folder` grades the folder of zips against the
course project, running no student code, and the table is asserted row by row."""
from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

import pytest

from anora import course as cs
from anora import sample
from anora.analysis.verify_log import ZERO, seal
from anora.api import Project
from anora.author import fixed
from anora.export import verify as vf

PROMPT = "Regress welfare on clinics per 10,000 people at the district level, robust errors; state the sign first."
RIGHT, WRONG, FORGED, EDITED, MISSING = "right", "wrong", "forged", "edited", "missing"
CLASS = [RIGHT] * 24 + [WRONG] * 3 + [FORGED, EDITED, MISSING]


def handed_in(packed: Path, base: Path, wrong: bool) -> Path:
    """The folder of a zip a student handed in from a copy of the pack: the task's test, right or wrong."""
    folder = base / ("wrong" if wrong else "right")
    shutil.copytree(packed, folder)
    with fixed("st"):
        e = Project(folder).test("More clinics, higher welfare.", "welfare", "clinics_per_10k", "+",
                                 controls=[("population", "log1p")] if wrong else ())
    assert not e.get("error"), e
    out = base / f"{folder.name}-pkg"
    with zipfile.ZipFile(cs.hand_in(folder)["zip"]) as z:
        z.extractall(out)
    return vf._root(out)


def rechain(objs: list[dict]) -> list[str]:
    """The lines sealed again in order, each `prev` the hash before it (a chain that verifies)."""
    prev, out = ZERO, []
    for o in objs:
        line = seal({k: v for k, v in o.items() if k != "hash"} | {"prev": prev})
        prev = json.loads(line)["hash"]
        out.append(line)
    return out


def student_zip(template: Path, dest: Path, who: str, kind: str, key_b: float) -> Path:
    """One student's zip from a template package: its log re-chained under `who`, then changed as `kind` says."""
    pkg = dest / who
    shutil.copytree(template, pkg)
    log = pkg / "results" / "log.jsonl"
    objs = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()]
    for o in objs:
        if "by" in o:
            o["by"] = who
    test = next(o for o in objs if o.get("type") == "test")
    x = next(t for t in test["terms"] if t["role"] == "x")
    if kind == FORGED:                                   # the answer's number over a specification that does not give it
        x["b"] = key_b
    lines = rechain(objs)
    if kind == EDITED:                                   # a number changed after it was chained
        i = next(k for k, o in enumerate(objs) if o.get("type") == "test")
        o = json.loads(lines[i])
        next(t for t in o["terms"] if t["role"] == "x")["b"] *= 1.01
        lines[i] = json.dumps(o, separators=(",", ":"), ensure_ascii=False)
    log.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    vf.write_manifest(pkg)                               # the student rewrote the manifest to match
    if kind == MISSING:
        next(p for p in sorted((pkg / "code").rglob("*")) if p.is_file()).unlink()
    zp = dest / f"{who}.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(pkg.rglob("*")):
            if p.is_file():
                z.write(p, f"{who}/{p.relative_to(pkg).as_posix()}")
    shutil.rmtree(pkg)
    return zp


@pytest.fixture(scope="module")
def graded(tmp_path_factory):
    pytest.importorskip("statsmodels")
    base = tmp_path_factory.mktemp("class30")
    root = base / "sample"
    sample.build(root, say=lambda m: None)
    course = base / "course"
    cs.new(course, "Week 3")
    key = cs.task_from_test(course, root, "sample-1", PROMPT, points=2)
    cs.pack(course, root, base / "pack")
    right = handed_in(base / "pack", base, wrong=False)
    wrong = handed_in(base / "pack", base, wrong=True)
    subs = base / "submissions"
    subs.mkdir()
    for k, kind in enumerate(CLASS, 1):
        student_zip(wrong if kind in (WRONG, FORGED) else right, subs, f"s{k:02d}", kind, key["b"])
    return cs.grade_folder(course, subs, root), key


def test_thirty_zips_graded_by_refitting(graded):
    g, _ = graded
    rows = g["results"]
    assert [r["submission"] for r in rows] == [f"s{k:02d}.zip" for k in range(1, 31)]
    for r, kind in zip(rows, CLASS, strict=True):
        who = r["submission"][:-4]
        t = r["tasks"][0]
        if kind in (EDITED, MISSING):
            assert not r["verified"] and r["points"] == 0, r
            assert [f["check"] for f in r["failed"]] == ["chain" if kind == EDITED else "files"]
            continue
        assert r["verified"] and r["authors"] == [who], r
        if kind == RIGHT:
            assert (t["result"], r["points"]) == ("met", 2), r
            assert "reproduced on the course data" in t["detail"]
        elif kind == WRONG:
            assert (t["result"], r["points"]) == ("wrong", 0), r
            assert "not within a relative 1e-06 of the answer" in t["detail"]
        else:                                            # FORGED: the number is the answer's, its fit is not
            assert (t["result"], r["points"]) == ("wrong", 0), r
            assert "its specification gives" in t["detail"] and "on the course data" in t["detail"]
    assert sum(r["points"] for r in rows) == 24 * 2
    assert g["shared"] == {}                             # no two students' logs share a line
    assert g["csv"].count("\n") == 31


def test_the_table_names_why(graded):
    g, _ = graded
    table = g["table"]
    assert table["columns"] == ["student", "verified", "why not", "points", "t1"]
    by = {r["student"]: r for r in table["rows"]}
    assert by["s01"]["verified"] == "yes" and by["s01"]["t1"].startswith("met")
    assert by["s29"]["verified"] == "no" and "hash chain" in by["s29"]["why not"]
    assert by["s30"]["verified"] == "no" and "missing" in by["s30"]["why not"]
    words = json.dumps(table).lower()
    assert not any(w in words for w in ("cause", "effect of", "leads to", "impact"))     # never causal wording
