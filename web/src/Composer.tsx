// The table composer (PLAN_1_0 0.4): rename, reorder and leave out the rows of the results table. Each change is
// written to the project's paper/labels.toml at once (PUT /api/paper/labels, paperApi.ts), so the table's live preview,
// every export and `anora paper table` use the same labels. Only the words change: every number stays the logged one,
// and an explanatory variable's row cannot be left out.
import { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";
import { capitalise } from "./format";
import { mergeOrder } from "./order";
import { Failure, Skeleton } from "./Panels";
import { paperApi, type Labels, type LabelsBody, type LabelTerm } from "./paperApi";

export default function Composer(props: { ids: string; onSaved: () => void; announce: (t: string) => void }) {
  const [data, setData] = useState<Labels | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  // Only the answer to the latest request is shown: a read for newly ticked tests that answers after a save would
  // otherwise put the old rows back.
  const seq = useRef(0);

  useEffect(() => {
    const mine = ++seq.current;
    setError(null);
    paperApi.labels(props.ids).then((r) => mine === seq.current && setData(r))
      .catch((e) => mine === seq.current && setError(capitalise((e as Error).message)));
  }, [props.ids, attempt]);

  if (error && !data) return <Failure text={error} onRetry={() => setAttempt((n) => n + 1)} />;
  if (!data) return <Skeleton rows={2} />;
  const body = (): LabelsBody => ({ labels: data.labels, order: data.order, omit: data.omit });

  /** Show the change at once (terms as they will read), then write it; the server's answer replaces it. */
  async function save(next: LabelsBody, terms: LabelTerm[], said: string) {
    const mine = ++seq.current;
    const before = data!;
    setError(null);
    setData({ ...before, ...next, terms });
    try {
      const r = await paperApi.saveLabels(props.ids, next);
      if (mine === seq.current) setData(r);
      props.onSaved();
      props.announce(said);
    } catch (e) {
      if (mine === seq.current) setData(before);     // the change was not written: the rows as they were
      setError(capitalise((e as Error).message));
    }
  }

  function rename(term: string, name: string, text: string) {
    const was = data!.labels[term] ?? "";
    const now = text.trim();
    if (now === was) return;
    const labels = { ...data!.labels };
    if (now) labels[term] = now;
    else delete labels[term];
    void save({ ...body(), labels }, data!.terms.map((t) => (t.term === term ? { ...t, label: now || null } : t)),
      now ? `${name} is labelled “${now}” in the table.` : `${name} has its own name again.`);
  }

  function move(i: number, by: -1 | 1) {
    const terms = [...data!.terms];
    const [t] = terms.splice(i, 1);
    terms.splice(i + by, 0, t!);
    void save({ ...body(), order: mergeOrder(data!.order, terms.map((x) => x.term)) }, terms, `${t!.label ?? t!.name} moved ${by < 0 ? "up" : "down"}.`);
  }

  function show(term: string, name: string, on: boolean) {
    const omit = on ? data!.omit.filter((x) => x !== term) : [...data!.omit, term];
    void save({ ...body(), omit }, data!.terms.map((t) => (t.term === term ? { ...t, shown: on } : t)),
      on ? `${name} is in the table again.` : `${name} is left out of the table, and its note says so.`);
  }

  const n = data.terms.length;
  return (
    <div className="composer">
      <p className="note">Rows of the table. A label changes only the words: every number stays the logged one. Saved in
        the project as <code>{data.path}</code>, which can also be edited by hand.</p>
      {error && <Failure text={error} />}
      <ol className="composer-rows" aria-label="Rows of the results table">
        {data.terms.map((t, i) => {
          const name = t.label ?? t.name;
          return (
            <li key={t.term} className="composer-row" data-term={t.term}>
              <input key={`${t.term}:${t.label ?? ""}`} className="composer-label" defaultValue={t.label ?? ""} placeholder={t.name}
                aria-label={`Label for ${t.name} in the table`} spellCheck={false}
                onBlur={(ev) => rename(t.term, t.name, ev.currentTarget.value)}
                onKeyDown={(ev) => { if (ev.key === "Enter") ev.currentTarget.blur(); }} />
              <button type="button" className="btn btn-small composer-move" disabled={i === 0} aria-label={`Move ${name} up`}
                onClick={() => move(i, -1)}><ArrowUp size={14} aria-hidden="true" /></button>
              <button type="button" className="btn btn-small composer-move" disabled={i === n - 1} aria-label={`Move ${name} down`}
                onClick={() => move(i, 1)}><ArrowDown size={14} aria-hidden="true" /></button>
              <label className="choice composer-shown" title={t.role === "x" ? "An explanatory variable is the hypothesis: its row stays" : undefined}>
                <input type="checkbox" checked={t.shown} disabled={t.role === "x"} onChange={(ev) => show(t.term, name, ev.target.checked)} />
                {" "}{t.role === "x" ? "Hypothesis" : "In the table"}
              </label>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
