// The find box above the map: a unit by name at a numbered level, or a hexagon by its H3 id.
import { useEffect, useMemo, useState, type FormEvent, type RefObject } from "react";
import { cellToParent, getResolution, isValidCell } from "h3-js";
import type { UnitRow } from "./api";
import { altNames, count, folded } from "./format";
import type { LevelKey } from "./hash";
import { announce } from "./Toasts";

/** How many matches the find box lists when a name is not unique. */
const FIND_LIST_LIMIT = 8;

interface FindOption {
  id: string;
  label: string;
  display: string;
  name: string;
  alts: string[];
}

/** The find box: a unit by name at a numbered level, or a hexagon by its H3 id. What is typed, its note and its
 * matches are the box's own state, so a keystroke re-renders the box and not the app; App remounts it for each
 * level, which clears it. */
export default function FindBox(props: {
  level: LevelKey;
  /** The level's names (a numbered level). */
  units?: Map<string, UnitRow>;
  inputRef: RefObject<HTMLInputElement | null>;
  what: string;
  placeholder: string;
  /** The level's name and its plural, in lower case. */
  lname: string;
  many: string;
  h3Res: number;
  /** The grid's cells, once it has loaded. */
  grid: Map<string, number> | null;
  onUnit: (id: string, level: number) => void;
  onCell: (id: string) => void;
  /** Bumped each time a unit is picked anywhere (a card, the palette): closes the list of matches. */
  picks: number;
}) {
  const { level } = props;
  const [find, setFind] = useState("");
  const [findNote, setFindNote] = useState<string | null>(null);
  const [findMatches, setFindMatches] = useState<{ options: FindOption[]; more: number } | null>(null);
  useEffect(() => setFindMatches(null), [props.picks]);

  const findOptions: FindOption[] = useMemo(() => [...(props.units?.values() ?? [])]
    .map((r) => ({
      id: r.unit_id,
      label: `${r.name ?? r.unit_id} (${r.unit_id})`,
      display: r.name ?? r.unit_id,
      name: folded(r.name ?? ""),
      alts: altNames(r.name_alt).map(folded),
    }))
    .sort((a, b) => a.label.localeCompare(b.label)), [props.units]);

  // The option list is the same element between renders unless the options change, so React
  // does not walk 2,347 options on every keystroke.
  const datalist = useMemo(() => (
    <datalist id="find-options">
      {findOptions.map((o) => <option key={o.id} value={o.label} />)}
    </datalist>
  ), [findOptions]);

  /** Units whose name (or recorded other name, or id) matches: exactly, else by its start, else
   * anywhere in it. Accents and case are ignored. */
  function matchUnits(value: string): FindOption[] {
    const v = value.trim();
    const f = folded(v);
    if (!f) return [];
    const exact = findOptions.filter((o) => o.label === v || o.name === f || o.id.toLowerCase() === f || o.alts.includes(f));
    if (exact.length) return exact;
    const start = findOptions.filter((o) => o.name.startsWith(f) || o.alts.some((a) => a.startsWith(f)));
    if (start.length) return start;
    return findOptions.filter((o) => o.name.includes(f) || o.alts.some((a) => a.includes(f)));
  }

  function noteFind(text: string) {
    setFindNote(text);
    announce(text);
  }

  function goToUnit(id: string, lv: number) {
    setFind("");
    setFindNote(null);
    setFindMatches(null);
    props.onUnit(id, lv);
  }

  function findUnit(value: string) {
    if (typeof level !== "number") return;
    const v = value.trim();
    if (!v) return;
    const hits = matchUnits(v);
    if (hits.length === 1) {
      goToUnit(hits[0]!.id, level);
      return;
    }
    if (!hits.length) {
      setFindMatches(null);
      noteFind(`No ${props.lname} named “${v}”.`);
      return;
    }
    setFindNote(null);
    setFindMatches({ options: hits.slice(0, FIND_LIST_LIMIT), more: Math.max(0, hits.length - FIND_LIST_LIMIT) });
    announce(`${count(hits.length)} ${props.many} match “${v}”. Choose one from the list below the find box.`);
  }

  function findCell(value: string) {
    const raw = value.trim().toLowerCase();
    if (!raw) return;
    let valid = false;
    try {
      valid = isValidCell(raw);
    } catch {
      valid = false;
    }
    if (!valid) {
      noteFind(`“${value.trim()}” is not an H3 hexagon id.`);
      return;
    }
    const res = props.h3Res;
    const r = getResolution(raw);
    if (r < res) {
      noteFind(`That is a resolution ${r} hexagon; this grid's hexagons are resolution ${res}.`);
      return;
    }
    const id = r > res ? cellToParent(raw, res) : raw;
    if (!props.grid) {
      noteFind("The hexagon grid is still loading. Try again in a moment.");
      return;
    }
    if (!props.grid.has(id)) {
      noteFind(`Hexagon ${id} is not in this frame's grid.`);
      return;
    }
    setFindNote(null);
    setFind("");
    props.onCell(id);
  }

  function onFindSubmit(e: FormEvent) {
    e.preventDefault();
    if (level === "hexagons") findCell(find);
    else findUnit(find);
  }

  return (
    <form className="find" role="search" onSubmit={onFindSubmit}>
      <label htmlFor="find-input" className="visually-hidden">Find {props.what}</label>
      <input id="find-input" ref={props.inputRef} type="search" value={find} autoComplete="off" spellCheck={false}
        list={typeof level === "number" ? "find-options" : undefined}
        placeholder={props.placeholder} aria-keyshortcuts="/"
        aria-describedby={findNote ? "find-note" : undefined}
        onKeyDown={(e) => {
          if (e.key !== "Escape") return;
          // Esc belongs to the box: it clears it and never closes a sheet.
          e.preventDefault();
          setFind("");
          setFindNote(null);
          setFindMatches(null);
        }}
        onChange={(e) => {
          const v = e.target.value;
          setFind(v);
          setFindNote(null);
          setFindMatches(null);
          // A pick from the option list goes straight to the unit.
          if (typeof level === "number") {
            const hit = findOptions.find((o) => o.label === v);
            if (hit) goToUnit(hit.id, level);
          }
        }} />
      <kbd className="find-key" aria-hidden="true">/</kbd>
      {typeof level === "number" && datalist}
      {findNote && <p id="find-note" className="find-note">{findNote}</p>}
      {findMatches && typeof level === "number" && (
        <div className="find-matches">
          <ul aria-label="Matches">
            {findMatches.options.map((o) => (
              <li key={o.id}>
                <button type="button" className="find-match" onClick={() => goToUnit(o.id, level)}>
                  {o.display} <span className="muted">({o.id})</span>
                </button>
              </li>
            ))}
          </ul>
          {findMatches.more > 0 && <p className="note">and {count(findMatches.more)} more: type more of the name.</p>}
        </div>
      )}
    </form>
  );
}
