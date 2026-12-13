// The rest of a result card that is not a check: the server's warnings on the test as it words them, the
// correlations logged with it, its data as CSV, and the same test re-run at every unit. ResultCard.tsx places these
// and the checks in results/spatial, regression, diagnostics, refits and plots.
//
// Wiring a check: api.ts gets a method (its route) and the answer's interface; an XPart in one of results/*.tsx asks
// on a button press through useRequest(props.e.id) (Panels.tsx), which drops late answers and clears itself when the
// test changes, since ResultCard is not keyed by test and so keeps each Part mounted across tests; ResultCard.tsx
// places the Part in one of its sections, gated by the model (OLS or Poisson) and the SE choice. Every figure is the
// server's (src/anora/analysis); results are worded as associations.
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Download, Info, TriangleExclamationPoint } from "lucide-react";
import { api, pollJob, type Entry, type EveryUnit, type Job, type TestId, type Variables } from "../api";
import { capitalise, count, fn, fp, termName } from "../format";
import { Failure } from "../Panels";
import { toast } from "../Toasts";

/** A request from elsewhere (the command palette) to act on the card shown; `n` makes each new. */
export type CardAction = { kind: "every" | "residual"; n: number };

/** The last request of each kind acted on: a card mounted later must not act on it again. */
const acted: Record<CardAction["kind"], number> = { every: 0, residual: 0 };

export function fresh(a: CardAction | undefined, kind: CardAction["kind"]): boolean {
  if (!a || a.kind !== kind || a.n <= acted[kind]) return false;
  acted[kind] = a.n;
  return true;
}

/** The server's warnings on the test, warnings before notes, each with the term it concerns. */
export function ReadWithCare(props: { e: Entry }) {
  const { e } = props;
  if (!e.flags) return null;
  const nameOf = (key: string) => {
    const j = e.terms.findIndex((t) => t.role === "x" && t.key === key);
    return j >= 0 ? e.names?.[j] ?? key : key;
  };
  const flags = [...e.flags.filter((f) => f.severity === "warning"), ...e.flags.filter((f) => f.severity !== "warning")];
  return (
    <div className="cj-care" role="group" aria-labelledby="cj-care-title">
      <h4 id="cj-care-title">Read with care</h4>
      {flags.length ? (
        <ul className="cj-flags">
          {flags.map((f, i) => (
            <li key={`${f.term}-${f.key}-${i}`} className={`cj-flag cj-flag-${f.severity}`} style={{ "--i": i } as CSSProperties}>
              {f.severity === "warning"
                ? <TriangleExclamationPoint size={15} aria-hidden="true" className="cj-flag-icon" />
                : <Info size={15} aria-hidden="true" className="cj-flag-icon" />}
              <span><span className="cj-flag-kind">{f.severity === "warning" ? "Warning" : "Note"}, {nameOf(f.term)}:</span> {f.text}</span>
            </li>
          ))}
        </ul>
      ) : <p className="note">No warning on this test from the checks Anora makes; the caveats below still apply.</p>}
    </div>
  );
}

/** Each term's Pearson and Spearman correlation with the outcome, as logged with the test (no request). */
export function Correlations(props: { e: Entry }) {
  const { e } = props;
  if (!e.corr?.length) return null;
  return (
    <section aria-labelledby="cj-corr-title">
      <h3 id="cj-corr-title">Correlations with the outcome</h3>
      <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="Correlations with the outcome">
        <table className="cj-table cj-corr">
          <thead>
            <tr><th scope="col">Term</th><th scope="col" className="num">Pearson r</th><th scope="col" className="num">p</th>
              <th scope="col" className="num">Spearman ρ</th><th scope="col" className="num">p</th></tr>
          </thead>
          <tbody>
            {e.corr.map((c) => (
              <tr key={`${c.key}-${c.tf}`}><th scope="row">{c.name}</th><td className="num">{fn(c.r)}</td><td className="num">{fp(c.pr)}</td>
                <td className="num">{fn(c.rho)}</td><td className="num">{fp(c.ps)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      {e.corr_note && <p className="note cj-table-note">{e.corr_note}</p>}
    </section>
  );
}

/** A link to the test's data at its unit (GET /api/analyses/{id}/data.csv); none for a stale test. */
export function DataDownload(props: { e: Entry }) {
  if (props.e.stale) return null;
  return (
    <a className="btn btn-small cj-data-csv" href={`/api/analyses/${props.e.id}/data.csv`} download>
      <Download size={14} aria-hidden="true" /> Download the data (CSV)</a>
  );
}

/** Kept while the page is open: a result card unmounts when another test is opened. */
const everyDone = new Map<TestId, EveryUnit>();

/** The test re-run at each unit as a background job (POST /api/analyses/{id}/every-unit), each run logged. */
export function EveryUnitSection(props: {
  e: Entry;
  vars: Variables;
  action?: CardAction;
  announce: (t: string) => void;
  onChanged: () => void;
  onOpen: (id: TestId) => void;
}) {
  const { e, vars } = props;
  const [result, setResult] = useState<EveryUnit | null>(everyDone.get(e.id) ?? null);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  // False once unmounted: pollJob stops asking and no state is set on a card no longer shown.
  const alive = useRef(true);
  useEffect(() => () => {
    alive.current = false;
  }, []);
  const busy = job !== null;
  const label = (k: string) => vars.variables.find((x) => x.key === k)?.label ?? k;
  const pois = e.spec.model === "poisson";

  async function run() {
    setError(null);
    try {
      const { job: id } = await api.everyUnit(e.id);
      props.announce(`Running test #${e.id} at every unit.`);
      const done = await pollJob(id, (j) => alive.current && setJob(j), () => !alive.current);
      if (!done) return;
      setJob(null);
      if (done.state === "failed") {
        setError(done.error ?? "the runs failed");
        return;
      }
      const r = done.result as EveryUnit;
      everyDone.set(e.id, r);
      setResult(r);
      const said = `Test #${e.id} at every unit: ${r.ids.length} re-run${r.ids.length === 1 ? "" : "s"} logged`;
      props.announce(`${said}.`);
      toast(said);
      props.onChanged();
    } catch (err) {
      setJob(null);
      setError((err as Error).message);
    }
  }
  useEffect(() => {
    if (fresh(props.action, "every") && !busy) void run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.action]);

  const xs = e.terms.filter((t) => t.role === "x");
  return (
    <section className="cj-every" aria-labelledby="cj-every-title">
      <h3 id="cj-every-title">The same test at every unit</h3>
      <p className="note">Runs this specification at each unit where its variables exist; each run is logged as a re-run of
        test #{e.id} and counted in the Benjamini–Hochberg family.</p>
      <div className="cj-run-head">
        <button type="button" className="btn btn-small cj-every-run" disabled={busy} onClick={() => void run()}>
          {busy ? "Running at every unit…" : result ? "Run at every unit again" : "Run at every unit"}</button>
        <span className="cj-run-state" role="status" aria-live="polite">
          {busy ? (job!.state === "queued" ? `queued${job!.ahead ? `, ${job!.ahead} ahead` : ""}` : `${job!.seconds ?? 0} s`) : ""}
        </span>
      </div>
      {busy && <div className="progress" aria-hidden="true" />}
      {error && <Failure text={capitalise(error)} />}
      {result && !busy && (
        <div className="cj-every-result">
          <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="The test at every unit">
            <table className="cj-table cj-every-table">
              <thead>
                <tr>
                  <th scope="col">Unit</th><th scope="col" className="num">n</th>
                  {xs.map((t) => <th key={`${t.key}-${t.tf}`} scope="col" className="num">{termName(label(t.key ?? ""), t.tf)}<br /><span className="muted">coef., headline p</span></th>)}
                  <th scope="col" className="num">{pois ? "Pseudo-R²" : "R²"}</th>
                  <th scope="col" className="num">Moran's I</th>
                </tr>
              </thead>
              <tbody>
                {result.rows.map((r, i) => (
                  <tr key={r.unit} className={r.as_tested ? "cj-as-tested" : undefined} style={{ "--i": i } as CSSProperties}>
                    <th scope="row">
                      {capitalise(r.name)}
                      {r.as_tested
                        ? <> <span className="tag tag-accent">as tested</span></>
                        : r.id !== null && <><br /><button type="button" className="link" onClick={() => props.onOpen(r.id!)}>
                          Open test #{r.id}</button></>}
                    </th>
                    {r.skipped || r.error ? (
                      <td colSpan={xs.length + 3} className="cj-skipped">{r.skipped ? `Skipped: ${r.skipped}` : `Not estimated: ${r.error}`}</td>
                    ) : (
                      <>
                        <td className="num">{count(r.n ?? 0)}</td>
                        {xs.map((t, j) => {
                          const tr = r.terms?.find((x) => x.key === t.key) ?? r.terms?.[j];
                          return <td key={j} className="num">{fn(tr?.b ?? null)}<br /><span className="muted">{r.few ? "no p" : `p ${fp(tr?.p ?? null)}`}</span></td>;
                        })}
                        <td className="num">{fn(r.fit ?? null)}</td>
                        <td className="num">{r.moran ? <>{fn(r.moran.I)}<br /><span className="muted">p {fp(r.moran.p)}</span></> : "—"}</td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="note cj-table-note">{result.note}</p>
        </div>
      )}
    </section>
  );
}
