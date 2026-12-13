// A result card's coefficients tested further (sums and differences, equivalence, against another test, jointly, an
// interaction, instruments), each unit's influence, the fit out of sample, and how strong an omitted variable would have to be.
import { useEffect, useState } from "react";
import { Map as MapIcon } from "lucide-react";
import { api, type CjUnit, type Interaction, type Iv, type Joint, type Lincom, type Equivalence, type Dfbeta, type Predictive, type Compare, type Entry, type Sensitivity, type TestId, type Variables } from "../api";
import { capitalise, count, fn, fp, termName } from "../format";
import type { KindsMap } from "../Crosswalk";
import { Failure, useRequest } from "../Panels";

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

/** An OLS test's fit out of sample (GET /api/analyses/{id}/predictive): leave one out, leave each group out. */
export function PredictivePart(props: { e: Entry; groups: { key: string; plural: string }[] }) {
  const [group, setGroup] = useState(props.groups[0]?.key ?? "");
  const { d, busy, error, run, reset } = useRequest<Predictive>(props.e.id);
  const g = props.groups.some((z) => z.key === group) ? group : props.groups[0]?.key ?? "";
  const load = () => run(() => api.predictive(props.e.id, g));
  const r2 = (v: number | null | undefined) => (v == null ? "—" : fn(v, 3));
  const xs = props.e.spec.x.length > 1 ? "the explanatory variables" : "the explanatory variable";
  return (
    <>
      <div className="cj-actions">
        {props.groups.length > 0 && (
          <select className="cj-tf" value={g} aria-label="Hold out each" disabled={busy}
            onChange={(ev) => { setGroup(ev.target.value); reset(); }}>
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
  const s = props.e.spec;
  const [x, setX] = useState(0);
  const { d, busy, error, run, reset } = useRequest<Dfbeta>(props.e.id);
  useEffect(() => { setX(0); }, [props.e.id]);
  const load = () => run(() => api.dfbeta(props.e.id, x));
  const name = d ? termName(props.label(d.key), d.tf) : "";
  return (
    <>
      <div className="cj-actions">
        {s.x.length > 1 && (
          <select className="cj-tf" value={x} aria-label="Coefficient" disabled={busy}
            onChange={(ev) => { setX(Number(ev.target.value)); reset(); }}>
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

const pct = (v: number | null) => (v === null ? "—" : `${(100 * v).toFixed(1)}%`);

/** How strong an omitted variable would have to be (GET /api/analyses/{id}/sensitivity; Cinelli and Hazlett 2020). */
export function SensitivityPart(props: { e: Entry; label: (key: string) => string }) {
  const { d, busy, error, run } = useRequest<Sensitivity>(props.e.id);
  const load = () => run(() => api.sensitivity(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "How strong would an omitted variable have to be?"}</button></div>;
  return (
    <>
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

/** One coefficient in this test and another (a robustness specification), compared formally (GET /api/analyses/{id}/compare). */
export function ComparePart(props: { e: Entry; others: Entry[]; label: (key: string) => string }) {
  const s = props.e.spec;
  const [x, setX] = useState(0);
  const [other, setOther] = useState<TestId | "">("");
  const [std, setStd] = useState(0.1);
  const { d, busy, error, run, reset } = useRequest<Compare>(props.e.id);
  useEffect(() => { setX(0); setOther(""); }, [props.e.id]);
  const sameComposite = (o: Entry) => JSON.stringify(o.spec.composite ?? null) === JSON.stringify(s.composite ?? null);
  const fitsFor = (w: (typeof s.x)[number] | undefined) => props.others.filter((o) => o.id !== props.e.id && !o.error && o.unit === props.e.unit
    && o.spec.model === s.model && o.spec.y?.key === s.y?.key && o.spec.y?.tf === s.y?.tf && w != null
    && (s.y?.key !== "composite" && w.key !== "composite" || sameComposite(o))
    && [...o.spec.x, ...o.spec.c].some((t) => t.key === w.key && t.tf === w.tf));
  const fits = fitsFor(s.x[x]);
  const pick = fits.some((o) => o.id === other) ? other : fits[0]?.id ?? "";
  if (!s.x.some((w) => fitsFor(w).length)) return null;      // no coefficient of this test is in another test
  const load = () => {
    if (pick === "") return;
    run(() => api.compare(props.e.id, pick, x, std));
  };
  const pois = s.model === "poisson";
  const name = d ? termName(props.label(d.key), d.tf) : "";
  return (
    <>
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

/** Two one-sided tests that a coefficient is too small to matter (GET /api/analyses/{id}/equivalence; TOST). */
export function EquivalencePart(props: { e: Entry; label: (key: string) => string }) {
  const s = props.e.spec;
  const [x, setX] = useState(0);
  const [std, setStd] = useState(0.1);
  const { d, busy, error, run, reset } = useRequest<Equivalence>(props.e.id);
  useEffect(() => { setX(0); setStd(0.1); }, [props.e.id]);
  const load = () => run(() => api.equivalence(props.e.id, x, std));
  const pois = s.model === "poisson";
  const name = d ? termName(props.label(d.key), d.tf) : "";
  const inside = d?.p != null && d.p < 0.05;
  return (
    <>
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
          {d.p == null ? " no p: too few degrees of freedom." : ` the equivalence p is the larger, ${fp(d.p)}. 90% interval ${fn(d.lo, 3)} to ${fn(d.hi, 3)}${inside
            ? ", inside the bounds: an association this large or larger is rejected at 5%."
            : ", not inside the bounds: the data do not rule out an association this large."}`}
          {" "}The bounds are a choice, best made before seeing the result. Not logged.</p>
      )}
    </>
  );
}

/** A sum or difference of two coefficients with its test (GET /api/analyses/{id}/lincom?w=), on request. */
export function LincomPart(props: { e: Entry; label: (key: string) => string }) {
  const terms = [...props.e.spec.x, ...props.e.spec.c];
  const [a, setA] = useState(0);
  const [b, setB] = useState(1);
  const [sign, setSign] = useState<1 | -1>(-1);
  const { d, busy, error, setError, run, reset } = useRequest<Lincom>(props.e.id);
  useEffect(() => { setA(0); setB(1); setSign(-1); }, [props.e.id]);
  if (terms.length < 2) return null;
  const nameOf = (i: number) => termName(props.label(terms[i]?.key ?? ""), terms[i]?.tf ?? "none");
  const load = () => {
    if (a === b) { setError("choose two different variables"); return; }
    const w = terms.map((_, i) => (i === a ? 1 : i === b ? sign : 0));
    run(() => api.lincom(props.e.id, w));
  };
  const pick = (v: number, set: (i: number) => void, label: string) => (
    <select className="cj-tf" value={v} aria-label={label} disabled={busy} onChange={(ev) => { set(Number(ev.target.value)); reset(); }}>
      {terms.map((t, i) => <option key={`${t.key}-${t.tf}-${i}`} value={i}>{termName(props.label(t.key), t.tf)}</option>)}
    </select>);
  // the label from the answer's own weights, so a late answer never shows under newer choices
  const first = d ? d.w.findIndex((v) => v === 1) : a;
  const second = d ? d.w.findIndex((v, i) => v !== 0 && i !== first) : b;
  const minus = (d ? d.w[second] : sign) === -1;
  const what = `${nameOf(first)} ${minus ? "−" : "+"} ${nameOf(second)}`;
  return (
    <>
      <div className="cj-actions">
        {pick(a, setA, "First coefficient")}
        <select className="cj-tf" value={sign} aria-label="Difference or sum" disabled={busy} onChange={(ev) => { setSign(Number(ev.target.value) as 1 | -1); reset(); }}>
          <option value={-1}>minus</option><option value={1}>plus</option></select>
        {pick(b, setB, "Second coefficient")}
        <button type="button" className="btn btn-small" disabled={busy} onClick={load}>{busy ? "Computing…" : "Compare the coefficients"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <p className="note">{what} = {fn(d.est, 3)} (SE {fn(d.se, 3)}{d.lo != null && d.hi != null ? `; 95% CI ${fn(d.lo, 3)} to ${fn(d.hi, 3)}` : ""}){d.p != null
          ? `, ${d.model === "poisson" ? "z" : `t(${d.df})`} = ${fn(d.stat, 2)}, two-sided p ${fp(d.p)}` : d.few ? ": too few residual degrees of freedom for a p-value" : ""}.
          Under the test’s own standard errors (Stata’s lincom); a small p says the two coefficients {minus ? "differ" : "do not cancel out"} in this
          sample. It means something only when both are on the same scale. Not logged and not counted in Benjamini–Hochberg: a comparison chosen after seeing the results is exploratory.</p>
      )}
    </>
  );
}

/** An OLS test by two-stage least squares, x instrumented by one or two variables (GET /api/analyses/{id}/iv). */
export function IvPart(props: { e: Entry; vars: Variables; label: (key: string) => string }) {
  const s = props.e.spec;
  const used = new Set([s.y?.key, ...s.x.map((v) => v.key), ...s.c.map((v) => v.key)]);
  const pool = props.vars.variables.filter((v) => v.units.includes(s.unit) && !used.has(v.key) && v.key !== "composite");
  const [x, setX] = useState(0);
  const [z1, setZ1] = useState("");
  const [z2, setZ2] = useState("");
  const { d, busy, error, setError, run, reset } = useRequest<Iv>(props.e.id);
  useEffect(() => { setX(0); setZ1(""); setZ2(""); }, [props.e.id]);
  if (s.model !== "ols" || pool.length === 0) return null;
  const load = () => {
    const z = [z1, z2].filter((k, i, a) => k && a.indexOf(k) === i);
    if (!z.length) { setError("choose an instrument"); return; }
    run(() => api.iv(props.e.id, x, z));
  };
  const zPick = (v: string, set: (k: string) => void, label: string, none: string) => (
    <select className="cj-tf" value={v} aria-label={label} disabled={busy} onChange={(ev) => { set(ev.target.value); reset(); }}>
      <option value="">{none}</option>
      {pool.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
    </select>);
  const weak = d !== null && d.first.F < 10;
  return (
    <>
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
  const terms = [...props.e.spec.x, ...props.e.spec.c];
  const [x, setX] = useState(0);
  const [m, setM] = useState(1);
  const { d, busy, error, setError, run, reset } = useRequest<Interaction>(props.e.id);
  useEffect(() => { setX(0); setM(1); }, [props.e.id]);
  if (terms.length < 2) return null;
  const nameOf = (i: number) => termName(props.label(terms[i]?.key ?? ""), terms[i]?.tf ?? "none");
  const load = () => {
    if (x === m) { setError("choose two different variables"); return; }
    run(() => api.interaction(props.e.id, x, m));
  };
  const pick = (v: number, set: (i: number) => void, label: string, only?: number) => (
    <select className="cj-tf" value={v} aria-label={label} disabled={busy} onChange={(ev) => { set(Number(ev.target.value)); reset(); }}>
      {terms.map((t, i) => (only === undefined || i < only) && <option key={`${t.key}-${t.tf}-${i}`} value={i}>{termName(props.label(t.key), t.tf)}</option>)}
    </select>);
  const stat = (t: Interaction["product"]) => (d?.model === "poisson" ? "z" : `t(${d?.df})`) + ` = ${fn(t.stat, 2)}`;
  return (
    <>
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
          <p className="note">The product’s coefficient is {fn(d.product.est, 4)} (SE {fn(d.product.se, 4)}{d.product.p != null ? `; ${stat(d.product)}, p ${fp(d.product.p)}` : d.few ? "; too few residual degrees of freedom for a p-value" : ""}).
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
  const terms = [...props.e.spec.x, ...props.e.spec.c];
  const nx = props.e.spec.x.length;
  const [on, setOn] = useState<boolean[]>(() => terms.map((_, i) => i < nx || nx < 2));
  const { d, busy, error, run, reset } = useRequest<Joint>(props.e.id);
  useEffect(() => {
    setOn(terms.map((_, i) => i < nx || nx < 2));
  }, [props.e.id]);
  if (terms.length < 2) return null;
  const nameOf = (i: number) => termName(props.label(terms[i]?.key ?? ""), terms[i]?.tf ?? "none");
  const pick = on.flatMap((v, i) => (v ? [i] : []));
  const load = () => run(() => api.joint(props.e.id, pick));
  return (
    <>
      <div className="cj-actions" role="group" aria-label="Coefficients to test jointly">
        {terms.map((t, i) => (
          <label className="choice" key={`${t.key}-${t.tf}-${i}`}><input type="checkbox" checked={on[i] ?? false} disabled={busy}
            onChange={(ev) => { const v = ev.target.checked; setOn((o) => o.map((x, j) => (j === i ? v : x))); reset(); }} /> {nameOf(i)}</label>
        ))}
        <button type="button" className="btn btn-small" disabled={busy || pick.length < 2} onClick={load}>{busy ? "Computing…" : "Test them jointly"}</button>
      </div>
      {error && <Failure text={capitalise(error)} onRetry={load} />}
      {d && !error && (
        <p className="note">{d.pick.map(nameOf).join(", ")} all 0: {d.p != null
          ? `${d.model === "poisson" ? `χ²(${d.df[0]})` : `F(${d.df[0]}, ${d.df[1]})`} = ${fn(d.stat, 3)}, p ${fp(d.p)}`
          : d.few ? "too few residual degrees of freedom for a p-value" : "undefined (their covariance is singular)"}.
          A joint Wald test under the test’s own standard errors (Stata’s test); a small p says at least one of them is
          not 0 in this sample, not which. Not logged and not counted in Benjamini–Hochberg: exploratory.</p>
      )}
    </>
  );
}
