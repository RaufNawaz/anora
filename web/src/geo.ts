// Small helpers shared by App and MapView: a hexagon's bounding box, and work put off until the browser is idle.
import { cellToBoundary } from "h3-js";
import type { BBox } from "./types";

/** An H3 cell's bounding box [west, south, east, north], or null for an id h3 cannot read. */
export function cellBBox(cell: string): BBox | null {
  try {
    const ring = cellToBoundary(cell, true);
    const lngs = ring.map((p) => p[0]!);
    const lats = ring.map((p) => p[1]!);
    return [Math.min(...lngs), Math.min(...lats), Math.max(...lngs), Math.max(...lats)];
  } catch {
    return null;
  }
}

/** Run `fn` when the browser is idle, at the latest after `timeout` ms (or after `fallback` ms where it cannot say);
 * returns a cancel. */
export function whenIdle(fn: () => void, timeout: number, fallback: number): () => void {
  const w = window as unknown as {
    requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number;
    cancelIdleCallback?: (id: number) => void;
  };
  if (w.requestIdleCallback && w.cancelIdleCallback) {
    const id = w.requestIdleCallback(fn, { timeout });
    return () => w.cancelIdleCallback!(id);
  }
  const id = window.setTimeout(fn, fallback);
  return () => window.clearTimeout(id);
}
