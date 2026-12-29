// The table composer (PLAN_1_0 0.4): rename, reorder and leave out the rows of the results table. Each change is
// written to the project's paper/labels.toml at once (PUT /api/paper/labels, paperApi.ts), so the table's live preview,
// every export and `anora paper table` use the same labels. Only the words change: every number stays the logged one,
// and an explanatory variable's row cannot be left out. Each save sends the file_sha256 of the version it was made
// from; when the file has changed since (another tab, or an edit by hand: a 409), the file is read again and the
// change is not saved, so the composer never puts back the labels, order or rows left out it had read.
import { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";
import { capitalise } from "./format";
import { mergeOrder } from "./order";
import { Failure, Skeleton } from "./Panels";
import { paperApi, type Labels, type LabelsBody, type LabelTerm } from "./paperApi";

/** Shown when paper/labels.toml changed elsewhere since the composer read it. */
const CHANGED = "The table's labels changed elsewhere (another tab, or paper/labels.toml edited by hand). They have been reloaded; your last change was not saved.";

export default function Composer(props: { ids: string; onSaved: () => void; announce: (t: string) => void }) {
  const [data, setData] = useState<Labels | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  // Only the answer to the latest request is shown: a read for newly ticked tests that answers after a save would
  // otherwise put the old rows back.
  const seq = useRef(0);
  // Requests go one after another, so a save made before the last one answered is sent with the hash that one wrote
  // (shown meanwhile as "pending:<n>", resolved in wrote), and a read answers after the saves before it.
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const wrote = useRef(new Map<string, string | null>());
  const [reloads, setReloads] = useState(0);    // a reload after a conflict resets the label boxes' typed text
  function inTurn<T>(f: () => Promise<T>): Promise<T> {
    const p = queue.current.then(f, f);
    queue.current = p.catch(() => undefined);
    return p;
  }

  useEffect(() => {
    const mine = ++seq.current;
    setError(null);
    inTurn(() => paperApi.labels(props.ids)).then((r) => mine === seq.current && setData(r))
      .catch((e) => mine === seq.current && setError(capitalise((e as Error).message)));
  }, [props.ids, attempt]);

  if (error && !data) return <Failure text={error} onRetry={() => setAttempt((n) => n + 1)} />;
  if (!data) return <Skeleton rows={2} />;
  const body = (): LabelsBody => ({ labels: data.labels, order: data.order, omit: data.omit });

  /** Show the change at once (terms as they will read), then write it over the version it was made from; the
   * server's answer replaces it. */
  async function save(next: LabelsBody, terms: LabelTerm[], said: string) {
    const mine = ++seq.current;
    const before = data!;
    const pending = `pending:${mine}`;
    setError(null);
    setData({ ...before, ...next, terms, file_sha256: pending });
    await inTurn(async () => {
      const from = before.file_sha256;
      const base = from?.startsWith("pending:") ? wrote.current.get(from) : from;
      if (base === undefined) {                     // made from a change that was not saved: not sent either
        const now = await paperApi.labels(props.ids).catch(() => null);
        if (now && mine === seq.current) { setData(now); setReloads((n) => n + 1); }
        return;
      }
      try {
        const r = await paperApi.saveLabels(props.ids, next, base);
        wrote.current.set(pending, r.file_sha256);
        if (mine === seq.current) setData(r);
        props.onSaved();
        props.announce(said);
      } catch (e) {
        const now = await paperApi.labels(props.ids).catch(() => null);
        if (now && now.file_sha256 !== base) {       // a 409: the file changed elsewhere; show it as it is
          // Unless a later request (newly ticked tests, or a change made meanwhile) is queued: it reads the file
          // itself, for the tests ticked now, and this read is for those ticked when the change was made.
          if (mine === seq.current) { setData(now); setReloads((n) => n + 1); }
          setError(CHANGED);
          props.onSaved();
          return;
        }
        if (mine === seq.current) setData(before);   // the change was not written: the rows as they were
        setError(capitalise((e as Error).message));
      }
    });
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
              <input key={`${t.term}:${t.label ?? ""}:${reloads}`} className="composer-label" defaultValue={t.label ?? ""} placeholder={t.name}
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
