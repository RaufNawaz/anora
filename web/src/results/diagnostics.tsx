// A result card's specification checks that keep the model: OLS diagnostics, Poisson overdispersion, jackknife,
// wild bootstrap and permutation p, each variable's share of R², and Box-Cox.
import { useEffect, useState } from "react";
import { api, type Diagnostics, type Dispersion, type Dominance, type Jackknife, type InfoCriteria, type Permutation, type BoxCox, type Entry, type WildBoot, type Num } from "../api";
import { capitalise, count, fn, fp, termName } from "../format";
import { Failure, useRequest } from "../Panels";
import { QQPlot } from "./plots";

/** Each variable's Shapley share of an OLS test's R² (GET /api/analyses/{id}/dominance), on request. */
export function DominancePart(props: { e: Entry; label: (key: string) => string }) {
  const { d, busy, error, run } = useRequest<Dominance>(props.e.id);
  const load = () => run(() => api.dominance(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "Each variable’s share of R²"}</button></div>;
  return (
    <>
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

/** Overdispersion checks of a Poisson test (GET /api/analyses/{id}/dispersion), on request. */
export function DispersionPart(props: { e: Entry }) {
  const { d, busy, error, run } = useRequest<Dispersion>(props.e.id);
  const load = () => run(() => api.dispersion(props.e.id));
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

/** An OLS test's jackknife standard errors (GET /api/analyses/{id}/jackknife; summclust's CV3, or HC3). */
export function JackknifePart(props: { e: Entry; label: (key: string) => string }) {
  const { d, busy, error, run } = useRequest<Jackknife>(props.e.id);
  const load = () => run(() => api.jackknife(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Refitting…" : "Jackknife standard errors (leave one out)"}</button></div>;
  const cv3 = d.kind === "CV3";
  const cr2 = d.terms.some((t) => t.se_cr2 !== undefined);
  return (
    <>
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

/** VIFs, Breusch-Pagan, White, Jarque-Bera, RESET and a Q-Q plot of an OLS test (GET /api/analyses/{id}/diagnostics), on request. */
export function DiagnosticsPart(props: { e: Entry; label: (key: string) => string }) {
  const { d, busy, error, run } = useRequest<Diagnostics>(props.e.id);
  const load = () => run(() => api.diagnostics(props.e.id));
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

/** The wild cluster bootstrap p of each explanatory variable of a clustered OLS test (GET /api/analyses/{id}/wildboot). */
export function WildBootPart(props: { e: Entry; label: (key: string) => string }) {
  const { d, busy, error, run } = useRequest<WildBoot[]>(props.e.id);
  const load = () => run(() => Promise.all(props.e.spec.x.map((_, i) => api.wildboot(props.e.id, i))));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Bootstrapping…" : "Wild cluster bootstrap p (for few clusters)"}</button></div>;
  const first = d[0];
  return (
    <>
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
  const [within, setWithin] = useState<string>("");
  const { d, busy, error, run, reset } = useRequest<Permutation[]>(props.e.id);
  useEffect(() => { setWithin(""); }, [props.e.id]);
  const load = () => run(() => Promise.all(props.e.spec.x.map((_, i) => api.permutation(props.e.id, i, within || null))));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  const pick = (
    <div className="cj-actions">
      {props.groups.length > 0 && (
        <select className="cj-tf" value={within} aria-label="Shuffle the residuals" disabled={busy}
          onChange={(ev) => { setWithin(ev.target.value); reset(); }}>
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

/** Which power of the outcome fits best (GET /api/analyses/{id}/boxcox; Stata's boxcox, model(lhsonly)), on request. */
export function BoxCoxPart(props: { e: Entry }) {
  const { d, busy, error, run } = useRequest<BoxCox>(props.e.id);
  const load = () => run(() => api.boxcox(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Computing…" : "Which power of the outcome fits best (Box-Cox)?"}</button></div>;
  const named: Record<string, string> = { "-1": "the reciprocal, 1/y", "0": "the log", "1": "y as it is" };
  return (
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
  );
}
