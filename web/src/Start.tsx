// The start screen ("the shelf", docs/VISION_1_0.md; PLAN_1_0 0.2): drawn when the page comes from `anora start`
// (src/anora/server/launcher.py marks its index.html with <meta name="anora-start">), never inside a project. The
// recent projects as cards, each drawing its own study area; Open the sample, New study and Open a folder, each a
// form under the actions; the sample, New study and a frame build run as jobs with their progress and a Cancel. New
// study is four steps (docs/VISION_1_0.md): Where, then the boundaries read (a job); Parts, the level-0 rows each
// ticked and the study's label; Hexagons, each resolution offered with its count over the parts ticked and the map's
// data, before one is chosen (src/anora/server/study_steps.py); Build. Steps 1 to 3 each collapse to a line with
// Change when done (step 1 once read, 2 and 3 on their Done). Verify a package runs Anora's own
// verify_package.py on a replication package's folder or .zip (src/anora/server/package_check.py) and lists each
// check's PASS, FAIL or SKIP with its reason; nothing is opened or written.
// Choosing a project mounts it under /p/<id>/ on the launcher and the page goes there (docs/SPEC_LAUNCHER.md); the
// launcher's /api/start routes stay at its root, where this page is, so apiUrl leaves them there.
import { useCallback, useEffect, useRef, useState } from "react";
import { apiUrl, WRITE_TOKEN } from "./api";
import { waitingText, when, whyStopped, type Limit, type Unfinished } from "./resumeApi";
import { Mark } from "./Mark";
import { useTheme } from "./theme";
import { Lead } from "./Why";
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
  kind?: { kind: "student" | "lab" | "course"; title: string };
}
/** A course's project, as the folder says (anora.course.kind): copies of the sample share its name. */
const KIND = { student: "A student's project", lab: "A course's lab", course: "A course's project" };
const folderName = (path: string) => path.split(/[\\/]/).filter(Boolean).pop() ?? path;
/** The folder's own name, then where it is: a card's path is cut at its end, so the name comes first. */
function Where({ path, at }: { path: string; at?: boolean }) {
  const name = folderName(path);
  const parent = path.slice(0, path.lastIndexOf(name)).replace(/[\\/]+$/, "");
  return (
    <span className="start-card-path" title={path}>
      {at ? "at " : ""}<span className="start-card-folder">{name}</span>{parent && ` in ${parent}`}
    </span>
  );
}
interface Provider { name: string; label: string; note: string }
interface Shelf { version: string; recent: Card[]; providers: Provider[]; home: string }
interface Job {
  id: string;
  /** waiting: a limit waited out before it runs again by itself; stopped: by a limit or Stop, with Resume; discarded:
   * the page's own word for a stopped job whose checkpoint Discard removed (PLAN_1_0 RESUME). */
  state: "queued" | "running" | "waiting" | "stopped" | "done" | "failed" | "cancelled" | "discarded";
  progress: { step: string; text: string; done: number | null; total: number | null } | null;
  result: ({ path: string; checks?: "pass" | "fail"; name?: string } & Partial<Read>) | null;
  error: string | null;
  ahead?: number;
  wait?: number | null;
  limit?: Limit | null;
  tries?: number;
  resumable?: boolean;
  restarts?: boolean;
}
interface Level { path: string; id_column: string; name_column: string; parent_column: string; name: string; columns: string[] | null; problem: string | null }
/** POST /api/start/hexagons, and the hexagons step 1 found over every part (study_steps.hexagons). */
interface Hexagons {
  area_km2: number; default: number; cap: number; bytes_per_hexagon: number; exact_max: number;
  rows: { res: number; cells: number; counted: boolean; mean_cell_km2: number; map_bytes: number }[];
}
/** What step 1's job read (study_steps.read_job). */
interface Read {
  study: string; country: string; country_name: string; provider: string;
  levels: { level: number; name: string; name_plural: string }[];
  parts: { id: string; name: string; n_level1: number; area_km2: number }[];
  hexagons: Hexagons;
}

/** What Verify a package's job found (package_check.verify_job): the script's rows and the lines after them. */
interface Verified { package: string; rows: { check: string; result: "PASS" | "FAIL" | "SKIP"; detail: string }[]; summary: string[]; code: number }

type Panel = "sample" | "new" | "folder" | "verify" | null;
type Kind = "sample" | "new" | "build" | "parts" | "verify";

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
const nf = new Intl.NumberFormat("en-US");
const n0 = (x: number) => nf.format(Math.round(x));
/** Bytes in words: "33 KB", "1.6 MB". */
const size = (b: number) => (b < 1e6 ? `${n0(b / 1e3)} KB` : `${(b / 1e6).toFixed(1)} MB`);
const sq = (km2: number) => (km2 < 10 ? `${km2.toFixed(1)} km²` : `${n0(km2)} km²`);
/** A stopped job's line: the server's error says "Stopped ..." itself, a limit's does not; one full stop. */
const stoppedText = (error: string | null | undefined) => {
  const said = error ?? "Stopped before it finished.";
  const line = /^Stopped\b/.test(said) ? said : `Stopped: ${said}`;
  return /[.!?]$/.test(line) ? line : `${line}.`;
};
/** After Discard: step 1's files were in its checkpoint and went with it; a frame build's stay in build/sources/. */
const discardedNote = (frameBuild: boolean) =>
  frameBuild ? "Discarded. The files it had fetched stay in the project's build/sources/." : "Discarded: what it had fetched was removed.";
const blankLevel = (): Level => ({ path: "", id_column: "", name_column: "", parent_column: "", name: "", columns: null, problem: null });

/** A running job: what it is doing, a bar when its size is known, and Cancel; onEnd gets the job when it stops. A
 * limit it waits out shows the countdown and Stop; stopped by a limit or Stop, it shows Resume and Discard. */
function JobLine({ id, onEnd }: { id: string; onEnd: (j: Job) => void }) {
  const [job, setJob] = useState<Job | null>(null);
  const [asked, setAsked] = useState(false);
  const [round, setRound] = useState(0);       // a new round of polling after Resume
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
        if (j.state === "queued" || j.state === "running" || j.state === "waiting") timer = window.setTimeout(poll, 250);
        else if (!(j.state === "stopped" && j.resumable)) end.current(j);
      } catch (e) {
        if (live) end.current({ id, state: "failed", progress: null, result: null, error: (e as Error).message });
      }
    };
    void poll();
    return () => { live = false; window.clearTimeout(timer); };
  }, [id, round]);
  const act = async (what: "stop" | "resume" | "discard") => {
    try {
      await call(apiUrl(`/api/start/jobs/${id}/${what}`), {});
      if (what === "resume") { setAsked(false); setRound((r) => r + 1); }
      if (what === "discard" && job) end.current({ ...job, state: "discarded" });
    } catch (e) { end.current({ id, state: "failed", progress: null, result: null, error: (e as Error).message }); }
  };
  if (job?.state === "waiting" || job?.state === "stopped") {
    const waiting = job.state === "waiting";
    return (
      <div className="start-job start-job-limited" aria-live="polite" ref={box} data-state={job.state}>
        <p className="start-job-text">{waiting ? waitingText(job.limit, job.wait, job.tries)
          : `${stoppedText(job.error)} ${job.restarts ? "Resume starts it again from its beginning." : "Resume continues from what it had finished."}`}</p>
        {waiting
          ? <button type="button" className="btn btn-small" onClick={() => void act("stop")}>Stop</button>
          : <>
              <button type="button" className="btn btn-small btn-primary" onClick={() => void act("resume")}>Resume</button>
              <button type="button" className="btn btn-small" onClick={() => void act("discard")}>Discard</button>
            </>}
      </div>
    );
  }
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
        <p className="start-card-where"><Where path={c.path} at /></p>
        <button type="button" className="btn btn-small" onClick={() => onForget(c.path)}>Remove from the list</button>
      </li>
    );
  }
  const facts = [c.provider, c.country, c.built ? null : "frame not built", c.tests == null ? null : `${c.tests} test${c.tests === 1 ? "" : "s"}`]
    .filter(Boolean).join(" · ");
  const kind = c.kind ? `${KIND[c.kind.kind]}${c.kind.title ? `: ${c.kind.title}` : ""}` : null;
  return (
    <li className="start-card">
      <button type="button" className="start-card-open" onClick={() => onOpen(c.path)} aria-label={`Open ${c.name ?? "a project"}${kind ? `, ${kind}` : ""}, in the folder ${folderName(c.path)}`}>
        <svg className="start-outline" viewBox="0 0 100 100" aria-hidden="true" focusable="false">
          {c.outline && <path d={c.outline} />}
        </svg>
        <span className="start-card-name">{c.name ?? "A project"}</span>
        {kind && <span className="start-card-kind">{kind}</span>}
        <span className="start-card-facts">{c.problem ?? facts}</span>
        <Where path={c.path} />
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
  const [job, setJob] = useState<{ id: string; kind: Kind } | null>(null);
  // Jobs a limit or the start screen stopping left, with their checkpoints (PLAN_1_0 RESUME): Resume or Discard.
  const [unfinished, setUnfinished] = useState<Unfinished[]>([]);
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
  // Steps 2 and 3: the boundaries read, the parts ticked (every one at first), the label, the hexagons over the parts.
  const [read, setRead] = useState<Read | null>(null);
  const [ticked, setTicked] = useState<string[]>([]);
  const [label, setLabel] = useState("");
  const [hexes, setHexes] = useState<Hexagons | null>(null);
  const [hexError, setHexError] = useState<string | null>(null);
  // Steps 2 and 3 done: each then one line with Change (docs/VISION_1_0.md "New study").
  const [partsDone, setPartsDone] = useState(false);
  const [hexDone, setHexDone] = useState(false);
  const [pkg, setPkg] = useState("");
  const [verified, setVerified] = useState<Verified | null>(null);
  useEffect(() => {
    if (!read) return;
    setHexError(null);
    if (!ticked.length) { setHexes(null); return; }
    if (ticked.length === read.parts.length) { setHexes(read.hexagons); return; }
    let live = true;
    setHexes(null);
    const t = window.setTimeout(() => {
      call<Hexagons>(apiUrl("/api/start/hexagons"), { study: read.study, level0: ticked })
        .then((h) => live && setHexes(h), (e: Error) => live && setHexError(e.message));
    }, 250);
    return () => { live = false; window.clearTimeout(t); };
  }, [read, ticked]);
  // A resolution no longer offered for the parts ticked (finer ones come and go with the area) is not kept.
  useEffect(() => {
    if (hexes && h3 && !hexes.rows.some((r) => String(r.res) === h3)) setH3("");
  }, [hexes, h3]);
  const h3Shown = h3 === "" || !!hexes?.rows.some((r) => String(r.res) === h3);
  const chosen = hexes?.rows.find((r) => r.res === (h3 ? Number(h3) : hexes.default));

  const load = useCallback(() => {
    call<Shelf>(apiUrl("/api/start")).then(setShelf, (e: Error) => setError(e.message));
    call<{ jobs: Unfinished[] }>(apiUrl("/api/start/unfinished")).then((r) => setUnfinished(r.jobs), () => undefined);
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
  const start = async (kind: Kind, path: string, body: unknown) => {
    setError(null); setNote(null); setAsking(true);
    try {
      const got = await call<{ job: string }>(path, body);
      setJob({ id: got.job, kind });
    } catch (e) { setError((e as Error).message); } finally { setAsking(false); }
  };
  const ended = (j: Job) => {
    const kind = job?.kind;
    setJob(null);
    if (j.state === "discarded") {
      setNote(discardedNote(kind === "build")); load();
      return;
    }
    if (kind === "parts") {
      if (j.state === "done" && j.result?.study) {
        const r = j.result as unknown as Read;
        setRead(r);
        setTicked(r.parts.map((p) => p.id));
        setH3(""); setPartsDone(false); setHexDone(false);
      } else if (j.state === "cancelled") setNote("Cancelled; nothing was kept.");
      else setError(j.error ?? "The boundaries could not be read.");
      return;
    }
    if (kind === "verify") {
      if (j.state === "done" && j.result) setVerified(j.result as unknown as Verified);
      else if (j.state === "cancelled") setNote("Cancelled; nothing was checked.");
      else setError(j.error ?? "The package could not be checked.");
      return;
    }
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
  /** Resume a job a restart left: step 1's read opens New study with its country and source; a frame build its line. */
  const resumeLeft = async (u: Unfinished) => {
    const spec = u.args.spec as { country?: string; provider?: string } | undefined;
    if (u.kind === "new-study-parts") {
      setPanel("new"); setRead(null); setCountry(spec?.country ?? ""); setProvider(spec?.provider ?? "local");
    }
    await start(u.kind === "frame-build" ? "build" : "parts", apiUrl(`/api/start/jobs/${u.id}/resume`), {});
    load();
  };
  const discardLeft = async (u: Unfinished) => {
    try { await call(apiUrl(`/api/start/jobs/${u.id}/discard`), {}); setNote(discardedNote(u.kind === "frame-build")); }
    catch (e) { setError((e as Error).message); }
    load();
  };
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
          <button type="button" className="btn" aria-expanded={panel === "verify"} onClick={() => choose("verify")}>Verify a package</button>
        </nav>
        <section className="start-shelf" aria-labelledby="start-recent">
          <h2 id="start-recent" className="start-h2">Recent</h2>
          {HELD_VIEW && <p className="note start-view">This address held a view of a project; the project you open here opens at that view.</p>}
          {shelf && shelf.recent.length === 0 && <p className="note">No project opened from here yet.</p>}
          <ul className="start-cards">
            {shelf?.recent.map((c) => <CardView key={c.path} c={c} onOpen={(p) => void open(p)} onForget={(p) => void forget(p)} />)}
          </ul>
          {unfinished.some((u) => u.id !== job?.id) && (
            <section className="start-unfinished" aria-labelledby="start-unfinished">
              <h2 id="start-unfinished" className="start-h2">Unfinished</h2>
              <ul>
                {unfinished.filter((u) => u.id !== job?.id).map((u) => {
                  const spec = u.args.spec as { country?: string; provider?: string } | undefined;
                  return (
                    <li key={u.id} data-job={u.id} data-kind={u.kind}>
                      <p><b>{u.kind === "frame-build" ? `Building the frame of ${String(u.args.path ?? "")}` : `Reading the boundaries of ${spec?.country ?? ""} (${shelf?.providers.find((p) => p.name === spec?.provider)?.label ?? spec?.provider ?? ""})`}</b>{" "}
                        <span className="muted">stopped: {whyStopped(u.why)}{u.updated ? ` · ${when(u.updated)}` : ""}.{" "}
                          {u.steps.includes("fetch") ? "Its files are fetched." : "The files fetched, and any part of one, are kept."}
                          {u.kind === "frame-build" ? " The frame is built again from its start." : ""}</span></p>
                      <button type="button" className="btn btn-small btn-primary" disabled={busy} onClick={() => void resumeLeft(u)}>Resume</button>
                      <button type="button" className="btn btn-small" disabled={busy} onClick={() => void discardLeft(u)}>Discard</button>
                    </li>
                  );
                })}
              </ul>
            </section>
          )}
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

      {panel === "verify" && (
        <form className="start-form" aria-label="Verify a package" onSubmit={(e) => { e.preventDefault(); setVerified(null); void start("verify", apiUrl("/api/start/verify"), { path: pkg }); }}>
          <Lead why={<>It uses the verify_package.py every package carries (Anora's own copy, not the package's): every file against its manifest, the log's hash chain (by Anora's own checker, not the package's), and each logged test's Python script rerun. With no hash recorded outside the package to check the log against, an intact chain shows only that its lines agree with one another. Nothing is opened and nothing is written.</>}>Checks a replication package as a referee would.</Lead>
          <label htmlFor="start-verify">The package's folder or its .zip</label>
          <div className="start-row">
            <input id="start-verify" type="text" value={pkg} onChange={(e) => { setPkg(e.target.value); setVerified(null); }} placeholder={`${home}${sep}package.zip`} spellCheck={false} />
            <button type="submit" className="btn btn-primary" disabled={busy || !pkg.trim()}>Verify</button>
          </div>
          {verified && (
            <div className="start-verified" role="status">
              <ul className="start-checks">
                {verified.rows.map((r, i) => (
                  <li key={i} data-check={r.check} data-result={r.result}>
                    <span className={`start-result start-result-${r.result.toLowerCase()}`}>{r.result}</span>
                    <span className="start-check">{r.check}</span>
                    <span className="start-reason">{r.detail}</span>
                  </li>
                ))}
              </ul>
              {verified.summary.map((t, i) => <p key={i} className={i === 0 ? "start-verdict" : "note"}>{t}</p>)}
            </div>
          )}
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
          if (!read) {
            void start("parts", apiUrl("/api/start/parts"), {
              country, provider, add_country_level: addCountry, country_name: countryName,
              levels: levels.map(({ path, id_column, name_column, parent_column, name }) => ({ path, id_column, name_column, parent_column, name })),
            });
          } else {
            void start("new", apiUrl("/api/start/new"), { study: read.study, level0: ticked, label, h3: h3 || null, folder: studyTo });
          }
        }}>
          {read ? (
            <div className="start-step start-done" data-step="1">
              <p><b className="start-step-name">1 Where</b> {read.country_name} ({read.country}) · {shelf.providers.find((p) => p.name === read.provider)?.label ?? read.provider}
                {" "}· {read.parts.length} level-0 {read.parts.length === 1 ? "part" : "parts"} read</p>
              <button type="button" className="link" disabled={busy} onClick={() => { setRead(null); setHexes(null); setPartsDone(false); setHexDone(false); }}>Change</button>
            </div>
          ) : (
            <>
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
                {provider === "local" && (
                  <div className="start-files" role="group" aria-label="Your files, coarsest first">
                    <p className="start-label">Your files, coarsest first</p>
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
                            {([["id_column", "Id column"], ["name_column", "Name column"], ["parent_column", "Parent id column"]] as const).map(([k, text]) => (
                              <label key={k}>{text}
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
                  </div>
                )}
              </fieldset>
              <button type="submit" className="btn btn-primary" disabled={busy}>Read the boundaries</button>
              <p className="note">Steps 2 to 4 follow once they are read: the parts, the hexagons, the folder.</p>
            </>
          )}
          {read && (
            <>
              {partsDone ? (
                <div className="start-step start-done" data-step="2">
                  <p><b className="start-step-name">2 Parts</b> {ticked.length} of {read.parts.length} ticked · label: {label.trim() ? `${label.trim()} (yours)` : read.country_name}</p>
                  <button type="button" className="link" disabled={busy} onClick={() => setPartsDone(false)}>Change</button>
                </div>
              ) : (
              <fieldset className="start-step start-parts">
                <legend>2 Parts</legend>
                <p className="note">The level-0 rows of the boundaries read, each ticked: nothing is dropped unless you untick it.
                  The study is built from the rows ticked and everything under them.</p>
                {read.parts.map((p) => {
                  const under = read.levels[1];
                  return (
                    <label key={p.id} className="start-choice">
                      <input type="checkbox" name="part" value={p.id} checked={ticked.includes(p.id)}
                        onChange={(e) => { setHexDone(false); setTicked((t) => read.parts.map((x) => x.id).filter((id) => (id === p.id ? e.target.checked : t.includes(id)))); }} />
                      <span><b>{p.name}</b> <span className="muted">{p.id} · {under ? `${n0(p.n_level1)} ${p.n_level1 === 1 ? under.name : under.name_plural}` : "no level under it"} · {sq(p.area_km2)}</span></span>
                    </label>
                  );
                })}
                {!ticked.length && <p className="error" role="alert">Tick at least one part: a study needs one level-0 row or more.</p>}
                <label htmlFor="start-label">The study's label (yours, recorded as yours in anora.toml; blank: {read.country_name})</label>
                <input id="start-label" type="text" value={label} onChange={(e) => setLabel(e.target.value)} placeholder={read.country_name} />
                <button type="button" className="btn btn-small" disabled={!ticked.length} onClick={() => setPartsDone(true)}>Done</button>
              </fieldset>
              )}
              {hexDone && chosen ? (
                <div className="start-step start-done" data-step="3">
                  <p><b className="start-step-name">3 Hexagons</b> resolution {chosen.res}{h3 ? "" : " (none chosen: the default)"} · {chosen.counted ? n0(chosen.cells) : `about ${n0(chosen.cells)}`} hexagons · {sq(chosen.mean_cell_km2)} a cell</p>
                  <button type="button" className="link" disabled={busy} onClick={() => setHexDone(false)}>Change</button>
                </div>
              ) : (
              <fieldset className="start-step start-hexagons" aria-busy={!hexes && !!ticked.length}>
                <legend>3 Hexagons</legend>
                {hexError ? <p className="error" role="alert">{hexError}</p> : !hexes ? <p className="note" role="status">{ticked.length ? "Counting the hexagons over the parts ticked…" : "Tick a part to count its hexagons."}</p> : (
                  <>
                    <table className="start-hex">
                      <caption className="visually-hidden">The H3 resolutions offered, each with its hexagons over the parts ticked</caption>
                      <thead><tr><th scope="col">Resolution</th><th scope="col" className="num">Hexagons</th><th scope="col" className="num">Mean cell</th><th scope="col" className="num">Map data (estimated)</th></tr></thead>
                      <tbody>
                        <tr>
                          <td colSpan={4}><label className="start-choice"><input type="radio" name="h3" value="" checked={h3 === ""} onChange={() => setH3("")} />
                            <span>None chosen: Anora's default for the parts ticked, resolution {hexes.default}</span></label></td>
                        </tr>
                        {hexes.rows.map((r) => (
                          <tr key={r.res} data-res={r.res}>
                            <td><label className="start-choice"><input type="radio" name="h3" value={r.res} checked={h3 === String(r.res)} onChange={() => setH3(String(r.res))} />
                              <span>{r.res}{r.res === hexes.default ? " (the default)" : ""}</span></label></td>
                            <td className="num start-hex-cells">{r.counted ? n0(r.cells) : `about ${n0(r.cells)}`}</td>
                            <td className="num">{sq(r.mean_cell_km2)}</td>
                            <td className="num">{size(r.map_bytes)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    <p className="note start-hex-rule">Hexagons are counted as the frame will make them: the H3 cells whose centre lies in the parts ticked{hexes.rows.some((r) => !r.counted) ? `; "about" marks a count estimated, above ${n0(hexes.exact_max)} expected, as the area (${sq(hexes.area_km2)}) over H3's mean cell area` : ""}.
                      Map data is an estimate, not a measurement: {n0(hexes.bytes_per_hexagon)} bytes a hexagon, what the map fetches to draw it (its H3 id, its unit at each level, a flag).
                      How long a browser takes to draw them is not measured here. Without a choice Anora takes the finest resolution from 3 to 7 expected under {n0(hexes.cap)} hexagons.</p>
                    <button type="button" className="btn btn-small" disabled={!chosen || !h3Shown} onClick={() => setHexDone(true)}>Done</button>
                  </>
                )}
              </fieldset>
              )}
              <fieldset className="start-step">
                <legend>4 Build</legend>
                <label htmlFor="start-to">A new or empty folder for the study</label>
                <input id="start-to" type="text" value={studyTo} onChange={(e) => setStudyTo(e.target.value)} placeholder={`${home}${sep}my-study`} spellCheck={false} />
              </fieldset>
              <button type="submit" className="btn btn-primary" disabled={busy || !ticked.length || !h3Shown}>Build the study</button>
            </>
          )}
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
