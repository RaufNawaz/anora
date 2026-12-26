// The rail of sections (docs/SPEC_NAVIGATION.md): the stages of a study top to bottom, each an icon
// with its word, and beside it the open section's panel, docked between the rail and the map. One
// section is open at a time; a section's sheet is mounted the first time it opens and then kept,
// hidden while another is open, so nothing typed in it is lost. The panel snaps to 420 or 720 px
// (decision 12): its right edge, dragged or pressed, takes it to the other width, and each section's
// width is remembered; Code has no edge (it opens at 60% of the window and has its whole-width button).
// The rail's head (RailHead) is the top-left of the one-line header: the mark over the rail, the
// study's title and its facts beside it.
//
// On a narrow screen (a phone) the rail is a bar along the bottom and Anora is a reader (decision 12):
// the bar holds the result, the log, the map and Review (App's READER), and Settings; a section
// opened there by a link or a button that is not one of them shows one sentence saying it opens on a
// larger screen, with Copy link, never a blank sheet. The panel is the bottom sheet (Panels.tsx's
// drag, the three heights of sheet.ts).
//
// The list of sections is App's: adding one is one RailSection entry and its sheet.
import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { Link2, Lock, MonitorSmartphone, X, type LucideIcon } from "lucide-react";
import { Mark } from "./Mark";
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
  /** The panel's opening width: "420px" or "720px", the two widths it snaps between (decision 12), or another CSS
   * length (Code's 60vw), which has no edge to snap by. */
  width: string;
  mark?: RailMark | null;
  /** Sections that show one shared sheet name the same host (it is mounted once); else the id. */
  host?: string;
  /** The section's sheet. */
  panel: ReactNode;
}

/** The two widths a panel snaps to (decision 12, in place of SPEC_NAVIGATION's drag-resize), in px. */
export const SNAP_WIDTHS = [420, 720] as const;
/** Each section's chosen width, remembered across reloads (guarded: storage can throw). */
const WIDTH_KEY = "anora.panel.";
/** A pointer that moves less than this (px) between press and release pressed the edge: the other width. */
const DRAG_SLOP = 6;

/** The stop nearer to `px` (a width remembered from the drag-resize, before the snap, lands on one). */
const nearest = (px: number) => (Math.abs(px - SNAP_WIDTHS[0]) <= Math.abs(px - SNAP_WIDTHS[1]) ? SNAP_WIDTHS[0] : SNAP_WIDTHS[1]);
const snaps = (s: RailSection) => SNAP_WIDTHS.some((w) => s.width === `${w}px`);

function storedWidth(id: string): number | null {
  try {
    const v = Number(window.localStorage.getItem(WIDTH_KEY + id));
    return v > 0 ? nearest(v) : null;
  } catch {
    return null;
  }
}

function storeWidth(id: string, px: number) {
  try {
    window.localStorage.setItem(WIDTH_KEY + id, String(px));
  } catch {
    /* not remembered; the width still holds on this page */
  }
}

/** A phone: below 720 px, where the rail is a bar and Anora a reader (app.css and rail.css break there too). */
const NARROW = "(max-width: 719px)";
function useNarrow(): boolean {
  const [narrow, setNarrow] = useState(() => window.matchMedia?.(NARROW).matches ?? false);
  useEffect(() => {
    const mq = window.matchMedia?.(NARROW);
    if (!mq) return;
    const on = () => setNarrow(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return narrow;
}

/** One item of the phone's bar: a view a phone reads (decision 12). */
export interface RailReaderItem {
  /** The item's data-section ("result", "log", "map", "review", "settings"). */
  id: string;
  label: string;
  icon: LucideIcon;
  /** The view (a tab's id, or a section's where it has none) it opens; null: it closes the open section, the map whole. */
  view: string | null;
  /** At the foot of the bar, apart. */
  foot?: boolean;
}

/** The phone as a reader: the bar's items, what pressing one does, and Copy link for a view that opens elsewhere. */
export interface RailReader {
  items: RailReaderItem[];
  onPick: (item: RailReaderItem) => void;
  onCopyLink: () => void;
}

/** The rail's head (decision 12): the mark over the rail, the study's title and its facts beside it, at the start of
 * the one-line header. The facts are one quiet line under the title, cut at its width (all of them in its tooltip and
 * in the checks panel's "About this frame", which a phone shows in their place). */
export function RailHead(props: { title: string; label?: boolean; facts: string[] }) {
  return (
    <div className="rail-head">
      <span className="rail-head-mark"><Mark /></span>
      <div className="ident" title={[props.title, ...props.facts].join("\n")}>
        <div className="title-row">
          <h1>{props.title}</h1>
          {props.label && <span className="own-label" title="Your label for the study area, from anora.toml; the boundary file does not use it">your label</span>}
        </div>
        <p className="meta">{props.facts.map((f) => <span key={f}>{f}</span>)}</p>
      </div>
    </div>
  );
}

const hostOf = (s: RailSection) => s.host ?? s.id;

/** The rail (a navigation landmark of buttons, the open one aria-current) and the docked panel. */
export function Rail(props: {
  sections: RailSection[];
  open: string | null;
  onToggle: (id: string) => void;
  /** The narrow screen's sheet height. */
  snap: Snap;
  /** The open section's view (its tab, or its own id): which of the phone's items is current, and whether a phone reads it. */
  view?: string;
  /** The phone's bar; without it a phone shows the sections, as a wide screen does. */
  reader?: RailReader;
}) {
  const narrow = useNarrow() && !!props.reader;
  const items = props.reader?.items ?? [];
  const open = props.sections.find((s) => s.id === props.open) ?? null;
  // On a phone a view that is not one of the reader's opens on a larger screen: its sheet is not made here.
  const elsewhere = narrow && open !== null && !items.some((it) => it.view !== null && it.view === props.view);
  const host = open && !elsewhere ? hostOf(open) : null;
  // Hosts mounted so far: a sheet is made the first time its section opens, then kept.
  const [seen, setSeen] = useState<string[]>([]);
  if (host && !seen.includes(host)) setSeen([...seen, host]);
  // Each section's remembered width (420 or 720), read from storage once.
  const [widths, setWidths] = useState<Record<string, number>>(() =>
    Object.fromEntries(props.sections.flatMap((s) => { const w = snaps(s) ? storedWidth(s.id) : null; return w ? [[s.id, w]] : []; })));
  /** The item that takes Tab: the one last focused, else the open one, else the first. */
  const [cursor, setCursor] = useState<string | null>(null);
  /** The phone's item last pressed: of two items on one view (Log and Review), the one pressed is current. */
  const [picked, setPicked] = useState<string | null>(null);
  const nav = useRef<HTMLElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const before = useRef<{ open: string | null; shown: string | null }>({ open: null, shown: null });
  /** The item current while a section was last open (on a phone the reader's; it can change with the section open). */
  const lastItem = useRef<string | null>(null);

  const px = open && snaps(open) ? widths[open.id] ?? nearest(parseFloat(open.width)) : null;

  // The phone's current item: the map while no section is open; else the item on the open view (the one pressed, of two).
  const onView = items.filter((it) => (open ? it.view !== null && it.view === props.view : it.view === null));
  const current = onView.find((it) => it.id === picked) ?? onView[0] ?? null;
  // The sheet shown in the panel: a section's host, or (a phone) the sentence that it opens elsewhere.
  const shown = elsewhere ? "elsewhere" : host;

  // Focus follows the panel: to the opened section's heading, and back to its item when it closes
  // (if focus was in the panel, which hiding it has just taken away); on a phone, to the item that was
  // current while it was open (Log, Result, Review: none is named as the section is). A section that
  // stays open but shows another sheet (a phone's Log turning to New test, which opens elsewhere)
  // takes focus to that sheet's heading. A sheet that loads later (the Code view) focuses its own
  // heading when it arrives.
  // eslint-disable-next-line react-hooks/exhaustive-deps -- the item and the screen are read as they are when the panel changes
  useEffect(() => {
    const was = before.current;
    before.current = { open: props.open, shown };
    if (props.open === was.open && shown === was.shown) return;
    const a = document.activeElement;
    const lost = !a || a === document.body || !!panel.current?.contains(a);
    if (props.open && (props.open !== was.open || lost)) {
      panel.current?.querySelector<HTMLElement>(".section-host:not([hidden]) .sheet-title h2")?.focus();
    } else if (!props.open && was.open && lost) {
      const q = (sel: string) => nav.current?.querySelector<HTMLElement>(sel) ?? null;
      (q(`.rail-item[data-section="${lastItem.current ?? was.open}"]`) ?? q('.rail-item[aria-current="true"]'))?.focus();
    }
  }, [props.open, shown]);
  // After the effect above, which reads the item of the render before the section closed.
  useEffect(() => {
    if (open) lastItem.current = narrow ? current?.id ?? null : open.id;
  });

  /** Arrow keys move along the rail (either axis: it is a column, or a row on a phone); Home and End go to its ends. */
  function onKey(e: KeyboardEvent<HTMLElement>) {
    const all = [...(nav.current?.querySelectorAll<HTMLElement>(".rail-item") ?? [])];
    const i = all.indexOf(document.activeElement as HTMLElement);
    if (i < 0) return;
    const n = all.length;
    const to = e.key === "ArrowDown" || e.key === "ArrowRight" ? (i + 1) % n
      : e.key === "ArrowUp" || e.key === "ArrowLeft" ? (i - 1 + n) % n
        : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : -1;
    if (to < 0) return;
    e.preventDefault();
    all[to]!.focus();
  }

  /** Take the open section to a width (one of the two), and remember it. */
  function choose(w: number) {
    if (!open) return;
    // Set here as well as by the render: a drag wrote the property itself, which React does not know to undo.
    panel.current?.style.setProperty("--panel-w", `${w}px`);
    setWidths((ws) => ({ ...ws, [open.id]: w }));
    storeWidth(open.id, w);
  }
  const other = (w: number | null) => (w === SNAP_WIDTHS[1] ? SNAP_WIDTHS[0] : SNAP_WIDTHS[1]);

  // A drag shows the edge following the pointer (set on the element, so a move re-renders nothing); the release snaps
  // to the nearer width. A press without a drag takes the other width.
  const drag = useRef<{ id: number; x0: number; w0: number; moved: boolean } | null>(null);
  const handle = {
    onPointerDown(e: PointerEvent<HTMLDivElement>) {
      if (!panel.current || (e.pointerType === "mouse" && e.button !== 0)) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      drag.current = { id: e.pointerId, x0: e.clientX, w0: panel.current.getBoundingClientRect().width, moved: false };
      panel.current.classList.add("section-panel-dragging");
    },
    onPointerMove(e: PointerEvent<HTMLDivElement>) {
      const d = drag.current;
      if (!d || e.pointerId !== d.id) return;
      if (Math.abs(e.clientX - d.x0) >= DRAG_SLOP) d.moved = true;
      if (d.moved) panel.current?.style.setProperty("--panel-w", `${Math.round(d.w0 + e.clientX - d.x0)}px`);
    },
    onPointerUp(e: PointerEvent<HTMLDivElement>) {
      const d = drag.current;
      if (!d || e.pointerId !== d.id) return;
      drag.current = null;
      panel.current?.classList.remove("section-panel-dragging");
      choose(d.moved ? nearest(d.w0 + e.clientX - d.x0) : other(px));
    },
    onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
      const w = e.key === "ArrowLeft" || e.key === "Home" ? SNAP_WIDTHS[0]
        : e.key === "ArrowRight" || e.key === "End" ? SNAP_WIDTHS[1]
          : e.key === "Enter" || e.key === " " ? other(px) : null;
      if (w === null) return;
      e.preventDefault();
      choose(w);
    },
  };

  // The item that takes Tab: the cursor while it is one of the items shown (a phone turned sideways shows others), else
  // the current one (the open section; on a phone the reader's item on its view), else the first.
  const ids = narrow ? items.map((it) => it.id) : props.sections.map((s) => s.id);
  const tabbable = cursor && ids.includes(cursor) ? cursor : (narrow ? current?.id : props.open) ?? ids[0];
  const button = (id: string, label: string, Icon: LucideIcon, current: boolean, onClick: () => void, hint?: string, m?: RailMark | null) => (
    <button key={id} type="button" className="rail-item" data-section={id} title={hint ? `${label}: ${hint}` : label}
      aria-current={current ? "true" : undefined} aria-controls="section-panel"
      tabIndex={id === tabbable ? 0 : -1}
      onFocus={() => setCursor(id)} onClick={onClick}>
      <span className="rail-icon" aria-hidden="true">
        <Icon size={20} />
        {m?.kind === "count" && <span className="rail-mark rail-mark-count num">{m.n}</span>}
        {m?.kind === "lock" && <span className="rail-mark rail-mark-lock"><Lock size={10} strokeWidth={2.5} /></span>}
        {m?.kind === "dot" && <span className="rail-mark rail-mark-dot" />}
      </span>
      <span className="rail-label">{label}</span>
      {m && <span className="visually-hidden">, {m.text}</span>}
    </button>
  );
  const item = (s: RailSection) => button(s.id, s.label, s.icon, s.id === props.open, () => props.onToggle(s.id), s.hint, s.mark);

  const readerItem = (it: RailReaderItem) => button(it.id, it.label, it.icon, it === current, () => {
    setPicked(it.id);
    // The current item pressed again closes its section, as a section's item does.
    if (it === current && open) props.onToggle(open.id);
    else props.reader!.onPick(it);
  });

  // What opens elsewhere, in words: the tab's name where the view is one, else the section's.
  const what = open ? open.tabs?.find((t) => t.id === props.view)?.label ?? open.label : "";
  const hosts = [...new Set(props.sections.map(hostOf))].filter((h) => seen.includes(h));
  return (
    <>
      <nav ref={nav} className="rail" aria-label="Sections" onKeyDown={onKey}>
        {narrow ? (
          <>
            <div className="rail-main">{items.filter((it) => !it.foot).map(readerItem)}</div>
            <div className="rail-foot">{items.filter((it) => it.foot).map(readerItem)}</div>
          </>
        ) : (
          <>
            <div className="rail-main">{props.sections.filter((s) => !s.foot).map(item)}</div>
            <div className="rail-foot">{props.sections.filter((s) => s.foot).map(item)}</div>
          </>
        )}
      </nav>
      <div ref={panel} id="section-panel" className={`dock section-panel dock-${props.snap}`} hidden={!open}
        data-section={open?.id} style={{ "--panel-w": px ? `${px}px` : open?.width } as CSSProperties}>
        {hosts.map((h) => (
          <div key={h} className="section-host" data-host={h} hidden={h !== host}>
            {props.sections.find((s) => hostOf(s) === h)!.panel}
          </div>
        ))}
        {elsewhere && open && (
          <div className="section-host" data-host="elsewhere">
            <aside className="sheet rail-elsewhere" aria-labelledby="rail-elsewhere-title">
              <div className="sheet-top">
                <div className="sheet-head">
                  <div className="sheet-title">
                    <p className="kicker">{open.label}</p>
                    <h2 id="rail-elsewhere-title" tabIndex={-1}>{what} opens on a larger screen</h2>
                  </div>
                  <div className="sheet-buttons">
                    <button type="button" className="icon-btn" aria-label={`Close ${what}`} title="Close" onClick={() => props.onToggle(open.id)}>
                      <X size={18} aria-hidden="true" />
                    </button>
                  </div>
                </div>
              </div>
              <div className="sheet-body">
                <p className="rail-elsewhere-text"><MonitorSmartphone size={18} aria-hidden="true" /> On a phone Anora is a reader of the
                  result, the log, the map and Review; {what} opens from this link in a window at least 720 pixels wide.</p>
                <button type="button" className="btn rail-elsewhere-copy" onClick={props.reader!.onCopyLink}>
                  <Link2 size={15} aria-hidden="true" /> Copy link
                </button>
              </div>
            </aside>
          </div>
        )}
        {open && px && !narrow && (
          <div className="section-resize" role="separator" aria-orientation="vertical" tabIndex={0}
            aria-label={`Width of the ${open.label} panel: ${SNAP_WIDTHS[0]} or ${SNAP_WIDTHS[1]} pixels`}
            aria-valuetext={`${px} pixels`} aria-valuenow={px} aria-valuemin={SNAP_WIDTHS[0]} aria-valuemax={SNAP_WIDTHS[1]}
            title={`${px === SNAP_WIDTHS[0] ? "Wider" : "Narrower"}: press, drag, or the arrow keys (${SNAP_WIDTHS[0]} or ${SNAP_WIDTHS[1]} px)`} {...handle} />
        )}
      </div>
    </>
  );
}
