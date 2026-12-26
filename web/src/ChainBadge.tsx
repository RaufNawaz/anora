// The chain badge in the header's .actions (PLAN_1_0 0.4, "The paper anchors its log"): the analysis log's length and
// whether its hash has been recorded outside this machine. Opened, it offers "Commit and record" (a git commit of
// analyses/log.jsonl alone, refused in one sentence when the project is not in a git repository) and a mailto: link to
// nobody, its subject and body naming the hash, sent by her own mail program. Each is an appended `anchored` event
// (src/anora/analysis/anchor.py, POST /api/paper/anchor). Only the hash leaves, and only by her hand.
import { useEffect, useRef, useState } from "react";
import { Link as ChainIcon } from "lucide-react";
import { capitalise, plural } from "./format";
import { anchorApi, type Anchor, type AnchorState } from "./paperApi";
import "./outputs.css";

/** "anchored to line 15 in commit 1a2b3c4" or "… in an e-mail draft". */
function anchoredText(a: Anchor): string {
  return `anchored to line ${a.lines} ${a.how === "git" ? `in commit ${(a.commit ?? "").slice(0, 7)}` : "in an e-mail draft"} on ${a.ts.slice(0, 10)}`;
}

/** rev: anything that changes when the log may have (the number of tests): the badge reads the log again. */
export default function ChainBadge(props: { rev: number; announce: (t: string) => void }) {
  const [st, setSt] = useState<AnchorState | null>(null);
  const [said, setSaid] = useState<{ text: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDetailsElement>(null);

  const read = () => anchorApi.state().then(setSt).catch(() => setSt(null));   // a frame folder: no log, no badge
  useEffect(() => { void read(); }, [props.rev]);

  if (!st || !st.lines || !st.last) return null;
  const a = st.anchors.at(-1) ?? null;
  // An anchor covers the lines up to the one it recorded; the event and anything logged after it come later.
  const since = a ? st.lines - a.line : 0;
  const short = a ? (since > 0 ? `anchored · ${since} since` : "anchored") : "not anchored";

  async function record(how: "git" | "mail") {
    setBusy(true);
    setSaid(null);
    try {
      const r = await anchorApi.record(how);
      setSt(r.state);
      const text = how === "git"
        ? `Recorded: the log's ${r.event.lines} lines committed in ${(r.event.commit ?? "").slice(0, 7)}, and the anchor appended at line ${r.state.lines}.`
        : `Recorded: an e-mail draft with the hash was opened (whether it is sent is not recorded), and the anchor appended at line ${r.state.lines}.`;
      setSaid({ text, ok: true });
      props.announce(text);
    } catch (e) {
      const text = capitalise((e as Error).message);
      setSaid({ text, ok: false });
      props.announce(text);
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="chain-badge" ref={box} onToggle={() => { if (box.current?.open) void read(); }}>
      <summary className={`btn chain-summary${a ? " chain-anchored" : ""}`}
        aria-label={`The analysis log: ${plural(st.lines, "line")}, ${a ? anchoredText(a) : "not anchored"}`}>
        <ChainIcon size={15} aria-hidden="true" />
        <span className="chain-text"><span className="num">{st.lines}</span> lines · {short}</span>
      </summary>
      <div className="chain-panel" role="group" aria-label="Anchor the analysis log">
        <p>The log has {plural(st.lines, "line")}; its last hash is <code className="chain-hash">{st.last}</code></p>
        <p className="note">{a ? <>Latest: the hash of line {a.lines}, <code className="seal-soft chain-anchor">{a.anchor.slice(0, 12)}…</code>,
          {" "}{anchoredText(a).replace(/^anchored to line \d+ /, "")} (the anchor is log line {a.line}{since > 0 ? `; ${plural(since, "line")} since` : ""}).</>
          : "Not anchored yet."} Recording the hash outside this machine lets anyone check later that no line up to it was
          rewritten: <code>anora log verify --anchor HASH</code>.</p>
        <div className="chain-actions">
          <button type="button" className="btn btn-small chain-commit" disabled={busy} onClick={() => void record("git")}
            title={st.git ? "Commit analyses/log.jsonl alone, then record the commit in the log" : "The project is not in a git repository"}>
            Commit and record</button>
          {st.mailto && (
            <a className="btn btn-small chain-mail" href={st.mailto} onClick={() => void record("mail")}
              aria-label="Put the hash in an e-mail, to whom you choose, from your own mail program">E-mail the hash</a>
          )}
        </div>
        {said && <p className={`note chain-said${said.ok ? "" : " chain-refused"}`} role="status">{said.text}</p>}
      </div>
    </details>
  );
}
