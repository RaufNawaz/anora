// The card (a unit or a hexagon) and the checks panel. Both are sheets: docked to the side on
// a wide screen, to the bottom on a narrow one.
import type { ReactNode, Ref } from "react";
import { CircleCheck, OctagonX, TriangleExclamationPoint, X } from "lucide-react";
import type { CheckResult, CheckRow, StudyArea, UnitCard } from "./api";
import { area, capitalise, checkName, count, levelLabel } from "./format";

const LIST_OPEN_LIMIT = 12;

function SheetHead(props: {
  kicker: string;
  title: string;
  titleId: string;
  titleRef?: Ref<HTMLHeadingElement>;
  closeLabel: string;
  onClose: () => void;
  extra?: ReactNode;
}) {
  return (
    <div className="sheet-head">
      <div className="sheet-title">
        <p className="kicker">{props.kicker}</p>
        <h2 id={props.titleId} tabIndex={-1} ref={props.titleRef}>{props.title}</h2>
        {props.extra}
      </div>
      <button type="button" className="icon-btn" aria-label={props.closeLabel} title={props.closeLabel}
        onClick={props.onClose}>
        <X size={18} aria-hidden="true" />
      </button>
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

export function UnitCardView(props: {
  card: UnitCard | null;
  loading: boolean;
  error: string | null;
  titleRef: Ref<HTMLHeadingElement>;
  onPick: (id: string, level: number) => void;
  onClose: () => void;
}) {
  const { card } = props;
  if (!card) {
    return (
      <aside className="sheet card" aria-labelledby="card-title" aria-busy={props.loading}>
        <SheetHead kicker="Unit" title={props.error ? "Not found" : "Loading"} titleId="card-title"
          titleRef={props.titleRef} closeLabel="Close the card" onClose={props.onClose} />
        {props.error && <p className="error">{props.error}</p>}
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
        closeLabel="Close the card" onClose={props.onClose}
        extra={u.name_alt ? <p className="alt" lang="und">{u.name_alt}</p> : null} />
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
  onPick: (id: string, level: number) => void;
  onClose: () => void;
}) {
  return (
    <aside className="sheet card" aria-labelledby="card-title">
      <SheetHead kicker={`Hexagon, H3 resolution ${props.res}`} title={props.id} titleId="card-title"
        titleRef={props.titleRef} closeLabel="Close the card" onClose={props.onClose} />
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

export function summariseChecks(rows: CheckRow[] | null): { text: string; worst: CheckResult | null } {
  if (!rows) return { text: "Checks", worst: null };
  const fail = rows.filter((r) => r.result === "FAIL").length;
  const warn = rows.filter((r) => r.result === "warn").length;
  if (!fail && !warn) return { text: `${rows.length} checks: all pass`, worst: "pass" };
  const parts = [];
  if (fail) parts.push(`${fail} FAIL`);
  if (warn) parts.push(`${warn} warn`);
  return { text: parts.join(", "), worst: fail ? "FAIL" : "warn" };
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

/** The study area recorded beside the frame: which level-0 rows of the source it was built from. */
function StudyAreaSection(props: { studyArea: StudyArea; level0Label: string }) {
  const sa = props.studyArea;
  return (
    <section className="study-area" aria-labelledby="study-area-title">
      <h3 id="study-area-title">Study area</h3>
      <p className="note">The {props.level0Label.toLowerCase()} rows of the boundary file this frame was built from.</p>
      <dl className="facts">
        <div><dt>Included</dt><dd><StudyAreaRows rows={sa.level0_included} /></dd></div>
        <div><dt>Excluded</dt><dd><StudyAreaRows rows={sa.level0_excluded} /></dd></div>
        {sa.note ? <div><dt>Note</dt><dd>{sa.note}</dd></div> : null}
      </dl>
    </section>
  );
}

export function ChecksPanel(props: {
  rows: CheckRow[] | null;
  error: string | null;
  studyArea: StudyArea | null;
  level0Label: string;
  titleRef: Ref<HTMLHeadingElement>;
  onClose: () => void;
}) {
  return (
    <aside className="sheet checks" aria-labelledby="checks-title" aria-busy={!props.rows && !props.error}>
      <SheetHead kicker={props.rows ? summariseChecks(props.rows).text : "Running"} title="Frame checks" titleId="checks-title" titleRef={props.titleRef}
        closeLabel="Close the checks" onClose={props.onClose} />
      {props.studyArea && <StudyAreaSection studyArea={props.studyArea} level0Label={props.level0Label} />}
      {props.error && <p className="error">{props.error}</p>}
      {!props.rows && !props.error && <p className="note">Running the checks.</p>}
      {props.rows && (
        <ul className="check-list">
          {props.rows.map((r) => (
            <li key={r.check} className={`check check-${r.result.toLowerCase()}`}>
              <div className="check-head">
                <h3>{checkName(r.check)}</h3>
                <Status result={r.result} />
              </div>
              <p className="measured">{r.measured}</p>
              <p className="reference"><span className="ref-label">Reference:</span> {r.reference}</p>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}
