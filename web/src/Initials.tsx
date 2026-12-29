// The initials new test ids take (GET and PUT /api/user; Rauf's decision 4): kept on this computer in user.json
// in Anora's settings folder, outside every project, never in the browser. Settings shows the field; the
// conjecture form asks once, before the first test is logged, when the person has never answered. Logged ids
// never change; the sample's ids keep "sample".
import { useId, useState } from "react";
import { api, type User } from "./api";

/** One field and its buttons. A div, not a form: the prompt sits inside the conjecture form, and Enter here saves
 * the initials rather than submitting the test. */
export function InitialsField(props: {
  user: User | null; prompt?: boolean; onDone: (u: User) => void; announce: (t: string) => void;
}) {
  const [text, setText] = useState(props.user?.initials ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const who = props.user?.author ?? "your author name";
  const id = useId();

  async function save(value: string) {
    setBusy(true);
    setError(null);
    try {
      const u = await api.setUser(value);
      props.announce(`New test ids take ${u.initials ?? u.author}-, numbered on from your earlier tests.`);
      props.onDone(u);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={props.prompt ? "initials initials-prompt" : "initials"} role={props.prompt ? "group" : undefined}
      aria-labelledby={`${id}-label`}>
      <label id={`${id}-label`} htmlFor={`${id}-input`}>{props.prompt ? "Before your first test: your initials" : "Initials in new test ids"}</label>
      <p className="note" id={`${id}-note`}>New test ids take them ("{(text || "rn").toLowerCase()}-1"); <code>by</code> on
        each log line stays {who}. Ids already logged never change.{props.prompt ? " Asked once; Settings changes them." : ""}</p>
      <div className="cj-row">
        <input id={`${id}-input`} value={text} maxLength={12} autoComplete="off" spellCheck={false} aria-describedby={`${id}-note`}
          placeholder="such as RN" autoFocus={props.prompt}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              if (text.trim()) void save(text);
            }
          }} />
        <button type="button" className="btn btn-primary btn-small" disabled={busy || !text.trim()} onClick={() => void save(text)}>
          {props.prompt ? "Save and record the test" : "Save"}</button>
        <button type="button" className="btn btn-small" disabled={busy} onClick={() => void save("")}>
          {props.prompt ? `No initials: use ${who}` : "None"}</button>
      </div>
      {error && <p className="cj-refused" role="alert">{error}</p>}
    </div>
  );
}
