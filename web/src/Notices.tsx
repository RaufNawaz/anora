// Settings, About's third-party notices (PLAN_1_0 0.5, the licence task; decision 9). The server serves this copy's
// THIRD_PARTY_NOTICES.txt and sbom.cdx.json beside the manual (anora.server.manual: the desktop app's own, else the
// wheel's), at manual/ relative to the page, so under /p/<id>/ too. The notices are shown here, read-only, rather
// than opened as a page: the desktop app's window has no back button, and a plain text page has no link back.
import { useState } from "react";

const NOTICES = "manual/THIRD_PARTY_NOTICES.txt";
const SBOM = "manual/sbom.cdx.json";

/** <NoticesAbout>: the notices shown on request, and the SBOM to save. */
export function NoticesAbout(props: { announce: (text: string) => void }) {
  const [text, setText] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function show() {
    setBusy(true);
    setProblem(null);
    try {
      const r = await fetch(NOTICES);
      const body = await r.text();
      if (r.ok) {
        setText(body);
        props.announce("The third-party notices are shown in full below.");
      } else {
        setProblem(r.status === 404 ? body.trim() : `The notices could not be read: the server answered ${r.status}.`);
      }
    } catch (e) {
      setProblem(`The notices could not be read: ${(e as Error).message}.`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="notices-about">
      <p className="note">The third-party software inside this copy of Anora, each part with its licence and the licence
        text it asks for, and the same parts as a software bill of materials (SBOM).</p>
      <div className="settings-buttons">
        <button type="button" className="btn" disabled={busy} onClick={() => void show()}>
          {busy ? "Reading…" : "Show the third-party notices"}</button>
      </div>
      {problem && <p className="settings-warn" role="alert">{problem}</p>}
      {text !== null && (
        <>
          <label className="visually-hidden" htmlFor="settings-notices">The third-party notices</label>
          <textarea id="settings-notices" className="settings-report" readOnly value={text} rows={16} spellCheck={false} />
          <p className="note"><a className="link" href={SBOM} download="sbom.cdx.json">Save the SBOM</a>: sbom.cdx.json,
            the same parts and their licences in CycloneDX 1.5.</p>
        </>
      )}
    </div>
  );
}
