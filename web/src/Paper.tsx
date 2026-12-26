// Paper outputs (src/anora/paper, served by src/anora/server/paper_routes.py): a results table of the
// chosen tests, the "what was tried" appendix, a methods paragraph built from what the project
// records (with where each sentence comes from) and the numbers as LaTeX macros or CSV. The server
// writes every word and figure; this view chooses the tests and the options, previews and downloads. The results
// table has the composer (Composer.tsx: labels, order, rows left out, in paper/labels.toml); each output has one
// Export and one Copy; an output the ticked tests do not allow is not offered, and is named under "Not offered".
import { Fragment, useEffect, useState, type ReactNode } from "react";
import { Check, Copy, Download, Eye } from "lucide-react";
import { api, paperUrl, type Analyses, type PaperPart, type TestId } from "./api";
import Composer from "./Composer";
import { capitalise, count, plural } from "./format";
import { Failure, Skeleton } from "./Panels";
import Submit from "./Submit";
import "./outputs.css";

// "texdoc": the LaTeX as a whole document (standalone=1), to compile alone or upload to Overleaf as the main file.
type Fmt = "tex" | "texdoc" | "md" | "docx" | "csv" | "svg";
const FMT_NAME: Record<Fmt, string> = { tex: "LaTeX", texdoc: "LaTeX document", md: "Markdown", docx: "Word", csv: "CSV", svg: "SVG figure" };
const FMT_ABOUT: Partial<Record<Fmt, string>> = { tex: "a table to \\input", texdoc: "compiles alone; Overleaf's main file" };
const TEXT: Fmt[] = ["tex", "md", "csv", "svg"];
const wire = (f: Fmt) => (f === "texdoc" ? { format: "tex", standalone: true } : { format: f });
type Params = Record<string, string | boolean | undefined>;

/** The paper outputs view: pick tests and options, then preview or download each part (GET /api/paper/{part}). */
export default function PaperView(props: { log: Analyses; announce: (t: string) => void }) {
  const ran = props.log.entries.filter((e) => !e.error);
  const [picked, setPicked] = useState<TestId[]>(() => ran.filter((e) => !e.cleared).map((e) => e.id));
  const [ci, setCi] = useState(false);
  const [stars, setStars] = useState(false);
  const [eform, setEform] = useState(false);
  const [rev, setRev] = useState(0);
  // In the log's order, whatever order they were ticked in.
  const ticked = ran.filter((e) => picked.includes(e.id));
  const ids = ticked.map((e) => String(e.id)).join(",");
  const composer = ids ? <Composer ids={ids} onSaved={() => setRev((n) => n + 1)} announce={props.announce} /> : null;
  const all = outputs(ticked, ids, ci, stars, eform, rev, composer);
  const offered = all.filter((o) => o.needs === null);
  const withheld = all.filter((o) => o.needs !== null);

  return (
    <div className="paper">
      <p className="note">Tables and text for a paper, written by the server from the analysis log and the project's
        recorded choices only. Preview each here, or download it as LaTeX, Markdown or Word.</p>

      <section className="paper-part" aria-labelledby="paper-tests">
        <h3 id="paper-tests">Tests <span className="count num">{count(picked.length)} of {count(ran.length)}</span></h3>
        {!ran.length ? <p className="note">No test has run yet: run one under “Test”, and its table can be written here.</p> : (
          <ul className="paper-tests" aria-label="Tests in the table">
            {ran.map((e) => (
              <li key={e.id}>
                <label className="choice">
                  <input type="checkbox" checked={picked.includes(e.id)} value={String(e.id)}
                    onChange={(ev) => setPicked((p) => (ev.target.checked ? [...p, e.id] : p.filter((x) => x !== e.id)))} />
                  <span className="paper-test-id num">#{e.id}</span>
                  <span className="paper-test-text">{e.statement || "(no statement)"}</span>
                  {e.cleared && <span className="tag">hidden</span>}
                </label>
              </li>
            ))}
          </ul>
        )}
        {props.log.entries.length > ran.length && (
          <p className="note">{plural(props.log.entries.length - ran.length, "test")} that could not be estimated {props.log.entries.length - ran.length === 1 ? "is" : "are"} not
            offered; the appendix lists every test.</p>
        )}
        <fieldset className="paper-options">
          <legend className="visually-hidden">Table options</legend>
          <label className="choice"><input type="radio" name="paper-se" checked={!ci} onChange={() => setCi(false)} /> Standard errors in parentheses</label>
          <label className="choice"><input type="radio" name="paper-se" checked={ci} onChange={() => setCi(true)} /> 95% confidence intervals</label>
          <label className="choice"><input type="checkbox" name="paper-stars" checked={stars} onChange={(e) => setStars(e.target.checked)} /> Significance stars</label>
          <label className="choice"><input type="checkbox" name="paper-eform" checked={eform} onChange={(e) => setEform(e.target.checked)} /> Poisson as rate ratios, exp(b)</label>
          <p className="note">Stars are off by default: the table gives each headline p and its Benjamini–Hochberg-adjusted p,
            which a star would only round.</p>
        </fieldset>
      </section>

      {offered.map((o) => <Part key={o.name ?? o.what} {...o} announce={props.announce} />)}
      {withheld.length > 0 && (
        <details className="paper-more">
          <summary>Not offered for the tests ticked: {plural(withheld.length, "output")}</summary>
          <ul>{withheld.map((o) => <li key={o.name ?? o.what}>{o.title}: {o.needs}</li>)}</ul>
        </details>
      )}
      <Submit announce={props.announce} />
    </div>
  );
}

/** One output as the view lists it: offered when the ticked tests allow it (needs null), else named with what it
 * needs. */
interface Offer {
  what: PaperPart; name?: string; title: string; about?: string; formats: Fmt[]; shows: Fmt[]; params: Params;
  open?: Fmt; rev?: number; children?: ReactNode; needs: string | null;
}

/** Every output and whether the ticked tests allow it: the server's own refusals (one test; OLS only), said first. */
function outputs(ticked: { spec: { model: string } }[], ids: string, ci: boolean, stars: boolean, eform: boolean,
  rev: number, composer: ReactNode): Offer[] {
  const n = ticked.length;
  const ols = ticked.every((e) => e.spec.model === "ols");
  const one = n === 1 ? null : "tick exactly one test: it describes that test's sample";
  const oneOls = n === 1 && ols ? null : "tick exactly one OLS test";
  const tables: Fmt[] = ["tex", "texdoc", "md", "docx", "csv"];
  return [
    { what: "table", title: "Results table", formats: tables, shows: ["tex", "md"], open: "tex", rev, children: composer,
      params: { ids, ci, stars, eform }, needs: n ? null : "tick at least one test" },
    { what: "coefplot", title: "Coefficient plot", formats: ["svg", "csv"], shows: [], params: { ids }, needs: n ? null : "tick at least one test",
      about: "Each explanatory variable's logged estimate with its 95% interval under the test's own standard errors; rows from different outcomes or models are on different scales. The SVG is at its true size and names each test's log id in its metadata." },
    { what: "sumstats", title: "Summary statistics", formats: tables, shows: ["tex", "md"], params: { ids }, needs: one,
      about: "The outcome, explanatory variables and controls as the test entered them, over its units. Computed from the data, so refused if the data changed since the test ran." },
    { what: "sumstats", name: "correlations", title: "Correlations", formats: tables, shows: ["tex", "md"], params: { ids, corr: true }, needs: one,
      about: "Pearson correlations among the same variables over the same units (Stata's pwcorr), the lower triangle, without p-values." },
    { what: "quantiles", title: "Quantile regressions", formats: tables, shows: ["tex", "md"], params: { ids }, needs: oneOls,
      about: "The test at the 10th, 25th, 50th, 75th and 90th percentiles of the outcome beside its OLS coefficients (Stata's sqreg, R's rq). Computed from the data, so refused if the data changed since the test ran." },
    { what: "spatial", title: "Spatial models", formats: tables, shows: ["tex", "md"], params: { ids }, needs: oneOls,
      about: "The test beside its spatial lag (S2SLS), spatial error (GM), SLX and Spatial Durbin refits under its own neighbours (PySAL spreg's GM_Lag, GM_Error or GM_Error_Het, and GM_Lag with W x). Computed from the data, so refused if the data changed since the test ran." },
    { what: "checks", title: "Specification checks", formats: tables, shows: ["tex", "md"], params: { ids },
      needs: n && ols ? null : "tick only OLS tests, at least one",
      about: "Each test's largest VIF, condition number, and the p of Breusch–Pagan, White, RESET and Jarque–Bera, one column per test (an appendix table). Computed from the data, so refused if the data changed since a test ran." },
    { what: "appendix", title: "Appendix: what was tried", formats: ["tex", "texdoc", "md", "docx"], shows: ["md", "tex"], params: {}, needs: null,
      about: "Every test in the log, hidden ones included and marked, with the disclosure sentence." },
    { what: "methods", title: "Methods paragraph", formats: ["md", "tex", "texdoc"], shows: ["md", "tex"], params: { ids: ids || undefined }, needs: null,
      about: "Fixed sentences from the project's records; a choice it does not record is written “not recorded”." },
    { what: "numbers", title: "Numbers", formats: ["tex", "csv"], shows: [], params: { ids: ids || undefined }, needs: null,
      about: "Every figure of the chosen tests as a LaTeX macro (numbers.tex) or a CSV row, each with the log's hash." },
  ];
}

/** One output: its options, a preview fetched on request (GET /api/paper/{part}?format=), one Export (a menu of its
 * formats) and one Copy (the text previewed, else its first text format). */
function Part(props: {
  what: PaperPart;
  title: string;
  about?: string;
  formats: Fmt[];
  /** The formats that can be previewed here. */
  shows: Fmt[];
  params: Params;
  /** The preview open at first (the results table's live LaTeX). */
  open?: Fmt;
  /** Bumped when something the server reads changed (the composer saved labels): the preview is fetched again. */
  rev?: number;
  /** For element ids when two parts share what. */
  name?: string;
  children?: ReactNode;
  announce: (t: string) => void;
}) {
  const [shown, setShown] = useState<Fmt | null>(props.open ?? null);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const key = JSON.stringify(props.params);

  // A preview open follows the choices.
  useEffect(() => {
    if (!shown) return;
    let stale = false;
    setText(null);
    setError(null);
    api.paper(props.what, { ...props.params, ...wire(shown) }).then((t) => !stale && setText(t))
      .catch((e) => !stale && setError(capitalise((e as Error).message)));
    return () => {
      stale = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown, key, attempt, props.rev]);

  // What Copy copies: the text previewed, else the first text format (fetched on the press).
  const copyFmt = shown ?? props.shows[0] ?? props.formats.find((f) => TEXT.includes(f)) ?? null;
  async function copy() {
    if (!copyFmt) return;
    try {
      const t = shown && text !== null ? text : await api.paper(props.what, { ...props.params, ...wire(copyFmt) });
      await navigator.clipboard.writeText(t);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
      props.announce(`The ${props.title.toLowerCase()} is copied as ${FMT_NAME[copyFmt]}.`);
    } catch {
      props.announce("The browser did not allow copying; preview the text and select it instead.");
    }
  }

  const id = `paper-${props.name ?? props.what}`;
  return (
    <section className={`paper-part ${id}`} aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`}>{props.title}</h3>
      {props.about && <p className="note">{props.about}</p>}
      {props.children}
      <div className="cj-actions" role="group" aria-label={`${props.title}: preview, export and copy`}>
        {props.shows.map((f) => (
          <button key={f} type="button" className="btn btn-small paper-preview" aria-pressed={shown === f}
            onClick={() => setShown(shown === f ? null : f)}><Eye size={14} aria-hidden="true" /> {FMT_NAME[f]}</button>
        ))}
        <details className="paper-export">
          <summary className="btn btn-small" aria-label={`Export the ${props.title.toLowerCase()}: ${props.formats.map((f) => FMT_NAME[f]).join(", ")}`}>
            <Download size={14} aria-hidden="true" /> Export</summary>
          <ul className="paper-export-menu">
            {props.formats.map((f) => (
              <li key={f}><a className="paper-download" data-format={f} download onClick={(ev) => ev.currentTarget.closest("details")?.removeAttribute("open")}
                href={paperUrl(props.what, { ...props.params, ...wire(f), download: true })}>{FMT_NAME[f]}{FMT_ABOUT[f] ? <span className="muted"> ({FMT_ABOUT[f]})</span> : null}</a></li>
            ))}
          </ul>
        </details>
        {copyFmt && (
          <button type="button" className="btn btn-small paper-copy" disabled={!!shown && text === null} onClick={() => void copy()}
            aria-label={`Copy the ${props.title.toLowerCase()} as ${FMT_NAME[copyFmt]}`}>
            {copied ? <><Check size={14} aria-hidden="true" /> <span className="cj-copied">Copied</span></>
              : <><Copy size={14} aria-hidden="true" /> Copy</>}</button>
        )}
      </div>
      {shown && (
        <div className="paper-out" aria-live="polite" aria-busy={text === null && !error}>
          {error ? <Failure text={error} onRetry={() => setAttempt((n) => n + 1)} />
            : text === null ? <Skeleton rows={3} />
              : shown === "md" ? <Markdown text={text} />
                : <pre className="cj-codeblock paper-code" tabIndex={0} aria-label={`${props.title} as ${FMT_NAME[shown]}`}><code>{text}</code></pre>}
        </div>
      )}
    </section>
  );
}

// --- a small Markdown reader: headings, paragraphs, lists and pipe tables, **bold**, ~~struck~~; React elements only ---

/** A line's cells: split on the pipes the server does not escape (it writes a cell's own | as \|). */
function cells(line: string): string[] {
  return line.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
}

function inline(s: string): ReactNode {
  return s.split(/(\*\*[^*]+\*\*|~~[^~]+~~)/).map((part, i) => (part.startsWith("**") && part.endsWith("**") && part.length > 4
    ? <b key={i}>{part.slice(2, -2)}</b>
    : part.startsWith("~~") && part.endsWith("~~") && part.length > 4 ? <s key={i}>{part.slice(2, -2)}</s> // a hidden test (Review)
      : <Fragment key={i}>{part}</Fragment>));
}

/** The server's small Markdown (headings, tables, lists, **bold**) as React elements: no HTML is injected. */
export function Markdown(props: { text: string }) {
  const out: ReactNode[] = [];
  const lines = props.text.split(/\r?\n/);
  for (let i = 0; i < lines.length;) {
    const l = lines[i]!;
    const take = (test: (x: string) => boolean) => {
      const got: string[] = [];
      while (i < lines.length && test(lines[i]!)) got.push(lines[i++]!);
      return got;
    };
    const h = /^(#{1,4})\s+(.*)$/.exec(l);
    if (!l.trim()) {
      i++;
    } else if (h) {
      out.push(<p key={i} className={`md-h md-h${h[1]!.length}`}>{inline(h[2]!)}</p>);
      i++;
    } else if (l.trim().startsWith("|")) {
      const rows = take((x) => x.trim().startsWith("|")).filter((x) => !/^\s*\|?(\s*:?-+:?\s*\|)+\s*$/.test(x)).map(cells);
      const [head = [], ...body] = rows;
      out.push(
        <div key={i} className="cj-table-wrap" tabIndex={0} role="region" aria-label="Table">
          <table className="cj-table md-table">
            <thead><tr>{head.map((c, j) => <th key={j} scope="col">{inline(c)}</th>)}</tr></thead>
            <tbody>{body.map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j}>{inline(c)}</td>)}</tr>)}</tbody>
          </table>
        </div>,
      );
    } else if (/^\d+\.\s/.test(l)) {
      out.push(<ol key={i} className="md-list">{take((x) => /^\d+\.\s/.test(x)).map((x, k) => <li key={k}>{inline(x.replace(/^\d+\.\s+/, ""))}</li>)}</ol>);
    } else if (/^[-*]\s/.test(l)) {
      out.push(<ul key={i} className="md-list">{take((x) => /^[-*]\s/.test(x)).map((x, k) => <li key={k}>{inline(x.replace(/^[-*]\s+/, ""))}</li>)}</ul>);
    } else {
      // The first line always, so a line no rule above takes still moves the reader on.
      const para = [lines[i++]!, ...take((x) => !!x.trim() && !/^(#{1,4}\s|\||\d+\.\s|[-*]\s)/.test(x.trim()))];
      out.push(<p key={i} className="md-p">{inline(para.join(" "))}</p>);
    }
  }
  return <div className="md">{out}</div>;
}
