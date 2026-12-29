// Ready to submit (PLAN_1_0 0.4, docs/VISION_1_0.md Move 6): one button that builds the replication package, checks
// a copy in a clean folder with its own verify_package.py and with `anora verify` in every language installed, and
// shows the referee's view the server writes by fixed rules (POST /api/export/submit, anora.export.submit).
import { useState } from "react";
import { Download, PackageCheck } from "lucide-react";
import { apiUrl, request, WRITE_TOKEN } from "./api";
import { Failure } from "./Panels";
import { Markdown } from "./Paper";
import "./submit.css";

interface Check { by: string; check: string; result: "PASS" | "FAIL" | "WARN" | "SKIP"; detail: string }
interface Ready { name: string; download: string; report_download: string; ok: boolean; checks: Check[]; care: string[]; report: string }

const MARK = { PASS: "✓", FAIL: "✗", WARN: "!", SKIP: "–" } as const;

/** The chips' words: a check and, for a run, its language. */
function chip(c: Check): string {
  const lang = /^run (\w+)$/.exec(c.check)?.[1];
  const name = lang ? { python: "Python", r: "R", stata: "Stata" }[lang] ?? lang : c.check;
  return c.result === "SKIP" && lang ? `${name} not found` : name;
}

export default function Submit(props: { announce: (t: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<Ready | null>(null);

  async function go() {
    setBusy(true);
    setError(null);
    props.announce("Building the replication package and checking it in a clean folder.");
    try {
      // A write (the launch's token); no time limit: a rerun in Stata or R takes as long as it takes.
      const r = await request<Ready>("POST", apiUrl("/api/export/submit"), { headers: { "X-Anora": WRITE_TOKEN } }, null);
      setRes(r);
      props.announce(r.ok ? "The package is built and every check passed." : "The package is built; a check failed.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const anora = res?.checks.filter((c) => c.by === "anora verify") ?? [];
  const bare = res?.checks.filter((c) => c.by === "verify_package.py") ?? [];
  return (
    <section className="paper-part paper-submit" aria-labelledby="paper-submit-title">
      <h3 id="paper-submit-title">Ready to submit</h3>
      <p className="note">Builds the replication package, checks a copy in a clean folder as a referee would (its own
        verify_package.py, then anora verify in every language installed), and writes the referee’s view by fixed
        rules. Anora fetches nothing; a Stata or R run may use the network on its own, and the network ledger lists
        it.</p>
      <div className="cj-actions" role="group" aria-label="Ready to submit">
        <button type="button" className="btn btn-small paper-submit-go" onClick={() => void go()} disabled={busy} aria-busy={busy}>
          <PackageCheck size={14} aria-hidden="true" /> {busy ? "Building and verifying…" : "Build and verify"}</button>
        {res && <a className="btn btn-small" download href={apiUrl(res.download)}><Download size={14} aria-hidden="true" /> Package (.zip)</a>}
        {res && <a className="btn btn-small" download href={apiUrl(res.report_download)}><Download size={14} aria-hidden="true" /> Referee’s view (.md)</a>}
      </div>
      {error && <Failure text={error} onRetry={() => void go()} />}
      {res && (
        <div className="paper-out" aria-live="polite">
          <p className="note paper-submit-line">
            {[...bare.filter((c) => c.check !== "python"), ...anora.filter((c) => c.check.startsWith("run ") || c.check === "plan")]
              .map((c) => <span key={`${c.by}-${c.check}`} className="tag" title={c.detail} data-result={c.result}>{MARK[c.result]} {chip(c)}</span>)}
          </p>
          <Markdown text={res.report.split("\n").filter((l) => !l.startsWith("# ")).join("\n")} />
        </div>
      )}
    </section>
  );
}
