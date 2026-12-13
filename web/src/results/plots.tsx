// A result card's drawn fit: average predictions across a regressor, a spline, the added-variable plot, and the
// residual plots the other checks reuse (against the fitted values, normal Q-Q).
import { useEffect, useId, useRef, useState } from "react";
import { api, type Spline, type Entry, type AvPlot, type Predictions, type Residuals } from "../api";
import { capitalise, count, fn, fp, num, termName } from "../format";
import { useWidth, Failure, useRequest } from "../Panels";

/** The added-variable plot of one regressor (GET /api/analyses/{id}/avplot?x=), on request. */
export function AvPlotPart(props: { e: Entry; label: (key: string) => string }) {
  const xs = props.e.spec.x;
  const [x, setX] = useState(0);
  const { d, busy, error, run } = useRequest<AvPlot>(props.e.id);
  useEffect(() => { setX(0); }, [props.e.id]);
  const load = (i: number) => {
    setX(i);
    run(() => api.avplot(props.e.id, i));
  };
  if (error) return <Failure text={capitalise(error)} onRetry={() => load(x)} />;
  const pick = xs.length > 1 && (
    <select className="cj-tf" value={x} disabled={busy} aria-label="Added-variable plot of" onChange={(ev) => load(Number(ev.target.value))}>
      {xs.map((v, i) => <option key={`${v.key}-${v.tf}`} value={i}>{termName(props.label(v.key), v.tf)}</option>)}
    </select>
  );
  if (!d) return <div className="cj-actions">{pick}<button type="button" className="btn btn-small" disabled={busy} onClick={() => load(x)}>
    {busy ? "Computing…" : "Added-variable plot"}</button></div>;
  const xName = termName(props.label(d.key), d.tf);
  return (
    <>
      {pick && <div className="cj-actions">{pick}</div>}
      <AvScatter d={d} xName={xName} yName={props.e.spec.y ? termName(props.label(props.e.spec.y.key), props.e.spec.y.tf) : "Outcome"} />
      <p className="note">Each dot is one of the {count(d.n)} units: the outcome and {xName}, each with the other regressors
        {props.e.spec.fe ? " and the fixed effects" : ""} partialled out (Stata's avplot). The line's slope, {fn(d.b, 3)}, is the
        test's coefficient; a dot far from the rest moves it most.</p>
    </>
  );
}

/** The partialled-out scatter with the slope through the origin, drawn at the box's width. */
function AvScatter(props: { d: AvPlot; xName: string; yName: string }) {
  const sid = useId();
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const H = 220;
  const P = props.d.points;
  const pad = { l: 56, r: 10, t: 10, b: 30 };
  const xsv = P.map((p) => p.x), ysv = P.map((p) => p.y);
  const x0 = Math.min(...xsv), x1 = Math.max(...xsv), y0 = Math.min(...ysv), y1 = Math.max(...ysv);
  const sx = (v: number) => pad.l + ((v - x0) / (x1 - x0 || 1)) * (W - pad.l - pad.r);
  const sy = (v: number) => pad.t + ((y1 - v) / (y1 - y0 || 1)) * (H - pad.t - pad.b);
  // One path of zero-length segments: the round caps in .plot-dots draw each dot, with no element per point.
  const dots = P.map((p) => `M${sx(p.x).toFixed(1)} ${sy(p.y).toFixed(1)}h0`).join("");
  const clampY = (v: number) => Math.max(y0, Math.min(y1, v));
  return (
    <div className="cj-plot" ref={box}>
      {W > 0 && P.length > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={`${sid}t ${sid}d`}>
          {/* role="img" with a title and desc: a screen reader hears one summary, not every dot. */}
          <title id={`${sid}t`}>{`${props.yName} against ${props.xName}, the other regressors partialled out`}</title>
          <desc id={`${sid}d`}>{`${P.length} points; the fitted line has slope ${fn(props.d.b, 3)}.`}</desc>
          <line className="plot-axis" x1={pad.l} x2={pad.l} y1={pad.t} y2={H - pad.b} />
          <line className="plot-axis" x1={pad.l} x2={W - pad.r} y1={H - pad.b} y2={H - pad.b} />
          {[y1, y0].map((v, i) => <text key={i} className="plot-tick" x={pad.l - 6} y={sy(v) + 4} textAnchor="end">{fn(v, 2)}</text>)}
          <text className="plot-tick" x={pad.l} y={H - 12} textAnchor="start">{fn(x0, 2)}</text>
          <text className="plot-tick" x={W - pad.r} y={H - 12} textAnchor="end">{fn(x1, 2)}</text>
          <text className="plot-label" x={(pad.l + W - pad.r) / 2} y={H - 12} textAnchor="middle">{props.xName} | others</text>
          <text className="plot-label" x={12} y={(pad.t + H - pad.b) / 2} textAnchor="middle" transform={`rotate(-90 12 ${(pad.t + H - pad.b) / 2})`}>{props.yName} | others</text>
          <path className="plot-dots" d={dots} />
          <line className="plot-line" x1={sx(x0)} y1={sy(clampY(props.d.b * x0))} x2={sx(x1)} y2={sy(clampY(props.d.b * x1))} />
        </svg>
      )}
    </div>
  );
}

/** A test's variable as a restricted cubic spline: is the relation linear? (GET /api/analyses/{id}/spline; rms's rcs). */
export function SplinePart(props: { e: Entry; label: (key: string) => string }) {
  const s = props.e.spec;
  const [x, setX] = useState(0);
  const [knots, setKnots] = useState(4);
  const { d, busy, error, run, reset } = useRequest<Spline>(props.e.id);
  useEffect(() => { setX(0); setKnots(4); }, [props.e.id]);
  const load = () => run(() => api.spline(props.e.id, x, knots));
  const pois = s.model === "poisson";
  const name = d ? termName(props.label(d.key), d.tf) : "";
  const stat = (w: Spline["nonlinear"]) => w.p == null ? "no p (too few degrees of freedom, or too few clusters for this many restrictions)"
    : `${pois ? "χ²" : "F"}(${w.df.join(", ")}) = ${fn(w.stat, 3)}, p ${fp(w.p)}`;
  return (
    <>
      <div className="cj-actions">
        {s.x.length > 1 && (
          <select className="cj-tf" value={x} aria-label="Variable" disabled={busy} onChange={(ev) => { setX(Number(ev.target.value)); reset(); }}>
            {s.x.map((t, i) => <option key={`${t.key}-${t.tf}-${i}`} value={i}>{termName(props.label(t.key), t.tf)}</option>)}
          </select>
        )}
        <select className="cj-tf" value={knots} aria-label="Knots" disabled={busy} onChange={(ev) => { setKnots(Number(ev.target.value)); reset(); }}>
          {[3, 4, 5].map((k) => <option key={k} value={k}>{k} knots</option>)}
        </select>
        <button type="button" className="btn btn-small" disabled={busy} onClick={load}>{busy ? "Fitting…" : "Is it a straight line? (spline)"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <>
          <PredictionPlot d={{ rows: d.rows }} ref_={d.rows.map((r) => r.linear)} xName={name}
            yName={pois ? "Ratio to the median" : "Difference from the median"} />
          <p className="note">{name} as a restricted cubic spline with {d.knots.length} knots (at {d.knots.map((v) => fn(v, 3)).join(", ")}; where rms’s rcs puts them: Harrell’s
            recommended quantiles, the outer two 5 values in from each end in samples under 100, and a heavily tied end its own knot), every other term as in the test. That the relation is a straight line: {stat(d.nonlinear)};
            {" "}that there is none: {stat(d.overall)}, under the test’s own standard errors. The solid curve is the spline
            {pois ? " (as a ratio of expected counts)" : ""} relative to the median, {fn(d.median, 3)}, with a 95% band; the dashed line is the test’s
            {" "}straight line. A small p for the first says the straight line misses a bend; a large one does not show the line is right. Not logged.</p>
        </>
      )}
    </>
  );
}

/** The average prediction across one regressor's range with a 95% band (GET /api/analyses/{id}/predictions?x=), on request. */
export function PredictionsPart(props: { e: Entry; label: (key: string) => string }) {
  const xs = props.e.spec.x;
  const [x, setX] = useState(0);
  const { d, busy, error, run } = useRequest<Predictions>(props.e.id);
  useEffect(() => { setX(0); }, [props.e.id]);
  const load = (i: number) => {
    setX(i);
    run(() => api.predictions(props.e.id, i));
  };
  if (error) return <Failure text={capitalise(error)} onRetry={() => load(x)} />;
  const pick = xs.length > 1 && (
    <select className="cj-tf" value={x} disabled={busy} aria-label="Predict across" onChange={(ev) => load(Number(ev.target.value))}>
      {xs.map((v, i) => <option key={`${v.key}-${v.tf}`} value={i}>{termName(props.label(v.key), v.tf)}</option>)}
    </select>
  );
  if (!d) return <div className="cj-actions">{pick}<button type="button" className="btn btn-small" disabled={busy} onClick={() => load(x)}>
    {busy ? "Computing…" : "Predicted outcome across its range"}</button></div>;
  const xName = termName(props.label(d.x.key), d.x.tf);
  const yName = d.model === "poisson" ? `Predicted ${props.label(d.y.key)}` : `Predicted ${termName(props.label(d.y.key), d.y.tf)}`;
  return (
    <>
      {pick && <div className="cj-actions">{pick}</div>}
      <PredictionPlot d={d} xName={xName} yName={yName} />
      <p className="note">The average over the test's {count(d.n)} units of the {d.model === "poisson" ? "predicted count" : "fitted outcome"} when
        every unit takes the value on the axis, the other variables as observed (Stata's margins, at()).
        {d.few ? " Too few residual degrees of freedom for a band." : " The band is 95% under the test's own standard errors (delta method)."}
        {d.slope && <>{" "}Averaged over the units, the predicted count changes by {fn(d.slope.b, 3)} per unit of {xName}
          {d.slope.lo != null && d.slope.hi != null ? ` (95%: ${fn(d.slope.lo, 3)} to ${fn(d.slope.hi, 3)})` : ""}, the average slope (Stata's margins, dydx()).</>}
        {" "}It is what the fit predicts, not what changing {xName} would do.</p>
    </>
  );
}

/** A prediction line with its band; `ref_` is a second line on the same scale (the spline's straight-line fit). */
function PredictionPlot(props: { d: Pick<Predictions, "rows">; xName: string; yName: string; ref_?: number[] }) {
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const H = 200;
  const R = props.d.rows;
  const pad = { l: 56, r: 10, t: 10, b: 30 };
  const ys = [...R.flatMap((r) => [r.y, r.lo ?? r.y, r.hi ?? r.y]), ...(props.ref_ ?? [])];
  const tid = useId();
  const first = R[0], last = R[R.length - 1];
  if (!first || !last) return null;
  const x0 = first.x, x1 = last.x;
  const y0 = Math.min(...ys), y1 = Math.max(...ys);
  const sx = (v: number) => pad.l + ((v - x0) / (x1 - x0 || 1)) * (W - pad.l - pad.r);
  const sy = (v: number) => pad.t + ((y1 - v) / (y1 - y0 || 1)) * (H - pad.t - pad.b);
  const line = R.map((r, i) => `${i ? "L" : "M"}${sx(r.x).toFixed(1)} ${sy(r.y).toFixed(1)}`).join("");
  const band = R.every((r) => r.lo !== null && r.hi !== null)
    ? R.map((r, i) => `${i ? "L" : "M"}${sx(r.x).toFixed(1)} ${sy(r.hi as number).toFixed(1)}`).join("")
      + [...R].reverse().map((r) => `L${sx(r.x).toFixed(1)} ${sy(r.lo as number).toFixed(1)}`).join("") + "Z"
    : null;
  return (
    <div className="cj-plot" ref={box}>
      {W > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={`${tid}-t ${tid}-d`}>
          <title id={`${tid}-t`}>{`${props.yName} across ${props.xName}`}</title>
          <desc id={`${tid}-d`}>{`From ${fn(first.y, 3)} at ${fn(x0, 3)} to ${fn(last.y, 3)} at ${fn(x1, 3)}.`}</desc>
          {band && <path className="plot-band" d={band} />}
          <line className="plot-axis" x1={pad.l} x2={pad.l} y1={pad.t} y2={H - pad.b} />
          <line className="plot-axis" x1={pad.l} x2={W - pad.r} y1={H - pad.b} y2={H - pad.b} />
          {[y1, (y0 + y1) / 2, y0].map((v, i) => <text key={i} className="plot-tick" x={pad.l - 6} y={sy(v) + 4} textAnchor="end">{fn(v, 3)}</text>)}
          <text className="plot-tick" x={pad.l} y={H - 12} textAnchor="start">{fn(x0, 3)}</text>
          <text className="plot-tick" x={W - pad.r} y={H - 12} textAnchor="end">{fn(x1, 3)}</text>
          <text className="plot-label" x={(pad.l + W - pad.r) / 2} y={H - 12} textAnchor="middle">{props.xName}</text>
          <text className="plot-label" x={12} y={(pad.t + H - pad.b) / 2} textAnchor="middle" transform={`rotate(-90 12 ${(pad.t + H - pad.b) / 2})`}>{props.yName}</text>
          {props.ref_ && <path className="plot-ref" d={props.ref_.map((v, i) => `${i ? "L" : "M"}${sx(R[i]?.x ?? x0).toFixed(1)} ${sy(v).toFixed(1)}`).join("")} />}
          <path className="plot-line" d={line} />
        </svg>
      )}
    </div>
  );
}

/** Residuals against fitted values: one path of round dots (thousands of hexagons stay one element). */
export function ResidualPlot(props: { r: Residuals }) {
  const sid = useId();
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const H = 180;
  const pts = props.r.fitted.map((f, i) => [num(f), num(props.r.resid[i] ?? null)] as const)
    .filter((p): p is readonly [number, number] => p[0] !== null && p[1] !== null);
  const pad = { l: 48, r: 10, t: 10, b: 28 };
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const yM = Math.max(1e-12, ...ys.map(Math.abs));
  const sx = (v: number) => pad.l + ((v - x0) / (x1 - x0 || 1)) * (W - pad.l - pad.r);
  const sy = (v: number) => pad.t + ((yM - v) / (2 * yM)) * (H - pad.t - pad.b);
  const d = pts.map(([x, y]) => `M${sx(x).toFixed(1)} ${sy(y).toFixed(1)}h0`).join("");
  return (
    <div className="cj-plot" ref={box}>
      {W > 0 && pts.length > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={`${sid}t ${sid}d`}>
          <title id={`${sid}t`}>Residuals against fitted values</title>
          <desc id={`${sid}d`}>{`${pts.length} points; fitted values from ${fn(x0)} to ${fn(x1)}, residuals between ${fn(Math.min(...ys))} and ${fn(Math.max(...ys))}. A residual is the observed outcome minus the fitted one.`}</desc>
          <line className="plot-zero" x1={pad.l} x2={W - pad.r} y1={sy(0)} y2={sy(0)} />
          <line className="plot-axis" x1={pad.l} x2={pad.l} y1={pad.t} y2={H - pad.b} />
          <line className="plot-axis" x1={pad.l} x2={W - pad.r} y1={H - pad.b} y2={H - pad.b} />
          {[yM, 0, -yM].map((v) => <text key={v} className="plot-tick" x={pad.l - 6} y={sy(v) + 4} textAnchor="end">{fn(v, 2)}</text>)}
          <text className="plot-tick" x={pad.l} y={H - 10} textAnchor="start">{fn(x0, 2)}</text>
          <text className="plot-tick" x={W - pad.r} y={H - 10} textAnchor="end">{fn(x1, 2)}</text>
          <text className="plot-label" x={(pad.l + W - pad.r) / 2} y={H - 10} textAnchor="middle">Fitted</text>
          <text className="plot-label" x={12} y={(pad.t + H - pad.b) / 2} textAnchor="middle" transform={`rotate(-90 12 ${(pad.t + H - pad.b) / 2})`}>Residual</text>
          <path className="plot-dots" d={d} />
        </svg>
      )}
    </div>
  );
}

/** Normal Q-Q plot of the standardised residuals (R's plot.lm, second panel): on the line when they are normal. */
export function QQPlot(props: { qq: { theory: number[]; resid: number[]; n: number } }) {
  const sid = useId();
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const H = 200;
  const { theory: q, resid: r } = props.qq;
  const pad = { l: 48, r: 10, t: 10, b: 28 };
  const m = Math.max(1e-12, ...q.map(Math.abs), ...r.map(Math.abs)) * 1.05;
  const sx = (v: number) => pad.l + ((v + m) / (2 * m)) * (W - pad.l - pad.r);
  const sy = (v: number) => pad.t + ((m - v) / (2 * m)) * (H - pad.t - pad.b);
  const d = q.map((x, i) => `M${sx(x).toFixed(1)} ${sy(r[i] ?? 0).toFixed(1)}h0`).join("");
  const out = r.filter((v, i) => Math.abs(v - (q[i] ?? 0)) > 1).length;
  return (
    <div className="cj-plot" ref={box}>
      {W > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={`${sid}t ${sid}d`}>
          <title id={`${sid}t`}>Normal Q-Q plot of the standardised residuals</title>
          <desc id={`${sid}d`}>{`${count(q.length)} of ${count(props.qq.n)} residuals, sorted, against the quantiles of a normal distribution; ${count(out)} lie more than 1 from the line, where normal residuals would sit.`}</desc>
          <line className="plot-zero" x1={sx(-m)} x2={sx(m)} y1={sy(-m)} y2={sy(m)} />
          <line className="plot-axis" x1={pad.l} x2={pad.l} y1={pad.t} y2={H - pad.b} />
          <line className="plot-axis" x1={pad.l} x2={W - pad.r} y1={H - pad.b} y2={H - pad.b} />
          {[m, 0, -m].map((v) => <text key={v} className="plot-tick" x={pad.l - 6} y={sy(v) + 4} textAnchor="end">{fn(v, 2)}</text>)}
          <text className="plot-label" x={(pad.l + W - pad.r) / 2} y={H - 10} textAnchor="middle">Normal quantile</text>
          <text className="plot-label" x={12} y={(pad.t + H - pad.b) / 2} textAnchor="middle" transform={`rotate(-90 12 ${(pad.t + H - pad.b) / 2})`}>Standardised residual</text>
          <path className="plot-dots" d={d} />
        </svg>
      )}
      <p className="note">Each residual over its own standard error, sorted, against where a normal sample of {count(props.qq.n)} would put it
        (R's plot of an lm, second panel). Points off the diagonal at the ends mean heavier or lighter tails than normal.</p>
    </div>
  );
}
