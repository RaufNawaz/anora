// node web/scripts/classes.check.ts — the map's equal intervals and natural breaks against PySAL's
// mapclassify (mapclassify_bins.json, made with mapclassify 2.11: EqualInterval and FisherJenks, k = 5), and standard
// deviations, box and percentile maps as StdMean, BoxPlot and Percentiles bin them (stdmean_bins.json, boxpct_bins.json).
import { readFileSync } from "node:fs";
import { boxPlot, classify, equalIntervals, fisherJenks, percentiles, stdMean, type ClassMethod } from "../src/classes.ts";

const ref = JSON.parse(readFileSync(new URL("./mapclassify_bins.json", import.meta.url), "utf8")) as {
  k: number; cases: Record<string, { y: number[]; equal: number[]; jenks: number[] }>;
};
let bad = 0;
const close = (a: number[], b: number[]) => a.length === b.length && a.every((v, i) => Math.abs(v - b[i]!) <= 1e-9 * Math.max(1, Math.abs(v)));
for (const [name, c] of Object.entries(ref.cases)) {
  const sorted = [...c.y].sort((a, b) => a - b);
  for (const [method, got, want] of [
    ["equal", equalIntervals(sorted, ref.k), c.equal], ["jenks", fisherJenks(sorted, ref.k), c.jenks],
  ] as [ClassMethod, number[], number[]][]) {
    // the units in each class as mapclassify bins them (y <= bin, first bin that holds), empty classes dropped
    const counts = want.map((u, i) => c.y.filter((v) => v <= u && (i === 0 || v > want[i - 1]!)).length).filter((n) => n > 0);
    const cl = classify(Object.fromEntries(c.y.map((v, i) => [String(i), v])), method);
    const ok = close(got, want) && close(cl.units.map((u) => u.length), counts);
    if (!ok) { bad++; console.error(`${name} ${method}: bins ${got} vs ${want}; counts ${cl.units.map((u) => u.length)} vs ${counts}`); }
  }
}
// few distinct values: one class per value, no throw (the trace-back once read past the start)
for (const y of [[3, 3, 3, 3, 3, 3], [0, 1, 1, 1, 1, 1], [1, 2, 2, 2, 2, 2], [0, 0, 0, 2, 2, 4]]) {
  const cl = classify(Object.fromEntries(y.map((v, i) => [String(i), v])), "jenks");
  const want = new Set(y).size;
  if (cl.units.length !== Math.min(want, 5) || cl.units.flat().length !== y.length) { bad++; console.error(`jenks ${y}: ${cl.units.map((u) => u.length)}`); }
}
// standard deviations from the mean: mapclassify's StdMean bins (stdmean_bins.json), each class on its own palette step
const sd = JSON.parse(readFileSync(new URL("./stdmean_bins.json", import.meta.url), "utf8")) as {
  cases: Record<string, { y: number[]; bins: number[] }>;
};
for (const [name, c] of Object.entries(sd.cases)) {
  const sorted = [...c.y].sort((a, b) => a - b);
  const want = c.bins.map((u, i) => c.y.filter((v) => v <= u && (i === 0 || v > c.bins[i - 1]!)).length);
  const cl = classify(Object.fromEntries(c.y.map((v, i) => [String(i), v])), "sd");
  const placed = want.map((n, i) => [n, Math.min(i, 4) + 1] as const).filter(([n]) => n > 0);
  const ok = close(stdMean(sorted), c.bins) && close(cl.units.map((u) => u.length), placed.map(([n]) => n))
    && cl.steps.join() === placed.map(([, s]) => s).join() && cl.palette === "div";
  if (!ok) { bad++; console.error(`${name} sd: bins ${stdMean(sorted)} vs ${c.bins}; steps ${cl.steps} vs ${placed.map(([, s]) => s)}`); }
}
// one value, however it sums (0.7 x 7 gave a rounding sd and a class "1 to 2 sd below"): one middle class
for (const m of ["sd", "box", "percentile"] as ClassMethod[]) {
  for (const v of [2, 0.7, 1 / 3, 1e9 + 0.1]) {
    const flat = classify(Object.fromEntries(Array.from({ length: 7 }, (_, i) => [String(i), v])), m);
    if (flat.steps.join() !== (m === "sd" ? "3" : "4") || flat.units[0]!.length !== 7) { bad++; console.error(`${m} all ${v}: ${flat.steps}`); }
  }
}
// box and percentile maps: mapclassify's BoxPlot and Percentiles bins (boxpct_bins.json), each class on its own step
const bp = JSON.parse(readFileSync(new URL("./boxpct_bins.json", import.meta.url), "utf8")) as {
  cases: Record<string, { y: number[]; box: number[]; percentile: number[] }>;
};
for (const [name, c] of Object.entries(bp.cases)) {
  const sorted = [...c.y].sort((a, b) => a - b);
  for (const [m, got, bins] of [["box", boxPlot(sorted), c.box], ["percentile", percentiles(sorted), c.percentile]] as [ClassMethod, number[], number[]][]) {
    const want = bins.map((u, i) => c.y.filter((v) => v <= u && (i === 0 || v > bins[i - 1]!)).length);
    const cl = classify(Object.fromEntries(c.y.map((v, i) => [String(i), v])), m);
    const kept = want.map((n, i) => [n, i + 1] as const).filter(([n]) => n > 0);
    const one = new Set(c.y).size === 1;
    const ok = close(got, bins) && cl.palette === "div6" && (one || (close(cl.units.map((u) => u.length), kept.map(([n]) => n))
      && cl.steps.join() === kept.map(([, s]) => s).join()));
    if (!ok) { bad++; console.error(`${name} ${m}: bins ${got} vs ${bins}; counts ${cl.units.map((u) => u.length)} steps ${cl.steps} vs ${kept}`); }
  }
}
console.log(bad ? `${bad} mismatches` : "classes match mapclassify");
process.exit(bad ? 1 : 0);
