// The start screen ("the shelf", docs/VISION_1_0.md; PLAN_1_0 0.2): drawn when the page comes from `anora start`
// (src/anora/server/launcher.py marks its index.html with <meta name="anora-start">), never inside a project. The
// recent projects as cards, each drawing its own study area; Open the sample, New study and Open a folder, each a
// form under the actions; the sample, New study and a frame build run as jobs with their progress and a Cancel.
// Choosing a project mounts it under /p/<id>/ on the launcher and the page goes there (docs/SPEC_LAUNCHER.md); the
// launcher's /api/start routes stay at its root, where this page is, so apiUrl leaves them there.
import { useCallback, useEffect, useRef, useState } from "react";
import { apiUrl, WRITE_TOKEN } from "./api";
import { Mark } from "./Mark";
import { useTheme } from "./theme";
import "./start.css";

interface Card {
  path: string;
  opened?: string;
  found: boolean;
  name?: string;
  country?: string;
  provider?: string;
  built?: boolean;
  tests?: number | null;
  outline?: string | null;
  read_only?: string | null;
  problem?: string;
}
interface Provider { name: string; label: string; note: string }
interface Shelf { version: string; recent: Card[]; providers: Provider[]; home: string }
interface Job {
  id: string;
  state: "queued" | "running" | "done" | "failed" | "cancelled";
  progress: { step: string; text: string; done: number | null; total: number | null } | null;
  result: { path: string; checks?: "pass" | "fail"; name?: string } | null;
  error: string | null;
  ahead?: number;
}
interface Level { path: string; id_column: string; name_column: string; parent_column: string; name: string; columns: string[] | null; problem: string | null }

type Panel = "sample" | "new" | "folder" | null;

class Refused extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, body === undefined ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Anora": WRITE_TOKEN }, body: JSON.stringify(body),
  });
  const got = await r.json().catch(() => ({}));
  if (!r.ok) throw new Refused(typeof got.detail === "string" ? got.detail : `The start screen answered HTTP ${r.status}.`, r.status);
  return got as T;
}

/** The view an address from before the launcher holds (`anora open`'s ?level=...#unit=..., opened here because the
 * launcher took its port): it names no project, so it goes with the project chosen here (docs/SPEC_LAUNCHER.md). */
const VIEW = `${window.location.search}${window.location.hash}`;
const HELD_VIEW = /[?&#](?!safe(&|$))[^=&#]+/.test(VIEW);

const MB = (n: number) => (n / 1e6).toFixed(1);
const blankLevel = (): Level => ({ path: "", id_column: "", name_column: "", parent_column: "", name: "", columns: null, problem: null });

/** A running job: what it is doing, a bar when its size is known, and Cancel; onEnd gets the job when it stops. */
function JobLine({ id, onEnd }: { id: string; onEnd: (j: Job) => void }) {
  const [job, setJob] = useState<Job | null>(null);
  const [asked, setAsked] = useState(false);
  const end = useRef(onEnd);
  end.current = onEnd;
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.scrollIntoView({ block: "nearest" }); }, []);
  useEffect(() => {
    let live = true;
    let timer = 0;
    const poll = async () => {
      try {
        const j = await call<Job>(apiUrl(`/api/start/jobs/${id}`));
        if (!live) return;
        setJob(j);
        if (j.state === "queued" || j.state === "running") timer = window.setTimeout(poll, 250);
        else end.current(j);
      } catch (e) {
        if (live) end.current({ id, state: "failed", progress: null, result: null, error: (e as Error).message });
      }
    };
    void poll();
    return () => { live = false; window.clearTimeout(timer); };
  }, [id]);
  const p = job?.progress;
  const sized = p && p.done != null && p.total ? p : null;
  const text = job?.state === "queued" ? `Waiting for ${job.ahead ?? 1} job${job.ahead === 1 ? "" : "s"} ahead of it`
    : p?.text ?? "Starting";
  return (
    <div className="start-job" aria-live="polite" ref={box}>
      <p className="start-job-text">{asked ? `Cancelling: ${text}` : text}{sized && <span className="num"> · {MB(sized.done!)} of {MB(sized.total!)} MB</span>}</p>
      {sized
        ? <div className="start-bar" role="progressbar" aria-label="Downloaded" aria-valuemin={0} aria-valuemax={sized.total!} aria-valuenow={sized.done!}>
            <span style={{ width: `${Math.min(100, (100 * sized.done!) / sized.total!)}%` }} />
          </div>
        : <div className="progress" role="progressbar" aria-label={text} />}
      <button type="button" className="btn btn-small" disabled={asked} onClick={() => { setAsked(true); void call(apiUrl(`/api/start/jobs/${id}/cancel`), {}); }}>
        Cancel
      </button>
    </div>
  );
}

function CardView({ c, onOpen, onForget }: { c: Card; onOpen: (path: string) => void; onForget: (path: string) => void }) {
  if (!c.found) {
    return (
      <li className="start-card start-card-missing">
        <div className="start-outline" aria-hidden="true" />
        <p className="start-card-name">Not found</p>
        <p className="start-card-path" title={c.path}>at {c.path}</p>
        <button type="button" className="btn btn-small" onClick={() => onForget(c.path)}>Remove from the list</button>
      </li>
    );
  }
  const facts = [c.provider, c.country, c.built ? null : "frame not built", c.tests == null ? null : `${c.tests} test${c.tests === 1 ? "" : "s"}`]
    .filter(Boolean).join(" · ");
  return (
    <li className="start-card">
      <button type="button" className="start-card-open" onClick={() => onOpen(c.path)} aria-label={`Open ${c.name ?? c.path}`}>
        <svg className="start-outline" viewBox="0 0 100 100" aria-hidden="true" focusable="false">
          {c.outline && <path d={c.outline} />}
        </svg>
        <span className="start-card-name">{c.name ?? "A project"}</span>
        <span className="start-card-facts">{c.problem ?? facts}</span>
        <span className="start-card-path" title={c.path}>{c.path}</span>
      </button>
      {c.problem && <button type="button" className="btn btn-small" onClick={() => onForget(c.path)}>Remove from the list</button>}
    </li>
  );
}

export default function Start() {
  useTheme();          // the settings file's theme, as a project's page (it arrives after the first paint's copy)
  const [shelf, setShelf] = useState<Shelf | null>(null);
  const [panel, setPanel] = useState<Panel>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [job, setJob] = useState<{ id: string; kind: "sample" | "new" | "build" } | null>(null);
  const [unbuilt, setUnbuilt] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [folder, setFolder] = useState("");
  const [sampleTo, setSampleTo] = useState("");
  const [country, setCountry] = useState("");
  const [provider, setProvider] = useState("local");
  const [countryName, setCountryName] = useState("");
  const [addCountry, setAddCountry] = useState(true);
  const [h3, setH3] = useState("");
  const [studyTo, setStudyTo] = useState("");
  const [levels, setLevels] = useState<Level[]>([blankLevel()]);

  const load = useCallback(() => {
    call<Shelf>(apiUrl("/api/start")).then(setShelf, (e: Error) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  const open = async (path: string) => {
    setError(null); setNote(null); setUnbuilt(null);
    try {
      const got = await call<{ url: string }>(apiUrl("/api/start/open"), { path });
      window.location.assign(got.url + VIEW);
    } catch (e) {
      if (e instanceof Refused && e.status === 409) setUnbuilt(path);
      setError((e as Error).message);
    }
  };
  const forget = async (path: string) => {
    const got = await call<{ recent: Card[] }>(apiUrl("/api/start/forget"), { path });
    setShelf((s) => (s ? { ...s, recent: got.recent } : s));
  };
  const start = async (kind: "sample" | "new" | "build", path: string, body: unknown) => {
    setError(null); setNote(null); setAsking(true);
    try {
      const got = await call<{ job: string }>(path, body);
      setJob({ id: got.job, kind });
    } catch (e) { setError((e as Error).message); } finally { setAsking(false); }
  };
  const ended = (j: Job) => {
    const kind = job?.kind;
    setJob(null);
    load();
    if (j.state === "done" && j.result) {
      if (j.result.checks === "fail") {
        setNote(`The project is written at ${j.result.path}, but a frame check failed; open it to see which.`);
        setUnbuilt(null);
        setFolder(j.result.path);
        setPanel("folder");
      } else void open(j.result.path);
    } else if (j.state === "cancelled") {
      setNote(kind === "build" ? "Cancelled; the frame was not finished." : "Cancelled; nothing was kept.");
    } else setError(j.error ?? "The job stopped without saying why.");
  };
  const setLevel = (i: number, change: Partial<Level>) => setLevels((ls) => ls.map((l, k) => (k === i ? { ...l, ...change } : l)));
  const readColumns = async (i: number, path: string) => {
    if (!path.trim()) return;
    try {
      const got = await call<{ columns: string[] }>(apiUrl("/api/start/columns"), { path });
      setLevel(i, { columns: got.columns, problem: null });
    } catch (e) { setLevel(i, { columns: null, problem: (e as Error).message }); }
  };
  const choose = (p: Panel) => { setPanel((cur) => (cur === p ? null : p)); setError(null); setNote(null); };
  const busy = job !== null || asking;       // from the click on, so a double click asks for one job
  const home = shelf?.home ?? "";
  const sep = home.includes("\\") ? "\\" : "/";

  return (
    <main className="start">
      <header className="start-head">
        <div className="start-word"><Mark size={32} /><h1>Anora</h1></div>
        <span className="muted num">{shelf?.version}</span>
      </header>
      <div className="start-body">
        <nav className="start-actions" aria-label="Start">
          <button type="button" className="btn" aria-expanded={panel === "sample"} onClick={() => choose("sample")}>Open the sample</button>
          <button type="button" className="btn" aria-expanded={panel === "new"} onClick={() => choose("new")}>New study</button>
          <button type="button" className="btn" aria-expanded={panel === "folder"} onClick={() => choose("folder")}>Open a folder</button>
        </nav>
        <section className="start-shelf" aria-labelledby="start-recent">
          <h2 id="start-recent" className="start-h2">Recent</h2>
          {HELD_VIEW && <p className="note start-view">This address held a view of a project; the project you open here opens at that view.</p>}
          {shelf && shelf.recent.length === 0 && <p className="note">No project opened from here yet.</p>}
          <ul className="start-cards">
            {shelf?.recent.map((c) => <CardView key={c.path} c={c} onOpen={(p) => void open(p)} onForget={(p) => void forget(p)} />)}
          </ul>
        </section>
      </div>

      {panel === "folder" && (
        <form className="start-form" aria-label="Open a folder" onSubmit={(e) => { e.preventDefault(); void open(folder); }}>
          <label htmlFor="start-folder">The project's folder (the one holding anora.toml)</label>
          <div className="start-row">
            <input id="start-folder" type="text" value={folder} onChange={(e) => setFolder(e.target.value)} placeholder={`${home}${sep}my-study`} spellCheck={false} />
            <button type="submit" className="btn btn-primary" disabled={busy || !folder.trim()}>Open</button>
          </div>
        </form>
      )}

      {panel === "sample" && (
        <form className="start-form" aria-label="Open the sample" onSubmit={(e) => { e.preventDefault(); void start("sample", apiUrl("/api/start/sample"), { folder: sampleTo }); }}>
          <p className="note">A made-up country of 4 provinces and 48 districts, its datasets and a finished study, written on this computer with no network.</p>
          <label htmlFor="start-sample">A new or empty folder for it</label>
          <div className="start-row">
            <input id="start-sample" type="text" value={sampleTo} onChange={(e) => setSampleTo(e.target.value)} placeholder={`${home}${sep}anora-sample`} spellCheck={false} />
            <button type="submit" className="btn btn-primary" disabled={busy || !sampleTo.trim()}>Write the sample</button>
          </div>
        </form>
      )}

      {panel === "new" && shelf && (
        <form className="start-form" aria-label="New study" onSubmit={(e) => {
          e.preventDefault();
          void start("new", apiUrl("/api/start/new"), {
            folder: studyTo, country, provider, h3: h3 || null, add_country_level: addCountry, country_name: countryName,
            levels: levels.map(({ path, id_column, name_column, parent_column, name }) => ({ path, id_column, name_column, parent_column, name })),
          });
        }}>
          <fieldset className="start-step">
            <legend>1 Where</legend>
            <label htmlFor="start-country">Country, as its three-letter ISO code</label>
            <input id="start-country" type="text" value={country} maxLength={3} onChange={(e) => setCountry(e.target.value.toUpperCase())} placeholder="PAK" spellCheck={false} />
            <p className="start-label" id="start-source">Where the boundaries come from</p>
            <div role="radiogroup" aria-labelledby="start-source">
              {shelf.providers.map((p) => (
                <label key={p.name} className="start-choice">
                  <input type="radio" name="provider" value={p.name} checked={provider === p.name} onChange={() => setProvider(p.name)} />
                  <span><b>{p.label}</b> <span className="muted">{p.note}</span></span>
                </label>
              ))}
            </div>
          </fieldset>
          {provider === "local" && (
            <fieldset className="start-step">
              <legend>2 Your files, coarsest first</legend>
              <label htmlFor="start-cname">The country's name</label>
              <input id="start-cname" type="text" value={countryName} onChange={(e) => setCountryName(e.target.value)} />
              <label className="start-choice">
                <input type="checkbox" checked={addCountry} onChange={(e) => setAddCountry(e.target.checked)} />
                <span>The first file is not the country: add the country as the union of its units</span>
              </label>
              {levels.map((l, i) => (
                <div className="start-level" key={i} role="group" aria-label={`Level ${i + 1}`}>
                  <label htmlFor={`start-l${i}-path`}>Level {i + 1}: the file</label>
                  <input id={`start-l${i}-path`} type="text" value={l.path} spellCheck={false} placeholder={`${home}${sep}boundaries${sep}districts.gpkg`}
                    onChange={(e) => setLevel(i, { path: e.target.value, columns: null })} onBlur={(e) => void readColumns(i, e.target.value)} />
                  {l.problem && <p className="error" role="alert">{l.problem}</p>}
                  {l.columns && (
                    <div className="start-cols">
                      {([["id_column", "Id column"], ["name_column", "Name column"], ["parent_column", "Parent id column"]] as const).map(([k, label]) => (
                        <label key={k}>{label}
                          <select value={l[k]} onChange={(e) => setLevel(i, { [k]: e.target.value })}>
                            <option value="">{k === "parent_column" ? "none (the top level)" : "choose"}</option>
                            {k === "parent_column" && <option value="<containment>">the unit above that contains it</option>}
                            {l.columns!.map((c) => <option key={c} value={c}>{c}</option>)}
                          </select>
                        </label>
                      ))}
                      <label>Level name<input type="text" value={l.name} placeholder="district" onChange={(e) => setLevel(i, { name: e.target.value })} /></label>
                    </div>
                  )}
                  {levels.length > 1 && <button type="button" className="link" onClick={() => setLevels((ls) => ls.filter((_, k) => k !== i))}>Remove level {i + 1}</button>}
                </div>
              ))}
              <button type="button" className="btn btn-small" onClick={() => setLevels((ls) => [...ls, blankLevel()])}>Add a level</button>
            </fieldset>
          )}
          <fieldset className="start-step">
            <legend>{provider === "local" ? "3" : "2"} Hexagons and folder</legend>
            <label htmlFor="start-h3">H3 resolution (blank: the finest from 3 to 7 under the cell cap)</label>
            <input id="start-h3" type="number" min={1} max={15} value={h3} onChange={(e) => setH3(e.target.value)} />
            <label htmlFor="start-to">A new or empty folder for the study</label>
            <input id="start-to" type="text" value={studyTo} onChange={(e) => setStudyTo(e.target.value)} placeholder={`${home}${sep}my-study`} spellCheck={false} />
          </fieldset>
          <button type="submit" className="btn btn-primary" disabled={busy}>Build the study</button>
        </form>
      )}
      {(error || note || job) && (
        <div className="start-status">
          {error && <p className="error" role="alert">{error}</p>}
          {unbuilt && !job && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void start("build", apiUrl("/api/start/build"), { path: unbuilt })}>Build the frame</button>}
          {note && <p className="note" role="status">{note}</p>}
          {job && <JobLine id={job.id} onEnd={ended} />}
        </div>
      )}

    </main>
  );
}
