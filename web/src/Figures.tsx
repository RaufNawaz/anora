// Figures (docs/superpowers/specs/2026-12-12-visualize-design.md): what the project can show, each on screen and
// as a download. The regression table and coefficient plot of chosen tests come from the paper routes (the same
// tables Paper writes); the correlation table of chosen variables from /api/explore/correlations. The server
// builds every cell; this view draws them as a journal table.
import { useEffect, useState, type CSSProperties } from "react";
import { Download } from "lucide-react";
import { api, corrTableUrl, paperUrl, type Analyses, type BuiltTable, type TestId, type Variables } from "./api";
import { groupBy } from "./Conjecture";
import { rStep } from "./Explore";
import { capitalise, count } from "./format";
import { Failure, Skeleton } from "./Panels";
import { TestPicks } from "./Paper";
import "./conjecture.css";   // .cj-actions, .cj-table-wrap: shared rules kept in Conjecture's sheet
import "./outputs.css";

// "tabular": LaTeX's bare tabular (bare=1), to \input inside one's own table float without a preamble clash.
const FMT_NAME: Record<string, string> = { tex: "LaTeX", tabular: "LaTeX tabular", md: "Markdown", docx: "Word", csv: "CSV", svg: "SVG" };
const TABLE_FORMATS = ["tex", "tabular", "md", "docx", "csv"];
const formatParams = (f: string) => (f === "tabular" ? { format: "tex", bare: true } : { format: f });

function Downloads(props: { label: string; href: (f: string) => string; formats: string[] }) {
  return (
    <div className="cj-actions" role="group" aria-label={`${props.label}: download`}>
      {props.formats.map((f) => (
        <a key={f} className="btn btn-small" data-format={f} download href={props.href(f)}>
          <Download size={14} aria-hidden="true" /> {FMT_NAME[f]}</a>
      ))}
    </div>
  );
}

/** A built table as a journal prints it: rules above and below the head and at the foot, a rule where the server
 * puts one (a null row), the notes beneath. shade(i, j): the style of body row i's cell j (the first is the name). */
export function JournalTable({ t, shade }: { t: BuiltTable; shade?: (i: number, j: number) => CSSProperties | undefined }) {
  let i = -1;
  return (
    <figure className="journal">
      <figcaption className="journal-title">{t.title}</figcaption>
      <div className="journal-wrap" tabIndex={0} role="region" aria-label={t.title}>
        <table className="journal-table">
          <thead><tr>{t.head.map((h, j) => <th key={j} scope="col">{h}</th>)}</tr></thead>
          <tbody>{t.rows.map((r, k) => {
            if (!r) return null;
            i++;
            const row = i;
            return (
              <tr key={k} className={t.rows[k - 1] === null ? "journal-rule" : undefined}>
                {r.map((c, j) => (j === 0
                  ? <th key={j} scope="row">{c}</th>
                  : <td key={j} style={shade?.(row, j - 1)}>{c.replace(/-(?=\d)/g, "−")}</td>))}
              </tr>
            );
          })}</tbody>
        </table>
      </div>
      <div className="journal-notes">{t.notes.map((n, k) => <p key={k}>{k === 0 ? <i>Notes: </i> : null}{n}</p>)}</div>
    </figure>
  );
}

/** Fetch a built table when `on` (and the key changes); null while it comes. */
function useTable(on: boolean, key: string, get: () => Promise<BuiltTable>) {
  const [t, setT] = useState<BuiltTable | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!on) return;
    let stale = false;
    setT(null);
    setError(null);
    get().then((r) => !stale && setT(r)).catch((e) => !stale && setError(capitalise((e as Error).message)));
    return () => { stale = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [on, key, attempt]);
  return { t, error, retry: () => setAttempt((n) => n + 1) };
}

/** The Figures section: the logged tests' table and plot, and a correlation table of any variables. */
export default function FiguresView(props: { log: Analyses; vars: Variables | null }) {
  const ran = props.log.entries.filter((e) => !e.error);
  const [picked, setPicked] = useState<TestId[]>(() => ran.filter((e) => !e.cleared).map((e) => e.id));
  const [ci, setCi] = useState(false);
  const [stars, setStars] = useState(false);
  const [plotFailed, setPlotFailed] = useState<string | null>(null);   // the ids whose plot failed to load
  const [brief, setBrief] = useState(false);
  const ids = ran.filter((e) => picked.includes(e.id)).map((e) => String(e.id)).join(",");
  const params = { ids, ci, stars, brief };
  const reg = useTable(!!ids, JSON.stringify(params),
    () => api.paper("table", { ...params, format: "json" }).then((s) => JSON.parse(s) as BuiltTable));

  return (
    <div className="paper figures">
      <p className="note">Tables and charts of the tests in the analysis log and of the data, as a paper would print
        them. Each can be downloaded; the Paper section has the rest of the paper’s outputs.</p>

      <section className="paper-part" aria-labelledby="fig-tests">
        <h3 id="fig-tests">Regression table <span className="count num">{count(picked.length)} of {count(ran.length)} tests</span></h3>
        {!ran.length ? <p className="note">No test has run yet: run one under “Test”, and its table is drawn here.</p> : <>
          <TestPicks ran={ran} picked={picked} onPicked={setPicked} />
          <fieldset className="paper-options">
            <legend className="visually-hidden">Table options</legend>
            <label className="choice"><input type="radio" name="fig-se" checked={!ci} onChange={() => setCi(false)} /> Standard errors in parentheses</label>
            <label className="choice"><input type="radio" name="fig-se" checked={ci} onChange={() => setCi(true)} /> 95% confidence intervals</label>
            <label className="choice"><input type="checkbox" checked={stars} onChange={(e) => setStars(e.target.checked)} /> Significance stars</label>
            <label className="choice"><input type="checkbox" checked={brief} onChange={(e) => setBrief(e.target.checked)} /> Controls as one row (Yes or No)</label>
          </fieldset>
          {!ids ? <p className="note">Choose at least one test.</p> : <>
            {reg.error ? <Failure text={reg.error} onRetry={reg.retry} /> : !reg.t ? <Skeleton rows={6} /> : <JournalTable t={reg.t} />}
            <Downloads label="Regression table" formats={TABLE_FORMATS}
              href={(f) => paperUrl("table", { ...params, ...formatParams(f), download: true })} />
            <h3 className="fig-sub">Coefficient plot</h3>
            <p className="note">Each explanatory variable’s logged estimate with its 95% interval under the test’s own standard
              errors; rows from different outcomes or models are on different scales.</p>
            {plotFailed === ids ? <Failure text="The coefficient plot could not be drawn for these tests." onRetry={() => setPlotFailed(null)} />
              : <img className="fig-svg" src={paperUrl("coefplot", { ids, format: "svg" })} alt={`Coefficient plot of tests ${ids.replace(/,/g, ", ")}`}
                onError={() => setPlotFailed(ids)} />}
            <Downloads label="Coefficient plot" formats={["svg", "csv"]} href={(f) => paperUrl("coefplot", { ids, format: f, download: true })} />
          </>}
        </>}
      </section>

      {props.vars && <CorrFigure vars={props.vars} />}
    </div>
  );
}

/** A correlation table of chosen variables at one level: the server's table, its r cells shaded as Explore's matrix. */
function CorrFigure({ vars }: { vars: Variables }) {
  const [unit, setUnit] = useState(() => (vars.units.find((u) => u.key !== "hex") ?? vars.units[0])?.key ?? "");
  const [keys, setKeys] = useState<string[]>([]);
  const [how, setHow] = useState("pearson");
  const [find, setFind] = useState("");
  const [blinded, setBlinded] = useState<string[]>([]);
  const [asked, setAsked] = useState<string | null>(null);
  useEffect(() => { api.plan().then((p) => setBlinded(p.state.blinded)).catch(() => setBlinded([])); }, []);
  const here = vars.variables.filter((z) => z.units.includes(unit) && !blinded.includes(z.key));
  const label = (k: string) => vars.variables.find((z) => z.key === k)?.label ?? k;
  const shown = here.filter((z) => !find || z.label.toLowerCase().includes(find.toLowerCase()));
  const want = JSON.stringify([unit, keys, how]);
  const corr = useTable(asked === want, want, () => api.corrTable(unit, keys, how));
  const t = asked === want ? corr.t : null;

  return (
    <section className="paper-part" aria-labelledby="fig-corr">
      <h3 id="fig-corr">Correlation table</h3>
      <p className="note">Several variables at one level, as imported, each pair over the units with both values. Descriptive
        only: no p-values, because neighbouring units are not independent.</p>
      <div className="ex-actions">
        <label className="visually-hidden" htmlFor="fig-corr-unit">Unit</label>
        <select id="fig-corr-unit" value={unit} onChange={(e) => { setUnit(e.target.value); setKeys([]); }}>
          {vars.units.map((u) => <option key={u.key} value={u.key}>{capitalise(u.plural)} ({count(u.n)})</option>)}
        </select>
        <label className="visually-hidden" htmlFor="fig-corr-how">Correlation</label>
        <select id="fig-corr-how" value={how} onChange={(e) => setHow(e.target.value)}>
          <option value="pearson">Pearson’s r</option>
          <option value="spearman">Spearman’s rho (ranks)</option>
        </select>
        <label className="visually-hidden" htmlFor="fig-corr-find">Find a variable</label>
        <input id="fig-corr-find" type="search" placeholder="Find a variable" value={find} onChange={(e) => setFind(e.target.value)} />
      </div>
      <fieldset className="fig-corr-pick">
        <legend className="visually-hidden">Variables in the table</legend>
        {groupBy(shown).map(([g, xs]) => (
          <div key={g} className="fig-corr-group">
            <p className="fig-corr-group-name">{g}</p>
            {xs.map((v) => (
              <label key={v.key} className="choice"><input type="checkbox" checked={keys.includes(v.key)}
                onChange={(e) => setKeys((k) => (e.target.checked ? [...k, v.key] : k.filter((x) => x !== v.key)))} /> {v.label}</label>
            ))}
          </div>
        ))}
        {!shown.length && <p className="note">No variable here matches.</p>}
      </fieldset>
      <p className="note">{keys.length ? `In order: ${keys.map(label).join("; ")}.` : "Tick 2 to 30 variables; the table keeps the order they are ticked in."}</p>
      <div className="ex-actions">
        <button type="button" className="btn btn-small" disabled={keys.length < 2 || keys.length > 30} onClick={() => setAsked(want)}>
          Make the table of {count(keys.length)} variables</button>
        {keys.length > 0 && <button type="button" className="btn btn-small" onClick={() => setKeys([])}>Clear</button>}
      </div>
      {asked === want && (corr.error ? <Failure text={corr.error} onRetry={corr.retry} /> : !t ? <Skeleton rows={4} /> : <>
        <JournalTable t={t} shade={(i, j) => {
          const r = t.r?.[i]?.[j];
          return j >= i || r == null ? undefined : { background: `var(--div-${rStep(r)})`, color: Math.abs(r) >= 0.6 ? "var(--surface)" : undefined,
            boxShadow: "inset 0 0 0 1px var(--surface)" };   // a hairline of surface between neighbouring fills
        }} />
        <Downloads label="Correlation table" formats={TABLE_FORMATS}
          href={(f) => corrTableUrl(unit, keys, how, f === "tabular" ? "tex" : f, true) + (f === "tabular" ? "&bare=1" : "")} />
      </>)}
    </section>
  );
}
