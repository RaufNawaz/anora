"""Teaching packs (docs/VISION.md, phase 15): a course folder of tasks, each a test the students run in their own
copy of the course project, graded from the replication packages they hand in, by referee mode.

    anora course new COURSE --title T              a course folder: course.toml and the students' README.md
    anora course task COURSE --from-test ID        a task from a test in the instructor's project log: its unit,
         --prompt TEXT [--points N] [--tol R]      outcome, the coefficient graded and its value
    anora course grade COURSE SUBMISSION ...       each submission a package (`anora export DIR --zip`): verified
         [--lang L ...] [--out GRADES.csv]         (anora.export.verify), then each task looked for in its log

A task is met by the latest visible test in the submission's log at the task's unit, with its outcome (and its
transform), whose coefficient on the task's term is within a relative `tol` of the instructor's value; if the task
names a sign, the test must have stated that sign before it ran. A submission that fails verification (a changed
file, a broken hash chain, a script that does not reproduce its logged estimate) is not graded: 0 points, and the
gradebook says which check failed. Nothing is uploaded; nothing is fetched.
"""
from __future__ import annotations

import csv
import io
import math
import tomllib
from pathlib import Path

from anora import project as proj
from anora.analysis.log import parse_id, read_log, read_log_file
from anora.export import verify as vf

COURSE = "course.toml"
TOL = 1e-6


class CourseError(proj.ProjectError):
    """The course folder, a task or a submission cannot be read (the message says why)."""


def load(course_dir) -> dict:
    path = Path(course_dir) / COURSE
    if not path.is_file():
        raise CourseError(f"{course_dir} is not a course folder: no {COURSE} (make one with `anora course new`)")
    try:
        c = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise CourseError(f"{path}: {e}") from None
    c.setdefault("task", [])
    return c


def save(course_dir, c: dict) -> Path:
    root = Path(course_dir)
    proj.write_text(root / "README.md", readme(c))
    return proj.write_text(root / COURSE, proj.toml_dumps(c))


def new(course_dir, title: str) -> Path:
    if (Path(course_dir) / COURSE).exists():
        raise CourseError(f"{Path(course_dir) / COURSE} already exists")
    return save(course_dir, {"course": {"title": title}, "task": []})


def task_from_test(course_dir, project_dir, test_id, prompt: str, points: float = 1, tol: float = TOL) -> dict:
    """Add a task made from a visible test of the instructor's log; its graded term is the test's first x."""
    c = load(course_dir)
    tid = parse_id(test_id)
    e = next((x for x in read_log(project_dir) if x.get("id") == tid), None)
    if e is None:
        raise CourseError(f"no test #{test_id} in {project_dir}'s analysis log")
    if e.get("error"):
        raise CourseError(f"test #{test_id} did not run: {e['error']}")
    term = next((t for t in e.get("terms", []) if t.get("role") == "x"), None)
    if term is None or not isinstance(term.get("b"), (int, float)) or not math.isfinite(term["b"]):
        raise CourseError(f"test #{test_id} has no finite coefficient to grade")
    y = (e.get("spec") or {}).get("y") or {}
    t = {"id": f"t{len(c['task']) + 1}", "prompt": prompt, "points": points, "unit": e["spec"]["unit"],
         "y": y.get("key"), "tf_y": y.get("tf", "none"), "term": term["key"], "tf_term": term.get("tf", "none"),
         "sign": term.get("sign") or None, "b": term["b"], "tol": tol, "from_test": str(tid)}
    c["task"].append(t)
    save(course_dir, c)
    return t


def _candidates(log: list[dict], t: dict) -> list[tuple[dict, dict]]:
    """(test, its term) for every visible test that ran at the task's unit, outcome and term, latest first."""
    out = []
    for e in log:
        s = e.get("spec") or {}
        y = s.get("y") or {}
        if e.get("error") or e.get("cleared") or s.get("unit") != t["unit"]:
            continue
        if y.get("key") != t["y"] or y.get("tf", "none") != t.get("tf_y", "none"):
            continue
        term = next((x for x in e.get("terms", []) if x.get("role") == "x" and x.get("key") == t["term"]
                     and x.get("tf", "none") == t.get("tf_term", "none")), None)
        if term is not None:
            out.append((e, term))
    return out[::-1]


def grade_log(c: dict, log: list[dict]) -> list[dict]:
    """Each task: {task, points, got, test, result: met / wrong / missing, detail}."""
    rows = []
    for t in c["task"]:
        cands = _candidates(log, t)
        row = {"task": t["id"], "max": t.get("points", 1), "got": 0, "test": None}
        if not cands:
            rows.append(row | {"result": "missing", "detail": "no test at this unit with this outcome and term"})
            continue
        tol = t.get("tol", TOL)

        def close(b, want=t["b"], tol=tol):
            return isinstance(b, (int, float)) and math.isfinite(b) and abs(b - want) <= tol * max(1.0, abs(want))
        hit = next(((e, x) for e, x in cands if close(x.get("b"))), None)
        if hit is None:
            e, x = cands[0]
            rows.append(row | {"result": "wrong", "test": e["id"],
                               "detail": f"#{e['id']}: b = {x.get('b'):.6g}, not within {tol:g} of the answer"})
            continue
        e, x = hit
        if t.get("sign") and x.get("sign") != t["sign"]:
            rows.append(row | {"result": "wrong", "test": e["id"],
                               "detail": f"#{e['id']}: the estimate is right, but the sign {t['sign']} was not stated"
                                         " before the test ran"})
            continue
        rows.append(row | {"result": "met", "got": row["max"], "test": e["id"], "detail": f"#{e['id']}: b = {x['b']:.6g}"})
    return rows


def grade(course_dir, submission, langs=("python",), timeout: float = 300.0) -> dict:
    """{submission, authors, verified, failed: [check rows], tasks: grade_log rows, points, max}."""
    c = load(course_dir)
    try:
        with vf.opened(submission) as root:
            rows = vf.checks(root, langs, None, timeout)
            path = root / "results" / "log.jsonl"
            log = read_log_file(path) if path.is_file() else []
    except vf.VerifyError as e:
        raise CourseError(str(e)) from None
    failed = [r for r in rows if r["result"] == "FAIL"]
    tasks = grade_log(c, log)
    if failed:
        tasks = [t | {"got": 0} for t in tasks]
    return {"submission": Path(submission).name, "authors": sorted({str(e.get("by")) for e in log if e.get("by")}),
            "verified": not failed, "failed": failed, "tasks": tasks,
            "points": sum(t["got"] for t in tasks), "max": sum(t["max"] for t in tasks)}


def gradebook(c: dict, results: list[dict]) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["submission", "authors", "verified", "points", "max", *[t["id"] for t in c["task"]], "failed checks"])
    for r in results:
        w.writerow([r["submission"], " ".join(r["authors"]), "yes" if r["verified"] else "no", f"{r['points']:g}", f"{r['max']:g}",
                    *[f"{t['result']}: {t['detail']}" for t in r["tasks"]],
                    "; ".join(f"{f['check']}: {f['detail']}" for f in r["failed"])])
    return out.getvalue()


def readme(c: dict) -> str:
    title = c["course"]["title"]
    L = [f"# {title}", "",
         ("Each task is a conjecture to test in Anora, in your own copy of the course project. Write the statement and "
         "the sign you expect before you run it: a task that names a sign is met only by a test that stated it."), "",
         ("To hand in: `anora export SUBMISSION --zip`, and hand in the zip. It is graded by `anora course grade`, "
         "which first checks the package as a referee would (`anora verify`): every file against its manifest, the "
         "analysis log's hash chain, and each test's script re-run against its logged estimate. A package that fails "
         "those checks is not graded. Every test you run stays in the log, hidden ones included; that is not "
         "penalised."), ""]
    for t in c["task"]:
        pts = t.get("points", 1)
        L += [f"## Task {t['id']} ({pts:g} point{'s' if pts != 1 else ''})", "", t["prompt"], ""]
    if not c["task"]:
        L += ["No task yet (`anora course task`).", ""]
    return "\n".join(L)
