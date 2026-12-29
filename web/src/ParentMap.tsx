// Parent values a file spells differently from the frame ("West" where the frame says Westprovinz), in
// the match review (Data.tsx's MatchStep). Rauf's ruling on decision 18 (26 December 2026): one keystroke
// per parent value. Each row offers one mapping and lists, before the Enter, every key it would turn
// exact; Enter records it as one verdict with its author and those rows (POST /api/datasets/{key}/parents,
// src/anora/ingest/recipe.py map_parent), replayed on rebuild. The offers come from the server's exact
// names only; nothing is guessed, a value with no offer says so, and a name that is not exact still
// takes its own Enter in the rows below. x passes over an offer here without recording anything.
import { useEffect, useState, type KeyboardEvent } from "react";
import { apiUrl, get, request, send, WRITE_TOKEN, type MatchRow } from "./api";
import { plural } from "./format";

/** A unit one level up under which some of the value's keys are exact names, and those keys. */
export interface ParentChoice { unit_id: string; name: string; turns_exact: string[] }
/** A parent value naming no unit one level up, with keys still to decide (parent_proposals). */
export interface ParentValue { source_parent: string; rows: string[]; mapped: string; choices: ParentChoice[] }
/** A recorded mapping (matches/<key>.parents.json). */
export interface ParentMapping { source_parent: string; unit_id: string; rows: string[]; decided: string; by: string }
interface ParentsChange { rows: MatchRow[]; unresolved: number; parents: ParentValue[] }

const route = (key: string) => apiUrl(`/api/datasets/${encodeURIComponent(key)}/parents`);

export const parentsApi = {
  list: (key: string) => get<{ parents: ParentValue[]; maps: ParentMapping[] }>(route(key)),
  map: (key: string, sourceParent: string, unitId: string) =>
    send<ParentsChange & { verdict: ParentMapping; maps: ParentMapping[] }>("POST", route(key), { source_parent: sourceParent, unit_id: unitId }),
  unmap: (key: string, sourceParent: string) =>
    request<ParentsChange & { maps: ParentMapping[] }>("DELETE", `${route(key)}?source_parent=${encodeURIComponent(sourceParent)}`, { headers: { "X-Anora": WRITE_TOKEN } }),
};

const quoted = (xs: string[]) => xs.map((x) => `“${x}”`).join(", ");

export function ParentMap(props: {
  dataKey: string;
  /** The level above the keys', in words ("province"). */
  levelName: string;
  /** A unit one level up by its id, for a recorded mapping's line. */
  parentName: (id: string) => string;
  /** Changes when the keys still to decide change (a verdict below), so the offers are asked again. */
  version: number;
  disabled: boolean;
  /** Told when a mapping starts and ends being saved, so the rows below take no verdict meanwhile. */
  onSaving?: (saving: boolean) => void;
  onRows: (rows: MatchRow[], unresolved: number) => void;
  onError: (e: string | null) => void;
  announce: (text: string) => void;
}) {
  const [parents, setParents] = useState<ParentValue[] | null>(null);
  const [maps, setMaps] = useState<ParentMapping[]>([]);
  const [passed, setPassed] = useState<Set<string>>(new Set());
  const [saving, setSavingHere] = useState(false);
  const { dataKey, version } = props;
  const setSaving = (b: boolean) => { setSavingHere(b); props.onSaving?.(b); };

  useEffect(() => {
    let live = true;
    parentsApi.list(dataKey).then((d) => {
      if (!live) return;
      setParents(d.parents);
      setMaps(d.maps);
    }, () => live && setParents([]));
    return () => { live = false; };
  }, [dataKey, version]);

  if (!parents || (!parents.length && !maps.length)) return null;
  const busy = saving || props.disabled;

  async function map(v: ParentValue, c: ParentChoice) {
    setSaving(true);
    props.onError(null);
    try {
      const res = await parentsApi.map(dataKey, v.source_parent, c.unit_id);
      setParents(res.parents);
      setMaps(res.maps);
      props.onRows(res.rows, res.unresolved);
      props.announce(`“${v.source_parent}” mapped to ${c.name}, recorded as yours: ${res.verdict.rows.join(", ")} now exact. `
        + (res.unresolved ? `${plural(res.unresolved, "key")} still to decide.` : "Every key is decided; the dataset can be imported."));
    } catch (e) {
      props.onError((e as Error).message);
      props.announce(`Not mapped: ${(e as Error).message}`);
    } finally {
      setSaving(false);
    }
  }

  async function unmap(m: ParentMapping) {
    setSaving(true);
    props.onError(null);
    try {
      const res = await parentsApi.unmap(dataKey, m.source_parent);
      setParents(res.parents);
      setMaps(res.maps);
      props.onRows(res.rows, res.unresolved);
      props.announce(`The mapping of “${m.source_parent}” is undone: ${plural(res.rows.length, "key")} to decide again.`);
    } catch (e) {
      props.onError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  function onKey(e: KeyboardEvent<HTMLElement>, v: ParentValue, c: ParentChoice) {
    if (e.target !== e.currentTarget || e.altKey || e.ctrlKey || e.metaKey || e.repeat) return;
    if (e.key === "Enter") {
      e.preventDefault();
      if (!busy) void map(v, c);
    } else if (e.key === "Delete" || e.key === "x" || e.key === "X") {
      e.preventDefault();
      setPassed(new Set([...passed, rowKey(v, c)]));
      props.announce(`“${v.source_parent}” not mapped to ${c.name}; its keys are decided one by one.`);
    }
  }

  const unknown = parents.filter((v) => !v.mapped).map((v) => v.source_parent);
  const offers = parents.flatMap((v) => v.choices.map((c) => ({ v, c }))).filter(({ v, c }) => !passed.has(rowKey(v, c)));
  const none = parents.filter((v) => !v.choices.length && !v.mapped);
  return (
    <section className="match-group parent-map" aria-labelledby="mg-parents">
      <h3 id="mg-parents">Parent values</h3>
      {unknown.length > 0 && (
        <p className="note">The parent column has {plural(unknown.length, "value")} the frame does not: {quoted(unknown)}.
          Mapping one says which {props.levelName} it stands for in this file: one Enter, recorded as yours with the
          keys it turns exact, listed before. A name that is not exact still takes its own Enter below.</p>
      )}
      <ul className="match-list">
        {offers.map(({ v, c }) => (
          <li key={rowKey(v, c)} className="match-row parent-row is-pending" tabIndex={0} data-parent={v.source_parent}
            aria-label={`Map “${v.source_parent}” to ${c.name}? Turns exact: ${c.turns_exact.join(", ")}`} onKeyDown={(e) => onKey(e, v, c)}>
            <div className="match-head">
              <span className="match-key">Map “<bdi>{v.source_parent}</bdi>” → <b><bdi>{c.name}</bdi></b>?</span>
              <span className="match-state">{v.mapped ? "Mapped already; these keys are new" : "To decide"}</span>
            </div>
            <p className="match-note turns-exact">Turns exact: {c.turns_exact.map((k, i) => <span key={k}>{i ? ", " : ""}<bdi>{k}</bdi></span>)}</p>
            <div className="unit-pick">
              <button type="button" className="btn btn-small btn-primary" disabled={busy} onClick={() => void map(v, c)}>
                Map, recorded as yours<span className="visually-hidden"> (Enter on the row)</span></button>
              <button type="button" className="btn btn-small" disabled={busy}
                onClick={() => setPassed(new Set([...passed, rowKey(v, c)]))}>No<span className="visually-hidden"> (x on the row)</span></button>
            </div>
          </li>
        ))}
        {none.map((v) => (
          <li key={`none-${v.source_parent}`} className="match-row parent-row" tabIndex={0} data-parent={v.source_parent}>
            <span className="match-key">“<bdi>{v.source_parent}</bdi>”</span>: no {props.levelName} in the frame to map it to;
            its {plural(v.rows.length, "key")} {v.rows.length === 1 ? "is" : "are"} decided one by one.
          </li>
        ))}
        {maps.map((m) => (
          <li key={`${m.source_parent}-${m.decided}`} className="match-row parent-row is-decided" data-parent={m.source_parent}>
            <div className="match-head">
              <span className="match-key">“<bdi>{m.source_parent}</bdi>” → <b><bdi>{props.parentName(m.unit_id)}</bdi></b> <span className="muted">({m.unit_id})</span></span>
              <span className="match-state is-decided">Mapped by <span className="match-by seal-soft">{m.by || "a person"}{m.decided ? ` on ${m.decided.slice(0, 10)}` : ""}</span></span>
            </div>
            <p className="match-note">Decided: {m.rows.join(", ")}</p>
            <div className="unit-pick">
              <button type="button" className="btn btn-small" disabled={busy} onClick={() => void unmap(m)}>Undo this mapping</button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

const rowKey = (v: ParentValue, c: ParentChoice) => `${v.source_parent}\u0000${c.unit_id}`;
