// The tests and runs a stopped server left (PLAN_1_0 RESUME), at the head of the Test section, each with Resume and
// Discard. Neither a test nor a run can be split: Resume runs it again from its beginning, on the data as it is now,
// and it is logged once (src/anora/server/resume_routes.py). Discard removes its checkpoint folder only. Nothing is
// drawn when there is none.
import { useEffect, useRef, useState } from "react";
import { pollJob, type Job, type TestId } from "./api";
import { resumeApi, when, whyStopped, type Unfinished } from "./resumeApi";

const LANG: Record<string, string> = { stata: "Stata", r: "R", python: "Python" };

/** What the job was, in words: a test's conjecture, or a run of a test's code. */
function what(u: Unfinished): string {
  if (u.kind === "test") {
    const spec = u.args.spec as { statement?: string } | undefined;
    return `The test "${spec?.statement ?? ""}"`;
  }
  const lang = u.kind.split(":")[1] ?? "";
  return `The ${LANG[lang] ?? lang} run of test #${String(u.args.id ?? "")}`;
}

export default function UnfinishedJobs(props: { announce: (t: string) => void; onRan: (id: TestId) => void }) {
  const [rows, setRows] = useState<Unfinished[]>([]);
  const [running, setRunning] = useState<{ id: string; job: Job | null } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  const load = () => { resumeApi.unfinished().then((r) => alive.current && setRows(r.jobs), () => undefined); };
  useEffect(load, []);

  async function resume(u: Unfinished) {
    setError(null);
    setRunning({ id: u.id, job: null });
    try {
      await resumeApi.resume(u.id);
      props.announce(`${what(u)} runs again from its beginning.`);
      const done = await pollJob(u.id, (j) => alive.current && setRunning({ id: u.id, job: j }), () => !alive.current);
      if (!done) return;
      setRunning(null);
      load();
      if (done.state !== "done") {
        setError(done.error ?? "it stopped again");
        return;
      }
      const id = u.kind === "test" ? (done.result as { id: TestId }).id : (u.args.id as TestId);
      props.announce(`${what(u)} is done.`);
      props.onRan(id);
    } catch (e) {
      setRunning(null);
      setError((e as Error).message);
      load();
    }
  }
  async function discard(u: Unfinished) {
    setError(null);
    try {
      await resumeApi.discard(u.id);
      props.announce(`${what(u)} discarded.`);
    } catch (e) { setError((e as Error).message); }
    load();
  }

  if (!rows.length && !running && !error) return null;
  return (
    <section className="cj-unfinished" aria-labelledby="cj-unfinished-title">
      <h3 id="cj-unfinished-title">Unfinished</h3>
      <p className="note">Anora stopped while these ran. Resume runs each again from its beginning, on the data as it is
        now, and logs it once; Discard forgets it and changes nothing else.</p>
      <ul className="cj-unfinished-list">
        {rows.map((u) => (
          <li key={u.id} data-job={u.id} data-kind={u.kind}>
            <p><b>{what(u)}</b> <span className="muted">stopped: {whyStopped(u.why)}{u.updated ? ` · ${when(u.updated)}` : ""}</span></p>
            {running?.id === u.id
              ? <p className="note" role="status">{running.job?.state === "queued" ? "Waiting its turn" : "Running again"}</p>
              : (
                <div className="cj-actions">
                  <button type="button" className="btn btn-small" disabled={running !== null} onClick={() => void resume(u)}>Resume</button>
                  <button type="button" className="btn btn-small" disabled={running !== null} onClick={() => void discard(u)}>Discard</button>
                </div>
              )}
          </li>
        ))}
      </ul>
      {error && <p className="error" role="alert">Not resumed: {error}</p>}
    </section>
  );
}
