// Finished background work (an import, a run of the code in Stata, R or Python), said for a moment
// at the foot of the map. Visual only: the same words go through the app's live region.
import { useEffect, useState } from "react";
import { CircleCheck, TriangleExclamationPoint } from "lucide-react";

type Toast = { id: number; text: string; ok: boolean };

const SHOWN_MS = 4000;
let next = 1;
const listeners = new Set<(t: Toast) => void>();
/** Said before the toasts were on the page (a module's work at load, such as settingsStore's): shown once they are. */
let early: Toast[] = [];

/** Show `text` for a few seconds; `ok` false marks it as needing a look. */
export function toast(text: string, ok = true) {
  const t = { id: next++, text, ok };
  if (!listeners.size) early = [...early.slice(-2), t];
  for (const l of listeners) l(t);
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
    for (const t of early) add(t);
    early = [];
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
