// The address hash: level, centre, zoom and the selection. Read once on load, then written with
// history.replaceState (no history entries, no hashchange loop).
//   #level=2&at=69.31,30.12&z=5.4&unit=PK101
//   #level=hexagons&at=...&z=...&cell=862a1072fffffff

export type LevelKey = number | "hexagons";

export interface HashState {
  level?: LevelKey;
  center?: [number, number];
  zoom?: number;
  unit?: string;
  cell?: string;
}

export function readHash(): HashState {
  const out: HashState = {};
  const p = new URLSearchParams(window.location.hash.replace(/^#/, ""));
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

export function writeHash(s: HashState): void {
  const parts: string[] = [];
  if (s.level !== undefined) parts.push(`level=${s.level}`);
  if (s.center) parts.push(`at=${s.center[0].toFixed(4)},${s.center[1].toFixed(4)}`);
  if (s.zoom !== undefined) parts.push(`z=${s.zoom.toFixed(2)}`);
  if (s.unit) parts.push(`unit=${encodeURIComponent(s.unit)}`);
  if (s.cell) parts.push(`cell=${encodeURIComponent(s.cell)}`);
  const hash = parts.length ? `#${parts.join("&")}` : "";
  if (hash !== window.location.hash) {
    history.replaceState(null, "", `${window.location.pathname}${window.location.search}${hash}`);
  }
}
