// The address hash: level, centre, zoom and the selection.
//   #level=2&at=69.31,30.12&z=5.4&unit=PK101
//   #level=hexagons&at=...&z=...&cell=862a1072fffffff
//
// Deliberate navigation (a level change, a selection) adds a history entry with pushState, so
// Back and Forward step through it; panning and zooming only rewrite the current entry with
// replaceState. Neither fires hashchange or popstate. The app listens to both, so Back, Forward
// and a link pasted into an open tab are read back in (see App).

export type LevelKey = number | "hexagons";

export interface HashState {
  level?: LevelKey;
  center?: [number, number];
  zoom?: number;
  unit?: string;
  cell?: string;
}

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
  return out;
}

export function readHash(): HashState {
  return parseHash(window.location.hash);
}

export function formatHash(s: HashState): string {
  const parts: string[] = [];
  if (s.level !== undefined) parts.push(`level=${s.level}`);
  if (s.center) parts.push(`at=${s.center[0].toFixed(4)},${s.center[1].toFixed(4)}`);
  if (s.zoom !== undefined) parts.push(`z=${s.zoom.toFixed(2)}`);
  if (s.unit) parts.push(`unit=${encodeURIComponent(s.unit)}`);
  if (s.cell) parts.push(`cell=${encodeURIComponent(s.cell)}`);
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
