// The optional AI (docs/SPEC_WORKBENCH.md, section 7 D; src/anora/ai): off until the researcher connects one with
// their own key. The panel shows the one sentence of what is sent to the provider (first use and every change of
// provider), the conversation with, under each step, what the AI asked to do and what was sent back, the grant it
// waits on, and the lasting grants with a switch each. The server does the work; the page keeps no key.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { aiApi, type AiCall, type AiPending, type AiScope, type AiState } from "./aiApi";
import { capitalise } from "./format";
import { waitingText } from "./resumeApi";
import { Failure, Sheet, SheetHead, Skeleton } from "./Panels";
import "./ai.css";
import { Lead } from "./Why";

/** How often the panel asks again while the AI is answering. */
const POLL_MS = 700;
/** Characters of a tool's answer shown under a step (the whole of it went to the provider). */
const SHOWN = 4000;

const SCOPE_TEXT: Record<AiScope, string> = { once: "Allow once", session: "Allow for this session", always: "Always for this project" };

/** <AiPanel>: connect an AI, the notice, the conversation, its grants (docs/PLAN_WORKBENCH_CONTRACT.md, "D"). */
export function AiPanel(props: {
  onClose: () => void;
  announce: (text: string) => void;
  /** Whether an AI is connected, each time that changes (the rail's dot). */
  onConnected?: (on: boolean) => void;
}) {
  const [s, setS] = useState<AiState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  const title = useRef<HTMLHeadingElement>(null);
  const announce = useRef(props.announce);
  announce.current = props.announce;

  const load = () => {
    setError(null);
    aiApi.state().then(setS).catch((e) => setError((e as Error).message));
  };
  useEffect(load, []);
  useEffect(() => title.current?.focus(), []);
  // While the AI answers, ask again until it stops; then say what it is waiting on, if anything.
  useEffect(() => {
    if (!s?.busy) return;
    const t = window.setTimeout(() => aiApi.state().then((n) => {
      setS(n);
      if (!n.busy) announce.current(n.pending ? `The AI asks to use ${n.pending.tool}. Allow or refuse it in the panel.` : "The AI has answered.");
    }).catch((e) => setError((e as Error).message)), POLL_MS);
    return () => window.clearTimeout(t);
  }, [s]);

  /** Run one change; its answer is the new state, a refusal is shown. */
  async function act(fn: () => Promise<AiState>, said?: string) {
    setError(null);
    setWorking(true);
    try {
      setS(await fn());
      if (said) announce.current(said);
    } catch (e) {
      setError(capitalise((e as Error).message));
    } finally {
      setWorking(false);
    }
  }

  const con = s?.connection ?? null;
  const connected = s ? con !== null : null;
  const onConnected = props.onConnected;
  useEffect(() => {
    if (connected !== null) onConnected?.(connected);
  }, [connected, onConnected]);
  return (
    <Sheet className="ai-sheet" labelledBy="ai-title" busy={!s || working || s.busy}
      head={<SheetHead kicker="Optional, off by default" title="AI" titleId="ai-title" titleRef={title}
        closeLabel="Close the AI panel" onClose={props.onClose} what="AI panel" />}>
      {!s ? (error ? <Failure text={`The AI's state could not be read: ${error}`} onRetry={load} /> : <Skeleton rows={4} />) : (
        <div className="ai-body">
          {error && <Failure text={error} />}
          {!con ? <Connect s={s} working={working} act={act} />
            : <>
              <div className="ai-conn">
                <p><strong>{s.providers.find((p) => p.key === con.provider)?.label}</strong> at <code>{con.base_url}</code>, model <code>{con.model}</code>.
                  {" "}{con.key_from === "keychain" ? `The key is in ${con.keychain}.` : con.key_from === "file" ? `The key is in ai.json in your settings folder${con.keychain ? "" : " (this system has no keychain Anora can use)"}.` : con.key_from === "environment" ? `The key is read from ${con.env}.` : "No key."}</p>
                <div className="cj-actions">
                  <button type="button" className="btn" disabled={working || s.busy} onClick={() => void act(aiApi.disconnect, "The AI is disconnected and its key deleted.")}>Disconnect</button>
                  {s.steps.length > 0 && <button type="button" className="btn" disabled={working || s.busy} onClick={() => void act(aiApi.clear)}>Start again</button>}
                </div>
              </div>
              {!con.noticed ? (
                <div className="ai-notice" role="alert">
                  <p>{con.notice}</p>
                  <button type="button" className="btn btn-primary" disabled={working} onClick={() => void act(aiApi.notice)}>I understand</button>
                </div>
              ) : <Conversation s={s} working={working} act={act} />}
            </>}
          <Grants s={s} working={working} act={act} />
        </div>
      )}
    </Sheet>
  );
}

type Act = (fn: () => Promise<AiState>, said?: string) => Promise<void>;

/** Connect an AI: provider, address, key (sent once, never shown again), model (typed, or listed by the provider). */
function Connect(props: { s: AiState; working: boolean; act: Act }) {
  const [provider, setProvider] = useState(props.s.providers[0]?.key ?? "anthropic");
  const [url, setUrl] = useState("");
  const [key, setKey] = useState("");
  const [model, setModel] = useState("");
  const p = props.s.providers.find((x) => x.key === provider);
  function submit(e: FormEvent) {
    e.preventDefault();
    const k = key.trim() || null;
    setKey("");                                     // the page does not keep it
    void props.act(() => aiApi.connect({ provider, model, base_url: url.trim() || null, key: k }), "The AI is connected. Read the notice before the first message.");
  }
  return (
    <form className="ai-form" onSubmit={submit}>
      <Lead why={<>Connect one with your own key; nothing is sent to it without your grant for that kind of
        access.</>}>Anora works fully without an AI.</Lead>
      <label>Provider
        <select value={provider} onChange={(e) => setProvider(e.target.value as typeof provider)}>
          {props.s.providers.map((x) => <option key={x.key} value={x.key}>{x.key === "openai" ? "OpenAI-compatible (OpenAI, other servers, a model on this computer)" : x.label}</option>)}
        </select></label>
      <label>Address <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder={p?.default_url} spellCheck={false} /></label>
      <label>Key <input type="password" value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" spellCheck={false}
        placeholder={`blank: read ${p?.env ?? "the environment"}, or none for a local model`} /></label>
      <label>Model <input value={model} onChange={(e) => setModel(e.target.value)} required spellCheck={false}
        placeholder="as the provider names it" /></label>
      <p className="note">The key is kept in {props.s.keychain ?? "ai.json in your own settings folder (this system has no keychain Anora can use)"}, outside every project, and never shown again.</p>
      <div className="cj-actions"><button type="submit" className="btn btn-primary" disabled={props.working || !model.trim()}>Connect</button></div>
    </form>
  );
}

/** The conversation, the request waiting on the researcher, and the box for the next message. */
function Conversation(props: { s: AiState; working: boolean; act: Act }) {
  const [text, setText] = useState("");
  const [models, setModels] = useState<string[] | null>(null);
  const { s } = props;
  const blocked = props.working || s.busy || s.pending !== null;
  function submit(e: FormEvent) {
    e.preventDefault();
    const t = text.trim();
    if (!t) return;
    setText("");
    void props.act(() => aiApi.message(t), "Sent. The AI is answering.");
  }
  return (
    <>
      <ol className="ai-steps" aria-label="The conversation" aria-live="polite">
        {s.steps.map((st, i) => (
          <li key={i} className={`ai-step ai-${st.role}`}>
            {st.text && <p>{st.text}</p>}
            {st.role === "assistant" && st.note && <p className="note">Ended early: {st.note}.</p>}
            {st.role === "assistant" && st.calls.map((c) => <Call key={c.id} c={c} />)}
          </li>
        ))}
      </ol>
      {s.pending && <Ask p={s.pending} working={props.working || s.busy} act={props.act} />}
      {s.waiting && (
        <div className="ai-limit" role="status" aria-live="polite">
          <p>{waitingText({ why: s.waiting.why, wait: s.waiting.wait, status: null, of: s.waiting.of }, s.waiting.wait, s.waiting.try)}</p>
          <button type="button" className="btn btn-small" disabled={props.working} onClick={() => void props.act(aiApi.stop, "Stopped waiting. Resume asks the AI again.")}>Stop</button>
        </div>
      )}
      {s.resumable && (
        <div className="ai-limit">
          <p>The AI's last answer was stopped by a limit. Resume asks it again, from the conversation as it is.</p>
          <button type="button" className="btn btn-small" disabled={props.working} onClick={() => void props.act(aiApi.resume, "Asked again. The AI is answering.")}>Resume</button>
        </div>
      )}
      <form className="ai-send" onSubmit={submit}>
        <label className="visually-hidden" htmlFor="ai-text">Message to the AI</label>
        <textarea id="ai-text" rows={3} value={text} onChange={(e) => setText(e.target.value)} disabled={blocked}
          placeholder={s.pending ? "Answer the AI's request first" : "Ask about the project"} />
        <div className="cj-actions">
          <button type="submit" className="btn btn-primary" disabled={blocked || !text.trim()}>Send</button>
          <button type="button" className="btn" disabled={props.working} onClick={() => aiApi.models().then((r) => setModels(r.models)).catch((e) => setModels([`(${(e as Error).message})`]))}>The provider's models</button>
        </div>
        {models && <p className="note">Models: {models.join(", ") || "none listed"}. Connect again to change the model.</p>}
      </form>
    </>
  );
}

/** One call under a step: what the AI asked to do, and what was sent back to it. */
function Call(props: { c: AiCall }) {
  const { c } = props;
  const state = c.granted === null ? "waiting" : c.granted ? (c.error ? "failed" : "allowed") : "refused";
  return (
    <details className={`ai-call ai-${state}`}>
      <summary>Asked to use <code>{c.tool}</code>{c.kind ? ` (kind ${c.kind})` : ""}: {state}</summary>
      <p className="muted">With</p><pre>{JSON.stringify(c.args ?? {}, null, 1)}</pre>
      {c.sent !== null && <><p className="muted">Sent back</p><pre>{c.sent.length > SHOWN ? `${c.sent.slice(0, SHOWN)}…` : c.sent}</pre></>}
    </details>
  );
}

/** The request the AI waits on: the kind of access, its arguments, for code the file, and the scopes allowed. */
function Ask(props: { p: AiPending; working: boolean; act: Act }) {
  const { p } = props;
  const answer = (c: AiScope | "refuse") => void props.act(() => aiApi.answer(c), c === "refuse" ? "Refused." : "Allowed.");
  return (
    <section className="ai-ask" role="alert" aria-labelledby="ai-ask-title">
      <h3 id="ai-ask-title">The AI asks to use {p.tool}</h3>
      <p>{p.text}{p.dataset ? `; dataset ${p.dataset}` : ""}.</p>
      {p.warning && <p className="ai-warning">{p.warning}</p>}
      <pre>{JSON.stringify(p.args, null, 1)}</pre>
      {p.file && (p.file.error ? <p className="note">{p.file.path}: {p.file.error}</p> : <>
        {p.file.diff ? <><p className="muted">What changes in {p.file.path}</p><pre className="ai-diff">{p.file.diff}</pre></>
          : p.file.diff === "" ? <p className="note">{p.file.path} has not changed since you last saw it.</p> : null}
        {p.file.text !== null && <details open={!p.file.diff}><summary>{p.file.path} as it will run</summary><pre>{p.file.text}</pre></details>}
      </>)}
      <div className="cj-actions">
        {p.scopes.map((sc) => <button key={sc} type="button" className={`btn${sc === "once" ? " btn-primary" : ""}`} disabled={props.working}
          onClick={() => answer(sc)}>{sc === "always" && p.dataset ? `Always for ${p.dataset}` : SCOPE_TEXT[sc]}</button>)}
        <button type="button" className="btn" disabled={props.working} onClick={() => answer("refuse")}>Refuse</button>
      </div>
    </section>
  );
}

/** What is granted beyond one call, with a switch each (turning one off takes it back). */
function Grants(props: { s: AiState; working: boolean; act: Act }) {
  if (!props.s.grants.length) return null;
  return (
    <section className="ai-grants" aria-labelledby="ai-grants-title">
      <h3 id="ai-grants-title">Granted</h3>
      <ul>
        {props.s.grants.map((g) => (
          <li key={`${g.kind}-${g.dataset}`}>
            <button type="button" role="switch" aria-checked="true" className="ai-switch" disabled={props.working}
              onClick={() => void props.act(() => aiApi.revoke(g.kind, g.dataset), "Grant taken back.")}>
              <span className="visually-hidden">Take back</span></button>
            <span>{g.text}{g.dataset ? `: ${g.dataset}` : ""} <span className="muted">({g.scope === "always" ? "always for this project" : "this session"})</span></span>
          </li>
        ))}
      </ul>
    </section>
  );
}
