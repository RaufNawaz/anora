// A result card's spatial checks: the residuals drawn and mapped, the LM tests, a spatial lag or error refit, the
// residuals' correlogram and local Moran's I, and a geographically weighted regression.
import { useEffect, useState } from "react";
import { Download, Map as MapIcon } from "lucide-react";
import { api, type CjUnit, type Gwr, type SpatialLag, type Lisa, type ResidualCorrelogram, type Entry, type LmTests, type Residuals, type TestId } from "../api";
import { capitalise, count, csvCell, fn, fp, termName } from "../format";
import { saveCsv } from "../figure";
import type { ResidualMap } from "../Maps";
import type { KindsMap } from "../Crosswalk";
import { CorrelogramTable, LISA_ROWS, MoranPlot, lisaKinds } from "../Explore";
import { Failure, useRequest } from "../Panels";
import { fresh, type CardAction } from "./extras";
import { ResidualPlot } from "./plots";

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
      props.onMap({ id: e.id, level: res.level, ids: res.ids, std: res.std });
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
  const { d, busy, error, run } = useRequest<LmTests>(props.e.id);
  const load = () => run(() => api.lmTests(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "LM tests for a spatial lag or error"}</button></div>;
  return (
    <>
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

/** An OLS test as a geographically weighted regression (GET /api/analyses/{id}/gwr; PySAL's mgwr), on request. */
export function GwrPart(props: { e: Entry; label: (key: string) => string; unitPlural: string; unit?: CjUnit;
  onKinds?: (k: KindsMap) => void; announce: (t: string) => void }) {
  const { d, busy, error, run } = useRequest<Gwr>(props.e.id);
  const load = () => run(() => api.gwr(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting… (up to 10 seconds)" : "Geographically weighted regression"}</button></div>;
  const name = (t: Gwr["terms"][number]) => (t.role === "const" ? "Intercept" : termName(props.label(t.key), t.tf));
  const save = () => {
    const head = ["id", "name", ...d.terms.flatMap((t) => [`b ${name(t)}`, `se ${name(t)}`])].map(csvCell).join(",");
    const lines = d.rows.map((r) => [r.id, r.name, ...r.b.flatMap((b, j) => [b, r.se[j]])].map((v) => csvCell(String(v))).join(","));
    saveCsv(`gwr-${d.id}-${d.unit}.csv`, [head, ...lines]);
  };
  return (
    <>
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
  const { d, busy, error, run } = useRequest<Lisa & { id: TestId; model: string }>(props.e.id);
  const load = () => run(() => api.residualLisa(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "Where the residuals cluster (local Moran’s I)"}</button></div>;
  const sig = d.rows.filter((r) => r.cluster !== "ns" && r.cluster !== "isolate");
  return (
    <>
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
  const { d, busy, error, run } = useRequest<ResidualCorrelogram>(props.e.id);
  const load = () => run(() => api.residualCorrelogram(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "Residuals’ Moran’s I up to each Conley cutoff"}</button></div>;
  return (
    <>
      <CorrelogramTable rows={d.rows} head="Moran’s I of the residuals" />
      <p className="note">{d.model === "poisson" ? "Pearson residuals" : "Residuals"} of the test's {count(d.n)} units, pairs in each band
        weighted alike, {count(d.perms)} permutations (seed {d.seed}). Where Moran's I falls to about −1/(n − 1), the
        residuals' dependence has run out: Conley cutoffs beyond that add little, ones short of it allow for too little.
        Permuting residuals ignores that they are fitted, so read the p loosely.</p>
    </>
  );
}

/** A total or its part with its delta-method standard error, or — when there is none (over 3,000 units). */
const withSe = (v: number | null, se: number | null) => v === null ? "—" : `${fn(v, 3)} (${fn(se, 3)})`;

export function SpatialLagPart(props: { e: Entry; label: (key: string) => string }) {
  const [method, setMethod] = useState<"gm" | "ml">("gm");
  const { d, busy, error, run, reset } = useRequest<SpatialLag>(props.e.id);
  const load = () => run(() => api.lag(props.e.id, method));
  const pick = (
    <div className="cj-actions">
      <select className="cj-tf" value={method} aria-label="Estimated by" disabled={busy}
        onChange={(ev) => { setMethod(ev.target.value as "gm" | "ml"); reset(); }}>
        <option value="gm">By GMM (spreg’s GM_Lag and GM_Error)</option>
        <option value="ml">By maximum likelihood (GeoDa’s, spreg’s ML_Lag and ML_Error)</option>
      </select>
      <button type="button" className="btn btn-small" disabled={busy} onClick={load}>
        {busy ? "Fitting…" : "Refit as spatial lag and error models"}</button>
      {d && <a className="btn btn-small" href={`/api/analyses/${props.e.id}/lag-code?method=${method}&download=1`} download>
        Download as a PySAL spreg script</a>}
    </div>);
  if (error) return <>{pick}<Failure text={capitalise(error)} onRetry={load} /></>;
  if (!d) return pick;
  const err = "lam" in d.spatial_error ? d.spatial_error : null;
  const ml = d.method === "ml";
  return (
    <>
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
