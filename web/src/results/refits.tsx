// A result card's refits of the test under another model: count models (negative binomial, zero-inflated, hurdle),
// logit and its kin, Huber, gamma, PPML, weighted, Tobit, quantile, regimes and a random intercept.
import { useEffect, useId, useRef, useState } from "react";
import { api, type Huber, type Gamma, type Ppml, type Weighted, type Tobit, type NegBin, type ZeroInflated, type Hurdle, type Logit, type Quantile, type Regimes, type Mixed, type MixedMethod, type Entry, type Variables } from "../api";
import { capitalise, count, fn, fp, num, termName } from "../format";
import { useWidth, Failure, useRequest } from "../Panels";

/** The OLS test with a random intercept by province or district (GET /api/analyses/{id}/mixed; Stata's mixed), on
 * request: how much of what the variables leave unexplained lies between the groups. */
export function MixedPart(props: { e: Entry; label: (key: string) => string; groups: { key: string; plural: string }[] }) {
  const [group, setGroup] = useState(props.groups[0]?.key ?? "");
  const pois = props.e.spec.model === "poisson";
  const [method, setMethod] = useState<MixedMethod>(pois ? "aghq" : "reml");
  const [vc, setVc] = useState<"model" | "robust">("model");
  const [x, setX] = useState<number | null>(null);
  const { d, busy, error, run, reset } = useRequest<Mixed>(props.e.id);
  useEffect(() => { setMethod(pois ? "aghq" : "reml"); setVc("model"); setX(null); }, [props.e.id, pois]);
  const glm = pois || method === "logit";             // model-based errors, no random slope, no Hausman
  const g = props.groups.some((z) => z.key === group) ? group : props.groups[0]?.key ?? "";
  if (!props.groups.length) return null;
  const within = d?.terms.some((t) => t.b_fe !== null) ?? false;   // no column of dashes when the tests could not run
  const load = () => run(() => api.mixed(props.e.id, g, method, vc, x));
  return (
    <>
      <div className="cj-actions">
        {props.groups.length > 1 && <label>Within <select disabled={busy} value={g} onChange={(ev) => { setGroup(ev.target.value); reset(); }}>
          {props.groups.map((z) => <option key={z.key} value={z.key}>{z.plural}</option>)}</select></label>}
        <label>Fitted by <select disabled={busy} value={method} onChange={(ev) => { const m = ev.target.value as MixedMethod; setMethod(m); if (m === "reml" || m === "logit") setVc("model"); if (m === "logit") setX(null); reset(); }}>
          {pois ? <><option value="aghq">maximum likelihood, 30 quadrature points</option><option value="laplace">Laplace approximation (glmer’s default)</option>
            <option value="nb">negative binomial counts, 30 quadrature points</option></>
            : <><option value="reml">REML</option><option value="ml">maximum likelihood</option>
              <option value="logit">logit of a 0/1 outcome, 30 quadrature points</option></>}</select></label>
        {!glm && <><label>Errors <select disabled={busy} value={vc} onChange={(ev) => { const v = ev.target.value as "model" | "robust"; setVc(v); if (v === "robust") { setMethod("ml"); setX(null); } reset(); }}>
          <option value="model">model-based</option><option value="robust">robust, clustered by group (ML)</option></select></label>
        <label>Slope free too <select disabled={busy} value={x ?? ""} onChange={(ev) => { const v = ev.target.value === "" ? null : Number(ev.target.value); setX(v); if (v !== null) setVc("model"); reset(); }}>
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
              {d.tests.h < 0 ? ": negative, so its assumptions fail on these data; read Mundlak’s test" : d.tests.h_p === null ? "" : `, p ${fp(d.tests.h_p)}`}.
              {d.tests.mundlak === null || d.tests.mundlak_p === null ? " Mundlak’s test has no group mean left to test: each is collinear with the variables." : <> Mundlak’s test adds
              each variable’s mean within {d.plural} to the random-intercept model and tests that their coefficients are all 0, with standard
              errors clustered by {d.plural}: χ²({d.tests.mundlak_df}) = {fn(d.tests.mundlak, 2)}, p {fp(d.tests.mundlak_p)}.</>} A small p: the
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
  const [group, setGroup] = useState(props.groups[0]?.key ?? "");
  const [vc, setVc] = useState<"classical" | "white">("classical");
  const { d, busy, error, run, reset } = useRequest<Regimes>(props.e.id);
  const g = props.groups.some((z) => z.key === group) ? group : props.groups[0]?.key ?? "";
  if (!props.groups.length) return null;
  const load = () => run(() => api.regimes(props.e.id, g, vc));
  const name = (t: Regimes["terms"][number]) => t.role === "const" ? "Intercept" : termName(props.label(t.key), t.tf);
  return (
    <>
      <div className="cj-actions">
        {props.groups.length > 1 && <label>Across <select disabled={busy} value={g} onChange={(ev) => { setGroup(ev.target.value); reset(); }}>
          {props.groups.map((z) => <option key={z.key} value={z.key}>{z.plural}</option>)}</select></label>}
        <label>Errors <select disabled={busy} value={vc} onChange={(ev) => { setVc(ev.target.value as "classical" | "white"); reset(); }}>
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

/** A Poisson test refitted as a hurdle model (GET /api/analyses/{id}/hurdle; pscl's hurdle). */
export function HurdlePart(props: { e: Entry; label: (key: string) => string }) {
  const { d, busy, error, run } = useRequest<Hurdle>(props.e.id);
  const [dist, setDist] = useState<"poisson" | "negbin">("poisson");
  const load = () => run(() => api.hurdle(props.e.id, dist));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions">
    <select className="cj-tf" value={dist} aria-label="How many" disabled={busy} onChange={(ev) => setDist(ev.target.value as "poisson" | "negbin")}>
      <option value="poisson">How many: truncated Poisson</option><option value="negbin">How many: truncated negative binomial (tnbreg)</option>
    </select>
    <button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting…" : "Refit as a hurdle model (any count, then how many)"}</button></div>;
  return (
    <>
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
  const [inflate, setInflate] = useState<"cons" | "vars">("cons");
  const [dist, setDist] = useState<"poisson" | "negbin">("poisson");
  const { d, busy, error, run, reset } = useRequest<ZeroInflated>(props.e.id);
  const load = () => run(() => api.zip(props.e.id, inflate, dist));
  const pick = (
    <div className="cj-actions">
      <select className="cj-tf" value={inflate} aria-label="Excess zeros" disabled={busy}
        onChange={(ev) => { setInflate(ev.target.value as "cons" | "vars"); reset(); }}>
        <option value="cons">Excess zeros a constant share (inflate(_cons))</option>
        <option value="vars">Excess zeros on the test’s variables (inflate(varlist))</option>
      </select>
      <select className="cj-tf" value={dist} aria-label="Counts" disabled={busy}
        onChange={(ev) => { setDist(ev.target.value as "poisson" | "negbin"); reset(); }}>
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
  const { d, busy, error, run } = useRequest<NegBin>(props.e.id);
  const load = () => run(() => api.negbin(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting…" : "Refit as negative binomial"}</button></div>;
  return (
    <>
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

/** An OLS test refitted as Tobit (GET /api/analyses/{id}/tobit; Stata's tobit, R's survreg). */
export function TobitPart(props: { e: Entry; label: (key: string) => string }) {
  const [limits, setLimits] = useState<"lower" | "upper" | "both">("lower");
  const { d, busy, error, run, reset } = useRequest<Tobit>(props.e.id);
  const load = () => run(() => api.tobit(props.e.id, limits));
  const pick = (
    <div className="cj-actions">
      <select className="cj-tf" value={limits} aria-label="Censored at" disabled={busy}
        onChange={(ev) => { setLimits(ev.target.value as "lower" | "upper" | "both"); reset(); }}>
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
  const { d, busy, error, run } = useRequest<Huber>(props.e.id);
  const load = () => run(() => api.huber(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting…" : "Robust (Huber) regression, less moved by unusual units"}</button></div>;
  return (
    <>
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
  const { d, busy, error, run } = useRequest<Gamma>(props.e.id);
  const load = () => run(() => api.gamma(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting…" : "Gamma model (a positive outcome whose spread grows with its mean)"}</button></div>;
  return (
    <>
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
  const { d, busy, error, run } = useRequest<Ppml>(props.e.id);
  const load = () => run(() => api.ppml(props.e.id));
  if (error) return <Failure text={capitalise(error)} onRetry={load} />;
  if (!d) return <div className="cj-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={load}>
    {busy ? "Fitting…" : "Poisson pseudo-likelihood (the outcome untransformed, its 0s kept)"}</button></div>;
  // Only an untransformed outcome puts the OLS column in the outcome's units; log(1 + y) is near log y only well above 1.
  const same = d.y_tf === "none" ? ", and the average slope, in the outcome’s units, is comparable to the OLS column"
    : d.y_tf === "log1p" ? ", and b is near the test’s coefficient on log(1 + the outcome) where the outcome is well above 1"
    : ", and the OLS column is on the test’s transformed outcome, so neither b nor the average slope is in its units";
  return (
    <>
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
  const s = props.e.spec;
  const used = new Set([s.y?.key, ...s.x.map((v) => v.key), ...s.c.map((v) => v.key)]);
  const pool = props.vars.variables.filter((v) => v.units.includes(s.unit) && !used.has(v.key) && v.key !== "composite");
  const [by, setBy] = useState("");
  const { d, busy, error, run, reset } = useRequest<Weighted>(props.e.id);
  useEffect(() => { setBy(""); }, [props.e.id]);
  if (s.model !== "ols" || pool.length === 0) return null;
  const load = () => run(() => api.weighted(props.e.id, by));
  return (
    <>
      <div className="cj-actions">
        <span>Weight each unit by</span>
        <select className="cj-tf" value={by} aria-label="Weight each unit by" disabled={busy}
          onChange={(ev) => { setBy(ev.target.value); reset(); }}>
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
  const { d, busy, error, run } = useRequest<Logit>(props.e.id);
  const [link, setLink] = useState<Logit["link"]>("logit");
  useEffect(() => { setLink("logit"); }, [props.e.id]);
  const load = () => run(() => api.logit(props.e.id, link));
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
