// Compare two and composite: the map modes that draw more than one dataset column (the old
// viewer's `tertiles`, `computeView` and `compositeOf`, moved here). Compare two cuts each column
// into tertiles and draws the 3 x 3 classes in the bivariate palette (--biv-1..9, tokens.css);
// composite ranks each column, turns it by its codebook direction, and draws the mean percentile
// rank in quantile classes. A column whose codebook states no direction never joins a composite:
// Anora does not guess which way is better.
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api, type Codebook, type Dataset, type Num, type TestId } from "./api";
import { classify, classKind, classNote, CLASS_METHODS, CLASSES, type ClassMethod, type Classes } from "./classes";
import type { Col, MapKey } from "./hash";
import type { Choropleth } from "./MapView";
import { classText, columnTitle, count, formatValue, plural } from "./format";

export type Values = Record<string, number | null>;
const ok = (v: number | null | undefined): v is number => typeof v === "number" && Number.isFinite(v);
/** A column's id as one string; NUL separates the parts, so no key and column pair reads as another. */
export const colId = (c: Col) => `${c.key}\u0000${c.column}`;

/** The codebook's direction as the analysis reads it (src/anora/analysis/context.py, _GOOD):
 * true higher is better, false lower is better, null not stated. */
const GOOD: Record<string, boolean> = {
  "higher is better": true, higher_is_better: true, higher: true, up: true, "+": true, positive: true, good: true,
  "lower is better": false, lower_is_better: false, lower: false, down: false, "-": false, negative: false, bad: false,
};
/** The codebook's direction: true higher is better, false lower is better, null not stated. */
export function goodOf(c: Codebook | undefined): boolean | null {
  return GOOD[(c?.direction ?? "").trim().toLowerCase()] ?? null;
}

// --- the statistics (as the viewer computed them) ------------------------------------------------

/** Tertile cuts. When a third or more of the values are exactly zero, zero is the low class and the
 * rest are split at their median: otherwise both cuts are 0 and every unit lands in the top class. */
export function tertiles(vals: (number | null)[]): number[] {
  const v = vals.filter(ok).sort((a, b) => a - b);
  if (!v.length) return [];
  const pos = v.filter((x) => x > 0);
  if (v[0] === 0 && pos.length && (v.length - pos.length) / v.length >= 1 / 3) return [pos[0]!, pos[Math.floor(pos.length / 2)]!];
  return [v[Math.floor(v.length / 3)]!, v[Math.floor((2 * v.length) / 3)]!];
}

/** The class of v: how many cuts it reaches. */
export function klass(v: number, cuts: number[]): number {
  let i = 0;
  while (i < cuts.length && v >= cuts[i]!) i++;
  return i;
}

/** Percentile rank in [0, 1], mid-rank for ties, among the values present; null elsewhere. */
export function pctRanks(vals: (number | null)[]): (number | null)[] {
  const idx = vals.flatMap((v, i) => (ok(v) ? [i] : []));
  const order = idx.map((i) => [vals[i]!, i] as const).sort((a, b) => a[0] - b[0]);
  const out: (number | null)[] = vals.map(() => null);
  const n = order.length;
  for (let i = 0; i < n;) {
    let j = i;
    while (j + 1 < n && order[j + 1]![0] === order[i]![0]) j++;
    const rank = (i + j) / 2 + 1;
    for (let k = i; k <= j; k++) out[order[k]![1]] = n > 1 ? (rank - 1) / (n - 1) : 0.5;
    i = j + 1;
  }
  return out;
}

/** Each part's percentile rank among the units that have every part, turned so higher is better
 * off, averaged with equal weight, times 100; null where a part is missing. */
export function compositeOf(parts: { vals: (number | null)[]; good: boolean }[]): (number | null)[] {
  const n = parts[0]?.vals.length ?? 0;
  const all = Array.from({ length: n }, (_, i) => parts.every((p) => ok(p.vals[i])));
  const pr = parts.map((p) => pctRanks(p.vals.map((v, i) => (all[i] ? v : null))));
  return Array.from({ length: n }, (_, i) => {
    if (!all[i]) return null;
    let s = 0;
    parts.forEach((p, k) => { s += p.good ? pr[k]![i]! : 1 - pr[k]![i]!; });
    return (100 * s) / parts.length;
  });
}

// --- the drawn modes -----------------------------------------------------------------------------

export interface Part { col: Col; dataset: Dataset; codebook: Codebook | undefined; title: string; values: Values }

export type Multi =
  | { mode: "compare"; level: number; parts: [Part, Part]; cuts: [number[], number[]]; ids: string[]; cls: Record<string, [number, number]>; choropleth: Choropleth }
  | { mode: "composite"; level: number; parts: Part[]; scores: Values; classes: Classes; choropleth: Choropleth };

function compare(level: number, a: Part, b: Part): Multi {
  const ids = Object.keys(a.values);
  const cuts: [number[], number[]] = [tertiles(ids.map((id) => a.values[id] ?? null)), tertiles(ids.map((id) => b.values[id] ?? null))];
  const units: string[][] = Array.from({ length: 9 }, () => []);
  const noData: string[] = [];
  const cls: Record<string, [number, number]> = {};
  for (const id of ids) {
    const x = a.values[id], y = b.values[id];
    if (!ok(x) || !ok(y)) {
      noData.push(id);
      continue;
    }
    const c: [number, number] = [Math.min(klass(x, cuts[0]), 2), Math.min(klass(y, cuts[1]), 2)];
    cls[id] = c;
    // Index 3 x b's tertile + a's tertile: drawn as --biv-<index + 1> (see Choropleth in MapView).
    units[c[1] * 3 + c[0]]!.push(id);
  }
  return { mode: "compare", level, parts: [a, b], cuts, ids, cls,
    choropleth: { level, steps: [1, 2, 3, 4, 5, 6, 7, 8, 9], units, noData, palette: "biv" } };
}

function composite(level: number, parts: Part[]): Multi {
  const ids = Object.keys(parts[0]!.values);
  const s = compositeOf(parts.map((p) => ({ vals: ids.map((id) => p.values[id] ?? null), good: goodOf(p.codebook)! })));
  const scores: Values = Object.fromEntries(ids.map((id, i) => [id, s[i]!]));
  const classes = classify(scores);
  return { mode: "composite", level, parts, scores, classes,
    choropleth: { level, steps: classes.steps, units: classes.units, noData: classes.noData } };
}

/** The columns a map key names, found among the datasets (null: one is missing or not at the
 * others' level, or a composite part has no direction). */
export function resolveCols(datasets: Dataset[] | null, cols: Col[]): Omit<Part, "values">[] | null {
  const out: Omit<Part, "values">[] = [];
  for (const col of cols) {
    const d = datasets?.find((x) => x.key === col.key && x.layer);
    const c = d?.columns.find((x) => x.name === col.column);
    if (!d || !c || (out[0] && out[0].dataset.level !== d.level)) return null;
    out.push({ col, dataset: d, codebook: c, title: columnTitle(c, col.column) });
  }
  return out;
}

/** Every column with a layer at one level. */
export function columnsAt(datasets: Dataset[] | null, level: number): Omit<Part, "values">[] {
  return (datasets ?? []).filter((d) => d.layer && d.level === level).flatMap((d) => d.columns.map((c) => ({
    col: { key: d.key, column: c.name }, dataset: d, codebook: c, title: columnTitle(c, c.name),
  })));
}

/** The values of a compare or composite key's columns, fetched once each, and what they draw. */
export function useMulti(datasets: Dataset[] | null, key: MapKey | null) {
  // Each column's values with the dataset they were read for: a list read again (a re-import) or an
  // every-level layer at another level is a new dataset object, so its values are read again.
  const [cache, setCache] = useState<Record<string, { of: Dataset; values: Values }>>({});
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const multi = key && key.mode !== "one" ? key : null;
  const parts = useMemo(() => (multi ? resolveCols(datasets, multi.cols) : null), [datasets, multi]);
  const got = (p: Omit<Part, "values">) => (cache[colId(p.col)]?.of === p.dataset ? cache[colId(p.col)]!.values : undefined);
  const missing = parts?.filter((p) => !got(p)) ?? [];
  // Drawn meanwhile: values read for an earlier list at the same level stay on the map until the new ones arrive.
  const shown = (p: Omit<Part, "values">) => {
    const c = cache[colId(p.col)];
    return c && c.of.level === p.dataset.level ? c.values : undefined;
  };
  const want = missing.map((p) => colId(p.col)).join("\u0001");

  useEffect(() => {
    if (!parts || !want) return;
    let cancelled = false;
    setError(null);
    Promise.all(missing.map((p) => api.layer(p.col.key, p.col.column, p.dataset.level).then((v) => [colId(p.col), { of: p.dataset, values: v }] as const)))
      .then((got) => { if (!cancelled) setCache((c) => ({ ...c, ...Object.fromEntries(got) })); })
      .catch((e) => { if (!cancelled) setError(e instanceof Error ? e.message : String(e)); });
    return () => {
      cancelled = true;
    };
    // `want` names the columns still to fetch; `parts` changes with the list (an answer for an older one is dropped).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [parts, want, attempt]);

  const drawn = useMemo((): Multi | null => {
    if (!multi || !parts || parts.some((p) => !shown(p))) return null;
    const full: Part[] = parts.map((p) => ({ ...p, values: shown(p)! }));
    const level = full[0]!.dataset.level;
    if (multi.mode === "compare") return compare(level, full[0]!, full[1]!);
    if (full.some((p) => goodOf(p.codebook) === null)) return null;
    return composite(level, full);
  }, [multi, parts, cache]);

  return { drawn, error: multi ? error : null, retry: () => setAttempt((n) => n + 1), valid: !multi || !!parts };
}

/** A sensible first choice for a mode, from the column on the map (else the first level that has
 * enough columns): compare takes it and the next column at its level; composite every column at
 * its level whose codebook states a direction. Null: nothing qualifies. */
export function defaultKey(datasets: Dataset[] | null, mode: "compare" | "composite", from: Col | null): MapKey | null {
  const start = from ? resolveCols(datasets, [from])?.[0] : undefined;
  const levels = [...new Set([...(start ? [start.dataset.level] : []), ...(datasets ?? []).filter((d) => d.layer).map((d) => d.level)])];
  for (const lv of levels) {
    const all = columnsAt(datasets, lv);
    if (mode === "compare") {
      const first = start && start.dataset.level === lv ? all.find((p) => colId(p.col) === colId(start.col)) ?? all[0] : all[0];
      const second = all.find((p) => p !== first);
      if (first && second) return { mode, cols: [first.col, second.col] };
    } else {
      const good = all.filter((p) => goodOf(p.codebook) !== null);
      if (good.length >= 2) return { mode, cols: good.map((p) => p.col) };
    }
  }
  return null;
}

// --- the words -----------------------------------------------------------------------------------

/** The tertiles' names, low to high. */
export const THIRDS = ["low", "middle", "high"] as const;

/** A tertile's bounds in words. */
function thirdText(cuts: number[], k: number): string {
  if (k === 0) return `under ${formatValue(cuts[0]!)}`;
  if (k === 1) return `${formatValue(cuts[0]!)} to under ${formatValue(cuts[1]!)}`;
  return `${formatValue(cuts[1]!)} and over`;
}

/** "the direction", in the words a reader sees. */
export function directionText(c: Codebook | undefined): string {
  const g = goodOf(c);
  return g === null ? "no direction in the codebook" : g ? "higher is better" : "lower is better";
}

/** The key for a figure (figure.ts draws it): the same facts as the legend on screen. */
export interface FigureKey {
  title: string;
  kind: string;
  rows?: { color: string; text: string; n: number }[];
  grid?: { colors: string[]; counts: number[]; across: string; up: string };
  noData: { text: string; n: number };
  notes: string[];
  source: string;
}

/** The figure's key for compare two or composite; `colour` resolves a CSS token to a colour. */
export function multiFigureKey(m: Multi, colour: (v: string) => string): FigureKey {
  const files = [...new Set(m.parts.map((p) => p.dataset.file))].join(", ");
  if (m.mode === "compare") {
    const [a, b] = m.parts;
    return {
      title: `${a.title} and ${b.title}`,
      kind: "Tertiles of each (three classes of equal count)",
      grid: {
        colors: [1, 2, 3, 4, 5, 6, 7, 8, 9].map((i) => colour(`--biv-${i}`)),
        counts: m.choropleth.units.map((u) => u.length),
        across: `Across: ${a.title}, cut at ${formatValue(m.cuts[0][0]!)} and ${formatValue(m.cuts[0][1]!)}`,
        up: `Up: ${b.title}, cut at ${formatValue(m.cuts[1][0]!)} and ${formatValue(m.cuts[1][1]!)}`,
      },
      noData: { text: "No data (either column)", n: m.choropleth.noData.length },
      notes: [],
      source: `Source: ${files}`,
    };
  }
  const c = m.classes;
  return {
    title: `Composite of ${m.parts.length} columns`,
    kind: "Mean percentile rank (0 to 100, higher is better off), quantile classes",
    rows: figureRows(classRows(c, "data"), colour),
    noData: { text: "No data (any part)", n: c.noData.length },
    notes: m.parts.map((p) => `${p.title}: ${directionText(p.codebook)}`),
    source: `Source: ${files}`,
  };
}

/** The figure's key for one column (the legend on screen, Legend below). */
export function singleFigureKey(d: Dataset, column: string, c: Classes, colour: (v: string) => string): FigureKey {
  return {
    title: columnTitle(d.columns.find((x) => x.name === column), column),
    kind: classKind(c),
    rows: figureRows(classRows(c), colour),
    noData: { text: "No data", n: c.noData.length },
    notes: [],
    source: `Source: ${d.file}`,
  };
}

// --- the legends ---------------------------------------------------------------------------------

/** One row of a key: its colour as a CSS token ("--data-3"), its words and how many units it holds. The legend on
 * screen and the figure's key (figure.ts) draw the same rows. */
export interface KeyRow { token: string; text: string; n: number }

/** The rows of a figure's key, each token resolved to a colour by `colour`. */
export const figureRows = (rows: KeyRow[], colour: (v: string) => string) =>
  rows.map((r) => ({ color: colour(r.token), text: r.text, n: r.n }));

/** A classification's rows: each class's bounds in words, in its palette (or `palette`). */
export const classRows = (c: Classes, palette: string = c.palette): KeyRow[] =>
  c.breaks.map((_, k) => ({ token: `--${palette}-${c.steps[k]}`, text: classText(c, k), n: c.units[k]!.length }));

/** The legend's level is not the one on the map: its name and a way to show it. */
export type Elsewhere = { levelName: string; onShow: () => void } | null;

/** What every key on the map shares: its title, Remove, a note when it is drawn at another level, then the key. */
export function LegendFrame(props: { className?: string; title: ReactNode; elsewhere: Elsewhere; onClear: () => void; children: ReactNode }) {
  return (
    <section className={props.className ? `legend ${props.className}` : "legend"} aria-labelledby="legend-title">
      <div className="legend-head">
        <h2 id="legend-title">{props.title}</h2>
        <button type="button" className="link legend-clear" onClick={props.onClear}>Remove from the map</button>
      </div>
      {props.elsewhere && (
        <p className="legend-note">Drawn at the {props.elsewhere.levelName} level.{" "}
          <button type="button" className="link" onClick={props.elsewhere.onShow}>Show it</button></p>
      )}
      {props.children}
    </section>
  );
}

/** A key's rows: swatch, words, count; any `children` rows first, the hatched row for units without a value last. */
export function LegendRows(props: { rows: KeyRow[]; noData?: { text: string; n: number }; children?: ReactNode }) {
  return (
    <ul className="legend-rows">
      {props.children}
      {props.rows.map((r, k) => (
        <li key={k}>
          <span className="swatch" style={{ background: `var(${r.token})` }} aria-hidden="true" />
          <span className="legend-bounds">{r.text}</span>
          <span className="legend-n num">{count(r.n)}</span>
        </li>
      ))}
      {props.noData && (
        <li>
          <span className="swatch swatch-none" aria-hidden="true" />
          <span className="legend-bounds">{props.noData.text}</span>
          <span className="legend-n num">{count(props.noData.n)}</span>
        </li>
      )}
    </ul>
  );
}

/** The map's key for one dataset column: the classes with their bounds and counts, the hatch for no data, and where
 * the values come from; how the classes are cut is chosen in it. Set in the text face, like a figure's key. */
export function Legend(props: {
  dataset: Dataset;
  column: string;
  classes: Classes;
  elsewhere: Elsewhere;
  onClear: () => void;
  onMethod: (m: ClassMethod) => void;
}) {
  const { classes: c, dataset: d } = props;
  return (
    <LegendFrame title={columnTitle(d.columns.find((x) => x.name === props.column), props.column)} elsewhere={props.elsewhere} onClear={props.onClear}>
      <p className="legend-kind">
        <select className="cj-tf" value={c.method} aria-label="How the classes are cut" onChange={(ev) => props.onMethod(ev.target.value as ClassMethod)}>
          {CLASS_METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
        </select>{classNote(c) ? ` (${classNote(c)})` : ""}</p>
      <LegendRows rows={classRows(c)} noData={{ text: "No data", n: c.noData.length }} />
      <p className="legend-source">Source: {d.file}</p>
    </LegendFrame>
  );
}

/** The key of compare two or a composite, with the columns it draws chosen in it. */
export function MultiLegend(props: {
  datasets: Dataset[] | null;
  mapKey: MapKey;
  drawn: Multi | null;
  error: string | null;
  onRetry: () => void;
  onKey: (k: MapKey) => void;
  onClear: () => void;
  elsewhere: Elsewhere;
}) {
  const { mapKey: k, drawn: m } = props;
  const level = resolveCols(props.datasets, k.cols)?.[0]?.dataset.level ?? m?.level ?? 0;
  const all = columnsAt(props.datasets, level);
  const compareMode = k.mode === "compare";
  return (
    <LegendFrame className="legend-multi" title={compareMode ? "Compare two" : "Composite"} elsewhere={props.elsewhere} onClear={props.onClear}>
      {compareMode ? (
        <div className="multi-pick">
          {(["Across", "Up"] as const).map((axis, i) => (
            <label key={axis} className="multi-axis">
              <span>{axis}</span>
              <select value={colId(k.cols[i]!)} onChange={(e) => {
                const next = all.find((p) => colId(p.col) === e.target.value);
                if (!next) return;
                const cols: [Col, Col] = [k.cols[0]!, k.cols[1]!];
                cols[i] = next.col;
                props.onKey({ mode: "compare", cols });
              }}>
                {all.map((p) => <option key={colId(p.col)} value={colId(p.col)}>{p.title}</option>)}
              </select>
            </label>
          ))}
        </div>
      ) : (
        <fieldset className="multi-parts">
          <legend className="legend-kind">Parts, each turned by its codebook direction</legend>
          {all.map((p) => {
            const good = goodOf(p.codebook);
            const on = k.cols.some((c) => colId(c) === colId(p.col));
            const only = on && k.cols.length <= 2;
            return (
              <label key={colId(p.col)} className={`choice multi-part${good === null ? " is-off" : ""}`}>
                <input type="checkbox" checked={on} disabled={good === null || only}
                  onChange={(e) => props.onKey({ mode: "composite", cols: e.target.checked ? [...k.cols, p.col] : k.cols.filter((c) => colId(c) !== colId(p.col)) })} />
                {" "}{p.title} <span className="muted">({directionText(p.codebook)})</span>
              </label>
            );
          })}
          {all.some((p) => goodOf(p.codebook) === null) && (
            <p className="legend-note">A column with no direction in its codebook cannot join a composite: Anora does not
              guess which way is better (state “higher is better” or “lower is better” in the dataset's recipe).</p>
          )}
        </fieldset>
      )}
      {props.error ? <p className="legend-note">The values could not be read: {props.error}{" "}
        <button type="button" className="link" onClick={props.onRetry}>Try again</button></p>
        : !m ? <p className="legend-note">Reading the values…</p>
          : m.mode === "compare" ? <BivKey m={m} /> : <CompositeKey m={m} />}
      {m && <p className="legend-source">Source: {[...new Set(m.parts.map((p) => p.dataset.file))].join(", ")}</p>}
    </LegendFrame>
  );
}

function BivKey(props: { m: Extract<Multi, { mode: "compare" }> }) {
  const { m } = props;
  const [a, b] = m.parts;
  return (
    <>
      <p className="legend-kind">Tertiles of each (three classes of equal count)</p>
      <div className="biv">
        <span className="biv-up" aria-hidden="true">{b.title} →</span>
        <table className="biv-grid">
          <caption className="visually-hidden">Units in each pair of tertiles: across {a.title}, up {b.title}</caption>
          <tbody>
            {[2, 1, 0].map((y) => (
              <tr key={y}>
                <th scope="row" className="visually-hidden">{b.title} {THIRDS[y]}</th>
                {[0, 1, 2].map((x) => {
                  // Same index as compare(); rows run high to low so the grid reads like a plot.
                  const step = y * 3 + x + 1;
                  return (
                    <td key={x} className="biv-cell" data-step={step} style={{ background: `var(--biv-${step})` }}
                      title={`${a.title} ${THIRDS[x]}, ${b.title} ${THIRDS[y]}`}>
                      <span className="num">{count(m.choropleth.units[step - 1]!.length)}</span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        <span className="biv-across" aria-hidden="true">{a.title} →</span>
      </div>
      <LegendRows rows={[]} noData={{ text: "No data (either column)", n: m.choropleth.noData.length }}>
        {[a, b].map((p, i) => (
          <li key={`cut-${i}`} className="biv-cuts"><span className="legend-bounds">{i ? "Up" : "Across"}: {p.title}: low {thirdText(m.cuts[i]!, 0)}, middle {thirdText(m.cuts[i]!, 1)}, high {thirdText(m.cuts[i]!, 2)}</span></li>
        ))}
      </LegendRows>
    </>
  );
}

function CompositeKey(props: { m: Extract<Multi, { mode: "composite" }> }) {
  const c = props.m.classes;
  return (
    <>
      <p className="legend-kind">Mean percentile rank (0 to 100, higher is better off); quantile classes{c.breaks.length < CLASSES && c.breaks.length > 0 ? ` (${c.breaks.length}: equal values share a class)` : ""}</p>
      <LegendRows rows={classRows(c, "data")} noData={{ text: "No data (any part)", n: c.noData.length }} />
    </>
  );
}

/** Both values and their tertiles, or the composite and its parts, on a unit's card. */
export function MultiValue(props: { m: Multi; id: string }) {
  const { m, id } = props;
  const val = (p: Part) => (ok(p.values[id]) ? formatValue(p.values[id] as number) : "no data");
  return (
    <section className="card-section data-value" aria-labelledby="card-data">
      <h3 id="card-data">{m.mode === "compare" ? "Compare two" : `Composite of ${plural(m.parts.length, "column")}`}</h3>
      <dl className="facts">
        {m.mode === "composite" && (
          <div><dt>Composite</dt><dd className={ok(m.scores[id]) ? "num" : undefined}>{ok(m.scores[id]) ? formatValue(m.scores[id] as number) : "no data"}</dd></div>
        )}
        {m.parts.map((p, i) => {
          const c = m.mode === "compare" ? m.cls[id] : undefined;
          return (
            <div key={i}><dt>{p.title}</dt><dd>{val(p)}{c ? `, ${THIRDS[c[i]!]} third` : ""}{m.mode === "composite" ? ` (${directionText(p.codebook)})` : ""}</dd></div>
          );
        })}
        <div><dt>Source</dt><dd>{[...new Set(m.parts.map((p) => p.dataset.file))].join(", ")}</dd></div>
      </dl>
    </section>
  );
}

/** The tooltip's line for a unit in compare two or a composite. */
export function multiHover(m: Multi, id: string): string | null {
  const short = (p: Part) => `${p.title} ${ok(p.values[id]) ? formatValue(p.values[id] as number) : "no data"}`;
  if (m.mode === "compare") {
    const c = m.cls[id];
    return m.parts.map((p, i) => `${short(p)}${c ? ` (${THIRDS[c[i]!]})` : ""}`).join("; ");
  }
  return ok(m.scores[id]) ? `Composite ${formatValue(m.scores[id] as number)}` : "Composite: no data";
}

// --- the residual map ------------------------------------------------------------------------------

/** The residual map the app draws (a test's, from the conjectures sheet; kept here, with the map's other
 * modes, so the app does not load that sheet to draw it): a test's standardised residuals at its level. */
export interface ResidualMap { id: TestId; level: number; ids: string[]; std: Num[] }

/** The class bounds in residual SDs, symmetric around 0: five classes, the middle one neutral. */
const BOUNDS = [-1.5, -0.5, 0.5, 1.5];
const CLASS_TEXT = ["below −1.5", "−1.5 to −0.5", "−0.5 to 0.5", "0.5 to 1.5", "above 1.5"];

/** The class (0-4) of a standardised residual: symmetric, so -v falls in 4 - class(v). */
export function residualClass(v: number): number {
  if (v < BOUNDS[0]!) return 0;
  if (v < BOUNDS[1]!) return 1;
  if (v <= BOUNDS[2]!) return 2;
  return v <= BOUNDS[3]! ? 3 : 4;
}

/** The choropleth of a residual map; units of the level outside the fit are hatched. */
export function residualChoropleth(r: ResidualMap, allIds: Iterable<string>): Choropleth {
  const units: string[][] = [[], [], [], [], []];
  const fitted = new Set<string>();
  r.ids.forEach((id, i) => {
    const v = r.std[i];
    if (typeof v !== "number" || !Number.isFinite(v)) return;
    units[residualClass(v)]!.push(id);
    fitted.add(id);
  });
  return { level: r.level, steps: [1, 2, 3, 4, 5], units, noData: [...allIds].filter((id) => !fitted.has(id)), palette: "div" };
}

const residualRows = (ch: Choropleth): KeyRow[] => CLASS_TEXT.map((text, k) => ({ token: `--div-${k + 1}`, text, n: ch.units[k]!.length }));
const RESIDUAL_KIND = "observed minus fitted, over the residuals' standard deviation";
const RESIDUAL_NO_DATA = "Not in the test";
const RESIDUAL_SOURCE = "Teal: below the fit; brown: above it.";

/** The figure's key for a residual map (the legend on screen, ResidualLegend). */
export function residualFigureKey(id: TestId, ch: Choropleth, colour: (v: string) => string): FigureKey {
  return {
    title: "Residual (SD)", kind: `Test #${id}: ${RESIDUAL_KIND}`, rows: figureRows(residualRows(ch), colour),
    noData: { text: RESIDUAL_NO_DATA, n: ch.noData.length }, notes: [], source: RESIDUAL_SOURCE,
  };
}

/** The map's key for the residual map, in the data legend's place and look. */
export function ResidualLegend(props: { id: TestId; choropleth: Choropleth; elsewhere: Elsewhere; onClear: () => void }) {
  const ch = props.choropleth;
  return (
    <LegendFrame className="legend-resid" title="Residual (SD)" elsewhere={props.elsewhere} onClear={props.onClear}>
      <p className="legend-kind">Test #{props.id}: {RESIDUAL_KIND}</p>
      <LegendRows rows={residualRows(ch)} noData={{ text: RESIDUAL_NO_DATA, n: ch.noData.length }} />
      <p className="legend-source">{RESIDUAL_SOURCE}</p>
    </LegendFrame>
  );
}
