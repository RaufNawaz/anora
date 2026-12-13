// The card (a unit or a hexagon) and the checks panel. Both are sheets: docked to the side on
// a wide screen, to the bottom on a narrow one, where they rest at three heights (sheet.ts): a
// drag on the handle moves between them, and a button steps through them for the keyboard and
// screen readers.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode, type Ref, type RefObject } from "react";
import { ChevronDown, ChevronUp, CircleCheck, OctagonX, TriangleExclamationPoint, X } from "lucide-react";
import type { Boundaries, CheckResult, CheckRow, StudyArea, UnitCard } from "./api";
import { altNames, area, capitalise, checkName, count, levelLabel, measureClauses, message, plural, sortChecks, withArticle } from "./format";
import { isNarrow, nearestSnap, nextSnap, snapHeights, type Snap } from "./sheet";
import { prefersReducedMotion } from "./theme";

const LIST_OPEN_LIMIT = 12;
/** A press on the handle that moves less than this (px) is a tap: it steps to the next height. */
const DRAG_SLOP = 6;

/** The narrow screen's sheet height, and how to change it. */
export interface SheetSize {
  snap: Snap;
  onSnap: (s: Snap) => void;
}


/** Drag on the handle (or on the sheet's title): the dock follows the pointer, and on release
 * comes to rest at the nearest of the three heights; a tap on the handle steps to the next
 * height. The dock's height is set directly while dragging, so a move re-renders nothing. Only
 * where the sheet is a bottom sheet. */
function useSheetDrag(size: SheetSize | undefined) {
  const drag = useRef<{ id: number; y0: number; h0: number; dock: HTMLElement; heights: Record<Snap, number>; moved: boolean; tap: boolean } | null>(null);
  const end = (e: ReactPointerEvent, cancelled: boolean) => {
    const d = drag.current;
    if (!d || e.pointerId !== d.id || !size) return;
    drag.current = null;
    d.dock.classList.remove("dock-dragging");
    d.dock.style.maxHeight = "";
    if (cancelled) return;
    if (!d.moved) {
      if (d.tap) size.onSnap(nextSnap(size.snap));
      return;
    }
    size.onSnap(nearestSnap(d.h0 - (e.clientY - d.y0), d.heights));
  };
  return (tap: boolean) => ({
    onPointerDown(e: ReactPointerEvent<HTMLElement>) {
      if (!size || (e.pointerType === "mouse" && e.button !== 0)) return;
      if (!isNarrow()) return;
      if ((e.target as Element).closest("button, a, input, summary")) return;
      const dock = e.currentTarget.closest<HTMLElement>(".dock");
      const sheet = e.currentTarget.closest<HTMLElement>(".sheet");
      const stage = dock?.parentElement;
      if (!dock || !sheet || !stage) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      drag.current = {
        id: e.pointerId, y0: e.clientY, h0: sheet.getBoundingClientRect().height, dock,
        heights: snapHeights(stage.clientHeight), moved: false, tap,
      };
    },
    onPointerMove(e: ReactPointerEvent) {
      const d = drag.current;
      if (!d || e.pointerId !== d.id) return;
      const dy = e.clientY - d.y0;
      if (!d.moved && Math.abs(dy) < DRAG_SLOP) return;
      if (!d.moved) {
        d.moved = true;
        d.dock.classList.add("dock-dragging");
      }
      const h = Math.min(d.heights.full, Math.max(48, d.h0 - dy));
      d.dock.style.maxHeight = `${Math.round(h)}px`;
    },
    onPointerUp(e: ReactPointerEvent) {
      end(e, false);
    },
    onPointerCancel(e: ReactPointerEvent) {
      end(e, true);
    },
  });
}

/** Every rule of the page's own stylesheets, as one sheet a shadow root can adopt. */
let ghostSheet: CSSStyleSheet | null = null;
let ghostKey = "";
function pageRules(): CSSStyleSheet {
  const sheets = [...document.styleSheets];
  // Made again when a sheet arrives (a lazy section's CSS) or changes (the reader's own CSS in
  // Settings): a copy made before either slid out unstyled.
  const key = sheets.map((s) => {
    try {
      return `${s.cssRules.length}:${s.ownerNode?.textContent?.length ?? 0}`;
    } catch {
      return "-";
    }
  }).join(",");
  if (ghostSheet && key === ghostKey) return ghostSheet;
  ghostKey = key;
  ghostSheet = new CSSStyleSheet();
  const text: string[] = [];
  for (const s of sheets) {
    try {
      for (const r of s.cssRules) text.push(r.cssText);
    } catch {
      /* another origin's sheet: not ours */
    }
  }
  ghostSheet.replaceSync(text.join("\n"));
  return ghostSheet;
}

/** A closing sheet slides out from a copy of its dock: React has already let go of the dock, and
 * the copy lives in a closed shadow root (so no query of the page, the checks' included, finds a
 * sheet that is gone), inert and hidden from assistive technology. */
function ghostOut(sheet: HTMLElement | null) {
  const dock = sheet?.closest<HTMLElement>(".dock");
  const stage = dock?.parentElement;
  if (!dock || !stage || !dock.isConnected) return;
  if (prefersReducedMotion() || getComputedStyle(dock).position === "static") return;
  const host = document.createElement("div");
  host.className = "ghost-host";
  host.setAttribute("aria-hidden", "true");
  host.inert = true;
  const root = host.attachShadow({ mode: "closed" });
  root.adoptedStyleSheets = [pageRules()];
  const copy = dock.cloneNode(true) as HTMLElement;
  for (const el of [copy, ...copy.querySelectorAll("[id]")]) el.removeAttribute("id");
  copy.classList.add("dock-leaving");
  // Where the dock was: the page's rules that placed it name ancestors the shadow root has not.
  const cs = getComputedStyle(dock);
  for (const k of ["top", "right", "bottom", "left", "width", "maxHeight"] as const) copy.style[k] = cs[k];
  root.append(copy);
  stage.append(host);
  const from = dock.querySelector(".sheet-body");
  const to = copy.querySelector(".sheet-body");
  if (from && to) to.scrollTop = from.scrollTop;
  const done = () => host.remove();
  copy.addEventListener("animationend", done, { once: true });
  window.setTimeout(done, 400);
}

/** A sheet: the drag handle (narrow screens only), the head, and a body that scrolls. A change of
 * `swap` (a new selection) brings the body in afresh. */
export function Sheet(props: {
  className: string;
  labelledBy: string;
  busy?: boolean;
  head: ReactNode;
  size?: SheetSize;
  swap?: string;
  children?: ReactNode;
}) {
  const drag = useSheetDrag(props.size);
  const ref = useRef<HTMLElement>(null);
  // Before React removes the dock (layout cleanups run while it is still in the page).
  useLayoutEffect(() => {
    const el = ref.current;
    return () => ghostOut(el);
  }, []);
  return (
    <aside ref={ref} className={`sheet ${props.className}`} aria-labelledby={props.labelledBy} aria-busy={props.busy}>
      {props.busy && <div className="progress" aria-hidden="true" />}
      {props.size && (
        <div className="sheet-handle" aria-hidden="true" {...drag(true)}><span className="sheet-grip" /></div>
      )}
      <div className="sheet-top" {...(props.size ? drag(false) : {})}>{props.head}</div>
      {props.children ? <div key={props.swap} className={`sheet-body${props.swap ? " sheet-swap" : ""}`}>{props.children}</div> : null}
    </aside>
  );
}

/** Grey shapes where a card's content is coming (its words are said by the title and aria-busy). */
export function Skeleton(props: { rows?: number }) {
  return (
    <div className="skeleton" aria-hidden="true">
      <span className="sk sk-mid" />
      <span className="sk sk-short" />
      {Array.from({ length: props.rows ?? 4 }, (_, i) => <span key={i} className="sk sk-row" />)}
    </div>
  );
}

/** A sheet's header: kicker, title (focused on open through titleRef), the size toggle on a phone, and close. */
export function SheetHead(props: {
  kicker: string;
  title: string;
  titleId: string;
  titleRef?: Ref<HTMLHeadingElement>;
  closeLabel: string;
  onClose: () => void;
  size?: SheetSize;
  what: string;
  extra?: ReactNode;
  /** The title still reads "Loading": drawn as a bar. */
  loading?: boolean;
}) {
  const next = props.size ? nextSnap(props.size.snap) : null;
  const shrink = next === "peek";
  const grow = shrink ? `Show less of the ${props.what}` : `Show more of the ${props.what}`;
  return (
    <div className="sheet-head">
      <div className="sheet-title">
        <p className="kicker">{props.kicker}</p>
        {/* tabIndex -1: focusable by script only, so focus can land on the title without adding a tab stop. */}
        <h2 id={props.titleId} tabIndex={-1} ref={props.titleRef} className={props.loading ? "is-loading" : undefined}>{props.title}</h2>
        {props.extra}
      </div>
      <div className="sheet-buttons">
        {props.size && (
          <button type="button" className="icon-btn sheet-grow" aria-label={grow} title={grow}
            aria-expanded={props.size.snap === "full"} onClick={() => props.size!.onSnap(next!)}>
            {shrink ? <ChevronDown size={18} aria-hidden="true" /> : <ChevronUp size={18} aria-hidden="true" />}
          </button>
        )}
        <button type="button" className="icon-btn" aria-label={props.closeLabel} title={props.closeLabel}
          onClick={props.onClose}>
          <X size={18} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

/** A failed request, said once to assistive technology, with a way to ask again. */
export function Failure(props: { text: string; onRetry?: () => void }) {
  return (
    <div className="failure" role="alert">
      <p className="error">{props.text}</p>
      {props.onRetry && <button type="button" className="btn" onClick={props.onRetry}>Try again</button>}
    </div>
  );
}

/** The element's width in CSS pixels, kept current (the plots draw at their box's width). */
export function useWidth(ref: RefObject<HTMLElement | null>): number {
  const [w, setW] = useState(0);
  const [el, setEl] = useState<HTMLElement | null>(null);
  // After every render: a chart that first returned a note gets its element only on a later one.
  useEffect(() => { if (ref.current !== el) setEl(ref.current); });
  useEffect(() => {
    if (!el) return;
    const ro = new ResizeObserver(() => setW(Math.floor(el.clientWidth)));
    ro.observe(el);
    setW(Math.floor(el.clientWidth));
    return () => ro.disconnect();
  }, [el]);
  return w;
}

/** A copy button's "Copied" for `ms` after a copy: [shown, show, hide]. */
export function useCopied(ms = 2000): [boolean, () => void, () => void] {
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const show = useCallback(() => {
    window.clearTimeout(timer.current);
    setCopied(true);
    timer.current = window.setTimeout(() => setCopied(false), ms);
  }, [ms]);
  const hide = useCallback(() => {
    window.clearTimeout(timer.current);
    setCopied(false);
  }, []);
  return [copied, show, hide];
}

/** One request made on a press (a button, a choice) and its answer, kept until `key` changes. `key` names what the
 * answer is for (a test's id, or the variable and options asked about); an answer that lands after `key` has changed,
 * or after a newer request, is dropped, and a change of `key` clears the answer, the error and the busy state. */
export function useRequest<T>(key: string | number) {
  const [d, setD] = useState<T | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const shown = useRef(key);
  shown.current = key;
  const seq = useRef(0);
  const reset = useCallback(() => {
    seq.current++;
    setD(null);
    setError(null);
    setBusy(false);
  }, []);
  useEffect(reset, [key, reset]);
  const run = useCallback((fetch: () => Promise<T>) => {
    const at = shown.current;
    const ask = ++seq.current;
    const current = () => ask === seq.current && at === shown.current;
    setBusy(true);
    setError(null);
    fetch()
      .then((r) => { if (current()) setD(r); })
      .catch((e) => { if (current()) setError(message(e)); })
      .finally(() => { if (current()) setBusy(false); });
  }, []);
  return { d, busy, error, setError, run, reset };
}

export interface LineageItem {
  level: number;
  levelName: string;
  id: string | null;
  name: string;
}

function Lineage(props: { items: LineageItem[]; current?: LineageItem; onPick: (id: string, level: number) => void }) {
  return (
    <ol className="lineage" aria-label="Where it lies">
      {props.items.map((a) => (
        <li key={`${a.level}:${a.id}`}>
          <span className="lv">{a.levelName}</span>
          {a.id ? (
            <button type="button" className="link" onClick={() => props.onPick(a.id as string, a.level)}>{a.name}</button>
          ) : (
            <span className="missing">{a.name}</span>
          )}
        </li>
      ))}
      {props.current && (
        <li aria-current="true" className="here">
          <span className="lv">{props.current.levelName}</span>
          <span className="name">{props.current.name}</span>
        </li>
      )}
    </ol>
  );
}

function UnitList(props: { units: { unit_id: string; name: string | null }[]; level: number; onPick: (id: string, level: number) => void }) {
  return (
    <ul className="unit-list">
      {props.units.map((u) => (
        <li key={u.unit_id}>
          <button type="button" className="link" onClick={() => props.onPick(u.unit_id, props.level)}>
            {u.name ?? u.unit_id}
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Other names the source records for a unit, labelled, one per name. Their language is not
 * recorded, so none is claimed; each name sets its own direction. */
function AltNames(props: { raw: string | null }) {
  const names = altNames(props.raw);
  if (!names.length) return null;
  return (
    <p className="alt">
      <span className="alt-label">Also recorded as </span>
      {names.map((n, i) => (
        <span key={n}>
          <bdi dir="auto">{n}</bdi>
          {i < names.length - 1 && <span className="visually-hidden">,</span>}
        </span>
      ))}
    </p>
  );
}

/** "This identifier is also used for a district (level 2)." The level's own name from the
 * project; "at level 2" when the level has none. */
function sharedIdNote(levels: number[], levelName: (n: number) => string | null): string {
  const parts = levels.map((n) => {
    const name = levelName(n);
    return name ? `for ${withArticle(name)} (level ${n})` : `at level ${n}`;
  });
  const list = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : parts[0];
  return `This identifier is also used ${list}.`;
}

/** A unit's card (App fetches it, GET /api/units/{id}): its facts and lineage, with links to related units. */
export function UnitCardView(props: {
  card: UnitCard | null;
  loading: boolean;
  error: string | null;
  titleRef: Ref<HTMLHeadingElement>;
  size?: SheetSize;
  /** A level's name as the project records it (lower case, singular), or null. */
  levelName: (level: number) => string | null;
  onRetry: () => void;
  onPick: (id: string, level: number) => void;
  onClose: () => void;
  /** Shown under the facts: the value of the dataset on the map, when there is one. */
  extra?: ReactNode;
}) {
  const { card } = props;
  if (!card) {
    return (
      <Sheet className="card" labelledBy="card-title" busy={props.loading} size={props.size}
        head={<SheetHead kicker="Unit" title={props.error ? "Not loaded" : "Loading"} titleId="card-title" loading={!props.error}
          titleRef={props.titleRef} closeLabel="Close the card" onClose={props.onClose} size={props.size} what="card" />}>
        {props.error ? <Failure text={`The card could not be loaded: ${props.error}`} onRetry={props.onRetry} /> : <Skeleton rows={5} />}
      </Sheet>
    );
  }
  const u = card.unit;
  const levelName = capitalise(u.level_name ?? `level ${u.level}`);
  const ch = card.children;
  const childLabel = ch.level !== null ? levelLabel(ch.level_name, ch.level_name_plural, 2) : null;
  const sharedWith = card.levels_with_this_id.filter((l) => l !== u.level);
  return (
    <Sheet className="card" labelledBy="card-title" busy={props.loading} size={props.size} swap={`${u.level}:${u.unit_id}`}
      head={<SheetHead kicker={levelName} title={u.name ?? u.unit_id} titleId="card-title" titleRef={props.titleRef}
        closeLabel="Close the card" onClose={props.onClose} size={props.size} what="card"
        extra={<AltNames raw={u.name_alt} />} />}>
      {card.ancestors.length > 0 && (
        <Lineage
          items={card.ancestors.map((a) => ({
            level: a.level, levelName: capitalise(a.level_name ?? `level ${a.level}`), id: a.unit_id, name: a.name ?? a.unit_id,
          }))}
          current={{ level: u.level, levelName, id: u.unit_id, name: u.name ?? u.unit_id }}
          onPick={props.onPick}
        />
      )}
      <dl className="facts">
        <div><dt>Area</dt><dd><span className="num">{area(u.area_km2)}</span> km²</dd></div>
        {childLabel && <div><dt>{childLabel} inside</dt><dd className="num">{count(ch.units.length)}</dd></div>}
        <div><dt>Hexagons</dt><dd className="num">{count(card.n_cells)}</dd></div>
        <div><dt>Identifier</dt><dd className="ident">{u.unit_id}</dd></div>
      </dl>
      <p className="note">Area is computed from the boundary file in the frame's equal-area projection;
        hexagons are counted where their centres fall, so they do not measure coverage.</p>
      {sharedWith.length > 0 && <p className="note">{sharedIdNote(sharedWith, props.levelName)}</p>}
      {props.extra}
      {u.level > 0 && (
        <section className="card-section" aria-labelledby="card-nb">
          <h3 id="card-nb">Neighbours <span className="count num">{count(card.neighbours.length)}</span></h3>
          {card.neighbours.length ? (
            <UnitList units={card.neighbours} level={u.level} onPick={props.onPick} />
          ) : (
            <p className="note">None. This unit shares no boundary with another at its level, so the
              frame lists it as an island.</p>
          )}
        </section>
      )}
      {ch.level !== null && ch.units.length > 0 && (
        <section className="card-section" aria-labelledby="card-ch">
          {ch.units.length > LIST_OPEN_LIMIT ? (
            <details>
              <summary><h3 id="card-ch">{childLabel} inside <span className="count num">{count(ch.units.length)}</span></h3></summary>
              <UnitList units={ch.units} level={ch.level} onPick={props.onPick} />
            </details>
          ) : (
            <>
              <h3 id="card-ch">{childLabel} inside <span className="count num">{count(ch.units.length)}</span></h3>
              <UnitList units={ch.units} level={ch.level} onPick={props.onPick} />
            </>
          )}
        </section>
      )}
    </Sheet>
  );
}

/** A hexagon's card: the frame units it lies in, from the grid App loaded (no request of its own). */
export function CellCardView(props: {
  id: string;
  res: number;
  units: LineageItem[];
  nearest: boolean | null;
  loading: boolean;
  titleRef: Ref<HTMLHeadingElement>;
  size?: SheetSize;
  onPick: (id: string, level: number) => void;
  onClose: () => void;
}) {
  return (
    <Sheet className="card" labelledBy="card-title" busy={props.loading} size={props.size} swap={props.id}
      head={<SheetHead kicker={`Hexagon, H3 resolution ${props.res}`} title={props.id} titleId="card-title"
        titleRef={props.titleRef} closeLabel="Close the card" onClose={props.onClose} size={props.size} what="card" />}>
      {props.loading ? (
        <><p className="visually-hidden">Loading the grid.</p><Skeleton rows={2} /></>
      ) : props.nearest === null ? (
        <p className="note">This hexagon is not in the frame's grid.</p>
      ) : (
        <>
          <Lineage items={props.units} onPick={props.onPick} />
          <dl className="facts">
            <div>
              <dt>Assigned</dt>
              <dd>{props.nearest
                ? "to the nearest unit: its centre lies outside every unit"
                : "to the unit containing its centre"}</dd>
            </div>
          </dl>
        </>
      )}
    </Sheet>
  );
}

const RESULT_ICON = { pass: CircleCheck, warn: TriangleExclamationPoint, FAIL: OctagonX } as const;

/** The result's symbol alone, for places where the word is already written next to it. */
export function StatusIcon(props: { result: CheckResult }) {
  const Icon = RESULT_ICON[props.result] ?? TriangleExclamationPoint;
  return (
    <span className={`status status-icon status-${props.result.toLowerCase()}`}>
      <Icon size={15} aria-hidden="true" />
    </span>
  );
}

/** A check's result as an icon and its word, so it never rests on colour alone. */
export function Status(props: { result: CheckResult }) {
  const Icon = RESULT_ICON[props.result] ?? TriangleExclamationPoint;
  return (
    <span className={`status status-${props.result.toLowerCase()}`}>
      <Icon size={15} aria-hidden="true" />
      <span>{props.result}</span>
    </span>
  );
}

/** The chip's text names the check that needs attention (the worst first); `tally` counts each
 * result for the panel's kicker. */
export function summariseChecks(rows: CheckRow[] | null): { text: string; name: string; tally: string; worst: CheckResult | null } {
  if (!rows) return { text: "Checks", name: "", tally: "", worst: null };
  const fail = rows.filter((r) => r.result === "FAIL").length;
  const warn = rows.filter((r) => r.result === "warn").length;
  const pass = rows.length - fail - warn;
  const tally = [fail && `${fail} FAIL`, warn && `${warn} warn`, pass && `${pass} pass`].filter(Boolean).join(", ");
  if (!fail && !warn) return { text: `${rows.length} checks: all pass`, name: "", tally, worst: "pass" };
  const attention = sortChecks(rows).filter((r) => r.result !== "pass");
  const first = attention[0]!;
  const more = attention.length - 1;
  return {
    text: `${checkName(first.check)}: ${first.result}${more ? `, ${more} more` : ""}`,
    name: checkName(first.check),
    tally,
    worst: fail ? "FAIL" : "warn",
  };
}

function StudyAreaRows(props: { rows: { id: string; name: string }[] | undefined }) {
  if (!props.rows?.length) return <>none</>;
  return (
    <ul className="plain-list">
      {props.rows.map((r) => (
        <li key={r.id}>{r.name ? <>{r.name} <span className="muted">({r.id})</span></> : r.id}</li>
      ))}
    </ul>
  );
}

/** The study area recorded beside the frame: which country-level rows of the source it keeps. */
function StudyAreaSection(props: { studyArea: StudyArea; level0Name: string }) {
  const sa = props.studyArea;
  const label = sa.label?.trim();
  const total = (sa.level0_included?.length ?? 0) + (sa.level0_excluded?.length ?? 0);
  return (
    <section className="study-area" aria-labelledby="study-area-title">
      <h3 id="study-area-title">Study area</h3>
      <p className="note">
        The boundary file has {plural(total, "row")} at its {props.level0Name.toLowerCase()} level; these are the
        ones this frame was built from.
      </p>
      <dl className="facts">
        {label ? <div><dt>Your label</dt><dd>{label} <span className="muted">(anora.toml; not from the boundary file)</span></dd></div> : null}
        <div><dt>Included</dt><dd><StudyAreaRows rows={sa.level0_included} /></dd></div>
        <div><dt>Excluded</dt><dd><StudyAreaRows rows={sa.level0_excluded} /></dd></div>
        {sa.note ? <div><dt>Note</dt><dd>{sa.note}</dd></div> : null}
      </dl>
    </section>
  );
}

/** A check's detail line. A PROJ string ("+proj=...") is code, not prose: set in monospace and
 * allowed to break anywhere. */
function Detail(props: { text: string }) {
  const at = props.text.indexOf("+proj=");
  if (at < 0) return <p className="detail">{props.text}</p>;
  const lead = props.text.slice(0, at).replace(/:\s*$/, "").trim();
  return (
    <p className="detail">
      {lead && <span className="detail-label">{capitalise(lead)} </span>}
      <code>{props.text.slice(at)}</code>
    </p>
  );
}

/** The facts the header's second line gives (provider and version, H3 resolution, study area),
 * at the top of the checks panel on screens where that line is hidden (app.css: a phone, or a
 * short window on a touch screen). Hidden everywhere else. */
function AboutFrame(props: { facts: string[] }) {
  if (!props.facts.length) return null;
  return (
    <section className="about-frame" aria-labelledby="about-frame-title">
      <h3 id="about-frame-title">About this frame</h3>
      <ul className="plain-list">
        {props.facts.map((f) => <li key={f}>{f}</li>)}
      </ul>
    </section>
  );
}

/** What a researcher cites: each pinned download, its licence, and where areas are computed. */
function SourcesSection(props: { boundaries: Boundaries }) {
  const b = props.boundaries;
  return (
    <section className="sources" aria-labelledby="sources-title">
      <h3 id="sources-title">Sources</h3>
      {!b.redistributable && <p className="note">The project records these boundaries as not
        redistributable: see the licence below.</p>}
      {b.sources.map((s) => (
        <dl className="facts" key={s.key}>
          <div><dt>Publisher</dt><dd>{s.publisher}</dd></div>
          <div><dt>File</dt><dd><a className="link" href={s.url} target="_blank" rel="noreferrer">{s.url.split("/").pop() || s.url}</a></dd></div>
          <div><dt>Downloaded</dt><dd>{s.fetched.slice(0, 10)}</dd></div>
          <div><dt>SHA-256</dt><dd className="ident"><code>{s.sha256}</code></dd></div>
          <div><dt>Licence</dt><dd>{s.licence_url
            ? <a className="link" href={s.licence_url} target="_blank" rel="noreferrer">{s.licence}</a>
            : s.licence}</dd></div>
        </dl>
      ))}
      <dl className="facts">
        <div><dt>Areas in</dt><dd><code>{b.crs}</code></dd></div>
        <div><dt>Map drawn in</dt><dd>Web Mercator (the basemap's projection)</dd></div>
      </dl>
    </section>
  );
}

/** Checks as one booktabs table, in the order given. */
export function CheckList(props: { rows: CheckRow[] }) {
  return (
    <ul className="check-list">
      {props.rows.map((r) => {
        const clauses = measureClauses(r.measured);
        return (
          <li key={r.check} className={`check check-${r.result.toLowerCase()}`}>
            <div className="check-head">
              <h3>{checkName(r.check)}</h3>
              <Status result={r.result} />
            </div>
            {clauses.length > 1 ? (
              <ul className="measured">{clauses.map((c, i) => <li key={i}>{c}</li>)}</ul>
            ) : (
              <p className="measured">{clauses[0] ?? ""}</p>
            )}
            {r.detail ? <Detail text={r.detail} /> : null}
            <p className="reference"><span className="ref-label">Reference:</span> {r.reference}</p>
          </li>
        );
      })}
    </ul>
  );
}

/** The frame checks sheet: the rows from GET /api/checks (App loads them), the study area and the boundaries. */
export function ChecksPanel(props: {
  rows: CheckRow[] | null;
  error: string | null;
  studyArea: StudyArea | null;
  level0Name: string;
  /** The header's facts, shown here where the header hides them. */
  facts: string[];
  boundaries: Boundaries | null;
  titleRef: Ref<HTMLHeadingElement>;
  size?: SheetSize;
  onRetry: () => void;
  onClose: () => void;
}) {
  const rows = props.rows ? sortChecks(props.rows) : null;
  return (
    <Sheet className="checks" labelledBy="checks-title" busy={!props.rows && !props.error} size={props.size}
      head={<SheetHead kicker={rows ? summariseChecks(rows).tally : props.error ? "Not loaded" : "Running"} title="Frame checks"
        titleId="checks-title" titleRef={props.titleRef} closeLabel="Close the checks" onClose={props.onClose}
        size={props.size} what="checks" />}>
      <AboutFrame facts={props.facts} />
      {props.error && <Failure text={`The checks could not be loaded: ${props.error}`} onRetry={props.onRetry} />}
      {!rows && !props.error && <><p className="visually-hidden">Running the checks.</p><Skeleton rows={6} /></>}
      {rows && <CheckList rows={rows} />}
      {rows && <p className="note checks-scope">Each check compares the boundary file with itself; no figure
        from outside it is compared.</p>}
      {props.studyArea && <StudyAreaSection studyArea={props.studyArea} level0Name={props.level0Name} />}
      {props.boundaries && <SourcesSection boundaries={props.boundaries} />}
    </Sheet>
  );
}
