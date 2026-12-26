// Referee rounds (src/anora/analysis/rounds.py, served by src/anora/server/rounds_routes.py): open a round of
// review, write down each request, link the logged tests that answer it (with a note), close the round, and read
// or download the response table. Every change is an event in the analysis log's hash chain; the server words
// and numbers everything.
import { useEffect, useRef, useState } from "react";
import { Download, Eye, Plus } from "lucide-react";
import { apiUrl, api, type Analyses, type Round, type RoundRequest, type Rounds as RoundsData, type TestId } from "./api";
import { capitalise, plural } from "./format";
import { Failure, Skeleton } from "./Panels";
import { Markdown } from "./Paper";
import "./outputs.css";

/** The referee rounds view (GET /api/rounds): open a round, add requests, answer them, close it, and the report. */
export default function RoundsView(props: { log: Analyses; announce: (t: string) => void }) {
  const [data, setData] = useState<RoundsData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);

  async function load() {
    setError(null);
    try {
      const d = await api.rounds();
      if (alive.current) setData(d);
    } catch (e) {
      if (alive.current) setError(capitalise((e as Error).message));
    }
  }
  useEffect(() => { void load(); }, [props.log.n]);

  async function act(f: () => Promise<string>) {
    setBusy(true);
    setFailed(null);
    try {
      const said = await f();
      await load();
      props.announce(said);
    } catch (e) {
      const m = capitalise((e as Error).message);
      setFailed(m);
      props.announce(m);
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  if (error) return <Failure text={`The rounds could not be read: ${error}`} onRetry={() => void load()} />;
  if (!data) return <Skeleton rows={3} />;
  const open = data.rounds.find((r) => r.id === data.open) ?? null;

  return (
    <div className="paper rounds cj-form">
      <p className="note">A round of review: write down each request, run the tests it asks for, and link them to it. Every
        test run while a round is open belongs to it; the response table adjusts p within the round and across all tests.</p>

      {open ? (
        <section className="paper-part" aria-labelledby="round-open">
          <h3 id="round-open">{open.id}: {open.title} <span className="tag tag-accent">open</span></h3>
          <p className="note">Opened {open.opened} by {open.by}; {plural(open.tests.length, "test")} run since.</p>
          <div className="field"><label htmlFor="round-request">A request</label>
            <textarea id="round-request" rows={2} value={text} onChange={(e) => setText(e.target.value)} /></div>
          <div className="cj-actions" role="group" aria-label="Round actions">
            <button type="button" className="btn btn-small round-add" disabled={!text.trim() || busy} onClick={() => void act(async () => {
              const ev = await api.addRequest(text);
              setText("");
              return `Request ${ev.request} recorded.`;
            })}><Plus size={14} aria-hidden="true" /> Record the request</button>
            <button type="button" className="btn btn-small round-close" disabled={busy}
              onClick={() => void act(async () => { await api.closeRound(); return `Round ${open.id} closed.`; })}>Close the round</button>
          </div>
        </section>
      ) : (
        <section className="paper-part" aria-labelledby="round-new">
          <h3 id="round-new">Open a round</h3>
          <div className="field"><label htmlFor="round-title">Its name</label>
            <input id="round-title" type="text" placeholder="Referee 2, first round" value={title} onChange={(e) => setTitle(e.target.value)} /></div>
          <div className="cj-actions">
            <button type="button" className="btn btn-small btn-primary round-open" disabled={!title.trim() || busy} onClick={() => void act(async () => {
              const ev = await api.openRound(title);
              setTitle("");
              return `Round ${ev.round} opened.`;
            })}>Open the round</button>
          </div>
        </section>
      )}
      {failed && <p className="cj-refused"><span className="ref-label">Not done:</span> {failed}</p>}

      {[...data.rounds].reverse().map((r) => <RoundPart key={r.id} round={r} log={props.log} busy={busy} act={act} />)}
      {data.rounds.length > 0 && <Report version={`${props.log.n}-${JSON.stringify(data).length}`} />}
    </div>
  );
}

function RoundPart(props: { round: Round; log: Analyses; busy: boolean; act: (f: () => Promise<string>) => Promise<void> }) {
  const r = props.round;
  return (
    <section className="paper-part round" aria-labelledby={`round-${r.id}`}>
      <h3 id={`round-${r.id}`}>{r.id}: {r.title} <span className="count num">{r.requests.length}</span></h3>
      <p className="note">{r.closed ? `Closed ${r.closed}.` : "Open."} {plural(r.tests.length, "test")} run during it.</p>
      {!r.requests.length && <p className="note">No request recorded.</p>}
      <ul className="paper-tests round-requests" aria-label={`Requests of ${r.id}`}>
        {r.requests.map((q) => <Request key={q.id} q={q} log={props.log} busy={props.busy} act={props.act} />)}
      </ul>
    </section>
  );
}

/** One request: its answer, linked tests and a note (POST /api/rounds/requests/{id}/answer). */
function Request(props: { q: RoundRequest; log: Analyses; busy: boolean; act: (f: () => Promise<string>) => Promise<void> }) {
  const { q } = props;
  const [picking, setPicking] = useState(false);
  const [picked, setPicked] = useState<TestId[]>([]);
  const [note, setNote] = useState("");
  const linked = q.answers.flatMap((a) => a.tests);
  const notes = q.answers.map((a) => a.note).filter(Boolean);
  return (
    <li className="plan-test round-request">
      <span className="paper-test-id num">{q.id}</span>
      <span className="paper-test-text">{q.text}
        <span className="note"> {linked.length ? `Answered by ${linked.map((t) => `#${t}`).join(", ")}` : notes.length ? "Answered by a note" : "Not answered yet"}
          {notes.length ? `: ${notes.join(" ")}` : ""}</span></span>
      <button type="button" className="link round-answer" aria-expanded={picking} onClick={() => setPicking(!picking)}>
        Answer<span className="visually-hidden"> request {q.id}</span></button>
      {picking && (
        <div className="round-pick">
          <fieldset className="paper-options">
            <legend className="note">The tests that answer it</legend>
            {props.log.entries.map((e) => (
              <label key={String(e.id)} className="choice">
                <input type="checkbox" value={String(e.id)} checked={picked.includes(e.id)}
                  onChange={(ev) => setPicked((p) => (ev.target.checked ? [...p, e.id] : p.filter((x) => x !== e.id)))} />
                <span className="num">#{e.id}</span> {e.statement ?? ""}{e.round ? ` (${e.round})` : ""}
              </label>
            ))}
          </fieldset>
          <div className="field"><label htmlFor={`note-${q.id}`}>Note (optional)</label>
            <textarea id={`note-${q.id}`} rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></div>
          <button type="button" className="btn btn-small round-save" disabled={props.busy || (!picked.length && !note.trim())}
            onClick={() => void props.act(async () => {
              await api.answerRequest(q.id, picked, note);
              setPicking(false);
              setPicked([]);
              setNote("");
              return `Request ${q.id} answered.`;
            })}>Record the answer</button>
        </div>
      )}
    </li>
  );
}

/** The response table, fetched when first shown (GET /api/rounds/report?format=md). */
function Report(props: { version: string }) {
  const [shown, setShown] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!shown) return;
    let stale = false;
    setText(null);
    setError(null);
    api.roundsReport("md").then((t) => !stale && setText(t)).catch((e) => !stale && setError(capitalise((e as Error).message)));
    return () => { stale = true; };
  }, [shown, props.version]);
  return (
    <section className="paper-part" aria-labelledby="rounds-report">
      <h3 id="rounds-report">Response table</h3>
      <div className="cj-actions" role="group" aria-label="Response table">
        <button type="button" className="btn btn-small rounds-preview" aria-pressed={shown} onClick={() => setShown(!shown)}>
          <Eye size={14} aria-hidden="true" /> Preview</button>
        <a className="btn btn-small" download="rounds_report.md" href={apiUrl("/api/rounds/report?format=md")}><Download size={14} aria-hidden="true" /> Markdown</a>
        <a className="btn btn-small" download="rounds_report.tex" href={apiUrl("/api/rounds/report?format=tex")}><Download size={14} aria-hidden="true" /> LaTeX</a>
      </div>
      {shown && (
        <div className="paper-out" aria-live="polite" aria-busy={text === null && !error}>
          {error ? <Failure text={error} /> : text === null ? <Skeleton rows={3} /> : <Markdown text={text} />}
        </div>
      )}
    </section>
  );
}
