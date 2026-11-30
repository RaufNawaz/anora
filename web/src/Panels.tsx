// The card (a unit or a hexagon) and the checks panel. Both are sheets: docked to the side on
// a wide screen, to the bottom on a narrow one, where they can be grown to most of the map.
import type { ReactNode, Ref } from "react";
import { ChevronDown, ChevronUp, CircleCheck, OctagonX, TriangleExclamationPoint, X } from "lucide-react";
import type { CheckResult, CheckRow, StudyArea, UnitCard } from "./api";
import { altNames, area, capitalise, checkName, count, levelLabel, measureClauses, plural, sortChecks, tidyMeasure } from "./format";

const LIST_OPEN_LIMIT = 12;

/** The narrow-screen control that grows a bottom sheet to most of the map and back. */
export interface SheetSize {
  expanded: boolean;
  onToggle: () => void;
}

function SheetHead(props: {
  kicker: string;
  title: string;
  titleId: string;
  titleRef?: Ref<HTMLHeadingElement>;
  closeLabel: string;
  onClose: () => void;
  size?: SheetSize;
  what: string;
  extra?: ReactNode;
}) {
  const grow = props.size?.expanded ? `Show less of the ${props.what}` : `Show more of the ${props.what}`;
  return (
    <div className="sheet-head">
      <div className="sheet-title">
        <p className="kicker">{props.kicker}</p>
        <h2 id={props.titleId} tabIndex={-1} ref={props.titleRef}>{props.title}</h2>
        {props.extra}
      </div>
      <div className="sheet-buttons">
        {props.size && (
          <button type="button" className="icon-btn sheet-grow" aria-label={grow} title={grow}
            aria-expanded={props.size.expanded} onClick={props.size.onToggle}>
            {props.size.expanded ? <ChevronDown size={18} aria-hidden="true" /> : <ChevronUp size={18} aria-hidden="true" />}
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
function Failure(props: { text: string; onRetry?: () => void }) {
  return (
    <div className="failure" role="alert">
      <p className="error">{props.text}</p>
      {props.onRetry && <button type="button" className="btn" onClick={props.onRetry}>Try again</button>}
    </div>
  );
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
          {i > 0 && <span aria-hidden="true">{" · "}</span>}
          <bdi dir="auto">{n}</bdi>
          {i < names.length - 1 && <span className="visually-hidden">,</span>}
        </span>
      ))}
    </p>
  );
}

export function UnitCardView(props: {
  card: UnitCard | null;
  loading: boolean;
  error: string | null;
  titleRef: Ref<HTMLHeadingElement>;
  size?: SheetSize;
  onRetry: () => void;
  onPick: (id: string, level: number) => void;
  onClose: () => void;
}) {
  const { card } = props;
  if (!card) {
    return (
      <aside className="sheet card" aria-labelledby="card-title" aria-busy={props.loading}>
        <SheetHead kicker="Unit" title={props.error ? "Not loaded" : "Loading"} titleId="card-title"
          titleRef={props.titleRef} closeLabel="Close the card" onClose={props.onClose} size={props.size} what="card" />
        {props.error && <Failure text={`The card could not be loaded: ${props.error}`} onRetry={props.onRetry} />}
      </aside>
    );
  }
  const u = card.unit;
  const levelName = capitalise(u.level_name ?? `level ${u.level}`);
  const ch = card.children;
  const childLabel = ch.level !== null ? levelLabel(ch.level_name, ch.level_name_plural, 2) : null;
  return (
    <aside className="sheet card" aria-labelledby="card-title" aria-busy={props.loading}>
      <SheetHead kicker={levelName} title={u.name ?? u.unit_id} titleId="card-title" titleRef={props.titleRef}
        closeLabel="Close the card" onClose={props.onClose} size={props.size} what="card"
        extra={<AltNames raw={u.name_alt} />} />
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
        <div><dt>Hexagon cells</dt><dd className="num">{count(card.n_cells)}</dd></div>
        <div><dt>Identifier</dt><dd className="ident">{u.unit_id}</dd></div>
      </dl>
      {card.levels_with_this_id.length > 1 && (
        <p className="note">
          This identifier is also used at level{card.levels_with_this_id.length > 2 ? "s" : ""}{" "}
          {card.levels_with_this_id.filter((l) => l !== u.level).join(", ")}.
        </p>
      )}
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
    </aside>
  );
}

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
    <aside className="sheet card" aria-labelledby="card-title" aria-busy={props.loading}>
      <SheetHead kicker={`Hexagon, H3 resolution ${props.res}`} title={props.id} titleId="card-title"
        titleRef={props.titleRef} closeLabel="Close the card" onClose={props.onClose} size={props.size} what="card" />
      {props.loading ? (
        <p className="note">Loading the grid.</p>
      ) : props.nearest === null ? (
        <p className="note">This cell is not in the frame's grid.</p>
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
    </aside>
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
export function summariseChecks(rows: CheckRow[] | null): { text: string; tally: string; worst: CheckResult | null } {
  if (!rows) return { text: "Checks", tally: "", worst: null };
  const fail = rows.filter((r) => r.result === "FAIL").length;
  const warn = rows.filter((r) => r.result === "warn").length;
  const pass = rows.length - fail - warn;
  const tally = [fail && `${fail} FAIL`, warn && `${warn} warn`, pass && `${pass} pass`].filter(Boolean).join(", ");
  if (!fail && !warn) return { text: `${rows.length} checks: all pass`, tally, worst: "pass" };
  const attention = sortChecks(rows).filter((r) => r.result !== "pass");
  const first = attention[0]!;
  const more = attention.length - 1;
  return {
    text: `${checkName(first.check)}: ${first.result}${more ? `, ${more} more` : ""}`,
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
        {label ? <div><dt>Shown as</dt><dd>{label}</dd></div> : null}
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
  if (at < 0) return <p className="detail">{tidyMeasure(props.text)}</p>;
  const lead = props.text.slice(0, at).replace(/:\s*$/, "").trim();
  return (
    <p className="detail">
      {lead && <span className="detail-label">{capitalise(lead)} </span>}
      <code>{props.text.slice(at)}</code>
    </p>
  );
}

export function ChecksPanel(props: {
  rows: CheckRow[] | null;
  error: string | null;
  studyArea: StudyArea | null;
  level0Name: string;
  titleRef: Ref<HTMLHeadingElement>;
  size?: SheetSize;
  onRetry: () => void;
  onClose: () => void;
}) {
  const rows = props.rows ? sortChecks(props.rows) : null;
  return (
    <aside className="sheet checks" aria-labelledby="checks-title" aria-busy={!props.rows && !props.error}>
      <SheetHead kicker={rows ? summariseChecks(rows).tally : props.error ? "Not loaded" : "Running"} title="Frame checks"
        titleId="checks-title" titleRef={props.titleRef} closeLabel="Close the checks" onClose={props.onClose}
        size={props.size} what="checks" />
      {props.error && <Failure text={`The checks could not be loaded: ${props.error}`} onRetry={props.onRetry} />}
      {!rows && !props.error && <p className="note">Running the checks.</p>}
      {rows && (
        <ul className="check-list">
          {rows.map((r) => {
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
                <p className="reference"><span className="ref-label">Reference:</span> {tidyMeasure(r.reference)}</p>
              </li>
            );
          })}
        </ul>
      )}
      {props.studyArea && <StudyAreaSection studyArea={props.studyArea} level0Name={props.level0Name} />}
    </aside>
  );
}
