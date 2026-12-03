"""Teaching packs (docs/VISION.md, phase 15): a course folder of tasks, each a test the students run in their own
copy of the course project, graded from the replication packages they hand in.

    anora course new COURSE --title T              a course folder: course.toml and the students' README.md
    anora course task COURSE --from-test ID        a task from a test in the instructor's project log: its unit,
         --prompt TEXT [--points N] [--tol R]      outcome, the coefficient graded and its value
    anora course grade COURSE SUBMISSION ...       each submission a package (`anora export DIR --zip`), graded
         [--project DIR] [--out GRADES.csv]        against the course project DIR (default: the current folder)

A submission is graded only when its files match its MANIFEST.sha256 and its log's hash chain is intact. A task is
met by a visible test in its log at the task's unit, with its outcome (and transform), whose coefficient on the
task's term is within a relative `tol` of the instructor's value AND whose specification, fitted again by Anora on
the course project, gives that coefficient: a log's numbers are never taken on trust, and no code from the
submission is run. A task that names a sign needs the first test of that term (hidden ones included) to have
stated it. A hand-made log with a valid chain still has to name a specification that reproduces on the course
data. Nothing is uploaded; nothing is fetched.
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
    """The course folder's course.toml as a dict, its task list empty when it has none; CourseError when the
    file is missing or not valid TOML."""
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
    """Write course.toml and the README.md made from it; returns course.toml's path."""
    root = Path(course_dir)
    proj.write_text(root / "README.md", readme(c))
    return proj.write_text(root / COURSE, proj.toml_dumps(c))


def new(course_dir, title: str) -> Path:
    """Start a course with this title and no task; CourseError when the folder already has a course.toml."""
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


def _term(e: dict, t: dict) -> dict | None:
    """The x term of logged test e that task t grades (the same variable and transform), or None."""
    return next((x for x in e.get("terms", []) if x.get("role") == "x" and x.get("key") == t["term"]
                 and x.get("tf", "none") == t.get("tf_term", "none")), None)


def _candidates(log: list[dict], t: dict, hidden: bool = False) -> list[tuple[dict, dict]]:
    """(test, its term) for every test that ran at the task's unit, outcome and term, oldest first; hidden ones
    only when asked."""
    out = []
    for e in log:
        s = e.get("spec") or {}
        y = s.get("y") or {}
        if e.get("error") or (e.get("cleared") and not hidden) or s.get("unit") != t["unit"]:
            continue
        if y.get("key") != t["y"] or y.get("tf", "none") != t.get("tf_y", "none"):
            continue
        term = _term(e, t)
        if term is not None:
            out.append((e, term))
    return out


def _close(b, want: float, tol: float) -> bool:
    """Within a relative tol of want (a 1e-12 absolute floor, for an answer of exactly 0)."""
    return (isinstance(b, (int, float)) and not isinstance(b, bool) and math.isfinite(b)
            and abs(b - want) <= tol * abs(want) + 1e-12)


def _g(b) -> str:
    """A number to 6 significant digits, anything else as str."""
    return f"{b:.6g}" if isinstance(b, (int, float)) else str(b)


def grade_log(c: dict, log: list[dict], rerun=None) -> list[dict]:
    """Each task: {task, max, got, test, result: met / wrong / missing, detail}. rerun(spec) is the course
    project's own fit of a specification (anora.stats.run.run_spec); with it a test counts only when that fit
    gives the answer and the logged estimate agrees with it, so a log's numbers are never taken on trust."""
    rows = []
    for t in c["task"]:
        row = {"task": t["id"], "max": t.get("points", 1), "got": 0, "test": None}
        cands = _candidates(log, t)
        if not cands:
            rows.append(row | {"result": "missing", "detail": "no test at this unit with this outcome and term"})
            continue
        tol, want, why = t.get("tol", TOL), t["b"], None
        first = _candidates(log, t, hidden=True)[0]
        if t.get("sign") and first[1].get("sign") != t["sign"]:
            rows.append(row | {"result": "wrong", "test": first[0]["id"],
                               "detail": f"#{first[0]['id']}, the first test of this term, did not state the sign "
                                         f"{t['sign']} before it ran"})
            continue
        hit = None
        for e, x in reversed(cands):                       # the latest first
            if t.get("sign") and x.get("sign") != t["sign"]:
                why = why or f"#{e['id']}: the sign {t['sign']} is not stated"
                continue
            if not _close(x.get("b"), want, tol):
                why = why or f"#{e['id']}: b = {_g(x.get('b'))}, not within a relative {tol:g} of the answer"
                continue
            if rerun is not None:
                try:
                    res = rerun(e["spec"])
                except Exception as err:  # noqa: BLE001 - a submitted specification the course project cannot fit
                    res = {"error": str(err)}
                rb = None if res.get("error") else (_term(res, t) or {}).get("b")
                if not _close(rb, x["b"], tol):
                    got = _g(rb) if rb is not None else f"no estimate ({res.get('error') or 'no such term'})"
                    why = why or f"#{e['id']}: the log says b = {_g(x['b'])}, but its specification gives {got} on " \
                                 "the course data"
                    continue
            hit = (e, x)
            break
        if hit is None:
            rows.append(row | {"result": "wrong", "test": cands[-1][0]["id"], "detail": why or "no test qualifies"})
        else:
            rows.append(row | {"result": "met", "got": row["max"], "test": hit[0]["id"],
                               "detail": f"#{hit[0]['id']}: b = {_g(hit[1]['b'])}"
                                         + (", reproduced on the course data" if rerun is not None else "")})
    return rows


def grade(course_dir, submission, project_dir=None, ctx=None) -> dict:
    """{submission, authors, verified, failed: [check rows], tasks, points, max}. The package's files must match
    its MANIFEST.sha256 and its log's hash chain must be intact; each candidate test's specification is then fitted
    again on the course project (project_dir, or a Context already made from it). No code from the submission is
    run."""
    c = load(course_dir)
    if ctx is None and project_dir is not None:
        from anora.analysis.context import project_context_for
        ctx = project_context_for(project_dir)
    rerun = None
    if ctx is not None:
        from anora.stats.run import run_spec

        def rerun(spec):
            """Fit the specification again on the course project's Context."""
            return run_spec(ctx, spec, spec["unit"], False)
    try:
        with vf.opened(submission) as root:
            rows = [vf.check_files(root), vf.check_chain(root, None)]
            path = root / "results" / "log.jsonl"
            log = read_log_file(path) if path.is_file() else []
            hashes = _line_hashes(path)
    except vf.VerifyError as e:
        raise CourseError(str(e)) from None
    except (OSError, ValueError) as e:
        raise CourseError(f"{Path(submission).name}: its log cannot be read: {e}") from None
    failed = [r for r in rows if r["result"] != "PASS"]     # no manifest (a WARN) fails here: grading needs one
    tasks = grade_log(c, log, rerun)
    if failed:
        tasks = [t | {"got": 0} for t in tasks]
    return {"submission": Path(submission).name, "authors": sorted({str(e.get("by")) for e in log if e.get("by")}),
            "hashes": hashes, "verified": not failed, "failed": failed, "tasks": tasks,
            "points": sum(t["got"] for t in tasks), "max": sum(t["max"] for t in tasks)}


def _line_hashes(path: Path) -> list[str]:
    """Each test line's hash (the header left out: every log's header differs only by its author and time)."""
    if not path.is_file():
        return []
    out = []
    for x in path.read_text(encoding="utf-8").splitlines():
        if '"type":"test"' in x and x.rstrip().endswith('"}') and '"hash":"' in x:
            out.append(x.rstrip()[-66:-2])
    return out


def shared(results: list[dict]) -> dict[str, list[str]]:
    """{submission: the other submissions holding one of its logged tests, line for line}. Two students' logs are
    chained from different headers, so a shared test line means one log was copied from the other."""
    seen: dict[str, set[str]] = {}
    for r in results:
        for h in r.get("hashes", []):
            seen.setdefault(h, set()).add(r["submission"])
    out: dict[str, set[str]] = {}
    for subs in seen.values():
        for s in subs:
            out.setdefault(s, set()).update(subs - {s})
    return {k: sorted(v) for k, v in out.items() if v}


def not_graded(c: dict, submission, why: str) -> dict:
    """The gradebook row of a submission that could not be opened or read."""
    tasks = [{"task": t["id"], "max": t.get("points", 1), "got": 0, "test": None, "result": "missing",
              "detail": "not graded"} for t in c["task"]]
    return {"submission": Path(submission).name, "authors": [], "hashes": [], "verified": False,
            "failed": [{"check": "open", "result": "FAIL", "detail": why}], "tasks": tasks, "points": 0,
            "max": sum(t["max"] for t in tasks)}


def _cell(v) -> str:
    """A CSV cell a spreadsheet will not read as a formula (a student's name or a check's text may start with =)."""
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def gradebook(c: dict, results: list[dict]) -> str:
    """The graded submissions as CSV text, one row each: verified or not, points, each task's result, the
    failed checks and the submissions that share logged tests with it."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    same = shared(results)
    w.writerow(["submission", "authors", "verified", "points", "max", *[t["id"] for t in c["task"]], "failed checks",
                "shares logged tests with"])
    for r in results:
        w.writerow([_cell(x) for x in (r["submission"], " ".join(r["authors"]), "yes" if r["verified"] else "no",
                                       f"{r['points']:g}", f"{r['max']:g}",
                                       *[f"{t['result']}: {t['detail']}" for t in r["tasks"]],
                                       "; ".join(f"{f['check']}: {f['detail']}" for f in r["failed"]),
                                       " ".join(same.get(r["submission"], [])))])
    return out.getvalue()


def readme(c: dict) -> str:
    """The course README in Markdown: how to hand in and how grading works, then each task with its points."""
    title = c["course"]["title"]
    L = [f"# {title}", "",
         ("Each task is a conjecture to test in Anora, in your own copy of the course project. Write the statement "
          "and the sign you expect before you run it: a task that names a sign is met only if the first test you "
          "ran of that variable stated it."), "",
         ("To hand in: `anora export SUBMISSION --zip`, and hand in the zip. It is graded by `anora course grade`: "
          "every file must match the package's manifest and the analysis log's hash chain must be intact, and each "
          "test that answers a task is fitted again on the course data; a package that fails those checks is not "
          "graded. Every test you run stays in the log, hidden ones included; that is not penalised."), ""]
    for t in c["task"]:
        pts = t.get("points", 1)
        L += [f"## Task {t['id']} ({pts:g} point{'s' if pts != 1 else ''})", "", t["prompt"], ""]
    if not c["task"]:
        L += ["No task yet (`anora course task`).", ""]
    return "\n".join(L)
