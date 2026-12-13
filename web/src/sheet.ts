// The phone's bottom sheet: three heights it rests at, as fractions of the map area. app.css
// draws the same heights (.dock-peek, .dock-half, .dock-full); keep the two in step.

export type Snap = "peek" | "half" | "full";

/** Below this width the sheets dock to the bottom as this sheet (app.css and the other stylesheets use the same 719px). */
export const NARROW = "(max-width: 719px)";

export function isNarrow(): boolean {
  return window.matchMedia?.(NARROW).matches ?? false;
}

/** The heights in the order the button cycles through them. */
export const SNAPS: Snap[] = ["peek", "half", "full"];

/** A short window (the page scrolls there and the map is short): the full sheet leaves 12 px of
 * map instead of 120. Matches the max-height: 560px rule in app.css. */
const SHORT = "(max-height: 560px)";

/** Each height in px for a map area `h` px tall: about a quarter, half, and all but 120 px. */
export function snapHeights(h: number): Record<Snap, number> {
  const short = window.matchMedia?.(SHORT).matches ?? false;
  const half = Math.round(h * 0.5);
  return {
    peek: Math.round(h * 0.25),
    half,
    full: Math.max(half, Math.round(h - (short ? 12 : 120))),
  };
}

/** The next height for the button: peek, half, full, then back to peek. */
export function nextSnap(s: Snap): Snap {
  return SNAPS[(SNAPS.indexOf(s) + 1) % SNAPS.length]!;
}

/** The height a drag released at `px` comes to rest at. */
export function nearestSnap(px: number, heights: Record<Snap, number>): Snap {
  let best: Snap = "half";
  for (const s of SNAPS) if (Math.abs(heights[s] - px) < Math.abs(heights[best] - px)) best = s;
  return best;
}
