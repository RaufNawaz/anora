// Go to anything (Ctrl+K, or Cmd+K on a Mac): a level, a unit at any level, a dataset's column, or
// an action, chosen by typing and the arrow keys. A modal <dialog>, so focus stays inside it and Esc
// closes it; the choice runs once it has closed, so the focus the choice moves (a card's title, a
// sheet's) is not taken back by the dialog.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { CornerDownLeft, Search } from "lucide-react";
import { folded } from "./format";

export interface PaletteItem {
  id: string;
  group: string;
  label: string;
  hint?: string;
  icon?: ReactNode;
  /** Listed only once something is typed (units: there are thousands). */
  searchOnly?: boolean;
  run: () => void;
}

const LIMIT = 40;
/** Whether the shortcut is shown as Cmd+K rather than Ctrl+K. */
export const MAC = /Mac|iPhone|iPad/.test(navigator.platform);

/** Each item's label and hint, folded once per item (App keeps the thousands of places' items between renders). */
const foldedText = new WeakMap<PaletteItem, string>();
function foldOf(i: PaletteItem): string {
  let f = foldedText.get(i);
  if (f === undefined) foldedText.set(i, (f = folded(`${i.label} ${i.hint ?? ""}`)));
  return f;
}

/** Matches by the start of the label (or of a word in it) first, then anywhere; accents and case ignored. */
function search(items: PaletteItem[], q: string): PaletteItem[] {
  const f = folded(q.trim());
  if (!f) return items.filter((i) => !i.searchOnly);
  const starts: PaletteItem[] = [];
  const words: PaletteItem[] = [];
  const inside: PaletteItem[] = [];
  for (const i of items) {
    const l = foldOf(i);
    if (l.startsWith(f)) starts.push(i);
    else if (l.includes(` ${f}`)) words.push(i);
    else if (l.includes(f)) inside.push(i);
    if (starts.length >= LIMIT) break;
  }
  return [...starts, ...words, ...inside].slice(0, LIMIT);
}

/** The command palette: a modal list of `items` filtered as one types; no request. */
export default function Palette(props: { open: boolean; onClose: () => void; items: PaletteItem[] }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const [q, setQ] = useState("");
  const [at, setAt] = useState(0);
  const hits = useMemo(() => (props.open ? search(props.items, q) : []), [props.items, q, props.open]);

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (props.open && !d.open) {
      setQ("");
      setAt(0);
      d.showModal();
    } else if (!props.open && d.open) d.close();
  }, [props.open]);

  useEffect(() => {
    list.current?.querySelector(`[data-k="${at}"]`)?.scrollIntoView({ block: "nearest" });
  }, [at]);

  function choose(item: PaletteItem | undefined) {
    if (!item) return;
    props.onClose();
    requestAnimationFrame(() => item.run());
  }

  let group = "";
  return (
    <dialog ref={dialog} className="palette" aria-label="Go to" onClose={props.onClose}
      onClick={(e) => { if (e.target === dialog.current) props.onClose(); }}>
      <div className="palette-search">
        <Search size={16} aria-hidden="true" />
        <input type="text" value={q} autoFocus spellCheck={false} autoComplete="off"
          role="combobox" aria-expanded="true" aria-controls="palette-list" aria-autocomplete="list"
          aria-activedescendant={hits.length ? `palette-${at}` : undefined}
          placeholder="Go to a level, a place, a column or an action"
          onChange={(e) => {
            setQ(e.target.value);
            setAt(0);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              const n = hits.length;
              if (n) setAt((a) => (a + (e.key === "ArrowDown" ? 1 : n - 1)) % n);
            } else if (e.key === "Enter") {
              e.preventDefault();
              choose(hits[at]);
            }
          }} />
      </div>
      <ul ref={list} id="palette-list" role="listbox" aria-label="Results" className="palette-list">
        {hits.map((h, k) => {
          const head = h.group !== group ? (group = h.group) : null;
          return (
            <li key={h.id} role="presentation">
              {head && <p className="palette-group" aria-hidden="true">{head}</p>}
              <div id={`palette-${k}`} data-k={k} role="option" aria-selected={k === at} className="palette-item"
                onMouseMove={() => k !== at && setAt(k)} onClick={() => choose(h)}>
                <span className="palette-icon" aria-hidden="true">{h.icon}</span>
                <span className="palette-label">{h.label}</span>
                {h.hint && <span className="palette-hint">{h.hint}</span>}
                {k === at && <CornerDownLeft size={14} aria-hidden="true" className="palette-enter" />}
              </div>
            </li>
          );
        })}
        {props.open && !hits.length && <li className="palette-empty">Nothing matches “{q.trim()}”.</li>}
      </ul>
      <p className="palette-foot" aria-hidden="true">
        <kbd>↑</kbd><kbd>↓</kbd> to move <kbd>Enter</kbd> to go <kbd>Esc</kbd> to close
      </p>
    </dialog>
  );
}
