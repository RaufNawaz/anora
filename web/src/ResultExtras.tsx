// The rest of a result card (the Shrines viewer's verdict warnings, correlations, residual map,
// residuals-vs-fitted and MAUP table; viewer_index.html 4971-5136, 5895-6000): the server's
// warnings as it words them, the correlations, the data at the test's unit as CSV, the standardised
// residuals as a diverging map and against the fitted values, and the same test at every unit.
// Every figure is the server's (src/anora/analysis/more.py); results are worded as associations.
//
// Wiring a check: api.ts gets a method (its route) and the answer's interface; an XPart here asks on
// a button press, drops late answers (`shown` or `asked`) and clears itself when props.e.id changes,
// since ResultCard is not keyed by test and so keeps each Part mounted across tests; ResultCard.tsx
// places the Part in one of its sections, gated by the model (OLS or Poisson) and the SE choice.
import { useEffect, useId, useRef, useState, type CSSProperties, type RefObject } from "react";
import { Download, Info, Map as MapIcon, TriangleExclamationPoint } from "lucide-react";
import { apiUrl, api, pollJob, type Diagnostics, type Dispersion, type Dominance, type CjUnit, type Gwr, type Huber, type Gamma, type Ppml, type Weighted, type Jackknife, type Tobit, type SpatialLag, type InfoCriteria, type Interaction, type Iv, type NegBin, type ZeroInflated, type Hurdle, type Permutation, type Joint, type Lisa, type Logit, type Lincom, type Equivalence, type Dfbeta, type Spline, type Predictive, type Compare, type Quantile, type Regimes, type Mixed, type MixedMethod, type BoxCox, type ResidualCorrelogram, type Entry, type AvPlot, type Predictions, type Sensitivity, type WildBoot, type EveryUnit, type Job, type LmTests, type Num, type Residuals, type TestId, type Variables } from "./api";
import { capitalise, count, csvCell } from "./format";
import type { Choropleth } from "./MapView";
import type { KindsMap } from "./Crosswalk";
import { LISA_ROWS, MoranPlot, lisaKinds } from "./Explore";
import { Failure } from "./Panels";
import { fn, fp, num, termName } from "./ResultCard";
import { heldAt, PRuleNote } from "./PRule";
import { toast } from "./Toasts";

/** A request from elsewhere (the command palette) to act on the card shown; `n` makes each new; `check` the
 * registry's key of the check to ask (kind "check"). */
export type CardAction = { kind: "every" | "residual" | "check"; n: number; check?: string };

/** The last request of each kind acted on: a card mounted later must not act on it again. */
const acted: Record<CardAction["kind"], number> = { every: 0, residual: 0, check: 0 };
export function fresh(a: CardAction | undefined, kind: CardAction["kind"]): boolean {
  if (!a || a.kind !== kind || a.n <= acted[kind]) return false;
  acted[kind] = a.n;
  return true;
}

/** The residual map the app draws: a test's standardised residuals at its level. */
export interface ResidualMap { id: TestId; level: number; ids: string[]; std: Num[]; what: string }

/** The class bounds in residual SDs, symmetric around 0: five classes, the middle one neutral. */
const BOUNDS = [-1.5, -0.5, 0.5, 1.5];
export const CLASS_TEXT = ["below −1.5", "−1.5 to −0.5", "−0.5 to 0.5", "0.5 to 1.5", "above 1.5"];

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
    const v = num(r.std[i]);
    if (v === null) return;
    units[residualClass(v)]!.push(id);
    fitted.add(id);
  });
  return { level: r.level, steps: [1, 2, 3, 4, 5], units, noData: [...allIds].filter((id) => !fitted.has(id)), palette: "div" };
}

/** The map's key for the residual map, in the data legend's place and look. */
export function ResidualLegend(props: { id: TestId; what: string; choropleth: Choropleth; elsewhere: { levelName: string; onShow: () => void } | null; onClear: () => void }) {
  const ch = props.choropleth;
  return (
    <section className="legend legend-resid" aria-labelledby="legend-title">
      <div className="legend-head">
        <h2 id="legend-title">Residual (SD)</h2>
        <button type="button" className="link legend-clear" onClick={props.onClear}>Remove from the map</button>
      </div>
      {props.elsewhere && (
        <p className="legend-note">Drawn at the {props.elsewhere.levelName} level.{" "}
          <button type="button" className="link" onClick={props.elsewhere.onShow}>Show it</button></p>
      )}
      <p className="legend-kind">Test #{props.id}: {props.what}, over the residuals' standard deviation</p>
      <ul className="legend-rows">
        {CLASS_TEXT.map((t, k) => (
          <li key={k}>
            <span className="swatch" style={{ background: `var(--div-${k + 1})` }} aria-hidden="true" />
            <span className="legend-bounds">{t}</span>
            <span className="legend-n num">{count(ch.units[k]!.length)}</span>
          </li>
        ))}
        <li>
          <span className="swatch swatch-none" aria-hidden="true" />
          <span className="legend-bounds">Not in the test</span>
          <span className="legend-n num">{count(ch.noData.length)}</span>
        </li>
      </ul>
      <p className="legend-source">Teal: below the fit; brown: above it.</p>
    </section>
  );
}

/** The element's width in CSS pixels, kept current. */
export function useWidth(ref: RefObject<HTMLElement | null>): number {
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(Math.floor(el.clientWidth)));
    ro.observe(el);
    setW(Math.floor(el.clientWidth));
    return () => ro.disconnect();
  }, [ref]);
  return w;
}

// --- read with care, and the correlations -------------------------------------------------------

/** The server's warnings on the test, each with the term it concerns, in the server's order (decision 20,
 * anora.analysis.flags.care_order): the first three, "and N more" for the rest; "Exploratory" always, uncounted. */
export function ReadWithCare(props: { e: Entry }) {
  const { e } = props;
  const [open, setOpen] = useState<TestId | null>(null);   // the test whose rest is open (the card outlives a test)
  if (!e.flags) return null;
  const nameOf = (key: string) => {
    const j = e.terms.findIndex((t) => t.role === "x" && t.key === key);
    return j >= 0 ? e.names?.[j] ?? key : key;
  };
  const more = e.flags.length - 3, flags = open === e.id ? e.flags : e.flags.slice(0, 3);
  const exploratory = e.plan_status === "exploratory" ? "logged after the plan was sealed, and not in it."
    : e.spec.x.length > 0 && e.spec.x.every((x) => x.sign === "0") ? "no sign was predicted." : null;
  return (
    <div className="cj-care" role="group" aria-labelledby="cj-care-title">
      <h4 id="cj-care-title">Read with care</h4>
      {flags.length || exploratory ? (
        <ul className="cj-flags" id={`cj-flags-${e.id}`}>
          {flags.map((f, i) => (
            <li key={`${f.term}-${f.key}-${i}`} data-key={f.key} className={`cj-flag cj-flag-${f.severity}`} style={{ "--i": i } as CSSProperties}>
              {f.severity === "warning"
                ? <TriangleExclamationPoint size={15} aria-hidden="true" className="cj-flag-icon" />
                : <Info size={15} aria-hidden="true" className="cj-flag-icon" />}
              <span><span className="cj-flag-kind">{f.severity === "warning" ? "Warning" : "Note"}, {nameOf(f.term)}:</span> {f.text}</span>
            </li>
          ))}
          {exploratory && <li className="cj-flag cj-flag-note cj-flag-exploratory"><Info size={15} aria-hidden="true" className="cj-flag-icon" />
            <span><span className="cj-flag-kind">Exploratory:</span> {exploratory}</span></li>}
        </ul>
      ) : null}
      {!e.flags.length && <p className="note">No warning on this test from the checks Anora makes; the caveats below still apply.</p>}
      {more > 0 && <button type="button" className="link cj-care-more" aria-expanded={open === e.id} aria-controls={`cj-flags-${e.id}`}
        onClick={() => setOpen(open === e.id ? null : e.id)}>{open === e.id ? "Show the first three" : `and ${more} more`}</button>}
    </div>
  );
}

/** Each term's Pearson and Spearman correlation with the outcome, as logged with the test (no request). */
export function Correlations(props: { e: Entry }) {
  const { e } = props;
  if (!e.corr?.length) return null;
  return (
    <section aria-labelledby="cj-corr-title">
      <h3 id="cj-corr-title">Correlations with the outcome</h3>
      <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="Correlations with the outcome">
        <table className="cj-table cj-corr">
          <thead>
            <tr><th scope="col">Term</th><th scope="col" className="num">Pearson r</th><th scope="col" className="num">p</th>
              <th scope="col" className="num">Spearman ρ</th><th scope="col" className="num">p</th></tr>
          </thead>
          <tbody>
            {e.corr.map((c) => (
              <tr key={`${c.key}-${c.tf}`}><th scope="row">{c.name}</th><td className="num">{fn(c.r)}</td><td className="num">{fp(c.pr)}</td>
                <td className="num">{fn(c.rho)}</td><td className="num">{fp(c.ps)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      {e.corr_note && <p className="note cj-table-note">{e.corr_note}</p>}
    </section>
  );
}

// --- the residuals --------------------------------------------------------------------------------

/** The residuals (GET /api/analyses/{id}/units) as a plot, and as a map at the test's level on request. */
export function ResidualsSection(props: {
  e: Entry;
  unitPlural: string;
  /** The test whose residuals are on the map now, or null. */
  mapped: TestId | null;
  onMap: (r: ResidualMap | null) => void;
  action?: CardAction;
  announce: (t: string) => void;
}) {
  const { e } = props;
  const [res, setRes] = useState<Residuals | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let stop = false;
    setRes(null);
    setError(null);
    api.residuals(e.id).then((r) => !stop && setRes(r)).catch((err) => !stop && setError((err as Error).message));
    return () => {
      stop = true;
    };
  }, [e.id]);

  const on = props.mapped === e.id;
  const canMap = res !== null && res.level !== null;
  const toggle = () => {
    if (!res || res.level === null) return;
    if (on) {
      props.onMap(null);
      props.announce("The residual map is off; the map shows what it showed before.");
    } else {
      props.onMap({ id: e.id, level: res.level, ids: res.ids, std: res.std, what: res.what });
      props.announce(`The residuals of test #${e.id} are drawn on the map, in standard deviations.`);
    }
  };
  useEffect(() => {
    // A palette request may arrive before the residuals: it waits for canMap, and fresh() runs it once.
    if (!canMap || !fresh(props.action, "residual")) return;
    toggle();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.action, canMap]);

  return (
    <section className="cj-resid" aria-labelledby="cj-resid-title">
      <h3 id="cj-resid-title">Residuals</h3>
      {error ? <Failure text={capitalise(error)} /> : !res ? (
        <><p className="visually-hidden">Reading the residuals.</p><div className="skeleton" aria-hidden="true"><span className="sk sk-row" /></div></>
      ) : (
        <>
          <div className="cj-actions">
            <button type="button" className="btn btn-small cj-resid-toggle" aria-pressed={on} disabled={!canMap} onClick={toggle}>
              <MapIcon size={14} aria-hidden="true" /> Residual map{on ? ": on" : ""}</button>
          </div>
          {!canMap && <p className="note">Hexagon residuals are not drawn as a map here; the plot below shows them.</p>}
          <p className="note">Each of the {count(res.n)} {props.unitPlural} in the fit, coloured by its residual over the residuals'
            standard deviation, symmetric around 0. A pattern on the map is what Moran's I above measures.</p>
          <ResidualPlot r={res} />
        </>
      )}
    </section>
  );
}

const LM_ROWS = [["lm_lag", "LM lag"], ["rlm_lag", "Robust LM lag"], ["lm_error", "LM error"], ["rlm_error", "Robust LM error"],
  ["sarma", "SARMA (lag and error)"]] as const;
const WX_ROWS = [["lm_wx", "LM WX (neighbours’ averages)"], ["rlm_wx", "Robust LM WX"], ["rlm_lag_sdm", "Robust LM lag, given WX"],
  ["lm_sdm", "Spatial Durbin (lag and WX)"], ["lm_slx_error", "SLX error (error and WX)"]] as const;

/** The Lagrange multiplier tests for a spatial lag or error process (GET /api/analyses/{id}/lm), on request. */
export function LmTestsPart(props: { e: Entry }) {
  const shown = useRef(props.e.id);                 // the test on screen: a late answer for another is dropped
  shown.current = props.e.id;
  const [d, setD] = useState<LmTests | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Another test opened in the same card: clear this one's answer (the pattern every Part repeats).
  useEffect(() => { setD(null); setError(null); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.lmTests(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "LM tests for a spatial lag or error"}</button></div>;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Lagrange multiplier test</th><th scope="col">χ²</th><th scope="col">df</th><th scope="col">p</th></tr></thead>
          <tbody>{LM_ROWS.map(([k, t]) => (
            <tr key={k}><th scope="row">{t}</th><td className="num">{fn(d.tests[k].stat, 3)}</td><td className="num">{d.tests[k].df}</td><td className="num">{fp(d.tests[k].p)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      {d.others.length > 0 && (
        <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">p under other neighbours (the tests can favour a different process when the neighbours change)</caption>
            <thead><tr><th scope="col">Test</th>{d.others.map((o) => <th key={o.w} scope="col">{capitalise(o.w)}</th>)}</tr></thead>
            <tbody>{LM_ROWS.map(([k, t]) => (
              <tr key={k}><th scope="row">{t}</th>{d.others.map((o) => <td key={o.w} className="num">{fp(o.tests[k].p)}</td>)}</tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <p className="note">Anselin et al. (1996), as GeoDa, spreg and spdep report them: {d.w}, row-standardised
        {d.isolates ? `, ${count(d.isolates)} without a neighbour` : ""}. The robust forms hold when the other
        process is also present; together they suggest a spatial lag or error model to try. They estimate none, and
        they do not say why.</p>
      {"error" in d.durbin ? <p className="note">The WX tests: {d.durbin.error}.</p> : (
        <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">Whether the neighbours’ averages of the test’s variables (WX) belong (Koley and Bera 2024, as spreg)</caption>
            <thead><tr><th scope="col">Test</th><th scope="col">Statistic</th><th scope="col">df</th><th scope="col">p</th></tr></thead>
            <tbody>{WX_ROWS.map(([k, t]) => {
              const r = (d.durbin as Exclude<LmTests["durbin"], { error: string }>)[k];
              return <tr key={k}><th scope="row">{t}</th><td className="num">{fn(r.stat, 3)}</td><td className="num">{r.df}</td><td className="num">{fp(r.p)}</td></tr>;
            })}</tbody>
          </table>
          <p className="note">LM WX against SLX; the robust forms hold when the other term (rho or WX) is present too, so between a
            spatial lag, SLX and a Spatial Durbin model they point to the one to try. They estimate none of them.</p>
        </div>)}
      {d.moran_exact && ("error" in d.moran_exact
        ? <p className="note">Exact Moran’s I test: {d.moran_exact.error}.</p>
        : <p className="note">Moran’s I of the residuals, {fn(d.moran_exact.I, 3)}: exact p {fp(d.moran_exact.p)} (standard deviate
          {" "}{fn(d.moran_exact.sd, 2)}; Tiefelsdorf’s exact distribution under normal errors, as spdep’s lm.morantest.exact),
          more reliable than the usual normal approximation in small samples.</p>)}
    </>
  );
}

/** VIF, Breusch-Pagan, Jarque-Bera and RESET of an OLS test (GET /api/analyses/{id}/diagnostics), on request. */
/** Each variable's Shapley share of an OLS test's R² (GET /api/analyses/{id}/dominance), on request. */
export function DominancePart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<Dominance | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.dominance(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "Each variable’s share of R²"}</button></div>;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">Role</th><th scope="col">Share of R²</th><th scope="col">Of the variables’ part</th><th scope="col">Beta</th></tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              <td>{t.role === "x" ? "explanatory" : "control"}</td><td className="num">{fn(t.share, 3)}</td>
              <td className="num">{t.standardized == null ? "—" : `${(100 * t.standardized).toFixed(0)}%`}</td><td className="num">{fn(t.beta, 3)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">R² is {fn(d.r2_full, 3)}{d.fe ? `, of which the fixed effects alone give ${fn(d.r2_base, 3)}` : ""}. Each
        variable’s share is its gain in R² when it joins the others, averaged over every order they could enter (Shapley;
        R’s relaimpo “lmg”, Stata’s domin), so the shares add up to what the variables give together. Correlated variables
        split what they share. Beta is the coefficient in standard deviations of the outcome per standard deviation of the
        variable (Stata’s regress, beta), on the test’s units. Both describe the fit in this sample, not what any variable does.</p>
    </>
  );
}

/** The OLS test with a random intercept by province or district (GET /api/analyses/{id}/mixed; Stata's mixed), on
 * request: how much of what the variables leave unexplained lies between the groups. */
export function MixedPart(props: { e: Entry; label: (key: string) => string; groups: { key: string; plural: string }[] }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [group, setGroup] = useState(props.groups[0]?.key ?? "");
  const pois = props.e.spec.model === "poisson";
  const [method, setMethod] = useState<MixedMethod>(pois ? "aghq" : "reml");
  const [vc, setVc] = useState<"model" | "robust">("model");
  const [x, setX] = useState<number | null>(null);
  const [d, setD] = useState<Mixed | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); setMethod(pois ? "aghq" : "reml"); setVc("model"); setX(null); }, [props.e.id, pois]);
  const glm = pois || method === "logit";             // model-based errors, no random slope, no Hausman
  const g = props.groups.some((z) => z.key === group) ? group : props.groups[0]?.key ?? "";
  if (!props.groups.length) return null;
  const within = d?.terms.some((t) => t.b_fe !== null) ?? false;   // no column of dashes when the tests could not run
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.mixed(id, g, method, vc, x).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions">
        {props.groups.length > 1 && <label>Within <select value={g} onChange={(ev) => { setGroup(ev.target.value); setD(null); }}>
          {props.groups.map((z) => <option key={z.key} value={z.key}>{z.plural}</option>)}</select></label>}
        <label>Fitted by <select value={method} onChange={(ev) => { const m = ev.target.value as MixedMethod; setMethod(m); if (m === "reml" || m === "logit") setVc("model"); if (m === "logit") setX(null); setD(null); }}>
          {pois ? <><option value="aghq">maximum likelihood, 30 quadrature points</option><option value="laplace">Laplace approximation (glmer’s default)</option>
            <option value="nb">negative binomial counts, 30 quadrature points</option></>
            : <><option value="reml">REML</option><option value="ml">maximum likelihood</option>
              <option value="logit">logit of a 0/1 outcome, 30 quadrature points</option></>}</select></label>
        {!glm && <><label>Errors <select value={vc} onChange={(ev) => { const v = ev.target.value as "model" | "robust"; setVc(v); if (v === "robust") { setMethod("ml"); setX(null); } setD(null); }}>
          <option value="model">model-based</option><option value="robust">robust, clustered by group (ML)</option></select></label>
        <label>Slope free too <select value={x ?? ""} onChange={(ev) => { const v = ev.target.value === "" ? null : Number(ev.target.value); setX(v); if (v !== null) setVc("model"); setD(null); }}>
          <option value="">none</option>
          {props.e.spec.x.map((v, i) => <option key={`${v.key}-${v.tf}`} value={i}>{termName(props.label(v.key), v.tf)}</option>)}</select></label></>}
        <button type="button" className="btn btn-small" disabled={busy} onClick={load}>
          {busy ? "Computing…" : glm ? `How much do ${props.groups.find((z) => z.key === g)?.plural ?? g} differ beyond the variables?`
            : `How much of the rest lies between ${props.groups.find((z) => z.key === g)?.plural ?? g}?`}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <>
          <div className="cj-table-wrap">
            <table className="cj-table">
              <caption className="note">A random intercept for each of {count(d.n_groups)} {d.plural} ({d.sizes[0] === d.sizes[2] ? `${count(d.sizes[0])} units each`
                : `${count(d.sizes[0])} to ${count(d.sizes[2])} units, ${fn(d.sizes[1], 1)} on average`}), as Stata’s {d.model === "poisson"
                ? d.method === "nb" ? "menbreg with 30 adapted quadrature points (intpoints(30)): negative binomial counts, more spread than Poisson allows"
                  : `mepoisson ${d.method === "laplace" ? "with intmethod(laplace) and lme4’s glmer" : "with 30 adapted quadrature points (intpoints(30)), the integral to rounding"}`
                : d.method === "logit" ? "melogit with 30 adapted quadrature points (intpoints(30)): a logit of the 0/1 outcome"
                : `mixed ${d.method === "reml" ? "with reml" : "(maximum likelihood)"}`}.</caption>
              <thead><tr><th scope="col">Variable</th><th scope="col">{d.method === "nb" ? "Negative binomial" : d.method === "logit" ? "Logit" : d.model === "poisson" ? "Poisson" : "OLS"}, same units</th><th scope="col">Random intercept</th><th scope="col">p</th>{within && <th scope="col">Within {d.plural} (fixed effects)</th>}</tr></thead>
              <tbody>
                {d.terms.map((t) => (
                  <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{t.role === "const" ? "Intercept" : termName(props.label(t.key), t.tf)}</th>
                    <td className="num">{fn(t.b_ols, 3)}</td><td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td><td className="num">{fp(t.p)}</td>
                    {within && <td className="num">{t.b_fe === null || t.se_fe === null ? "—" : `${fn(t.b_fe, 3)} (${fn(t.se_fe, 3)})`}</td>}</tr>
                ))}
              </tbody>
            </table>
          </div>
          {d.sd_e === null || d.icc === null || d.method === "logit" ? <p className="note">Between {d.plural}: sd {fn(d.sd_u, 3)} on the {d.method === "logit" ? "log-odds" : "log"} scale{d.sd_u > 0 ? `: a group one sd
            above the median group ${d.method === "logit" ? "has" : "is expected to have"} ${fn(Math.exp(d.sd_u), 2)} times its ${d.method === "logit" ? "odds" : "counts"} at the same values of the variables` : ""}.{d.method === "logit" && d.icc !== null
              ? ` ICC on the latent scale (Stata’s estat icc) ${fn(d.icc, 3)}.` : ""} LR test that no variance lies between
            them, χ̄²(01) = {fn(d.lr, 2)}, p {fp(d.p_lr)}.{d.sd_u === 0 ? ` The best fit puts none between them, so it is ${d.method === "nb" ? "nbreg" : d.method === "logit" ? "logit" : "Poisson"}’s.` : ""}{d.alpha === null ? ""
              : d.alpha === 0 ? " No overdispersion beyond the groups: α runs to 0, so the fit is mepoisson’s."
              : ` Overdispersion α = ${fn(d.alpha, 3)}: the counts’ variance is μ + αμ².`} Standard
            errors are model-based, not clustered.{d.fe ? " The test’s fixed effects are left out: the random intercept stands in for them." : ""}
            {d.no_group ? ` ${count(d.no_group)} units in no group are left out.` : ""}{d.quad_gap != null && d.quad_gap > 1e-6
              ? ` With 60 quadrature points instead of 30 the log likelihood moves by ${d.quad_gap.toPrecision(2)}: small groups with a large spread between them, so these numbers are approximate to about that order (Stata’s too).` : ""}</p>
          : <p className="note">Between {d.plural}: sd {fn(d.sd_u, 3)}; within: sd {fn(d.sd_e, 3)}. ICC = {fn(d.icc, 3)}: the share of
            what the variables leave unexplained that lies between {d.plural}. LR test that it is none, χ̄²(01) = {fn(d.lr, 2)},
            p {fp(d.p_lr)}.{d.sd_u === 0 ? " The best fit puts no variance between them, so it is OLS’s." : ""} {d.vc === "robust" ? `Standard errors clustered by ${d.plural}, as Stata’s vce(robust).` : "Standard errors are model-based (one variance within, one between), not clustered."}
            {d.fe ? " The test’s fixed effects are left out: the random intercept stands in for them." : ""}
            {d.no_group ? ` ${count(d.no_group)} units in no group are left out.` : ""}</p>}
          {d.tests === null ? null : "error" in d.tests ? <p className="note">Hausman’s and Mundlak’s tests could not be run: {d.tests.error}.</p> : (
            <p className="note">Is a random intercept enough? It assumes the {d.plural}’ intercepts are unrelated to the variables;
              the within column does not. Hausman’s test (Stata’s hausman fe re) compares the within column with xtreg, re’s Swamy–Arora
              fit, which is close to, but not the same as, the random intercept column: χ²({d.tests.h_df}) = {fn(d.tests.h, 2)}
              {d.tests.h < 0 ? ": negative, so its assumptions fail on these data; read Mundlak’s test" : heldAt(d, "tests", "h_p") ? ", p withheld" : d.tests.h_p === null ? "" : `, p ${fp(d.tests.h_p)}`}.
              {d.tests.mundlak === null || (d.tests.mundlak_p === null && !heldAt(d, "tests", "mundlak_p")) ? " Mundlak’s test has no group mean left to test: each is collinear with the variables." : <> Mundlak’s test adds
              each variable’s mean within {d.plural} to the random-intercept model and tests that their coefficients are all 0, with standard
              errors clustered by {d.plural}: χ²({d.tests.mundlak_df}) = {fn(d.tests.mundlak, 2)}, p {heldAt(d, "tests", "mundlak_p") ? "withheld" : fp(d.tests.mundlak_p)}.</>} A small p: the
              coefficients within {d.plural} and the random intercept’s differ by more than chance. Hausman’s assumes errors with one variance,
              independent within {d.plural}; Mundlak’s does not, so where they disagree, read Mundlak’s. Variables constant within {d.plural},
              and variables or means collinear with others there, are left out of both.</p>)}
          {d.slope && ("error" in d.slope ? <p className="note">The random slope could not be fitted: {d.slope.error}.</p> : (() => {
            const s = d.slope;
            const v = props.e.spec.x[s.x]!;
            const xn = termName(props.label(v.key), v.tf);
            return (
              <div className="cj-table-wrap">
                <table className="cj-table">
                  <caption className="note">With the slope on {xn} free to differ by {d.plural} as well (Stata’s cov(unstructured)): its mean
                    {" "}{fn(s.terms[1 + s.x]!.b, 3)} ({fn(s.terms[1 + s.x]!.se, 3)}), its sd across them {fn(s.sd_u1, 3)}, the intercepts’ sd {fn(s.sd_u0, 3)} (where {xn} is 0)
                    {s.corr === null ? "" : `, their correlation ${fn(s.corr, 2)}`}. LR test against a random intercept alone, χ²(2) = {fn(s.lr, 2)},
                    p {fp(s.p_lr)} (conservative: a variance cannot be below 0). The slopes below are the mean plus each group’s best linear
                    unbiased prediction (Stata’s predict, reffects), pulled toward the mean where a group has few units or little spread in {xn}.{s.corr !== null && Math.abs(s.corr) >= 0.999
                    ? " The correlation sits at ±1, the edge of its range: these data do not separate the slope’s spread from the intercepts’." : ""}</caption>
                  <thead><tr><th scope="col">{capitalise(d.plural)}</th><th scope="col">Slope on {xn}</th></tr></thead>
                  <tbody>{s.groups.map((z) => <tr key={z.id}><th scope="row">{z.name}</th><td className="num">{fn(z.slope, 3)}</td></tr>)}</tbody>
                </table>
              </div>);
          })())}
        </>
      )}
    </>
  );
}

/** The OLS test with every coefficient free across provinces or districts, and Chow's tests that they do not
 * differ (GET /api/analyses/{id}/regimes; spreg's OLS_Regimes), on request. */
export function RegimesPart(props: { e: Entry; label: (key: string) => string; groups: { key: string; plural: string }[] }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [group, setGroup] = useState(props.groups[0]?.key ?? "");
  const [vc, setVc] = useState<"classical" | "white">("classical");
  const [d, setD] = useState<Regimes | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const g = props.groups.some((z) => z.key === group) ? group : props.groups[0]?.key ?? "";
  if (!props.groups.length) return null;
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.regimes(id, g, vc).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  const name = (t: Regimes["terms"][number]) => t.role === "const" ? "Intercept" : termName(props.label(t.key), t.tf);
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions">
        {props.groups.length > 1 && <label>Across <select value={g} onChange={(ev) => { setGroup(ev.target.value); setD(null); }}>
          {props.groups.map((z) => <option key={z.key} value={z.key}>{z.plural}</option>)}</select></label>}
        <label>Errors <select value={vc} onChange={(ev) => { setVc(ev.target.value as "classical" | "white"); setD(null); }}>
          <option value="classical">classical</option><option value="white">robust (White)</option></select></label>
        <button type="button" className="btn btn-small" disabled={busy} onClick={load}>
          {busy ? "Computing…" : `Does the fit differ across ${props.groups.find((z) => z.key === g)?.plural ?? g}?`}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <>
          <div className="cj-table-wrap">
            <table className="cj-table">
              <thead><tr><th scope="col">{capitalise(d.plural)}</th><th scope="col">N</th>
                {d.terms.map((t) => <th scope="col" key={`${t.role}-${t.key}-${t.tf}`}>{name(t)}</th>)}</tr></thead>
              <tbody>
                {d.regimes.map((r) => (
                  <tr key={r.id}><th scope="row">{r.name}</th><td className="num">{count(r.n)}</td>
                    {r.b.map((b, j) => <td className="num" key={j}>{fn(b, 3)}</td>)}</tr>
                ))}
                <tr><th scope="row">Chow χ² (p)</th><td className="num">—</td>
                  {d.cols.map((c, j) => <td className="num" key={j}>{fn(c.stat, 2)} ({fp(c.p)})</td>)}</tr>
              </tbody>
            </table>
          </div>
          <p className="note">Jointly, χ²({d.joint.df}) = {fn(d.joint.stat, 2)}, p {fp(d.joint.p)}: a small p says the
            coefficients differ across these {d.plural}, not why. Each column’s test asks whether that coefficient is the same in
            every one of them. {d.vc === "white" ? "Robust (White) errors, as spreg’s OLS_Regimes." : "Classical errors with one error variance, as spreg’s OLS_Regimes."}
            {d.fe ? " The test’s fixed effects are left out: each group’s own intercept stands in." : ""}
            {d.no_group ? ` ${count(d.no_group)} units in no group are left out.` : ""}</p>
          {([["lag", d.lag], ["error", d.error]] as const).map(([kind, m]) => "error" in m
            ? <p className="note" key={kind}>The spatial {kind} model by {d.plural} could not be fitted: {m.error}.</p> : (
            <div className="cj-table-wrap" key={kind}>
              <table className="cj-table">
                <caption className="note">{"rho" in m
                  ? <>The same, with the neighbours’ average outcome added (a spatial lag model, one ρ for all, as spreg’s
                    GM_Lag_Regimes): ρ = {fn(m.rho, 3)} ({fn(m.se_rho, 3)}), p {fp(m.p_rho)}.</>
                  : <>The same, with each unit’s error tied to its neighbours’ errors (a spatial error model, one λ for all, as
                    spreg’s {d.vc === "white" ? "GM_Error_Het_Regimes" : "GM_Error_Regimes"}): λ = {fn(m.lam, 3)}
                    {m.se_lam != null ? ` (${fn(m.se_lam, 3)}), p ${fp(m.p_lam ?? null)}` : ""}.
                    {m.at_bound ? " λ is at the edge of its range: the error process is not identified well by these data." : ""}</>}
                  {" "}Jointly, χ²({m.joint.df}) = {fn(m.joint.stat, 2)}, p {fp(m.joint.p)}.</caption>
                <thead><tr><th scope="col">{capitalise(d.plural)}</th>
                  {d.terms.map((t) => <th scope="col" key={`${t.role}-${t.key}-${t.tf}`}>{name(t)}</th>)}</tr></thead>
                <tbody>
                  {d.regimes.map((r, i) => (
                    <tr key={r.id}><th scope="row">{r.name}</th>
                      {(m.b[i] ?? []).map((b, j) => <td className="num" key={j}>{fn(b, 3)}</td>)}</tr>
                  ))}
                  <tr><th scope="row">Chow χ² (p)</th>
                    {m.cols.map((c, j) => <td className="num" key={j}>{fn(c.stat, 2)} ({fp(c.p)})</td>)}</tr>
                </tbody>
              </table>
            </div>))}
        </>
      )}
    </>
  );
}

/** An OLS test as a geographically weighted regression (GET /api/analyses/{id}/gwr; PySAL's mgwr), on request. */
export function GwrPart(props: { e: Entry; label: (key: string) => string; unitPlural: string; unit?: CjUnit;
  onKinds?: (k: KindsMap) => void; announce: (t: string) => void }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<Gwr | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.gwr(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting… (up to 10 seconds)" : "Geographically weighted regression"}</button></div>;
  const name = (t: Gwr["terms"][number]) => (t.role === "const" ? "Intercept" : termName(props.label(t.key), t.tf));
  const save = () => {
    const head = ["id", "name", ...d.terms.flatMap((t) => [`b ${name(t)}`, `se ${name(t)}`])].map(csvCell).join(",");
    const lines = d.rows.map((r) => [r.id, r.name, ...r.b.flatMap((b, j) => [b, r.se[j]])].map((v) => csvCell(String(v))).join(","));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([[head, ...lines].join("\n") + "\n"], { type: "text/csv" }));
    a.download = `gwr-${d.id}-${d.unit}.csv`;
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(a.href), 0);
  };
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Local coefficient</th><th scope="col">Min</th><th scope="col">25%</th><th scope="col">Median</th><th scope="col">75%</th><th scope="col">Max</th></tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{name(t)}</th>{t.q.map((v, j) => <td className="num" key={j}>{fn(v, 3)}</td>)}</tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">Each of the {count(d.n)} {props.unitPlural} gets its own fit, weighting its {count(d.bw)} nearest by distance (adaptive
        bisquare kernel, bandwidth chosen by AICc; PySAL’s mgwr). AICc {fn(d.aicc, 1)} against {fn(d.aicc_ols, 1)} for one global fit (lower is
        better); R² {fn(d.r2, 3)}{d.fe ? "; the test’s fixed effects are left out" : ""}. A wide spread says the association differs over the map in
        this sample; the local fits overlap, so their many t-values are not tests.</p>
      <div className="cj-actions">
        {props.onKinds && props.unit?.level != null && d.terms.map((t, j) => t.role === "const" ? null : (
          <button key={`${t.role}-${t.key}-${t.tf}`} type="button" className="btn btn-small" onClick={() => {
            props.onKinds!(gwrKinds(d, j, name(t), props.unit!));
            props.announce(`The local coefficient of ${name(t)} is drawn on the map.`);
          }}><MapIcon size={14} aria-hidden="true" /> Map {name(t)}</button>))}
        <button type="button" className="btn btn-small" onClick={save}>
          <Download size={14} aria-hidden="true" /> Each unit’s local coefficients (CSV)</button>
      </div>
    </>
  );
}

/** DFBETAS on the map's diverging palette: past ±2/√n, between 1/√n and 2/√n, and within ±1/√n. */
function dfbetaKinds(d: Dfbeta, label: string, u: CjUnit): KindsMap {
  const T = d.cut, z = d.cut / 2;
  const step = (v: number) => (v <= -T ? 1 : v < -z ? 2 : v <= z ? 3 : v < T ? 4 : 5);
  const rows = [
    { step: 5, text: `${fn(T, 3)} or more (raises it)` }, { step: 4, text: `${fn(z, 3)} to ${fn(T, 3)}` },
    { step: 3, text: `Within ±${fn(z, 3)}` }, { step: 2, text: `−${fn(T, 3)} to −${fn(z, 3)}` },
    { step: 1, text: `−${fn(T, 3)} or less (lowers it)` },
  ];
  const level = u.level!;
  return {
    key: `dfbeta:${d.id}:${d.key}:${d.tf}`, level, levelName: u.name, rest: true,
    choropleth: { level, steps: rows.map((r) => r.step), palette: "div",
      units: rows.map((r) => d.all.filter((x) => step(x.dfbeta) === r.step).map((x) => x.id)), noData: [] },
    legend: { title: `DFBETAS: ${label}`, rows, noData: "Not in the test, or leverage 1", kind: `How far leaving each unit out moves the coefficient in test ${d.id}, in standard errors`,
      source: "Where single units carry the coefficient; 2/√n is the usual mark." },
  };
}

/** A local coefficient on the map's diverging palette: about 0 neutral (within a tenth of the largest), then small and
 * large (beyond the median size) on each side. */
function gwrKinds(d: Gwr, j: number, label: string, u: CjUnit): KindsMap {
  const b = d.rows.map((r) => r.b[j] ?? 0);
  const a = b.map(Math.abs).sort((x, y) => x - y);
  const M = a[a.length - 1] || 1;
  const T = a[Math.floor(a.length / 2)] || M;
  const z = Math.min(0.1 * M, T / 2);
  const step = (v: number) => (v <= -T ? 1 : v < -z ? 2 : v <= z ? 3 : v < T ? 4 : 5);
  const rows = [
    { step: 5, text: `${fn(T, 3)} or more` }, { step: 4, text: `${fn(z, 3)} to ${fn(T, 3)}` },
    { step: 3, text: `About 0 (within ${fn(z, 3)})` }, { step: 2, text: `−${fn(T, 3)} to −${fn(z, 3)}` },
    { step: 1, text: `−${fn(T, 3)} or less` },
  ];
  const level = u.level!;
  return {
    key: `gwr:${d.id}:${j}`, level, levelName: u.name, rest: true,
    choropleth: { level, steps: rows.map((r) => r.step), palette: "div",
      units: rows.map((r) => d.rows.filter((x) => step(x.b[j] ?? 0) === r.step).map((x) => x.id)), noData: [] },
    legend: { title: `Local coefficient: ${label}`, rows, noData: "Not in the test", kind: `Geographically weighted regression of test ${d.id}, ${d.bw} nearest (mgwr)`,
      source: "Where the fit differs over the map, not why." },
  };
}

/** Local Moran's I of the test's residuals under its own neighbours (GET /api/analyses/{id}/residual-lisa), on request. */
export function ResidualLisaPart(props: { e: Entry; unitPlural: string; unit?: CjUnit; onKinds?: (k: KindsMap) => void;
  announce: (t: string) => void }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<(Lisa & { id: TestId; model: string }) | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.residualLisa(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "Where the residuals cluster (local Moran’s I)"}</button></div>;
  const sig = d.rows.filter((r) => r.cluster !== "ns" && r.cluster !== "isolate");
  return (
    <>
      <PRuleNote d={d} />
      <ul className="ex-lisa-counts">
        {LISA_ROWS.map((r) => (
          <li key={r.c}><span className="swatch" style={{ background: `var(--div-${r.step})` }} aria-hidden="true" />
            {r.text}: <span className="num">{count(d.counts[r.c] ?? 0)}</span></li>
        ))}
      </ul>
      <MoranPlot d={d} />
      {props.onKinds && props.unit?.level != null && <div className="cj-actions"><button type="button" className="btn btn-small" onClick={() => {
        props.onKinds!({ ...lisaKinds(d, props.unit!), key: `residual-lisa:${d.id}` });
        props.announce("The residual clusters are drawn on the map.");
      }}><MapIcon size={14} aria-hidden="true" /> Show them on the map</button></div>}
      {sig.length > 0 && <p className="note">In a cluster: {sig.slice(0, 20).map((r) => `${r.name} (${r.cluster})`).join(", ")}{sig.length > 20 ? `, and ${count(sig.length - 20)} more` : ""}.</p>}
      <p className="note">Each unit’s {d.model === "poisson" ? "Pearson " : ""}residual against its neighbours’ ({d.w}; {count(d.perms ?? 0)} permutations,
        Benjamini–Hochberg adjusted pseudo p ≤ 0.05): HH marks {props.unitPlural} the fit underpredicts beside others it underpredicts, LL the
        reverse. Clusters suggest something spatial the variables leave out. The permutations treat the residuals as data, ignoring that they
        come from a fit, so read the p-values as rough.</p>
    </>
  );
}

/** Moran's I of the test's residuals by distance band up to its Conley cutoffs (GET /api/analyses/{id}/correlogram). */
export function ResidualCorrelogramPart(props: { e: Entry }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<ResidualCorrelogram | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.residualCorrelogram(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "Residuals’ Moran’s I up to each Conley cutoff"}</button></div>;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Distance (km)</th><th scope="col">Pairs</th><th scope="col">Moran’s I of the residuals</th><th scope="col">Pseudo p</th></tr></thead>
          <tbody>{d.rows.map((b) => (
            <tr key={b.hi}><th scope="row">{b.lo.toLocaleString()}–{b.hi.toLocaleString()}</th><td className="num">{count(b.pairs)}</td>
              <td className="num">{fn(b.I, 3)}</td><td className="num">{fp(b.p)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">{d.model === "poisson" ? "Pearson residuals" : "Residuals"} of the test's {count(d.n)} units, pairs in each band
        weighted alike, {count(d.perms)} permutations (seed {d.seed}). Where Moran's I falls to about −1/(n − 1), the
        residuals' dependence has run out: Conley cutoffs beyond that add little, ones short of it allow for too little.
        Permuting residuals ignores that they are fitted, so read the p loosely.</p>
    </>
  );
}

/** Overdispersion checks of a Poisson test (GET /api/analyses/{id}/dispersion), on request. */
export function DispersionPart(props: { e: Entry }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<Dispersion | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.dispersion(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "Overdispersion: is the variance the mean?"}</button></div>;
  const rows: [string, string, string, string, Num][] = [
    ["Pearson χ², goodness of fit", fn(d.pearson.stat, 3), fn(d.pearson.ratio, 2), `χ²(${d.df})`, d.pearson.p],
    ["Deviance, goodness of fit", fn(d.deviance.stat, 3), fn(d.deviance.ratio, 2), `χ²(${d.df})`, d.deviance.p],
    ["Cameron–Trivedi, Var = (1 + a) μ", fn(d.nb1.z, 3), `dispersion ${fn(d.nb1.dispersion, 3)}`, "N(0, 1), one-sided", d.nb1.p],
    ["Cameron–Trivedi, Var = μ + α μ²", fn(d.nb2.z, 3), `α ${fn(d.nb2.alpha, 3)}`, "N(0, 1), one-sided", d.nb2.p],
  ];
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Check (null: variance equals the mean)</th><th scope="col">Statistic</th><th scope="col">Per df or estimate</th><th scope="col">Distribution</th><th scope="col">p</th></tr></thead>
          <tbody>{rows.map(([t, s, r, df, p]) => (
            <tr key={t}><th scope="row">{t}</th><td className="num">{s}</td><td className="num">{r}</td><td className="num">{df}</td><td className="num">{fp(p)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">As Stata's estat gof and R's AER::dispersiontest report them, on the test's {count(d.n)} units
        {d.fe ? " (the fixed effects in the fit)" : ""}. A ratio well above 1 or a small p says the counts vary more than
        Poisson allows: the coefficients stay consistent, but classical standard errors are too small.
        {d.se === "classical" ? " This test uses classical ones; robust or clustered standard errors allow for it." : " This test's own standard errors already allow for it."}</p>
      <p className="note">Zeros: {d.zeros.observed === 1 ? "1 unit has" : `${count(d.zeros.observed)} units have`} a count
        of 0; the fit predicts {fn(d.zeros.predicted, 1)} (the sum of each unit's Poisson chance of 0, as R's performance::check_zeroinflation). Many more observed than
        predicted may point to zero inflation: more zeros than one Poisson process gives.</p>
      <IcNote ic={d.ic} />
    </>
  );
}

/** A Poisson test refitted as a hurdle model (GET /api/analyses/{id}/hurdle; pscl's hurdle). */
export function HurdlePart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<Hurdle | null>(null);
  const [dist, setDist] = useState<"poisson" | "negbin">("poisson");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.hurdle(id, dist).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions">
    <select className="cj-tf" value={dist} aria-label="How many" disabled={busy} onChange={(ev) => setDist(ev.target.value as "poisson" | "negbin")}>
      <option value="poisson">How many: truncated Poisson</option><option value="negbin">How many: truncated negative binomial (tnbreg)</option>
    </select>
    <button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting…" : "Refit as a hurdle model (any count, then how many)"}</button></div>;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">Poisson</th><th scope="col">Any count (logit)</th><th scope="col">p</th>
            <th scope="col">How many, if any</th><th scope="col">p</th></tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              <td className="num">{fn(t.b_poisson, 3)} ({fn(t.se_poisson, 3)})</td>
              <td className="num">{fn(t.g, 3)} ({fn(t.se_g, 3)})</td><td className="num">{fp(t.p_g)}</td>
              <td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td><td className="num">{fp(t.p)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">The test refitted as a hurdle model (as R’s pscl::hurdle): a logit of whether a unit has any count
        ({count(d.zeros)} of {count(d.n)} have none), and a zero-truncated {d.dist === "negbin" ? "negative binomial (as Stata’s tnbreg)" : "Poisson"} of how many among the {count(d.positive)} that
        have some{d.fe ? ", both with the fixed effects" : ""}{d.dist === "negbin" && d.alpha !== null ? ` (their variance μ + αμ², α = ${fn(d.alpha, 3)} (${fn(d.se_alpha, 3)}))` : ""}{d.dropped > 0 ? `; the logit leaves out ${count(d.dropped)} units in groups with no zero or no positive count` : ""}{d.dropped_count > 0 ? `; the count part leaves out ${count(d.dropped_count)} units in groups whose counts are all 1` : ""}.
        Standard errors in parentheses {d.clustered ? "clustered" : "robust"} as the test’s are. A variable can go with whether there is
        any count and not with how many, or the reverse. {d.aic !== null ? `AIC ${fn(d.aic_poisson, 1)} for Poisson, ${fn(d.aic, 1)} for the hurdle (lower is better).` : ""} Not logged.</p>
    </>
  );
}

/** A Poisson test refitted as zero-inflated Poisson (GET /api/analyses/{id}/zip; Stata's zip). */
export function ZeroInflatedPart(props: { e: Entry; label: (key: string) => string }) {
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  const [inflate, setInflate] = useState<"cons" | "vars">("cons");
  const [dist, setDist] = useState<"poisson" | "negbin">("poisson");
  const [d, setD] = useState<ZeroInflated | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { asked.current++; setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const ask = ++asked.current;
    api.zip(props.e.id, inflate, dist).then((r) => { if (ask === asked.current) setD(r); })
      .catch((err) => { if (ask === asked.current) setError((err as Error).message); }).finally(() => { if (ask === asked.current) setBusy(false); });
  };
  const pick = (
    <div className="cj-actions">
      <select className="cj-tf" value={inflate} aria-label="Excess zeros" disabled={busy}
        onChange={(ev) => { asked.current++; setInflate(ev.target.value as "cons" | "vars"); setD(null); setError(null); setBusy(false); }}>
        <option value="cons">Excess zeros a constant share (inflate(_cons))</option>
        <option value="vars">Excess zeros on the test’s variables (inflate(varlist))</option>
      </select>
      <select className="cj-tf" value={dist} aria-label="Counts" disabled={busy}
        onChange={(ev) => { asked.current++; setDist(ev.target.value as "poisson" | "negbin"); setD(null); setError(null); setBusy(false); }}>
        <option value="poisson">Poisson counts (zip)</option>
        <option value="negbin">Negative binomial counts (zinb)</option>
      </select>
      <button type="button" className="btn btn-small" disabled={busy} onClick={load}>
        {busy ? "Fitting…" : `Refit as zero-inflated ${dist === "negbin" ? "negative binomial" : "Poisson"}`}</button>
    </div>);
  if (error) return <>{pick}<Failure text={capitalise(error)} onRetry={load} /></>;
  if (!d) return pick;
  const vars = d.inflate === "vars";
  const nb = d.dist === "negbin";
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      {pick}
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">Poisson</th><th scope="col">Zero-inflated</th><th scope="col">p</th>
            {vars && <><th scope="col">Excess zeros (log odds)</th><th scope="col">p</th></>}</tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              <td className="num">{fn(t.b_poisson, 3)} ({fn(t.se_poisson, 3)})</td><td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td>
              <td className="num">{fp(t.p)}</td>
              {vars && <><td className="num">{fn(t.g ?? null, 3)} ({fn(t.se_g ?? null, 3)})</td><td className="num">{fp(t.p_g ?? null)}</td></>}</tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">The test refitted as zero-inflated {nb ? "negative binomial" : "Poisson"} (as Stata’s {nb ? "zinb" : "zip"} with {vars ? "inflate(varlist)" : "inflate(_cons)"}): a unit is 0
        whatever else with probability π{vars ? ", its log odds linear in the test’s variables (not the fixed effects)" : ", the same for every unit"};
        the rest {nb ? "negative binomial" : "Poisson"} with the test’s variables{d.fe ? ", fixed effects" : ""} and exposure{nb && d.alpha !== null
          ? `, its variance μ + αμ² with α = ${fn(d.alpha, 3)} (${fn(d.se_alpha, 3)})` : ""};
        standard errors in parentheses {d.clustered ? "clustered" : "robust"} as the test’s are. π = {fn(d.pi, 3)}{vars ? " on average"
          : <> (95% interval {fn(d.pi_lo, 3)} to {fn(d.pi_hi, 3)})</>}. Zeros: {count(d.zeros.observed)} observed,
        {" "}{fn(d.zeros.predicted_poisson, 1)} predicted by Poisson{nb && d.zeros.predicted_nb !== undefined ? `, ${fn(d.zeros.predicted_nb, 1)} by negative binomial` : ""} and {fn(d.zeros.predicted, 1)} by the zero-inflated model.
        AIC {fn(d.aic_poisson, 1)} for Poisson{nb && d.aic_nb !== null ? `, ${fn(d.aic_nb, 1)} for negative binomial` : ""}, {fn(d.aic, 1)} zero-inflated (lower is better). The zero-inflated model is another
        account of the same counts; Poisson’s coefficients stay consistent when its mean is right. Not logged.</p>
    </>
  );
}

/** A Poisson test refitted as negative binomial (GET /api/analyses/{id}/negbin; Stata's nbreg). */
export function NegBinPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<NegBin | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.negbin(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting…" : "Refit as negative binomial"}</button></div>;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">Poisson</th><th scope="col">Negative binomial</th><th scope="col">p</th></tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              <td className="num">{fn(t.b_poisson, 3)} ({fn(t.se_poisson, 3)})</td><td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td>
              <td className="num">{fp(t.p)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">The test refitted as negative binomial (NB2: variance μ + α μ², as Stata’s nbreg and R’s MASS::glm.nb),
        with its variables{d.fe ? ", fixed effects" : ""} and exposure, standard errors in parentheses {d.clustered ? "clustered" : "robust"} as the test’s are.
        α = {fn(d.alpha, 3)} (SE {fn(d.se_alpha, 3)}); the likelihood-ratio test of α = 0 gives χ̄²(01) = {fn(d.lr.stat, 2)}, p {fp(d.lr.p)}.
        AIC {fn(d.aic_poisson, 1)} for Poisson, {fn(d.aic, 1)} for the negative binomial (lower is better, after a penalty for its extra parameter).
        Poisson’s coefficients stay consistent under overdispersion; the negative binomial is another model of the
        same counts, not a correction. Not logged.</p>
    </>
  );
}

/** A total or its part with its delta-method standard error, or — when there is none (over 3,000 units). */
const withSe = (v: number | null, se: number | null) => v === null ? "—" : `${fn(v, 3)} (${fn(se, 3)})`;

/** An OLS test refitted as a spatial lag model (GET /api/analyses/{id}/lag; spreg's GM_Lag). */

export function SpatialLagPart(props: { e: Entry; label: (key: string) => string }) {
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  const [method, setMethod] = useState<"gm" | "ml">("gm");
  const [d, setD] = useState<SpatialLag | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { asked.current++; setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const ask = ++asked.current;
    api.lag(props.e.id, method).then((r) => { if (ask === asked.current) setD(r); })
      .catch((err) => { if (ask === asked.current) setError((err as Error).message); }).finally(() => { if (ask === asked.current) setBusy(false); });
  };
  const pick = (
    <div className="cj-actions">
      <select className="cj-tf" value={method} aria-label="Estimated by" disabled={busy}
        onChange={(ev) => { asked.current++; setMethod(ev.target.value as "gm" | "ml"); setD(null); setError(null); setBusy(false); }}>
        <option value="gm">By GMM (spreg’s GM_Lag and GM_Error)</option>
        <option value="ml">By maximum likelihood (GeoDa’s, spreg’s ML_Lag and ML_Error)</option>
      </select>
      <button type="button" className="btn btn-small" disabled={busy} onClick={load}>
        {busy ? "Fitting…" : "Refit as spatial lag and error models"}</button>
      {d && <a className="btn btn-small" href={apiUrl(`/api/analyses/${props.e.id}/lag-code?method=${method}&download=1`)} download>
        Download as a PySAL spreg script</a>}
    </div>);
  if (error) return <>{pick}<Failure text={capitalise(error)} onRetry={load} /></>;
  if (!d) return pick;
  const err = "lam" in d.spatial_error ? d.spatial_error : null;
  const ml = d.method === "ml";
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      {pick}
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">OLS</th><th scope="col">Spatial lag</th><th scope="col">p</th>
            <th scope="col">With feedback, b / (1 − ρ)</th><th scope="col">Own unit</th><th scope="col">Through neighbours</th>{err && <><th scope="col">Spatial error</th><th scope="col">p</th></>}</tr></thead>
          <tbody>
            {d.terms.map((t) => (
              <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
                <td className="num">{fn(t.b_ols, 3)} ({fn(t.se_ols, 3)})</td><td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td>
                <td className="num">{fp(t.p)}</td><td className="num">{withSe(t.total, t.se_total)}</td>
                <td className="num">{withSe(t.direct, t.se_direct)}</td><td className="num">{withSe(t.indirect, t.se_indirect)}</td>
                {err && <><td className="num">{fn(t.b_err, 3)} ({fn(t.se_err, 3)})</td><td className="num">{fp(t.p_err)}</td></>}</tr>
            ))}
            <tr><th scope="row">ρ, the neighbours’ average outcome</th><td className="num">—</td>
              <td className="num">{fn(d.rho, 3)} ({fn(d.se_rho, 3)})</td><td className="num">{fp(d.p_rho)}</td><td className="num">—</td>
              <td className="num">—</td><td className="num">—</td>
              {err && <><td className="num">—</td><td className="num">—</td></>}</tr>
            {err && <tr><th scope="row">λ, the neighbours’ average residual</th><td className="num">—</td><td className="num">—</td>
              <td className="num">—</td><td className="num">—</td><td className="num">—</td><td className="num">—</td>
              <td className="num">{fn(err.lam, 3)}{err.se_lam !== undefined ? ` (${fn(err.se_lam, 3)})` : ""}</td>
              <td className="num">{err.p_lam !== undefined ? fp(err.p_lam) : "—"}</td></tr>}
            {ml && <tr><th scope="row">Log likelihood (AIC)</th>
              <td className="num">{fn(d.ll_ols, 1)} ({fn(d.aic_ols, 1)})</td><td className="num">{fn(d.ll, 1)} ({fn(d.aic, 1)})</td>
              <td className="num">—</td><td className="num">—</td><td className="num">—</td><td className="num">—</td>
              {err && <><td className="num">{fn(err.ll, 1)} ({fn(err.aic, 1)})</td><td className="num">—</td></>}</tr>}
          </tbody>
        </table>
      </div>
      <p className="note">The test refitted as y = ρ Wy + Xb + e {ml
        ? "by maximum likelihood (as PySAL spreg’s ML_Lag and GeoDa)"
        : "by spatial two-stage least squares (as PySAL spreg’s GM_Lag: Wy instrumented by the neighbours’ averages of the regressors)"}{d.fe ? ", with its fixed effects" : ""}, W the test’s own
        neighbours, row-standardised: {d.w}{d.isolates > 0 ? `; ${count(d.isolates)} unit${d.isolates === 1 ? " has" : "s have"} none` : ""}.
        Lag-model standard errors in parentheses are {d.robust ? "White’s (heteroskedasticity-robust)" : "homoskedastic"}
        {d.clustered ? ", not clustered as the test’s are" : ""}. In a lag model b is the association with the neighbours’
        outcomes held fixed; b / (1 − ρ) averages it with the feedback through them counted (LeSage and Pace’s total), split
        into the part at the unit’s own outcome and the part through its neighbours’ (their direct and indirect, from the trace of
        (I − ρW)⁻¹ as spreg’s “full”; — over 3,000 units), each with its delta-method standard error (Stata’s formula after spregress, on this fit’s estimates){d.isolates > 0 ? "; the total averages (I − ρW)⁻¹ b over the units, which the units without neighbours bring below b / (1 − ρ), where spreg keeps b / (1 − ρ)" : ""}.
        {err ? <> The spatial error model ({ml ? "by maximum likelihood, as spreg’s ML_Error" : d.robust ? "as spreg’s GM_Error_Het" : "as spreg’s GM_Error"}) keeps y = Xb but lets the residuals follow their neighbours’,
          {ml ? " with homoskedastic standard errors throughout."
            : d.robust ? " its standard errors robust to heteroskedasticity (Arraiz, Drukker, Kelejian and Prucha 2010), λ’s from its moments."
            : " λ from Kelejian and Prucha’s moments (no standard error), b with homoskedastic standard errors."}
          {ml ? " Lower AIC is the better fit after a penalty for each parameter." : ""}
          {err.at_bound ? " λ sits at its bound of ±0.99, so the error model does not fit these data well." : ""}
          {err.hausman && ("stat" in err.hausman
            ? ` Spatial Hausman test (Pace and LeSage 2008, as spatialreg’s Hausman.test) that OLS and the error model estimate the same coefficients, as they should if the error model is right: ${fn(err.hausman.stat, 2)}, χ²(${err.hausman.df}), p ${fp(err.hausman.p)}${err.hausman.stat < 0
              ? " (negative: the difference of the two variances is not positive definite here, so the p, from its absolute value as spatialreg’s, is unreliable)"
              : "; a small p says the two differ, so something beyond correlated residuals is missing"}.`
            : ` The spatial Hausman test could not be computed: ${err.hausman.error}.`)}</>
          : ` The spatial error model could not be fitted: ${"error" in d.spatial_error ? d.spatial_error.error : ""}.`}
        {" "}The LM tests above say which of the two the residuals point to.
        {d.lag_error ? ` The spatial lag model could not be fitted: ${d.lag_error}.` : ""}
        {d.rho !== null && Math.abs(d.rho) >= 1 ? " ρ lies outside (−1, 1), where the lag model has no stable solution: the neighbours’ averages are weak instruments for these data, so read it as not fitted." : ""}
        {" "}Not logged.</p>
      {d.hac && d.hac.length > 0 && (
        <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">The spatial lag model’s standard errors robust to spatial correlation as well (Kelejian and Prucha’s
              HAC, as spreg’s robust=“hac”: a Bartlett kernel on the distance between centroids, the test’s Conley cutoffs)</caption>
            <thead><tr><th scope="col">Variable</th>{d.hac.map((h) => <th scope="col" key={h.cut}>{fn(h.cut, 0)} km</th>)}</tr></thead>
            <tbody>
              {d.terms.map((t, i) => (
                <tr key={`hac-${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
                  {d.hac!.map((h) => <td className="num" key={h.cut}>{h.se ? `${fn(t.b, 3)} (${fn(h.se[i]!, 3)})` : "—"}</td>)}</tr>
              ))}
              <tr><th scope="row">ρ</th>{d.hac.map((h) => <td className="num" key={h.cut}>{h.se_rho !== null ? `${fn(d.rho, 3)} (${fn(h.se_rho, 3)})` : "—"}</td>)}</tr>
            </tbody>
          </table>
        </div>
      )}
      {"df" in d.slx ? (
        <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">SLX: the test with each variable’s neighbour average (W x) added, by OLS with the test’s own standard errors</caption>
            <thead><tr><th scope="col">Variable</th><th scope="col">Own value</th><th scope="col">Neighbours’ average</th><th scope="col">p</th></tr></thead>
            <tbody>{d.terms.map((t) => (
              <tr key={`slx-${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
                <td className="num">{fn(t.b_slx, 3)} ({fn(t.se_slx, 3)})</td><td className="num">{fn(t.theta, 3)} ({fn(t.se_theta, 3)})</td>
                <td className="num">{fp(t.p_theta)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      ) : <p className="note">SLX could not be fitted: {d.slx.error}.</p>}
      {"rho" in d.sdm ? (
        <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">Spatial Durbin: the spatial lag model with each variable’s neighbour average added (as spreg’s
              {ml ? " ML_Lag" : " GM_Lag"} with slx_lags=1), ρ = {fn(d.sdm.rho, 3)} ({fn(d.sdm.se_rho, 3)}), p {fp(d.sdm.p_rho)}
              {d.sdm.ll !== undefined ? `; log likelihood ${fn(d.sdm.ll, 1)}, AIC ${fn(d.sdm.aic, 1)}` : ""}</caption>
            <thead><tr><th scope="col">Variable</th><th scope="col">Own value</th><th scope="col">p</th><th scope="col">Neighbours’ average</th>
              <th scope="col">p</th><th scope="col">Both with feedback, (b + θ) / (1 − ρ)</th><th scope="col">Own unit</th><th scope="col">Through neighbours</th></tr></thead>
            <tbody>{d.sdm.terms.map((t, i) => {
              const v = d.terms[i]!;
              return (
                <tr key={`sdm-${v.role}-${v.key}-${v.tf}`}><th scope="row">{termName(props.label(v.key), v.tf)}</th>
                  <td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td><td className="num">{fp(t.p)}</td>
                  <td className="num">{fn(t.theta, 3)} ({fn(t.se_theta, 3)})</td><td className="num">{fp(t.p_theta)}</td>
                  <td className="num">{withSe(t.total, t.se_total)}</td>
                  <td className="num">{withSe(t.direct, t.se_direct)}</td><td className="num">{withSe(t.indirect, t.se_indirect)}</td></tr>);
            })}</tbody>
          </table>
          {d.sdm.comfac !== null ? <p className="note">Common factor test that each θ = −ρ b, when the Spatial Durbin model is the spatial error model
            in another form (Burridge 1981, as spreg’s): χ² = {fn(d.sdm.comfac, 3)} on {d.sdm.terms.length} df, p {fp(d.sdm.p_comfac)}.
            A small p says the neighbours’ averages carry more than the error model allows.</p>
            : <p className="note">No common factor test: with fixed effects the error model would also need the dummies’ neighbour
            averages, which this Durbin model leaves out (spreg declines it too).</p>}
          {Math.abs(d.sdm.rho) >= 1 && <p className="note">ρ lies outside (−1, 1): the Spatial Durbin model is not identified well by these data.</p>}
        </div>
      ) : <p className="note">The Spatial Durbin model could not be fitted: {d.sdm.error}.</p>}
      {d.sdem && ("lam" in d.sdem ? (
        <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">Spatial Durbin error: the spatial error model with each variable’s neighbour average added (as
              {ml ? " R’s errorsarlm with Durbin = TRUE and spreg’s ML_Error" : d.robust ? " spreg’s GM_Error_Het" : " spreg’s GM_Error"} with slx_lags=1), λ = {fn(d.sdem.lam, 3)}{d.sdem.se_lam != null ? ` (${fn(d.sdem.se_lam, 3)}), p ${fp(d.sdem.p_lam)}` : ""}
              {d.sdem.ll !== undefined ? `; log likelihood ${fn(d.sdem.ll, 1)}, AIC ${fn(d.sdem.aic, 1)}` : ""}. No feedback through the outcome, so the own value
              and the neighbours’ average are read as they are.</caption>
            <thead><tr><th scope="col">Variable</th><th scope="col">Own value</th><th scope="col">p</th><th scope="col">Neighbours’ average</th><th scope="col">p</th></tr></thead>
            <tbody>{d.sdem.terms.map((t, i) => {
              const v = d.terms[i]!;
              return (
                <tr key={`sdem-${v.role}-${v.key}-${v.tf}`}><th scope="row">{termName(props.label(v.key), v.tf)}</th>
                  <td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td><td className="num">{fp(t.p)}</td>
                  <td className="num">{fn(t.theta, 3)} ({fn(t.se_theta, 3)})</td><td className="num">{fp(t.p_theta)}</td></tr>);
            })}</tbody>
          </table>
          {d.sdem.at_bound && <p className="note">λ is at the edge of its range: the error process is not identified well by these data.</p>}
        </div>
      ) : <p className="note">The Spatial Durbin error model could not be fitted: {d.sdem.error}.</p>)}
      {d.sac && ("rho" in d.sac ? (
        <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">{d.sac.method === "ml"
              ? <>SAC: the lag and error models together, y = ρWy + Xb + u with u = λWu + e (as R’s sacsarlm), by maximum
                likelihood: ρ = {fn(d.sac.rho, 3)} ({fn(d.sac.se_rho, 3)}), p {fp(d.sac.p_rho)}; λ = {fn(d.sac.lam, 3)} ({fn(d.sac.se_lam, 3)}), p {fp(d.sac.p_lam)};
                log likelihood {fn(d.sac.ll, 1)}, AIC {fn(d.sac.aic, 1)}.</>
              : d.sac.se_lam != null
              ? <>SAC: the lag and error models together, y = ρWy + Xb + u with u = λWu + e, by GMM robust to unequal error
                variances (as spreg’s GM_Combo_Het, which caps ρ at ±0.9): ρ = {fn(d.sac.rho, 3)} ({fn(d.sac.se_rho, 3)}), p {fp(d.sac.p_rho)};
                λ = {fn(d.sac.lam, 3)} ({fn(d.sac.se_lam, 3)}), p {fp(d.sac.p_lam)}.</>
              : <>SAC: the lag and error models together, y = ρWy + Xb + u with u = λWu + e, by GMM (as spreg’s GM_Combo): ρ =
                {" "}{fn(d.sac.rho, 3)} ({fn(d.sac.se_rho, 3)}), p {fp(d.sac.p_rho)}; λ = {fn(d.sac.lam, 3)}, which this estimator gives no
                standard error; its standard errors assume one error variance (with robust standard errors, GM_Combo_Het is fitted).</>} The total is split as in the lag model.</caption>
            <thead><tr><th scope="col">Variable</th><th scope="col">Coefficient</th><th scope="col">p</th><th scope="col">Total</th><th scope="col">Own unit</th><th scope="col">Through neighbours</th></tr></thead>
            <tbody>{d.sac.terms.map((t, i) => {
              const v = d.terms[i]!;
              return (
                <tr key={`sac-${v.role}-${v.key}-${v.tf}`}><th scope="row">{termName(props.label(v.key), v.tf)}</th>
                  <td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td><td className="num">{fp(t.p)}</td>
                  <td className="num">{withSe(t.total, t.se_total)}</td><td className="num">{withSe(t.direct, t.se_direct)}</td>
                  <td className="num">{withSe(t.indirect, t.se_indirect)}</td></tr>);
            })}</tbody>
          </table>
        </div>
      ) : <p className="note">The SAC model could not be fitted: {d.sac.error}.</p>)}
      {d.sac && "rho" in d.sac && d.sac.at_bound && <p className="note">ρ or λ in the SAC model is at the edge of its range: these data do not separate the two processes well.</p>}
      <p className="note">Moran’s I of the residuals, under the same W{d.moran.ols?.perms
        ? ` (p from ${count(d.moran.ols.perms)} permutations, on the side I lies, as esda and GeoDa)` : " (too many units for permutation p values)"}: {([["ols", "OLS"], ["lag", "spatial lag"], ["error", "spatial error, after filtering by λ"], ["slx", "SLX"], ["sdm", "Spatial Durbin"], ["sdem", "Spatial Durbin error, after filtering by λ"], ["sac", "SAC, after filtering by λ"]] as const)
          .filter(([k]) => d.moran[k]?.I != null)
          .map(([k, name]) => `${name} ${fn(d.moran[k]!.I, 3)}${d.moran[k]!.p != null ? ` (p ${fp(d.moran[k]!.p)})` : ""}`).join("; ")}.
        A model that took up the spatial dependence leaves an I near 0.{d.ak !== undefined
          ? ` For the lag model, Anselin and Kelejian’s test, which allows for Wy being instrumented (as spreg’s): ${fn(d.ak, 3)}, p ${fp(d.p_ak ?? null)}.` : ""}</p>
    </>
  );
}

/** An OLS test's jackknife standard errors (GET /api/analyses/{id}/jackknife; summclust's CV3, or HC3). */
export function JackknifePart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<Jackknife | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.jackknife(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Refitting…" : "Jackknife standard errors (leave one out)"}</button></div>;
  const cv3 = d.kind === "CV3";
  const cr2 = d.terms.some((t) => t.se_cr2 !== undefined);
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">Coefficient</th><th scope="col">Test’s SE</th><th scope="col">{d.kind} SE</th><th scope="col">p</th>
            {cv3 && <th scope="col">Range leaving one cluster out</th>}
            {cr2 && <><th scope="col">CR2 SE</th><th scope="col">CR2 df</th><th scope="col">CR2 p</th></>}</tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              <td className="num">{fn(t.b, 3)}</td><td className="num">{fn(t.se_test, 3)}</td><td className="num">{fn(t.se, 3)}</td>
              <td className="num">{fp(t.p)}</td>{cv3 && <td className="num">{fn(t.lo_g ?? null, 3)} to {fn(t.hi_g ?? null, 3)}</td>}
              {cr2 && <><td className="num">{fn(t.se_cr2 ?? null, 3)}</td><td className="num">{fn(t.df_cr2 ?? null, 1)}</td><td className="num">{fp(t.p_cr2 ?? null)}</td></>}</tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">{cv3
        ? `CV3: the ${d.model === "poisson" ? "Poisson " : ""}coefficients refitted ${count(d.G ?? 0)} times, each time without one cluster, and their spread taken as the standard error (as Stata’s summclust and R’s sandwich::vcovJK; MacKinnon, Nielsen and Webb 2023), p from t with ${d.df} degrees of freedom. It is more reliable than the usual clustered standard error when the clusters are few or of unequal size; the last column shows how far one cluster moves each coefficient.`
        : `HC3: each unit’s residual scaled up by its leverage (as Stata’s vce(hc3)), close to leaving each unit out in turn; p from t with ${d.df} degrees of freedom. It is more reliable than the usual robust standard error in small samples.`}
        {cr2 && " CR2: each cluster’s residuals scaled by the inverse square root of one minus its leverage (Bell and McCaffrey 2002; R’s clubSandwich), p from t with each coefficient’s own Satterthwaite degrees of freedom, which fall well below the number of clusters when a few clusters hold most of the information about a coefficient (Imbens and Kolesár 2016)."}
        {" "}Same coefficients as the test. Not logged.</p>
    </>
  );
}

/** An OLS test refitted as Tobit (GET /api/analyses/{id}/tobit; Stata's tobit, R's survreg). */
export function TobitPart(props: { e: Entry; label: (key: string) => string }) {
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  const [limits, setLimits] = useState<"lower" | "upper" | "both">("lower");
  const [d, setD] = useState<Tobit | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { asked.current++; setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const ask = ++asked.current;
    api.tobit(props.e.id, limits).then((r) => { if (ask === asked.current) setD(r); })
      .catch((err) => { if (ask === asked.current) setError((err as Error).message); }).finally(() => { if (ask === asked.current) setBusy(false); });
  };
  const pick = (
    <div className="cj-actions">
      <select className="cj-tf" value={limits} aria-label="Censored at" disabled={busy}
        onChange={(ev) => { asked.current++; setLimits(ev.target.value as "lower" | "upper" | "both"); setD(null); setError(null); setBusy(false); }}>
        <option value="lower">Censored at the lowest value</option>
        <option value="upper">Censored at the highest value</option>
        <option value="both">Censored at both</option>
      </select>
      <button type="button" className="btn btn-small" disabled={busy} onClick={load}>
        {busy ? "Fitting…" : "Refit as Tobit (censored outcome)"}</button>
    </div>);
  if (error) return <>{pick}<Failure text={capitalise(error)} onRetry={load} /></>;
  if (!d) return pick;
  const at = [d.lower !== null ? `${count(d.n_lower)} at the lowest value (${fn(d.lower, 3)})` : null,
    d.upper !== null ? `${count(d.n_upper)} at the highest (${fn(d.upper, 3)})` : null].filter(Boolean).join(" and ");
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      {pick}
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">OLS</th><th scope="col">Tobit (latent)</th><th scope="col">p</th>
            <th scope="col">Average slope of the outcome</th></tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              <td className="num">{fn(t.b_ols, 3)} ({fn(t.se_ols, 3)})</td><td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td>
              <td className="num">{fp(t.p)}</td><td className="num">{fn(t.ame, 3)} ({fn(t.ame_se, 3)})</td></tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">The test refitted as a Tobit model (as Stata’s tobit and R’s survreg){d.fe ? " with its fixed effects as dummies, which can bias a nonlinear model when the groups are small" : ""}:
        the outcome is read as a normal latent value cut off at the limits, {at} of {count(d.n)} units{d.dropped > 0 ? ` (${count(d.dropped)} more left out, in fixed-effect groups lying wholly at a limit, whose dummies would run off)` : ""}. The latent coefficients are
        on that uncut value; the average slope is of the outcome itself (as margins, dydx(*) predict(ystar())), the latent coefficient
        times the average chance, {fn(d.p_between, 3)}, of a unit lying between the limits. σ = {fn(d.sigma, 3)} ({fn(d.se_sigma, 3)}).
        Standard errors in parentheses {d.clustered ? "clustered" : d.se === "classical" ? "classical (the inverse information)" : "robust"} as the
        test’s are, p from t with {d.df} degrees of freedom (as Stata’s tobit). Tobit assumes normal errors with one variance; a pile of units at a value may be a choice rather than a cut. Not logged.</p>
    </>
  );
}

/** An OLS test refitted by Huber's M-estimator (GET /api/analyses/{id}/huber; statsmodels' RLM, MASS::rlm). */
export function HuberPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<Huber | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.huber(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting…" : "Robust (Huber) regression, less moved by unusual units"}</button></div>;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">OLS</th><th scope="col">Huber</th><th scope="col">p</th></tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              <td className="num">{fn(t.b_ols, 3)} ({fn(t.se_ols, 3)})</td><td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td>
              <td className="num">{fp(t.p)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">The test refitted by Huber’s M-estimator (as statsmodels’ RLM and R’s MASS::rlm: tuning 1.345, the
        scale the MAD of the residuals){d.fe ? " with its fixed effects" : ""}{d.singletons > 0
          ? `, leaving out ${count(d.singletons)} unit${d.singletons === 1 ? "" : "s"} alone in ${d.singletons === 1 ? "its" : "their"} group (as reghdfe does)` : ""}. {count(d.down)} of {count(d.n)} units got a weight
        under 1{d.low.length > 0 ? `; the lowest: ${d.low.map((u) => `${u.name} (${fn(u.w, 2)})`).join(", ")}` : ""}.
        OLS standard errors in parentheses are the test’s own ({d.se === "classical" ? "classical" : d.se?.startsWith("cl_") ? "clustered" : "robust"});
        the Huber ones are Huber’s H1, which assume independent errors. A coefficient that moves a lot rests on a few units. Not logged.</p>
    </>
  );
}

/** An OLS test of an outcome above 0 refitted as a gamma GLM with a log link (GET /api/analyses/{id}/gamma; Stata's glm, family(gamma) link(log)). */
export function GammaPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<Gamma | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.gamma(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting…" : "Gamma model (a positive outcome whose spread grows with its mean)"}</button></div>;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">OLS</th><th scope="col">Gamma (log)</th><th scope="col">p</th>
            <th scope="col">Ratio, exp(b)</th><th scope="col">Average slope</th></tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              <td className="num">{fn(t.b_ols, 3)} ({fn(t.se_ols, 3)})</td><td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td>
              <td className="num">{fp(t.p)}</td><td className="num">{fn(t.ratio, 3)}</td><td className="num">{fn(t.ame, 3)} ({fn(t.ame_se, 3)})</td></tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">The test refitted as a gamma model with a log link (as Stata’s glm, family(gamma) link(log)){d.fe ? " with its fixed effects" : ""},
        standard errors in parentheses {d.clustered ? "clustered" : d.se === "classical" ? "classical (scaled by the dispersion)" : "robust"} as the test’s are:
        the log of the expected outcome is linear in the variables, and the spread around it grows in proportion to it (a coefficient of variation of
        {" "}{fn(Math.sqrt(d.phi), 2)}, Pearson’s, the same for every unit). exp(b) is the ratio of the expected outcome per unit of the variable; the
        average slope, the change in the expected outcome per unit averaged over the {count(d.n)} units (margins, dydx), is comparable to the OLS column.
        The mean fitted outcome is {fn(d.mean, 3)}. Not logged.</p>
    </>
  );
}

/** An OLS test refitted by Poisson pseudo-maximum likelihood on its outcome untransformed (GET /api/analyses/{id}/ppml). */
export function PpmlPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<Ppml | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.ppml(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting…" : "Poisson pseudo-likelihood (the outcome untransformed, its 0s kept)"}</button></div>;
  // Only an untransformed outcome puts the OLS column in the outcome's units; log(1 + y) is near log y only well above 1.
  const same = d.y_tf === "none" ? ", and the average slope, in the outcome’s units, is comparable to the OLS column"
    : d.y_tf === "log1p" ? ", and b is near the test’s coefficient on log(1 + the outcome) where the outcome is well above 1"
    : ", and the OLS column is on the test’s transformed outcome, so neither b nor the average slope is in its units";
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">OLS (the test’s)</th><th scope="col">PPML</th><th scope="col">p</th>
            <th scope="col">Ratio, exp(b)</th><th scope="col">Average slope</th></tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              <td className="num">{fn(t.b_ols, 3)} ({fn(t.se_ols, 3)})</td><td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td>
              <td className="num">{fp(t.p)}</td><td className="num">{fn(t.ratio, 3)}</td><td className="num">{fn(t.ame, 3)} ({fn(t.ame_se, 3)})</td></tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">The test refitted by Poisson pseudo-maximum likelihood (Santos Silva and Tenreyro 2006; as Stata’s poisson, vce(robust) and ppmlhdfe)
        {d.fe ? " with its fixed effects" : ""} on the outcome untransformed: the log of the expected outcome is linear in the variables, as in a regression of
        the log, but the {count(d.zeros)} units at 0 enter as they are, with no 1 added before a log, and the fit holds when the spread varies with the variables; the outcome need not be a count.
        Standard errors in parentheses are {d.clustered ? "clustered as the test’s" : "robust"} (always the sandwich here). exp(b) is the ratio of the expected
        outcome per unit of the variable{same}.
        {d.dropped > 0 ? ` ${count(d.dropped)} units whose 0 the variables predict exactly are left out, as ppmlhdfe leaves them out (with them the fit has no finite maximum).` : ""}
        {" "}Over {count(d.n)} units, mean fitted outcome {fn(d.mean, 3)}. Not logged.</p>
    </>
  );
}

/** An OLS test by weighted least squares, each unit weighted by a variable (GET /api/analyses/{id}/weighted). */
export function WeightedPart(props: { e: Entry; vars: Variables; label: (key: string) => string }) {
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  const s = props.e.spec;
  const used = new Set([s.y?.key, ...s.x.map((v) => v.key), ...s.c.map((v) => v.key)]);
  const pool = props.vars.variables.filter((v) => v.units.includes(s.unit) && !used.has(v.key) && v.key !== "composite" && !v.retired);
  const [by, setBy] = useState("");
  const [d, setD] = useState<Weighted | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { asked.current++; setD(null); setError(null); setBusy(false); setBy(""); }, [props.e.id]);
  if (s.model !== "ols" || pool.length === 0) return null;
  const load = () => {
    setBusy(true);
    setError(null);
    const ask = ++asked.current;
    api.weighted(props.e.id, by).then((r) => { if (ask === asked.current) setD(r); })
      .catch((err) => { if (ask === asked.current) setError((err as Error).message); }).finally(() => { if (ask === asked.current) setBusy(false); });
  };
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions">
        <span>Weight each unit by</span>
        <select className="cj-tf" value={by} aria-label="Weight each unit by" disabled={busy}
          onChange={(ev) => { asked.current++; setBy(ev.target.value); setD(null); setError(null); setBusy(false); }}>
          <option value="">choose a variable</option>
          {pool.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
        </select>
        <button type="button" className="btn btn-small" disabled={busy || !by} onClick={load}>{busy ? "Fitting…" : "Weighted least squares"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <>
          <div className="cj-table-wrap">
            <table className="cj-table">
              <thead><tr><th scope="col">Variable</th><th scope="col">Unweighted</th><th scope="col">Weighted</th><th scope="col">p</th></tr></thead>
              <tbody>{d.terms.map((t) => (
                <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
                  <td className="num">{fn(t.b_ols, 3)} ({fn(t.se_ols, 3)})</td><td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td>
                  <td className="num">{fp(t.p)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <p className="note">The test refitted by weighted least squares, each unit counted in proportion to its {props.label(d.by)} (as
            Stata’s regress with [aweight = {d.by}] and R’s lm with weights){d.fe ? " with its fixed effects" : ""}, on {count(d.n)} units{d.n !== d.n_test
              ? ` (the test had ${count(d.n_test)}; units missing the weight are left out, and the unweighted fit is refitted on the same units)` : ""}.
            {" "}Standard errors in parentheses {d.clustered ? "clustered" : d.se === "classical" ? "classical" : "robust"} as the test’s are.
            {" "}The largest weight is {fn(d.w_ratio, 1)} times the smallest, so the {count(d.n)} units count as {fn(d.n_eff, 0)} equally weighted ones (Kish’s effective number).
            {" "}Weighting by population answers a different question (the association across people, say, rather than across places); it is also the usual remedy when residuals are noisier where populations are small.
            {" "}A coefficient that moves by well over its standard error may mean the association differs between heavily and lightly weighted units. Not logged.</p>
        </>
      )}
    </>
  );
}

/** An OLS test of a 0/1 outcome refitted as a logit (GET /api/analyses/{id}/logit; Stata's logit and margins). */
export function LogitPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<Logit | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [link, setLink] = useState<Logit["link"]>("logit");
  useEffect(() => { setD(null); setError(null); setBusy(false); setLink("logit"); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.logit(id, link).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions">
    <select className="cj-tf" value={link} aria-label="Refit as" disabled={busy} onChange={(ev) => setLink(ev.target.value as Logit["link"])}>
      <option value="logit">Logit (a 0/1 outcome or a share)</option><option value="probit">Probit (a 0/1 outcome)</option><option value="cloglog">Complementary log-log (a 0/1 outcome, a rare 1)</option>
      <option value="ologit">Ordered logit (3 to 10 ordered values)</option><option value="oprobit">Ordered probit (3 to 10 ordered values)</option>
      <option value="firth">Firth’s logit (a 0/1 outcome, finite under separation)</option>
      <option value="beta">Beta regression (shares strictly between 0 and 1)</option>
      <option value="mlogit">Multinomial logit (3 to 10 unordered values)</option>
      {props.e.spec.fe && <option value="clogit">Conditional logit (a 0/1 outcome, the groups’ intercepts conditioned out)</option>}
    </select>
    <button type="button" className="btn btn-small" disabled={busy} onClick={load}>{busy ? "Fitting…" : `Refit as ${LINK_NAME[link]}`}</button></div>;
  const probit = d.link === "probit" || d.link === "oprobit" || d.link === "cloglog";
  const ordered = d.cuts !== undefined;
  const firth = d.link === "firth";
  const multi = d.link === "mlogit";
  const cond = d.link === "clogit";
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      {multi ? <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">OLS</th><th scope="col">Value (against {d.base})</th><th scope="col">Multinomial logit</th>
            <th scope="col">p</th><th scope="col">Relative-risk ratio</th><th scope="col">Every value, p</th></tr></thead>
          <tbody>{d.terms.flatMap((t) => (t.by ?? []).map((v, i) => (
            <tr key={`${t.role}-${t.key}-${t.tf}-${v.value}`}>
              {i === 0 && <th scope="rowgroup" rowSpan={t.by!.length}>{termName(props.label(t.key), t.tf)}</th>}
              {i === 0 && <td className="num" rowSpan={t.by!.length}>{fn(t.b_lpm, 3)} ({fn(t.se_lpm, 3)})</td>}
              <td className="num">{v.value}</td><td className="num">{fn(v.b, 3)} ({fn(v.se, 3)})</td><td className="num">{fp(v.p)}</td>
              <td className="num">{fn(v.rrr, 3)}</td>
              {i === 0 && <td className="num" rowSpan={t.by!.length}>{t.joint ? `${fp(t.joint.p)} (χ²(${t.joint.df}) = ${fn(t.joint.stat, 2)})` : "—"}</td>}</tr>
          )))}</tbody>
        </table>
      </div> : <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">{ordered ? "OLS" : "Linear probability"}</th><th scope="col">{capitalise(LINK_NAME[d.link])}</th><th scope="col">p</th>
            {firth && <th scope="col">95% interval (profile)</th>}{!probit && <th scope="col">Odds ratio</th>}{!ordered && !firth && !cond && <th scope="col">Average slope</th>}
            {d.brant && "joint" in d.brant && <th scope="col">Same slope at every cutpoint, p</th>}</tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              <td className="num">{fn(t.b_lpm, 3)} ({fn(t.se_lpm, 3)})</td><td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td>
              <td className="num">{fp(t.p)}</td>{firth && <td className="num">{t.lo == null || t.hi == null ? "—" : `${fn(t.lo, 3)} to ${fn(t.hi, 3)}`}</td>}
              {!probit && <td className="num">{fn(t.odds, 3)}</td>}
              {!ordered && !firth && !cond && <td className="num">{fn(t.ame, 3)} ({fn(t.ame_se, 3)})</td>}
              {d.brant && "joint" in d.brant && <td className="num">{t.brant ? fp(t.brant.p) : "—"}</td>}</tr>
          ))}</tbody>
        </table>
      </div>}
      {(ordered || multi) && d.levels && <div className="cj-table-wrap">
        <table className="cj-table">
          <caption className="note">The average change in the chance of each value per unit of the variable, standard errors in
            parentheses (as Stata’s margins, dydx(*) predict(outcome(#))); each row sums to zero.</caption>
          <thead><tr><th scope="col">Variable</th>{d.levels.map((v) => <th key={v} scope="col" className="num">{v}</th>)}</tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              {(t.ame_by ?? []).map((a, i) => <td key={i} className="num">{fn(a.ame, 3)} ({fn(a.se, 3)})</td>)}</tr>
          ))}</tbody>
        </table>
      </div>}
      <p className="note">{multi
        ? <>The test refitted as a multinomial logit (as Stata’s mlogit, R’s nnet::multinom) with its variables{d.fe ? " and fixed effects" : ""},
          standard errors in parentheses {d.clustered ? "clustered" : d.se === "classical" ? "classical" : "robust"} as the test’s are. The values are
          not taken as ordered: each value but {d.base} (the most frequent, the base) has its own coefficients, the log of the ratio of its chance to {d.base}’s,
          and exp(b) is that ratio’s multiple per unit of the variable (a relative-risk ratio). “Every value, p” tests that the variable’s coefficients are 0
          for every value at once (as Stata’s test after mlogit). The {d.n} units by value: {(d.levels ?? []).map((v, i) => `${v} (${count(d.counts?.[i] ?? 0)})`).join(", ")}.
          McFadden’s pseudo R² {fn(d.pseudo_r2, 3)}. If the values have an order, the ordered logit uses it and needs fewer coefficients.</>
        : d.link === "beta"
        ? <>The outcome is a share, refitted as a beta regression (as Stata’s betareg, R’s betareg) with its variables{d.fe ? " and fixed effects" : ""}:
          each unit’s share is taken to follow a beta distribution whose mean is a logit of the variables and whose spread is set by one precision,
          φ = {fn(d.phi, 2)} (the variance is μ(1 − μ)/(1 + φ)), standard errors in parentheses {d.clustered ? "clustered" : d.se === "classical" ? "classical" : "robust"} as the test’s are.
          The mean share over the {count(d.n)} units is {fn(d.share, 3)}; exp(b) is a ratio of the odds of the mean share, and the average slope is the
          change in the mean share per unit of the variable, averaged over the units (margins, dydx), comparable to the linear column. Unlike the
          fractional logit, it assumes that distribution, and it cannot take a share of exactly 0 or 1.</>
        : cond
        ? <>The test refitted as a conditional logit (Chamberlain 1980, as Stata’s clogit and xtlogit, fe) with its variables: each group’s
          likelihood is taken given how many of its units are 1, so the groups’ intercepts drop out instead of being estimated. A logit with a dummy
          per group estimates them too, which inflates its coefficients when groups are small (with two units per group, exactly twice); this one
          does not. Standard errors in parentheses {d.clustered ? "clustered (the clusters nest the groups)" : d.se === "classical" ? "classical" : "robust, over groups (as clogit’s)"};
          the odds ratio is exp(b). With no intercepts there are no probabilities, so no average slope. {count(d.n)} units in {count(d.groups ?? 0)} groups
          with both a 0 and a 1{d.dropped > 0 ? `; ${count(d.dropped)} units in groups all 0 or all 1 are left out (they carry no information)` : ""}.</>
        : d.cuts
        ? <>The test refitted as an {LINK_NAME[d.link]} (as Stata’s {d.link}, R’s MASS::polr) with its variables{d.fe ? " and fixed effects" : ""},
          standard errors in parentheses {d.clustered ? "clustered" : d.se === "classical" ? "classical" : "robust"} as the test’s are: the chance of
          a higher value rises with b, which is {probit ? "on the scale of a standard normal’s quantile" : "a log odds of being above any cutpoint (the odds ratio is exp(b), the same at every cutpoint)"}.
          {" "}The {d.n} units by value: {d.levels!.map((v, i) => `${v} (${count(d.counts?.[i] ?? 0)})`).join(", ")}. Cutpoints: {d.cuts.map((c) =>
            `${c.below} | ${c.above}: ${fn(c.cut, 3)} (${fn(c.se, 3)})`).join("; ")}. McFadden’s pseudo R² {fn(d.pseudo_r2, 3)}.
          {d.brant && ("joint" in d.brant
            ? ` The model assumes one slope for every cutpoint; Brant’s test of that (as Stata’s brant), over every variable${d.brant.fe ? " and fixed effect" : ""}: χ²(${d.brant.joint.df}) = ${fn(d.brant.joint.stat, 2)}, p ${fp(d.brant.joint.p)}. A small p says the slopes differ between cutpoints, so one odds ratio summarises them poorly.${d.brant.fe ? " The joint test includes each group’s dummy, so one small group can carry it: read the variables’ own p’s too." : ""}`
            : ` Brant’s test of one slope for every cutpoint could not be run: ${d.brant.error}.`)}
          {d.dropped > 0 ? ` ${count(d.dropped)} units in groups all at the lowest or all at the highest value are left out (their group’s intercept would run off).` : ""}</>
        : firth
        ? <>The test refitted as Firth’s penalized logit (Firth 1993, as R’s logistf) with its variables{d.fe ? " and fixed effects" : ""}: the
          likelihood times the Jeffreys prior, |I(b)|^½, which keeps the coefficients finite where a variable separates the outcome
          {d.separated ? " (one does here: a plain logit has no finite fit)" : " (none does here, so it is close to the plain logit, shrunk a little toward 0)"}.
          {" "}Standard errors are logistf’s, model-based whatever the test’s; p from penalized likelihood-ratio tests and the interval from the
          profile penalized likelihood, as logistf reports them, since the normal approximation is poor near separation. The odds ratio is exp(b).
          {" "}{fn(100 * (d.share ?? 0), 1)}% of the {d.n} units have the outcome 1; no unit is left out.</>
        : d.frac
        ? <>The outcome is a share, so the test is refitted as a fractional logit (Papke and Wooldridge 1996, as Stata’s fracreg logit)
          with its variables{d.fe ? " and fixed effects" : ""}, standard errors in parentheses {d.clustered ? "clustered" : "robust"}
          (always the sandwich: the binomial variance need not hold). The mean share over the {d.n} units is {fn(d.share, 3)}.
          The average slope is the change in the expected share per unit of the variable, averaged over the units (margins, dydx(*)),
          comparable to the linear column; exp(b) is a ratio of the odds of the share.</>
        : <>The test refitted as a {LINK_NAME[d.link]} (as Stata’s {d.link}) with its variables{d.fe ? " and fixed effects" : ""},
          standard errors in parentheses {d.clustered ? "clustered" : d.se === "classical" ? "classical" : "robust"} as the test’s are.
          {" "}{fn(100 * (d.share ?? 0), 1)}% of the {d.n} units have the outcome 1; McFadden’s pseudo R² {fn(d.pseudo_r2, 3)}.
          The average slope is the change in the probability per unit of the variable, averaged over the units (margins, dydx(*)),
          comparable to the linear probability column{d.link === "cloglog" ? "; the model is P(1) = 1 − exp(−exp(xb)), whose curve rises slowly from 0 and fast to 1, so it suits a rare 1; exp(b) is a ratio of the hazard when the 1 ends a spell, so read the average slope" : probit ? "; a probit coefficient is on the scale of a standard normal’s quantile, so read the average slope" : "; the odds ratio is exp(b)"}.
          {d.dropped > 0 ? ` ${count(d.dropped)} units in groups whose outcome is all 0 or all 1 are left out, as Stata’s ${d.link} leaves them out.` : ""}
          {d.fit && <>{" "}Fit: the area under the ROC curve is {fn(d.fit.auc, 3)} (the chance a unit with a 1 has a higher predicted probability than one with a 0; 0.5 is no better than chance, as lroc);
            predicting a 1 where the probability is at least 0.5, {fn(100 * d.fit.correct, 1)}% are classified right
            ({fn(100 * (d.fit.sensitivity ?? 0), 1)}% of the 1s, {fn(100 * (d.fit.specificity ?? 0), 1)}% of the 0s; estat classification)
            {d.fit.hl ? <>; Hosmer–Lemeshow over {d.fit.hl.groups} groups of the predicted probability χ²({d.fit.hl.df}) = {fn(d.fit.hl.chi2, 2)}, p = {fn(d.fit.hl.p, 3)}
              (a small p: the predicted shares miss the observed ones in some groups; estat gof, group(10))</> : ""}{d.link === "cloglog" ? " (Stata gives these after logit and probit only; here they are computed the same way)" : ""}.</>}</>}{d.fe ? ` ${ordered ? "An" : "A"} ${LINK_NAME[d.link]} with fixed effects estimates one intercept per group, which biases its coefficients when groups are small.` : ""} Not logged.</p>
    </>
  );
}

const LINK_NAME: Record<Logit["link"], string> = { logit: "logit", probit: "probit", cloglog: "complementary log-log model", ologit: "ordered logit", oprobit: "ordered probit", firth: "Firth’s logit", mlogit: "multinomial logit", clogit: "conditional logit", beta: "beta regression" };

/** VIFs, Breusch-Pagan, White, Jarque-Bera, RESET and a Q-Q plot of an OLS test (GET /api/analyses/{id}/diagnostics), on request. */
export function DiagnosticsPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);                 // the test on screen: a late answer for another is dropped
  shown.current = props.e.id;
  const [d, setD] = useState<Diagnostics | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.diagnostics(id).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "VIF, heteroskedasticity, normality and RESET"}</button></div>;
  const rows: [string, string, string, Num][] = [
    ["Breusch–Pagan (Koenker), constant variance", fn(d.bp.stat, 3), `χ²(${d.bp.df})`, d.bp.p],
    ["Jarque–Bera, normal residuals", fn(d.jb.stat, 3), "χ²(2)", d.jb.p],
  ];
  if (d.white) rows.splice(1, 0, ["White (squares and cross-products), constant variance", fn(d.white.stat, 3), `χ²(${d.white.df})`, d.white.p]);
  if (d.reset) rows.push(["RESET (ŷ², ŷ³, ŷ⁴), functional form", fn(d.reset.stat, 3), `F(${d.reset.df[0]}, ${d.reset.df[1]})`, d.reset.p]);
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Variable</th><th scope="col">Role</th><th scope="col">VIF</th></tr></thead>
          <tbody>{d.terms.map((t) => (
            <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
              <td>{t.role === "x" ? "explanatory" : "control"}</td>
              <td className="num">{t.vif === null ? "collinear" : fn(t.vif, 2)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Check (null hypothesis)</th><th scope="col">Statistic</th><th scope="col">Distribution</th><th scope="col">p</th></tr></thead>
          <tbody>{rows.map(([t, s, df, p]) => (
            <tr key={t}><th scope="row">{t}</th><td className="num">{s}</td><td className="num">{df}</td><td className="num">{fp(p)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      {d.qq && d.qq.resid.length > 2 && <QQPlot qq={d.qq} />}
      <p className="note">As Stata's estat vif, hettest (iid, on the variables above), imtest, white and ovtest report them, on the
        test's {count(d.n)} units{d.fe ? "; the fixed effects are in the fit and RESET but not in Breusch–Pagan or White" : ""}. A VIF above 10 is a common flag for collinearity;
        so is a condition number above 30 (Belsley’s, of the intercept and the variables, as Stata’s collin): here {d.cond == null ? "undefined (exactly collinear)" : fn(d.cond, 1)}. A small p says
        an assumption of plain OLS looks strained here; it does not say what to change, and none of these checks
        says why.</p>
      <IcNote ic={d.ic} />
    </>
  );
}

/** The log likelihood, AIC and BIC of a fit, as Stata's estat ic. */
function IcNote(props: { ic: InfoCriteria }) {
  const { ic } = props;
  return <p className="note">Log likelihood {fn(ic.ll, 2)}, AIC {fn(ic.aic, 2)}, BIC {fn(ic.bic, 2)} ({ic.k} coefficients,
    {" "}{count(ic.n)} units; Stata’s estat ic). Lower is better, but only against another model of the same outcome, as
    transformed, on the same units.</p>;
}

/** The added-variable plot (GET /api/analyses/{id}/avplot): the outcome against one explanatory variable, both with
 * every other regressor partialled out; its slope is the coefficient. */
/** An OLS test's fit out of sample (GET /api/analyses/{id}/predictive): leave one out, leave each group out. */
export function PredictivePart(props: { e: Entry; groups: { key: string; plural: string }[] }) {
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  const [group, setGroup] = useState(props.groups[0]?.key ?? "");
  const [d, setD] = useState<Predictive | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { asked.current++; setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const g = props.groups.some((z) => z.key === group) ? group : props.groups[0]?.key ?? "";
  const load = () => {
    setBusy(true);
    setError(null);
    const ask = ++asked.current;
    api.predictive(props.e.id, g).then((r) => { if (ask === asked.current) setD(r); })
      .catch((err) => { if (ask === asked.current) setError((err as Error).message); }).finally(() => { if (ask === asked.current) setBusy(false); });
  };
  const r2 = (v: number | null | undefined) => (v == null ? "—" : fn(v, 3));
  const xs = props.e.spec.x.length > 1 ? "the explanatory variables" : "the explanatory variable";
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions">
        {props.groups.length > 0 && (
          <select className="cj-tf" value={g} aria-label="Hold out each" disabled={busy}
            onChange={(ev) => { setGroup(ev.target.value); asked.current++; setD(null); setError(null); setBusy(false); }}>
            {props.groups.map((z) => <option key={z.key} value={z.key}>leaving each of the {z.plural} out</option>)}
          </select>
        )}
        <button type="button" className="btn btn-small" disabled={busy} onClick={load}>{busy ? "Predicting…" : "Out-of-sample fit"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <>
          <div className="cj-table-wrap">
            <table className="cj-table">
              <thead><tr><th scope="col">Predicting each unit</th><th scope="col">R²</th><th scope="col">R² without {xs}</th>
                <th scope="col">RMSE</th><th scope="col">RMSE without</th></tr></thead>
              <tbody>
                <tr><th scope="row">From the fit itself</th><td className="num">{r2(d.full.r2)}</td><td className="num">{r2(d.without.r2)}</td>
                  <td className="num">{fn(d.full.rmse, 3)}</td><td className="num">{fn(d.without.rmse, 3)}</td></tr>
                <tr><th scope="row">From the other units (leave one out)</th><td className="num">{r2(d.full.r2_loo)}</td><td className="num">{r2(d.without.r2_loo)}</td>
                  <td className="num">{fn(d.full.rmse_loo, 3)}</td><td className="num">{fn(d.without.rmse_loo, 3)}</td></tr>
                {d.block && <tr><th scope="row">From the other {d.block.plural}</th><td className="num">{r2(d.block.r2)}</td><td className="num">{r2(d.block.r2_without)}</td>
                  <td className="num">{fn(d.block.rmse, 3)}</td><td className="num">{fn(d.block.rmse_without, 3)}</td></tr>}
              </tbody>
            </table>
          </div>
          <p className="note">How well the test’s fit predicts units it was not fitted to, with and without {xs} (the controls and fixed effects kept):
            leaving each unit out in turn (predicted R², from PRESS{d.full.n_loo < d.n ? `; ${count(d.n - d.full.n_loo)} alone in their fixed-effect group have no such prediction` : ""}){d.block
              ? `, and predicting each of the ${count(d.block.G)} ${d.block.plural} from a fit on the others (spatial block cross-validation), which neighbours cannot flatter; the worst predicted is ${d.block.worst.name} (RMSE ${fn(d.block.worst.rmse, 3)}, ${count(d.block.worst.n)} units)`
              : d.block_reason ? `; not by holding out whole groups: ${d.block_reason}` : ""}.
            {" "}An R² below 0 predicts worse than the held-out mean. Prediction, not explanation. Not logged.</p>
        </>
      )}
    </>
  );
}

/** DFBETAS of an OLS test's explanatory variable (GET /api/analyses/{id}/dfbeta; Stata's dfbeta). */
export function DfbetaPart(props: { e: Entry; label: (key: string) => string; unit?: CjUnit; onKinds?: (k: KindsMap) => void;
  announce?: (t: string) => void }) {
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  const s = props.e.spec;
  const [x, setX] = useState(0);
  const [d, setD] = useState<Dfbeta | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { asked.current++; setD(null); setError(null); setBusy(false); setX(0); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const ask = ++asked.current;
    api.dfbeta(props.e.id, x).then((r) => { if (ask === asked.current) setD(r); })
      .catch((err) => { if (ask === asked.current) setError((err as Error).message); }).finally(() => { if (ask === asked.current) setBusy(false); });
  };
  const name = d ? termName(props.label(d.key), d.tf) : "";
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions">
        {s.x.length > 1 && (
          <select className="cj-tf" value={x} aria-label="Coefficient" disabled={busy}
            onChange={(ev) => { setX(Number(ev.target.value)); asked.current++; setD(null); setError(null); setBusy(false); }}>
            {s.x.map((t, i) => <option key={`${t.key}-${t.tf}-${i}`} value={i}>{termName(props.label(t.key), t.tf)}</option>)}
          </select>
        )}
        <button type="button" className="btn btn-small" disabled={busy} onClick={load}>{busy ? "Computing…" : "Units that move the coefficient most (DFBETAS)"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <>
          <div className="cj-table-wrap">
            <table className="cj-table">
              <thead><tr><th scope="col">{capitalise(props.e.spec.unit === "hex" ? "hexagon" : "unit")}</th><th scope="col">DFBETAS</th><th scope="col">Coefficient without it</th></tr></thead>
              <tbody>{d.rows.map((r) => (
                <tr key={r.id}><th scope="row">{r.name}</th><td className="num">{fn(r.dfbeta, 3)}</td><td className="num">{fn(r.b_without, 3)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <p className="note">DFBETAS (Belsley, Kuh and Welsch 1980; as Stata’s dfbeta and R’s dfbetas): how many standard errors the coefficient of {name},
            {" "}{fn(d.b, 3)}, moves when one unit is left out, with every other regressor kept. {count(d.over)} of {count(d.n)} units pass the usual
            {" "}2/√n = {fn(d.cut, 3)}{d.none > 0 ? `; ${count(d.none)} with leverage 1 (alone in a fixed-effect group or a dummy) have none: nothing else can fit them` : ""}. A large value
            {" "}marks a unit to look at, not one to drop. Not logged.</p>
          {props.onKinds && props.unit?.level != null && (
            <div className="cj-actions"><button type="button" className="btn btn-small" onClick={() => {
              props.onKinds!(dfbetaKinds(d, name, props.unit!));
              props.announce?.(`Each unit’s DFBETAS for ${name} is drawn on the map.`);
            }}><MapIcon size={14} aria-hidden="true" /> Map every unit’s DFBETAS</button></div>
          )}
        </>
      )}
    </>
  );
}

/** The added-variable plot of one regressor (GET /api/analyses/{id}/avplot?x=), on request. */
export function AvPlotPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);                 // the test on screen: a late answer for another is dropped
  shown.current = props.e.id;
  const xs = props.e.spec.x;
  const [x, setX] = useState(0);
  const [d, setD] = useState<AvPlot | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setX(0); setBusy(false); }, [props.e.id]);
  const load = (i: number) => {
    setX(i);
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.avplot(id, i).then((r) => { if (r.id === shown.current) setD(r); })
      .catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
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
      <PRuleNote d={d} onShow={setD} />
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
        <svg width={W} height={H} role="img" aria-labelledby="cj-av-title cj-av-desc">
          {/* role="img" with a title and desc: a screen reader hears one summary, not every dot. */}
          <title id="cj-av-title">{`${props.yName} against ${props.xName}, the other regressors partialled out`}</title>
          <desc id="cj-av-desc">{`${P.length} points; the fitted line has slope ${fn(props.d.b, 3)}.`}</desc>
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

/** The wild cluster bootstrap p of each explanatory variable of a clustered OLS test (GET /api/analyses/{id}/wildboot). */
export function WildBootPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<WildBoot[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    Promise.all(props.e.spec.x.map((_, i) => api.wildboot(id, i)))
      .then((r) => { if (id === shown.current) setD(r); })
      .catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Bootstrapping…" : "Wild cluster bootstrap p (for few clusters)"}</button></div>;
  const first = d[0];
  return (
    <>
      <PRuleNote d={d[0]} />
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Explanatory variable</th><th scope="col">Clustered t</th><th scope="col">Bootstrap p</th><th scope="col">95% interval</th></tr></thead>
          <tbody>{d.map((r) => (
            <tr key={`${r.key}-${r.tf}`}><th scope="row">{termName(props.label(r.key), r.tf)}</th>
              <td className="num">{fn(r.t, 3)}</td><td className="num">{fp(r.p)}</td>
              <td className="num">{r.lo === null ? "unbounded" : fn(r.lo, 3)} to {r.hi === null ? "unbounded" : fn(r.hi, 3)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      {first && <p className="note">Wild cluster bootstrap with the null imposed and Rademacher weights (WCR, as Stata's
        boottest), {count(first.G)} clusters, {first.enumerated ? `every one of the ${count(first.B)} sign patterns, so the p is exact`
        : `${count(first.B)} draws (seed ${first.seed})`}. With few clusters the clustered t-test rejects too often;
        this p is the usual check. The interval holds the values of the coefficient the bootstrap test does not reject at 5% (test
        inversion, as boottest reports it).{first.enumerated && first.B < 100 ? ` With ${count(first.B)} patterns the smallest p possible is ${fp(2 / first.B)}.` : ""}</p>}
    </>
  );
}

/** Freedman-Lane permutation p of each explanatory variable (GET /api/analyses/{id}/permutation). */
export function PermutationPart(props: { e: Entry; label: (key: string) => string; groups: { key: string; name: string }[] }) {
  const asked = useRef(0);                          // the latest request: one sent before a change of test is dropped
  const [within, setWithin] = useState<string>("");
  const [d, setD] = useState<Permutation[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { asked.current++; setD(null); setError(null); setBusy(false); setWithin(""); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const ask = ++asked.current;
    Promise.all(props.e.spec.x.map((_, i) => api.permutation(props.e.id, i, within || null)))
      .then((r) => { if (ask === asked.current) setD(r); })
      .catch((err) => { if (ask === asked.current) setError((err as Error).message); }).finally(() => { if (ask === asked.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  const pick = (
    <div className="cj-actions">
      {props.groups.length > 0 && (
        <select className="cj-tf" value={within} aria-label="Shuffle the residuals" disabled={busy}
          onChange={(ev) => { setWithin(ev.target.value); setD(null); }}>
          <option value="">Shuffled across all units</option>
          {props.groups.map((g) => <option key={g.key} value={g.key}>Shuffled within each {g.name}</option>)}
        </select>)}
      <button type="button" className="btn btn-small" disabled={busy} onClick={load}>
        {busy ? "Permuting…" : "Permutation p (no normality assumed)"}</button>
    </div>);
  if (!d) return pick;
  const first = d[0];
  const se = first?.vc === "cluster" ? "clustered" : first?.vc === "hc1" ? "robust (HC1)" : "classical";
  return (
    <>
      <PRuleNote d={d[0]} />
      {pick}
      <div className="cj-table-wrap">
        <table className="cj-table">
          <thead><tr><th scope="col">Explanatory variable</th><th scope="col">t</th><th scope="col">Permutation p</th></tr></thead>
          <tbody>{d.map((r) => (
            <tr key={`${r.key}-${r.tf}`}><th scope="row">{termName(props.label(r.key), r.tf)}</th>
              <td className="num">{fn(r.t, 3)}</td><td className="num">{fp(r.p)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      {first && <p className="note">Freedman and Lane’s permutation test (as R’s permuco): the residuals of the fit without
        the variable shuffled {first.within ? `within each of the ${first.plural}` : "across all units"} {count(first.B)} times (seed {first.seed}) and
        the {se} t refitted each time. It does not assume normal errors, but it does assume the units {first.within ? "within a group" : ""} are
        exchangeable: with spatial dependence{first.vc === "cluster" ? " or clusters" : ""} this p can be too small{first.within ? "" : "; shuffling within provinces or districts keeps what differs between them in place"}.</p>}
    </>
  );
}

const pct = (v: number | null) => (v === null ? "—" : `${(100 * v).toFixed(1)}%`);

/** Which power of the outcome fits best (GET /api/analyses/{id}/boxcox; Stata's boxcox, model(lhsonly)), on request. */
export function BoxCoxPart(props: { e: Entry }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<BoxCox | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.boxcox(id).then((r) => { if (r.id === shown.current) setD(r); })
      .catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "Which power of the outcome fits best (Box-Cox)?"}</button></div>;
  const named: Record<string, string> = { "-1": "the reciprocal, 1/y", "0": "the log", "1": "y as it is" };
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-table-wrap">
      <table className="cj-table">
        <caption className="note">Box-Cox, as Stata’s boxcox with model(lhsonly): the outcome as recorded{d.tf === "none" ? "" : " (the test’s own transformation undone)"},
          raised to the power θ that fits the test’s variables{d.fe ? " and fixed effects" : ""} best under normal errors. θ = {fn(d.theta, 3)}
          {d.se === null || d.lo === null || d.hi === null ? "" : ` (${fn(d.se, 3)}; 95% interval ${fn(d.lo, 2)} to ${fn(d.hi, 2)})`}.{d.at_bound
          ? " θ sits at the search’s edge, ±6: the likelihood may still rise beyond it, so no interval is given and each χ² below is a lower bound." : ""} Each
          row: the LR test that θ is that value.{d.tf.startsWith("log1p") ? " The row θ = 0 is log y, not the log(1 + y) the test uses." : ""}</caption>
        <thead><tr><th scope="col">θ</th><th scope="col">χ²(1)</th><th scope="col">p</th></tr></thead>
        <tbody>{d.tests.map((t) => <tr key={t.theta}><th scope="row">{fn(t.theta, 0)}: {named[String(t.theta)]}</th>
          <td className="num">{fn(t.chi2, 2)}</td><td className="num">{fp(t.p)}</td></tr>)}</tbody>
      </table>
      </div>
    </>
  );
}

/** How strong an omitted variable would have to be (GET /api/analyses/{id}/sensitivity; Cinelli and Hazlett 2020). */
export function SensitivityPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [d, setD] = useState<Sensitivity | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.e.id]);
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.sensitivity(id).then((r) => { if (r.id === shown.current) setD(r); })
      .catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "How strong would an omitted variable have to be?"}</button></div>;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      {d.rows.map((r) => {
        const name = termName(props.label(r.key), r.tf);
        return (
          <div key={`${r.key}-${r.tf}`}>
            <p className="cj-text">{name}: it accounts for {pct(r.r2yd_x)} of the outcome's variance left by the
              controls. An omitted variable would have to account for {pct(r.rv_q)} of the residual variance of both the
              outcome and {name} to bring the estimate to zero, and {pct(r.rv_qa)} to make it not significant at 5%.</p>
            {r.oster && <p className="cj-text">Coefficient stability (Oster 2019, as psacalc): {fn(r.oster.b_short, 3)} with {name}
              {" "}alone{d.fe ? " and the fixed effects" : ""} (R² {fn(r.oster.r2_short, 3)}), {fn(r.oster.b_long, 3)} with the other
              variables (R² {fn(r.oster.r2_long, 3)}). If a regression with every unobserved variable reached an R² of {fn(r.oster.rmax, 3)}
              {" "}({r.oster.rmax >= 1 ? "1.3 times this one would pass 1" : "1.3 times this one"}), the unobserved variables would have to be {r.oster.delta === null ? "(undefined)" : `${fn(r.oster.delta, 2)} times`}
              {" "}as strongly related to {name} as the observed ones for the coefficient to be zero{r.oster.delta !== null && r.oster.delta < 0
                ? " (negative: they would have to be related the other way)" : ""}; as strongly related, it would be
              {" "}{r.oster.beta_star === null ? "undefined" : fn(r.oster.beta_star, 3)}. Oster suggests |δ| above 1 as a sign of a stable coefficient.</p>}
            {r.benchmarks.length > 0 && (
              <div className="cj-table-wrap">
                <table className="cj-table">
                  <caption className="note">An omitted variable as strong as a control, or 2 or 3 times as strong (sensemakr's bounds)</caption>
                  <thead><tr><th scope="col">As strong as</th><th scope="col">Estimate</th><th scope="col">t</th><th scope="col">95% interval</th></tr></thead>
                  <tbody>
                    <tr><th scope="row">None (as fitted, classical SE)</th><td className="num">{fn(r.b, 3)}</td><td className="num">{fn(r.t, 2)}</td><td className="num">—</td></tr>
                    {r.benchmarks.flatMap((bm) => bm.bounds.map((x) => (
                      <tr key={`${bm.key}-${x.k}`}><th scope="row">{x.k === 1 ? "" : `${x.k} × `}{termName(props.label(bm.key), bm.tf)}</th>
                        {x.b === null ? <td colSpan={3} className="note">too strong to bound</td> : <>
                          <td className="num">{fn(x.b, 3)}</td><td className="num">{fn(x.t, 2)}</td>
                          <td className="num">{x.lo === null ? "none (it would explain all the rest)" : `${fn(x.lo, 3)} to ${fn(x.hi, 3)}`}</td></>}</tr>
                    )))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        );
      })}
      <p className="note">Cinelli and Hazlett (2020), as the sensemakr package computes it, from the test refitted on its
        {" "}{count(d.n)} units with classical standard errors{d.fe ? " (the fixed effects included)" : ""}; the test's own
        standard errors may be wider. It says how strong a confounder would have to be, not whether one exists, and a
        robust association is still only an association.</p>
    </>
  );
}

/** The quantiles the process plot refits at: every 10th percentile, 10th to 90th. */
const QS = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9];

/** Each explanatory variable's coefficient across the quantiles (a quantile process plot, as Stata's grqreg after
 * sqreg): the line and dots the quantile regression's b, the band its 95% interval, the dashed line the OLS b. */
function QuantileProcess(props: { fits: Quantile[]; label: (key: string) => string; fe: boolean }) {
  const first = props.fits[0]!;
  const xs = first.terms.map((t, j) => ({ t, j })).filter(({ t }) => t.role === "x");
  if (!xs.length) return null;
  return (
    <>
      {xs.map(({ t, j }) => <ProcessPlot key={`${t.key}-${t.tf}`} name={termName(props.label(t.key), t.tf)} ols={t.ols}
        pts={props.fits.map((f) => ({ q: f.q, b: num(f.terms[j]!.b), lo: num(f.terms[j]!.lo), hi: num(f.terms[j]!.hi) }))
          .filter((p): p is { q: number; b: number; lo: number; hi: number } => p.b !== null && p.lo !== null && p.hi !== null)} />)}
      <p className="note">Each explanatory variable’s coefficient in a quantile regression at every 10th percentile of the outcome given the
        variables{props.fe ? " and the fixed effects" : ""} (Stata’s qreg at each; the picture grqreg draws): the line its estimate, the band its 95% interval
        (Powell’s kernel standard errors, not clustered), the dashed line the OLS coefficient on the mean. A line that rises or falls means the
        variable goes with a different spread of the outcome, not only a different level. Not logged and not counted in Benjamini–Hochberg.</p>
    </>
  );
}

/** One variable's quantile process: its b at each quantile (line and dots, each dot's tooltip the 95% interval),
 * the interval as a band, the OLS b dashed, and 0 where the range crosses it. */
function ProcessPlot(props: { name: string; ols: number; pts: { q: number; b: number; lo: number; hi: number }[] }) {
  const box = useRef<HTMLDivElement>(null);
  const tid = useId();                              // a variable's name can hold spaces: not an id
  const W = useWidth(box);
  const H = 200;
  const pad = { l: 56, r: 10, t: 10, b: 30 };
  const P = props.pts;
  if (!P.length) return null;                       // every fit non-finite: nothing to draw (after the hooks)
  const vals = [0, props.ols, ...P.flatMap((p) => [p.lo, p.hi])].filter(Number.isFinite);
  const y0 = Math.min(...vals), y1 = Math.max(...vals);
  const sx = (q: number) => pad.l + ((q - 0.1) / 0.8) * (W - pad.l - pad.r);
  const sy = (v: number) => pad.t + ((y1 - v) / (y1 - y0 || 1)) * (H - pad.t - pad.b);
  const band = [...P.map((p) => `${sx(p.q)},${sy(p.hi)}`), ...[...P].reverse().map((p) => `${sx(p.q)},${sy(p.lo)}`)].join(" ");
  return (
    <div className="cj-plot" ref={box}>
      {W > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={tid}>
          <title id={tid}>{`${props.name}: the coefficient from the 10th percentile (${fn(P[0]!.b, 3)}) to the 90th (${fn(P[P.length - 1]!.b, 3)}); OLS ${fn(props.ols, 3)}`}</title>
          <line className="plot-axis" x1={pad.l} x2={pad.l} y1={pad.t} y2={H - pad.b} />
          <line className="plot-axis" x1={pad.l} x2={W - pad.r} y1={H - pad.b} y2={H - pad.b} />
          {y0 < 0 && y1 > 0 && <line className="plot-zero" x1={pad.l} x2={W - pad.r} y1={sy(0)} y2={sy(0)} />}
          {[y1, y0].map((v, i) => <text key={i} className="plot-tick" x={pad.l - 6} y={sy(v) + 4} textAnchor="end">{fn(v, 2)}</text>)}
          {[0.1, 0.5, 0.9].map((q) => <text key={q} className="plot-tick" x={sx(q)} y={H - 12} textAnchor="middle">{`${Math.round(100 * q)}th`}</text>)}
          <text className="plot-label" x={12} y={(pad.t + H - pad.b) / 2} textAnchor="middle" transform={`rotate(-90 12 ${(pad.t + H - pad.b) / 2})`}>{props.name}</text>
          <polygon className="plot-band" points={band} />
          <line className="plot-ref" x1={pad.l} x2={W - pad.r} y1={sy(props.ols)} y2={sy(props.ols)} />
          <polyline className="plot-line" points={P.map((p) => `${sx(p.q)},${sy(p.b)}`).join(" ")} />
          {P.map((p) => <circle key={p.q} cx={sx(p.q)} cy={sy(p.b)} r={4} className="plot-point">
            <title>{`${Math.round(100 * p.q)}th percentile: ${fn(p.b, 3)} (95% ${fn(p.lo, 3)} to ${fn(p.hi, 3)})`}</title></circle>)}
        </svg>
      )}
    </div>
  );
}

/** An OLS test refitted as a quantile regression (GET /api/analyses/{id}/quantile; Stata's qreg), on request. */
export function QuantilePart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const [q, setQ] = useState(0.5);
  const [d, setD] = useState<Quantile | null>(null);
  const [all, setAll] = useState<Quantile[] | null>(null);
  const last = useRef<() => void>(() => undefined);   // what Retry repeats: one quantile or all of them
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setAll(null); setError(null); setBusy(false); }, [props.e.id]);
  const loadAll = async () => {
    last.current = () => void loadAll();
    setBusy(true);
    setError(null);
    const id = props.e.id;
    try {
      const fits: Quantile[] = [];
      for (const v of QS) {                         // one at a time: nine refits, not nine at once
        if (id !== shown.current) return;           // the entry changed: stop refitting
        fits.push(await api.quantile(id, v).catch((e: Error) => { throw new Error(`at the ${at(v)}: ${e.message}`); }));
      }
      if (id === shown.current) setAll(fits);
    } catch (err) {
      if (id === shown.current) setError((err as Error).message);
    } finally {
      if (id === shown.current) setBusy(false);
    }
  };
  const load = () => {
    last.current = load;
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.quantile(id, q).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  const at = (v: number) => (v === 0.5 ? "median" : `${Math.round(100 * v)}th percentile`);
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions">
        <label>At the <select className="cj-tf" value={q} onChange={(ev) => { setQ(Number(ev.target.value)); setD(null); }}>
          {[0.1, 0.25, 0.5, 0.75, 0.9].map((v) => <option key={v} value={v}>{at(v)}</option>)}</select></label>
        <button type="button" className="btn btn-small" disabled={busy} onClick={load}>{busy ? "Computing…" : "Quantile regression"}</button>
        <button type="button" className="btn btn-small" disabled={busy} onClick={loadAll}
          title="The coefficient at every 10th percentile, 10th to 90th, with its 95% band">{busy ? "Computing…" : "Across quantiles"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={last.current} />}
      {all && !error && <QuantileProcess fits={all} label={props.label} fe={all[0]!.fe} />}
      {d && !error && (
        <>
          <div className="cj-table-wrap">
            <table className="cj-table">
              <thead><tr><th scope="col">Variable</th><th scope="col">OLS (mean)</th><th scope="col">At the {at(d.q)}</th><th scope="col">SE</th><th scope="col">95% CI</th><th scope="col">p</th></tr></thead>
              <tbody>{d.terms.map((t) => (
                <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}</th>
                  <td className="num">{fn(t.ols, 3)}</td><td className="num">{fn(t.b, 3)}</td><td className="num">{fn(t.se, 3)}</td>
                  <td className="num">{fn(t.lo, 3)} to {fn(t.hi, 3)}</td><td className="num">{fp(t.p)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <p className="note">The {at(d.q)} of the outcome given the variables{d.fe ? " and the fixed effects" : ""}, on the test’s {count(d.n)} units
            (Stata’s qreg, R’s rq): how that quantile, not the mean, moves with each variable in this sample. Standard errors robust to
            heteroskedasticity (Powell’s kernel sandwich, R’s summary.rq se = “ker”), t({d.df}){d.clustered ? "; not clustered, unlike the test’s own, so they can be too small" : ""}.
            Not logged and not counted in Benjamini–Hochberg.</p>
        </>
      )}
    </>
  );
}

/** Two of a test's coefficients compared, their difference or sum with its standard error under the test's own
 * covariance (GET /api/analyses/{id}/lincom; Stata's lincom), on request. */
/** One coefficient in this test and another (a robustness specification), compared formally (GET /api/analyses/{id}/compare). */
export function ComparePart(props: { e: Entry; others: Entry[]; label: (key: string) => string }) {
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  const s = props.e.spec;
  const [x, setX] = useState(0);
  const [other, setOther] = useState<TestId | "">("");
  const [std, setStd] = useState(0.1);
  const [d, setD] = useState<Compare | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { asked.current++; setD(null); setError(null); setBusy(false); setX(0); setOther(""); }, [props.e.id]);
  const sameComposite = (o: Entry) => JSON.stringify(o.spec.composite ?? null) === JSON.stringify(s.composite ?? null);
  const fitsFor = (w: (typeof s.x)[number] | undefined) => props.others.filter((o) => o.id !== props.e.id && !o.error && o.unit === props.e.unit
    && o.spec.model === s.model && o.spec.y?.key === s.y?.key && o.spec.y?.tf === s.y?.tf && w != null
    && (s.y?.key !== "composite" && w.key !== "composite" || sameComposite(o))
    && [...o.spec.x, ...o.spec.c].some((t) => t.key === w.key && t.tf === w.tf));
  const fits = fitsFor(s.x[x]);
  const pick = fits.some((o) => o.id === other) ? other : fits[0]?.id ?? "";
  if (!s.x.some((w) => fitsFor(w).length)) return null;      // no coefficient of this test is in another test
  const reset = () => { asked.current++; setD(null); setError(null); setBusy(false); };
  const load = () => {
    if (pick === "") return;
    setBusy(true);
    setError(null);
    const ask = ++asked.current;
    api.compare(props.e.id, pick, x, std).then((r) => { if (ask === asked.current) setD(r); })
      .catch((err) => { if (ask === asked.current) setError((err as Error).message); }).finally(() => { if (ask === asked.current) setBusy(false); });
  };
  const pois = s.model === "poisson";
  const name = d ? termName(props.label(d.key), d.tf) : "";
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions">
        <span>Compare</span>
        {s.x.length > 1 && (
          <select className="cj-tf" value={x} aria-label="Coefficient" disabled={busy} onChange={(ev) => { setX(Number(ev.target.value)); reset(); }}>
            {s.x.map((t, i) => <option key={`${t.key}-${t.tf}-${i}`} value={i}>{termName(props.label(t.key), t.tf)}</option>)}
          </select>
        )}
        {!fits.length && <span className="muted">no other test of this outcome has it</span>}
        {fits.length > 0 && <span>with test</span>}
        {fits.length > 0 && <select className="cj-tf" value={String(pick)} aria-label="The other test" disabled={busy}
          onChange={(ev) => { setOther(fits.find((o) => String(o.id) === ev.target.value)?.id ?? ""); reset(); }}>
          {fits.map((o) => <option key={o.id} value={String(o.id)}>#{o.id}{o.statement ? `: ${o.statement.slice(0, 50)}` : ""}</option>)}
        </select>}
        <select className="cj-tf" value={std} aria-label="Smallest difference of interest" disabled={busy} onChange={(ev) => { setStd(Number(ev.target.value)); reset(); }}>
          {[0.05, 0.1, 0.2].map((w) => <option key={w} value={w}>same within ±{w} {pois ? "on the log of the expected count" : "SD of the outcome"} per SD</option>)}
        </select>
        <button type="button" className="btn btn-small" disabled={busy || !fits.length} onClick={load}>{busy ? "Comparing…" : "Compare across the two tests (suest)"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && d.se === 0 && (
        <p className="note">The coefficient of {name} is {fn(d.a.b, 3)} in both tests: they fit the same model to the same units (differing only in
          their standard errors, say), so there is nothing to compare. Not logged.</p>
      )}
      {d && !error && d.se > 0 && (
        <p className="note">The coefficient of {name} is {fn(d.a.b, 3)} here and {fn(d.b.b, 3)} in test #{d.with}: a difference of {fn(d.diff, 3)} (se {fn(d.se, 3)}
          {d.lo != null && d.hi != null ? `, 95% interval ${fn(d.lo, 3)} to ${fn(d.hi, 3)}` : ""}), p {fp(d.p)} against its being 0.
          {" "}Both fits’ covariance is estimated together, as Stata’s suest, over {count(d.n_a)} and {count(d.n_b)} units ({count(d.n_both)} in both),
          {d.cluster ? ` clustered as both tests are (${count(d.G)} clusters)` : " each unit on its own"}, so the two estimates’ dependence on the same units is
          counted; the standard errors here are suest’s, not the tests’ own.{d.p_tost != null && d.bound != null
            ? ` That the difference lies within ±${fn(d.bound, 3)} (two one-sided tests): p ${fp(d.p_tost)}${d.p_tost < 0.05 ? ", so the two specifications agree to within that" : ", so agreement to within that is not shown"}.`
            : ""} Similar-looking coefficients are not by themselves evidence that a result is robust (Lu and White 2014). Not logged.</p>
      )}
    </>
  );
}

/** A test's variable as a restricted cubic spline: is the relation linear? (GET /api/analyses/{id}/spline; rms's rcs). */
export function SplinePart(props: { e: Entry; label: (key: string) => string }) {
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  const s = props.e.spec;
  const [x, setX] = useState(0);
  const [knots, setKnots] = useState(4);
  const [d, setD] = useState<Spline | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { asked.current++; setD(null); setError(null); setBusy(false); setX(0); setKnots(4); }, [props.e.id]);
  const reset = () => { asked.current++; setD(null); setError(null); setBusy(false); };
  const load = () => {
    setBusy(true);
    setError(null);
    const ask = ++asked.current;
    api.spline(props.e.id, x, knots).then((r) => { if (ask === asked.current) setD(r); })
      .catch((err) => { if (ask === asked.current) setError((err as Error).message); }).finally(() => { if (ask === asked.current) setBusy(false); });
  };
  const pois = s.model === "poisson";
  const name = d ? termName(props.label(d.key), d.tf) : "";
  const stat = (w: Spline["nonlinear"], at: "nonlinear" | "overall") => heldAt(d, at, "p")
    ? `${pois ? "χ²" : "F"}(${w.df.join(", ")}) = ${fn(w.stat, 3)}, p withheld`
    : w.p == null ? "no p (too few degrees of freedom, or too few clusters for this many restrictions)"
    : `${pois ? "χ²" : "F"}(${w.df.join(", ")}) = ${fn(w.stat, 3)}, p ${fp(w.p)}`;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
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
            recommended quantiles, the outer two 5 values in from each end in samples under 100, and a heavily tied end its own knot), every other term as in the test. That the relation is a straight line: {stat(d.nonlinear, "nonlinear")};
            {" "}that there is none: {stat(d.overall, "overall")}, under the test’s own standard errors. The solid curve is the spline
            {pois ? " (as a ratio of expected counts)" : ""} relative to the median, {fn(d.median, 3)}, with a 95% band; the dashed line is the test’s
            {" "}straight line. A small p for the first says the straight line misses a bend; a large one does not show the line is right. Not logged.</p>
        </>
      )}
    </>
  );
}

/** Two one-sided tests that a coefficient is too small to matter (GET /api/analyses/{id}/equivalence; TOST). */
export function EquivalencePart(props: { e: Entry; label: (key: string) => string }) {
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  const s = props.e.spec;
  const [x, setX] = useState(0);
  const [std, setStd] = useState(0.1);
  const [d, setD] = useState<Equivalence | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { asked.current++; setD(null); setError(null); setBusy(false); setX(0); setStd(0.1); }, [props.e.id]);
  const reset = () => { asked.current++; setD(null); setError(null); setBusy(false); };
  const load = () => {
    setBusy(true);
    setError(null);
    const ask = ++asked.current;
    api.equivalence(props.e.id, x, std).then((r) => { if (ask === asked.current) setD(r); })
      .catch((err) => { if (ask === asked.current) setError((err as Error).message); }).finally(() => { if (ask === asked.current) setBusy(false); });
  };
  const pois = s.model === "poisson";
  const name = d ? termName(props.label(d.key), d.tf) : "";
  const inside = d?.p != null && d.p < 0.05;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions">
        <span>Is</span>
        <select className="cj-tf" value={x} aria-label="Coefficient" disabled={busy} onChange={(ev) => { setX(Number(ev.target.value)); reset(); }}>
          {s.x.map((t, i) => <option key={`${t.key}-${t.tf}-${i}`} value={i}>{termName(props.label(t.key), t.tf)}</option>)}
        </select>
        <span>within</span>
        <select className="cj-tf" value={std} aria-label="Smallest association of interest" disabled={busy} onChange={(ev) => { setStd(Number(ev.target.value)); reset(); }}>
          {[0.05, 0.1, 0.2].map((v) => <option key={v} value={v}>±{v} {pois ? "on the log of the expected count" : "SD of the outcome"} per SD</option>)}
        </select>
        <button type="button" className="btn btn-small" disabled={busy} onClick={load}>{busy ? "Testing…" : "Equivalence test (TOST)"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <p className="note">Two one-sided tests (Schuirmann 1987; Lakens 2017) that the coefficient of {name}, {fn(d.est, 3)} (se {fn(d.se, 3)}),
          lies between −{fn(d.bound, 3)} and {fn(d.bound, 3)}{d.std != null ? ` (±${d.std} ${pois ? "on the log of the expected count" : "SD of the outcome"} per SD of ${name})` : ""}, under
          the test’s own standard errors: p {fp(d.p_lower)} against its being at or below −{fn(d.bound, 3)}, p {fp(d.p_upper)} against its being at or above {fn(d.bound, 3)};
          {heldAt(d, "p") ? " the equivalence p is withheld." : d.p == null ? " no p: too few degrees of freedom." : ` the equivalence p is the larger, ${fp(d.p)}. 90% interval ${fn(d.lo, 3)} to ${fn(d.hi, 3)}${inside
            ? ", inside the bounds: an association this large or larger is rejected at 5%."
            : ", not inside the bounds: the data do not rule out an association this large."}`}
          {" "}The bounds are a choice, best made before seeing the result. Not logged.</p>
      )}
    </>
  );
}

/** A sum or difference of two coefficients with its test (GET /api/analyses/{id}/lincom?w=), on request. */
export function LincomPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);                 // the test on screen: a late answer for another is dropped
  shown.current = props.e.id;
  const terms = [...props.e.spec.x, ...props.e.spec.c];
  const [a, setA] = useState(0);
  const [b, setB] = useState(1);
  const [sign, setSign] = useState<1 | -1>(-1);
  const [d, setD] = useState<Lincom | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); setA(0); setB(1); setSign(-1); }, [props.e.id]);
  if (terms.length < 2) return null;
  const nameOf = (i: number) => termName(props.label(terms[i]?.key ?? ""), terms[i]?.tf ?? "none");
  const load = () => {
    if (a === b) { setError("choose two different variables"); return; }
    setBusy(true);
    setError(null);
    const id = props.e.id;
    const w = terms.map((_, i) => (i === a ? 1 : i === b ? sign : 0));
    api.lincom(id, w).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  const pick = (v: number, set: (i: number) => void, label: string) => (
    <select className="cj-tf" value={v} aria-label={label} onChange={(ev) => { set(Number(ev.target.value)); setD(null); setError(null); }}>
      {terms.map((t, i) => <option key={`${t.key}-${t.tf}-${i}`} value={i}>{termName(props.label(t.key), t.tf)}</option>)}
    </select>);
  // the label from the answer's own weights, so a late answer never shows under newer choices
  const first = d ? d.w.findIndex((v) => v === 1) : a;
  const second = d ? d.w.findIndex((v, i) => v !== 0 && i !== first) : b;
  const minus = (d ? d.w[second] : sign) === -1;
  const what = `${nameOf(first)} ${minus ? "−" : "+"} ${nameOf(second)}`;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions">
        {pick(a, setA, "First coefficient")}
        <select className="cj-tf" value={sign} aria-label="Difference or sum" onChange={(ev) => { setSign(Number(ev.target.value) as 1 | -1); setD(null); }}>
          <option value={-1}>minus</option><option value={1}>plus</option></select>
        {pick(b, setB, "Second coefficient")}
        <button type="button" className="btn btn-small" disabled={busy} onClick={load}>{busy ? "Computing…" : "Compare the coefficients"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <p className="note">{what} = {fn(d.est, 3)} (SE {fn(d.se, 3)}{d.lo != null && d.hi != null ? `; 95% CI ${fn(d.lo, 3)} to ${fn(d.hi, 3)}` : ""}){d.p != null
          ? `, ${d.model === "poisson" ? "z" : `t(${d.df})`} = ${fn(d.stat, 2)}, two-sided p ${fp(d.p)}` : heldAt(d, "p")
          ? `, ${d.model === "poisson" ? "z" : `t(${d.df})`} = ${fn(d.stat, 2)}, p withheld` : d.few ? ": too few residual degrees of freedom for a p-value" : ""}.
          Under the test’s own standard errors (Stata’s lincom); a small p says the two coefficients {minus ? "differ" : "do not cancel out"} in this
          sample. It means something only when both are on the same scale. Not logged and not counted in Benjamini–Hochberg: a comparison chosen after seeing the results is exploratory.</p>
      )}
    </>
  );
}

/** An OLS test by two-stage least squares, x instrumented by one or two variables (GET /api/analyses/{id}/iv). */
export function IvPart(props: { e: Entry; vars: Variables; label: (key: string) => string }) {
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  const s = props.e.spec;
  const used = new Set([s.y?.key, ...s.x.map((v) => v.key), ...s.c.map((v) => v.key)]);
  const pool = props.vars.variables.filter((v) => v.units.includes(s.unit) && !used.has(v.key) && v.key !== "composite" && !v.retired);
  const [x, setX] = useState(0);
  const [z1, setZ1] = useState("");
  const [z2, setZ2] = useState("");
  const [d, setD] = useState<Iv | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { asked.current++; setD(null); setError(null); setBusy(false); setX(0); setZ1(""); setZ2(""); }, [props.e.id]);
  if (s.model !== "ols" || pool.length === 0) return null;
  const reset = () => { asked.current++; setD(null); setError(null); setBusy(false); };
  const load = () => {
    const z = [z1, z2].filter((k, i, a) => k && a.indexOf(k) === i);
    if (!z.length) { setError("choose an instrument"); return; }
    setBusy(true);
    setError(null);
    const ask = ++asked.current;
    api.iv(props.e.id, x, z).then((r) => { if (ask === asked.current) setD(r); })
      .catch((err) => { if (ask === asked.current) setError((err as Error).message); }).finally(() => { if (ask === asked.current) setBusy(false); });
  };
  const zPick = (v: string, set: (k: string) => void, label: string, none: string) => (
    <select className="cj-tf" value={v} aria-label={label} disabled={busy} onChange={(ev) => { set(ev.target.value); reset(); }}>
      <option value="">{none}</option>
      {pool.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
    </select>);
  const weak = d !== null && d.first.F < 10;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions">
        <span>Instrument</span>
        <select className="cj-tf" value={x} aria-label="Instrumented variable" disabled={busy} onChange={(ev) => { setX(Number(ev.target.value)); reset(); }}>
          {s.x.map((t, i) => <option key={`${t.key}-${t.tf}-${i}`} value={i}>{termName(props.label(t.key), t.tf)}</option>)}
        </select>
        <span>with</span>{zPick(z1, setZ1, "Instrument", "choose a variable")}{zPick(z2, setZ2, "Second instrument", "(no second)")}
        <button type="button" className="btn btn-small" disabled={busy || !z1} onClick={load}>{busy ? "Fitting…" : "Two-stage least squares"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <>
          <div className="cj-table-wrap">
            <table className="cj-table">
              <thead><tr><th scope="col">Variable</th><th scope="col">OLS</th><th scope="col">2SLS</th><th scope="col">p</th></tr></thead>
              <tbody>{d.terms.map((t) => (
                <tr key={`${t.role}-${t.key}-${t.tf}`}><th scope="row">{termName(props.label(t.key), t.tf)}{t.endogenous ? " (instrumented)" : ""}</th>
                  <td className="num">{fn(t.b_ols, 3)} ({fn(t.se_ols, 3)})</td><td className="num">{fn(t.b, 3)} ({fn(t.se, 3)})</td>
                  <td className="num">{fp(t.p)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <p className="note">The test refitted by two-stage least squares (as Stata’s ivregress 2sls, small and R’s fixest):
            {" "}{termName(props.label(s.x[d.x]?.key ?? ""), s.x[d.x]?.tf ?? "none")} replaced by its prediction from {d.first.z.map((z) => `${props.label(z.key)} (${fn(z.b, 3)}, se ${fn(z.se, 3)})`).join(" and ")}
            {" "}and the test’s other variables{d.fe ? " and fixed effects" : ""}, on {count(d.n)} units{d.n !== d.n_test ? ` (the test had ${count(d.n_test)}; units missing an instrument are left out)` : ""}.
            Standard errors in parentheses {d.clustered ? "clustered" : d.se === "classical" ? "classical" : "robust"} as the test’s are{d.n !== d.n_test ? "; OLS refitted on the same units" : "; OLS’s are the test’s own"}.
            {" "}First stage: F({d.first.df1}, {d.first.df2}) = {fn(d.first.F, 2)}{weak ? ", under 10: the instruments are weak, and 2SLS is biased toward OLS with tests that reject too often" : ""}.
            {" "}Endogeneity test (the first-stage residual added to OLS): F = {fn(d.endog.F, 2)}, p {fp(d.endog.p)}; a small p says OLS and 2SLS differ by more than chance.
            {d.ar ? ` Anderson–Rubin test that the instrumented variable’s coefficient is 0, which holds however weak the instruments are: F(${d.ar.df1}, ${d.ar.df2}) = ${fn(d.ar.F, 2)}, p ${fp(d.ar.p)}${
              d.ar.kind === "interval" ? `; its 95% set ${fn(d.ar.lo, 3)} to ${fn(d.ar.hi, 3)}`
                : d.ar.kind === "outside" ? `; its 95% set every value below ${fn(d.ar.lo, 3)} and above ${fn(d.ar.hi, 3)} (the instrument is too weak to bound it)`
                  : d.ar.kind === "all" ? "; its 95% set is every value (the instrument is too weak to say anything)" : ""}.` : ""}
            {d.sargan ? ` Sargan’s test that the instruments agree: χ²(${d.sargan.df}) = ${fn(d.sargan.stat, 2)}, p ${fp(d.sargan.p)} (assumes homoskedastic errors).` : " With one instrument nothing tests whether it belongs outside the equation."}
            {" "}2SLS is consistent only if each instrument moves the outcome through the instrumented variable alone, which no statistic here can check. Not logged.</p>
        </>
      )}
    </>
  );
}

/** The test refitted with x times m: x's slope across m's range (GET /api/analyses/{id}/interaction). */
export function InteractionPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const terms = [...props.e.spec.x, ...props.e.spec.c];
  const [x, setX] = useState(0);
  const [m, setM] = useState(1);
  const [d, setD] = useState<Interaction | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setBusy(false); setX(0); setM(1); }, [props.e.id]);
  if (terms.length < 2) return null;
  const nameOf = (i: number) => termName(props.label(terms[i]?.key ?? ""), terms[i]?.tf ?? "none");
  const load = () => {
    if (x === m) { setError("choose two different variables"); return; }
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.interaction(id, x, m).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  const pick = (v: number, set: (i: number) => void, label: string, only?: number) => (
    <select className="cj-tf" value={v} aria-label={label} onChange={(ev) => { set(Number(ev.target.value)); setD(null); setError(null); }}>
      {terms.map((t, i) => (only === undefined || i < only) && <option key={`${t.key}-${t.tf}-${i}`} value={i}>{termName(props.label(t.key), t.tf)}</option>)}
    </select>);
  const stat = (t: Interaction["product"]) => (d?.model === "poisson" ? "z" : `t(${d?.df})`) + ` = ${fn(t.stat, 2)}`;
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions">
        <span>Slope of</span>{pick(x, setX, "Slope of", props.e.spec.x.length)}<span>across</span>{pick(m, setM, "Across")}
        <button type="button" className="btn btn-small" disabled={busy} onClick={load}>{busy ? "Computing…" : "Fit with their product"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <>
          <div className="cj-table-wrap">
            <table className="cj-table">
              <caption>Slope of {nameOf(d.x.i)}{d.model === "poisson" ? " (on the log mean)" : ""} where {nameOf(d.m.i)} is at</caption>
              <thead><tr><th scope="col">Percentile</th><th scope="col">Value</th><th scope="col">Slope</th><th scope="col">SE</th><th scope="col">95% CI</th><th scope="col">p</th></tr></thead>
              <tbody>{d.at.map((a) => (
                <tr key={a.q}><th scope="row">{Math.round(a.q * 100)}th</th><td className="num">{fn(a.m, 3)}</td><td className="num">{fn(a.est, 3)}</td>
                  <td className="num">{fn(a.se, 3)}</td><td className="num">{a.lo != null && a.hi != null ? `${fn(a.lo, 3)} to ${fn(a.hi, 3)}` : "—"}</td><td className="num">{fp(a.p)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <p className="note">The product’s coefficient is {fn(d.product.est, 4)} (SE {fn(d.product.se, 4)}{d.product.p != null ? `; ${stat(d.product)}, p ${fp(d.product.p)}` : heldAt(d, "product", "p") ? `; ${stat(d.product)}, p withheld` : d.few ? "; too few residual degrees of freedom for a p-value" : ""}).
            The test refitted with {nameOf(d.x.i)} × {nameOf(d.m.i)} added (Stata’s c.x##c.m, then margins, dydx() at()), under the
            test’s own standard errors. A small p for the product says the slope differs across {nameOf(d.m.i)} in this sample. Not logged
            and not counted in Benjamini–Hochberg: exploratory.</p>
        </>
      )}
    </>
  );
}

/** A joint Wald test that the chosen coefficients are all 0 (GET /api/analyses/{id}/joint; Stata's test). */
export function JointPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);
  shown.current = props.e.id;
  const terms = [...props.e.spec.x, ...props.e.spec.c];
  const nx = props.e.spec.x.length;
  const [on, setOn] = useState<boolean[]>(() => terms.map((_, i) => i < nx || nx < 2));
  const [d, setD] = useState<Joint | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setD(null); setError(null); setBusy(false); setOn(terms.map((_, i) => i < nx || nx < 2));
  }, [props.e.id]);
  if (terms.length < 2) return null;
  const nameOf = (i: number) => termName(props.label(terms[i]?.key ?? ""), terms[i]?.tf ?? "none");
  const pick = on.flatMap((v, i) => (v ? [i] : []));
  const load = () => {
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.joint(id, pick).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
  };
  return (
    <>
      <PRuleNote d={d} onShow={setD} />
      <div className="cj-actions" role="group" aria-label="Coefficients to test jointly">
        {terms.map((t, i) => (
          <label className="choice" key={`${t.key}-${t.tf}-${i}`}><input type="checkbox" checked={on[i] ?? false}
            onChange={(ev) => { const v = ev.target.checked; setOn((o) => o.map((x, j) => (j === i ? v : x))); setD(null); setError(null); }} /> {nameOf(i)}</label>
        ))}
        <button type="button" className="btn btn-small" disabled={busy || pick.length < 2} onClick={load}>{busy ? "Computing…" : "Test them jointly"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <p className="note">{d.pick.map(nameOf).join(", ")} all 0: {d.p != null
          ? `${d.model === "poisson" ? `χ²(${d.df[0]})` : `F(${d.df[0]}, ${d.df[1]})`} = ${fn(d.stat, 3)}, p ${fp(d.p)}`
          : heldAt(d, "p") ? `${d.model === "poisson" ? `χ²(${d.df[0]})` : `F(${d.df[0]}, ${d.df[1]})`} = ${fn(d.stat, 3)}, p withheld`
          : d.few ? "too few residual degrees of freedom for a p-value" : "undefined (their covariance is singular)"}.
          A joint Wald test under the test’s own standard errors (Stata’s test); a small p says at least one of them is
          not 0 in this sample, not which. Not logged and not counted in Benjamini–Hochberg: exploratory.</p>
      )}
    </>
  );
}

/** The average prediction across one regressor's range with a 95% band (GET /api/analyses/{id}/predictions?x=), on request. */
export function PredictionsPart(props: { e: Entry; label: (key: string) => string }) {
  const shown = useRef(props.e.id);                 // the test on screen: a late answer for another is dropped
  shown.current = props.e.id;
  const xs = props.e.spec.x;
  const [x, setX] = useState(0);
  const [d, setD] = useState<Predictions | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setD(null); setError(null); setX(0); setBusy(false); }, [props.e.id]);
  const load = (i: number) => {
    setX(i);
    setBusy(true);
    setError(null);
    const id = props.e.id;
    api.predictions(id, i).then((r) => { if (r.id === shown.current) setD(r); }).catch((err) => { if (id === shown.current) setError((err as Error).message); }).finally(() => { if (id === shown.current) setBusy(false); });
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
      <PRuleNote d={d} onShow={setD} />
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
function ResidualPlot(props: { r: Residuals }) {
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
        <svg width={W} height={H} role="img" aria-labelledby="cj-rvf-title cj-rvf-desc">
          <title id="cj-rvf-title">Residuals against fitted values</title>
          <desc id="cj-rvf-desc">{`${pts.length} points; fitted values from ${fn(x0)} to ${fn(x1)}, residuals between ${fn(Math.min(...ys))} and ${fn(Math.max(...ys))}. A residual is the observed outcome minus the fitted one.`}</desc>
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
function QQPlot(props: { qq: { theory: number[]; resid: number[]; n: number } }) {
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
        <svg width={W} height={H} role="img" aria-labelledby="cj-qq-title cj-qq-desc">
          <title id="cj-qq-title">Normal Q-Q plot of the standardised residuals</title>
          <desc id="cj-qq-desc">{`${count(q.length)} of ${count(props.qq.n)} residuals, sorted, against the quantiles of a normal distribution; ${count(out)} lie more than 1 from the line, where normal residuals would sit.`}</desc>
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

// --- the data at the test's unit ------------------------------------------------------------------

/** A link to the test's data at its unit (GET /api/analyses/{id}/data.csv); none for a stale test. */
export function DataDownload(props: { e: Entry }) {
  if (props.e.stale) return null;
  return (
    <a className="btn btn-small cj-data-csv" href={apiUrl(`/api/analyses/${props.e.id}/data.csv`)} download>
      <Download size={14} aria-hidden="true" /> Download the data (CSV)</a>
  );
}

// --- the same test at every unit ------------------------------------------------------------------

/** Kept while the page is open: a result card unmounts when another test is opened. */
const everyDone = new Map<TestId, EveryUnit>();

/** The test re-run at each unit as a background job (POST /api/analyses/{id}/every-unit), each run logged. */
export function EveryUnitSection(props: {
  e: Entry;
  vars: Variables;
  action?: CardAction;
  announce: (t: string) => void;
  onChanged: () => void;
  onOpen: (id: TestId) => void;
}) {
  const { e, vars } = props;
  const [result, setResult] = useState<EveryUnit | null>(everyDone.get(e.id) ?? null);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  // False once unmounted: pollJob stops asking and no state is set on a card no longer shown.
  const alive = useRef(true);
  useEffect(() => () => {
    alive.current = false;
  }, []);
  const busy = job !== null;
  const label = (k: string) => vars.variables.find((x) => x.key === k)?.label ?? k;
  const pois = e.spec.model === "poisson";

  async function run() {
    setError(null);
    try {
      const { job: id } = await api.everyUnit(e.id);
      props.announce(`Running test #${e.id} at every unit.`);
      const done = await pollJob(id, (j) => alive.current && setJob(j), () => !alive.current);
      if (!done) return;
      setJob(null);
      if (done.state === "failed") {
        setError(done.error ?? "the runs failed");
        return;
      }
      const r = done.result as EveryUnit;
      everyDone.set(e.id, r);
      setResult(r);
      const said = `Test #${e.id} at every unit: ${r.ids.length} re-run${r.ids.length === 1 ? "" : "s"} logged`;
      props.announce(`${said}.`);
      toast(said);
      props.onChanged();
    } catch (err) {
      setJob(null);
      setError((err as Error).message);
    }
  }
  useEffect(() => {
    if (fresh(props.action, "every") && !busy) void run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.action]);

  const xs = e.terms.filter((t) => t.role === "x");
  return (
    <section className="cj-every" aria-labelledby="cj-every-title">
      <h3 id="cj-every-title">The same test at every unit</h3>
      <p className="note">Runs this specification at each unit where its variables exist; each run is logged as a re-run of
        test #{e.id} and counted in the Benjamini–Hochberg family.</p>
      <div className="cj-run-head">
        <button type="button" className="btn btn-small cj-every-run" disabled={busy} onClick={() => void run()}>
          {busy ? "Running at every unit…" : result ? "Run at every unit again" : "Run at every unit"}</button>
        <span className="cj-run-state" role="status" aria-live="polite">
          {busy ? (job!.state === "queued" ? `queued${job!.ahead ? `, ${job!.ahead} ahead` : ""}` : `${job!.seconds ?? 0} s`) : ""}
        </span>
      </div>
      {busy && <div className="progress" aria-hidden="true" />}
      {error && <Failure text={capitalise(error)} />}
      {result && !busy && (
        <div className="cj-every-result">
          <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="The test at every unit">
            <table className="cj-table cj-every-table">
              <thead>
                <tr>
                  <th scope="col">Unit</th><th scope="col" className="num">n</th>
                  {xs.map((t) => <th key={`${t.key}-${t.tf}`} scope="col" className="num">{termName(label(t.key ?? ""), t.tf)}<br /><span className="muted">coef., headline p</span></th>)}
                  <th scope="col" className="num">{pois ? "Pseudo-R²" : "R²"}</th>
                  <th scope="col" className="num">Moran's I</th>
                </tr>
              </thead>
              <tbody>
                {result.rows.map((r, i) => (
                  <tr key={r.unit} className={r.as_tested ? "cj-as-tested" : undefined} style={{ "--i": i } as CSSProperties}>
                    <th scope="row">
                      {capitalise(r.name)}
                      {r.as_tested
                        ? <> <span className="tag tag-accent">as tested</span></>
                        : r.id !== null && <><br /><button type="button" className="link" onClick={() => props.onOpen(r.id!)}>
                          Open test #{r.id}</button></>}
                    </th>
                    {r.skipped || r.error ? (
                      <td colSpan={xs.length + 3} className="cj-skipped">{r.skipped ? `Skipped: ${r.skipped}` : `Not estimated: ${r.error}`}</td>
                    ) : (
                      <>
                        <td className="num">{count(r.n ?? 0)}</td>
                        {xs.map((t, j) => {
                          const tr = r.terms?.find((x) => x.key === t.key) ?? r.terms?.[j];
                          return <td key={j} className="num">{fn(tr?.b ?? null)}<br /><span className="muted">{r.few ? "no p" : `p ${fp(tr?.p ?? null)}`}</span></td>;
                        })}
                        <td className="num">{fn(r.fit ?? null)}</td>
                        <td className="num">{r.moran ? <>{fn(r.moran.I)}<br /><span className="muted">p {fp(r.moran.p)}</span></> : "—"}</td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="note cj-table-note">{result.note}</p>
        </div>
      )}
    </section>
  );
}
