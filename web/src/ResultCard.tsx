// One logged test as an offprint: first the plate (Plate.tsx: the hypothesis as it was stated before the run, the
// estimate, the inference ladder, "Read with care", the Next checks and the receipt), then "All checks" collapsed,
// grouped by question (layer 3), then the result in full (the Shrines viewer's cjResult, viewer_index.html
// 4935-5170) with the codebook's caveats, the same test at every unit apart under "New test", the generated Stata,
// R and Python, and running that code on this machine (src/anora/analysis/jobs.py) with its agreement with the
// result to 1e-6. Every figure is the server's; nothing is computed here but the largest of numbers already shown.
// Results are worded as associations.
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Check, Copy, Download } from "lucide-react";
import { api, codeUrl, pollJob, type Entry, type Job, type Lang, type Moran, type Num, type RunResult, type Term, type Tools, type TestId, type Variables } from "./api";
import { capitalise, count, plural } from "./format";
import type { KindsMap } from "./Crosswalk";
import { Failure } from "./Panels";
import { Correlations, DataDownload, DiagnosticsPart, DispersionPart, HuberPart, GammaPart, PpmlPart, WeightedPart, JackknifePart, TobitPart, ZeroInflatedPart, HurdlePart, SpatialLagPart, LogitPart, NegBinPart, DominancePart, RegimesPart, MixedPart, BoxCoxPart, ResidualCorrelogramPart, ResidualLisaPart, GwrPart, EveryUnitSection, InteractionPart, IvPart, JointPart, LincomPart, EquivalencePart, DfbetaPart, SplinePart, PredictivePart, ComparePart, QuantilePart, PredictionsPart, SensitivityPart, PermutationPart, WildBootPart, AvPlotPart, LmTestsPart, ResidualsSection, fresh as freshAction, type CardAction, type ResidualMap } from "./ResultExtras";
import { AllChecks, Plate, type CheckRow } from "./Plate";
import { toast } from "./Toasts";
import { ledgerApi } from "./ledger";
import { checkWhy, useChecks } from "./checks";

const LANGS: { lang: Lang; name: string }[] = [
  { lang: "stata", name: "Stata" },
  { lang: "r", name: "R" },
  { lang: "python", name: "Python" },
];

/** The languages in the person's order (GET /api/user's langs: R first for an R-using co-author), asked once a page. */
let langsOnce: Promise<typeof LANGS> | null = null;
function personLangs(): Promise<typeof LANGS> {
  langsOnce ??= api.user().then((u) => {
    const got = (u.langs ?? []).map((l) => LANGS.find((x) => x.lang === l)).filter((x) => x !== undefined);
    return got.length === LANGS.length ? got : LANGS;
  }, () => LANGS);
  return langsOnce;
}

/** A finite number from the log, else null (the log writes NaN and the infinities as text). */
export function num(v: Num | undefined): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

const minus = (s: string) => s.replace(/^-/, "−").replace(/e-/, "e−");

/** The viewer's fn: d decimals, or 2 in exponent form for very large or small values. */
export function fn(v: Num | undefined, d = 3): string {
  const x = num(v);
  if (x === null) return "—";
  return minus(Math.abs(x) >= 1e5 || (Math.abs(x) < 1e-3 && x !== 0) ? x.toExponential(2) : x.toFixed(d));
}

/** The viewer's fp: a p-value to 4 decimals, "< 0.0001" below that. */
export function fp(p: Num | undefined): string {
  const x = num(p);
  return x === null ? "—" : x < 0.0001 ? "< 0.0001" : x.toFixed(4);
}

/** A variable's name with its transform (the viewer's termName). */
export function termName(label: string, tf: string): string {
  return tf === "log1p" ? `log(1 + ${label})` : tf === "z" ? `z(${label})` : tf === "log1p_z" ? `z(log(1 + ${label}))` : label;
}

/** The expected sign in words, as the card states it. */
export function signText(sign: string | undefined): string {
  return sign === "+" ? "+ (positive)" : sign === "-" ? "− (negative)" : "none (exploratory)";
}

/** Expected and observed sign, as words. */
export function signVerdict(t: Term): { text: string; match: boolean | null } {
  const b = num(t.b);
  const obs = b === null ? "undefined" : b > 0 ? "+" : b < 0 ? "−" : "0";
  if (!t.sign || t.sign === "0") return { text: `no sign was predicted; the estimate is ${obs}`, match: null };
  const match = b !== null && Math.sign(b) === (t.sign === "+" ? 1 : -1);
  return { text: `expected ${t.sign === "+" ? "+" : "−"}; the estimate is ${obs}${match ? ", as expected" : ", the opposite"}`, match };
}

/** The viewer's moranText, in its words. */
function moranText(M: Moran | null): string {
  if (!M) return "Moran's I: no unit in the fit has a neighbour in the fit.";
  const p = num(M.p);
  if (p === null) return `Moran's I of the residuals = ${fn(M.I)}; ${M.w}. No test: too few units, or neighbours so many that I cannot vary.`;
  const how = M.method === "permutation"
    ? `two-sided permutation p = ${fp(p)} (the expected value is the permutation mean)`
    : `Cliff–Ord test for regression residuals (as spdep::lm.morantest), z = ${fn(M.z, 2)}, two-sided p = ${fp(p)}`;
  const head = `Moran's I of the residuals = ${fn(M.I)}, expected ${fn(M.EI)} without spatial pattern; ${how}; ${M.w}${M.iso ? `, ${M.iso} without a neighbour in the fit` : ""}.`;
  const I = num(M.I), EI = num(M.EI);
  if (p < 0.05 && I !== null && EI !== null && I > EI) {
    return `${head} Neighbouring units share what the model leaves unexplained, so standard errors that treat units as independent are too small; the Conley SEs allow for it within their cutoff.`;
  }
  if (p < 0.05) return `${head} Neighbours differ more than chance would make them (negative autocorrelation).`;
  return `${head} No clear spatial pattern in the residuals at this weighting. That does not make the independent-unit p-values safe: the test has little power against correlation at other scales, so the Conley p remains part of the headline.`;
}

/** One logged test as a card: the result from the log, then each check in ResultExtras, asked for on request. */
export default function ResultCard(props: {
  entry: Entry;
  vars: Variables;
  /** Distinct hypotheses in the Benjamini-Hochberg family (the whole log, hidden entries too). */
  m: number;
  /** Every logged test, to compare a coefficient with another's. */
  others?: Entry[];
  tools: Tools | null;
  /** Just run: its rows arrive in order. */
  fresh?: boolean;
  announce: (t: string) => void;
  onChanged: () => void;
  /** Open another logged test (a re-run at another unit). */
  onOpen: (id: TestId) => void;
  /** The test whose residuals are on the map, and drawing or removing them. */
  mapped: TestId | null;
  onMap: (r: ResidualMap | null) => void;
  /** Draw a layer of kinds on the map (residual clusters, a local coefficient). */
  onKinds?: (k: KindsMap) => void;
  action?: CardAction;
}) {
  const e = props.entry;
  const s = e.spec;
  const v = props.vars;
  const label = (k: string) => v.variables.find((x) => x.key === k)?.label ?? k;
  // the groupings that contain the test's unit, for the checks that work across them
  const groups = Object.entries(v.groups).filter(([, us]) => us.includes(e.unit)).map(([g]) => ({ key: g, plural: v.units.find((z) => z.key === g)?.plural ?? g }));
  const unit = v.units.find((u) => u.key === e.unit);
  const groupName = (g: string) => v.units.find((u) => u.key === g)?.name ?? g;
  const pois = s.model === "poisson";
  const ols = s.model === "ols";
  const cls = !pois && s.se === "classical";
  const cl = s.se.startsWith("cl_") ? s.se.slice(3) : null;
  const seLabel = cl ? `clustered by ${groupName(cl)}${e.G ? ` (${e.G} clusters)` : ""}` : pois ? "robust (sandwich)" : cls ? "classical" : "robust (HC1)";
  // line A's words for the logged SE: "clustered by province (4)" (PLAN_1_0 0.3)
  const seLine = cl ? `clustered by ${groupName(cl)}${e.G ? ` (${e.G})` : ""}` : seLabel;
  const names = e.names ?? [];
  const xs = (e.terms ?? []).map((t, j) => ({ t, j })).filter(({ t }) => t.role === "x");
  const art = useRef<HTMLElement>(null);
  const [allOpen, setAllOpen] = useState(false);

  /** A Next check: open "All checks", bring the check into view and ask it; a rerun only goes to the runs. */
  const next = (check: string) => {
    const go = (sel: string, ask: boolean) => window.requestAnimationFrame(() => {
      const el = art.current?.querySelector<HTMLElement>(sel);
      if (!el) return;
      // the sheet's body scrolls, not the sheet (scrollIntoView would move the sheet itself, leaving a gap under it)
      const body = el.closest<HTMLElement>(".sheet-body");
      if (body) body.scrollTo({ top: body.scrollTop + el.getBoundingClientRect().top - body.getBoundingClientRect().top - 8, behavior: "smooth" });
      else el.scrollIntoView({ block: "start", behavior: "smooth" });
      // Ask only a check not asked yet: its Part is then its run row alone. Once it has answered, the first button may
      // be the p rule's "Show anyway" (or a retry), which is the reader's to press, never the Next check's.
      const part = el.querySelector<HTMLElement>(".plate-check-part");
      const fresh = part?.childElementCount === 1 && part.firstElementChild?.matches(".cj-actions") ? part.firstElementChild : null;
      const b = (ask ? fresh : el)?.querySelector<HTMLButtonElement>("button:not([disabled])");
      b?.focus({ preventScroll: true });
      if (ask) b?.click();
    });
    if (check === "rerun" || check === "runs") return go(".cj-runs", false);
    if (check === "every") return go(".cj-every", false);
    setAllOpen(true);
    go(`[data-check="${check}"]`, true);
  };

  // Layer 3: every check in the registry (checks.tsx), by the question it asks; one that cannot apply says why before
  // any click. Each check's Part, by its key; a check the registry has and this page has no Part for says so.
  const reg = useChecks();
  const stale = e.stale ? "the data changed since this test ran; run it again first" : null;
  const parts: Record<string, ReactNode> = {
    dfbeta: <DfbetaPart e={e} label={label} unit={unit} onKinds={props.onKinds} announce={props.announce} />,
    jackknife: <JackknifePart e={e} label={label} />,
    "residual-lisa": <ResidualLisaPart e={e} unitPlural={unit?.plural ?? "units"} unit={unit} onKinds={props.onKinds} announce={props.announce} />,
    predictive: <PredictivePart e={e} groups={groups} />,
    lm: <LmTestsPart e={e} />,
    lag: <SpatialLagPart e={e} label={label} />,
    correlogram: <ResidualCorrelogramPart e={e} />,
    gwr: <GwrPart e={e} label={label} unitPlural={unit?.plural ?? "units"} unit={unit} onKinds={props.onKinds} announce={props.announce} />,
    regimes: <RegimesPart e={e} label={label} groups={groups} />,
    wildboot: <WildBootPart e={e} label={label} />,
    permutation: <PermutationPart e={e} label={label}
      groups={Object.entries(v.groups).filter(([, us]) => us.includes(e.unit)).map(([g]) => ({ key: g, name: v.units.find((z) => z.key === g)?.name ?? g }))} />,
    diagnostics: <DiagnosticsPart e={e} label={label} />,
    mixed: <MixedPart e={e} label={label} groups={groups} />,
    logit: <LogitPart e={e} label={label} />,
    ppml: <PpmlPart e={e} label={label} />,
    gamma: <GammaPart e={e} label={label} />,
    tobit: <TobitPart e={e} label={label} />,
    boxcox: <BoxCoxPart e={e} />,
    dispersion: <DispersionPart e={e} />,
    negbin: <NegBinPart e={e} label={label} />,
    zip: <ZeroInflatedPart e={e} label={label} />,
    hurdle: <HurdlePart e={e} label={label} />,
    predictions: <PredictionsPart e={e} label={label} />,
    spline: <SplinePart e={e} label={label} />,
    avplot: <AvPlotPart e={e} label={label} />,
    quantile: <QuantilePart e={e} label={label} />,
    interaction: <InteractionPart e={e} label={label} />,
    huber: <HuberPart e={e} label={label} />,
    sensitivity: <SensitivityPart e={e} label={label} />,
    dominance: <DominancePart e={e} label={label} />,
    iv: <IvPart e={e} vars={v} label={label} />,
    weighted: <WeightedPart e={e} vars={v} label={label} />,
    lincom: <LincomPart e={e} label={label} />,
    equivalence: <EquivalencePart e={e} label={label} />,
    compare: <ComparePart e={e} others={props.others ?? []} label={label} />,
    joint: <JointPart e={e} label={label} />,
  };
  const checks: CheckRow[] = (reg?.checks ?? []).map((c) => ({
    id: c.key, name: c.name, group: c.group, part: parts[c.key],
    why: stale ?? checkWhy(reg!, c, { ols, pois, cl }) ?? (parts[c.key] ? null : "this version of the page cannot show it"),
  }));
  // A check chosen in the command palette: asked once, as a Next check is, once "All checks" is there.
  useEffect(() => {
    const a = props.action;
    if (reg && a?.check && freshAction(a, "check")) next(a.check);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.action?.n, !!reg]);

  return (
    <article ref={art} className={`offprint plate-card${props.fresh ? " cj-fresh" : ""}`} aria-labelledby="cj-result-title">
      {e.cleared && <p className="note cj-hidden-note">Hidden in the log; still counted in the Benjamini–Hochberg family.</p>}

      <Plate e={e} vars={v} m={props.m} others={props.others ?? [e]} seLine={seLine} groupName={groupName} label={label}
        onNext={next} onNewTest={() => next("every")} onRuns={() => next("runs")} />

      {!e.error && reg && <AllChecks rows={checks} questions={reg.questions} open={allOpen} onToggle={setAllOpen} />}

      {e.error ? (
        <section aria-labelledby="cj-result-title">
          <h3 id="cj-result-title">The result in full</h3>
          <p className="note">The run is in the log as it is; a test that could not be estimated adds no hypothesis to the
            Benjamini–Hochberg family.</p>
        </section>
      ) : (
        <>
          <section aria-labelledby="cj-result-title">
            <h3 id="cj-result-title">The result in full</h3>
            <dl className="facts plate-facts">
              {s.c.length > 0 && <div><dt>Controls</dt><dd>{s.c.map((c) => termName(label(c.key), c.tf)).join("; ")}</dd></div>}
              {s.fe && <div><dt>Fixed effects</dt><dd>{groupName(s.fe)}</dd></div>}
              {pois && <div><dt>Exposure</dt><dd>{s.exposure ? label(s.exposure) : "none: the count mostly measures how many people live there"}</dd></div>}
              <div><dt>Standard errors</dt><dd>{seLabel}</dd></div>
            </dl>
            <ul className="cj-verdicts">
              {xs.map(({ t, j }) => {
                const g = signVerdict(t);
                return (
                  <li key={j}>
                    <span className="cj-term">{names[j]}</span>: coefficient {fn(t.b, 4)}{pois ? ` (log rate; rate ratio ${rateRatio(t)})` : ""}, {g.text}.
                    {e.few
                      ? ` No p-value: ${plural(e.n, unit?.name ?? "unit", unit?.plural)} leave ${e.n - e.k} residual degrees of freedom, fewer than ${v.min_df}. A test without a p joins no Benjamini–Hochberg family.`
                      : <> Headline p = {fp(t.pH)}; adjusted for the {plural(props.m, "distinct hypothesis", "distinct hypotheses")} in the log
                        (Benjamini–Hochberg): <b className="cj-bh">{fp(e.bh?.[j])}</b>.</>}
                  </li>
                );
              })}
            </ul>
            <ResultTable e={e} names={names} cls={cls} pois={pois} seLabel={seLabel} />
            <dl className="facts cj-sample">
              <div><dt>n</dt><dd className="num">{count(e.n)} {e.n === 1 ? unit?.name : unit?.plural}</dd></div>
              <div><dt>Missing a value, left out</dt><dd className="num">{count(e.nMiss)}</dd></div>
              <div><dt>Dropped where the model is undefined</dt><dd className="num">{count(e.nBad)}</dd></div>
              {s.fe && <div><dt>{capitalise(groupName(s.fe))} fixed effects</dt><dd className="num">{count(e.nFeG)} groups{e.nZeroFe ? `; ${count(e.nZeroFe)} ${unit?.plural} dropped in groups whose count is zero throughout` : ""}</dd></div>}
              {pois
                ? <div><dt>McFadden pseudo-R²</dt><dd className="num">{fn(e.pseudo)}</dd></div>
                : <><div><dt>R²; adjusted</dt><dd className="num">{fn(e.r2)}; {fn(e.adj)}</dd></div>
                  <div><dt>Residual df</dt><dd className="num">{e.df ?? "—"}{num(e.dfP) !== null ? `; t-tests on ${e.dfP} (clusters − 1)` : ""}</dd></div></>}
              {pois && <div><dt>Pearson dispersion</dt><dd className="num">{fn(e.disp, 2)}</dd></div>}
              {e.wald && <div><dt>Joint test of all slopes ({seLabel} Wald)</dt><dd className="num">
                {e.wald.kind === "F" ? `F(${e.wald.df1}, ${fn(e.wald.df2, 0)})` : `χ²(${e.wald.df1})`} = {fn(e.wald.stat, 2)}, p = {fp(e.wald.p)}</dd></div>}
            </dl>
            {num(e.kappa) !== null && num(e.kappa)! > 1e7 && <p className="note"><b>Close to collinear</b> (condition number {fn(e.kappa)}): the coefficients are unstable.</p>}
            <div className="cj-actions"><DataDownload e={e} /></div>
          </section>

          <Correlations e={e} />

          <Caveats e={e} unitPlural={unit?.plural ?? "units"} m={props.m} />

          <section aria-labelledby="cj-moran-title">
            <h3 id="cj-moran-title">Spatial check</h3>
            <p className="cj-text">{moranText(e.moran)}</p>
          </section>

          <Fragility e={e} names={names} cls={cls} unitName={unit?.name ?? "unit"} groupName={groupName} />

          {!e.stale && <>
            <ResidualsSection e={e} unitPlural={unit?.plural ?? "units"} mapped={props.mapped} onMap={props.onMap}
              action={props.action} announce={props.announce} />
            <section className="plate-newtest" aria-labelledby="plate-newtest-title">
              <h3 id="plate-newtest-title">New test <span className="muted">a new test: counts in BH</span></h3>
              <EveryUnitSection e={e} vars={v} action={props.action} announce={props.announce} onChanged={props.onChanged} onOpen={props.onOpen} />
            </section>
          </>}
        </>
      )}

      {!e.error && <CodeAndRuns e={e} tools={props.tools} announce={props.announce} onChanged={props.onChanged} />}
    </article>
  );
}

/** A Poisson coefficient as a rate ratio, exp(b), with its robust 95% interval exponentiated (Stata's poisson, irr). */
function rateRatio(t: Entry["terms"][number]): string {
  const b = num(t.b), lo = num(t.loR), hi = num(t.hiR);
  if (b === null) return "—";
  return `${fn(Math.exp(b), 3)}${lo !== null && hi !== null ? `, 95% CI ${fn(Math.exp(lo), 3)} to ${fn(Math.exp(hi), 3)}` : ""}`;
}

function ResultTable(props: { e: Entry; names: string[]; cls: boolean; pois: boolean; seLabel: string; children?: ReactNode }) {
  const { e, names, cls } = props;
  const cuts = e.cuts ?? [];
  const largest = (ps: Num[]) => {
    const xs = ps.map(num).filter((x): x is number => x !== null);
    return xs.length ? Math.max(...xs) : null;
  };
  return (
    <>
      <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="The estimates">
        <table className="cj-table">
          <caption className="visually-hidden">Estimates of test #{e.id}</caption>
          <thead>
            <tr>
              <th scope="col">Term</th>
              <th scope="col" className="num">Coef.{props.pois ? " (log rate)" : ""}</th>
              <th scope="col" className="num">SE</th>
              <th scope="col" className="num">95% CI</th>
              <th scope="col" className="num">p, {cls ? "classical" : "robust"}</th>
              <th scope="col" className="num">Conley p</th>
              <th scope="col" className="num">Placebo p</th>
              <th scope="col" className="num">Headline p</th>
              <th scope="col" className="num">BH-adjusted</th>
            </tr>
          </thead>
          <tbody>
            {e.terms.map((t, j) => {
              const lo = cls ? t.loC : t.loR, hi = cls ? t.hiC : t.hiR;
              const x = t.role === "x";
              const pk = largest(t.pK ?? []);
              return (
                <tr key={j} className={x ? "cj-x" : undefined} style={{ "--i": j } as CSSProperties}>
                  <th scope="row">{names[j]}{t.role === "c" ? <span className="muted"> control</span> : null}</th>
                  <td className="num">{fn(t.b, 4)}</td>
                  <td className="num">{fn(cls ? t.seC : t.seR, 4)}</td>
                  <td className="num">{num(lo) === null ? "—" : `${fn(lo)} to ${fn(hi)}`}</td>
                  <td className="num">{fp(cls ? t.pC : t.pR)}</td>
                  <td className="num">{fp(pk)}</td>
                  <td className="num">{x ? fp(t.placebo?.p) : ""}</td>
                  <td className="num">{x ? fp(t.pH) : ""}</td>
                  <td className="num">{x ? fp(e.bh?.[j]) : ""}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {props.children}
      <p className="note cj-table-note">SE and the 95% interval: {props.seLabel}. Conley p: the largest across the cutoffs
        ({cuts.map((c) => `${c} km`).join(", ")}; each below). Placebo p: {e.terms.find((t) => t.placebo)?.placebo?.R ?? "the"} draws
        per family of spatial noise as smooth as the variable. Headline p: the largest of the {props.seLabel} p, every Conley
        p and the placebo p. BH-adjusted: the headline p adjusted across every distinct hypothesis in the log.</p>
      <details className="cj-more">
        <summary>Conley standard errors at each cutoff</summary>
        <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="Conley standard errors">
          <table className="cj-table">
            <thead><tr><th scope="col">Term</th>{cuts.map((c) => <th key={c} scope="col" className="num">{c} km: SE, p</th>)}</tr></thead>
            <tbody>
              {e.terms.map((t, j) => (
                <tr key={j}><th scope="row">{names[j]}</th>{cuts.map((c, ci) => (
                  <td key={c} className="num">{fn(t.seK?.[ci], 4)}<br /><span className="muted">p {fp(t.pK?.[ci])}</span></td>
                ))}</tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="note">Bartlett kernel on distances between {e.unit === "hex" ? "hexagon centres" : "area-weighted centroids"},
          with the same small-sample factor as the robust SEs. — means the covariance was not positive definite at that cutoff.</p>
      </details>
    </>
  );
}

function Caveats(props: { e: Entry; unitPlural: string; m: number }) {
  const { e } = props;
  return (
    <section className="cj-caveats" aria-labelledby="cj-caveats-title">
      <h3 id="cj-caveats-title">Caveats</h3>
      {e.caveats.length ? (
        <ul className="plain-list">
          {e.caveats.map((c) => <li key={c.key}><span className="ref-label">{c.label} (codebook):</span> {c.caveat}</li>)}
        </ul>
      ) : <p className="note">The codebook records no caveat for these variables.</p>}
      <p className="note">These are associations among {props.unitPlural}, not among people: an association here does
        not show why the values go together. The Benjamini–Hochberg adjustment covers the {plural(props.m, "distinct hypothesis", "distinct hypotheses")} in
        the log{props.e.few ? " (this test, without a p, joins none)" : ""}, not the maps and tables looked at before the test, so it understates the search behind a test those
        prompted.</p>
    </section>
  );
}

function Fragility(props: { e: Entry; names: string[]; cls: boolean; unitName: string; groupName: (g: string) => string }) {
  const F = props.e.frag;
  if (!F) return null;
  const xs = props.e.terms.map((t, j) => ({ t, j })).filter(({ t }) => t.role === "x");
  const rows: { key: string; what: string; fit: { n: number; b: Num[]; p: Num[] } | null | undefined; skipped?: string }[] = [
    { key: "top", what: `The most influential ${props.unitName}: ${F.top.name}`, fit: F.top.fit },
  ];
  if (F.drop) {
    const d = F.drop;
    if (d.skipped) rows.push({ key: "drop", what: "The unit holding the largest share of the first explanatory variable", fit: null, skipped: d.skipped });
    else {
      const share = num(d.share ?? null);
      rows.push({
        key: "drop",
        what: `${d.name} (${props.groupName(d.level ?? "")}${share !== null ? `, ${(100 * share).toFixed(1)}% of the total` : ", named in anora.toml"}; ${d.nDrop} left out)`,
        fit: d.fit,
      });
    }
  }
  for (const o of F.lopo) rows.push({ key: `lopo-${o.id}`, what: `${o.name} (${o.nDrop})`, fit: o.fit });
  return (
    <section aria-labelledby="cj-frag-title">
      <h3 id="cj-frag-title">How much one place decides it</h3>
      <p className="note">Largest leverage: {F.lev.name}, {fn(F.lev.h)} (the average is {fn(F.lev.mean)}). Each row refits the same
        specification without the units named, keeping the transforms of the full fit; p is {props.cls ? "classical" : "robust"}.</p>
      <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="Refits without one place">
        <table className="cj-table cj-frag">
          <thead>
            <tr><th scope="col">Left out</th><th scope="col" className="num">n</th>
              {xs.map(({ j }) => <th key={j} scope="col" className="num">{props.names[j]}</th>)}</tr>
          </thead>
          <tbody>
            <tr><th scope="row">nothing (as fitted)</th><td className="num">{count(props.e.n)}</td>
              {xs.map(({ t, j }) => <td key={j} className="num">{fn(t.b)}<br /><span className="muted">p {fp(props.cls ? t.pC : t.pR)}</span></td>)}</tr>
            {rows.map((r) => (
              <tr key={r.key}>
                <th scope="row">{r.what}</th>
                {r.skipped
                  ? <td colSpan={xs.length + 1} className="cj-skipped">Skipped: {r.skipped}.</td>
                  : r.fit
                    ? <><td className="num">{count(r.fit.n)}</td>{xs.map(({ j }) => (
                      <td key={j} className="num">{fn(r.fit!.b[j])}<br /><span className="muted">p {fp(r.fit!.p[j])}</span></td>
                    ))}</>
                    : <td colSpan={xs.length + 1} className="muted">cannot be fitted without them</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

// --- the code, and running it here ------------------------------------------------------------------

/** The generated Stata, R and Python (GET /api/analyses/{id}/code/{lang}), with copy, download and runs. */
function CodeAndRuns(props: { e: Entry; tools: Tools | null; announce: (t: string) => void; onChanged: () => void }) {
  const { e } = props;
  const [lang, setLang] = useState<Lang>("stata");
  const [langs, setLangs] = useState<typeof LANGS | null>(null);     // null until the person's order is known
  const [code, setCode] = useState<Partial<Record<Lang, string>>>({});
  const [codeError, setCodeError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setCode({});
    setCodeError(null);
  }, [e.id]);
  useEffect(() => {
    let stop = false;
    void personLangs().then((ls) => {
      if (stop) return;
      setLangs(ls);
      setLang(ls[0]?.lang ?? "stata");
    });
    return () => {
      stop = true;
    };
  }, []);
  useEffect(() => {
    if (e.stale || !langs || code[lang] !== undefined) return;
    let stop = false;
    api.code(e.id, lang).then((t) => !stop && setCode((c) => ({ ...c, [lang]: t }))).catch((err) => !stop && setCodeError(String(err.message ?? err)));
    return () => {
      stop = true;
    };
  }, [e.id, lang, e.stale, code, langs]);

  const name = LANGS.find((l) => l.lang === lang)!.name;
  return (
    <>
      <section className="cj-code" aria-labelledby="cj-code-title">
        <h3 id="cj-code-title">The code for this test</h3>
        {e.stale ? (
          <p className="note">The data changed since this test was run, so its code would carry other data than the
            estimates it ends with. Run the test again for its code.</p>
        ) : (
          <>
            <p className="note">Complete and self-contained: the data is inside the code. It ends with Anora's estimates, to compare.</p>
            {/* Beside the code, never in it: the Stata and R comment is the viewer's, held by the goldens (PLAN_1_0 CONLEYNOTE). */}
            {(lang === "stata" || lang === "r") && (e.cuts ?? []).length > 0 && (
              <p className="note cj-conley-note">The comment on Conley standard errors names the centroid columns <code>cent_lat</code> and{" "}
                <code>cent_lon</code>, which the data in this code does not carry: they are in this level&rsquo;s unit data
                {e.unit === "hex" ? <> (for hexagons, its <code>lat</code> and <code>lon</code> columns)</> : null}, which
                &ldquo;Download the data (CSV)&rdquo; under &ldquo;The result in full&rdquo; writes.</p>
            )}
            <div className="cj-langs" role="group" aria-label="Language">
              {(langs ?? LANGS).map((l) => (
                <button key={l.lang} type="button" className="cj-view" aria-pressed={lang === l.lang}
                  onClick={() => {
                    setLang(l.lang);
                    setCopied(false);
                  }}>{l.name}</button>
              ))}
            </div>
            {codeError ? <Failure text={codeError} /> : (
              <pre className="cj-codeblock" tabIndex={0} aria-label={`${name} code`} aria-busy={code[lang] === undefined}><code>{code[lang] ?? `Writing the ${name} code…`}</code></pre>
            )}
            <div className="cj-actions">
              <button type="button" className="btn btn-small" disabled={code[lang] === undefined}
                onClick={() => {
                  navigator.clipboard?.writeText(code[lang] ?? "").then(() => {
                    setCopied(true);
                    window.setTimeout(() => setCopied(false), 1800);
                    props.announce(`The ${name} code is copied.`);
                  }, () => props.announce("The browser did not allow copying; select the code instead."));
                }}>{copied
                  ? <span key="done" className="cj-copied"><Check size={14} aria-hidden="true" /> Copied</span>
                  : <><Copy size={14} aria-hidden="true" /> Copy {name}</>}</button>
              <a className="btn btn-small" href={codeUrl(e.id, lang, true)} download>
                <Download size={14} aria-hidden="true" /> Download {name}</a>
            </div>
          </>
        )}
      </section>
      {!e.stale && <Runs e={e} langs={langs ?? LANGS} tools={props.tools} announce={props.announce} onChanged={props.onChanged} />}
    </>
  );
}

/** Running the code on this machine (POST /api/analyses/{id}/run/{lang}, a job) and its agreement with the log. */
function Runs(props: { e: Entry; langs: typeof LANGS; tools: Tools | null; announce: (t: string) => void; onChanged: () => void }) {
  const { e, tools } = props;
  const [jobs, setJobs] = useState<Partial<Record<Lang, Job>>>({});
  const [errors, setErrors] = useState<Partial<Record<Lang, string>>>({});
  // R's missing packages as asked again after an install (null: as /api/tools said), and the install's own state.
  const [rMissing, setRMissing] = useState<string[] | null>(null);
  const [install, setInstall] = useState<"ask" | "running" | null>(null);
  const alive = useRef(true);
  useEffect(() => () => {
    alive.current = false;
  }, []);

  const missing = (lang: Lang): string | null => {
    if (!tools) return null;
    if (lang === "stata" && !tools.stata.found) return `Stata not found: Anora looked for ${tools.stata.looked.join(", ")}.`;
    if (lang === "r" && !tools.r.found) return `Rscript not found: Anora looked for ${tools.r.looked.join(", ")}.`;
    if (lang === "r" && (rMissing ?? tools.r.missing)?.length) {   // as runlocal.r_refusal says it (PLAN_1_0 A13)
      const m = (rMissing ?? tools.r.missing)!, q = m.map((p) => JSON.stringify(p));
      return `R is missing ${m.join(", ")}. Anora installs nothing without your yes. To install ${m.length > 1 ? "them" : "it"} yourself, run in R: install.packages(${m.length > 1 ? `c(${q.join(", ")})` : q[0]})`;
    }
    if (lang === "python" && tools.python.missing.length) return `Python module(s) missing: ${tools.python.missing.join(", ")} (for ${tools.python.path}).`;
    return null;
  };

  /** After a yes: R installs the missing packages (only sandwich and lmtest), a line of the network ledger. */
  async function installR() {
    const m = rMissing ?? tools?.r.missing ?? [];
    setInstall("running");
    props.announce(`Installing ${m.join(", ")} in R.`);
    try {
      const got = await ledgerApi.installR(m);
      setRMissing(got.missing);
      props.announce(got.missing.length ? `R still lacks ${got.missing.join(", ")}.` : `R has ${m.join(", ")} now.`);
      if (got.missing.length) setErrors((x) => ({ ...x, r: `R did not install ${got.missing.join(", ")}:\n${got.log_tail}` }));
    } catch (err) {
      setErrors((x) => ({ ...x, r: (err as Error).message }));
    }
    setInstall(null);
  }

  async function run(lang: Lang, name: string) {
    setErrors((x) => ({ ...x, [lang]: undefined }));
    try {
      const { job } = await api.runCode(e.id, lang);
      props.announce(`Running test #${e.id} in ${name}.`);
      const done = await pollJob(job, (j) => alive.current && setJobs((x) => ({ ...x, [lang]: j })), () => !alive.current);
      if (!done) return;
      if (done.state === "failed") setErrors((x) => ({ ...x, [lang]: done.error ?? "the run failed" }));
      const r = done.result as RunResult | null;
      // A number near zero may agree only by the absolute floor (runlocal.agree): said so, as the run's line says it.
      const agrees = (r as (RunResult & { floor?: string[] }) | null)?.floor?.length ? "agrees to 1e-6, or 1e-12 absolute near zero" : "agrees to 1e-6";
      props.announce(r?.ok ? `${name} ${agrees}.` : `${name}: ${r?.error ?? "the estimates differ"}.`);
      toast(r?.ok ? `Test #${e.id}: ${name} ${agrees}` : `Test #${e.id}: ${name} ${r?.error ? "did not finish" : "differs"}`, !!r?.ok);
      setJobs((x) => ({ ...x, [lang]: undefined }));
      props.onChanged();
    } catch (err) {
      setErrors((x) => ({ ...x, [lang]: (err as Error).message }));
    }
  }

  return (
    <section className="cj-runs" aria-labelledby="cj-runs-title">
      <h3 id="cj-runs-title">Run it on this computer</h3>
      <p className="note">Runs the code above in Stata, R or Python here, in the background, one run at a time, with a
        limit of {tools?.timeout ?? 300} s, and compares every named coefficient and standard error with this result.</p>
      {props.langs.map(({ lang, name }) => {
        const j = jobs[lang];
        const busy = j && (j.state === "queued" || j.state === "running");
        const why = missing(lang);
        const res = e.runs[lang];
        return (
          <div key={lang} className="cj-run">
            <div className="cj-run-head">
              <button type="button" className="btn btn-small" disabled={!!busy || !!why} onClick={() => void run(lang, name)}>
                {busy ? `Running in ${name}…` : `Run in ${name}`}</button>
              <span className="cj-run-state" role="status" aria-live="polite">
                {busy ? (j!.state === "queued" ? `queued${j!.ahead ? `, ${j!.ahead} ahead` : ""}` : `${j!.seconds ?? 0} s`) : ""}
              </span>
            </div>
            {busy && <div className="progress" aria-hidden="true" />}
            {why && <p className="note">{why}</p>}
            {lang === "r" && why && (rMissing ?? tools?.r.missing)?.length ? (install === "ask" ? (
              <div className="cj-ask" role="alert">
                <p>R will download {(rMissing ?? tools!.r.missing)!.join(" and ")} from its package repository (CRAN, unless
                  R is set to another) and install them for your user. The install is listed in Settings, Network.</p>
                <div className="cj-actions">
                  <button type="button" className="btn btn-small btn-primary" onClick={() => void installR()}>Yes, install them</button>
                  <button type="button" className="btn btn-small" onClick={() => setInstall(null)}>No</button>
                </div>
              </div>
            ) : (
              <button type="button" className="btn btn-small" disabled={install === "running"} onClick={() => setInstall("ask")}>
                {install === "running" ? "Installing in R…" : `Install ${(rMissing ?? tools!.r.missing)!.join(", ")} in R…`}</button>
            )) : null}
            {errors[lang] && <Failure text={capitalise(errors[lang]!)} />}
            {res && !busy && <RunTable r={res} name={name} />}
          </div>
        );
      })}
    </section>
  );
}

function RunTable(props: { r: RunResult; name: string }) {
  const { r } = props;
  if (r.error) {
    return (
      <div className="cj-run-result">
        <p className="error">{props.name} did not finish: {r.error}</p>
        {r.log_tail && <details><summary>The end of its output</summary><pre className="cj-codeblock" tabIndex={0}><code>{r.log_tail}</code></pre></details>}
      </div>
    );
  }
  const rel = (x: Num) => (num(x) === null ? "missing" : num(x)!.toExponential(1).replace("e-", "e−"));
  // Numbers that agreed only by the server's absolute floor (runlocal.agree: a value near zero), named as it names them.
  const floor = (r as RunResult & { floor?: string[] }).floor ?? [];
  const floorText = floor.length ? `${floor.join(", ")} agree${floor.length === 1 ? "s" : ""} within 1e−12 absolute; ` : "";
  return (
    <div className="cj-run-result">
      <p className={r.ok ? "cj-agrees" : "error"}>
        {r.ok && <Check size={15} aria-hidden="true" style={{ alignSelf: "center", flex: "none" }} />}
        {r.ok
          ? `${props.name} agrees to ${r.tolerance.toExponential(0)} (largest relative difference ${rel(r.worst ?? null)}; ${floorText}N = ${r.n}; ${r.seconds} s).`
          : `${props.name} differs: ${(r.problems ?? []).join("; ")}.`}
      </p>
      <div className="cj-table-wrap" tabIndex={0} role="region" aria-label={`${props.name} against this result`}>
        <table className="cj-table">
          <thead><tr><th scope="col">Term</th><th scope="col" className="num">Coef., {props.name}</th>
            <th scope="col" className="num">Relative difference: coef.</th><th scope="col" className="num">SE</th></tr></thead>
          <tbody>
            {(r.terms ?? []).map((t) => (
              <tr key={t.name}><th scope="row">{t.label}</th><td className="num">{fn(t.got_b, 6)}</td>
                <td className="num">{rel(t.rel_b)}</td><td className="num">{rel(t.rel_se)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">Run {r.ran.replace("T", " ").replace("Z", " UTC")} with {typeof r.program === "string" || !r.program ? r.program ?? props.name
        : [r.program.name, r.program.edition, r.program.version].filter(Boolean).join(" ")}.</p>
    </div>
  );
}
