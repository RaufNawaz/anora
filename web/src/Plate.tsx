// The result plate (docs/VISION_1_0.md Move 3; PLAN_1_0 0.3; decisions 2, 3 and 20, Rauf, 26 December 2026): one
// logged test as one object in three layers. Layer 1, the logged run unchanged: A the hypothesis as stated, B the
// estimate with its interval across a zero hairline, C the inference ladder (its first cell named by the logged SE,
// the headline p the largest of the cells) and the Benjamini-Hochberg line, D "Read with care" (ResultExtras'
// ReadWithCare, in decision 20's order), then the closing line and the six-line receipt. Layer 2, E: Next checks by
// the fixed table of src/anora/analysis/nextchecks.py (GET /api/analyses/{id}/plate), on-demand checks only, with a
// new logged test apart under "New test". Layer 3, AllChecks: every check grouped by the question it asks, a check
// that cannot apply disabled with its reason. Every figure is the server's: nothing is computed here but the largest
// of numbers already shown and counts of the log's own entries. Results are worded as associations.
import { useEffect, useState, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import { api, type Entry, type ListedDataset, type Num, type TestId, type Variables } from "./api";
import { count, plural } from "./format";
import { ReadWithCare } from "./ResultExtras";
import { fn, fp, num, termName } from "./ResultCard";
import "./plate.css";

/** One rule of the fixed table as the server read it on the logged test (anora.analysis.nextchecks.evaluate). */
export interface NextRule { rule: string; when: string; check: string; label: string; fired: boolean; why: string | null }
/** GET /api/analyses/{id}/plate: where the test sits in the log, its rerun events, and its Next checks. */
export interface PlateFacts {
  id: TestId; line: number | null; lines: number | null; hash: string | null; last: string | null; stale: boolean;
  seal: { line: number; hash: string; event: string; ts: string } | null;
  reruns: Rerun[];
  /** The log's latest anchored event (src/anora/analysis/anchor.py), null before any. */
  anchor: { line: number; anchor: string; lines: number; how: "git" | "mail"; commit: string | null; ts: string } | null;
  outcome: { n: number; mean: number; var: number | null; binary: boolean; count: boolean } | null;
  outcome_why: string | null; rules: NextRule[]; next: NextRule[];
}

/** A rerun event of the test in the log (jobs.run_local logs one per run, finished or not). */
export interface Rerun { lang: string; version: string | null; ok: boolean; worst: number | null; line: number }
const LANG_NAMES: [string, string][] = [["stata", "Stata"], ["r", "R"], ["python", "Python"]];
const short = (h: string | null | undefined, n = 8) => (h ? h.slice(0, n) : "—");
const signWord = (s: string | undefined) => (s === "+" ? "+ (positive)" : s === "-" ? "− (negative)" : "none (exploratory)");
const signMark = (s: string | undefined) => (s === "+" ? "+" : s === "-" ? "−" : "none");

/** The plate's layers 1 and 2. `onNext` opens a check named by the table; `onNewTest` shows the every-unit run;
 * `onRuns` shows the reruns. */
export function Plate(props: {
  e: Entry;
  vars: Variables;
  m: number;
  others: Entry[];
  seLine: string;
  groupName: (g: string) => string;
  label: (k: string) => string;
  onNext: (check: string) => void;
  onNewTest: () => void;
  onRuns: () => void;
}) {
  const { e, vars: v } = props;
  const s = e.spec;
  const unit = v.units.find((u) => u.key === e.unit);
  const plural_ = unit?.plural ?? "units";
  const [facts, setFacts] = useState<PlateFacts | null>(null);
  const [factsError, setFactsError] = useState<string | null>(null);
  const [datasets, setDatasets] = useState<ListedDataset[] | null>(null);
  useEffect(() => {
    let stop = false;
    setFactsError(null);
    api.plate(e.id).then((f) => !stop && setFacts(f)).catch((err) => !stop && setFactsError((err as Error).message));
    api.datasets().then((d) => !stop && setDatasets(d)).catch(() => !stop && setDatasets(null));
    return () => {
      stop = true;
    };
  }, [e]);
  const f = facts && facts.id === e.id ? facts : null;
  const xs = (e.terms ?? []).map((t, j) => ({ t, j })).filter(({ t }) => t.role === "x");
  const pois = s.model === "poisson";
  const cls = !pois && s.se === "classical";
  const cl = s.se.startsWith("cl_");
  const ladderFirst = cl ? "clustered" : cls ? "classical" : "robust";
  const when = String(e.ts).replace("T", " ").slice(0, 16);
  const signs = s.x.map((x) => signMark(x.sign)).join(", ");

  // the log's own counts: every test tried, those hidden, those without a p (Log.tsx counts the same)
  const tried = props.others.length || 1;
  const hidden = props.others.filter((o) => o.cleared).length;
  const noP = props.others.filter((o) => o.few && !o.error).length;

  const seal = f?.seal ? `the plan sealed at line ${f.seal.line}` : "the plan";
  const planned = e.plan_status === "planned" && e.plan?.plan_id;
  const planLine = e.plan_status === "planned" ? <>{e.plan?.plan_id} of {seal}{f?.seal ? <> · <code className="seal-soft">{short(f.seal.hash)}</code></> : null}</>
    : e.plan_status === "deviation" ? <>differs from {e.plan?.plan_id} of {seal} in {(e.plan?.differs ?? []).map((d) => d.field).join(", ") || "its specification"}</>
      : e.plan_status === "exploratory" ? <>logged after {seal}, and not in it</>
        : <>no plan was sealed before this run</>;
  const planTag = e.plan_status === "planned" ? "Planned" : e.plan_status === "deviation" ? "Deviation" : e.plan_status === "exploratory" ? "Exploratory" : "Before any plan";

  return (
    <div className="plate">
      <section className="plate-a cj-hypothesis" aria-labelledby="cj-hyp-title">
        <h3 id="cj-hyp-title" className="visually-hidden">Hypothesis, stated before the run</h3>
        {e.statement ? <p className="cj-statement plate-hyp">{e.statement}</p> : <p className="note">No statement was written.</p>}
        <p className="plate-meta">Stated before the run · Expected sign {s.x.map((x, i) => (
          <span key={x.key}>{i ? "; " : ""}of <b>{termName(props.label(x.key), x.tf)}</b>: {signWord(x.sign)}</span>
        ))} · outcome <b>{e.y_name}</b>{e.n ? <> · <b>{plural(e.n, unit?.name ?? "unit", unit?.plural)}</b></> : null} · {pois ? "Poisson" : "OLS"}
          {s.fe ? `, ${props.groupName(s.fe)} fixed effects` : ""}{s.c.length ? `, controls ${s.c.map((c) => termName(props.label(c.key), c.tf)).join(", ")}` : ""}, {props.seLine}</p>
        <p className="plate-plan"><span className={`tag ${planned ? "seal" : ""}`}>{planTag}</span> <span>{planLine}</span></p>
      </section>

      {e.error ? (
        <section className="plate-b" aria-labelledby="cj-result-title">
          <h3 id="cj-result-title" className="visually-hidden">Result</h3>
          <p className="error">Not estimated: {e.error}</p>
        </section>
      ) : (
        <>
          <section className="plate-bc" aria-labelledby="cj-est-title">
            <h3 id="cj-est-title" className="visually-hidden">The estimate and its p-values</h3>
            {xs.map(({ t, j }) => (
              <div key={j} className="plate-term">
                <Estimate t={t} name={e.names?.[j] ?? t.key ?? ""} cls={cls} pois={pois} e={e} />
                {e.few
                  ? <p className="plate-nop">No p-value · {plural(e.n - e.k, "residual degree of freedom", "residual degrees of freedom")} (needs {v.min_df})</p>
                  : <Ladder t={t} first={ladderFirst} cls={cls} cuts={e.cuts ?? []} dfP={cl ? num(e.dfP ?? null) : null} name={e.names?.[j] ?? ""} />}
              </div>
            ))}
            <p className="plate-bh">{e.few
              ? <>A test without a p joins no Benjamini–Hochberg family; the log has {plural(props.m, "distinct hypothesis", "distinct hypotheses")}.</>
              : <>The headline p is <b>the largest of these</b>. BH-adjusted p {xs.map(({ j }, i) => <b key={j} className="plate-bh-p">{i ? ", " : ""}{fp(e.bh?.[j])}</b>)} across{" "}
                {plural(props.m, "distinct hypothesis", "distinct hypotheses")} ({plural(tried, "test")} tried, {count(noP)} without a&nbsp;p).</>}</p>
          </section>

          <div className="plate-de">
            <section className="plate-d" aria-label="Read with care"><ReadWithCare e={e} /></section>
            <section className="plate-e" aria-labelledby="plate-next-title">
              <h4 id="plate-next-title">Next checks <span className="plate-sub">on demand · by a fixed rule</span></h4>
              {factsError ? <p className="note">The next checks could not be read: {factsError}</p>
                : !f ? <p className="note" aria-busy="true">Reading the rules…</p>
                  : f.next.length ? (
                    <ul className="plate-next">
                      {f.next.map((r) => (
                        <li key={r.rule}><button type="button" className="plate-nc" data-rule={r.rule} onClick={() => props.onNext(r.check)}>
                          <span>{r.label}</span>{r.why && <small>{r.why}</small>}<ChevronRight size={14} aria-hidden="true" /></button></li>
                      ))}
                    </ul>
                  ) : <p className="note plate-none">{f.stale ? "The data changed since this test ran: run it again for its checks."
                    : "No rule of the fixed table fires on this test."}</p>}
              {!e.stale && (
                <div className="plate-new" role="group" aria-labelledby="plate-new-title">
                  <h4 id="plate-new-title">New test</h4>
                  <button type="button" className="plate-nc plate-nt" onClick={props.onNewTest}>
                    <span>The same test at every unit</span><small>a new test: counts in BH</small><ChevronRight size={14} aria-hidden="true" /></button>
                </div>
              )}
            </section>
          </div>
        </>
      )}

      <p className="plate-closing">These are associations among {plural_}, not among people.</p>

      <section className="plate-receipt" aria-labelledby="plate-receipt-title">
        <h4 id="plate-receipt-title" className="visually-hidden">Receipt</h4>
        <dl>
          <div className="plate-r-head"><dt>Receipt</dt><dd>
            <span className="seal plate-id">{e.id} · {short(f?.hash, 4)}…{f?.hash ? f.hash.slice(-2) : ""}</span>{" "}
            recorded <span className="seal-soft plate-when">{when} UTC</span>{e.by ? ` by ${e.by}` : ""}
            {f?.line ? ` · log line ${f.line} of ${f.lines}` : ""}</dd></div>
          <div><dt>Stated</dt><dd>{planned && f?.seal
            ? `sign ${signs} in ${e.plan?.plan_id} of the plan sealed at line ${f.seal.line}, before the run at line ${f.line}`
            : `sign ${signs} and the conjecture in line ${f?.line ?? "—"}, with the run`}</dd></div>
          <div><dt>Plan</dt><dd>{e.plan_status === "planned" ? <>planned: {planLine}</>
            : e.plan_status === "deviation" ? <>deviation: {planLine}</> : e.plan_status === "exploratory" ? <>exploratory: {planLine}</> : planLine}</dd></div>
          <div><dt>Family</dt><dd>{e.error ? "not estimated, so in no Benjamini–Hochberg family"
            : e.few ? `in no Benjamini–Hochberg family (no p-value); ${plural(props.m, "distinct hypothesis", "distinct hypotheses")} in the log`
              : `one of ${plural(props.m, "distinct hypothesis", "distinct hypotheses")}; BH-adjusted p ${xs.map(({ j }) => fp(e.bh?.[j])).join(", ")}`}
            {` · ${plural(tried, "test")} tried, ${count(hidden)} hidden, ${count(noP)} without a\u00a0p`}</dd></div>
          <div><dt>Rerun</dt><dd>{e.error ? "nothing to rerun" : e.stale ? "the data changed since the run, so its code would differ"
            : <>{f ? LANG_NAMES.map(([lang, name]) => rerunText(f.reruns, lang, name)).join(" · ") : "reading the log…"}{" "}
              <button type="button" className="link" onClick={props.onRuns}>Run</button></>}</dd></div>
          <div><dt>Anchor</dt><dd>{f?.anchor && f.line && f.anchor.lines >= f.line
            ? <>anchored: the hash of line {f.anchor.lines}, <code className="seal-soft">{short(f.anchor.anchor, 12)}…</code>, {f.anchor.how === "git"
              ? <>recorded in commit <code>{(f.anchor.commit ?? "").slice(0, 7)}</code></> : "put in an e-mail draft (whether it was sent is not recorded)"}{" "}
              on {f.anchor.ts.slice(0, 10)} (log line {f.anchor.line}); check it with <code>anora log verify --anchor HASH</code></>
            : <>not yet anchored{f?.anchor ? ` (the latest anchor, of line ${f.anchor.lines}, is older than this test)` : ""}: record the log&rsquo;s last
              hash{f?.last ? <> <code>{f.last}</code></> : null} outside this machine (the header&rsquo;s chain badge: a commit or an e-mail), then check it
              with <code>anora log verify --anchor HASH</code></>}</dd></div>
          <div><dt>Data</dt><dd>data id <code className="seal-soft">{short(e.dataId, 8)}</code>; {e.stale ? "changed since the run" : "as at the run"}
            {dataKeys(e, v, datasets)}</dd></div>
        </dl>
        <p className="plate-not">Not shown: that the design identifies anything beyond association; that the source data are right;
          that the hypothesis was not formed after looking at other data.</p>
      </section>
    </div>
  );
}

/** A language's latest rerun as the log chains it (the same events the Next checks' rerun rule reads): agreed or
 * differed, with its largest relative difference, or did not finish (nothing compared); else none in the log. */
function rerunText(reruns: Rerun[], lang: string, name: string): string {
  const r = reruns.filter((x) => x.lang === lang).at(-1);
  if (!r) return `${name} not rerun`;
  const prog = [name, r.version].filter(Boolean).join(" ");
  if (typeof r.worst !== "number") return r.ok ? `${prog} agrees (line ${r.line})` : `${prog} did not finish (line ${r.line})`;
  return `${prog} ${r.ok ? "agrees" : "differs"}, largest relative difference ${r.worst.toExponential(0)} (line ${r.line})`;
}

/** The keys behind the test's variables, as the datasets' match tables hold them now. */
function dataKeys(e: Entry, v: Variables, datasets: ListedDataset[] | null): string {
  if (!datasets) return "";
  const s = e.spec;
  const keys = [s.y?.key, ...s.x.map((x) => x.key), ...s.c.map((c) => c.key), s.exposure].filter((k): k is string => !!k);
  const layers = new Set(keys.map((k) => v.variables.find((x) => x.key === k)?.layer).filter((l): l is string => !!l));
  const used = datasets.filter((d) => layers.has(d.key));
  if (!used.length) return "";
  let exact = 0, confirmed = 0, left = 0, open = 0;
  for (const d of used) {
    for (const [how, n] of Object.entries(d.matches)) {
      if (how.startsWith("exact")) exact += n;
      else if (how === "confirmed") confirmed += n;
      else if (how === "rejected") left += n;
      else open += n;
    }
  }
  return `; keys in ${plural(used.length, "dataset")}: ${count(exact)} exact, ${count(confirmed)} confirmed by a person, ${count(left)} left out${open ? `, ${count(open)} undecided` : ""}`;
}

/** B: the estimate, its interval across a zero hairline, and its sign against the one expected. */
function Estimate(props: { t: Entry["terms"][number]; name: string; cls: boolean; pois: boolean; e: Entry }) {
  const { t, e } = props;
  const b = num(t.b), lo = num(props.cls ? t.loC : t.loR), hi = num(props.cls ? t.hiC : t.hiR), se = num(props.cls ? t.seC : t.seR);
  const obs = b === null ? "undefined" : b > 0 ? "+" : b < 0 ? "−" : "0";
  const exp = t.sign === "+" ? "+" : t.sign === "-" ? "−" : null;
  const match = exp === null ? null : obs === exp;
  const cl = e.spec.se.startsWith("cl_");
  return (
    <div className="plate-b" role="group" aria-label={`Estimate of ${props.name}`}>
      <div className="plate-num"><span className="plate-val num">{fn(t.b, 4)}</span>
        <small>{props.name}{props.pois ? ", log rate" : ""}</small></div>
      <CiBar b={b} lo={lo} hi={hi} />
      <div className="plate-b-lab">
        <b>{lo !== null && hi !== null ? `95% ${fn(lo)} to ${fn(hi)}` : "no 95% interval"}</b>
        <span className={match === true ? "plate-exp" : match === false ? "plate-opp" : "muted"}>
          {exp === null ? `${obs}; no sign was predicted` : match ? `${obs}, as expected` : `${obs}, the opposite of the ${exp} expected`}</span>
        <span className="muted">SE {fn(se, 4)}{cl && num(e.dfP ?? null) !== null ? ` · t(${e.dfP}), ${e.G} clusters` : ""}</span>
      </div>
    </div>
  );
}

/** The interval as a bar on a scale that holds 0, the estimate a dot, 0 a dashed hairline. */
function CiBar(props: { b: number | null; lo: number | null; hi: number | null }) {
  const { b, lo, hi } = props;
  if (b === null) return <span />;
  const W = 260, H = 40, pad = 10;
  const pts = [0, b, ...(lo !== null && hi !== null ? [lo, hi] : [])];
  let a = Math.min(...pts), z = Math.max(...pts);
  if (a === z) { a -= 1; z += 1; }
  const span = z - a;
  a -= span * 0.06;
  z += span * 0.06;
  const x = (v: number) => pad + ((v - a) / (z - a)) * (W - 2 * pad);
  const y = 22;
  return (
    <svg className="plate-ci" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img"
      aria-label={lo !== null && hi !== null ? `95% interval ${fn(lo)} to ${fn(hi)}, the estimate ${fn(b)}, against 0` : `the estimate ${fn(b)}, against 0`}>
      <line x1={pad} x2={W - pad} y1={y} y2={y} className="plate-ci-axis" />
      <line x1={x(0)} x2={x(0)} y1={6} y2={H - 8} className="plate-ci-zero" />
      <text x={x(0)} y={H - 0.5} textAnchor="middle" className="plate-ci-t">0</text>
      {lo !== null && hi !== null && <>
        <line x1={x(lo)} x2={x(hi)} y1={y} y2={y} className="plate-ci-bar" />
        <line x1={x(lo)} x2={x(lo)} y1={y - 6} y2={y + 6} className="plate-ci-bar" />
        <line x1={x(hi)} x2={x(hi)} y1={y - 6} y2={y + 6} className="plate-ci-bar" />
      </>}
      <circle cx={x(b)} cy={y} r={4.5} className="plate-ci-dot" />
    </svg>
  );
}

/** C: the inference ladder: the logged SE's p, each Conley cutoff's, the placebo's, and the headline, the largest. */
function Ladder(props: { t: Entry["terms"][number]; first: string; cls: boolean; cuts: number[]; dfP: number | null; name: string }) {
  const { t } = props;
  const cells: { k: string; label: ReactNode; p: Num | undefined }[] = [
    { k: "se", label: props.first, p: props.cls ? t.pC : t.pR },
    ...props.cuts.map((c, i) => ({ k: `k${c}`, label: i === 0 ? `Conley ${c} km` : `${c} km`, p: t.pK?.[i] })),
    ...(t.placebo ? [{ k: "placebo", label: "placebo", p: t.placebo.p }] : []),
  ];
  const ps = cells.map((c) => num(c.p ?? null)).filter((x): x is number => x !== null);
  const max = ps.length ? Math.max(...ps) : null;
  return (
    <div className="plate-c">
      <p className="plate-lh"><span>Inference ladder</span><span>p, two-sided{props.dfP !== null ? ` · clustered and Conley on t(${props.dfP})` : ""}</span></p>
      <ol className="plate-ladder" aria-label={`p-values of ${props.name}; the headline is the largest`}
        style={{ gridTemplateColumns: `repeat(${cells.length}, minmax(0, 1fr)) minmax(0, 1.25fr)` }}>
        {cells.map((c) => (
          <li key={c.k} className={num(c.p ?? null) !== null && num(c.p ?? null) === max ? "is-max" : undefined}
            data-cell={c.k}><span>{c.label}</span><b className="num">{fp(c.p)}</b></li>
        ))}
        <li className="is-head" data-cell="headline"><span>headline p</span><b className="num">{fp(t.pH)}</b></li>
      </ol>
    </div>
  );
}

/** One check in "All checks": its name, its question, and either its Part or why it cannot apply. */
export interface CheckRow { id: string; name: string; group: number; why: string | null; part: ReactNode }

/** Layer 3: every check, collapsed, grouped by question (the registry's seven, as on-screen copy; checks.tsx); one that
 * cannot apply is disabled with its reason. */
export function AllChecks(props: { rows: CheckRow[]; questions: string[]; open: boolean; onToggle: (open: boolean) => void }) {
  const apply = props.rows.filter((r) => r.why === null).length;
  return (
    <details className="plate-all" open={props.open} onToggle={(ev) => props.onToggle((ev.currentTarget as HTMLDetailsElement).open)}>
      <summary><span className="plate-all-title">All checks</span> <span className="muted">({count(apply)} apply of {count(props.rows.length)})</span></summary>
      {/* decision 7: opening a check is recorded (src/anora/analysis/checkview.py), and the reader is told so here */}
      <p className="note plate-all-note">Opening a check writes one line to the analysis log: the check, its settings and
        the SHA-256 of what it shows. Review counts it under checks opened; it is never a test and changes no p-value.</p>
      {props.questions.map((q, g) => {
        const rows = props.rows.filter((r) => r.group === g).sort((a, b) => Number(a.why !== null) - Number(b.why !== null));   // those that apply first
        if (!rows.length) return null;
        return (
          <section key={q} className="plate-q" aria-labelledby={`plate-q-${g}`}>
            <h4 id={`plate-q-${g}`}>{q}</h4>
            <ul className="plate-checks">
              {rows.map((r) => (
                <li key={r.id} className={`plate-check${r.why ? " is-off" : ""}`} data-check={r.id} aria-disabled={r.why ? "true" : undefined}>
                  {/* an enabled check's button names it; the name is kept for the list's readers */}
                  <span className={r.why ? "plate-check-name" : "plate-check-name visually-hidden"}>{r.name}</span>
                  {r.why ? <span className="plate-check-why">{r.why}</span> : <div className="plate-check-part">{r.part}</div>}
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </details>
  );
}
