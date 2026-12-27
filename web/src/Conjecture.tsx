// "Test a conjecture" (the Shrines viewer's panel, viewer_index.html 1034-1092 and 4595-4932): the
// sheet with three views (the form, the latest result, the analysis log) and the form itself. The
// server validates and runs every specification (src/anora/analysis); this file only builds the
// specification, shows the server's refusal as it is written with what would make it possible (refusal.ts), and asks
// after the background job.
//
// The owner's rules: the expected sign of every explanatory variable is chosen before the run and
// restated above the result; every run is logged and counted in Benjamini-Hochberg; results are
// worded as associations, never otherwise.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { X } from "lucide-react";
import { api, pollJob, type Analyses, type CjVariable, type Dataset, type Job, type Sign, type Spec, type SpecVar, type Tools, type TestId, type User, type Variables } from "./api";
import { InitialsField } from "./Initials";
import { remedy } from "./refusal";
import { Lead } from "./Why";
import { CurveView } from "./Curve";
import { capitalise, count, plural } from "./format";
import Log from "./Log";
import PaperView from "./Paper";
import PlanView, { addToPlan } from "./Plan";
import RoundsView from "./Rounds";
import ExploreView from "./Explore";
import { followOfEntry, type Follow } from "./Follow";
import type { Col, LevelKey } from "./hash";
import type { ResidualMap } from "./ResultExtras";
import type { KindsMap } from "./Crosswalk";
import { Failure, Sheet, SheetHead, Skeleton, type SheetSize } from "./Panels";
import ResultCard, { termName } from "./ResultCard";
import UnfinishedJobs from "./Unfinished";
import { CourseTasks, CourseView, HandIn } from "./Course";
import "./conjecture.css";

export type View = "explore" | "test" | "result" | "curve" | "log" | "paper" | "plan" | "rounds" | "tasks" | "handin" | "course";

/** What the command palette or an address asks of the sheet: a view, and an action there; `n` makes each new. */
export interface CjStart { view: View; action?: "every" | "residual" | "rerun" | "review"; check?: string; n: number }

const SIGNS: { value: Sign; text: string }[] = [
  { value: "+", text: "+ positive" },
  { value: "-", text: "− negative" },
  { value: "0", text: "no prediction (exploratory)" },
];

/** Each transform in the words the pickers show. */
export const TF_TEXT: Record<string, string> = {
  none: "as it is", log1p: "log(1 + x)", z: "z-score", log1p_z: "z-score of log(1 + x)", asinh: "asinh", asinh_z: "z-score of asinh",
};

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

function blankSpec(v: Variables): Spec {
  const unit = v.units.find((u) => u.key !== "hex") ?? v.units[0];
  return {
    statement: "", unit: unit?.key ?? "", y: null, x: [], c: [], model: "ols", se: "hc1", fe: null, exposure: null,
    weights: unit?.key === "hex" ? "h3" : "contig", k: 6, perms: 2000, mperms: 999, seed: 20261030, places: null, composite: null,
  };
}

/** The form as it was left, kept while the page is open (the sheet unmounts when closed). */
let draft: Spec | null = null;

/** The cluster variable of a clustered SE choice ("cl_<key>"), else null. */
export const clusterOf = (se: string) => (se.startsWith("cl_") ? se.slice(3) : null);

/** The specification as sent: the viewer's specOf (Poisson's SEs are "robust" unless clustered). */
function specOf(s: Spec): Spec {
  const cl = clusterOf(s.se);
  return {
    ...s,
    statement: s.statement.trim(),
    se: s.model === "ols" ? s.se : cl ? s.se : "robust",
    exposure: s.model === "poisson" ? s.exposure || null : null,
    weights: s.unit === "hex" ? "h3" : s.weights === "knn" ? "knn" : "contig",
  };
}

/** Each view's tab, where its section has more than one. */
const TAB_TEXT: Partial<Record<View, string>> = { test: "New test", result: "Result", curve: "Curve", log: "Log", paper: "Paper outputs", rounds: "Referee rounds",
  tasks: "Tasks", handin: "Hand in", course: "Course" };

/** The conjectures sheet, shared by four of the rail's sections (Explore, Plan, Test, Paper): their views over GET
 * /api/variables, /api/analyses and /api/tools, read once. Which section and view are shown is App's; each section's
 * pane is kept once shown, hidden while another section is open, so its state (the plan's draft, Explore's choices)
 * outlives the switch. */
export function ConjectureSheet(props: {
  size?: SheetSize;
  /** The section shown, its tabs, and the view each section is at (App's). */
  section: string;
  views: View[];
  viewOf: (section: string) => View;
  onView: (v: View) => void;
  onClose: () => void;
  announce: (text: string) => void;
  /** The test whose residuals are on the map, and drawing or removing them (App). */
  mapped: TestId | null;
  onMap: (r: ResidualMap | null) => void;
  onExport: () => void;
  start?: CjStart | null;
  /** Draw the Explore view's variables on the map (App). */
  onExplored?: (cols: Col[], level: LevelKey) => void;
  /** What Explore and the result shown ask the map to follow (App draws it while their view is open). */
  onFollow?: (from: Follow["from"], f: Follow | null) => void;
  onKinds?: (k: KindsMap) => void;
  /** The log as read, each time (the rail's count of tests). */
  onLog?: (log: Analyses) => void;
  /** Open the Data section (where a section with no data sends the reader). */
  onData?: () => void;
  /** The datasets as App last listed them: a change in which are there, retired or with which columns (an
   * import, a discard, a retire, an Undo) asks for the variables again, as the sheet stays mounted once opened. */
  datasets?: Dataset[] | null;
}) {
  const view = props.viewOf(props.section);
  // Sections shown so far: each keeps its pane.
  const [seen, setSeen] = useState<string[]>([]);
  if (!seen.includes(props.section)) setSeen([...seen, props.section]);
  const [vars, setVars] = useState<Variables | null>(null);
  const [varsError, setVarsError] = useState<string | null>(null);
  const [log, setLog] = useState<Analyses | null>(null);
  const [logError, setLogError] = useState<string | null>(null);
  const [tools, setTools] = useState<Tools | null>(null);
  const [shown, setShown] = useState<TestId | null>(null);
  /** The test just run: its result's rows arrive in order, once. */
  const [fresh, setFresh] = useState<TestId | null>(null);
  const body = useRef<HTMLDivElement>(null);

  const loadVars = () => {
    setVarsError(null);
    api.variables().then(setVars).catch((e) => setVarsError(message(e)));
  };
  const loadLog = () => {
    setLogError(null);
    return api.analyses().then((l) => {
      setLog(l);
      props.onLog?.(l);
    }).catch((e) => setLogError(message(e)));
  };
  useEffect(() => {
    loadVars();
    void loadLog();
    api.tools().then(setTools).catch(() => setTools(null));
  }, []);
  const sets = JSON.stringify(props.datasets?.map((d) => [d.key, d.layer, !!d.retired, d.columns.map((c) => c.name)]) ?? null);
  const listed = useRef(sets);
  useEffect(() => {
    if (listed.current === sets) return;
    const first = listed.current === "null";       // the list's first answer: the mount already asked
    listed.current = sets;
    if (!first) loadVars();
  }, [sets]);
  useEffect(() => {
    body.current?.closest(".sheet-body")?.scrollTo?.({ top: 0 });
    // On a phone the views scroll sideways: keep the one shown in sight (a palette command can pick any).
    const b = body.current?.closest(".sheet")?.querySelector<HTMLElement>('.cj-view[aria-pressed="true"]');
    const row = b?.parentElement;
    if (b && row) row.scrollTo?.({ left: row.scrollLeft + b.getBoundingClientRect().left - row.getBoundingClientRect().left - 24 });
  }, [view, shown]);

  // A request from the palette or an address (App has opened its view): the test shown, else the latest that ran, and its action.
  const start = props.start;
  useEffect(() => {
    if (!start || !log) return;
    if ((start.view === "result" || start.view === "curve") && !log.entries.some((e) => e.id === shown && !e.error)) {
      const last = [...log.entries].reverse().find((e) => !e.error);
      if (last) setShown(last.id);
    }
    setFresh(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start?.n, !log]);
  const action = start?.action === "every" || start?.action === "residual" ? { kind: start.action, n: start.n }
    : start?.check ? { kind: "check" as const, n: start.n, check: start.check } : undefined;   // a check from the palette

  const entry = log?.entries.find((e) => e.id === shown) ?? null;
  const ran = entry && !entry.error ? entry : null;
  // The result shown: the map follows its test's outcome while the Result is open.
  useEffect(() => {
    if (entry && vars) props.onFollow?.("result", followOfEntry(entry, vars));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entry?.id, !entry?.error, vars]);
  const title = view === "explore" ? "Explore the data" : view === "test" ? "Test a conjecture" : view === "log" ? "Analysis log" : view === "curve" ? "Specification curve"
    : view === "paper" ? "Paper outputs" : view === "plan" ? "Pre-registration" : view === "rounds" ? "Referee rounds"
    : view === "tasks" ? "Course tasks" : view === "handin" ? "Hand in" : view === "course" ? "Course"
    : entry ? `Test #${entry.id}` : "Result";
  const kicker = log ? `The analysis log: ${plural(log.n, "test")}` : "The analysis log";

  function open(id: TestId) {
    setShown(id);
    props.onView("result");
  }
  function go(v: View) {
    setFresh(null);
    props.onView(v);
  }
  // A tab that cannot be used yet says why, in words beside the tabs.
  const why: Partial<Record<View, string>> = !log ? {} : {
    result: entry ? undefined : log.n ? "open a test from the Log" : "run a test first",
    curve: ran ? undefined : log.n ? "open a test that ran from the Log" : "run a test first",
  };
  const whyShown = props.views.filter((v) => why[v]);
  const noData = vars !== null && vars.variables.length === 0;

  /** One view's content. */
  const pane = (v: View) => (
    <div key={v === "result" || v === "curve" ? `${v}-${shown}` : v} className="cj-pane">
      {(v === "explore" || v === "test") && noData && (
        <p className="note cj-empty">No dataset yet. Add one in{" "}
          <button type="button" className="link" onClick={props.onData}>Data</button>.</p>
      )}
      {v === "explore" && !noData && (varsError
        ? <Failure text={`The project's variables could not be read: ${varsError}`} onRetry={loadVars} />
        : !vars ? <Skeleton rows={5} /> : <ExploreView vars={vars} announce={props.announce} onMap={props.onExplored} onKinds={props.onKinds}
          onFollow={(f) => props.onFollow?.("explore", f)} />)}
      {v === "test" && !noData && (varsError
        ? <Failure text={`The project's variables could not be read: ${varsError}`} onRetry={loadVars} />
        : !vars ? <><p className="visually-hidden">Reading the project's variables.</p><Skeleton rows={5} /></>
          : <><UnfinishedJobs announce={props.announce} onRan={(id) => { setFresh(id); void loadLog().then(() => open(id)); }} />
            <ConjectureForm vars={vars} announce={props.announce}
            onRan={(id) => {
              setFresh(id);
              void loadLog().then(() => open(id));
            }} /></>)}
      {v === "result" && entry && vars && log && (
        <ResultCard entry={entry} vars={vars} m={log.m} others={log.entries} tools={tools} fresh={fresh === entry.id}
          announce={props.announce} onChanged={() => void loadLog()} onOpen={(id) => { setFresh(null); open(id); }}
          mapped={props.mapped} onMap={props.onMap} onKinds={props.onKinds} action={action} />
      )}
      {v === "result" && !entry && (log ? <p className="note">Result: {why.result}.</p> : <Skeleton rows={4} />)}
      {v === "curve" && (ran && vars ? <CurveView entry={ran} vars={vars} announce={props.announce} />
        : log ? <p className="note">Run a test first: the curve re-estimates a test that ran.</p> : <Skeleton rows={4} />)}
      {v === "log" && (logError
        ? <Failure text={`The log could not be read: ${logError}`} onRetry={() => void loadLog()} />
        : !log ? <><p className="visually-hidden">Reading the log.</p><Skeleton rows={4} /></>
          : <Log log={log} vars={vars} announce={props.announce} onOpen={(id) => { setFresh(null); open(id); }} onChanged={() => void loadLog()}
            onExport={props.onExport} rerun={start?.action === "rerun" ? start.n : undefined} review={start?.action === "review" ? start.n : undefined} />)}
      {v === "paper" && (logError
        ? <Failure text={`The log could not be read: ${logError}`} onRetry={() => void loadLog()} />
        : !log ? <Skeleton rows={4} /> : <PaperView log={log} announce={props.announce} />)}
      {v === "plan" && (logError
        ? <Failure text={`The log could not be read: ${logError}`} onRetry={() => void loadLog()} />
        : !log ? <Skeleton rows={4} /> : <PlanView log={log} vars={vars} announce={props.announce} onChanged={() => void loadLog()} />)}
      {v === "rounds" && (logError
        ? <Failure text={`The log could not be read: ${logError}`} onRetry={() => void loadLog()} />
        : !log ? <Skeleton rows={4} /> : <RoundsView log={log} announce={props.announce} />)}
      {v === "tasks" && <CourseTasks />}
      {v === "handin" && <HandIn announce={props.announce} />}
      {v === "course" && (log ? <CourseView log={log} vars={vars} announce={props.announce} /> : <Skeleton rows={4} />)}
    </div>
  );

  return (
    <Sheet className="cj-sheet" labelledBy="cj-title" busy={!vars && !varsError} size={props.size}
      head={<SheetHead kicker={kicker} title={title} titleId="cj-title"
        closeLabel="Close this section" onClose={props.onClose} size={props.size} what="panel"
        extra={props.views.length > 1 && (
          <>
            <div className="cj-views" role="group" aria-label="Show">
              {props.views.map((v) => (
                <button key={v} type="button" className="cj-view" aria-pressed={view === v} disabled={!!why[v]}
                  aria-describedby={why[v] ? "cj-why" : undefined} onClick={() => go(v)}>
                  {TAB_TEXT[v] ?? v}{v === "result" && entry ? ` #${entry.id}` : ""}
                  {v === "log" && <> <span className="num">{log ? count(log.n) : ""}</span></>}
                </button>
              ))}
            </div>
            {whyShown.length > 0 && (
              <p id="cj-why" className="note cj-why">{whyShown.map((v) => `${TAB_TEXT[v]}: ${why[v]}.`).join(" ")}</p>
            )}
          </>
        )} />}>
      <div ref={body}>
        {seen.map((s) => <div key={s} hidden={s !== props.section}>{pane(props.viewOf(s))}</div>)}
      </div>
    </Sheet>
  );
}

// --- the form -----------------------------------------------------------------------------------

/** The form: checked shortly after each change (POST /api/conjectures/check), run on submit (POST /api/conjectures). */
function ConjectureForm(props: { vars: Variables; announce: (t: string) => void; onRan: (id: TestId) => void }) {
  const v = props.vars;
  const [spec, setSpecState] = useState<Spec>(() => (draft && v.units.some((u) => u.key === draft!.unit) ? draft : blankSpec(v)));
  const [refused, setRefused] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  useEffect(() => () => {
    alive.current = false;
  }, []);

  const setSpec = (f: (s: Spec) => Spec) => setSpecState((s) => (draft = tidy(f(s))));
  const byKey = new Map(v.variables.map((x) => [x.key, x]));
  const unitOf = (k: string) => v.units.find((u) => u.key === k);
  const label = (k: string) => byKey.get(k)?.label ?? k;
  const used = [spec.y, ...spec.x, ...spec.c].filter(Boolean).map((x) => x!.key);
  const here = v.variables.filter((x) => x.units.includes(spec.unit) && (!x.retired || used.includes(x.key)));
  const unit = unitOf(spec.unit);
  const yVar = spec.y ? byKey.get(spec.y.key) : undefined;
  const canPoisson = !!yVar?.count;
  const groupsHere = Object.keys(v.groups).filter((g) => v.groups[g]!.includes(spec.unit));
  const feHere = Object.keys(v.fe_at).filter((g) => v.fe_at[g]!.includes(spec.unit));
  const expoHere = v.expo.filter((k) => byKey.get(k)?.units.includes(spec.unit));
  const sent = specOf(spec);

  /** Keep the choices consistent with each other, as the viewer's cjForm does. */
  function tidy(s: Spec): Spec {
    const y = s.y && s.model === "poisson" ? { ...s.y, tf: "none" } : s.y;
    let model = s.model;
    if (model === "poisson" && !(y && byKey.get(y.key)?.count)) model = "ols";
    const cl = clusterOf(s.se);
    let se = s.se;
    if (cl && !v.groups[cl]?.includes(s.unit)) se = model === "ols" ? "hc1" : "robust";
    if (model === "poisson" && (se === "hc1" || se === "classical")) se = "robust";
    if (model === "ols" && se === "robust") se = "hc1";
    const fe = s.fe && v.fe_at[s.fe]?.includes(s.unit) ? s.fe : null;
    const exposure = model === "poisson" && s.exposure && v.expo.includes(s.exposure) ? s.exposure : null;
    const weights = s.unit === "hex" ? "h3" : s.weights === "h3" ? "contig" : s.weights;
    return { ...s, y, model, se, fe, exposure, weights };
  }

  // The server's own refusal, asked as the form changes (nothing is run or logged).
  const key = JSON.stringify(sent);
  useEffect(() => {
    if (!sent.y || !sent.x.length) {
      setRefused(null);
      return;
    }
    let stale = false;
    setChecking(true);
    const t = window.setTimeout(() => {
      api.checkSpec(sent).then((r) => {
        if (!stale) setRefused(r.refused);
      }).catch((e) => {
        if (!stale) setRefused(`not checked: ${message(e)}`);
      }).finally(() => {
        if (!stale) setChecking(false);
      });
    }, 250);
    return () => {
      stale = true;
      window.clearTimeout(t);
    };
  }, [key]);

  const todo = [
    !spec.statement.trim() && "write the conjecture in words",
    !spec.y && "choose the outcome",
    !spec.x.length && "add an explanatory variable",
    spec.x.some((x) => !x.sign) && "choose the expected sign of each explanatory variable",
  ].filter(Boolean) as string[];
  const busy = job !== null && (job.state === "queued" || job.state === "running");
  const ready = !todo.length && !refused && !checking && !busy;

  // A planned test is written down, not run: the plan's own seal and run do that.
  const [planning, setPlanning] = useState(false);
  async function plan() {
    setPlanning(true);
    setError(null);
    try {
      const id = await addToPlan(sent);
      props.announce(`Added to the plan as ${id}. Seal it under Plan.`);
    } catch (err) {
      setError(message(err));
      props.announce(`Not added: ${message(err)}`);
    } finally {
      if (alive.current) setPlanning(false);
    }
  }

  // The person's initials for new ids (Initials.tsx): asked once, before the first test is logged.
  const [user, setUser] = useState<User | null>(null);
  const [askInitials, setAskInitials] = useState(false);
  useEffect(() => {
    api.user().then((u) => alive.current && setUser(u), () => undefined);     // an older server: never asked
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!ready) return;
    if (user && !user.asked) return setAskInitials(true);
    await record();
  }

  async function record() {
    setError(null);
    try {
      const { job: id } = await api.conjecture(sent);
      props.announce("Recorded. The test is running.");
      const done = await pollJob(id, (j) => alive.current && setJob(j), () => !alive.current);
      if (!done) return;
      if (done.state === "failed") {
        setError(done.error ?? "the test failed");
        props.announce(`The test failed: ${done.error ?? ""}`);
        return;
      }
      const r = done.result as { id: TestId; error: string | null };
      setJob(null);
      props.announce(r.error ? `Test #${r.id} could not be estimated: ${r.error}` : `Test #${r.id} done: the result is shown.`);
      props.onRan(r.id);
    } catch (err) {
      setJob(null);
      setError(message(err));
      props.announce(`Not run: ${message(err)}`);
    }
  }

  const varOptions = (none: string) => (
    <>
      <option value="">{none}</option>
      {groupBy(here.filter((x) => !used.includes(x.key))).map(([g, xs]) => (
        <optgroup key={g} label={g}>
          {xs.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
        </optgroup>
      ))}
    </>
  );
  const tfSelect = (sv: SpecVar, onTf: (tf: string) => void, id: string, locked = false) => (
    <select id={id} className="cj-tf" value={sv.tf} disabled={locked} aria-label={`Transform of ${label(sv.key)}`}
      onChange={(e) => onTf(e.target.value)}>
      {v.transforms.map((t) => <option key={t} value={t}>{TF_TEXT[t] ?? t}</option>)}
    </select>
  );
  const groupName = (g: string) => unitOf(g)?.name ?? g;

  return (
    <form className="cj-form" onSubmit={submit} aria-describedby="cj-about">
      <Lead id="cj-about" why={<>An exploratory specification log. Write the conjecture and the sign you expect
        before you run it; every run is kept in the log, earlier versions included, and counted in the
        Benjamini–Hochberg adjustment, hidden ones too. Treat a result as exploratory unless the specification was
        written down elsewhere before you looked at the data.</>}>Every run is logged and counted.</Lead>

      <div className="field">
        <label htmlFor="cj-statement">The conjecture, in words</label>
        <textarea id="cj-statement" rows={3} value={spec.statement}
          placeholder="e.g. districts with more health facilities per person have higher literacy, other things in the model held fixed"
          onChange={(e) => setSpec((s) => ({ ...s, statement: e.target.value }))} />
      </div>

      <div className="field">
        <label htmlFor="cj-unit">Unit of analysis</label>
        <select id="cj-unit" value={spec.unit} onChange={(e) => setSpec((s) => ({ ...s, unit: e.target.value }))}>
          {v.units.map((u) => {
            const miss = used.filter((k) => !byKey.get(k)?.units.includes(u.key));
            return <option key={u.key} value={u.key} disabled={miss.length > 0}>
              {capitalise(u.plural)} ({count(u.n)}){miss.length ? ` — no ${miss.map(label).join(", ")} here` : ""}</option>;
          })}
        </select>
        {spec.unit === "hex" && <p className="note">Hexagon-level tests take minutes: every check runs on every hexagon.</p>}
      </div>

      {!here.length && <p className="note cj-empty">No variable has values at this level. Add data in Data
        (a dataset imported at this level, or below it for the hexagons) and come back.</p>}

      <fieldset className="field">
        <legend>Outcome</legend>
        {spec.y ? (
          <div className="cj-row">
            <span className="cj-lab">{label(spec.y.key)}</span>
            {tfSelect(spec.y, (tf) => setSpec((s) => ({ ...s, y: { ...s.y!, tf } })), "cj-y-tf", spec.model === "poisson")}
            <button type="button" className="icon-btn" aria-label={`Remove the outcome ${label(spec.y.key)}`}
              onClick={() => setSpec((s) => ({ ...s, y: null }))}><X size={16} aria-hidden="true" /></button>
          </div>
        ) : (
          <select id="cj-y" aria-label="Choose the outcome" value=""
            onChange={(e) => e.target.value && setSpec((s) => ({ ...s, y: { key: e.target.value, tf: "none" } }))}>
            {varOptions("Choose the outcome…")}
          </select>
        )}
      </fieldset>

      <fieldset className="field">
        <legend>Explanatory variables, each with the sign you expect</legend>
        {spec.x.map((x, i) => (
          <div key={x.key} className="cj-row">
            <span className="cj-lab">{label(x.key)}</span>
            {tfSelect(x, (tf) => setSpec((s) => ({ ...s, x: s.x.map((o, j) => (j === i ? { ...o, tf } : o)) })), `cj-x-tf-${i}`)}
            <select id={`cj-x-sign-${i}`} className="cj-sign" value={x.sign ?? ""} aria-label={`Expected sign of ${label(x.key)}`}
              aria-invalid={!x.sign} onChange={(e) => setSpec((s) => ({ ...s, x: s.x.map((o, j) => (j === i ? { ...o, sign: e.target.value as Sign } : o)) }))}>
              <option value="" disabled>Expected sign…</option>
              {SIGNS.map((g) => <option key={g.value} value={g.value}>{g.text}</option>)}
            </select>
            <button type="button" className="icon-btn" aria-label={`Remove ${label(x.key)}`}
              onClick={() => setSpec((s) => ({ ...s, x: s.x.filter((_, j) => j !== i) }))}><X size={16} aria-hidden="true" /></button>
          </div>
        ))}
        {spec.x.length < 10 && (
          <select id="cj-add-x" aria-label="Add an explanatory variable" value=""
            onChange={(e) => e.target.value && setSpec((s) => ({ ...s, x: [...s.x, { key: e.target.value, tf: "none", sign: "" }] }))}>
            {varOptions("Add an explanatory variable…")}
          </select>
        )}
      </fieldset>

      <fieldset className="field">
        <legend>Controls (optional)</legend>
        {spec.c.map((c, i) => (
          <div key={c.key} className="cj-row">
            <span className="cj-lab">{label(c.key)}</span>
            {tfSelect(c, (tf) => setSpec((s) => ({ ...s, c: s.c.map((o, j) => (j === i ? { ...o, tf } : o)) })), `cj-c-tf-${i}`)}
            <button type="button" className="icon-btn" aria-label={`Remove ${label(c.key)}`}
              onClick={() => setSpec((s) => ({ ...s, c: s.c.filter((_, j) => j !== i) }))}><X size={16} aria-hidden="true" /></button>
          </div>
        ))}
        {spec.c.length < 20 && (
          <select id="cj-add-c" aria-label="Add a control" value=""
            onChange={(e) => e.target.value && setSpec((s) => ({ ...s, c: [...s.c, { key: e.target.value, tf: "none" }] }))}>
            {varOptions("Add a control…")}
          </select>
        )}
      </fieldset>

      <fieldset className="field">
        <legend>Model</legend>
        <label className="choice"><input type="radio" name="cj-model" checked={spec.model === "ols"}
          onChange={() => setSpec((s) => ({ ...s, model: "ols" }))} /> OLS</label>
        <label className="choice"><input type="radio" name="cj-model" checked={spec.model === "poisson"} disabled={!canPoisson}
          onChange={() => setSpec((s) => ({ ...s, model: "poisson", exposure: expoHere[0] ?? null }))} /> Poisson (a count outcome)</label>
        {!canPoisson && <p className="note">Poisson is offered for an outcome the codebook marks as a count.</p>}
      </fieldset>

      {spec.model === "poisson" && (
        <div className="field">
          <label htmlFor="cj-exposure">Exposure (offset: log population)</label>
          <select id="cj-exposure" value={spec.exposure ?? ""} onChange={(e) => setSpec((s) => ({ ...s, exposure: e.target.value || null }))}>
            <option value="">None: model the count itself (it mostly measures how many people live there)</option>
            {expoHere.map((k) => <option key={k} value={k}>{label(k)}</option>)}
          </select>
        </div>
      )}

      <div className="field">
        <label htmlFor="cj-se">Standard errors</label>
        <select id="cj-se" value={spec.model === "poisson" && !clusterOf(spec.se) ? "robust" : spec.se}
          onChange={(e) => setSpec((s) => ({ ...s, se: e.target.value }))}>
          {spec.model === "ols" ? (
            <>
              <option value="hc1">Robust (HC1), the default</option>
              <option value="classical">Classical (assumes equal variance)</option>
            </>
          ) : <option value="robust">Robust (sandwich), the default</option>}
          {groupsHere.map((g) => <option key={g} value={`cl_${g}`}>Clustered by {groupName(g)} (CR1, as Stata's vce(cluster))</option>)}
        </select>
        <p className="note">Conley standard errors are reported beside these at every cutoff
          ({(unit?.cuts ?? []).map((c) => `${c} km`).join(", ")}), and the headline p is the largest of all of them and
          the spatial-noise placebo's.</p>
      </div>

      {feHere.length > 0 && (
        <div className="field">
          <label htmlFor="cj-fe">Fixed effects</label>
          <select id="cj-fe" value={spec.fe ?? ""} onChange={(e) => setSpec((s) => ({ ...s, fe: e.target.value || null }))}>
            <option value="">None</option>
            {feHere.map((g) => <option key={g} value={g}>{capitalise(groupName(g))}: compare {unit?.plural ?? "units"} within the same {groupName(g)}</option>)}
          </select>
          {spec.fe && <p className="note">With {groupName(spec.fe)} fixed effects the estimate compares {unit?.plural} only
            with others in the same {groupName(spec.fe)}; a variable measured per {groupName(spec.fe)} cannot be estimated.</p>}
        </div>
      )}

      <div className="field">
        <label htmlFor="cj-w">Neighbours for Moran's I of the residuals</label>
        {spec.unit === "hex" ? <p className="note">H3 ring-1 neighbours (the six around each hexagon).</p> : (
          <div className="cj-row">
            <select id="cj-w" value={spec.weights} onChange={(e) => setSpec((s) => ({ ...s, weights: e.target.value as Spec["weights"] }))}>
              <option value="contig">Contiguity (any shared point, the frame's rule)</option>
              <option value="knn">k nearest centroids</option>
            </select>
            {spec.weights === "knn" && (
              <label className="cj-k">k <input type="number" min={1} max={20} value={spec.k}
                onChange={(e) => setSpec((s) => ({ ...s, k: Math.max(1, Math.min(20, Math.round(Number(e.target.value)) || 6)) }))} /></label>
            )}
          </div>
        )}
      </div>

      {askInitials && <InitialsField user={user} prompt announce={props.announce} onDone={(u) => {
        setUser(u);
        setAskInitials(false);
        void record();
      }} />}
      <div className="cj-actions">
        <button type="submit" className="btn btn-primary" disabled={!ready} aria-describedby="cj-validity">
          {busy ? "Running…" : "Record and test"}</button>
        <button type="button" className="btn cj-add-plan" disabled={!ready || planning} onClick={() => void plan()}>
          {planning ? "Adding…" : "Add to plan"}</button>
      </div>
      <div id="cj-validity" className="cj-validity" role="status" aria-live="polite">
        {busy && <div className="progress" aria-hidden="true" />}
        {busy && job && <p className="note">{job.state === "queued" ? `Queued${job.ahead ? ` (${job.ahead} ahead)` : ""}.` : `Running: ${job.seconds ?? 0} s.`}
          {spec.unit === "hex" ? " Hexagon-level tests take minutes." : ""}</p>}
        {!busy && todo.length > 0 && <p className="note">Still to do: {todo.join("; ")}.</p>}
        {!busy && refused && <p className="cj-refused"><span className="ref-label">Cannot run:</span> {refused}.{remedy(refused) ? ` ${remedy(refused)}.` : ""}</p>}
        {!busy && !todo.length && !refused && !checking && (
          <p className="note">Ready: {sent.y ? termName(label(sent.y.key), sent.y.tf) : ""} on {sent.x.map((x) => `${termName(label(x.key), x.tf)} (${x.sign === "0" ? "no prediction" : x.sign === "+" ? "+" : "−"})`).join(", ")}{sent.c.length ? `, with ${sent.c.length} control${sent.c.length === 1 ? "" : "s"}` : ""}, {unit?.plural}.</p>
        )}
      </div>
      {error && <Failure text={capitalise(error)} />}
    </form>
  );
}

/** Variables by group, groups in first-seen order: one <optgroup> each. */
export function groupBy(xs: CjVariable[]): [string, CjVariable[]][] {
  const m = new Map<string, CjVariable[]>();
  for (const x of xs) m.set(x.group, [...(m.get(x.group) ?? []), x]);
  return [...m.entries()];
}

