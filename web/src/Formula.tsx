// The formula box (docs/SPEC_WORKBENCH.md, project C): type `name = expression`, see it typeset (KaTeX, from the
// server's LaTeX), where it goes wrong, its values on the data, and insert the line of code that makes it. The box
// makes no variable itself: the inserted line does, when the file runs and the variable is kept.
import { useEffect, useId, useMemo, useState } from "react";
import katex from "katex";
import "katex/dist/katex.min.css";
import { Check, Copy, X } from "lucide-react";
import { count } from "./format";
import { fn } from "./ResultCard";
import { formulaApi, type FormulaCheck, type FormulaPreview, type Language } from "./formulaApi";
import "./outputs.css";
import "./formula.css";

const LANGUAGE = { stata: "Stata", r: "R", python: "Python" } as const;

export function FormulaBox({ unit, language, onInsert, onClose }: {
  unit: string; language: Language; onInsert: (line: string) => void; onClose: () => void;
}) {
  const id = useId();
  const [text, setText] = useState("");
  const [check, setCheck] = useState<FormulaCheck | null>(null);
  const [preview, setPreview] = useState<FormulaPreview | null>(null);
  const [problem, setProblem] = useState<string | null>(null);     // the server's refusal or failure
  const [copied, setCopied] = useState(false);

  // Check, then preview, a quarter second after the typing stops; an answer for older text is dropped.
  useEffect(() => {
    if (!text.trim()) { setCheck(null); setPreview(null); setProblem(null); return; }
    let stale = false;
    const t = window.setTimeout(() => void (async () => {
      try {
        const c = await formulaApi.check(text, unit);
        if (stale) return;
        setCheck(c);
        setProblem(null);
        const p = c.ok ? await formulaApi.preview(text, unit) : null;   // 403 for a blinded outcome
        if (!stale) setPreview(p);
      } catch (e) {
        if (!stale) { setPreview(null); setProblem((e as Error).message); }
      }
    })(), 250);
    return () => { stale = true; window.clearTimeout(t); };
  }, [text, unit]);

  const typeset = useMemo(() => check?.latex ? katex.renderToString(check.latex, { displayMode: true, throwOnError: false }) : null,
    [check?.latex]);
  const line = check?.ok && check.code ? check.code[language] : null;
  const at = check?.error?.at ?? null;

  async function copyLatex() {
    try {
      await navigator.clipboard.writeText(check!.latex!);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setProblem("The clipboard is not available here: select the LaTeX below the formula and copy it.");
    }
  }

  return (
    <section className="fx-box" aria-labelledby={`${id}-title`}
      onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } }}>
      <header className="fx-head">
        <h3 id={`${id}-title`}>Formula</h3>
        <button type="button" className="icon-btn" aria-label="Close the formula box" onClick={onClose}><X size={16} aria-hidden="true" /></button>
      </header>
      <div className="field">
        <label htmlFor={`${id}-text`}>A new variable, as <code>name = expression</code></label>
        <input id={`${id}-text`} className="fx-input" value={text} autoFocus spellCheck={false} autoComplete="off"
          placeholder="lit_gap = male_lit - female_lit" aria-invalid={check ? !check.ok : undefined}
          aria-describedby={`${id}-help${check?.error ? ` ${id}-err` : ""}`}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && line) onInsert(line); }} />
      </div>
      <p id={`${id}-help`} className="note">Numbers, variables, <code>+ - * / ^</code>, brackets, comparisons (1 or 0),{" "}
        <code>if(c, a, b)</code>, <code>log log1p asinh exp sqrt abs min max</code>, and over all the units{" "}
        <code>z mean sd rank share</code> (x over its total), and <code>missing(x)</code>. A missing value in gives
        missing out, and so do division by zero and the log of 0 or less; <code>z</code>, <code>mean</code>,{" "}
        <code>sd</code>, <code>rank</code> and <code>share</code> leave missing values out, as Stata’s egen does.</p>

      <div aria-live="polite">
        {typeset && <div className="fx-typeset" dangerouslySetInnerHTML={{ __html: typeset }} />}
        {check?.error && (
          <div id={`${id}-err`} className="fx-error">
            <p className="error">{check.error.message}{at !== null ? ` (character ${at + 1})` : ""}</p>
            {at !== null && <pre className="fx-caret" aria-hidden="true">{`${text}\n${" ".repeat(at)}^`}</pre>}
          </div>
        )}
        {problem && <p className="error">{problem}</p>}
        {preview && <Preview p={preview} unit={unit} />}
      </div>

      {line && <pre className="fx-code" aria-label={`The ${LANGUAGE[language]} code`}><code>{line}</code></pre>}
      <div className="fx-actions">
        <button type="button" className="btn btn-small btn-primary" disabled={!line} onClick={() => line && onInsert(line)}>
          Insert {LANGUAGE[language]}</button>
        <button type="button" className="btn btn-small" disabled={!check?.latex} onClick={() => void copyLatex()}>
          {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
          {copied ? "Copied" : "Copy as LaTeX"}</button>
      </div>
    </section>
  );
}

/** Units with a value and without, the range and the mean, and a small histogram as Explore draws one. */
function Preview({ p, unit }: { p: FormulaPreview; unit: string }) {
  const top = Math.max(1, ...p.bins.map((b) => b.n));
  const W = 280, H = 56, w = W / Math.max(1, p.bins.length);
  return (
    <div className="fx-preview">
      <p className="fx-stats">{count(p.n)} with a value, {count(p.missing)} missing
        {p.n > 0 && <> · min {fn(p.min)} · mean {fn(p.mean)} · max {fn(p.max)}</>}</p>
      {p.bins.length > 0 && (
        <svg className="fx-hist ex" viewBox={`0 0 ${W} ${H + 1}`} role="img"
          aria-label={`Histogram over the ${unit} level: ${p.bins.length} bars from ${fn(p.bins[0]!.lo)} to ${fn(p.bins[p.bins.length - 1]!.hi)}`}>
          {p.bins.map((b, i) => b.n > 0 && (
            <rect key={i} className="ex-bar" x={i * w + 0.5} y={H - (b.n / top) * H} width={Math.max(1, w - 1)}
              height={(b.n / top) * H} rx={Math.min(2, w / 3)}><title>{`${fn(b.lo)} to ${fn(b.hi)}: ${count(b.n)}`}</title></rect>
          ))}
          <line className="ex-base" x1={0} x2={W} y1={H + 0.5} y2={H + 0.5} />
        </svg>
      )}
    </div>
  );
}
