// Pre-registration (src/anora/analysis/prereg.py, served by src/anora/server/plan_routes.py): draft the plan
// (title, authors, what is already known, outcome blinding, the planned tests), seal it into the analysis
// log's hash chain, run the planned tests, change it afterwards only with a reason, and read or download
// the deviations report and the plan for a registry. The server checks, hashes and words everything.
import { useEffect, useRef, useState } from "react";
import { Check, Copy, Download, Eye, Lock, Play } from "lucide-react";
import {
  api, planUrl, pollJob, type Analyses, type PlanBody, type PlanView as PlanData, type Power, type Spec, type Variables,
} from "./api";
import { capitalise, plural } from "./format";
import { Failure, Skeleton } from "./Panels";
import { Markdown } from "./Paper";
import { termName } from "./ResultCard";
import "./outputs.css";

const SIGN: Record<string, string> = { "+": "+", "-": "−", "0": "no prediction" };

function bodyOf(d: PlanData): PlanBody {
  const p = d.plan;
  return {
    title: p?.title ?? "", authors: p?.authors ?? "", known: p?.known ?? "", blind: p?.blind ?? false,
    tests: (p?.tests ?? []).map((t) => ({ id: t.id, statement: t.statement, spec: t.spec })),
  };
}

/** Add one specification to the plan as a draft (the form's "Add to plan"); refused once sealed. Written over the
 * plan just read (its file_sha256), so a change made in between is refused, not overwritten. */
export async function addToPlan(spec: Spec): Promise<string> {
  const d = await api.plan();
  if (d.state.sealed) throw new Error("the plan is sealed: change it under Plan, with a reason");
  const body = bodyOf(d);
  const { plan } = await api.putPlan({ ...body, tests: [...body.tests, { statement: spec.statement, spec }] }, d.file_sha256);
  return plan.tests[plan.tests.length - 1]!.id;
}

const CHANGED = "The plan changed since you opened it (another tab, or Add to plan). It has been reloaded";

/** The draft as plain lines, to copy back after a conflict. */
function asText(d: PlanBody): string {
  return [`Title: ${d.title}`, `Authors: ${d.authors}`, `What you already know: ${d.known}`,
    `Withhold the planned outcomes: ${d.blind ? "yes" : "no"}`, "Planned tests:",
    ...d.tests.map((t) => `- ${t.id ?? "new"}: ${t.statement}`)].join("\n");
}

/** The plan view: draft (PUT /api/plan), seal, amend, run the planned tests (POST /api/plan/run) and the reports. */
export default function PlanView(props: { log: Analyses; vars: Variables | null; announce: (t: string) => void; onChanged: () => void }) {
  const [data, setData] = useState<PlanData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<PlanBody | null>(null);
  const [dirty, setDirty] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [confirmSeal, setConfirmSeal] = useState(false);
  const [kept, setKept] = useState<PlanBody | null>(null);       // the unsaved draft a conflict left, to copy
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);

  async function load() {
    setError(null);
    try {
      const d = await api.plan();
      if (!alive.current) return;
      setData(d);
      setDraft(bodyOf(d));
      setDirty(false);
    } catch (e) {
      if (alive.current) setError(capitalise((e as Error).message));
    }
  }
  useEffect(() => { void load(); }, []);

  if (error) return <Failure text={`The plan could not be read: ${error}`} onRetry={() => void load()} />;
  if (!data || !draft) return <Skeleton rows={4} />;
  const st = data.state;
  const label = (k?: string) => props.vars?.variables.find((v) => v.key === k)?.label ?? k ?? "?";
  const unitName = (u?: string) => props.vars?.units.find((x) => x.key === u)?.plural ?? u ?? "?";
  const edit = (f: (d: PlanBody) => PlanBody) => {
    setDraft((d) => (d ? f(d) : d));
    setDirty(true);
    setConfirmSeal(false);
  };

  async function act(what: string, f: () => Promise<string>) {
    setBusy(what);
    setFailed(null);
    try {
      const said = await f();
      await load();
      props.onChanged();        // the log, and with it the rail's mark and what the map withholds (App's readPlanMark)
      props.announce(said);
    } catch (e) {
      const m = capitalise((e as Error).message);
      setFailed(m);
      props.announce(m);
    } finally {
      if (alive.current) setBusy(null);
    }
  }

  /** f, written over the plan as loaded (data.file_sha256). When plan.toml has changed since (a 409, which api.ts
   * reports only in words), the plan is read again and the unsaved draft kept below to copy. clean: what the
   * message ends with when nothing was unsaved. */
  async function over<T>(f: (base: string | null) => Promise<T>, clean: string): Promise<T> {
    const base = data!.file_sha256;
    try {
      return await f(base);
    } catch (e) {
      const now = await api.plan().then((d) => d.file_sha256, () => base);
      if (now === base) throw e;
      if (dirty) setKept(draft);
      await load();
      throw new Error(`${CHANGED}${dirty ? "; your unsaved edits are below to copy." : clean}`);
    }
  }
  const save = () => act("save", async () => {
    if (st.sealed) {
      await over((b) => api.amendPlan(reason, b, dirty ? draft : undefined), ".");
      setReason("");
      setKept(null);
      return "The amendment is recorded in the log, with its reason.";
    }
    await over((b) => api.putPlan(draft, b), ".");
    setKept(null);
    return "The draft plan is saved.";
  });
  const seal = () => act("seal", async () => {
    const r = await over((b) => api.sealPlan(b), "; nothing was sealed. Read it, then seal.");
    setConfirmSeal(false);
    return `The plan is sealed: log line ${r.event.hash.slice(0, 12)}.`;
  });
  const run = () => act("run", async () => {
    const r = await api.runPlan();
    let bad = 0;
    for (const j of r.jobs) {
      const done = await pollJob(j.job, () => undefined, () => !alive.current);
      if (!done || done.state === "failed") bad++;
    }
    props.onChanged();
    return bad ? `${plural(bad, "planned test")} did not run.` : `${plural(r.jobs.length, "planned test")} ran.`;
  });

  const ran = props.log.entries.filter((e) => !e.error);
  const canSave = st.sealed ? (dirty || st.modified) && !!reason.trim() : dirty;
  const canSeal = !st.sealed && !dirty && draft.tests.length > 0;

  return (
    <div className="paper plan cj-form">
      <p className="note">A plan of tests written before the outcomes are examined, sealed into the analysis log's hash chain.
        After the seal every test is labelled planned, deviation or exploratory, and the plan changes only with a reason.</p>

      <section className="paper-part" aria-labelledby="plan-state">
        <h3 id="plan-state">{st.sealed ? <span className="plan-seal seal"><Lock size={13} aria-hidden="true" /> Sealed</span> : "Draft, not sealed"}</h3>
        {st.sealed ? (
          <>
            <p className="note">Sealed {st.sealed_at} by {st.sealed_by}{st.amendments ? `; amended ${plural(st.amendments, "time")}` : ""}.
              Plan SHA-256 <code className="num seal-soft">{st.sealed_sha256}</code>.</p>
            <p className="note">Record this log line outside this machine (a commit, an e-mail, the registry): until then nothing
              shows the log was not rewritten. <Anchor hash={st.seal_hash ?? ""} announce={props.announce} /></p>
          </>
        ) : <p className="note">Nothing is fixed yet: add, change and remove tests freely, then seal.</p>}
        {st.modified && <p className="cj-refused"><span className="ref-label">Changed by hand:</span> analyses/plan.toml no longer
          matches the sealed plan. Record the change below with a reason, or restore the file.</p>}
        {st.blinded.length > 0 && <p className="cj-refused"><span className="ref-label">Outcome blinding on:</span> the values
          of {st.blinded.map(label).join(", ")} are withheld until the seal.</p>}
      </section>

      <section className="paper-part" aria-labelledby="plan-fields">
        <h3 id="plan-fields">About the study</h3>
        <div className="field"><label htmlFor="plan-title">Title</label>
          <input id="plan-title" type="text" value={draft.title} onChange={(e) => edit((d) => ({ ...d, title: e.target.value }))} /></div>
        <div className="field"><label htmlFor="plan-authors">Authors</label>
          <input id="plan-authors" type="text" value={draft.authors} onChange={(e) => edit((d) => ({ ...d, authors: e.target.value }))} /></div>
        <div className="field"><label htmlFor="plan-known">What you already know about the data</label>
          <textarea id="plan-known" rows={3} value={draft.known} onChange={(e) => edit((d) => ({ ...d, known: e.target.value }))} />
          <p className="note">OSF's template for secondary data asks this; it is exported as written.</p></div>
        <label className="choice"><input type="checkbox" checked={draft.blind} disabled={st.sealed}
          onChange={(e) => edit((d) => ({ ...d, blind: e.target.checked }))} /> Withhold the planned outcomes' values until the seal</label>
      </section>

      <section className="paper-part" aria-labelledby="plan-tests">
        <h3 id="plan-tests">Planned tests <span className="count num">{draft.tests.length}</span></h3>
        {!draft.tests.length && <p className="note">None yet. Use “Add to plan” on the Test form, or add a logged test's specification below.</p>}
        <ul className="paper-tests plan-tests" aria-label="Planned tests">
          {draft.tests.map((t, i) => {
            const s = t.spec;
            const pending = data.pending.includes(t.id ?? "");
            const done = data.done.includes(t.id ?? "");
            return (
              <li key={t.id ?? `new-${i}`} className="plan-test">
                <span className="paper-test-id num">{t.id ?? "new"}</span>
                <span className="paper-test-text">{t.statement}
                  <span className="note"> {label(s.y?.key)} on {(s.x ?? []).map((x) => `${label(x.key)} (${SIGN[x.sign ?? ""] ?? "?"})`).join(", ")}
                    {s.c?.length ? `, ${plural(s.c.length, "control")}` : ""}; {unitName(s.unit)}; {s.model === "poisson" ? "Poisson" : "OLS"}, {s.se}
                    {s.fe ? `, ${s.fe} fixed effects` : ""}</span>
                  {s.model === "ols" && !s.composite && s.unit && s.x?.length ? <PlanPower spec={{ ...s, unit: s.unit, x: s.x }} label={label} /> : null}</span>
                {done && <span className="tag tag-accent">ran as planned</span>}
                {pending && <span className="tag">not run yet</span>}
                <button type="button" className="link" onClick={() => edit((d) => ({ ...d, tests: d.tests.filter((_, j) => j !== i) }))}>
                  Remove<span className="visually-hidden"> planned test {t.id ?? i + 1}</span></button>
              </li>
            );
          })}
        </ul>
        {ran.length > 0 && (
          <select aria-label="Add a logged test's specification to the plan" value=""
            onChange={(e) => {
              const en = ran.find((x) => String(x.id) === e.target.value);
              if (en) edit((d) => ({ ...d, tests: [...d.tests, { statement: en.statement ?? "", spec: en.spec }] }));
            }}>
            <option value="">Add a logged test's specification…</option>
            {ran.map((e) => <option key={String(e.id)} value={String(e.id)}>#{e.id} {e.statement ?? ""}</option>)}
          </select>
        )}
      </section>

      <section className="paper-part" aria-labelledby="plan-act">
        <h3 id="plan-act">{st.sealed ? "Amend, run" : "Save, seal"}</h3>
        {st.sealed && (dirty || st.modified) && (
          <div className="field"><label htmlFor="plan-reason">Why the plan changes (kept in the log with the change)</label>
            <textarea id="plan-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} /></div>
        )}
        <div className="cj-actions" role="group" aria-label="Plan actions">
          {(!st.sealed || dirty || st.modified) && (
            <button type="button" className="btn btn-small plan-save" disabled={!canSave || !!busy} onClick={() => void save()}>
              {busy === "save" ? "Saving…" : st.sealed ? "Record the amendment" : "Save the draft"}</button>
          )}
          {!st.sealed && (confirmSeal ? (
            <>
              <button type="button" className="btn btn-small btn-primary plan-seal-confirm" disabled={!!busy} onClick={() => void seal()}>
                <Lock size={14} aria-hidden="true" /> {busy === "seal" ? "Sealing…" : "Seal: it cannot be undone"}</button>
              <button type="button" className="btn btn-small" onClick={() => setConfirmSeal(false)}>Cancel</button>
            </>
          ) : (
            <button type="button" className="btn btn-small btn-primary plan-seal" disabled={!canSeal || !!busy} onClick={() => setConfirmSeal(true)}>
              <Lock size={14} aria-hidden="true" /> Seal the plan</button>
          ))}
          {st.sealed && !st.modified && !dirty && (
            <button type="button" className="btn btn-small btn-primary plan-run" disabled={!data.pending.length || !!busy} onClick={() => void run()}>
              <Play size={14} aria-hidden="true" /> {busy === "run" ? "Running…" : data.pending.length ? `Run ${plural(data.pending.length, "planned test")}` : "Every planned test has run"}</button>
          )}
        </div>
        {!st.sealed && dirty && <p className="note">Save the draft before sealing.</p>}
        {failed && <p className="cj-refused plan-failed"><span className="ref-label">Not done:</span> {failed}</p>}
        {kept && (
          <div className="field plan-kept"><label htmlFor="plan-kept">Your unsaved edits (not saved; copy what you need)</label>
            <textarea id="plan-kept" rows={6} readOnly value={asText(kept)} />
            <button type="button" className="link" onClick={() => setKept(null)}>Dismiss</button></div>
        )}
      </section>

      {st.exists && <Report sealed={st.sealed} announce={props.announce} version={`${st.sha256}-${props.log.n}`} />}
    </div>
  );
}

/** The smallest association each explanatory variable of a planned OLS test could detect (GET /api/power; no outcome read). */
function PlanPower(props: { spec: Partial<Spec> & Pick<Spec, "unit" | "x">; label: (key: string | undefined) => string }) {
  const [d, setD] = useState<Power | null>(null);
  const [error, setError] = useState<string | null>(null);
  const key = JSON.stringify([props.spec.unit, props.spec.x, props.spec.c, props.spec.fe]);
  useEffect(() => {
    let live = true;
    setD(null);
    setError(null);
    api.power(props.spec).then((r) => { if (live) setD(r); }).catch((e) => { if (live) setError((e as Error).message); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  if (error) return <span className="note plan-power"> Smallest detectable association: {error}</span>;
  if (!d) return null;
  return (
    <span className="note plan-power" title={d.note}>
      {" "}Smallest association detectable (80% power, 5% two-sided, {d.n} {d.units}; SD of the outcome per SD):{" "}
      {d.rows.map((r) => `${termName(props.label(r.key), r.tf)} ${r.mde === null ? "not identified" : `${r.mde.toFixed(2)} SD`}`).join("; ")}.
      {" "}Assumes independent units, which neighbouring units are not (that raises it), and controls that explain nothing of the outcome (any they explain lowers it).
    </span>
  );
}

function Anchor(props: { hash: string; announce: (t: string) => void }) {
  const [copied, setCopied] = useState(false);
  return (
    <button type="button" className="btn btn-small plan-anchor" onClick={() => {
      navigator.clipboard.writeText(props.hash).then(() => {
        setCopied(true);
        window.setTimeout(() => setCopied(false), 2000);
        props.announce("The seal's log line hash is copied.");
      }, () => props.announce("The browser did not allow copying."));
    }}>{copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />} <code className="num seal-soft">{props.hash.slice(0, 16)}…</code></button>
  );
}

/** The deviations report, fetched when first shown (GET /api/plan/report?format=md). */
function Report(props: { sealed: boolean; version: string; announce: (t: string) => void }) {
  const [shown, setShown] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!shown) return;
    let stale = false;
    setText(null);
    setError(null);
    api.planText("report", "md").then((t) => !stale && setText(t)).catch((e) => !stale && setError(capitalise((e as Error).message)));
    return () => { stale = true; };
  }, [shown, props.version]);
  return (
    <section className="paper-part" aria-labelledby="plan-report">
      <h3 id="plan-report">Report and registry</h3>
      <p className="note">The report sets each planned test beside what was run, lists deviations field by field, and gives
        Benjamini–Hochberg within the plan and across every test. The registry text follows OSF's template for secondary data;
        Anora uploads nothing.</p>
      <div className="cj-actions" role="group" aria-label="Plan report and exports">
        <button type="button" className="btn btn-small plan-preview" aria-pressed={shown} onClick={() => setShown(!shown)}>
          <Eye size={14} aria-hidden="true" /> Report</button>
        <a className="btn btn-small" download href={planUrl("report", "md")}><Download size={14} aria-hidden="true" /> Report (Markdown)</a>
        <a className="btn btn-small" download href={planUrl("report", "tex")}><Download size={14} aria-hidden="true" /> Report (LaTeX)</a>
        <a className="btn btn-small plan-osf" download href={planUrl("export", "osf")}><Download size={14} aria-hidden="true" /> For OSF</a>
        <a className="btn btn-small" download href={planUrl("export", "json")}><Download size={14} aria-hidden="true" /> JSON</a>
      </div>
      {shown && (
        <div className="paper-out" aria-live="polite" aria-busy={text === null && !error}>
          {error ? <Failure text={error} /> : text === null ? <Skeleton rows={3} /> : <Markdown text={text} />}
        </div>
      )}
    </section>
  );
}
