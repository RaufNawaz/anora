// The address hash: level, centre, zoom and the selection.
//   #level=2&at=69.31,30.12&z=5.4&unit=PK101
//   #level=hexagons&at=...&z=...&cell=862a1072fffffff
//   #level=2&...&layer=pop:density                       one dataset column on the map
//   #level=2&...&mode=compare&cols=pop:density,pop:wells  compare two (or mode=composite, 2 or more)
//   layer=none: nothing drawn. With none of layer, mode, cols the map keeps what it shows (an
//   address written before these fields existed, or a link to a place).
//   #level=2&...&view=log                                the open section's tab (Rail.tsx, App's
//   sections); without it no section is opened (every address written before the rail).
//
// Deliberate navigation (a level change, a selection) adds a history entry with pushState, so
// Back and Forward step through it; panning and zooming only rewrite the current entry with
// replaceState. Neither fires hashchange or popstate. The app listens to both, so Back, Forward
// and a link pasted into an open tab are read back in (see App).

import type { Selection } from "./types";

export type LevelKey = number | "hexagons";

export interface HashState {
  level?: LevelKey;
  center?: [number, number];
  zoom?: number;
  unit?: string;
  cell?: string;
  /** What the map draws: one column, two compared, or a composite; null: nothing. */
  map?: MapKey | null;
  /** The open section's tab, or the section where it has no tabs (App checks it is one). */
  view?: string;
}

export type Col = { key: string; column: string };
export type MapKey = { mode: "one"; cols: [Col] } | { mode: "compare"; cols: [Col, Col] } | { mode: "composite"; cols: Col[] };

/** A dataset key and a column, each escaped, so a ":" or "," in either survives. */
const colText = (c: Col) => `${encodeURIComponent(c.key)}:${encodeURIComponent(c.column)}`;

/** The raw (still escaped) value of a field: URLSearchParams would unescape the ":" and "," that
 * separate the parts of a layer. */
function rawParam(raw: string, name: string): string | null {
  const hit = raw.replace(/^#/, "").split("&").find((x) => x.startsWith(`${name}=`));
  return hit === undefined ? null : hit.slice(name.length + 1);
}

function parseCols(v: string | null): Col[] | null {
  if (!v) return null;
  const out: Col[] = [];
  for (const part of v.split(",")) {
    const [k, c, extra] = part.split(":");
    if (!k || !c || extra !== undefined) return null;
    try {
      out.push({ key: decodeURIComponent(k), column: decodeURIComponent(c) });
    } catch {
      return null;
    }
  }
  return out;
}

/** Whether two map choices would write the same hash (undefined and null differ). */
export function sameMap(a: MapKey | null | undefined, b: MapKey | null | undefined): boolean {
  return formatMap(a) === formatMap(b);
}

/** The map's part of an address ("" while it is not known); also a key for comparing two map choices. */
export function formatMap(m: MapKey | null | undefined): string {
  if (m === undefined) return "";
  if (m === null) return "layer=none";
  if (m.mode === "one") return `layer=${colText(m.cols[0])}`;
  return `mode=${m.mode}&cols=${m.cols.map(colText).join(",")}`;
}

/** The state in a hash; a field that is malformed or out of range is left out, not guessed. */
export function parseHash(raw: string): HashState {
  const out: HashState = {};
  const p = new URLSearchParams(raw.replace(/^#/, ""));
  const level = p.get("level");
  if (level === "hexagons") out.level = "hexagons";
  else if (level !== null && /^\d+$/.test(level)) out.level = Number(level);
  const at = p.get("at")?.split(",").map(Number);
  if (at && at.length === 2 && at.every(Number.isFinite)) {
    const [lon, lat] = at as [number, number];
    if (Math.abs(lat) <= 90 && Math.abs(lon) <= 360) out.center = [lon, lat];
  }
  const z = Number(p.get("z"));
  if (p.has("z") && Number.isFinite(z) && z >= 0 && z <= 24) out.zoom = z;
  const unit = p.get("unit");
  if (unit) out.unit = unit;
  const cell = p.get("cell");
  if (cell) out.cell = cell;
  const layer = rawParam(raw, "layer");
  const mode = p.get("mode");
  const cols = parseCols(rawParam(raw, "cols"));
  if (layer === "none") out.map = null;
  else if (layer) {
    const one = parseCols(layer);
    if (one?.length === 1) out.map = { mode: "one", cols: [one[0]!] };
  } else if (mode === "compare" && cols?.length === 2) out.map = { mode, cols: [cols[0]!, cols[1]!] };
  else if (mode === "composite" && cols && cols.length >= 2) out.map = { mode, cols };
  const view = p.get("view");
  if (view && /^[a-z]+$/.test(view)) out.view = view;
  return out;
}

/** The state in the address bar now. */
export function readHash(): HashState {
  return parseHash(window.location.hash);
}

/** The hash for a state, read back by parseHash (centre to 4 decimals, zoom to 2). */
export function formatHash(s: HashState): string {
  const parts: string[] = [];
  if (s.level !== undefined) parts.push(`level=${s.level}`);
  if (s.center) parts.push(`at=${s.center[0].toFixed(4)},${s.center[1].toFixed(4)}`);
  if (s.zoom !== undefined) parts.push(`z=${s.zoom.toFixed(2)}`);
  if (s.unit) parts.push(`unit=${encodeURIComponent(s.unit)}`);
  if (s.cell) parts.push(`cell=${encodeURIComponent(s.cell)}`);
  if (s.map !== undefined) parts.push(formatMap(s.map));
  if (s.view) parts.push(`view=${s.view}`);
  return parts.length ? `#${parts.join("&")}` : "";
}

/** Write the hash: "push" adds a history entry, "replace" rewrites the current one. Returns the
 * hash now in the address bar. */
export function writeHash(s: HashState, mode: "push" | "replace"): string {
  const hash = formatHash(s);
  if (hash !== window.location.hash) {
    const href = `${window.location.pathname}${window.location.search}${hash}`;
    if (mode === "push") history.pushState(null, "", href);
    else history.replaceState(null, "", href);
  }
  return window.location.hash;
}

/** Level and selection, as one comparable key: a change of it is a step in the history. */
export function navKey(level: LevelKey | null, s: Selection): string {
  const sel = s === null ? "" : s.kind === "unit" ? `u:${s.level}:${s.id}` : `c:${s.id}`;
  return `${level}|${sel}`;
}

export function sameSelection(a: Selection, b: Selection): boolean {
  return navKey(0, a) === navKey(0, b);
}
