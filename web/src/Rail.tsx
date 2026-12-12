// The rail of sections (docs/SPEC_NAVIGATION.md): the stages of a study top to bottom, each an icon
// with its word, and beside it the open section's panel, docked between the rail and the map. One
// section is open at a time; a section's sheet is mounted the first time it opens and then kept,
// hidden while another is open, so nothing typed in it is lost. The panel's right edge drags to
// resize it, and each section's width is remembered. On a narrow screen the rail is a bar along the
// bottom and the panel is the bottom sheet (Panels.tsx's drag, the three heights of sheet.ts).
//
// The list of sections is App's: adding one is one RailSection entry and its sheet.
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { Lock, type LucideIcon } from "lucide-react";
import type { Snap } from "./sheet";
import "./rail.css";

/** One of a section's tabs: its id is also its address (`view=`), so ids are unique across sections. */
export interface RailTab {
  id: string;
  label: string;
  /** The command palette's hint. */
  hint?: string;
}

/** What the rail shows on an item without opening it, and the words a screen reader hears for it. */
export type RailMark = { kind: "count"; n: number; text: string } | { kind: "lock" | "dot"; text: string };

export interface RailSection {
  id: string;
  label: string;
  icon: LucideIcon;
  /** The item's tooltip (after its word, which is all an icons-only rail shows) and the palette's hint. */
  hint?: string;
  /** The section's tabs, the first its default; none: the section is its own one view. */
  tabs?: RailTab[];
  /** At the foot of the rail, apart from the stages of a study. */
  foot?: boolean;
  /** The panel's width until the reader drags it (a CSS length). */
  width: string;
  mark?: RailMark | null;
  /** Sections that show one shared sheet name the same host (it is mounted once); else the id. */
  host?: string;
  /** The section's sheet. */
  panel: ReactNode;
}

/** Each section's dragged width, remembered across reloads (guarded: storage can throw). */
const WIDTH_KEY = "anora.panel.";
/** A press of an arrow key on the resize handle moves the edge this far (px). */
const KEY_STEP = 16;

function storedWidth(id: string): number | null {
  try {
    const v = Number(window.localStorage.getItem(WIDTH_KEY + id));
    return v > 0 ? v : null;
  } catch {
    return null;
  }
}

function storeWidth(id: string, px: number) {
  try {
    window.localStorage.setItem(WIDTH_KEY + id, String(Math.round(px)));
  } catch {
    /* not remembered; the width still holds on this page */
  }
}

const hostOf = (s: RailSection) => s.host ?? s.id;

/** The rail (a navigation landmark of buttons, the open one aria-current) and the docked panel. */
export function Rail(props: {
  sections: RailSection[];
  open: string | null;
  onToggle: (id: string) => void;
  /** The narrow screen's sheet height. */
  snap: Snap;
}) {
  const open = props.sections.find((s) => s.id === props.open) ?? null;
  const host = open ? hostOf(open) : null;
  // Hosts mounted so far: a sheet is made the first time its section opens, then kept.
  const [seen, setSeen] = useState<string[]>([]);
  if (host && !seen.includes(host)) setSeen([...seen, host]);
  // Each section's remembered width, read from storage once.
  const [widths, setWidths] = useState<Record<string, number>>(() =>
    Object.fromEntries(props.sections.flatMap((s) => { const w = storedWidth(s.id); return w ? [[s.id, w]] : []; })));
  /** The item that takes Tab: the one last focused, else the open one, else the first. */
  const [cursor, setCursor] = useState<string | null>(null);
  const nav = useRef<HTMLElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const before = useRef<string | null>(null);

  const px = open ? widths[open.id] ?? null : null;
  // The width a section at its default takes, as measured once it is shown (for the separator's value).
  const [measured, setMeasured] = useState<number | null>(null);
  useLayoutEffect(() => setMeasured(panel.current?.getBoundingClientRect().width || null), [props.open]);

  // Focus follows the panel: to the opened section's heading, and back to its item when it closes
  // (if focus was in the panel, which hiding it has just taken away). A sheet that loads later
  // (the Code view) focuses its own heading when it arrives.
  useEffect(() => {
    const was = before.current;
    before.current = props.open;
    if (props.open === was) return;
    if (props.open) {
      panel.current?.querySelector<HTMLElement>(".section-host:not([hidden]) .sheet-title h2")?.focus();
    } else if (was) {
      const a = document.activeElement;
      if (!a || a === document.body || panel.current?.contains(a)) {
        nav.current?.querySelector<HTMLElement>(`.rail-item[data-section="${was}"]`)?.focus();
      }
    }
  }, [props.open]);

  /** Arrow keys move along the rail (either axis: it is a column, or a row on a phone); Home and End go to its ends. */
  function onKey(e: KeyboardEvent<HTMLElement>) {
    const items = [...(nav.current?.querySelectorAll<HTMLElement>(".rail-item") ?? [])];
    const i = items.indexOf(document.activeElement as HTMLElement);
    if (i < 0) return;
    const n = items.length;
    const to = e.key === "ArrowDown" || e.key === "ArrowRight" ? (i + 1) % n
      : e.key === "ArrowUp" || e.key === "ArrowLeft" ? (i - 1 + n) % n
        : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : -1;
    if (to < 0) return;
    e.preventDefault();
    items[to]!.focus();
  }

  /** Keep the width the panel actually took (the CSS clamps it between its minimum and what leaves the map its room). */
  function keep(id: string) {
    const w = panel.current?.getBoundingClientRect().width;
    if (!w) return;
    setWidths((ws) => ({ ...ws, [id]: w }));
    storeWidth(id, w);
  }

  // The drag sets the width on the element directly, so a move re-renders nothing; the release keeps it.
  const drag = useRef<{ id: number; x0: number; w0: number } | null>(null);
  const handle = {
    onPointerDown(e: PointerEvent<HTMLDivElement>) {
      if (!panel.current || (e.pointerType === "mouse" && e.button !== 0)) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      drag.current = { id: e.pointerId, x0: e.clientX, w0: panel.current.getBoundingClientRect().width };
      panel.current.classList.add("section-panel-dragging");
    },
    onPointerMove(e: PointerEvent<HTMLDivElement>) {
      const d = drag.current;
      if (!d || e.pointerId !== d.id) return;
      panel.current?.style.setProperty("--panel-w", `${Math.round(d.w0 + e.clientX - d.x0)}px`);
    },
    onPointerUp(e: PointerEvent<HTMLDivElement>) {
      if (!drag.current || e.pointerId !== drag.current.id) return;
      drag.current = null;
      panel.current?.classList.remove("section-panel-dragging");
      if (open) keep(open.id);
    },
    onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
      const step = e.key === "ArrowRight" ? KEY_STEP : e.key === "ArrowLeft" ? -KEY_STEP : 0;
      if (!step || !open || !panel.current) return;
      e.preventDefault();
      panel.current.style.setProperty("--panel-w", `${Math.round(panel.current.getBoundingClientRect().width + step)}px`);
      keep(open.id);
    },
  };

  /** The separator's range: what the CSS clamps the panel to (rail.css), from --panel-min-w to what leaves the map --map-min-w. */
  function bounds() {
    const cs = getComputedStyle(document.documentElement);
    const n = (t: string) => parseFloat(cs.getPropertyValue(t)) || 0;
    const min = n("--panel-min-w");
    return { "aria-valuemin": min, "aria-valuemax": Math.max(min, Math.round(window.innerWidth - n("--rail-w") - n("--map-min-w"))) };
  }

  const item = (s: RailSection) => {
    const Icon = s.icon;
    const m = s.mark;
    return (
      <button key={s.id} type="button" className="rail-item" data-section={s.id} title={s.hint ? `${s.label}: ${s.hint}` : s.label}
        aria-current={s.id === props.open ? "true" : undefined} aria-controls="section-panel"
        tabIndex={s.id === (cursor ?? props.open ?? props.sections[0]?.id) ? 0 : -1}
        onFocus={() => setCursor(s.id)} onClick={() => props.onToggle(s.id)}>
        <span className="rail-icon" aria-hidden="true">
          <Icon size={20} />
          {m?.kind === "count" && <span className="rail-mark rail-mark-count num">{m.n}</span>}
          {m?.kind === "lock" && <span className="rail-mark rail-mark-lock"><Lock size={10} strokeWidth={2.5} /></span>}
          {m?.kind === "dot" && <span className="rail-mark rail-mark-dot" />}
        </span>
        <span className="rail-label">{s.label}</span>
        {m && <span className="visually-hidden">, {m.text}</span>}
      </button>
    );
  };

  const hosts = [...new Set(props.sections.map(hostOf))].filter((h) => seen.includes(h));
  return (
    <>
      <nav ref={nav} className="rail" aria-label="Sections" onKeyDown={onKey}>
        <div className="rail-main">{props.sections.filter((s) => !s.foot).map(item)}</div>
        <div className="rail-foot">{props.sections.filter((s) => s.foot).map(item)}</div>
      </nav>
      <div ref={panel} id="section-panel" className={`dock section-panel dock-${props.snap}`} hidden={!open}
        data-section={open?.id} style={{ "--panel-w": px ? `${px}px` : open?.width } as CSSProperties}>
        {hosts.map((h) => (
          <div key={h} className="section-host" data-host={h} hidden={h !== host}>
            {props.sections.find((s) => hostOf(s) === h)!.panel}
          </div>
        ))}
        {open && (
          <div className="section-resize" role="separator" aria-orientation="vertical" tabIndex={0}
            aria-label={`Width of the ${open.label} panel`} aria-valuetext={px ? `${Math.round(px)} pixels` : "the default width"}
            aria-valuenow={Math.round(px ?? measured ?? 0)} {...bounds()}
            title="Drag to resize; the arrow keys too" {...handle} />
        )}
      </div>
    </>
  );
}
