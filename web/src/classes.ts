// The choropleth's classes of one column: quantiles (the default), equal intervals, natural breaks
// (Fisher–Jenks), standard deviations from the mean, a box map or a percentile map, as GeoDa and PySAL's
// mapclassify draw them. Pure: no React, so node can run it
// (web/scripts/classes.check.ts checks it against mapclassify).

/** The number of classes the map draws. */
export const CLASSES = 5;

export type ClassMethod = "quantile" | "equal" | "jenks" | "sd" | "box" | "percentile";

/** The methods in the order and words the class picker shows them. */
export const CLASS_METHODS: { value: ClassMethod; label: string }[] = [
  { value: "quantile", label: "Quantiles" },
  { value: "equal", label: "Equal intervals" },
  { value: "jenks", label: "Natural breaks (Fisher–Jenks)" },
  { value: "sd", label: "Standard deviations from the mean" },
  { value: "box", label: "Box map (outliers beyond 1.5 IQR)" },
  { value: "percentile", label: "Percentiles (1, 10, 50, 90, 99)" },
];

/** Each fixed-place method's classes in words, lowest first (each keeps its step on the diverging palette). */
const PLACES: Partial<Record<ClassMethod, string[]>> = {
  sd: ["2 sd or more below the mean", "1 to 2 sd below", "Within 1 sd of the mean", "1 to 2 sd above", "2 sd or more above"],
  box: ["Lower outliers", "Lowest quarter", "Second quarter", "Third quarter", "Highest quarter", "Upper outliers"],
  percentile: ["Lowest 1%", "1% to 10%", "10% to 50%", "50% to 90%", "90% to 99%", "Highest 1%"],
};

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
  /** The tokens steps index: --data-<n>; --div-<n> for standard deviations (below and above the mean);
   * --div6-<n> for box and percentile maps (below and above the median). */
  palette: "data" | "div" | "div6";
  /** sd classes: the mean and sample sd they are cut about, so a figure's key gives the cuts. */
  about?: { mean: number; sd: number };
  /** Box and percentile maps: two cuts fall on one value, so its units share the lower class (as mapclassify's
   * bin1d; GeoDa moves them towards the median), and a class can hold more than its name says. */
  tied?: boolean;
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
  const { mean: m, sd: s } = meanSd(sorted);
  const cuts = [-2, -1, 1, 2].map((w) => m + s * w);
  if (cuts[3]! < sorted[sorted.length - 1]!) cuts.push(sorted[sorted.length - 1]!);
  return cuts;
}

/** The mean and sample sd (ddof 1) of sorted values. */
function meanSd(sorted: number[]): { mean: number; sd: number } {
  const n = sorted.length;
  const o = sorted[0]!;
  const m = o + sorted.reduce((a, v) => a + (v - o), 0) / n;   // centred on a value: no digits lost at 1e9 + small
  return { mean: m, sd: Math.sqrt(sorted.reduce((a, v) => a + (v - m) ** 2, 0) / (n - 1)) };
}

/** The p-th percentile of sorted values, linear between order statistics (scipy's scoreatpercentile). As a + f (b - a),
 * not scipy's weighted sum: tied neighbours give exactly their value, so equal units never split across a cut. */
function percentile(sorted: number[], p: number): number {
  const h = ((sorted.length - 1) * p) / 100, lo = Math.floor(h);
  return lo + 1 < sorted.length ? sorted[lo]! + (h - lo) * (sorted[lo + 1]! - sorted[lo]!) : sorted[lo]!;
}

/** Upper bounds (inclusive) of mapclassify's BoxPlot (hinge 1.5): Q1 − 1.5 IQR, Q1, the median, Q3, Q3 + 1.5 IQR
 * and the maximum when it lies above that fence (else the fence closes the last class: no upper outliers). */
export function boxPlot(sorted: number[]): number[] {
  const [q1, q2, q3] = [25, 50, 75].map((p) => percentile(sorted, p)) as [number, number, number];
  const max = sorted[sorted.length - 1]!, fence = q3 + 1.5 * (q3 - q1);
  return [q1 - 1.5 * (q3 - q1), q1, q2, q3, ...(fence < max ? [fence, max] : [fence])];
}

/** Upper bounds (inclusive) of mapclassify's Percentiles at 1, 10, 50, 90, 99 and 100. */
export function percentiles(sorted: number[]): number[] {
  return [1, 10, 50, 90, 99, 100].map((p) => percentile(sorted, p));
}

/** Lower bounds from inclusive upper bounds, with each class's 1-based place among upper (empty ones dropped). */
function placed(sorted: number[], upper: number[]): { breaks: number[]; steps: number[] } {
  const breaks: number[] = [], steps: number[] = [];
  let i = 0;
  upper.forEach((u, j) => {
    if (i < sorted.length && sorted[i]! <= u) { breaks.push(sorted[i]!); steps.push(j + 1); }
    while (i < sorted.length && sorted[i]! <= u) i++;
  });
  return { breaks, steps };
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
  const palette = method === "sd" ? "div" : method === "box" || method === "percentile" ? "div6" : "data";
  if (!n) return { breaks: [], max: NaN, steps: [], units: [], noData, method, palette };
  let breaks: number[] = [];
  let fixed: number[] | null = null;
  let cuts: number[] = [];                   // sd: each class's own step, so the mean stays the midpoint
  if (method === "quantile") {
    for (let i = 0; i < CLASSES; i++) {
      const b = sorted[Math.floor((i * n) / CLASSES)]!;
      if (!breaks.length || b > breaks[breaks.length - 1]!) breaks.push(b);
    }
  } else if (method === "equal") {
    breaks = lowerBounds(sorted, equalIntervals(sorted, CLASSES));
  } else if (PLACES[method]) {
    // one value: one class in the middle (a rounding sd would put 0.7 x 7 a sd below their own mean)
    // (box and percentile: the class above the median, as GeoDa's <= from the median up)
    if (sorted[0] === sorted[n - 1]) { breaks = [sorted[0]!]; fixed = [method === "sd" ? 3 : 4]; }
    else {
      cuts = method === "sd" ? stdMean(sorted) : method === "box" ? boxPlot(sorted) : percentiles(sorted);
      ({ breaks, steps: fixed } = placed(sorted, cuts));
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
  return { breaks, max: sorted[n - 1]!, steps, units, noData, method, palette,
    ...(method === "sd" && n > 1 ? { about: meanSd(sorted) } : {}),
    ...(method !== "sd" && cuts.some((u, j) => j > 0 && u === cuts[j - 1]) ? { tied: true } : {}) };
}

/** Why there are fewer than five classes, or "". */
export function classNote(c: Classes): string {
  // each class keeps its place: an empty one is no news, a tied cut is
  if (PLACES[c.method]) return c.tied ? "equal values on a cut share the lower class, which can hold more than its name says" : "";
  const why = c.method === "quantile" ? "equal values share a class" : "an interval with no value is left out";
  return c.breaks.length < CLASSES && c.breaks.length > 0 ? `${c.breaks.length}: ${why}` : "";
}

/** A fixed-place class's place in words ("Within 1 sd of the mean", "Upper outliers"), or "" for the others. */
export function sdName(c: Classes, k: number): string {
  return c.breaks.length > 1 ? PLACES[c.method]?.[c.steps[k]! - 1] ?? "" : "";   // one value has no place
}

/** How the classes were cut, as the figure's key says it. */
export function classKind(c: Classes): string {
  const name = c.method === "sd" ? "Standard deviations from the mean (sample sd; diverging)"
    : c.method === "box" ? "Box map (hinge 1.5 IQR; quarters about the median)" : c.method === "percentile" ? "Percentiles about the median" : c.method === "equal" ? "Equal intervals" : c.method === "jenks" ? "Natural breaks (Fisher–Jenks)" : "Quantile classes";
  const about = c.about ? `, mean ${+c.about.mean.toPrecision(4)}, sd ${+c.about.sd.toPrecision(3)}` : "";
  return classNote(c) ? `${name} (${classNote(c)})` : name + about;
}
