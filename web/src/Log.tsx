// The analysis log (the Shrines viewer's cjLog, viewer_index.html 6873-6950): every test in the
// order it was run, one row per explanatory variable, with its expected sign, its headline p and its
// Benjamini-Hochberg-adjusted p. Hiding a test takes it off this list only: it stays in the log and
// in the adjustment's family, and the list says how many are hidden.
import { useState } from "react";
import { api, type Analyses, type Variables } from "./api";
import { count, plural } from "./format";
import { Failure } from "./Panels";
import { fn, fp, signVerdict } from "./ResultCard";

export default function Log(props: {
  log: Analyses;
  vars: Variables | null;
  announce: (t: string) => void;
  onOpen: (id: number) => void;
  onChanged: () => void;
}) {
  const { log } = props;
  const [showHidden, setShowHidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const unitName = (k: string) => props.vars?.units.find((u) => u.key === k)?.name ?? k;
  const rows = log.entries.filter((e) => showHidden || !e.cleared);

  async function toggle(id: number, hidden: boolean) {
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
        <span className="cj-m">{plural(log.m, "distinct hypothesis", "distinct hypotheses")}</span> in the Benjamini–Hochberg family, which every
        adjusted p below is computed over. The log is the project's analyses/log.jsonl.</p>
      {error && <Failure text={error} />}
      {log.hidden > 0 && (
        <label className="choice cj-show-hidden"><input type="checkbox" checked={showHidden} onChange={(e) => setShowHidden(e.target.checked)} /> Show
          hidden tests</label>
      )}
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
                    <span className="tag">{e.spec.model === "poisson" ? "Poisson" : "OLS"}</span><span className="tag">{e.ts.slice(0, 10)}</span></span>
                </>
              );
              const actions = (rowSpan?: number) => (
                <td className="cj-log-actions" rowSpan={rowSpan}>
                  <button type="button" className="link" onClick={() => props.onOpen(e.id)}>Open<span className="visually-hidden"> test #{e.id}</span></button>
                  <button type="button" className="link" onClick={() => void toggle(e.id, !e.cleared)}>
                    {e.cleared ? "Show" : "Hide"}<span className="visually-hidden"> test #{e.id}</span></button>
                </td>
              );
              return (
                <tbody key={e.id} className={e.cleared ? "cj-cleared" : undefined}>
                  {e.error ? (
                    <tr><th scope="row" className="num">{e.id}</th><td colSpan={6}>{head}<span className="muted">not estimated: {e.error}</span></td>{actions()}</tr>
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
    </section>
  );
}
