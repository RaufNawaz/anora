// The Paper section (src/anora/paper, served by src/anora/server/paper_routes.py), one flow top to bottom:
// choose the tests, see their table and methods paragraph, write the paper (code/paper/main.tex in the Code view,
// compiled here when TeX is installed), export it for submission (the replication package with the paper in it).
// Every other output (plot, summary statistics, quantile and spatial models, checks, appendix) is under "More
// outputs". The server writes every word and figure; this view chooses, shows and downloads.
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { Check, Copy, Download, Eye, FileCode2, FileText, Package } from "lucide-react";
import { api, paperUrl, type Analyses, type Entry, type Exported, type Manuscript, type PaperPart, type PdfBuild, type TestId } from "./api";
import { capitalise, count, plural } from "./format";
import { Failure, Skeleton } from "./Panels";
import { toast } from "./Toasts";
import "./outputs.css";

type Fmt = "tex" | "md" | "docx" | "csv" | "svg";
const FMT_NAME: Record<Fmt, string> = { tex: "LaTeX", md: "Markdown", docx: "Word", csv: "CSV", svg: "SVG figure" };
type Params = Record<string, string | boolean | undefined>;

/** The Paper section: the four steps, then every other output folded away. */
export default function PaperView(props: { log: Analyses; announce: (t: string) => void; onCodeFile?: (path: string) => void }) {
  const ran = props.log.entries.filter((e) => !e.error);
  const [picked, setPicked] = useState<TestId[]>(() => ran.filter((e) => !e.cleared).map((e) => e.id));
  const [ci, setCi] = useState(false);
  const [stars, setStars] = useState(false);
  const [eform, setEform] = useState(false);
  // In the log's order, whatever order they were ticked in.
  const order = ran.filter((e) => picked.includes(e.id)).map((e) => e.id);
  const ids = order.map(String).join(",");
  const none = ids ? null : "Choose at least one test.";
  const one = ids && !ids.includes(",") ? null : "Choose exactly one test: the table describes its sample.";

  return (
    <div className="paper">
      <section className="paper-step" aria-labelledby="paper-tests">
        <h3 id="paper-tests"><span className="paper-step-n">1</span> Tests to report <span className="count num">{count(picked.length)} of {count(ran.length)}</span></h3>
        {!ran.length ? <p className="note">No test has run yet: run one under “Test”, and its table can be written here.</p> : (
          <TestPicks ran={ran} picked={picked} onPicked={setPicked} />
        )}
        {props.log.entries.length > ran.length && (
          <p className="note">{plural(props.log.entries.length - ran.length, "test")} that could not be estimated {props.log.entries.length - ran.length === 1 ? "is" : "are"} not
            offered; the appendix lists every test.</p>
        )}
        <details className="paper-fold">
          <summary>Table options</summary>
          <fieldset className="paper-options">
            <legend className="visually-hidden">Table options</legend>
            <label className="choice"><input type="radio" name="paper-se" checked={!ci} onChange={() => setCi(false)} /> Standard errors in parentheses</label>
            <label className="choice"><input type="radio" name="paper-se" checked={ci} onChange={() => setCi(true)} /> 95% confidence intervals</label>
            <label className="choice"><input type="checkbox" name="paper-stars" checked={stars} onChange={(e) => setStars(e.target.checked)} /> Significance stars</label>
            <label className="choice"><input type="checkbox" name="paper-eform" checked={eform} onChange={(e) => setEform(e.target.checked)} /> Poisson as rate ratios, exp(b)</label>
            <p className="note">Stars are off by default: the table gives each headline p and its Benjamini–Hochberg-adjusted p,
              which a star would only round. The exported table.tex is written with the defaults.</p>
          </fieldset>
        </details>
      </section>

      <section className="paper-step" aria-labelledby="paper-see">
        <h3 id="paper-see"><span className="paper-step-n">2</span> Table and methods</h3>
        <Part what="table" title="Results table" formats={["tex", "md", "docx", "csv"]} shows={["md", "tex"]} open="md"
          params={{ ids, ci, stars, eform }} blocked={none} announce={props.announce} />
        <Part what="methods" title="Methods paragraph" formats={["md", "tex"]} shows={["md", "tex"]} open="md" copy
          params={{ ids: ids || undefined }} announce={props.announce}
          about="Fixed sentences from the project's records; a choice it does not record is written “not recorded”." />
      </section>

      <section className="paper-step" aria-labelledby="paper-write">
        <h3 id="paper-write"><span className="paper-step-n">3</span> Write the paper</h3>
        <Write ids={order} announce={props.announce} onCodeFile={props.onCodeFile} />
        <Part what="numbers" title="Numbers as macros" formats={["tex", "csv"]} shows={["tex"]} params={{ ids: ids || undefined }}
          announce={props.announce} copy
          about="Every figure of the chosen tests as a LaTeX macro (numbers.tex, which main.tex reads), each with the log's hash: write \anora…N in the text, not the number, and it follows the log." />
      </section>

      <section className="paper-step" aria-labelledby="paper-submit">
        <h3 id="paper-submit"><span className="paper-step-n">4</span> Export for submission</h3>
        <Submit ids={order} announce={props.announce} />
      </section>

      <details className="paper-fold paper-more">
        <summary>More outputs: coefficient plot, summary statistics, quantile and spatial models, checks, appendix</summary>
        <Part what="coefplot" title="Coefficient plot" formats={["svg", "csv"]} shows={[]}
          params={{ ids }} blocked={none} announce={props.announce}
          about="Each explanatory variable's logged estimate with its 95% interval under the test's own standard errors; rows from different outcomes or models are on different scales." />
        <Part what="sumstats" title="Summary statistics" formats={["tex", "md", "docx", "csv"]} shows={["tex", "md"]}
          params={{ ids }} blocked={one}
          about="The outcome, explanatory variables and controls as the test entered them, over its units. Computed from the data, so refused if the data changed since the test ran."
          announce={props.announce} />
        <Part what="sumstats" name="correlations" title="Correlations" formats={["tex", "md", "docx", "csv"]} shows={["tex", "md"]}
          params={{ ids, corr: true }} blocked={one}
          about="Pearson correlations among the same variables over the same units (Stata's pwcorr), the lower triangle, without p-values."
          announce={props.announce} />
        <Part what="quantiles" title="Quantile regressions" formats={["tex", "md", "docx", "csv"]} shows={["tex", "md"]}
          params={{ ids }} blocked={ids && !ids.includes(",") ? null : "Choose exactly one OLS test."}
          about="The test at the 10th, 25th, 50th, 75th and 90th percentiles of the outcome beside its OLS coefficients (Stata's sqreg, R's rq). Computed from the data, so refused if the data changed since the test ran."
          announce={props.announce} />
        <Part what="spatial" title="Spatial models" formats={["tex", "md", "docx", "csv"]} shows={["tex", "md"]}
          params={{ ids }} blocked={ids && !ids.includes(",") ? null : "Choose exactly one OLS test."}
          about="The test beside its spatial lag (S2SLS), spatial error (GM), SLX and Spatial Durbin refits under its own neighbours (PySAL spreg's GM_Lag, GM_Error or GM_Error_Het, and GM_Lag with W x). Computed from the data, so refused if the data changed since the test ran."
          announce={props.announce} />
        <Part what="checks" title="Specification checks" formats={["tex", "md", "docx", "csv"]} shows={["tex", "md"]}
          params={{ ids }} blocked={ids ? null : "Choose at least one OLS test."}
          about="Each test's largest VIF, condition number, and the p of Breusch–Pagan, White, RESET and Jarque–Bera, one column per test (an appendix table). Computed from the data, so refused if the data changed since a test ran."
          announce={props.announce} />
        <Part what="appendix" title="Appendix: what was tried" formats={["tex", "md", "docx"]} shows={["md", "tex"]}
          params={{}} announce={props.announce}
          about="Every test in the log, hidden ones included and marked, with the disclosure sentence." />
      </details>
    </div>
  );
}

/** Step 3: code/paper/main.tex started from the template and opened in the Code view, and compiled here when TeX is
 * on the server's PATH (GET/POST /api/paper/manuscript, POST /api/paper/pdf, GET /api/paper/main.pdf). */
function Write(props: { ids: TestId[]; announce: (t: string) => void; onCodeFile?: (path: string) => void }) {
  const [man, setMan] = useState<Manuscript | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [built, setBuilt] = useState<PdfBuild | null>(null);
  // Each build's PDF at an address of its own, so the frame does not show the last one from the cache.
  const [n, setN] = useState(0);
  const alive = useRef(true);
  useEffect(() => () => {
    alive.current = false;
  }, []);
  const load = () => {
    setError(null);
    api.manuscript().then((m) => alive.current && setMan(m)).catch((e) => alive.current && setError(capitalise((e as Error).message)));
  };
  useEffect(load, []);

  async function start() {
    setBusy(true);
    try {
      const r = await api.startManuscript();
      if (!alive.current) return;
      load();
      props.announce(`${r.path} is written from the template.`);
      props.onCodeFile?.(r.path);
    } catch (e) {
      if (alive.current) setError(capitalise((e as Error).message));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function build() {
    setBusy(true);
    setError(null);
    props.announce("Building the PDF.");
    try {
      const r = await api.buildPdf(props.ids);
      if (!alive.current) return;
      setBuilt(r);
      setN((x) => x + 1);
      props.announce(r.ok ? "The PDF is built and shown." : "The PDF was not built; TeX's last lines are shown.");
    } catch (e) {
      if (alive.current) setError(capitalise((e as Error).message));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  if (error && !man) return <Failure text={`Whether the paper has a main file could not be read: ${error}`} onRetry={load} />;
  if (!man) return <Skeleton rows={2} />;
  return (
    <div className="paper-write">
      <p className="note">The paper's text is <code>{man.path}</code>, a LaTeX file you write in the Code view. It reads the
        table, the methods paragraph, the appendix and every number from the log (<code>\input{"{table}"}</code>,{" "}
        <code>\input{"{numbers}"}</code>), so the text always shows the logged numbers. Save it there (Ctrl+S) before building.</p>
      <div className="cj-actions">
        {!man.exists
          ? <button type="button" className="btn btn-primary paper-start" disabled={busy} onClick={() => void start()}>
            <FileCode2 size={15} aria-hidden="true" /> Start main.tex from the template</button>
          : <button type="button" className="btn btn-primary paper-open" onClick={() => props.onCodeFile?.(man.path)}>
            <FileCode2 size={15} aria-hidden="true" /> Open main.tex in the editor</button>}
        {man.exists && man.tex && (
          <button type="button" className="btn paper-build" disabled={busy || !props.ids.length} onClick={() => void build()}>
            <FileText size={15} aria-hidden="true" /> {busy ? "Building the PDF…" : built ? "Build the PDF again" : "Build the PDF"}</button>
        )}
      </div>
      {!man.tex && (
        <p className="note paper-notex">No TeX is installed where Anora runs (it looked for {man.places.join(", ")}), so the PDF
          cannot be built here. Install TeX Live, MiKTeX or Tectonic, restart Anora and reload the page; until then the export below
          holds main.tex and every file it reads, to compile anywhere (Overleaf included).</p>
      )}
      {man.tex && !props.ids.length && <p className="note">Choose at least one test: main.tex reads its table.</p>}
      {error && <Failure text={error} />}
      <div aria-live="polite">
        {built && !busy && (built.ok
          ? <>
            <iframe className="paper-pdf" title="The paper as PDF" src={`/api/paper/main.pdf?build=${n}`} />
            <p><a className="btn btn-small" href={`/api/paper/main.pdf?build=${n}`} target="_blank" rel="noreferrer">
              <Eye size={14} aria-hidden="true" /> Open the PDF in a tab</a></p>
          </>
          : <>
            <p className="note">The PDF was not built with {built.tex ?? "TeX"}. Its last lines:</p>
            <pre className="cj-codeblock paper-code" tabIndex={0} aria-label="TeX's output"><code>{built.log}</code></pre>
          </>)}
      </div>
    </div>
  );
}

/** Step 4: the replication package with the paper in it (POST /api/export with the chosen tests), as a zip. */
function Submit(props: { ids: TestId[]; announce: (t: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<Exported | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function go() {
    setBusy(true);
    setError(null);
    props.announce("Building the export for submission.");
    try {
      const r = await api.exportPackage(props.ids);
      setDone(r);
      props.announce(`The export is built: ${count(r.included.length)} files. Its download link is below.`);
      toast(`Export for submission built: ${r.name}.zip`);
    } catch (e) {
      setError(capitalise((e as Error).message));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="paper-submit">
      <p className="note">One zip for the journal and its data editor: main.tex with the table, methods, appendix and
        numbers it reads (numbers.csv too) and the coefficient plot; the code of every test in Stata, R and Python; the data
        matched to units; the log; a README in the AEA template's sections that says how to rebuild the paper; and
        MANIFEST.sha256 with every file's SHA-256. No journal's own format is applied.</p>
      <div className="cj-actions">
        <button type="button" className="btn btn-primary paper-export" disabled={busy || !props.ids.length} onClick={() => void go()}>
          <Package size={15} aria-hidden="true" /> {busy ? "Building the export…" : done ? "Export again" : "Export for submission"}</button>
        {done && !busy && <a className="btn paper-export-download" href={done.download} download>
          <Download size={15} aria-hidden="true" /> Download {done.name}.zip</a>}
      </div>
      <div role="status" aria-live="polite">
        {busy && <><div className="progress" aria-hidden="true" /><p className="note">Writing the files and the zip; this takes a moment with many tests.</p></>}
        {done && !busy && <p className="export-done">Built {done.name}: {count(done.included.length)} files in the zip.</p>}
      </div>
      {error && <Failure text={error} />}
    </div>
  );
}

/** The tests that ran, each a checkbox (Paper's and Figures' choice of tests). */
export function TestPicks(props: { ran: Entry[]; picked: TestId[]; onPicked: (f: (p: TestId[]) => TestId[]) => void }) {
  return (
    <ul className="paper-tests" aria-label="Tests in the table">
      {props.ran.map((e) => (
        <li key={e.id}>
          <label className="choice">
            <input type="checkbox" checked={props.picked.includes(e.id)} value={String(e.id)}
              onChange={(ev) => props.onPicked((p) => (ev.target.checked ? [...p, e.id] : p.filter((x) => x !== e.id)))} />
            <span className="paper-test-id num">#{e.id}</span>
            <span className="paper-test-text">{e.statement || "(no statement)"}</span>
            {e.cleared && <span className="tag">hidden</span>}
          </label>
        </li>
      ))}
    </ul>
  );
}

/** One output: its options, a preview fetched on request (GET /api/paper/{part}?format=), and its downloads. */
function Part(props: {
  what: PaperPart;
  title: string;
  about?: string;
  formats: Fmt[];
  /** The formats that can be previewed here. */
  shows: Fmt[];
  params: Params;
  /** Why it cannot be written now (null: it can). */
  blocked?: string | null;
  copy?: boolean;
  /** For element ids when two parts share what. */
  name?: string;
  /** The format shown from the start (the flow's table and methods), else none until asked. */
  open?: Fmt;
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
    if (!shown || props.blocked) return;
    let stale = false;
    setText(null);
    setError(null);
    api.paper(props.what, { ...props.params, format: shown }).then((t) => !stale && setText(t))
      .catch((e) => !stale && setError(capitalise((e as Error).message)));
    return () => {
      stale = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown, key, attempt, props.blocked]);

  async function copy() {
    if (text === null) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
      props.announce(`The ${props.title.toLowerCase()} is copied.`);
    } catch {
      props.announce("The browser did not allow copying; select the text instead.");
    }
  }

  const id = `paper-${props.name ?? props.what}`;
  return (
    <section className={`paper-part ${id}`} aria-labelledby={`${id}-title`}>
      <h4 id={`${id}-title`}>{props.title}</h4>
      {props.about && <p className="note">{props.about}</p>}
      <div className="cj-actions" role="group" aria-label={`${props.title}: preview and download`}>
        {props.shows.length > 0 && <span className="paper-group-label" aria-hidden="true">Show</span>}
        {props.shows.map((f) => (
          <button key={f} type="button" className="btn btn-small paper-preview" aria-pressed={shown === f} disabled={!!props.blocked}
            onClick={() => setShown(shown === f ? null : f)}><Eye size={14} aria-hidden="true" /> {FMT_NAME[f]}</button>
        ))}
        <span className="paper-group-label" aria-hidden="true">Download</span>
        {props.formats.map((f) => (props.blocked
          ? <button key={f} type="button" className="btn btn-small" disabled><Download size={14} aria-hidden="true" /> {FMT_NAME[f]}</button>
          : <a key={f} className="btn btn-small paper-download" data-format={f} download
            href={paperUrl(props.what, { ...props.params, format: f, download: true })}><Download size={14} aria-hidden="true" /> {FMT_NAME[f]}</a>))}
        {props.copy && shown && (
          <button type="button" className="btn btn-small paper-copy" disabled={text === null} onClick={() => void copy()}>
            {copied ? <><Check size={14} aria-hidden="true" /> <span className="cj-copied">Copied</span></>
              : <><Copy size={14} aria-hidden="true" /> Copy {FMT_NAME[shown]}</>}</button>
        )}
      </div>
      {props.blocked && <p className="note">{props.blocked}</p>}
      {shown && !props.blocked && (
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

// --- a small Markdown reader: headings, paragraphs, lists and pipe tables, **bold**; React elements only ---

/** A line's cells: split on the pipes the server does not escape (it writes a cell's own | as \|). */
function cells(line: string): string[] {
  return line.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
}

function inline(s: string): ReactNode {
  return s.split(/(\*\*[^*]+\*\*)/).map((part, i) => (part.startsWith("**") && part.endsWith("**") && part.length > 4
    ? <b key={i}>{part.slice(2, -2)}</b> : <Fragment key={i}>{part}</Fragment>));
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
