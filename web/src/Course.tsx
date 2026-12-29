// The course in the rail (PLAN_1_0 0.4 COURSE; docs/VISION_1_0.md Move 7; anora.course, /api/course). The rail keeps
// its sections (docs/SPEC_NAVIGATION.md): a student's project (made by `anora course pack`) shows its tasks under Test
// (Tasks) and Hand in under Paper; any other project shows the lecturer's Course under Paper: tasks from logged tests,
// the students' sheet, the students' project, and Grade, which refits each zip's answers on this project's data and runs
// no student code. The sheet says first that the lecturer sees every try, hidden tests included; Log says it beside Hide.
import { useEffect, useState } from "react";
import { ClipboardCheck, Download, FolderOutput, PackageCheck, Plus } from "lucide-react";
import { apiUrl, type Analyses, type Variables } from "./api";
import { courseApi, type CourseFolder, type CourseState, type Debrief, type Graded, type HandedIn } from "./courseApi";
import { CurveResult } from "./Curve";
import { count } from "./format";
import { Failure, Skeleton } from "./Panels";
import { Markdown } from "./Paper";
import { fn, fp } from "./ResultCard";
import { Lead } from "./Why";
import "./course.css";

/** GET /api/course, asked once per page (a pack or a new course changes it: refreshed by the view that made it). */
let asked: Promise<CourseState | null> | null = null;
const listeners = new Set<(s: CourseState | null) => void>();
function ask(): Promise<CourseState | null> {
  asked ??= courseApi.state().catch(() => null);
  return asked;
}
function publish(s: CourseState) {
  asked = Promise.resolve(s);
  listeners.forEach((f) => f(s));
}

/** The project's course state (null while it is read, or when it cannot be). */
export function useCourse(): CourseState | null {
  const [s, setS] = useState<CourseState | null>(null);
  useEffect(() => {
    let live = true;
    void ask().then((v) => { if (live) setS(v); });
    const on = (v: CourseState | null) => setS(v);
    listeners.add(on);
    return () => { live = false; listeners.delete(on); };
  }, []);
  return s;
}

/** Which role sees each course tab: the student's Tasks and Hand in, the lecturer's Course. */
const ONLY: Record<string, CourseState["role"]> = { tasks: "student", handin: "student", course: "lecturer" };

/** A section's tabs without the course tabs that are not this project's (all of them until the role is read). */
export function courseTabs<T extends { id: string }>(tabs: T[] | undefined, s: CourseState | null): T[] | undefined {
  return tabs?.filter((t) => !(t.id in ONLY) || ONLY[t.id] === s?.role);
}

/** The sentence beside Hide in a student's log (nothing in any other project). */
export function CourseSees() {
  const s = useCourse();
  return s?.role === "student" ? <p className="note course-sees">{s.sees}</p> : null;
}

/** Hide's title in a student's log: the same sentence. */
export function useSeesTitle(): string | undefined {
  const s = useCourse();
  return s?.role === "student" ? s.sees : undefined;
}

const pts = (n: number) => `${count(n)} point${n === 1 ? "" : "s"}`;

/** Test, Tasks (a student's project): the sentence first, then each task. */
export function CourseTasks() {
  const s = useCourse();
  if (!s) return <Skeleton rows={4} />;
  if (s.role !== "student") return <p className="note">This project is not a student's project of a course: it has no tasks.</p>;
  return (
    <section className="course-tasks" aria-labelledby="course-tasks-title">
      <p className="course-sees course-sees-first">{s.sees}</p>
      <h3 id="course-tasks-title">{s.title}</h3>
      {s.lab && <div className="course-lab-prompt"><h4>The lab</h4><p>{s.lab}</p></div>}
      {s.tasks.length === 0 ? (s.lab ? null : <p className="note">The course has no task yet.</p>) : (
        <ol className="course-task-list">
          {s.tasks.map((t) => (
            <li key={t.id} className="course-task">
              <h4>Task {t.id} <span className="muted">({pts(t.points)})</span></h4>
              <p>{t.prompt}</p>
            </li>
          ))}
        </ol>
      )}
      <p className="note">Run each task under New test, its statement and the sign you expect written before you run it: a
        task that names a sign is met only if your first test of that variable stated it. Hand in, under Paper, builds your
        zip and checks it before you hand it in.</p>
    </section>
  );
}

const MARK = { PASS: "✓", FAIL: "✗", WARN: "!", SKIP: "–" } as const;

/** Paper, Hand in (a student's project): the zip, verified first; refused with the reason when it does not verify. */
export function HandIn(props: { announce: (t: string) => void }) {
  const s = useCourse();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<HandedIn | null>(null);
  if (!s) return <Skeleton rows={3} />;
  if (s.role !== "student") return <p className="note">This project is not a student's project of a course: there is nothing to hand in.</p>;

  async function go() {
    setBusy(true);
    setError(null);
    setRes(null);
    props.announce("Building the zip and checking it before it is handed in.");
    try {
      const r = await courseApi.handIn();
      setRes(r);
      props.announce("The zip verifies: hand it in.");
    } catch (e) {
      setError((e as Error).message);
      props.announce("Not handed in: the zip does not verify.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="course-handin" aria-labelledby="course-handin-title">
      <h3 id="course-handin-title">Hand in: {s.title}</h3>
      <p className="course-sees">{s.sees}</p>
      <Lead why={<>The zip is checked in a clean folder with its own verify_package.py: every file against its manifest,
        the analysis log's hash chain, and the Python scripts against the log. A zip that does not verify is not handed
        in, and the reason is shown.</>}>Hand in builds this project's replication package and its zip, then checks the zip.</Lead>
      <div className="cj-actions" role="group" aria-label="Hand in">
        <button type="button" className="btn btn-small course-handin-go" onClick={() => void go()} disabled={busy} aria-busy={busy}>
          <PackageCheck size={14} aria-hidden="true" /> {busy ? "Building and checking…" : "Hand in"}</button>
      </div>
      {error && <Failure text={error} />}
      {res && (
        <div className="course-handin-ok" aria-live="polite">
          <p className="note course-checks">{res.checks.map((c) => <span key={c.check} className="tag" title={c.detail} data-result={c.result}>{MARK[c.result]} {c.check}</span>)}</p>
          <p>The zip verifies. <a className="btn btn-small" download href={apiUrl(res.download)}><Download size={14} aria-hidden="true" /> The zip to hand in</a></p>
        </div>
      )}
    </section>
  );
}

/** Paper, Course (the lecturer's): the course folder course/ in this project. */
export function CourseView(props: { log: Analyses; vars: Variables | null; announce: (t: string) => void }) {
  const s = useCourse();
  if (!s) return <Skeleton rows={4} />;
  if (s.role !== "lecturer") return <p className="note">A course is made in the lecturer's project, not in a student's.</p>;
  return s.course ? <CourseBody course={s.course} log={props.log} vars={props.vars} announce={props.announce} /> : <NewCourse announce={props.announce} />;
}

function NewCourse(props: { announce: (t: string) => void }) {
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function make() {
    setError(null);
    try {
      publish(await courseApi.make(title));
      props.announce(`The course ${title} is made.`);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <section className="course-view paper-part" aria-labelledby="course-new-title">
      <h3 id="course-new-title">Make a course</h3>
      <p className="note">A course is a list of tasks, each made from a test in this project's log, and a sheet for the
        students. The students work in their own copy of this project and hand in a zip; Grade fits each answer again on
        this project's data and runs none of their code. The course is kept in this project's course/ folder.</p>
      <form className="cj-form" onSubmit={(e) => { e.preventDefault(); if (title.trim()) void make(); }}>
        <label className="field">Title <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Week 3" /></label>
        <div className="cj-actions"><button type="submit" className="btn btn-small" disabled={!title.trim()}><Plus size={14} aria-hidden="true" /> Make the course</button></div>
      </form>
      {error && <Failure text={error} />}
    </section>
  );
}

function CourseBody(props: { course: CourseFolder; log: Analyses; vars: Variables | null; announce: (t: string) => void }) {
  const c = props.course;
  const ran = props.log.entries.filter((e) => !e.error);
  const [test, setTest] = useState("");
  const [prompt, setPrompt] = useState("");
  const [points, setPoints] = useState(1);
  const [taskError, setTaskError] = useState<string | null>(null);
  const [out, setOut] = useState("");
  const [packed, setPacked] = useState<{ out: string; left_out: { what: string; why: string }[] } | null>(null);
  const [packError, setPackError] = useState<string | null>(null);
  const [folder, setFolder] = useState("");
  const [grading, setGrading] = useState(false);
  const [graded, setGraded] = useState<Graded | null>(null);
  const [gradeError, setGradeError] = useState<string | null>(null);
  const [csvUrl, setCsvUrl] = useState<string | null>(null);
  useEffect(() => () => { if (csvUrl) URL.revokeObjectURL(csvUrl); }, [csvUrl]);

  async function addTask() {
    setTaskError(null);
    try {
      const r = await courseApi.task(test, prompt, points);
      const st = await courseApi.state();
      publish(st);
      setPrompt("");
      props.announce(`Task ${r.task.id} made from test #${test}.`);
    } catch (e) {
      setTaskError((e as Error).message);
    }
  }
  async function pack() {
    setPackError(null);
    setPacked(null);
    try {
      setPacked(await courseApi.pack(out));
      props.announce("The students' project is written.");
    } catch (e) {
      setPackError((e as Error).message);
    }
  }
  async function grade() {
    setGradeError(null);
    setGraded(null);
    setGrading(true);
    try {
      const g = await courseApi.grade(folder);
      setGraded(g);
      setCsvUrl(URL.createObjectURL(new Blob([g.csv], { type: "text/csv" })));
      props.announce(`${count(g.results.length)} submissions graded.`);
    } catch (e) {
      setGradeError((e as Error).message);
    } finally {
      setGrading(false);
    }
  }
  const sign = (s?: string | null) => (s === "+" ? "+" : s === "-" ? "−" : "none");
  return (
    <div className="course-view">
      <section className="paper-part" aria-labelledby="course-tasks-h">
        <h3 id="course-tasks-h">{c.title}: tasks</h3>
        {c.tasks.length === 0 ? <p className="note">No task yet: make one from a test of the log below.</p> : (
          <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="The course's tasks">
            <table className="cj-table course-key">
              <thead><tr><th scope="col">Task</th><th scope="col">From test</th><th scope="col">Unit</th><th scope="col">Outcome</th>
                <th scope="col">Graded term</th><th scope="col" className="num">Answer (b)</th><th scope="col">Sign</th><th scope="col" className="num">Points</th></tr></thead>
              <tbody>{c.tasks.map((t) => (
                <tr key={t.id}><th scope="row">{t.id}</th><td>#{t.from_test}</td><td>{t.unit}</td><td>{t.y}{t.tf_y && t.tf_y !== "none" ? ` (${t.tf_y})` : ""}</td>
                  <td>{t.term}{t.tf_term && t.tf_term !== "none" ? ` (${t.tf_term})` : ""}</td><td className="num">{fn(t.b ?? null, 4)}</td>
                  <td>{sign(t.sign)}</td><td className="num">{t.points}</td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
        <form className="cj-form course-add" onSubmit={(e) => { e.preventDefault(); if (test && prompt.trim()) void addTask(); }}>
          <label className="field">From test
            <select value={test} onChange={(e) => setTest(e.target.value)}>
              <option value="">choose a test that ran</option>
              {ran.map((e) => <option key={String(e.id)} value={String(e.id)}>#{e.id}: {e.statement || "(no statement)"}</option>)}
            </select></label>
          <label className="field">What the students are asked <textarea rows={2} value={prompt} onChange={(e) => setPrompt(e.target.value)} /></label>
          <label className="field">Points <input type="number" min={0} step={0.5} value={points} onChange={(e) => setPoints(Number(e.target.value) || 0)} /></label>
          <div className="cj-actions"><button type="submit" className="btn btn-small" disabled={!test || !prompt.trim()}><Plus size={14} aria-hidden="true" /> Add the task</button></div>
        </form>
        {taskError && <Failure text={taskError} />}
      </section>
      <section className="paper-part" aria-labelledby="course-sheet-h">
        <h3 id="course-sheet-h">The students' sheet</h3>
        <p className="note">course/README.md, and README.md in each student's project. It says first that you see every try.</p>
        <div className="course-sheet"><Markdown text={c.sheet} /></div>
      </section>
      <section className="paper-part" aria-labelledby="course-pack-h">
        <h3 id="course-pack-h">The students' project</h3>
        <p className="note">A copy of this project for the students: the sheet without the answers, and none of your tests,
          plan, paper or package. Where the boundaries' licence does not allow passing them on, the frame and datasets are
          left out too, and each student runs anora rebuild. Give the folder to the students (or commit it for them).</p>
        <form className="cj-form" onSubmit={(e) => { e.preventDefault(); if (out.trim()) void pack(); }}>
          <label className="field">A new or empty folder <input value={out} onChange={(e) => setOut(e.target.value)} placeholder="/path/to/week-3-students" /></label>
          <div className="cj-actions"><button type="submit" className="btn btn-small" disabled={!out.trim()}><FolderOutput size={14} aria-hidden="true" /> Write the students' project</button></div>
        </form>
        {packError && <Failure text={packError} />}
        {packed && <p className="note" role="status">Written: {packed.out}. Left out: {packed.left_out.map((x) => x.what).join(", ") || "nothing"}.</p>}
      </section>
      <section className="paper-part" aria-labelledby="course-grade-h">
        <h3 id="course-grade-h">Grade</h3>
        <p className="note">Every zip in a folder: a zip whose files do not match its manifest, or whose log's hash chain
          does not verify, scores 0. Each task is met by a test whose coefficient is within the tolerance of the answer and
          whose specification, fitted again on this project's data, gives that coefficient. No code from a zip is run.</p>
        <form className="cj-form" onSubmit={(e) => { e.preventDefault(); if (folder.trim()) void grade(); }}>
          <label className="field">The folder of zips <input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="/path/to/submissions" /></label>
          <div className="cj-actions"><button type="submit" className="btn btn-small course-grade-go" disabled={!folder.trim() || grading} aria-busy={grading}>
            <ClipboardCheck size={14} aria-hidden="true" /> {grading ? "Grading…" : "Grade"}</button>
            {graded && csvUrl && <a className="btn btn-small" download="grades.csv" href={csvUrl}><Download size={14} aria-hidden="true" /> Grades (.csv)</a>}</div>
        </form>
        {gradeError && <Failure text={gradeError} />}
        {graded && (
          <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="The grades">
            <table className="cj-table course-grades">
              <thead><tr>{graded.table.columns.map((k) => <th key={k} scope="col">{k === "why not" ? "Why not" : k === "student" ? "Student" : k === "verified" ? "Verified" : k === "points" ? "Points" : `Task ${k}`}</th>)}</tr></thead>
              <tbody>{graded.table.rows.map((r) => (
                <tr key={r.student} data-verified={r.verified}>{graded.table.columns.map((k, i) => (i === 0 ? <th key={k} scope="row">{r[k]}</th> : <td key={k}>{r[k]}</td>))}</tr>
              ))}</tbody>
            </table>
          </div>
        )}
        {graded && Object.keys(graded.shared).length > 0 && (
          <p className="note">Logged tests identical line for line, so one log was copied: {Object.entries(graded.shared).map(([k, v]) => `${k} with ${v.join(", ")}`).join("; ")}.</p>
        )}
      </section>
      {c.lab && <LabDebrief outcome={c.lab} vars={props.vars} announce={props.announce} />}
    </div>
  );
}

/** The forking-paths lab's debrief (course.debrief): from the students' chained logs, per student the tries at the lab's
 * outcome before the first p below 0.05 and what Benjamini–Hochberg made of that test in the student's own log, and
 * the class's specification curve, fitted on this project by the curve's own code. */
function LabDebrief(props: { outcome: string; vars: Variables | null; announce: (t: string) => void }) {
  const [folder, setFolder] = useState("");
  const [busy, setBusy] = useState(false);
  const [d, setD] = useState<Debrief | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function go() {
    setBusy(true);
    setError(null);
    setD(null);
    try {
      const r = await courseApi.debrief(folder);
      setD(r);
      props.announce(`The debrief of ${count(r.rows.length)} zips.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const tries = (n: number) => `${count(n)} tr${n === 1 ? "y" : "ies"}`;
  return (
    <section className="paper-part course-debrief" aria-labelledby="course-debrief-h">
      <h3 id="course-debrief-h">The lab's debrief</h3>
      <p className="note">{props.outcome} is a planted null: the sample's generator drew it apart from every other column,
        so a p below 0.05 with it comes by chance. From each zip whose log's hash chain verifies: the tries at {props.outcome}{" "}
        (hidden ones included) before the first p below 0.05, that test's Benjamini–Hochberg-adjusted p over the
        student's whole log, as the log view shows it, and the class's specification curve of every distinct
        specification tried, fitted on this project.</p>
      <form className="cj-form" onSubmit={(e) => { e.preventDefault(); if (folder.trim()) void go(); }}>
        <label className="field">The folder of zips <input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="/path/to/submissions" /></label>
        <div className="cj-actions"><button type="submit" className="btn btn-small course-debrief-go" disabled={!folder.trim() || busy} aria-busy={busy}>
          <ClipboardCheck size={14} aria-hidden="true" /> {busy ? "Reading…" : "Debrief"}</button></div>
      </form>
      {error && <Failure text={error} />}
      {d && (
        <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="The debrief">
          <table className="cj-table course-lab">
            <thead><tr><th scope="col">Student</th><th scope="col" className="num">Tries</th><th scope="col">First p below 0.05</th>
              <th scope="col" className="num">p</th><th scope="col" className="num">BH-adjusted</th><th scope="col">After BH</th></tr></thead>
            <tbody>{d.rows.map((r) => {
              const f = r.first;
              const name = r.submission.replace(/\.zip$/i, "");
              if (!r.read) return <tr key={r.submission}><th scope="row">{name}</th><td colSpan={5}>not read: {r.why}</td></tr>;
              return (
                <tr key={r.submission}>
                  <th scope="row">{name}</th>
                  <td className="num">{count(r.tries ?? 0)}{r.hidden ? ` (${count(r.hidden)} hidden)` : ""}</td>
                  <td>{f ? `after ${tries(f.before)}: #${f.id}, ${f.term}${f.hidden ? " (hidden)" : ""}` : "none"}</td>
                  <td className="num">{f ? fp(f.p) : "—"}</td>
                  <td className="num">{f ? fp(f.p_bh) : "—"}</td>
                  <td>{!f ? "—" : f.p_bh === null ? "no p in the family" : `${f.p_bh < 0.05 ? "still below" : "not below"} 0.05 over ${count(f.m)} hypotheses`}</td>
                </tr>
              );
            })}</tbody>
          </table>
        </div>
      )}
      {d?.curve && d.entry && props.vars && (
        <div className="course-class-curve">
          <h4>The class's specification curve at {d.outcome}</h4>
          <CurveResult c={d.curve} e={d.entry} vars={props.vars} />
        </div>
      )}
      {d && !d.curve && <p className="note">No log that verifies holds a test at {d.outcome}: there is no curve to draw.</p>}
    </section>
  );
}
