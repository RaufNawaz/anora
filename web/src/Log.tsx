// The analysis log (the Shrines viewer's cjLog, viewer_index.html 6873-6950): every test in the
// order it was run, one row per explanatory variable, with its expected sign, its headline p and its
// Benjamini-Hochberg-adjusted p. Hiding a test takes it off this list only: it stays in the log and
// in the adjustment's family, and the list says how many are hidden.
import { useEffect, useRef, useState } from "react";
import { Download, FileUp, Package } from "lucide-react";
import { api, logExportUrl, MAX_UPLOAD_BYTES, pollJob, type AdjustMethod, type Adjusted, type Analyses, type Job, type TestId, type Variables } from "./api";
import { capitalise, count, megabytes, plural } from "./format";
import { Failure } from "./Panels";
import { Markdown } from "./Paper";
import { CourseSees, useSeesTitle } from "./Course";
import { fn, fp, signVerdict } from "./ResultCard";
import { toast } from "./Toasts";

const FORMATS = [{ f: "csv", name: "CSV" }, { f: "md", name: "Markdown" }, { f: "json", name: "JSON" }] as const;
/** The last palette request to re-run a file that was acted on. */
let rerunActed = 0;
/** The last phone's Review acted on: the log remounts as the reader moves between tabs, and must not open it again. */
let reviewActed = 0;

/** The log view: hide (POST /api/analyses/{id}/hide), adjusted p (GET /api/analyses/adjust), re-run a file (POST /api/analyses/rerun), review. */
export default function Log(props: {
  log: Analyses;
  vars: Variables | null;
  announce: (t: string) => void;
  onOpen: (id: TestId) => void;
  onChanged: () => void;
  onExport: () => void;
  /** A palette request to choose a JSON file to re-run. */
  rerun?: number;
  /** The phone's Review (decision 12): open the review sheet and bring it into view. */
  review?: number;
}) {
  const { log } = props;
  const sees = useSeesTitle();
  const [showHidden, setShowHidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [method, setMethod] = useState<AdjustMethod | "">("");
  const [adj, setAdj] = useState<Adjusted | null>(null);
  const [adjError, setAdjError] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => {                                 // again whenever the log changes
    let live = true;
    setAdj(null);
    setAdjError(null);
    if (method) api.adjust(method).then((r) => { if (live) setAdj(r); }).catch((e) => { if (live) setAdjError((e as Error).message); });
    return () => { live = false; };
  }, [method, log]);
  const alive = useRef(true);
  useEffect(() => () => {
    alive.current = false;
  }, []);
  useEffect(() => {
    if (props.rerun && props.rerun > rerunActed) {
      rerunActed = props.rerun;
      file.current?.click();
    }
  }, [props.rerun]);

  async function rerun(f: File) {
    setError(null);
    // Over the server's limit it would be refused unread (app.py's WriteGuard), where the browser shows only a failed connection.
    if (f.size > MAX_UPLOAD_BYTES) return setError(`${f.name} is ${megabytes(f.size)}, over the ${megabytes(MAX_UPLOAD_BYTES)} limit for a file added in the page: split its list of specifications into smaller files and re-run each.`);
    try {
      const { job: id } = await api.rerun(f);
      props.announce(`Re-running the specifications in ${f.name}.`);
      const done = await pollJob(id, (j) => alive.current && setJob(j), () => !alive.current);
      setJob(null);
      if (!done) return;
      if (done.state === "failed") {
        setError(capitalise(done.error ?? "the re-run failed"));
        toast(`${f.name}: not re-run`, false);
        return;
      }
      const r = done.result as { ran: number; message: string };
      props.announce(r.message);
      toast(r.message, r.ran > 0);
      props.onChanged();
    } catch (e) {
      setJob(null);
      setError(capitalise((e as Error).message));
      toast(`${f.name}: not re-run`, false);
    }
  }
  const unitName = (k: string) => props.vars?.units.find((u) => u.key === k)?.name ?? k;
  const rows = log.entries.filter((e) => showHidden || !e.cleared);
  /** Tests with too few residual degrees of freedom for a p: they join no Benjamini–Hochberg family (stats/run.py bh). */
  const noP = log.entries.filter((e) => e.few && !e.error).length;

  async function toggle(id: TestId, hidden: boolean) {
    setError(null);
    try {
      await api.hide(id, hidden);
      props.announce(hidden ? `Test #${id} hidden; it is still counted.` : `Test #${id} shown again.`);
      props.onChanged();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <section className="cj-log" aria-labelledby="cj-log-title">
      <h3 id="cj-log-title" className="visually-hidden">Every test, in order</h3>
      <p className="note cj-log-sum">{plural(log.n, "test")} in the log{log.hidden ? ` (${count(log.hidden)} hidden, still counted)` : ""};{" "}
        <span className="cj-m">{plural(log.m, "distinct hypothesis", "distinct hypotheses")}</span> in the Benjamini–Hochberg family{noP
          ? ` (a test without a p joins none: ${plural(noP, "test")} here)` : ""}, which every
        adjusted p below is computed over. The log is the project's analyses/log.jsonl.</p>
      <Chain chain={log.chain} announce={props.announce} />
      <div className="cj-actions cj-log-export" role="group" aria-label="Export and re-run">
        {FORMATS.map(({ f, name }) => (
          <a key={f} className="btn btn-small" href={logExportUrl(f)} download><Download size={14} aria-hidden="true" /> {name}</a>
        ))}
        <button type="button" className="btn btn-small cj-rerun" disabled={job !== null} onClick={() => file.current?.click()}>
          <FileUp size={14} aria-hidden="true" /> {job ? "Re-running…" : "Re-run a JSON file"}</button>
        <input ref={file} type="file" accept=".json,application/json" className="visually-hidden" tabIndex={-1} aria-hidden="true"
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) void rerun(f);
          }} />
        <button type="button" className="btn btn-small cj-export-open" onClick={props.onExport}>
          <Package size={14} aria-hidden="true" /> Replication package</button>
      </div>
      {job && <><div className="progress" aria-hidden="true" /><p className="note" role="status">{job.state === "queued" ? "Queued." : `Re-running: ${job.seconds ?? 0} s.`}</p></>}
      <p className="note">The whole log exports as CSV, Markdown or JSON, with each hypothesis' Benjamini–Hochberg-adjusted
        p. A JSON file (one specification, a list, or an export) can be run again here: each specification is run and
        logged as a new test.</p>
      {error && <Failure text={error} />}
      <div className="cj-actions">
        <label>Beside Benjamini–Hochberg, also adjust by{" "}
          <select className="cj-tf" value={method} onChange={(ev) => setMethod(ev.target.value as AdjustMethod | "")}>
            <option value="">nothing else</option>
            <option value="holm">Holm (any false rejection)</option>
            <option value="bonferroni">Bonferroni (any false rejection)</option>
            <option value="by">Benjamini–Yekutieli (false discoveries, any dependence)</option>
          </select></label>
      </div>
      {adjError && <Failure text={capitalise(adjError)} />}
      {adj && <p className="note">{adj.name} over the same {plural(adj.m, "distinct hypothesis", "distinct hypotheses")}, as R’s p.adjust. {adj.method === "by"
        ? "It controls the false discovery rate however the tests depend on each other (Benjamini–Hochberg assumes they move together), at the price of larger p."
        : "It bounds the chance of even one false rejection in the family, stricter than a false discovery rate."} Not logged.</p>}
      {log.hidden > 0 && (
        <label className="choice cj-show-hidden"><input type="checkbox" checked={showHidden} onChange={(e) => setShowHidden(e.target.checked)} /> Show
          hidden tests</label>
      )}
      <CourseSees />
      {!rows.length ? <p className="note">{log.n ? "Every test is hidden." : "No test has been run in this project yet."}</p> : (
        <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="The analysis log">
          <table className="cj-table cj-log-table">
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Conjecture</th>
                <th scope="col" className="num">Expected</th>
                <th scope="col" className="num">Coef.</th>
                <th scope="col" className="num">Headline p</th>
                <th scope="col" className="num">BH-adjusted</th>
                {adj && <th scope="col" className="num">{adj.method === "by" ? "BY" : adj.name}-adjusted</th>}
                <th scope="col">Sign</th>
                <th scope="col"><span className="visually-hidden">Actions</span></th>
              </tr>
            </thead>
            {rows.map((e) => {
              const xs = (e.terms ?? []).map((t, j) => ({ t, j })).filter(({ t }) => t.role === "x");
              const head = (
                <>
                  <span className="cj-log-statement">{e.statement || "(no statement)"}</span>
                  <span className="cj-log-meta"><span className="tag">{unitName(e.unit)}</span>
                    <span className="tag">{e.spec.model === "poisson" ? "Poisson" : "OLS"}</span><span className="tag">{e.ts.slice(0, 10)}</span>
                    {e.plan_status && e.plan_status !== "pre-seal" && (
                      <span className={`tag cj-plan-status${e.plan_status === "planned" ? " tag-accent" : ""}`}
                        title={e.plan?.differs.length ? `differs from ${e.plan.plan_id} in ${e.plan.differs.map((d) => d.field).join(", ")}` : undefined}>
                        {e.plan_status}{e.plan?.plan_id ? ` ${e.plan.plan_id}` : ""}</span>
                    )}
                    {e.round && <span className="tag cj-round">round {e.round}</span>}</span>
                </>
              );
              const actions = (rowSpan?: number) => (
                <td className="cj-log-actions" rowSpan={rowSpan}>
                  <button type="button" className="link" onClick={() => props.onOpen(e.id)}>Open<span className="visually-hidden"> test #{e.id}</span></button>
                  <button type="button" className="link" title={sees} onClick={() => void toggle(e.id, !e.cleared)}>
                    {e.cleared ? "Show" : "Hide"}<span className="visually-hidden"> test #{e.id}</span></button>
                </td>
              );
              return (
                <tbody key={e.id} className={e.cleared ? "cj-cleared" : undefined}>
                  {e.error ? (
                    <tr><th scope="row" className="num">{e.id}</th><td colSpan={adj ? 7 : 6}>{head}<span className="muted">not estimated: {e.error}</span></td>{actions()}</tr>
                  ) : xs.map(({ t, j }, i) => {
                    const g = signVerdict(t);
                    return (
                      <tr key={j}>
                        {i === 0 && <th scope="row" className="num" rowSpan={xs.length}>{e.id}{e.cleared ? <><br /><span className="muted">hidden</span></> : null}</th>}
                        <td>{i === 0 ? head : null}<span className="cj-term">{e.names?.[j]}</span></td>
                        <td className="num">{t.sign === "0" ? "none" : t.sign === "+" ? "+" : "−"}</td>
                        <td className="num">{fn(t.b)}</td>
                        <td className="num">{fp(t.pH)}</td>
                        <td className="num cj-bh">{fp(e.bh?.[j])}</td>
                        {adj && <td className="num">{fp(adj.adjusted[String(e.id)]?.[j] ?? null)}</td>}
                        <td>{g.match === null ? "—" : g.match ? "as expected" : "opposite"}</td>
                        {i === 0 ? actions(xs.length) : null}
                      </tr>
                    );
                  })}
                </tbody>
              );
            })}
          </table>
        </div>
      )}
      <ReviewSince ask={props.review} />
    </section>
  );
}

/** The co-author review sheet (anora.analysis.review): what was added to the log and the match verdicts since a
 * git commit, ORIG_HEAD after a pull. */
function ReviewSince(props: { ask?: number }) {
  const [ref, setRef] = useState("ORIG_HEAD");
  const box = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (!props.ask || props.ask <= reviewActed || !box.current) return;
    reviewActed = props.ask;
    box.current.open = true;
    box.current.scrollIntoView({ block: "start" });
  }, [props.ask]);
  const [md, setMd] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function show() {
    setBusy(true);
    setError(null);
    try {
      setMd((await api.review(ref.trim())).md);
    } catch (e) {
      setMd(null);
      setError(capitalise((e as Error).message));
    } finally {
      setBusy(false);
    }
  }
  return (
    <details ref={box} className="cj-more cj-review">
      <summary>What co-authors added since a commit</summary>
      <form className="cj-form cj-review-form" onSubmit={(e) => { e.preventDefault(); if (!busy && ref.trim()) void show(); }}>
        <div className="field">
          <label htmlFor="cj-review-ref">Since the commit</label>
          <input id="cj-review-ref" type="text" value={ref} onChange={(e) => setRef(e.target.value)} spellCheck={false}
            aria-describedby="cj-review-note" />
        </div>
        <p id="cj-review-note" className="note">ORIG_HEAD is where this project was before the last pull; a hash, a branch or
          HEAD~3 work too. The sheet lists every log line and match verdict added since, by author, and says if a line was
          rewritten.</p>
        <button type="submit" className="btn btn-small cj-review-show" disabled={busy || !ref.trim()}>{busy ? "Reading…" : "Show"}</button>
      </form>
      {error && <Failure text={error} />}
      {md && <div className="paper-out cj-review-out"><Markdown text={md} /></div>}
    </details>
  );
}

/** The hash chain's state, and what an intact chain does not prove (docs/VISION.md, "Tensions"). */
function Chain({ chain, announce }: { chain: Analyses["chain"]; announce: (t: string) => void }) {
  if (!chain) return null;
  if (chain.ok === null) {
    return <p className="note cj-chain">This log has no hash chain: it was written before 3 December 2026 (format v1).
      <code>anora log upgrade</code> adds one, keeping the original beside it.</p>;
  }
  if (!chain.ok) {
    return <p className="cj-refused cj-chain" role="status"><span className="ref-label">The log's hash chain is broken:</span>{" "}
      {chain.report[0]}. Run <code>anora log verify</code> for the details.</p>;
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(chain!.last ?? "");
      announce("The last hash is copied.");
      toast("Last hash copied", true);
    } catch {
      toast("The clipboard is not available here: select the hash and copy it", false);
    }
  }
  return (
    <p className="note cj-chain">Hash chain intact. Its last hash, <code className="cj-hash" title={chain.last ?? ""}>{chain.last?.slice(0, 16)}…</code>{" "}
      <button type="button" className="link" onClick={() => void copy()}>copy</button>, proves nothing until it is recorded
      outside this computer (a commit, an e-mail, a registry); <code>anora log verify --anchor</code> then checks the log against it.</p>
  );
}
