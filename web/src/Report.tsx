// Settings' About group (PLAN_1_0 0.5): the manual's link (anora.server.manual serves it at manual/, relative to the page,
// so under /p/<id>/ too) and "Save a problem report". The server writes the report (src/anora/report.py,
// POST /api/report) from what it knows and the renderer and settings this page sends (nothing else of the page: never
// the AI key or the person's CSS); the whole text is shown here, read-only, before Save downloads it or Copy puts it on
// the clipboard. Anora sends it nowhere: the person attaches it to an issue.
import { useState, type ReactNode } from "react";
import { api } from "./api";
import { safe, shown, type Theme } from "./settingsStore";
import "./report.css";

const FILE = "anora-problem-report.txt";

/** The browser's WebGL renderer, from a throwaway context (as App.tsx reads it for the software-WebGL line). */
function webglRenderer(): string {
  try {
    const gl = document.createElement("canvas").getContext("webgl2");
    if (!gl) return "no WebGL 2";
    const ext = gl.getExtension("WEBGL_debug_renderer_info");
    const r = String(gl.getParameter(ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return r;
  } catch {
    return "unknown";
  }
}

/** <AboutGroup>: the group as Settings shows it; theme is the theme the page shows. */
export function AboutGroup(props: { theme: Theme; announce: (text: string) => void; children?: ReactNode }) {
  const [text, setText] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function make() {
    setBusy(true);
    setProblem(null);
    const s = shown();
    try {
      const got = await api.report({
        renderer: webglRenderer(), theme: s.theme === "system" ? `system (${props.theme})` : s.theme, basemap: s.basemapSource,
        hexagons: s.hexagons, panels: s.panels, safe, browser: navigator.userAgent,
      });
      setText(got.text);
      props.announce("The problem report is shown in full: read it, then save or copy it.");
    } catch (e) {
      setProblem(`The report could not be made: ${(e as Error).message}.`);
    } finally {
      setBusy(false);
    }
  }

  function save() {
    const url = URL.createObjectURL(new Blob([text ?? ""], { type: "text/plain;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = FILE;
    a.click();
    URL.revokeObjectURL(url);
    props.announce(`Saved as ${FILE}.`);
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(text ?? "");
      props.announce("The problem report is on the clipboard.");
    } catch {
      setProblem("The clipboard is not available here: select the text in the box and copy it, or Save it.");
    }
  }

  return (
    <section className="settings-group" aria-labelledby="settings-about">
      <h3 id="settings-about">About</h3>
      <p className="note"><a className="link" href="manual/" target="_blank" rel="noopener">The manual</a>: installing, a first
        study, the six sections, what leaves this computer, backups, uninstalling and troubleshooting. Anora serves it from
        this computer; it opens in a new tab.</p>
      <p className="note">A problem report says which Anora, Python and system this is, this page&apos;s renderer and
        settings, the project&apos;s counts, whether Stata and R were found, the hosts in the network ledger and the end of
        Anora&apos;s own log. The home folder is written as ~, the project folder as &lt;project&gt;, and every dataset,
        variable, unit, file and label name as a placeholder. It is shown here in full first; Anora sends it nowhere.</p>
      <div className="settings-buttons">
        <button type="button" className="btn" disabled={busy} onClick={() => void make()}>
          {busy ? "Making the report…" : text === null ? "Save a problem report" : "Make it again"}</button>
      </div>
      {problem && <p className="settings-warn" role="alert">{problem}</p>}
      {text !== null && (
        <>
          <label className="visually-hidden" htmlFor="settings-report">The problem report</label>
          <textarea id="settings-report" className="settings-report" readOnly value={text} rows={16} spellCheck={false} />
          <div className="settings-buttons">
            <button type="button" className="btn btn-primary" onClick={save}>Save</button>
            <button type="button" className="btn" onClick={() => void copy()}>Copy</button>
          </div>
          <p className="note">Save writes {FILE} where your browser keeps downloads; attach it to an issue yourself.</p>
        </>
      )}
      {props.children}
    </section>
  );
}
