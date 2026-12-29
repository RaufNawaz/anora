// The specification curve (the Shrines viewer's curveUI and curveShow, viewer_index.html 6109-6300):
// a logged test re-estimated under every combination of the choices ticked, the standardised
// coefficients sorted with their intervals above, and beneath them which choice each specification
// makes. Exploratory: the server fits it (src/anora/analysis/more.py) and logs nothing.
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Download } from "lucide-react";
import { apiUrl, api, pollJob, type Curve, type CurveChoices, type CurveItem, type Entry, type Job, type TestId, type Variables } from "./api";
import { capitalise, count } from "./format";
import { Failure } from "./Panels";
import { fn, fp, num, termName } from "./ResultCard";
import { useWidth } from "./ResultExtras";
import { toast } from "./Toasts";

const TF_SHORT: Record<string, string> = { none: "as it is", log1p: "log(1 + y)", z: "z-score", log1p_z: "z of log(1 + y)", asinh: "asinh", asinh_z: "z of asinh" };

/** The viewer's first ticks: controls (when there are any), the unit, the outcome's transform (OLS). */
function defaults(e: Entry): Required<CurveChoices> {
  return { c: e.spec.c.length > 0, u: true, tf: e.spec.model === "ols", fe: false, x: 0 };
}

/** The last curve drawn for each test, kept while the page is open. */
const drawn = new Map<TestId, Curve>();

/** The specification curve of a test: choices, a background job (POST /api/analyses/{id}/curve), then the chart. */
export function CurveView(props: { entry: Entry; vars: Variables; announce: (t: string) => void }) {
  const e = props.entry;
  const v = props.vars;
  const label = (k: string) => v.variables.find((x) => x.key === k)?.label ?? k;
  const [choices, setChoices] = useState<Required<CurveChoices>>(() => defaults(e));
  const [curve, setCurve] = useState<Curve | null>(drawn.get(e.id) ?? null);
  const [job, setJob] = useState<Job | null>(null);
  const [nSpecs, setNSpecs] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  // False once unmounted: pollJob stops asking and no state is set.
  const alive = useRef(true);
  useEffect(() => () => {
    alive.current = false;
  }, []);
  const busy = job !== null;
  const set = (k: keyof CurveChoices, val: boolean | number) => setChoices((c) => ({ ...c, [k]: val }));
  const hasFe = Object.values(v.fe_at).some((us) => us.length > 0);

  async function run() {
    setError(null);
    try {
      const { job: id, n_specs } = await api.curve(e.id, choices);
      setNSpecs(n_specs);
      props.announce(`Fitting ${count(n_specs)} specifications.`);
      const done = await pollJob(id, (j) => alive.current && setJob(j), () => !alive.current);
      if (!done) return;
      setJob(null);
      if (done.state === "failed") {
        setError(done.error ?? "the curve failed");
        return;
      }
      const c = done.result as Curve;
      drawn.set(e.id, c);
      setCurve(c);
      props.announce(c.summary.text);
      toast(`Specification curve of test #${e.id}: ${count(c.summary.n)} specifications`);
    } catch (err) {
      setJob(null);
      setError((err as Error).message);
    }
  }

  const xs = e.spec.x;
  return (
    <section className="sc" aria-labelledby="sc-title">
      <p className="kicker"><span className="tag">Test #{e.id}</span><span className="tag tag-accent">Exploratory, not logged</span></p>
      <h3 id="sc-title" className="visually-hidden">Specification curve of test #{e.id}</h3>
      {e.statement && <p className="cj-statement sc-statement">{e.statement}</p>}
      <form className="cj-form sc-form" onSubmit={(ev) => { ev.preventDefault(); if (!busy) void run(); }}>
        <fieldset className="field">
          <legend>Vary</legend>
          <label className="choice"><input type="checkbox" checked={choices.c} disabled={!e.spec.c.length} onChange={(ev) => set("c", ev.target.checked)} />
            Controls: every subset of the {e.spec.c.length ? count(e.spec.c.length) : "no"} control{e.spec.c.length === 1 ? "" : "s"}</label>
          <label className="choice"><input type="checkbox" checked={choices.u} onChange={(ev) => set("u", ev.target.checked)} />
            Unit: every unit where the variables exist</label>
          <label className="choice"><input type="checkbox" checked={choices.tf} disabled={e.spec.model !== "ols"} onChange={(ev) => set("tf", ev.target.checked)} />
            The outcome's transform{e.spec.model !== "ols" ? " (OLS only)" : ""}</label>
          <label className="choice"><input type="checkbox" checked={choices.fe} disabled={!hasFe} onChange={(ev) => set("fe", ev.target.checked)} />
            Fixed effects: none, or each level above the unit</label>
        </fieldset>
        {xs.length > 1 && (
          <div className="field">
            <label htmlFor="sc-x">The coefficient of</label>
            <select id="sc-x" value={choices.x} onChange={(ev) => set("x", Number(ev.target.value))}>
              {xs.map((x, i) => <option key={x.key} value={i}>{termName(label(x.key), x.tf)}</option>)}
            </select>
          </div>
        )}
        <div className="cj-actions">
          <button type="submit" className="btn btn-primary sc-run" disabled={busy}>{busy ? "Fitting…" : "Draw the curve"}</button>
          {curve && !busy && (
            <a className="btn btn-small sc-csv" href={apiUrl(`/api/analyses/${e.id}/curve.csv`)} download>
              <Download size={14} aria-hidden="true" /> Download CSV</a>
          )}
        </div>
        <div className="cj-validity" role="status" aria-live="polite">
          {busy && <div className="progress" aria-hidden="true" />}
          {busy && <p className="note">{nSpecs !== null ? `${count(nSpecs)} specifications` : ""}{job ? (job.state === "queued" ? `, queued${job.ahead ? ` (${job.ahead} ahead)` : ""}.` : `, ${job.seconds ?? 0} s.`) : "."}</p>}
        </div>
      </form>
      {error && <Failure text={capitalise(error)} />}
      {curve && !busy && <CurveResult key={JSON.stringify([curve.dims, curve.x, curve.summary.text])} c={curve} e={e} vars={v} />}
      <p className="note sc-note">{curve?.note ?? "Re-estimates this test under every combination of the choices ticked; it is not logged and adds no hypothesis to the multiple-testing count."}</p>
    </section>
  );
}

/** The rows beneath the curve: each choice that varies, each of its values a row, a dot where the
 * specification makes it. */
function indicatorRows(c: Curve, e: Entry, label: (k: string) => string, unitName: (k: string) => string) {
  const rows: { group: string; text: string; on: (x: CurveItem) => boolean }[] = [];
  const add = (group: string, values: string[], text: (v: string) => string, of: (x: CurveItem) => string) => {
    for (const val of values) rows.push({ group, text: text(val), on: (x) => of(x) === val });
  };
  const distinct = (f: (x: CurveItem) => string) => [...new Set(c.items.map(f))];
  const unitOf = (x: CurveItem) => x.spec.unit;
  const tfOf = (x: CurveItem) => x.spec.y?.tf ?? "none";
  const feOf = (x: CurveItem) => x.spec.fe ?? "";
  const xOf = (x: CurveItem) => x.spec.x[0]?.key ?? "";       // varies only in a class's curve (Course.tsx's debrief)
  if (distinct(xOf).length > 1) add("Explanatory", distinct(xOf), label, xOf);
  if (c.dims.u || distinct(unitOf).length > 1) add("Unit", distinct(unitOf), (u) => capitalise(unitName(u)), unitOf);
  if (c.dims.tf || distinct(tfOf).length > 1) add("Outcome", distinct(tfOf), (t) => TF_SHORT[t] ?? t, tfOf);
  if (c.dims.fe || distinct(feOf).length > 1) add("Fixed effects", distinct(feOf), (f) => (f ? `${unitName(f)}` : "none"), feOf);
  if (c.dims.c) for (const k of e.spec.c.map((w) => w.key)) rows.push({ group: "Controls", text: label(k), on: (x) => x.spec.c.some((w) => w.key === k) });
  return rows;
}

/** The curve drawn: also the class's curve in the forking-paths lab's debrief (Course.tsx). */
export function CurveResult(props: { c: Curve; e: Entry; vars: Variables }) {
  const { c, e, vars } = props;
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const label = (k: string) => vars.variables.find((x) => x.key === k)?.label ?? k;
  const unitName = (k: string) => vars.units.find((u) => u.key === k)?.name ?? k;
  const items = c.items;
  const rows = indicatorRows(c, e, label, unitName);
  const narrow = W < 520;
  const L = narrow ? 112 : 168, R = 12, T = 12, TOP = narrow ? 150 : 200, ROW = 18, GAP = 26;
  const H = T + TOP + GAP + rows.length * ROW + 8;
  const n = items.length;
  const step = n ? (W - L - R) / n : 0;
  const cx = (k: number) => L + step * (k + 0.5);
  const vals = items.flatMap((x) => [num(x.lo), num(x.hi), num(x.std)]).filter((x): x is number => x !== null);
  let y0 = Math.min(0, ...vals), y1 = Math.max(0, ...vals);
  const padY = (y1 - y0 || 1) * 0.06;
  y0 -= padY;
  y1 += padY;
  const sy = (v: number) => T + ((y1 - v) / (y1 - y0)) * TOP;
  const r = Math.max(1.6, Math.min(4, step * 0.32));
  const mark = Math.max(1.5, Math.min(8, step * 0.6));
  const tested = items.find((x) => x.as_tested);
  const term = termName(label(c.term.key), c.term.tf);
  const ticks = [y1 - padY, 0, y0 + padY].filter((t, i, a) => a.findIndex((u) => Math.abs(sy(u) - sy(t)) < 14) === i);

  return (
    <div className="sc-result">
      <p className="sc-summary">{c.summary.text}</p>
      <div className="sc-plot" ref={box}>
        {W > 0 && n > 0 && (
          <svg width={W} height={H} role="img" aria-labelledby="sc-svg-title sc-svg-desc">
            <title id="sc-svg-title">{`Specification curve: the standardised coefficient of ${term} in ${n} specifications, sorted`}</title>
            <desc id="sc-svg-desc">{`${c.summary.text} Top: each specification's standardised coefficient with its 95% interval${tested ? `; the specification as tested is rank ${tested.rank}` : ""}. Bottom: the choices each one makes.`}</desc>
            <g className="sc-axis">
              <line className="plot-zero" x1={L} x2={W - R} y1={sy(0)} y2={sy(0)} />
              {ticks.map((t) => <text key={t} className="plot-tick" x={L - 8} y={sy(t) + 4} textAnchor="end">{fn(t, 2)}</text>)}
              <text className="plot-label" x={L - 8} y={T + TOP + 16} textAnchor="end">Standardised coef.</text>
            </g>
            {items.map((x, k) => {
              const s = num(x.std), lo = num(x.lo), hi = num(x.hi);
              if (s === null) return null;
              const sig = (num(x.p) ?? 1) < 0.05;
              return (
                <g key={x.rank} className={`sc-pt${x.as_tested ? " sc-tested" : ""}${sig ? " sc-sig" : ""}`} style={{ "--i": k } as CSSProperties}>
                  <title>{`Rank ${x.rank}: standardised coefficient ${fn(s)} (${fn(lo)} to ${fn(hi)}); coefficient ${fn(x.b, 4)}, p ${fp(x.p)}, n ${x.n}${x.as_tested ? "; as tested" : ""}`}</title>
                  {lo !== null && hi !== null && <line className="sc-ci" x1={cx(k)} x2={cx(k)} y1={sy(lo)} y2={sy(hi)} />}
                  <circle className="sc-dot" cx={cx(k)} cy={sy(s)} r={x.as_tested ? r + 1.5 : r} />
                </g>
              );
            })}
            {tested && num(tested.std) !== null && (
              <text className="sc-tested-label" x={cx(tested.rank - 1)} y={T + 10} textAnchor={tested.rank > n / 2 ? "end" : "start"}>as tested</text>
            )}
            {rows.map((row, i) => {
              const y = T + TOP + GAP + i * ROW + ROW / 2;
              const first = i === 0 || rows[i - 1]!.group !== row.group;
              return (
                <g key={`${row.group}-${row.text}`} className="sc-row">
                  {first && i > 0 && <line className="sc-group-rule" x1={4} x2={W - R} y1={y - ROW / 2} y2={y - ROW / 2} />}
                  <text className="sc-row-label" x={L - 8} y={y + 4} textAnchor="end">
                    <title>{`${row.group}: ${row.text}`}</title>
                    {short(`${first ? `${row.group}: ` : ""}${row.text}`, narrow ? 17 : 27)}
                  </text>
                  {items.map((x, k) => (row.on(x)
                    ? <rect key={k} className={`sc-mark${x.as_tested ? " sc-tested" : ""}`} x={cx(k) - mark / 2} y={y - 5} width={mark} height={10} rx={Math.min(mark / 2, 3)} />
                    : null))}
                </g>
              );
            })}
          </svg>
        )}
      </div>
      <p className="note">Filled: p &lt; 0.05; hollow: not. {c.p_note}</p>
      {c.failed.length > 0 && <p className="note">{count(c.failed.length)} specification{c.failed.length === 1 ? "" : "s"} could not be estimated and {c.failed.length === 1 ? "is" : "are"} left out.</p>}
    </div>
  );
}

function short(s: string, max: number): string {
  return s.length > max ? `${s.slice(0, max - 1)}…` : s;
}
