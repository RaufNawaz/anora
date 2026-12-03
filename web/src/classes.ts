// The choropleth's classes of one column: quantiles (the default), equal intervals, natural breaks
// (Fisher–Jenks) or standard deviations from the mean, as GeoDa and PySAL's mapclassify draw them. Pure: no React, so node can run it
// (web/scripts/classes.check.ts checks it against mapclassify).

/** The number of classes the map draws. */
export const CLASSES = 5;

export type ClassMethod = "quantile" | "equal" | "jenks" | "sd";

/** The methods in the order and words the class picker shows them. */
export const CLASS_METHODS: { value: ClassMethod; label: string }[] = [
  { value: "quantile", label: "Quantiles" },
  { value: "equal", label: "Equal intervals" },
  { value: "jenks", label: "Natural breaks (Fisher–Jenks)" },
  { value: "sd", label: "Standard deviations from the mean" },
];

/** The standard-deviation classes in words, lowest first (each keeps its place on the diverging palette). */
const SD_NAMES = ["2 sd or more below the mean", "1 to 2 sd below", "Within 1 sd of the mean", "1 to 2 sd above", "2 sd or more above"];

export interface Classes {
  /** Each class's lower bound (a value in the data), lowest first; a class runs to the next bound. */
  breaks: number[];
  max: number;
  /** The palette step (1-5, --data-<n>) of each class: spread over the palette when ties or empty
   * intervals leave fewer than five classes. */
  steps: number[];
  units: string[][];
  /** Units at the level with no value (no row, a row left out, or an empty cell). */
  noData: string[];
  method: ClassMethod;
  /** The tokens steps index: --data-<n>, or --div-<n> for standard deviations (below and above the mean). */
  palette: "data" | "div";
}

/** Above this many values natural breaks are fitted to this many evenly spaced order statistics
 * (the minimum and maximum among them): the exact fit is O(k n²). */
export const JENKS_MAX = 3000;

/** Upper bounds (inclusive, the last the maximum) of Fisher's (1958) optimal classes of sorted values:
 * the least within-class sum of squares. mapclassify's _fisher_jenks_means, in float64. */
export function fisherJenks(sorted: number[], k: number): number[] {
  const n = sorted.length;
  const distinct = [...new Set(sorted)];
  if (distinct.length <= k) return distinct;          // the trace-back needs more distinct values than classes
  const lower = Array.from({ length: n + 1 }, () => new Int32Array(k + 1));
  const cost = Array.from({ length: n + 1 }, (_, l) => new Float64Array(k + 1).fill(l >= 2 ? Infinity : 0));
  lower[1]!.fill(1, 1);
  for (let l = 2; l <= n; l++) {
    let s1 = 0, s2 = 0, w = 0, v = 0;
    for (let m = 1; m <= l; m++) {
      const i3 = l - m + 1;
      const val = sorted[i3 - 1]!;
      s2 += val * val;
      s1 += val;
      w += 1;
      v = s2 - (s1 * s1) / w;
      const i4 = i3 - 1;
      if (i4 !== 0) {
        for (let j = 2; j <= k; j++) {
          if (cost[l]![j]! >= v + cost[i4]![j - 1]!) {
            lower[l]![j] = i3;
            cost[l]![j] = v + cost[i4]![j - 1]!;
          }
        }
      }
    }
    lower[l]![1] = 1;
    cost[l]![1] = v;
  }
  const bins = new Array<number>(k);
  bins[k - 1] = sorted[n - 1]!;
  let at = n;
  for (let j = k; j > 1; j--) {
    const pivot = lower[at]![j]!;
    bins[j - 2] = sorted[pivot - 2]!;
    at = pivot - 1;
  }
  return bins;
}

/** Upper bounds (inclusive) of k equal intervals from the minimum to the maximum (mapclassify's EqualInterval). */
export function equalIntervals(sorted: number[], k: number): number[] {
  const lo = sorted[0]!, hi = sorted[sorted.length - 1]!;
  const width = (hi - lo) / k;
  return Array.from({ length: k }, (_, i) => (i === k - 1 ? hi : lo + width + i * width));   // as np.arange steps
}

/** Upper bounds (inclusive) of mapclassify's StdMean: the mean -2, -1, +1 and +2 sample sds (ddof 1), then the
 * maximum when it lies above the last. */
export function stdMean(sorted: number[]): number[] {
  const n = sorted.length;
  const m = sorted.reduce((a, v) => a + v, 0) / n;
  const s = Math.sqrt(sorted.reduce((a, v) => a + (v - m) ** 2, 0) / (n - 1));
  const cuts = [-2, -1, 1, 2].map((w) => m + s * w);
  if (cuts[3]! < sorted[n - 1]!) cuts.push(sorted[n - 1]!);
  return cuts;
}

/** Lower bounds from inclusive upper bounds: each class starts at its first value above the previous
 * bound; classes with no value are dropped. */
function lowerBounds(sorted: number[], upper: number[]): number[] {
  const out: number[] = [];
  let i = 0;
  for (const u of upper) {
    if (i < sorted.length && sorted[i]! <= u) out.push(sorted[i]!);
    while (i < sorted.length && sorted[i]! <= u) i++;
  }
  return out;
}

/** Quantile classes cut where each fifth begins (equal values stay in one class, so ties can leave
 * fewer than five); equal intervals and natural breaks as mapclassify bins them. */
export function classify(values: Record<string, number | null>, method: ClassMethod = "quantile"): Classes {
  const have: [string, number][] = [];
  const noData: string[] = [];
  for (const [id, v] of Object.entries(values)) {
    if (typeof v === "number" && Number.isFinite(v)) have.push([id, v]);
    else noData.push(id);
  }
  const sorted = have.map(([, v]) => v).sort((a, b) => a - b);
  const n = sorted.length;
  const palette = method === "sd" ? "div" : "data";
  if (!n) return { breaks: [], max: NaN, steps: [], units: [], noData, method, palette };
  let breaks: number[] = [];
  let fixed: number[] | null = null;                   // sd: each class's own step, so the mean stays the midpoint
  if (method === "quantile") {
    for (let i = 0; i < CLASSES; i++) {
      const b = sorted[Math.floor((i * n) / CLASSES)]!;
      if (!breaks.length || b > breaks[breaks.length - 1]!) breaks.push(b);
    }
  } else if (method === "equal") {
    breaks = lowerBounds(sorted, equalIntervals(sorted, CLASSES));
  } else if (method === "sd") {
    const up = n > 1 ? stdMean(sorted) : [];
    if (!(up[3]! > up[0]!)) { breaks = [sorted[0]!]; fixed = [3]; }   // one value or all equal: all within 1 sd
    else {
      fixed = [];
      let i = 0;
      up.forEach((u, j) => {                           // as lowerBounds, keeping which class each bound opens
        if (i < n && sorted[i]! <= u) { breaks.push(sorted[i]!); fixed!.push(j + 1); }
        while (i < n && sorted[i]! <= u) i++;
      });
    }
  } else {
    // shortcut: evenly spaced order statistics above JENKS_MAX values; mapclassify samples at random instead
    const fit = n <= JENKS_MAX ? sorted
      : Array.from({ length: JENKS_MAX }, (_, i) => sorted[Math.round((i * (n - 1)) / (JENKS_MAX - 1))]!);
    breaks = lowerBounds(sorted, fisherJenks(fit, CLASSES));
  }
  const m = breaks.length;
  // Fewer than five classes still span steps 1 to 5, so the palette's ends stay ends; one class takes the middle.
  const steps = fixed ?? (m === 1 ? [3] : breaks.map((_, i) => Math.round(1 + (i * (CLASSES - 1)) / (m - 1))));
  const units = breaks.map(() => [] as string[]);
  for (const [id, v] of have) {
    let k = m - 1;
    while (k > 0 && v < breaks[k]!) k--;
    units[k]!.push(id);
  }
  return { breaks, max: sorted[n - 1]!, steps, units, noData, method, palette };
}

/** Why there are fewer than five classes, or "". */
export function classNote(c: Classes): string {
  if (c.method === "sd") return "";                  // fewer than five is the rule: no unit 2 sd out
  const why = c.method === "quantile" ? "equal values share a class" : "an interval with no value is left out";
  return c.breaks.length < CLASSES && c.breaks.length > 0 ? `${c.breaks.length}: ${why}` : "";
}

/** How the classes were cut, as the figure's key says it. */
/** A standard-deviation class's place in words ("Within 1 sd of the mean"), or "" for the other methods. */
export function sdName(c: Classes, k: number): string {
  return c.method === "sd" ? SD_NAMES[c.steps[k]! - 1]! : "";
}

export function classKind(c: Classes): string {
  const name = c.method === "sd" ? "Standard deviations from the mean (sample sd; diverging)" : c.method === "equal" ? "Equal intervals" : c.method === "jenks" ? "Natural breaks (Fisher–Jenks)" : "Quantile classes";
  return classNote(c) ? `${name} (${classNote(c)})` : name;
}
