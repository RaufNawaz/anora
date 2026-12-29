// What the map follows (docs/PLAN_1_0.md 0.2; Move 5 of docs/VISION_1_0.md): the open column's subject. Explore at a
// level draws that level and its variable; a result draws its test's outcome at the test's level, with the test's
// residuals on a toggle. The one-line header says "Following: <test id> / <variable>", with a pin that keeps the map
// as it is while the column changes. App applies it; an outcome the plan blinds is never drawn (App's blinded list,
// read through Data.tsx's blindedColumn, as the server's plan_routes.py blinds it).
import { useEffect, useRef, useState, type RefObject } from "react";
import { Diff, LocateFixed, Pin, PinOff } from "lucide-react";
import type { Entry, TestId, Variables } from "./api";
import { blindedColumn } from "./Data";
import type { Col, LevelKey, MapKey } from "./hash";

export interface Follow {
  /** The column it comes from: the Explore view, or a result (the test shown). */
  from: "explore" | "result";
  /** The test's id (a result), else null. */
  id: TestId | null;
  /** The variables in words, as the column names them. */
  label: string;
  /** The level the column works at. */
  level: LevelKey;
  /** The dataset columns to draw, as imported (no transform): one, two compared, or none (`why` says why). */
  cols: Col[];
  /** Why nothing is drawn but the level (a variable with no layer, a test at the hexagons), else null. */
  why: string | null;
}

/** One key for a Follow: a change of it is something new to draw. */
export const followKey = (f: Follow | null) => (f ? JSON.stringify([f.from, f.id, f.level, f.cols]) : "");

/** A test's id as the line writes it: "sample-3", or "#3" for a number. */
export const testName = (id: TestId) => (typeof id === "number" ? `#${id}` : id);

/** Why what is followed is not drawn but its level: a column the plan blinds (Data.tsx's blindedColumn, as the server
 * blinds it), or its own why; null when it is drawn. */
export function notDrawn(f: Follow, blinded: string[] | null): string | null {
  return f.cols.map((c) => blindedColumn(blinded ?? [], c)).find(Boolean) ?? f.why;
}

/** Whether the map still shows what is followed (a column drawn by hand since ends the line until the next). */
export function stillShown(f: Follow, blinded: string[] | null, m: { kinds: boolean; residual: TestId | null; multi: MapKey | null; drawn: Col | null }): boolean {
  if (m.kinds) return false;
  if (m.residual !== null) return m.residual === f.id;
  if (notDrawn(f, blinded)) return !m.multi && !m.drawn;
  const [a, b] = f.cols;
  if (b) return m.multi?.mode === "compare" && JSON.stringify(m.multi.cols) === JSON.stringify([a, b]);
  return !m.multi && m.drawn?.key === a!.key && m.drawn.column === a!.column;
}

/** Call `refit` each time the stage's size or the open section's panel's changes after the first (a section opened,
 * closed or snapped; a panel floating over the map leaves the stage's size as it was). */
export function useRefit(stage: RefObject<HTMLElement | null>, ready: boolean, refit: () => void) {
  const [size, setSize] = useState("");
  useEffect(() => {
    const s = stage.current;
    if (!s) return;
    const panel = document.getElementById("section-panel");
    const box = (e: HTMLElement | null) => (e ? `${e.offsetWidth}x${e.offsetHeight}` : "");
    const ro = new ResizeObserver(() => setSize(`${box(s)} ${box(panel)}`));
    ro.observe(s);
    if (panel) ro.observe(panel);
    return () => ro.disconnect();
  }, [stage, ready]);
  const last = useRef("");
  const latest = useRef(refit);
  latest.current = refit;
  useEffect(() => {
    const first = !last.current;
    if (!size || size === last.current) return;
    last.current = size;
    if (!first) latest.current();
  }, [size]);
}

/** The level a unit of analysis is at: its frame level, or the hexagons. */
export function levelOfUnit(vars: Variables, unit: string): LevelKey {
  const u = vars.units.find((z) => z.key === unit);
  return !u || u.key === "hex" || u.level === null ? "hexagons" : u.level;
}

/** What a result follows: the test's outcome at its level (null for a test that did not run). */
export function followOfEntry(e: Entry, vars: Variables): Follow | null {
  const y = e.spec?.y;
  if (e.error || !y) return null;
  const v = vars.variables.find((z) => z.key === y.key);
  const level = levelOfUnit(vars, e.spec.unit);
  const layer = v?.layer ?? null;
  return {
    from: "result", id: e.id, label: v?.label ?? y.key, level,
    cols: layer && level !== "hexagons" ? [{ key: layer, column: y.key }] : [],
    why: level === "hexagons" ? "a dataset is not drawn on the hexagons" : layer ? null : "its outcome has no dataset layer to draw",
  };
}

/** The header's line: what the map follows, the residuals toggle of a result, and the pin. */
export function FollowLine(props: {
  follow: Follow;
  pinned: boolean;
  onPin: () => void;
  /** Why the outcome is not drawn (blinded by the plan, or the follow's own why), else null. */
  notDrawn: string | null;
  /** A result's residuals drawn now, and the toggle (for a result only). */
  residualsOn: boolean;
  onResiduals: () => void;
}) {
  const f = props.follow;
  const cannot = f.level === "hexagons" ? "Hexagon residuals are not drawn as a map; the result's plot shows them"
    : props.notDrawn && !f.why ? "The outcome is blinded until the plan is sealed" : null;
  const residuals = f.from === "result" ? { on: props.residualsOn, cannot, onToggle: props.onResiduals } : null;
  const who = f.id !== null ? testName(f.id) : "Explore";
  const head = props.pinned ? "Pinned" : "Following";
  const what = residuals?.on ? `residuals of ${f.label}` : f.label;
  const title = `${head}: ${who} / ${what}${props.notDrawn && !residuals?.on ? ` (not drawn: ${props.notDrawn})` : ""}.`
    + (props.pinned ? " The map stays as it is while the columns change." : " The map draws what the open column shows, as imported (untransformed).");
  return (
    <div className="following" role="group" aria-label="What the map follows">
      <span className="following-icon" title={title} aria-hidden="true"><LocateFixed size={15} /></span>
      <span className="following-text" title={title}>
        <span className="following-head">{head}:</span> <span className="following-what">{who} / {what}</span>
        {props.notDrawn && !residuals?.on && <span className="visually-hidden"> (not drawn: {props.notDrawn})</span>}
      </span>
      {residuals && (
        <button type="button" className="btn btn-small following-resid" aria-pressed={residuals.on}
          disabled={!!residuals.cannot} onClick={residuals.onToggle}
          title={residuals.cannot ?? (residuals.on ? "Draw the outcome again" : "Draw the test's residuals in standard deviations")}>
          <Diff size={15} aria-hidden="true" /><span className="following-resid-text">Residuals</span>
        </button>
      )}
      <button type="button" className="icon-btn following-pin" aria-pressed={props.pinned} onClick={props.onPin}
        aria-label={props.pinned ? "Unpin the map: follow the open column again" : "Pin the map: keep it as it is while the column changes"}
        title={`${title} ${props.pinned ? "Unpin: follow the open column again." : "Pin: keep the map as it is."}`}>
        {props.pinned ? <PinOff size={15} aria-hidden="true" /> : <Pin size={15} aria-hidden="true" />}
      </button>
    </div>
  );
}
