// Finished background work (an import, a run of the code in Stata, R or Python), said for a moment
// at the foot of the map. Visual only: the same words go through the app's live region (announce(), below).
import { useEffect, useState } from "react";
import { CircleCheck, TriangleExclamationPoint } from "lucide-react";

type Toast = { id: number; text: string; ok: boolean };

const SHOWN_MS = 4000;
let next = 1;
const listeners = new Set<(t: Toast) => void>();

/** Show `text` for a few seconds; `ok` false marks it as needing a look. The toast is hidden from screen readers:
 * `said`, when given, is announced (announce(), below) for them. */
export function toast(text: string, ok = true, said?: string) {
  if (said !== undefined) announce(said);
  const t = { id: next++, text, ok };
  for (const l of listeners) l(t);
}

let sayTo: ((text: string) => void) | null = null;
/** What was said before the region mounted (the last of it), said once it does. */
let waiting: string | null = null;

/** Say something through the page's polite live region (cleared first, so a repeated message is said again).
 * Module-level, so saying something re-renders the region and not the app. */
export function announce(text: string) {
  if (sayTo) sayTo(text);
  else waiting = text;
}

/** The polite live region announce() writes to (one, in App). */
export function LiveRegion() {
  const [said, setSaid] = useState("");
  useEffect(() => {
    let t: number | undefined;
    sayTo = (text) => {
      window.clearTimeout(t);
      setSaid("");
      t = window.setTimeout(() => setSaid(text), 60);
    };
    if (waiting !== null) {
      sayTo(waiting);
      waiting = null;
    }
    return () => {
      window.clearTimeout(t);
      sayTo = null;
    };
  }, []);
  return <p className="visually-hidden" role="status" aria-live="polite" aria-atomic="true">{said}</p>;
}

/** Where toast() messages show: the last three, each for SHOWN_MS. */
export default function Toasts() {
  const [list, setList] = useState<Toast[]>([]);
  useEffect(() => {
    const add = (t: Toast) => {
      setList((l) => [...l.slice(-2), t]);
      window.setTimeout(() => setList((l) => l.filter((x) => x.id !== t.id)), SHOWN_MS);
    };
    listeners.add(add);
    return () => {
      listeners.delete(add);
    };
  }, []);
  return (
    <div className="toasts" aria-hidden="true">
      {list.map((t) => (
        <div key={t.id} className="toast">
          {t.ok ? <CircleCheck size={16} /> : <TriangleExclamationPoint size={16} />}
          {t.text}
        </div>
      ))}
    </div>
  );
}
