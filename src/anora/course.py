"""Teaching packs (docs/VISION.md, phase 15): a course folder of tasks, each a test the students run in their own
copy of the course project, graded from the replication packages they hand in.

    anora course new COURSE --title T              a course folder: course.toml and the students' README.md
    anora course task COURSE --from-test ID        a task from a test in the instructor's project log: its unit,
         --prompt TEXT [--points N] [--tol R]      outcome, the coefficient graded and its value
    anora course grade COURSE SUBMISSION ...       each submission a package (`anora export DIR --zip`), graded
         [--project DIR] [--out GRADES.csv]        against the course project DIR (default: the current folder)
    anora course pack COURSE OUT [--project DIR]   a student's project made from the course project: the sheet
                                                   (course_sheet.toml, README.md) without the answers, and none of
                                                   the lecturer's tests, plan, paper or package
    anora course handin [--project DIR]            in a student's project: the package and zip under build/handin/,
                                                   verified first (its own verify_package.py: the manifest, the chain,
                                                   the Python reruns); refused, with the reason, when it does not

A submission is graded only when its files match its MANIFEST.sha256 and its log's hash chain is intact. A task is
met by a visible test in its log at the task's unit, with its outcome (and transform), whose coefficient on the
task's term is within a relative `tol` of the instructor's value AND whose specification, fitted again by Anora on
the course project, gives that coefficient: a log's numbers are never taken on trust, and no code from the
submission is run. A task that names a sign needs the first test of that term (hidden ones included) to have
stated it. A hand-made log with a valid chain still has to name a specification that reproduces on the course
data. Nothing is uploaded; nothing is fetched.

In the app (anora.server.course_routes): the lecturer's course folder is the project's course/ (Paper, Course); a
student's project is one that holds course_sheet.toml (written by pack), and shows its tasks under Test and Hand in
under Paper. The sheet says first, before the tasks, that the lecturer sees every try (SEES), as the log view does
beside Hide.
"""
from __future__ import annotations

import csv
import io
import math
import shutil
import tomllib
from pathlib import Path

from anora import project as proj
from anora.analysis.log import parse_id, read_log, read_log_file
from anora.export import verify as vf

COURSE = "course.toml"
TOL = 1e-6
SHEET = "course_sheet.toml"      # in a student's project (pack): the course's title and tasks, no answer
FOLDER = "course"                # in the lecturer's project: the course folder the app makes and reads
HANDIN = Path("build") / "handin"
SEES = ("Your lecturer sees every test you run, hidden tests included: the package you hand in carries the whole "
        "analysis log.")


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
    L = [f"# {title}", "", SEES, "",
         ("Each task is a conjecture to test in Anora, in your own copy of the course project. Write the statement "
          "and the sign you expect before you run it: a task that names a sign is met only if the first test you "
          "ran of that variable stated it."), "",
         ("To hand in: Hand in, under Paper in the app (or `anora course handin`), builds the zip and checks it first; "
          "hand in that zip. It is graded by `anora course grade`: "
          "every file must match the package's manifest and the analysis log's hash chain must be intact, and each "
          "test that answers a task is fitted again on the course data; a package that fails those checks is not "
          "graded. Every test you run stays in the log, hidden ones included; that is not penalised."), ""]
    for t in c["task"]:
        pts = t.get("points", 1)
        L += [f"## Task {t['id']} ({pts:g} point{'s' if pts != 1 else ''})", "", t["prompt"], ""]
    if not c["task"]:
        L += ["No task yet (`anora course task`).", ""]
    return "\n".join(L)


# ---- the course in the app: the students' sheet, a student's project, Hand in, a folder graded -------------------

def sheet(c: dict) -> dict:
    """The students' copy of a course: its title, SEES and each task's id, prompt and points; never the answer, its
    tolerance or the test it was made from."""
    return {"course": {"title": c["course"]["title"], "sees": SEES},
            "task": [{"id": t["id"], "prompt": t["prompt"], "points": t.get("points", 1)} for t in c["task"]]}


def student(project_dir) -> dict | None:
    """The sheet of a student's project (its course_sheet.toml), or None for any other project."""
    path = Path(project_dir) / SHEET
    if not path.is_file():
        return None
    try:
        s = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise CourseError(f"{path}: {e}") from None
    s.setdefault("task", [])
    s.setdefault("course", {}).setdefault("title", "")
    return s


def _redistributable(p) -> bool:
    """Whether the project's boundary files may be passed on (anora.toml's [boundaries], from the source's licence)."""
    return bool(p.redistributable)


# What a pack leaves out of the course project, by path, and why (the students start with a log of their own).
_LEFT_OUT = {
    ".git": "the course project's git history",
    "analyses": "the analysis log, its tests, plan and runs: the answers come from them",
    "paper": "the paper written from the lecturer's tests",
    "package": "a replication package of the lecturer's tests",
    "README.md": "the project's README (the pack's README.md is the students' sheet)",
    FOLDER: "the course folder, which holds the answers",
    SHEET: "a students' sheet of an earlier pack",
    "build/exports": "replication packages of the lecturer's tests",
    "build/handin": "zips handed in",
    "build/discarded": "discarded imports",
    "build/log.lock": "a lock file",
}


def pack(course_dir, project_dir, out) -> dict:
    """A student's project at out (a new or empty folder) made from the course project: every file but those in
    _LEFT_OUT, then course_sheet.toml (sheet(c)) and README.md (the students' sheet). Where the boundary files may
    not be passed on (GADM), build/ is left out too, frame and datasets with it: the students copy the datasets in
    and run `anora rebuild`, which fetches the boundaries again. Returns {out, left_out: [{what, why}]}."""
    c = load(course_dir)
    p = proj.load(Path(project_dir))
    dest = Path(out)
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise CourseError(f"{dest} is not empty; a pack is written into a new or empty folder")
    skip = dict(_LEFT_OUT)
    if not _redistributable(p):
        skip["build"] = ("the frame, its boundary files and the datasets: the boundaries' licence does not allow "
                         "passing them on, so each student copies the datasets in and runs `anora rebuild`")
    root, left = p.folder, []
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root).as_posix()
        hit = next((k for k in skip if rel == k or rel.startswith(k + "/")), None)
        if hit is not None:
            if rel == hit and f.exists():
                left.append({"what": hit + ("/" if f.is_dir() else ""), "why": skip[hit]})
            continue
        if f.is_file() and not f.is_symlink():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dest / rel)
    dest.mkdir(parents=True, exist_ok=True)
    proj.write_text(dest / SHEET, proj.toml_dumps(sheet(c)))
    proj.write_text(dest / "README.md", readme(c))
    return {"out": dest, "left_out": left}


def _stamp() -> str:
    from datetime import UTC, datetime
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def hand_in(project_dir, name: str | None = None) -> dict:
    """Hand in, in a student's project: the log's chain checked (anora.analysis.verify_log), the package and its zip
    written under build/handin/<name>/ as `anora export` writes them, and the zip's own verify_package.py run in a
    clean folder (anora.export.submit: the manifest, the chain, the Python scripts against the log). Any check that
    fails refuses the hand-in with the reason (CourseError) and leaves no zip. Returns {ok, name, zip, checks}."""
    from anora.analysis import verify_log
    from anora.analysis.log import LOG
    from anora.export import build_package
    from anora.export import submit as sb
    root = Path(project_dir)
    if student(root) is None:
        raise CourseError(f"{root} is not a student's project (no {SHEET}; `anora course pack` makes one), so there "
                          "is nothing to hand in")
    log = root / LOG
    if not log.is_file():
        raise CourseError("the analysis log holds no test yet: run the tasks first; nothing was handed in")
    ok, said = verify_log.verify(log)
    if not ok:
        raise CourseError(f"the analysis log's hash chain does not verify ({said[0]}), so the zip was not handed in. "
                          "A line was changed after Anora wrote it: restore analyses/log.jsonl from your last copy "
                          "(docs/TROUBLESHOOTING.md)")
    base = root / HANDIN
    name = name or _stamp()
    k = 1
    while (base / name).exists() or (base / f"{name}.zip").exists():
        k += 1
        name = f"{_stamp()}-{k}"
    out = base / name
    try:
        build_package(root, out, make_zip=True)
    except BaseException:
        shutil.rmtree(out, ignore_errors=True)
        out.with_name(name + ".zip").unlink(missing_ok=True)
        raise
    zp = out.with_name(name + ".zip")
    shutil.rmtree(out, ignore_errors=True)               # the zip is what is handed in
    rows = sb.run_verify_package(zp)["rows"]
    failed = [r for r in rows if r["result"] == "FAIL"]
    if failed:
        zp.unlink(missing_ok=True)
        raise CourseError("the package does not verify, so it was not handed in: "
                          + "; ".join(f"{r['check']}: {r['detail']}" for r in failed))
    return {"ok": True, "name": name, "zip": zp, "checks": rows}


# Why a package is not graded, by the check that failed, in the table's words.
_WHY = {"files": "a file differs from its manifest: ", "chain": "the log's hash chain does not verify: ",
        "open": "it could not be opened: "}


def table(c: dict, results: list[dict]) -> dict:
    """The gradebook as the app shows it: {columns, rows}, one row a submission: student (the file's name), verified
    (yes or no), why not (each failed check), points, then each task's refit result against the answer."""
    cols = ["student", "verified", "why not", "points", *[t["id"] for t in c["task"]]]
    rows = []
    for r in results:
        name = r["submission"]
        stem = name[:-4] if name.lower().endswith(".zip") else name
        rows.append({"student": stem, "verified": "yes" if r["verified"] else "no",
                     "why not": "; ".join(_WHY.get(f["check"], f"{f['check']}: ") + f["detail"] for f in r["failed"]),
                     "points": f"{r['points']:g} of {r['max']:g}",
                     **{t["task"]: f"{t['result']}: {t['detail']}" for t in r["tasks"]}})
    return {"columns": cols, "rows": rows}


def grade_folder(course_dir, folder, project_dir=None, ctx=None) -> dict:
    """Every .zip (and package folder) in folder graded as `anora course grade` grades them, in name order, against
    the course project: {results, shared, table, csv}. No submitted code is run."""
    c = load(course_dir)
    d = Path(folder)
    if not d.is_dir():
        raise CourseError(f"{d} is not a folder of submissions")
    if ctx is None and project_dir is not None:
        from anora.analysis.context import project_context_for
        ctx = project_context_for(project_dir)
    subs = sorted((x for x in d.iterdir() if x.suffix.lower() == ".zip" or (x.is_dir() and not x.name.startswith("."))),
                  key=lambda x: x.name)
    if not subs:
        raise CourseError(f"{d} holds no .zip to grade")
    results = []
    for s in subs:
        try:
            results.append(grade(course_dir, s, ctx=ctx))
        except proj.ProjectError as e:                   # one unreadable submission does not stop the rest
            results.append(not_graded(c, s, str(e)))
    return {"results": results, "shared": shared(results), "table": table(c, results), "csv": gradebook(c, results)}
