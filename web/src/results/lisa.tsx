// Spatial pattern drawn both in Explore and on a test's result card (results/spatial.tsx): Moran's I by
// distance band, local clusters as a map layer and their rows, and the Moran scatterplot.
import { useId, useRef, type ReactNode } from "react";
import type { CjUnit, Correlogram, Lisa, LisaCluster, LisaStat } from "../api";
import type { KindsMap } from "../Crosswalk";
import { capitalise, count, fn, formatValue, fp, termName } from "../format";
import { useWidth } from "../Panels";

/** The plots' margins (px), Explore's included. */
export const L = 48, R = 12, T = 10, B = 34;

/** Moran's I by distance band, a variable's (Explore) or a test's residuals' (results/spatial.tsx), with each band's pairs and
 * pseudo p; the semivariance too where the server sends it. */
export function CorrelogramTable(props: { rows: Correlogram["rows"]; head: string; semivariance?: boolean; caption?: ReactNode }) {
  return (
    <div className="cj-table-wrap">
      <table className="cj-table">
        {props.caption && <caption className="note">{props.caption}</caption>}
        <thead><tr><th scope="col">Distance (km)</th><th scope="col">Pairs</th><th scope="col">{props.head}</th><th scope="col">Pseudo p</th>
          {props.semivariance && <th scope="col">Semivariance</th>}</tr></thead>
        <tbody>{props.rows.map((b) => (
          <tr key={b.hi}><th scope="row">{formatValue(b.lo)}–{formatValue(b.hi)}</th><td className="num">{count(b.pairs)}</td>
            <td className="num">{fn(b.I, 3)}</td><td className="num">{fp(b.p)}</td>
            {props.semivariance && <td className="num">{fn(b.gamma, 3)}</td>}</tr>
        ))}</tbody>
      </table>
    </div>
  );
}

// The clusters' rows on the map's diverging palette: brown for high, teal for low, the middle step neutral.
export const LISA_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "HH", step: 5, text: "High among high (HH)" }, { c: "HL", step: 4, text: "High among low (HL)" },
  { c: "ns", step: 3, text: "Not significant" }, { c: "LH", step: 2, text: "Low among high (LH)" },
  { c: "LL", step: 1, text: "Low among low (LL)" },
];
const GI_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "hot", step: 5, text: "Hot spot" }, { c: "ns", step: 3, text: "Not significant" }, { c: "cold", step: 1, text: "Cold spot" },
];
const GEARY_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "HH", step: 5, text: "High among high (HH)" }, { c: "OP", step: 4, text: "Other like neighbours" },
  { c: "ns", step: 3, text: "Not significant" }, { c: "NEG", step: 2, text: "Unlike its neighbours" },
  { c: "LL", step: 1, text: "Low among low (LL)" },
];
const JOIN_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "join", step: 5, text: "1s together (join cluster)" }, { c: "ns", step: 4, text: "A 1 beside 1s, not significant" },
  { c: "zero", step: 3, text: "A 0, or a 1 with no 1 beside it" },
];
const GEARY_MV_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "POS", step: 5, text: "Like its neighbours on both" }, { c: "ns", step: 3, text: "Not significant" },
  { c: "NEG", step: 1, text: "Unlike its neighbours" },
];
const MATCH_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "match", step: 5, text: "Neighbours alike (match)" }, { c: "ns", step: 4, text: "Some alike, not significant" },
  { c: "none", step: 3, text: "No nearest neighbour alike" },
];
const LOSH_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "volatile", step: 5, text: "More uneven than the map (volatile)" }, { c: "ns", step: 3, text: "Not significant" },
];
export const rowsOf = (d: Lisa) => (d.stat === "losh" ? LOSH_ROWS : d.stat === "match" ? MATCH_ROWS : d.y && d.stat === "geary" ? GEARY_MV_ROWS : hot(d.stat) ? GI_ROWS : d.stat === "geary" ? GEARY_ROWS : d.stat === "join" ? JOIN_ROWS : LISA_ROWS);
/** Gi* or Gi: hot and cold spots, one view (Gi leaves the unit itself out of its neighbourhood's sum). */
export const hot = (s: LisaStat) => s === "gi" || s === "g";
const STAT_TEXT = { moran: "Local Moran's I", gi: "Getis-Ord Gi*", g: "Getis-Ord Gi", geary: "Local Geary c", join: "Local join counts", match: "Local neighbour match", losh: "Local spatial heteroskedasticity" };
export const method = (d: Lisa) => hot(d.stat)
  ? `${STAT_TEXT[d.stat]} z-scores, ${ADJUST_TEXT[d.adjust]} normal p ≤ ${d.alpha}`
  : d.stat === "join" ? `${STAT_TEXT.join} (binary weights), ${ADJUST_TEXT[d.adjust]} exact p ≤ ${d.alpha}`
  : d.stat === "match" ? `${STAT_TEXT.match} (${d.w}), ${ADJUST_TEXT[d.adjust]} exact p ≤ ${d.alpha}`
  : d.stat === "losh" ? `${STAT_TEXT.losh} (each unit with its neighbours), ${ADJUST_TEXT[d.adjust]} chi-square p ≤ ${d.alpha}`
  : `${d.y ? (d.stat === "geary" ? "Multivariate local Geary c" : "Bivariate local Moran’s I") : STAT_TEXT[d.stat]}, ${count(d.perms ?? 0)} permutations (seed ${d.seed}), ${ADJUST_TEXT[d.adjust]} pseudo p ≤ ${d.alpha}`;
const ADJUST_TEXT = { fdr: "Benjamini–Hochberg adjusted", bonferroni: "Bonferroni adjusted", none: "unadjusted" };

/** Local clusters as a map layer of kinds, in the diverging palette of the rows above. */
export function lisaKinds(d: Lisa, u: CjUnit): KindsMap {
  const level = u.level!;
  return {
    key: `${d.stat}:${d.key}:${d.tf}`, level, levelName: u.name,
    choropleth: { level, steps: rowsOf(d).map((r) => r.step), palette: "div",
      units: rowsOf(d).map((r) => d.rows.filter((x) => x.cluster === r.c).map((x) => x.id)),
      noData: d.rows.filter((x) => x.cluster === "isolate").map((x) => x.id) },
    legend: { title: `${hot(d.stat) ? "Hot spots" : "Clusters"}: ${termName(d.label, d.tf)}`, rows: rowsOf(d),
      noData: "No neighbour with a value", kind: method(d),
      source: `${capitalise(d.w)}. Where like values sit together, not why.` },
  };
}

/** The Moran scatterplot: each unit's centred value against its neighbours' mean, coloured by its cluster; the
 * line through the origin has the slope of the least-squares fit, which is the global Moran's I without isolates. */
export function MoranPlot({ d }: { d: Lisa }) {
  const sid = useId();
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const H = Math.min(320, Math.max(200, W * 0.55));
  const mean = d.rows.reduce((s, r) => s + r.value, 0) / (d.rows.length || 1);
  const pts = d.rows.filter((r) => r.lag != null).map((r) => ({ id: r.id, x: r.value - mean, y: r.lag!, c: r.cluster }));
  if (!pts.length) return null;
  const m = pts.reduce((a, p) => Math.max(a, Math.abs(p.x), Math.abs(p.y)), 0) * 1.05 || 1;
  const slope = pts.reduce((s, p) => s + p.x * p.y, 0) / (pts.reduce((s, p) => s + p.x * p.x, 0) || 1);
  const sx = (v: number) => L + ((v + m) / (2 * m)) * (W - L - R);
  const sy = (v: number) => T + (1 - (v + m) / (2 * m)) * (H - T - B);
  const e = m / Math.max(1, Math.abs(slope));          // the line stays inside the square
  const step = (c: LisaCluster) => LISA_ROWS.find((r) => r.c === c)?.step ?? 3;
  const name = d.per ? `${d.label} per ${d.per.label} (EB standardised rate)` : termName(d.label, d.tf);
  return (
    <div className="ex-plot" ref={box}>
      {W > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={`${sid}t ${sid}d`}>
          <title id={`${sid}t`}>{`Moran scatterplot of ${name}`}</title>
          <desc id={`${sid}d`}>{`${count(pts.length)} ${d.units}: each one's value minus the mean across, its neighbours' mean of that up. Global Moran's I is ${fn(d.global_I ?? null, 3)}.`}</desc>
          <g className="ex-axis">
            <line x1={sx(0)} x2={sx(0)} y1={T} y2={H - B} /><line x1={L} x2={W - R} y1={sy(0)} y2={sy(0)} />
            <text className="ex-axis-name" x={L + (W - L - R) / 2} y={H - 4} textAnchor="middle">{name}, minus its mean</text>
            <text className="ex-axis-name" x={12} y={T + 2} transform={`rotate(-90 12 ${T + 2})`} textAnchor="end">Neighbours’ mean</text>
          </g>
          <g className="ex-lisa-dots">{pts.map((p) => <circle key={p.id} cx={sx(p.x)} cy={sy(p.y)} r={pts.length > 2000 ? 2.5 : 4}
            style={{ fill: `var(--div-${step(p.c)})` }} />)}</g>
          <line className="ex-fit" x1={sx(-e)} x2={sx(e)} y1={sy(-e * slope)} y2={sy(e * slope)} />
        </svg>
      )}
      <p className="note">Global Moran’s I = {fn(d.global_I ?? null, 3)}{(d.counts.isolate ?? 0) > 0
        ? "; the line is the least-squares slope over the units with a neighbour, which differs from it when some have none"
        : ": the slope of the line"}. Upper right and lower left: like values together.</p>
    </div>
  );
}
